"""보조 지표: 사실 블록이 필수 요소를 말하는가. 주 지표(score.py의 element_recall)는 바꾸지 않는다.

실행: python -m experiments.scoring.fact_recall --questions <정답> --claims <기준표> --runs <결과>... --out <보고서>
E1 결과를 본 뒤 추가했다. 사실 블록을 넣는 방법(지금은 C3)만 값이 오를 수 있으므로 주 지표와 나란히만 적는다.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from statistics import mean

from experiments.scoring import score
from src.embedding import embed_passages

LINE = re.compile(r"^(?P<gate>\w+) \| (?P<start>[\d.]+)(?: to (?P<end>[\d.]+)|(?P<open> onward \(end not confirmed\)))?"
                  r" \| (?P<stage>\w+) \| default (?P<default>on|off)$")


def bounds(start: str, end: str | None, is_open: bool) -> tuple:
    """facts.py가 쓴 버전 표기를 (시작, 끝)으로. 패치가 없으면 시작은 .0, 끝은 그 마이너의 모든 패치."""
    parts = lambda text: tuple(int(x) for x in text.split("."))
    first, last = parts(start), parts(end or start)
    return (*first, 0)[:3], None if is_open else (*last, 999)[:3]


def statements(items: list[dict], claim: dict) -> list[tuple[str, str]]:
    """claim의 게이트와 버전에 대해 사실 블록이 말하는 (단계, 기본값). 예산에 잘린 줄은 맞지 않아 빠진다."""
    version = tuple(int(x) for x in claim["version"].split("."))
    found = []
    for item in items:
        if item["contains_source_text"]:
            continue
        for line in item["text"].split("\n"):
            m = LINE.match(line)
            if m and m["gate"] == claim["gate"]:
                first, last = bounds(m["start"], m["end"], bool(m["open"]))
                if first <= version and (last is None or version <= last):
                    found.append((m["stage"], m["default"]))
    return found


def judge(items: list[dict], claim: dict) -> str:
    """yes / no / conflict. 같은 버전에 다른 값을 말하는 줄이 함께 있으면 답으로 인정하지 않는다."""
    def agrees(stage, default):
        return default == claim["default"] and claim["stage"] in (None, stage)

    results = {agrees(*s) for s in statements(items, claim)}
    return "no" if not results or results == {False} else "conflict" if len(results) == 2 else "yes"


def evaluate(gold: dict, claims: dict, runs: dict) -> list[dict]:
    rows = []
    for method, (records, _) in runs.items():
        for r in records:
            detail = []
            for e in gold[r["query_id"]]:
                text = score.satisfied(e, lambda s: score.in_context(s, r["items"]))
                claim = claims.get(e["element_id"])
                detail.append({"element_id": e["element_id"], "text": text,
                               "fact": judge(r["items"], claim) if claim else "not_applicable"})
            rows.append({"query_id": r["query_id"], "method": method, "budget": r["budget"],
                         "element_recall": mean(d["text"] for d in detail),
                         "fact_recall": mean(d["fact"] == "yes" for d in detail),
                         "text_or_fact_recall": mean(d["text"] or d["fact"] == "yes" for d in detail),
                         "elements": detail})
    order = {m: n for n, m in enumerate(score.ORDER)}
    return sorted(rows, key=lambda r: (-r["budget"], r["query_id"], order.get(r["method"], len(order))))


def markdown(rows: list[dict], applicable: int, total: int) -> str:
    keys = ("element_recall", "fact_recall", "text_or_fact_recall")
    lines = ["# 보조 지표: 사실 블록 회수", "",
             f"E1 결과를 본 뒤 추가한 지표다. 필수 요소 {total}개 중 사실 블록으로 답할 수 있는 것은 {applicable}개다.",
             "주 지표는 element_recall이며, 이 표로 방법의 우열을 판정하지 않는다.", "",
             "## 평균 (M1·M3·M6·M10, 참고값)", "", "| 예산 | 방법 | 원문(주 지표) | 사실 | 원문 또는 사실 |", "|---|---|---|---|---|"]
    for budget, method in dict.fromkeys((r["budget"], r["method"]) for r in rows):
        found = [r for r in rows if (r["budget"], r["method"]) == (budget, method) and r["query_id"] in score.REFERENCE]
        if found:
            lines.append(f"| {budget} | {method} | " + " | ".join(f"{mean(r[k] for r in found):.2f}" for k in keys) + " |")
    lines += ["", "## 문항별", "", "| 예산 | 문항 | 방법 | 원문 | 사실 | 원문 또는 사실 | 사실로만 회수 | 값이 충돌 |",
              "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        only = ", ".join(d["element_id"] for d in r["elements"] if d["fact"] == "yes" and not d["text"])
        clash = ", ".join(d["element_id"] for d in r["elements"] if d["fact"] == "conflict")
        lines.append(f"| {r['budget']} | {r['query_id']} | {r['method']} | " + " | ".join(f"{r[k]:.2f}" for k in keys)
                     + f" | {only} | {clash} |")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--questions", type=Path, required=True)
    parser.add_argument("--claims", type=Path, required=True)
    parser.add_argument("--runs", type=Path, nargs="+", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    targets = [args.out.with_suffix(s) for s in (".json", ".md")]
    if any(t.exists() for t in targets):
        raise SystemExit(f"이미 있음: {args.out} (덮어쓰지 않는다)")
    questions = {row["id"]: {"tk": row["input"]["tk"]["value"], "elements": row["gold"]["required_elements"]}
                 for row in score.lines_of(args.questions)}
    gold = {q: v["elements"] for q, v in questions.items()}
    claims = json.loads(args.claims.read_text(encoding="utf-8"))["claims"]
    names = {e["element_id"] for elements in gold.values() for e in elements}
    if set(claims) - names:
        raise SystemExit(f"문항에 없는 요소: {sorted(set(claims) - names)}")
    runs = score.load_runs(args.runs, questions, score.sha256(embed_passages.PASSAGES))
    rows = evaluate(gold, claims, runs)
    report = {"questions_sha256": score.sha256(args.questions), "claims_sha256": score.sha256(args.claims),
              "config_hashes": {m: records[0]["config_hash"] for m, (records, _) in runs.items()}, "rows": rows}
    for target, text in zip(targets, (json.dumps(report, ensure_ascii=False, indent=1) + "\n",
                                      markdown(rows, len(claims), len(names)))):
        with target.open("x", encoding="utf-8") as f:
            f.write(text)
    print(f"행 {len(rows)}개 -> {targets[1]}")


if __name__ == "__main__":
    main()
