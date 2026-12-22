"""정답 근거를 passage에 표시한다 (채점 쪽 도구. 검색 코드는 이 파일도 입력 파일도 쓰지 않는다).

실행: python experiments/gold_passages/mark.py           # 표시 결과와 같은 문구를 가진 다른 passage를 보여 줌
      python experiments/gold_passages/mark.py --write   # v4 문항 파일과 검토표를 새로 만든다
문항과 근거 구간은 research/evaluation/에 있다(git 제외). 이 코드에는 정답 내용을 적지 않는다.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVAL = ROOT / "research" / "evaluation"
PASSAGES = ROOT / "data" / "processed" / "e1" / "passages_v2.jsonl"
QUESTIONS_IN = EVAL / "PILOT_QUESTIONS_v2.jsonl"
SPANS = EVAL / "GOLD_SPANS_v2.json"
QUESTIONS_OUT = EVAL / "PILOT_QUESTIONS_v4.jsonl"
REVIEW_OUT = EVAL / "GOLD_PASSAGES_REVIEW_v2.md"


def norm(text: str) -> str:
    return " ".join(text.split())


def load():
    passages = [json.loads(line) for line in PASSAGES.read_text(encoding="utf-8").splitlines()]
    rows = [json.loads(line) for line in QUESTIONS_IN.read_text(encoding="utf-8").splitlines() if line]
    spec = json.loads(SPANS.read_text(encoding="utf-8"))
    return passages, rows, spec


def mark(passages, rows, spec):
    """근거마다 구간 전체가 들어 있는 passage를 찾는다. 못 찾은 것은 problems에 남긴다."""
    by_source: dict[str, list] = {}
    for p in passages:
        by_source.setdefault(p["source_id"], []).append(p)
    problems, used = [], set()
    for row in rows:
        for element in row["gold"]["required_elements"]:
            eid = element["element_id"]
            for group in element["evidence_groups"]:
                for s in group:
                    quote = spec["spans"].get(eid, {}).get(s["source_id"])
                    used.add((eid, s["source_id"]))
                    if not quote:
                        problems.append((eid, s["source_id"], "근거 구간 없음"))
                        continue
                    hits = [p for p in by_source.get(s["manifest_id"], []) if norm(quote) in norm(p["text"])]
                    # 같은 파일에 같은 문장이 여러 번 나오면, 근거로 적은 줄이 든 것만 이 근거로 삼는다
                    anchor = re.search(r"#L(\d+)$", s["url"])
                    if anchor and len(hits) > 1:
                        hits = [p for p in hits if p["line_start"] <= int(anchor.group(1)) <= p["line_end"]]
                    if len(hits) != 1:
                        problems.append((eid, s["source_id"], f"passage {len(hits)}개 (1개여야 함)"))
                        continue
                    s["passage_ids"] = [hits[0]["passage_id"]]
                    s["span"] = quote
                    s["passage_status"] = "marked_pending_review"
    extra = {(e, s) for e, v in spec["spans"].items() for s in v} - used
    problems += [(e, s, "문항에 없는 근거의 구간") for e, s in sorted(extra)]
    return problems


def duplicates(passages, rows):
    """표시한 구간과 같은 문구를 가진, 아직 근거가 아닌 passage."""
    found = []
    for row in rows:
        for element in row["gold"]["required_elements"]:
            entries = [s for g in element["evidence_groups"] for s in g]
            marked = {i for s in entries for i in s.get("passage_ids") or []}
            quotes = {norm(s["span"]) for s in entries if s.get("span")}
            for p in passages:
                if p["passage_id"] in marked:
                    continue
                hit = next((q for q in quotes if q in norm(p["text"])), None)
                if hit:
                    found.append((element["element_id"], p, hit))
    return found


def apply_additions(passages, rows, spec) -> list:
    """검토해서 인정하기로 한 같은 내용의 passage를 대체 근거로 붙인다."""
    index = {p["passage_id"]: p for p in passages}
    problems = []
    elements = {e["element_id"]: e for r in rows for e in r["gold"]["required_elements"]}
    for add in spec.get("same_content", []):
        p = index.get(add["passage_id"])
        if not p or norm(add["span"]) not in norm(p["text"]):
            problems.append((add["element_id"], add["passage_id"], "추가 근거의 구간이 passage에 없음"))
            continue
        # .md는 ?plain=1이 있어야 GitHub에서 줄 번호 링크가 동작한다
        url = p["source_url"]
        if "/blob/" in url:
            url += ("?plain=1" if url.endswith(".md") else "") + f"#L{p['line_start']}"
        elements[add["element_id"]]["evidence_groups"].append([{
            "source_id": p["passage_id"], "manifest_id": p["source_id"], "url": url,
            "identifier": p["header"], "version": f"published_at {p['published_at']}",
            "locator": add["reason"], "verification": "verified_raw", "span": add["span"],
            "passage_ids": [p["passage_id"]], "passage_status": "marked_pending_review",
            "added_by": "same_content_scan"}])
    return problems


def review_markdown(passages, rows) -> str:
    index = {p["passage_id"]: p for p in passages}
    lines = ["# 정답 passage 검토표", "",
             "- 상태: **검토 전**. 표시는 Claude가 했다. 평가 기준은 사람의 표시를 요구하므로 확인 뒤 `fixed`로 바꾼다.",
             "- 확인할 것: 각 구간만 읽고 요소의 주장이 성립하는가. 아니면 그 줄을 지우거나 구간을 고친다.",
             "- \"추가\"는 같은 내용 검색으로 새로 붙인 대체 근거다.", ""]
    for row in rows:
        lines += [f"## {row['id']}", ""]
        for element in row["gold"]["required_elements"]:
            lines += [f"### {element['element_id']}", "", element["claim_ko"], "",
                      "| 확인 | 구분 | passage (줄) | 근거 구간 |", "|---|---|---|---|"]
            for group in element["evidence_groups"]:
                for s in group:
                    for pid in s.get("passage_ids") or []:
                        p = index[pid]
                        kind = "추가" if s.get("added_by") else "기존"
                        span = s["span"].replace("|", "\\|")
                        lines.append(f"| [ ] | {kind} | [{pid}]({s['url']}) (L{p['line_start']}–{p['line_end']}) | {span} |")
            lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    passages, rows, spec = load()
    problems = mark(passages, rows, spec)
    problems += apply_additions(passages, rows, spec)
    entries = [s for r in rows for e in r["gold"]["required_elements"] for g in e["evidence_groups"] for s in g]
    print(f"근거 {len(entries)}건, 표시됨 {sum(bool(s.get('passage_ids')) for s in entries)}건, 문제 {len(problems)}건")
    for item in problems:
        print("  문제:", *item)
    dups = duplicates(passages, rows)
    print("같은 문구를 가진 미포함 passage:", len(dups))
    for eid, p, quote in dups:
        print(f"  {eid} {p['passage_id']} L{p['line_start']}-{p['line_end']} | {p['header'][:90]} | {quote[:60]}")
    if not args.write:
        return
    if problems:
        raise SystemExit("문제가 있어 쓰지 않음")
    payload = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    with QUESTIONS_OUT.open("x", encoding="utf-8") as f:  # 있으면 실패: 덮어쓰지 않는다
        f.write(payload)
    with REVIEW_OUT.open("x", encoding="utf-8") as f:
        f.write(review_markdown(passages, rows))
    print("작성:", QUESTIONS_OUT.name, hashlib.sha256(payload.encode()).hexdigest(), "/", REVIEW_OUT.name)


if __name__ == "__main__":
    main()
