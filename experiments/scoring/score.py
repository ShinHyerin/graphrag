"""실행 기록을 정답과 맞춰 본다. 검색 결과를 정답(gold)과 비교하는 코드다(평가 기준 1절).

실행: python -m experiments.scoring.score --questions <정답 JSONL> --runs <결과 JSONL>... --out <보고서 이름>
      <보고서 이름>.json 과 .md 를 만든다. 정답을 다루므로 검색 코드(src/)와 떨어진 곳에 둔다.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean, median

from src.embedding import embed_passages
from src.retrieval import context

ORDER = ("C1", "C2", "C3", "C4-1", "C4-2")
REFERENCE = ("M1", "M3", "M6", "M10")  # 평균은 참고로만 적는다. M2는 따로 본다(평가 기준 5.2)
FILTERED = ("C1", "C2")  # 후보에 없으면 어휘 불일치(LEX), 나머지는 링크 없음(NOLINK)
BASELINES = ("C1", "C2", "C3")


def squash(text: str) -> str:
    """줄바꿈 차이로 근거가 빠진 것처럼 보이지 않게 공백을 하나로."""
    return " ".join(text.split())


def in_context(source: dict, items: list[dict]) -> bool:
    """정답 passage의 원문에 근거 구간이 통째로 들어 있는가. 사실 블록은 원문이 아니다."""
    span, wanted = squash(source["span"]), set(source["passage_ids"])
    return any(i["contains_source_text"] and wanted & set(i["source_chunk_uids"]) and span in squash(i["text"])
               for i in items)


def satisfied(element: dict, has) -> bool:
    """그룹끼리는 OR, 그룹 안의 근거는 AND."""
    return any(all(has(s) for s in group) for group in element["evidence_groups"])


def linked(element: dict, ids: set) -> bool:
    return satisfied(element, lambda s: bool(ids & set(s["passage_ids"])))


def rank_of(source: dict, ranks: dict) -> float:
    return min((ranks.get(p, float("inf")) for p in source["passage_ids"]), default=float("inf"))


def needed_rank(element: dict, ranks: dict):
    """어느 한 그룹이 다 들어오려면 몇 위까지 필요한가. 후보에 없으면 None."""
    found = min(max(rank_of(s, ranks) for s in g) for g in element["evidence_groups"])
    return None if found == float("inf") else int(found)


def miss_cause(element: dict, items: list[dict], ranks: dict, method: str, passages: dict) -> str:
    """가장 높은 순위까지 온 그룹에서, 빠진 근거 중 가장 뒤에 있는 것의 원인(평가 기준 5.3)."""
    best = min(element["evidence_groups"], key=lambda g: max(rank_of(s, ranks) for s in g))
    source = max((s for s in best if not in_context(s, items)), key=lambda s: rank_of(s, ranks))
    if not source["passage_ids"]:
        return "NOT_COLLECTED"
    if not any(squash(source["span"]) in squash(passages[p]["text"]) for p in source["passage_ids"]):
        return "CHUNK"
    if rank_of(source, ranks) == float("inf"):
        return "LEX" if method in FILTERED else "NOLINK"
    return "BUDGET"


def token_precision(items: list[dict], elements: list[dict], offsets) -> float:
    """컨텍스트 토큰 중 온전히 들어온 근거 구간의 비율. 겹치는 구간은 한 번만 센다."""
    sources = [s for e in elements for g in e["evidence_groups"] for s in g]
    used, found = sum(i["tokens"] for i in items), 0
    for item in items:
        if not item["contains_source_text"]:
            continue
        text, spans = squash(item["text"]), []
        for s in sources:
            span = squash(s["span"])
            start = text.find(span)
            if start >= 0 and set(s["passage_ids"]) & set(item["source_chunk_uids"]):
                spans.append((start, start + len(span)))
        end = 0
        for start, stop in sorted(spans):
            if stop > end:
                found += len(offsets(text[max(start, end):stop]))
                end = stop
    return found / used if used else 0.0


def score(gold: dict, runs: dict, passages: dict, offsets) -> list[dict]:
    """gold: {문항: 필수 요소}. runs: {방법: (기록, {문항: 후보 순위})}."""
    c1 = runs.get("C1", ([], {}))[1]
    rows = []
    for method, (records, candidates) in runs.items():
        for r in records:
            elements = gold[r["query_id"]]
            ranks = {p: n for n, p in enumerate(candidates[r["query_id"]], 1)}
            c1_ranks = {p: n for n, p in enumerate(c1.get(r["query_id"], []), 1)}
            items = r["items"]
            cited = {i for item in items for i in item["source_chunk_uids"]}
            detail = []
            for e in elements:
                found = satisfied(e, lambda s: in_context(s, items))
                detail.append({"element_id": e["element_id"], "recovered": found, "linked": linked(e, cited),
                               "reachable": linked(e, set(ranks)),
                               "cause": None if found else miss_cause(e, items, ranks, method, passages),
                               "needed_rank": needed_rank(e, ranks), "c1_rank": needed_rank(e, c1_ranks)})
            recall = mean(d["recovered"] for d in detail)
            rows.append({"query_id": r["query_id"], "method": method, "budget": r["budget"],
                         "element_recall": recall, "all_elements": int(recall == 1),
                         "linked_recall": mean(d["linked"] for d in detail),
                         "token_precision": token_precision(items, elements, offsets),
                         "fallback": r["fallback_used"], "latency_ms": r["latency_ms"], "elements": detail})
    order = {m: n for n, m in enumerate(ORDER)}
    return sorted(rows, key=lambda r: (-r["budget"], r["query_id"], order.get(r["method"], len(order))))


def link_reach(rows: list[dict]) -> list[dict]:
    """C1~C3이 모두 놓친 요소를 C4가 회수했는지, 후보로는 닿았는지(평가 기준 5.2)."""
    by_key = {(r["budget"], r["query_id"], r["method"]): r for r in rows}
    out = []
    for budget, query in sorted({(r["budget"], r["query_id"]) for r in rows}, key=lambda k: (-k[0], k[1])):
        base = [by_key.get((budget, query, m)) for m in BASELINES]
        if not all(base):
            continue
        for n, element in enumerate(base[0]["elements"]):
            if any(r["elements"][n]["recovered"] for r in base):
                continue
            found = {m: by_key[budget, query, m]["elements"][n] for m in ("C4-1", "C4-2")
                     if (budget, query, m) in by_key}
            out.append({"budget": budget, "query_id": query, "element_id": element["element_id"],
                        **{m: {"recovered": d["recovered"], "reachable": d["reachable"]} for m, d in found.items()}})
    return out


def summary(rows: list[dict]) -> list[dict]:
    groups = defaultdict(list)
    for r in rows:
        groups[r["budget"], r["method"]].append(r)
    out = []
    for (budget, method), found in groups.items():
        reference = [r["element_recall"] for r in found if r["query_id"] in REFERENCE]
        out.append({"budget": budget, "method": method,
                    "mean_element_recall_M1_M3_M6_M10": mean(reference) if reference else None,
                    "M2_element_recall": next((r["element_recall"] for r in found if r["query_id"] == "M2"), None),
                    "fallbacks": sum(r["fallback"] for r in found),
                    "median_latency_ms": median(r["latency_ms"] for r in found)})
    return out


def markdown(rows: list[dict], reach: list[dict], totals: list[dict]) -> str:
    def number(value):
        return "-" if value is None else f"{value:.2f}"

    lines = ["# 채점 결과", "", "평균은 참고값이다. 유의성 검정과 우열 판정은 하지 않는다(평가 기준 5.2).", "",
             "## 문항 × 방법 × 예산", "",
             "| 예산 | 문항 | 방법 | element_recall | all | linked | token_precision | 대체 | 놓친 요소(원인, 필요 순위) |",
             "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        missed = ", ".join(f"{d['element_id']}({d['cause']}, {d['needed_rank'] or '-'})"
                           for d in r["elements"] if not d["recovered"])
        lines.append(f"| {r['budget']} | {r['query_id']} | {r['method']} | {number(r['element_recall'])} | "
                     f"{r['all_elements']} | {number(r['linked_recall'])} | {r['token_precision']:.3f} | "
                     f"{'예' if r['fallback'] else ''} | {missed} |")
    lines += ["", "## 참고 요약", "", "| 예산 | 방법 | 평균(M1·M3·M6·M10) | M2 | 대체 수 | 지연 중앙값(ms) |",
              "|---|---|---|---|---|---|"]
    lines += [f"| {t['budget']} | {t['method']} | {number(t['mean_element_recall_M1_M3_M6_M10'])} | "
              f"{number(t['M2_element_recall'])} | {t['fallbacks']} | {t['median_latency_ms']:.0f} |" for t in totals]
    lines += ["", "## 링크 도달 (C1~C3이 모두 놓친 요소)", "",
              "| 예산 | 문항 | 요소 | C4-1 회수 | C4-1 후보 | C4-2 회수 | C4-2 후보 |", "|---|---|---|---|---|---|---|"]
    for row in reach:
        cells = [("-" if m not in row else "예" if row[m][key] else "아니오")
                 for m in ("C4-1", "C4-2") for key in ("recovered", "reachable")]
        lines.append(f"| {row['budget']} | {row['query_id']} | {row['element_id']} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def lines_of(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").split("\n") if line]


def load_runs(paths: list[Path], questions: dict, corpus: str) -> dict:
    """다른 코퍼스나 다른 설정의 기록이 섞이면 채점하지 않는다."""
    runs: dict = {}
    for path in paths:
        records = lines_of(path)
        candidates = json.loads(path.with_suffix(".candidates.json").read_text(encoding="utf-8"))
        methods = {r["method"] for r in records}
        if len(methods) != 1 or methods & set(runs):
            raise SystemExit(f"한 파일에는 한 방법, 한 방법에는 한 파일이어야 함: {path.name}")
        if len({r["config_hash"] for r in records}) != 1 or {r["corpus_version"] for r in records} != {corpus}:
            raise SystemExit(f"설정이 섞였거나 코퍼스가 다름: {path.name}")
        keys = [(r["query_id"], r["budget"]) for r in records]
        wanted = {(q, b) for q in questions for b in {r["budget"] for r in records}}
        if len(keys) != len(set(keys)) or set(keys) != wanted:
            raise SystemExit(f"문항이 빠졌거나 겹침: {path.name}")
        if any(r["as_of"] != questions[r["query_id"]]["tk"] for r in records):
            raise SystemExit(f"Tk가 문항과 다름: {path.name}")
        runs[methods.pop()] = (records, candidates)
    return runs


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--questions", type=Path, required=True)
    parser.add_argument("--runs", type=Path, nargs="+", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    targets = [args.out.with_suffix(s) for s in (".json", ".md")]
    if any(t.exists() for t in targets):
        raise SystemExit(f"이미 있음: {args.out} (덮어쓰지 않는다)")
    questions = {row["id"]: {"tk": row["input"]["tk"]["value"], "elements": row["gold"]["required_elements"]}
                 for row in lines_of(args.questions)}
    passages = {p["passage_id"]: p for p in embed_passages.read_passages()}
    corpus = sha256(embed_passages.PASSAGES)
    runs = load_runs(args.runs, questions, corpus)
    rows = score({q: v["elements"] for q, v in questions.items()}, runs, passages, context.bge_offsets())
    reach, totals = link_reach(rows), summary(rows)
    report = {"questions_sha256": sha256(args.questions), "corpus_version": corpus,
              "config_hashes": {m: records[0]["config_hash"] for m, (records, _) in runs.items()},
              "rows": rows, "link_reach": reach, "summary": totals}
    for target, text in zip(targets, (json.dumps(report, ensure_ascii=False, indent=1) + "\n",
                                      markdown(rows, reach, totals))):
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("x", encoding="utf-8") as f:
            f.write(text)
    print(f"방법 {len(runs)}개, 행 {len(rows)}개 -> {targets[1]}")


if __name__ == "__main__":
    main()
