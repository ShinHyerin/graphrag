"""검토에서 정한 근거 구간과 AND/OR 묶음을 적용해 새 문항 파일과 검토표를 만든다 (채점 쪽 도구).

실행: python experiments/gold_passages/revise.py           # 적용 결과를 검사만 함
      python experiments/gold_passages/revise.py --write   # v5 문항 파일과 v3 검토표를 새로 만든다
무엇을 바꿀지는 research/evaluation/GOLD_REVISION_v3.json에 있다(git 제외). 이 코드에는 정답 내용을 적지 않는다.
새 근거는 만들지 않는다. v4에 있던 근거를 다시 묶거나 빼고 구간만 고친다.
"""
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVAL = ROOT / "research" / "evaluation"
PASSAGES = ROOT / "data" / "processed" / "e1" / "passages_v2.jsonl"
QUESTIONS_IN = EVAL / "PILOT_QUESTIONS_v4.jsonl"
REVISION = EVAL / "GOLD_REVISION_v3.json"
QUESTIONS_OUT = EVAL / "PILOT_QUESTIONS_v5.jsonl"
REVIEW_OUT = EVAL / "GOLD_PASSAGES_REVIEW_v3.md"


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").split("\n") if line]


def norm(text: str) -> str:
    return " ".join(text.split())


def cut(text: str, start: str, end: str) -> str:
    """본문에서 start부터 end까지. 없으면 실패시켜 구간을 지어내지 못하게 한다."""
    i = text.index(start)
    return norm(text[i:text.index(end, i) + len(end)])


def elements(rows):
    return [e for r in rows for e in r["gold"]["required_elements"]]


def redundant_groups(groups: list[set]) -> list:
    """다른 그룹을 통째로 포함하는 그룹은 OR 안에서 채점에 영향이 없으므로 구조 오류로 본다."""
    return [(i, j) for i, a in enumerate(groups) for j, b in enumerate(groups) if i != j and b <= a]


def revise(rows, passages, revision):
    index = {p["passage_id"]: p for p in passages}
    rows = copy.deepcopy(rows)
    removed = {}
    for element in elements(rows):
        eid = element["element_id"]
        entries = {s["passage_ids"][0]: s for g in element["evidence_groups"] for s in g}
        for pid, (start, end) in revision["spans"].get(eid, {}).items():
            if pid in entries:
                entries[pid]["span"] = cut(index[pid]["text"], start, end)
        if eid in revision["groups"]:
            groups = revision["groups"][eid]
            element["evidence_groups"] = [[copy.deepcopy(entries[pid]) for pid in g] for g in groups]
            removed[eid] = sorted(set(entries) - {pid for g in groups for pid in g})
        for group in element["evidence_groups"]:
            for s in group:
                pid = s["passage_ids"][0]
                assert norm(s["span"]) in norm(index[pid]["text"]), (eid, pid)
        assert not redundant_groups([{s["passage_ids"][0] for s in g} for g in element["evidence_groups"]]), eid
    return rows, removed


def cell(text: str) -> str:
    return text.replace("|", "\\|")


def review_markdown(rows, passages, revision, removed) -> str:
    index = {p["passage_id"]: p for p in passages}
    out = ["# 정답 passage 검토표 v3", "",
           "- 상태: **사용자 승인 대기** (`marked_pending_review`). v2 검토표는 그대로 보존한다.",
           "- 문항 파일: `PILOT_QUESTIONS_v5.jsonl`. 질문과 필수 요소의 주장은 바꾸지 않았다.",
           "- 판정 규칙: 그룹끼리는 **OR**, 그룹 안의 근거는 **AND** (평가 기준 5.1).",
           "- 단독 인정: 근거 하나가 주장 전체를 증명할 때만. 계획과 실제 반영을 구분한다.", "",
           "## 1. 판단이 갈릴 수 있는 곳", "",
           "| 항목 | 이 검토표의 선택 | 다른 선택 |", "|---|---|---|"]
    out += ["| " + " | ".join(cell(x) for x in row) + " |" for row in revision["decisions"]]
    out += ["", "## 2. 변경 이력", "",
            "| 정답 요소 | 기존 근거 | 발견한 문제 | 수정 내용 | 수정 근거 |", "|---|---|---|---|---|"]
    out += ["| " + " | ".join(cell(x) for x in row) + " |" for row in revision["history"]]
    out += ["", "제외한 passage:", ""]
    out += [f"- {eid}: " + (", ".join(f"`{p}`" for p in pids) or "없음 (묶음만 변경)") for eid, pids in removed.items()]
    out += ["", "## 3. 참고", ""] + [f"- {n}" for n in revision["notes"]]
    out += ["", "## 4. AND/OR 구조 확인", "",
            "`PILOT_QUESTIONS_v5.jsonl`의 `evidence_groups`가 아래 표의 그룹과 같다. 모든 구간이 해당 passage 본문에 있고, "
            "다른 그룹을 통째로 포함하는 불필요한 그룹은 없다.", "",
            "## 5. 검토표", "", "M1-E3, M3-E1, M3-E2, M6-E1, M6-E2a, M6-E3, M10-E1, M10-E2는 이번 검토 대상이 아니며 바꾸지 않았다.", ""]
    for row in rows:
        out += [f"### {row['id']}", "", f"> {row['input']['question_en']}", ""]
        for element in row["gold"]["required_elements"]:
            groups = element["evidence_groups"]
            out += [f"#### {element['element_id']}", "", element["claim_ko"], "",
                    "| 확인 | 그룹 | passage (줄) | 근거 구간 |", "|---|---|---|---|"]
            for n, group in enumerate(groups, 1):
                label = f"G{n}" + (" (AND)" if len(group) > 1 else "")
                for s in group:
                    pid = s["passage_ids"][0]
                    p = index[pid]
                    out.append(f"| [ ] | {label} | [{pid}]({s['url']}) (L{p['line_start']}–{p['line_end']}) | {cell(s['span'])} |")
            out.append("")
    return "\n".join(out) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    before, passages = read_jsonl(QUESTIONS_IN), read_jsonl(PASSAGES)
    revision = json.loads(REVISION.read_text(encoding="utf-8"))
    rows, removed = revise(before, passages, revision)
    for old, new in zip(elements(before), elements(rows)):
        shape = lambda e: [len(g) for g in e["evidence_groups"]]
        print(new["element_id"], shape(old), "->", shape(new), "removed", removed.get(new["element_id"], ""))
    if not args.write:
        return
    with QUESTIONS_OUT.open("x", encoding="utf-8") as f:  # 있으면 실패: 덮어쓰지 않는다
        f.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    with REVIEW_OUT.open("x", encoding="utf-8") as f:
        f.write(review_markdown(rows, passages, revision, removed))
    print("작성:", QUESTIONS_OUT.name, "/", REVIEW_OUT.name)


if __name__ == "__main__":
    main()
