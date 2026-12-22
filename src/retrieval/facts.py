"""템플릿이 돌려준 행을 C3 컨텍스트의 '사실 블록'으로 바꾼다.

사실 블록은 원문이 아니라서 근거 회수로는 세지 않고 예산만 쓴다. 그래서 한 사실을 한 줄로 짧게 적는다.
"""
from __future__ import annotations

from src.retrieval.filters import release_ord

HEADERS = {"T1": "Graph facts: KEP, issue, pull request, release",
           "T2": "Graph facts: feature gate stage and default by version",
           "T3": "Graph facts: relations between KEPs"}
SOURCE_KEYS = ("sources", "kep_sources", "issue_sources", "pr_sources", "other_sources")
VERBS = {"REPLACES": "replaces", "SEE_ALSO": "see also"}


def sources(row: dict) -> set:
    return {i for key in SOURCE_KEYS for i in (row.get(key) or [])}


def version(number: int, unnamed: int) -> str:
    """unnamed는 '패치를 적지 않음'을 뜻하는 값(시작은 0, 끝은 999)."""
    major, minor, patch = number // 1_000_000, number // 1000 % 1000, number % 1000
    return f"{major}.{minor}" if patch == unnamed else f"{major}.{minor}.{patch}"


def version_range(start: int, end: int | None) -> str:
    if end is None:  # 끝이 없는 것은 "지금도 유효"가 아니라 "종료 미확인"이다
        return f"{version(start, 0)} onward (end not confirmed)"
    if start == end:
        return version(start, unnamed=-1)
    first, last = version(start, 0), version(end, 999)
    return first if first == last else f"{first} to {last}"


def t1_lines(rows: list[dict]) -> dict:
    grouped: dict = {}
    for r in rows:
        found = grouped.setdefault((r["kep"], r["issue"], r["pr"]), {"releases": set(), "sources": set()})
        found["releases"] |= {r["release"]} - {None}
        found["sources"] |= sources(r)
    lines = {}
    for (kep, issue, pr), found in grouped.items():
        parts = [kep] + ([f"issue #{issue[1:]}"] if issue else []) + ([f"PR #{pr[2:]}"] if pr else [])
        if found["releases"]:
            parts.append("released in " + ", ".join(sorted(found["releases"], key=lambda t: (release_ord(t), t))))
        lines[" | ".join(parts)] = found["sources"]
    return lines


def t2_lines(rows: list[dict]) -> dict:
    lines: dict = {}
    for r in rows:
        line = (f"{r['gate']} | {version_range(r['from_ord'], r['to_ord'])} | {r['stage']} | "
                f"default {'on' if r['default_value'] else 'off'}")
        lines.setdefault(line, set()).update(sources(r))  # 문서와 코드가 같은 말을 하면 한 줄
    return lines


def t3_lines(rows: list[dict]) -> dict:
    lines: dict = {}
    for r in rows:
        if r["relation"]:
            line = f"{r['from_kep']} {VERBS[r['relation']]} {r['to_kep']}"
            lines.setdefault(line, set()).update(sources(r))
    return lines


def blocks(rows: dict[str, list], allowed: set) -> list[dict]:
    """rows: {'T1': [...], 'T2': [...], 'T3': [...]}. allowed: Tk까지 공개된 passage ID."""
    out = []
    for name, build in (("T1", t1_lines), ("T2", t2_lines), ("T3", t3_lines)):
        lines = build(rows.get(name, []))
        if lines:
            out.append({"type": "relation", "header": HEADERS[name], "text": "\n".join(lines),
                        "source_chunk_uids": sorted(set().union(*lines.values()) & allowed)})
    return out


def c3(results: list[tuple[dict, float]], rows: dict[str, list]) -> tuple[list, str | None]:
    """(결과, 대체 사유). 사실 블록을 앞에 두고, 후보 passage는 C1 순위·점수 그대로 뒤에 둔다."""
    candidates = {i for found in rows.values() for row in found for i in sources(row)}
    kept = [(p, score) for p, score in results if p["passage_id"] in candidates]
    if not kept:
        return results, "템플릿이 돌려준 출처가 없음"
    facts = blocks(rows, {p["passage_id"] for p, _ in results})
    return [(block, None) for block in facts] + kept, None
