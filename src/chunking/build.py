"""E1 원본을 passage 파일로 만든다. 모든 검색 방법이 같은 파일을 쓴다.

실행: python -m src.chunking.build
평가 파일은 읽지 않는다. 무엇을 넣고 빼는지는 원본의 종류와 manifest 값만으로 정한다.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from src.chunking import chunker, release_dates
from src.embedding import bge_m3
from src.ingestion import parsers, scope
from src.ingestion.collect import MANIFEST, RAW
from src.ingestion.store import RawStore

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "data" / "processed" / "e1"
# 규칙이 바뀌면 passage ID 순번이 밀리므로 이전 결과를 덮어쓰지 않고 파일 이름의 버전을 올린다
PASSAGES = OUT_DIR / "passages_v2.jsonl"
STATS = OUT_DIR / "passage_stats_v2.json"
# 토큰 예산 4k·2k 안에 여러 passage가 들어가고, BGE-M3 인코더 기본 상한(1024)보다 충분히 작은 값
MAX_TOKENS = 512

PR_ID = re.compile(r"^PR(\d+)")
ISSUE_ID = re.compile(r"^I(\d+)")
# 제목뿐인 조각을 버리는 종류. 댓글·리뷰는 사람이 제목 형식으로 말을 쓰기도 해서 넣지 않는다.
# 코드·YAML·게이트 문서의 "#" 줄은 제목이 아니므로 역시 넣지 않는다.
BOILERPLATE_TYPES = {"changelog", "kep_readme", "issue", "pull_request"}


def token_counter():
    """청크 크기와 토큰 예산을 재는 단일 토크나이저(BGE-M3, 특수 토큰 포함)."""
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_file(str(bge_m3.model_dir() / "tokenizer.json"))
    return lambda text: len(tokenizer.encode(text).ids)


def jsonl_line(obj: dict) -> str:
    """JSON 한 줄. U+2028 같은 문자를 그대로 두면 splitlines()로 읽을 때 줄이 쪼개지므로 escape한다."""
    line = json.dumps(obj, ensure_ascii=False)
    for char in ("\u2028", "\u2029", "\x85"):
        line = line.replace(char, "\\u%04x" % ord(char))
    return line + "\n"


def utc(value: str | None) -> str | None:
    if value is None:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Builder:
    def __init__(self, count=None):
        self.count = count or token_counter()
        self.store = RawStore(RAW)
        self.records = [json.loads(l) for l in MANIFEST.read_text(encoding="utf-8").splitlines()]
        self.dates = json.loads(release_dates.OUTPUT.read_text(encoding="utf-8"))
        self.passages: list[dict] = []
        self.excluded: Counter = Counter()
        self._api: dict[str, dict] = {}
        self.titles = self._titles()
        self.gates = sorted(r["source_id"][5:] for r in self.records if r["source_type"] == "gate_doc")

    # --- 원본 읽기 -------------------------------------------------------
    def file_text(self, record) -> str:
        return self.store.read(record["raw_path"]).decode("utf-8", "replace")

    def api_item(self, record) -> dict:
        rel = record["raw_path"]
        if rel not in self._api:
            payload = json.loads(self.store.read(rel))
            self._api[rel] = {i.get("html_url"): i for i in (payload if isinstance(payload, list) else [payload])}
        return self._api[rel][record["source_url"]]

    def _titles(self) -> dict:
        """머리말에 쓸 이슈·PR·KEP 제목과, 이슈가 물려받을 KEP 게이트 이름."""
        titles: dict = {"issue": {}, "pr": {}, "kep": {}, "kep_gates": {}}
        for r in self.records:
            if r["source_type"] == "issue":
                titles["issue"][int(r["source_id"][1:])] = self.api_item(r)["title"]
            elif r["source_type"] == "pull_request":
                titles["pr"][int(r["source_id"][2:])] = self.api_item(r)["title"]
            elif r["source_type"] == "kep_metadata":
                number = int(re.match(r"KEP(\d+)", r["source_id"]).group(1))
                text = self.file_text(r)
                titles["kep"][number] = parsers.yaml_scalar(text, "title")
                titles["kep_gates"][number] = parsers.kep_gates(text)
        return titles

    # --- passage 만들기 --------------------------------------------------
    def add(self, record, text: str, blocks, header_for, **meta):
        """blocks를 한도에 맞게 묶어 passage로 추가한다. meta의 값이 함수면 (headings)로 계산한다."""
        spans = chunker.pack(text, blocks, self.count, MAX_TOKENS, header_for)
        for span in spans:
            body = text[span.start:span.end].strip()
            if record["source_type"] in BOILERPLATE_TYPES and chunker.is_boilerplate(body):
                self.excluded[f"boilerplate:{record['source_type']}"] += 1
                continue
            header = header_for(span.headings)
            first, last = chunker.line_range(text, span.start, span.end)
            key = meta.get("key", record["source_id"])
            index = sum(1 for p in self.passages if p["chunk_of"] == key)
            values = {k: (v(span.headings) if callable(v) else v) for k, v in meta.items() if k != "key"}
            passage = {
                "passage_id": f"{key}#{index:03d}", "chunk_of": key, "source_id": record["source_id"],
                "source_type": record["source_type"], "repository": record["repository"],
                "source_url": record["source_url"], "published_at": utc(record["published_at"]),
                "release": None, "kep": None, "issue": None, "pr": None,
                "line_start": first, "line_end": last, "header": header, "text": body,
                "tokens": self.count(header + "\n" + body),
            }
            passage.update(values)
            self.passages.append(passage)

    def markdown(self, record, header: str, text: str, **meta):
        cleaned = chunker.clean(text)
        if not cleaned.strip():
            self.excluded[f"empty:{record['source_type']}"] += 1
            return
        self.add(record, cleaned, chunker.markdown_blocks(cleaned), lambda headings: header, **meta)

    def comment(self, record):
        item = self.api_item(record)
        issue = ISSUE_ID.match(record["source_id"])
        kind = record["source_type"]
        if issue:
            number = int(issue.group(1))
            where = f"kubernetes/enhancements issue #{number}"
            title = self.titles["issue"][number]
            meta = {"issue": number, "kep": number, "kep_title": self.titles["kep"].get(number),
                    "kep_gates": self.titles["kep_gates"].get(number, [])}
        else:
            number = int(PR_ID.match(record["source_id"]).group(1))
            where, title, meta = f"kubernetes/kubernetes PR #{number}", self.titles["pr"][number], {"pr": number}
        label = {"issue": "", "pull_request": "", "issue_comment": " comment", "pr_comment": " comment",
                 "pr_review": " review", "pr_review_comment": " review comment"}[kind]
        if kind == "pr_review_comment" and item.get("path"):
            label += f" on {item['path']}"
        self.markdown(record, f"{where}{label} | {title}", item.get("body") or "", **meta)

    def kep(self, record):
        number = int(re.match(r"KEP(\d+)", record["source_id"]).group(1))
        title = self.titles["kep"][number]
        meta = {"kep": number, "kep_title": title, "kep_gates": self.titles["kep_gates"][number]}
        text = self.file_text(record)
        if record["source_type"] == "kep_metadata":
            self.add(record, text, [chunker.Span(0, len(text), ())],
                     lambda h: f"KEP-{number}: {title} | kep.yaml", **meta)
            return
        cleaned = chunker.clean(text)
        self.add(record, cleaned, chunker.markdown_blocks(cleaned),
                 lambda headings: f"KEP-{number}: {title} | " + " > ".join(headings[-3:]), **meta)

    def changelog(self, record):
        version = record["source_id"][3:]
        cleaned = chunker.drop_download_sections(chunker.clean(self.file_text(record)))
        newest = max((d for t, d in self.dates.items() if t.startswith(f"v{version}.")),
                     key=lambda d: utc(d))

        def release(headings):
            found = re.match(r"(v\d+\.\d+\.\d+(?:-[a-z]+\.\d+)?)$", headings[0]) if headings else None
            return found.group(1) if found else None

        def published(headings):
            # 릴리스 절이 아닌 부분(파일 머리의 목차)은 가장 늦은 패치 시각을 쓴다
            name = release(headings)
            return utc(self.dates[release_dates.section_tag(name)] if name else newest)

        self.add(record, cleaned, chunker.markdown_blocks(cleaned),
                 lambda headings: f"kubernetes CHANGELOG-{version} | " + " > ".join(headings[:1] + headings[1:][-2:]),
                 release=release, published_at=published)

    def gate_code(self, record):
        """E1 KEP들의 게이트 정의 항목만 passage로 만든다(게이트마다 하나)."""
        tag, filename = re.match(r"CODE-(v[\d.]+)-(.+)", record["source_id"]).groups()
        text = self.file_text(record)
        for gate in self.gates:
            found = parsers.gate_spec_range(text, gate)
            if not found:
                continue
            start, end = found
            self.add(record, text, [chunker.Span(start, end, ())],
                     lambda h, g=gate: f"kubernetes {tag} pkg/features/{filename} | feature gate {g}",
                     key=f"{record['source_id']}#{gate}", release=tag, gate=gate)

    def run(self) -> list[dict]:
        for r in sorted(self.records, key=lambda r: r["source_id"]):
            kind = r["source_type"]
            if r["collection_status"] != "collected" or kind == "license":
                self.excluded["license" if kind == "license" else "not_collected"] += 1
            elif r.get("author_is_bot") and kind not in ("issue", "pull_request"):
                self.excluded[f"bot:{kind}"] += 1
            elif kind in ("issue", "pull_request", "issue_comment", "pr_comment", "pr_review", "pr_review_comment"):
                self.comment(r)
            elif kind in ("kep_readme", "kep_metadata"):
                self.kep(r)
            elif kind == "changelog":
                self.changelog(r)
            elif kind == "gate_doc":
                gate = r["source_id"][5:]
                text = self.file_text(r)
                # front matter의 단계·기본값이 본문이므로 지우지 않고 통째로 쓴다
                self.add(r, text, [chunker.Span(0, len(text), ())],
                         lambda h, g=gate: f"Feature gate documentation: {g}", gate=gate)
            elif kind == "gate_code":
                self.gate_code(r)
            elif kind == "proxy_code":
                text = self.file_text(r)
                self.add(r, text, chunker.code_blocks(text),
                         lambda h: "kubernetes v1.38.0 cmd/kube-proxy/app/server_linux.go", release=scope.PROXY_CODE_TAG)
            else:
                raise ValueError(f"처리 규칙이 없는 종류: {kind}")
        return self.passages


def stats(builder: Builder, payload: bytes) -> dict:
    tokens = sorted(p["tokens"] for p in builder.passages)
    by_type = Counter(p["source_type"] for p in builder.passages)
    return {
        "max_tokens": MAX_TOKENS, "tokenizer": f"{bge_m3.MODEL_ID}@{bge_m3.REVISION[:10]}",
        "passages": len(tokens), "tokens_total": sum(tokens),
        "tokens_median": tokens[len(tokens) // 2], "tokens_max": tokens[-1],
        "under_20_tokens_body": sum(1 for p in builder.passages if builder.count(p["text"]) < 20),
        "sources": len({p["source_id"] for p in builder.passages}),
        "passages_by_type": dict(sorted(by_type.items())),
        "tokens_by_type": {k: sum(p["tokens"] for p in builder.passages if p["source_type"] == k)
                           for k in sorted(by_type)},
        "excluded_records": dict(sorted(builder.excluded.items())),
        "passages_sha256": hashlib.sha256(payload).hexdigest(),
    }


def main() -> None:
    builder = Builder()
    builder.run()
    payload = "".join(jsonl_line(p) for p in builder.passages).encode()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    PASSAGES.write_bytes(payload)  # 원본에서 언제든 다시 만드는 파생물
    result = stats(builder, payload)
    STATS.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
