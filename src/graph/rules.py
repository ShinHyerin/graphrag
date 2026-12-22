"""E1 그래프의 노드와 관계를 규칙으로 만든다. LLM 호출도, 손으로 넣는 링크도 없다(규칙 설명은 RULES.md).

build()는 입력만으로 결과가 정해지는 함수다. 원본을 읽는 일은 read_inputs()에만 둔다.
"""
from __future__ import annotations

import hashlib
import json
import re

from src.chunking import release_dates
from src.chunking.build import utc
from src.ingestion import parsers, quality, scope
from src.retrieval.filters import release_ord
from src.retrieval.terms import norm

CHANGELOG_PR = re.compile(r"\[#(\d+)\]\(https://github\.com/kubernetes/kubernetes/pull/\1\b")
STAGE_NAMES = {"ga": "stable"}  # 코드의 GA와 게이트 문서의 stable은 같은 단계다


def version_bound(text: str, upper: bool) -> int:
    """'1.32' -> 1032000(시작) 또는 1032999(끝: 그 마이너의 모든 패치)."""
    parts = [int(x) for x in str(text).lstrip("v").split(".")]
    patch = parts[2] if len(parts) > 2 else (999 if upper else 0)
    return parts[0] * 1_000_000 + parts[1] * 1_000 + patch


def doc_states(markdown: str) -> list[dict]:
    return [{"stage": s["stage"].lower(), "default_value": s.get("defaultValue") == "true",
             "from_ord": version_bound(s["fromVersion"], upper=False),
             "to_ord": version_bound(s["toVersion"], upper=True) if "toVersion" in s else None}
            for s in quality.doc_stages(markdown)]


def code_state(source: str, gate: str, tag: str) -> dict | None:
    """태그 코드가 그 태그에서 말하는 단계와 기본값. 다른 버전으로 넓히지 않는다."""
    at = release_ord(tag)
    usable = [s for s in parsers.gate_specs(source, gate)
              if s["version"] is None or version_bound(s["version"], upper=False) <= at - at % 1000]
    if not usable or not usable[-1]["stage"]:
        return None
    stage = usable[-1]["stage"].lower()
    return {"stage": STAGE_NAMES.get(stage, stage), "default_value": usable[-1]["default"],
            "from_ord": at, "to_ord": at}


