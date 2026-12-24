"""E3 코퍼스와 그래프 입력(설계 3절). src/는 고치지 않고, 원본 폴더가 둘인 것만 여기서 다룬다."""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

from experiments.e2.corpus import E2_MANIFEST, lines
from experiments.e3 import config
from src.chunking import build
from src.graph import rules
from src.ingestion import parsers, quality
from src.ingestion.store import RawStore, sha256

LINKRATE = "linkrate"  # manifest의 raw_root 값. 없으면 E1·E2의 원본 폴더다


class E3Builder(build.Builder):
    """passage 규칙은 E1·E2와 같다. 원본을 어느 폴더에서 읽는지만 다르다."""

    def __init__(self, count=None, manifest: Path | None = None, dates: Path | None = None, stores: dict | None = None):
        self.count = count or build.token_counter()
        self.stores = stores or {None: RawStore(config.RAW), LINKRATE: RawStore(config.LINKRATE_RAW)}
        self.records = lines(manifest or config.E3.manifest)
        self.dates = json.loads((dates or config.DATES).read_text(encoding="utf-8"))
        self.passages: list[dict] = []
        self.excluded: Counter = Counter()
        self._api: dict = {}
        self.titles = self._titles()
        self.gates = sorted(r["source_id"][5:] for r in self.records if r["source_type"] == "gate_doc")

    def file_text(self, record) -> str:
        return self.stores[record.get("raw_root")].read(record["raw_path"]).decode("utf-8", "replace")

    def api_item(self, record) -> dict:
        key = (record.get("raw_root"), record["raw_path"])
        if key not in self._api:
            payload = json.loads(self.stores[key[0]].read(key[1]))
            self._api[key] = {i.get("html_url"): i for i in (payload if isinstance(payload, list) else [payload])}
        return self._api[key][record["source_url"]]


def linkrate_records(store: RawStore, known: set) -> list[dict]:
    """연결률 작업에서 받아 둔 이슈 본문, PR 본문, CHANGELOG. 이미 있는 것은 뺀다.

    모델 판정(model/)과 검토표(review/)는 읽지 않는다(설계 3절).
    """
    out = []

    def record(source_id, kind, repository, rel, **extra):
        if source_id not in known:
            meta = store.meta(rel)
            out.append({"source_id": source_id, "source_type": kind, "repository": repository,
                        "collected_at": meta["collected_at"], "content_hash": meta["sha256"], "license": None,
                        "collection_status": "collected", "raw_root": LINKRATE, "raw_path": rel, **extra})

    def api(kind, prefix, repository, pattern):
        for path in sorted(store.root.glob(pattern)):
            rel = path.relative_to(store.root).as_posix()
            found = json.loads(store.read(rel))
            body = found.get("body")
            # E1·E2 목록과 같게 API 기록의 content_hash는 본문의 해시, raw_sha256은 파일의 해시다
            record(f"{prefix}{found['number']}", kind, repository, rel, source_url=found["html_url"],
                   published_at=found["created_at"], updated_at=found["updated_at"],
                   content_hash=sha256(body.encode()) if body else None, raw_sha256=store.meta(rel)["sha256"],
                   body_chars=len(body or ""), author_is_bot=(found.get("user") or {}).get("type") == "Bot",
                   **({"merged_at": found["merged_at"]} if kind == "pull_request" else {}))

    api("issue", "I", "kubernetes/enhancements", "api/issues/*.p1.json")
    api("pull_request", "PR", "kubernetes/kubernetes", "api/pulls/*/pull.p1.json")
    for path in sorted(store.root.glob("files/CHANGELOG/CHANGELOG-*.md")):
        rel = path.relative_to(store.root).as_posix()
        # 파일이 처음 공개된 시각은 모른다. passage의 시각은 절의 릴리스 태그에서 온다(E1과 같음)
        record(f"CL-{path.stem.removeprefix('CHANGELOG-')}", "changelog", "kubernetes/kubernetes", rel,
               source_url=store.meta(rel)["source_url"], published_at=None, updated_at=None)
    return out


def write_manifest(gate_records: list[dict]) -> None:
    old = E2_MANIFEST.read_text(encoding="utf-8")
    known = {r["source_id"] for r in lines(E2_MANIFEST) if r["collection_status"] == "collected"}
    added = [r for r in gate_records if r["source_id"] not in known]
    added += linkrate_records(RawStore(config.LINKRATE_RAW), known)
    with config.E3.manifest.open("x", encoding="utf-8") as f:
        f.write(old + "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in added))
    print("새 기록", dict(Counter(r["source_type"] for r in added)), "->", config.E3.manifest.name)


def write_passages() -> None:
    if config.E3.passages.exists():
        raise config.Stop(f"이미 있음: {config.E3.passages.name} (덮어쓰지 않는다)")
    builder = E3Builder()
    builder.run()
    payload = "".join(build.jsonl_line(p) for p in builder.passages).encode()
    config.E3.passages.write_bytes(payload)
    result = build.stats(builder, payload)
    (config.OUT / build.STATS.name).write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=1))


def graph_inputs(builder: E3Builder, passages: list[dict], first_tags: dict) -> dict:
    """rules.build()의 입력. first_tags({PR: 태그})는 기존 PR 15개에만 있다(설계 2.1)."""
    keps, issues, prs, gate_docs, code_files = {}, {}, {}, {}, {}
    for r in builder.records:
        if r["collection_status"] != "collected":
            continue
        kind, source = r["source_type"], r["source_id"]
        if kind == "kep_metadata":
            text = builder.file_text(r)
            keps[int(re.match(r"KEP(\d+)", source)[1])] = {
                "title": parsers.yaml_scalar(text, "title"), "status": parsers.yaml_scalar(text, "status"),
                "gates": parsers.kep_gates(text), "replaces": parsers.kep_refs(text, "replaces"),
                "see_also": parsers.kep_refs(text, "see-also"), "superseded_by": parsers.kep_refs(text, "superseded-by")}
        elif kind == "issue":
            issues[int(source[1:])] = {"published_at": build.utc(r["published_at"]),
                                       "body": builder.api_item(r).get("body") or ""}
        elif kind == "pull_request":
            found, n = builder.api_item(r), int(source[2:])
            prs[n] = {"published_at": build.utc(r["published_at"]), "merged_at": build.utc(r.get("merged_at")),
                      "title": found.get("title") or "", "body": found.get("body") or "", "first_tag": first_tags.get(n)}
        elif kind == "gate_doc":
            gate_docs[source[5:]] = builder.file_text(r)
        elif kind == "gate_code":
            code_files[source] = builder.file_text(r)
    return {"passages": passages, "keps": keps, "issues": issues, "prs": prs, "gate_docs": gate_docs,
            "code_files": code_files, "releases": {tag: build.utc(value) for tag, value in builder.dates.items()}}


def write_graph() -> None:
    passages = lines(config.E3.passages)
    report = json.loads(quality.OUTPUT.read_text(encoding="utf-8"))["pr_release"]
    graph = rules.build(**graph_inputs(E3Builder(count=len), passages,
                                       {int(n): v["first_tag_containing"] for n, v in report.items()}))
    problems = rules.check(graph, {p["passage_id"] for p in passages})
    if problems:
        raise config.Stop("\n".join(problems[:20]))
    with config.E3.graph.open("x", encoding="utf-8") as f:
        f.write(json.dumps(graph, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    print("graph_version", rules.version_of(graph), {k: len(v) for k, v in graph["nodes"].items()},
          dict(Counter(e["type"] for e in graph["edges"])))
