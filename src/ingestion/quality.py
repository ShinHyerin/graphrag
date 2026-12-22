"""수집 데이터 품질 검증. 연결은 원문에 있는 것만 센다(손으로 추가하지 않는다).

실행: python -m src.ingestion.quality   (네트워크 요청 없음. git 객체가 없으면 git만 받아올 수 있다)
"""
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from . import parsers, scope
from .collect import MANIFEST, RAW, make_repos
from .git_source import GitError
from .store import RawStore

OUTPUT = MANIFEST.with_name("kubernetes_e1_quality.json")


def version_tuple(text: str):
    parts = [int(x) for x in str(text).lstrip("v").split(".")]
    return tuple(parts + [0] * (3 - len(parts))), len(parts)


def doc_stages(markdown: str):
    """게이트 문서 front matter의 stages 목록."""
    front = markdown.split("---")[1] if markdown.startswith("---") else ""
    stages, inside = [], False
    for line in front.splitlines():
        if line.startswith("stages:"):
            inside = True
            continue
        if not inside:
            continue
        # "- stage:"를 들여쓰지 않고 쓰는 문서도 있다
        if line and not line[0].isspace() and not line.startswith("-"):
            break
        m = re.match(r"\s*(-\s*)?(\w+):\s*[\"']?([\w.]+)", line)
        if not m:
            continue
        if m.group(1):
            stages.append({})
        if stages:
            stages[-1][m.group(2)] = m.group(3)
    return stages


def doc_state(stages, tag: str):
    """태그 시점에 문서가 말하는 (기본값, 잠금). 겹치면 시작 버전이 가장 늦은 항목."""
    at, _ = version_tuple(tag)
    matches = []
    for s in stages:
        start, _ = version_tuple(s["fromVersion"])
        if start > at:
            continue
        if "toVersion" in s:
            end, n = version_tuple(s["toVersion"])
            if at[:n] > end[:n]:
                continue
        matches.append((start, s))
    if not matches:
        return None
    s = max(matches, key=lambda x: x[0])[1]
    return s.get("defaultValue") == "true", s.get("locked") == "true"


def code_state(specs, tag: str):
    (major, minor, _), _ = version_tuple(tag)
    usable = [s for s in specs
              if s["version"] is None or version_tuple(s["version"])[0][:2] <= (major, minor)]
    if not usable:
        return None
    s = usable[-1]
    return s["default"], s["locked"]


class Data:
    def __init__(self):
        self.store = RawStore(RAW)
        self.targets = json.loads((RAW / "_state" / "targets.json").read_text())
        self.records = [json.loads(l) for l in MANIFEST.read_text(encoding="utf-8").splitlines()]

    def file(self, source_id):
        t = self.targets.get(source_id)
        if not t or t["status"] != "collected":
            return None
        return self.store.read(t["rel"]).decode("utf-8", "replace")

    def items(self, key):
        t = self.targets.get(key, {})
        out = []
        for rel in t.get("rels", []):
            payload = json.loads(self.store.read(rel))
            out.extend(payload if isinstance(payload, list) else [payload])
        return out

    def body(self, key):
        items = self.items(key)
        return (items[0].get("body") or "") if items else ""


def kep_issue_links(d):
    rows = {}
    for n in scope.KEPS:
        issue = d.items(f"I{n}")
        if not issue:
            rows[n] = {"issue_collected": False}
            continue
        issue = issue[0]
        body = issue.get("body") or ""
        rows[n] = {"issue_collected": True,
                   "label_sig_network": any(l["name"] == "sig/network" for l in issue["labels"]),
                   "body_links_own_kep_dir": bool(re.search(rf"keps/sig-[a-z-]+/{n}-", body)),
                   "comment_count_reported": issue["comments"],
                   "comment_count_collected": len(d.items(f"I{n}-comments"))}
    return rows


def pr_links(d):
    """15개 PR 각각이 어떤 원문 규칙으로 KEP에 이어지는지."""
    in_body, in_comment = defaultdict(set), defaultdict(set)
    for n in scope.KEPS:
        for pr in parsers.kk_pr_refs(d.body(f"I{n}")):
            in_body[pr].add(n)
        for c in d.items(f"I{n}-comments"):
            for pr in parsers.kk_pr_refs(c.get("body")):
                in_comment[pr].add(n)
    readme_refs = defaultdict(set)
    for n in scope.KEPS:
        for pr in parsers.kk_pr_refs(d.file(f"KEP{n}-README") or ""):
            readme_refs[pr].add(n)

    rows = {}
    for pr in scope.PRS:
        item = d.items(f"PR{pr}")
        text = f"{item[0].get('title', '')}\n{item[0].get('body') or ''}" if item else ""
        row = {"issue_body": sorted(in_body[pr]), "issue_comment": sorted(in_comment[pr]),
               "kep_readme": sorted(readme_refs[pr]),
               "pr_body_mentions_kep": [k for k in parsers.kep_mentions(text) if k in scope.KEPS],
               "cherry_pick_of": parsers.cherry_pick_sources(text)}
        # 백포트는 원본 PR의 연결을 물려받지만, 직접 연결과 섞지 않고 따로 표시한다
        row["direct"] = bool(row["issue_body"] or row["issue_comment"] or row["kep_readme"]
                             or row["pr_body_mentions_kep"])
        rows[pr] = row
    for pr, row in rows.items():
        row["via_backport_only"] = not row["direct"] and any(
            rows.get(src, {}).get("direct") for src in row["cherry_pick_of"])
    all_body_refs = set(in_body)
    return rows, {"issue_body_pr_refs": len(all_body_refs),
                  "issue_body_pr_refs_not_collected": sorted(all_body_refs - set(scope.PRS))}