def build(passages: list[dict], keps: dict, issues: dict, prs: dict, releases: dict,
          gate_docs: dict, code_files: dict) -> dict:
    """{'nodes': {라벨: [속성]}, 'edges': [{type, from, to, method, source_ids}]}.

    keps: {번호: {title, status, gates, replaces, see_also, superseded_by}}
    issues: {번호: {published_at, body}}
    prs: {번호: {published_at, merged_at, title, body, first_tag}}
    releases: {태그: 공개 시각}   gate_docs: {게이트: markdown}   code_files: {source_id: Go 소스}
    """
    def ids(keep) -> list[str]:
        return sorted(p["passage_id"] for p in passages if keep(p))

    nodes: dict[str, list] = {label: [] for label in
                              ("KEP", "Issue", "PullRequest", "Release", "FeatureGate", "GateState")}
    edges: list[dict] = []

    def edge(kind, start, end, method, sources, **extra):
        edges.append({"type": kind, "from": start, "to": end, "method": method,
                      "source_ids": sorted(sources), **extra})

    cited: dict[int, dict[str, set]] = {}  # PR -> 릴리스 절 -> 그 PR을 링크로 인용한 CHANGELOG passage
    for p in passages:
        if p["source_type"] == "changelog":
            for n in CHANGELOG_PR.findall(p["text"]):
                if int(n) in prs:
                    cited.setdefault(int(n), {}).setdefault(p["release"], set()).add(p["passage_id"])

    gate_names = sorted(set(gate_docs) | {g for k in keps.values() for g in k["gates"]})
    for gate in gate_names:
        nodes["FeatureGate"].append({"uid": f"gate:{gate}", "name": gate, "name_norm": norm(gate)})

    for n, kep in sorted(keps.items()):
        metadata = ids(lambda p: p["source_type"] == "kep_metadata" and p["kep"] == n)
        nodes["KEP"].append({"uid": f"KEP-{n}", "number": n, "title": kep["title"],
                             "title_norm": norm(kep["title"]), "status": kep["status"],
                             "source_ids": ids(lambda p: p["source_type"] in ("kep_readme", "kep_metadata")
                                               and p["kep"] == n)})
        # enhancements의 KEP 번호는 곧 추적 이슈 번호다
        if n in issues:
            edge("TRACKED_BY", f"KEP-{n}", f"I{n}", "E", metadata)
        for gate in kep["gates"]:
            edge("HAS_GATE", f"KEP-{n}", f"gate:{gate}", "E", metadata)
        # 범위 밖 KEP는 원문이 없어 노드를 만들지 않는다
        for other in kep["replaces"]:
            if other in keps:
                edge("REPLACES", f"KEP-{n}", f"KEP-{other}", "E", metadata)
        for other in kep["superseded_by"]:
            if other in keps and n not in keps[other]["replaces"]:
                edge("REPLACES", f"KEP-{other}", f"KEP-{n}", "E", metadata)
        for other in kep["see_also"]:
            if other in keps and other != n:
                edge("SEE_ALSO", f"KEP-{n}", f"KEP-{other}", "E", metadata)

    for n, issue in sorted(issues.items()):
        nodes["Issue"].append({"uid": f"I{n}", "published_at": issue["published_at"],
                               "source_ids": ids(lambda p: p["issue"] == n)})
        # 본문의 목록만 LISTS_PR이다. 댓글의 언급은 목록과 섞지 않는다(결정 문서의 구분)
        for pr in parsers.kk_pr_refs(issue["body"]):
            if pr in prs:
                body = lambda p: p["source_type"] == "issue" and p["issue"] == n
                named = ids(lambda p: body(p) and pr in parsers.kk_pr_refs(p["text"]))
                edge("LISTS_PR", f"I{n}", f"PR{pr}", "R", named or ids(body))

    used_releases: set[str] = set()
    for n, pr in sorted(prs.items()):
        own = ids(lambda p: p["pr"] == n)
        in_changelog = {i for found in cited.get(n, {}).values() for i in found}
        nodes["PullRequest"].append({"uid": f"PR{n}", "number": n, "published_at": pr["published_at"],
                                     "merged_at": pr["merged_at"],
                                     "source_ids": sorted(set(own) | in_changelog)})
        described = lambda p: p["source_type"] == "pull_request" and p["pr"] == n
        for kep in parsers.kep_mentions(f"{pr['title']}\n{pr['body']}"):
            if kep in keps:
                named = ids(lambda p: described(p) and kep in parsers.kep_mentions(p["header"] + "\n" + p["text"]))
                edge("REFERENCES_KEP", f"PR{n}", f"KEP-{kep}", "R", named or ids(described))
        for original in parsers.cherry_pick_sources(pr["body"]):
            if original in prs and original != n:
                edge("BACKPORT_OF", f"PR{n}", f"PR{original}", "R", ids(described))
        tags = {tag: found for tag, found in cited.get(n, {}).items() if tag}
        if pr["first_tag"]:
            tags.setdefault(pr["first_tag"], set())
        for tag, found in sorted(tags.items()):
            basis = (["changelog"] if found else []) + (["git"] if tag == pr["first_tag"] else [])
            edge("INCLUDED_IN", f"PR{n}", tag, "R", found, basis=basis)
            used_releases.add(tag)

    for tag in sorted(used_releases):
        nodes["Release"].append({"uid": tag, "ver_ord": release_ord(tag),
                                 "published_at": releases[release_dates.section_tag(tag)]})

    def state(gate, facts, observed_at, sources, method):
        uid = f"state:{gate}:{facts['from_ord']}:{facts['to_ord']}:{facts['stage']}:{facts['default_value']}:{method}"
        nodes["GateState"].append({"uid": uid, **facts, "observed_at": observed_at, "source_ids": sources})
        edge("HAS_STATE", f"gate:{gate}", uid, method, sources)

    for gate, markdown in sorted(gate_docs.items()):
        found = [p for p in passages if p["source_type"] == "gate_doc" and p["gate"] == gate]
        for facts in doc_states(markdown):
            state(gate, facts, max(p["published_at"] for p in found),
                  sorted(p["passage_id"] for p in found), "E")

    in_code: dict[tuple, dict] = {}  # 한 태그의 두 파일이 같은 말을 하면 한 행으로 합친다
    for p in passages:
        if p["source_type"] == "gate_code":
            facts = code_state(code_files[p["source_id"]], p["gate"], p["release"])
            if facts:
                key = (p["gate"], p["release"], facts["stage"], facts["default_value"])
                in_code.setdefault(key, {"facts": facts, "at": p["published_at"], "sources": set()})
                in_code[key]["sources"].add(p["passage_id"])
    for (gate, *_), found in sorted(in_code.items()):
        state(gate, found["facts"], found["at"], sorted(found["sources"]), "R")

    edges.sort(key=lambda e: (e["type"], e["from"], e["to"]))
    return {"nodes": nodes, "edges": edges}


def check(graph: dict, passage_ids: set) -> list[str]:
    """정합성 검사. 문제가 없으면 빈 목록."""
    problems = []
    uids = [n["uid"] for rows in graph["nodes"].values() for n in rows]
    if len(uids) != len(set(uids)):
        problems.append("uid 중복")
    known = set(uids)
    keys = [(e["type"], e["from"], e["to"]) for e in graph["edges"]]
    if len(keys) != len(set(keys)):
        problems.append("관계 중복")
    for e in graph["edges"]:
        if e["from"] not in known or e["to"] not in known:
            problems.append(f"끝점 없음: {e['type']} {e['from']} {e['to']}")
        if not e["source_ids"] and "git" not in e.get("basis", []):
            problems.append(f"출처 없음: {e['type']} {e['from']} {e['to']}")
    for rows in graph["nodes"].values():
        for n in rows:
            missing = set(n.get("source_ids", [])) - passage_ids
            if missing:
                problems.append(f"없는 passage: {n['uid']}")
    for s in graph["nodes"]["GateState"]:
        if s["to_ord"] is not None and s["to_ord"] < s["from_ord"]:
            problems.append(f"구간 역전: {s['uid']}")
    return problems


def version_of(graph: dict) -> str:
    return hashlib.sha256(json.dumps(graph, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def read_inputs(passages: list[dict]) -> dict:
    """수집 원본에서 build()의 입력을 만든다. 네트워크 요청은 하지 않는다."""
    from src.chunking.build import Builder
    from src.ingestion.collect import make_repos

    builder = Builder(count=len)  # 원본 읽기만 쓰므로 토큰 계산기는 불러오지 않는다
    records = {r["source_id"]: r for r in builder.records if r["collection_status"] == "collected"}
    report = json.loads(quality.OUTPUT.read_text(encoding="utf-8"))["pr_release"]
    keps, issues, prs = {}, {}, {}
    for n in scope.KEPS:
        text = builder.file_text(records[f"KEP{n}-kep.yaml"])
        keps[n] = {"title": parsers.yaml_scalar(text, "title"), "status": parsers.yaml_scalar(text, "status"),
                   "gates": parsers.kep_gates(text), "replaces": parsers.kep_refs(text, "replaces"),
                   "see_also": parsers.kep_refs(text, "see-also"),
                   "superseded_by": parsers.kep_refs(text, "superseded-by")}
        if f"I{n}" in records:
            record = records[f"I{n}"]
            issues[n] = {"published_at": utc(record["published_at"]),
                         "body": builder.api_item(record).get("body") or ""}
    for n in scope.PRS:
        if f"PR{n}" in records:
            record = records[f"PR{n}"]
            item = builder.api_item(record)
            prs[n] = {"published_at": utc(record["published_at"]), "merged_at": utc(record.get("merged_at")),
                      "title": item.get("title") or "", "body": item.get("body") or "",
                      "first_tag": report[str(n)]["first_tag_containing"]}
    # CHANGELOG를 받지 않은 릴리스(1.25 등)의 시각은 이미 가진 git 태그 객체에서 읽는다
    releases = json.loads(release_dates.OUTPUT.read_text(encoding="utf-8"))
    repo = make_repos(builder.store.root)["kubernetes"]
    for pr in prs.values():
        if pr["first_tag"] and pr["first_tag"] not in releases:
            releases[pr["first_tag"]] = repo.tag_date(pr["first_tag"])
    releases = {tag: utc(value) for tag, value in releases.items()}
    gate_docs = {g: builder.file_text(records[f"GATE-{g}"]) for g in builder.gates}
    code_files = {i: builder.file_text(r) for i, r in records.items() if r["source_type"] == "gate_code"}
    return {"passages": passages, "keps": keps, "issues": issues, "prs": prs, "releases": releases,
            "gate_docs": gate_docs, "code_files": code_files}