def pr_comment_counts(d):
    """PR 응답이 말하는 댓글 수와 실제로 받은 수가 다른 것만."""
    mismatches = {}
    for pr in scope.PRS:
        item = d.items(f"PR{pr}")
        if not item:
            continue
        for field, key in (("comments", "comments"), ("review_comments", "review_comments")):
            got = len({c["id"] for c in d.items(f"PR{pr}-{key}")})
            if got != item[0][field]:
                mismatches[f"PR{pr}.{field}"] = {"reported": item[0][field], "collected_unique": got}
    return mismatches


def pr_releases(d):
    repo = make_repos(RAW)["kubernetes"]
    tags = sorted([f"v1.{m}.0" for m in scope.RELEASE_MINORS] + scope.GATE_CODE_TAGS,
                  key=lambda t: version_tuple(t)[0])
    tags = list(dict.fromkeys(tags))
    sections = {}
    for v in scope.CHANGELOG_VERSIONS:
        for pr, secs in parsers.changelog_pr_sections(d.file(f"CL-{v}") or "").items():
            sections.setdefault(pr, []).extend(secs)
    rows = {}
    for pr in scope.PRS:
        item = d.items(f"PR{pr}")
        row = {"changelog_sections": sorted(set(filter(None, sections.get(pr, [])))),
               "milestone": None, "base": None, "merged_at": None, "first_tag_containing": None}
        if item:
            p = item[0]
            row.update(milestone=(p.get("milestone") or {}).get("title"), base=p["base"]["ref"],
                       merged_at=p.get("merged_at"))
            if p.get("merged_at") and p.get("merge_commit_sha"):
                try:
                    row["first_tag_containing"] = next(
                        (t for t in tags if repo.is_ancestor(p["merge_commit_sha"], f"refs/tags/{t}")), None)
                except GitError as e:
                    row["ancestry_error"] = str(e)[:200]
        rows[pr] = row
    return rows


def gate_links(d):
    gates = sorted(k[len("GATE-"):] for k in d.targets if k.startswith("GATE-"))
    rows, conflicts = {}, []
    sources = {tag: "\n".join(filter(None, (d.file(f"CODE-{tag}-{Path(p).name}")
                                            for p in scope.GATE_CODE_PATHS)))
               for tag in scope.GATE_CODE_TAGS}
    for gate in gates:
        doc = d.file(f"GATE-{gate}")
        stages = doc_stages(doc) if doc else []
        row = {"doc": bool(doc), "code": {}}
        for tag, source in sources.items():
            in_code = code_state(parsers.gate_specs(source, gate), tag)
            row["code"][tag] = None if in_code is None else {"default": in_code[0], "locked": in_code[1]}
            in_doc = doc_state(stages, tag) if stages else None
            if in_code is not None and in_doc != in_code:
                conflicts.append({"gate": gate, "tag": tag,
                                  "code_default_locked": in_code, "doc_default_locked": in_doc})
        rows[gate] = row
    return rows, conflicts


def main():
    d = Data()
    by_type = defaultdict(Counter)
    for t in d.targets.values():
        by_type[t.get("source_type")][t["status"]] += 1

    log = RAW / "_state" / "requests.jsonl"
    calls = [json.loads(l) for l in log.read_text().splitlines()] if log.exists() else []

    ids = Counter(r["source_id"] for r in d.records)
    hashes = defaultdict(list)
    for r in d.records:
        if r["content_hash"]:
            hashes[r["content_hash"]].append(r)
    dup_groups = [g for g in hashes.values() if len(g) > 1]

    missing = defaultdict(Counter)
    for r in d.records:
        if r["collection_status"] != "collected":
            continue
        for field in ("published_at", "updated_at", "source_url", "license"):
            if r[field] is None:
                missing[field][r["source_type"]] += 1

    prs, pr_summary = pr_links(d)
    gates, conflicts = gate_links(d)
    report = {
        "targets": {k: dict(v) for k, v in sorted(by_type.items())},
        "not_collected": {k: {"status": t["status"], "reason": t.get("reason")}
                          for k, t in d.targets.items() if t["status"] != "collected"},
        "api_calls": {"total": len(calls), "by_status": dict(Counter(str(c["status"]) for c in calls)),
                      "authenticated": sum(c["authenticated"] for c in calls),
                      "first": calls[0]["ts"] if calls else None, "last": calls[-1]["ts"] if calls else None},
        "records": dict(Counter(r["source_type"] for r in d.records)),
        "duplicates": {"duplicate_source_ids": [k for k, v in ids.items() if v > 1],
                       "identical_content_groups": len(dup_groups),
                       "identical_content_extra_records": sum(len(g) - 1 for g in dup_groups),
                       "by_type": dict(Counter(g[0]["source_type"] for g in dup_groups))},
        "bot_comments": dict(Counter(r["source_type"] for r in d.records if r.get("author_is_bot"))),
        "empty_body": dict(Counter(r["source_type"] for r in d.records if r.get("body_chars") == 0)),
        "kep_issue": kep_issue_links(d),
        "pr_links": prs, "pr_link_summary": pr_summary,
        "pr_comment_count_mismatches": pr_comment_counts(d),
        "pr_release": pr_releases(d),
        "gates": gates, "gate_doc_code_conflicts": conflicts,
        "missing_fields": {k: dict(v) for k, v in missing.items()},
    }
    OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
