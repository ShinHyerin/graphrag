"""E3 채점과 판정(설계 5절). 정답을 읽는 코드는 여기뿐이다.

실행: python -m experiments.e3.analyze --runs <폴더>   (폴더에 report.json, report.md를 만든다)
회수 판정은 E1·E2의 채점 코드를 그대로 쓴다.
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from statistics import mean

import numpy as np

from experiments.e2.corpus import lines
from experiments.e3 import config
from experiments.scoring import score
from src.retrieval import context, filters, hops

STEPS = (("C5", "C1", "그래프 순위를 더하면 기존 RAG보다 근거를 더 회수했다"),
         ("C5", "C2J", "같은 링크를 메타데이터로 쓴 것보다도 더 회수했다"),
         ("C5", "C4-2", "후보만 좁히는 고정 홉 확장보다 더 회수했다"))
NOT_FOUND = "차이를 검출하지 못했다"
CEILING = 0.9


def interval(differences: list[float]) -> tuple[float, float]:
    """문항 단위 부트스트랩의 95% 백분위 구간. 주 분석은 KEP 하나에 문항 하나라 문항이 곧 묶음이다."""
    values = np.array(differences)
    rng = np.random.default_rng(config.SEED)
    means = values[rng.integers(0, len(values), (config.BOOTSTRAP, len(values)))].mean(axis=1)
    return tuple(float(x) for x in np.percentile(means, (2.5, 97.5)))


def compare(recall: dict, a: str, b: str, ids: list[str]) -> dict:
    differences = [recall[a][i] - recall[b][i] for i in ids]
    low, high = interval(differences)
    return {"a": a, "b": b, "n": len(ids), "difference": mean(differences), "low": low, "high": high,
            "a_better": sum(d > 0 for d in differences), "b_better": sum(d < 0 for d in differences)}


def verdict(recall: dict, ids: list[str]) -> list[dict]:
    """정한 순서대로 본다. 지지되지 않으면 그 뒤는 수치만 남기고 판정하지 않는다."""
    if len(ids) < config.MAIN_MIN:
        raise config.Stop(f"주 분석 문항이 {len(ids)}개뿐")
    out, going = [], True
    for a, b, claim in STEPS:
        found = compare(recall, a, b, ids)
        if not going:
            found["verdict"] = "판정하지 않음 (앞 단계에서 멈춤)"
        elif found["low"] > 0:
            found["verdict"] = claim
        else:
            found["verdict"] = f"반대 결과: {b}가 {a}보다 더 회수했다" if found["high"] < 0 else NOT_FOUND
            going = False
        out.append(found)
    return out


def labels(row: dict, projection, passages: dict) -> dict:
    """문항을 고정한 뒤 붙이는 표시. 고르거나 빼는 데 쓰지 않는다."""
    elements = row["gold"]["required_elements"]
    ids = [[p for g in e["evidence_groups"] for s in g for p in s["passage_ids"]] for e in elements]
    near = projection.nodes_within(ids[0], 2)
    last = [{"header": passages[p]["header"], "text": passages[p]["text"]} for p in ids[-1]]
    return {"path_in_graph": bool(near & {u for p in ids[-1] for u in projection.owners.get(p, ())}),
            "lexical_overlap": any(filters.mentions(p, row["input"]["template_inputs"]["terms"]) for p in last)}


def knocked(path: Path, gold: dict, groups: dict) -> list[dict]:
    """groups: {이름: [문항]}. 묶음마다 반복별 평균 회수율의 평균과 범위를 낸다."""
    values = defaultdict(list)
    for r in lines(path):
        elements = gold[r["query_id"]]
        found = mean(score.satisfied(e, lambda s: score.in_context(s, r["items"])) for e in elements)
        for name, ids in groups.items():
            if r["query_id"] in ids:
                values[name, r["rate"], r["method"], r["repeat"]].append(found)
    out = []
    for name, rate, method in sorted({k[:3] for k in values}, key=lambda k: (list(groups).index(k[0]), k[1], k[2])):
        repeats = [mean(v) for k, v in values.items() if k[:3] == (name, rate, method)]
        out.append({"group": name, "rate": rate, "method": method, "repeats": len(repeats), "mean": mean(repeats),
                    "min": min(repeats), "max": max(repeats)})
    return out


def report(questions: list[dict], runs: dict, passages: dict, graph: dict, offsets, knockout: Path | None = None) -> dict:
    gold = {q["id"]: q["gold"]["required_elements"] for q in questions}
    kinds = {q["id"]: q["kind"] for q in questions}
    ids = [q["id"] for q in questions if q["kind"] in config.TARGET]
    if len({q["cluster"] for q in questions if q["kind"] in config.TARGET}) != len(ids):
        raise config.Stop("주 분석에 같은 KEP의 문항이 둘 이상 있음")
    rows = score.score(gold, runs, passages, offsets)
    projection = hops.Projection(graph, config.TK)
    marks = {q["id"]: {**q.get("labels", {}), **labels(q, projection, passages)} for q in questions}
    for i, mark in marks.items():  # C2J의 필터가 필수 근거를 모두 남겼는지(보완 6절)
        found = set(runs["C2J"][1][i])
        mark["c2j_kept"] = all(score.linked(e, found) for e in gold[i])

    def table(budget, group):
        return {m: mean(r["element_recall"] for r in rows if r["budget"] == budget and r["method"] == m and r["query_id"] in group)
                for m in runs} if group else {}

    recall = {m: {r["query_id"]: r["element_recall"] for r in rows if r["method"] == m and r["budget"] == config.MAIN_BUDGET}
              for m in runs}
    groups = {"주 분석": ids, **{f"유형 {k}": [i for i in kinds if kinds[i] == k] for k in "FRKTS"},
              **{f"{name} {yes if value else no}": [i for i in ids if marks[i].get(key) is value]
                 for key, name, yes, no in (("path_in_graph", "정답 경로", "있음", "없음"),
                                            ("lexical_overlap", "어휘 겹침", "있음", "없음"),
                                            ("c2j_kept", "C2J 근거", "남김", "빠짐"),
                                            ("gate_doc_differs", "게이트 문서와", "다름", "같음"),
                                            ("not_implemented", "KEP", "구현 전", "구현됨")) for value in (True, False)}}
    main = [r for r in rows if r["query_id"] in ids]
    kept = [i for i in ids if marks[i]["c2j_kept"]]
    return {"verdict": verdict(recall, ids), "ceiling": mean(recall["C1"][i] for i in ids) > CEILING,
            "c2j_kept": compare(recall, "C5", "C2J", kept) if kept else None,  # 수치만 적고 판정하지 않는다
            "recall": {b: {name: {"n": len(g), **table(b, g)} for name, g in groups.items()} for b in (4000, 2000)},
            "all_elements": {m: sum(r["all_elements"] for r in main if r["method"] == m and r["budget"] == config.MAIN_BUDGET) for m in runs},
            "token_precision": {m: mean(r["token_precision"] for r in main if r["method"] == m and r["budget"] == config.MAIN_BUDGET) for m in runs},
            "fallbacks": {m: sum(r["fallback"] for r in main if r["method"] == m and r["budget"] == config.MAIN_BUDGET) for m in runs},
            "knockout": knocked(knockout, gold, {"주 분석": ids, **{f"유형 {k}": [i for i in kinds if kinds[i] == k] for k in "FRKT"}})
            if knockout and knockout.exists() else [],
            "labels": marks, "rows": rows}


def markdown(result: dict) -> str:
    methods = list(result["token_precision"])
    out = ["# E3 결과", "", "## 판정 (4,000토큰, 정한 순서)", "", "| 비교 | 차이 | 95% 구간 | 앞이 나음 : 뒤가 나음 | 판정 |", "|---|---|---|---|---|"]
    out += [f"| {v['a']} − {v['b']} | {v['difference']:+.3f} | [{v['low']:+.3f}, {v['high']:+.3f}] | {v['a_better']} : {v['b_better']} (n={v['n']}) | {v['verdict']} |"
            for v in result["verdict"]]
    if result["c2j_kept"]:
        v = result["c2j_kept"]
        out += ["", f"C2J가 근거를 남긴 문항만 본 C5 − C2J: {v['difference']:+.3f} [{v['low']:+.3f}, {v['high']:+.3f}] (n={v['n']}, 판정하지 않음)"]
    if result["ceiling"]:
        out += ["", f"C1의 평균 회수율이 {CEILING}을 넘는다. 문항이 쉬워 비교할 여지가 적었다."]
    for budget, groups in result["recall"].items():
        out += ["", f"## 회수율 ({budget}토큰)", "", "| 묶음 | n | " + " | ".join(methods) + " |", "|---" * (len(methods) + 2) + "|"]
        out += [f"| {name} | {g['n']} | " + " | ".join(f"{g[m]:.2f}" if m in g else "-" for m in methods) + " |" for name, g in groups.items()]
    if result["knockout"]:
        out += ["", "## 링크를 끊었을 때 (4,000토큰)", "", "| 묶음 | 끊은 비율 | 방법 | 평균 | 최소~최대 |", "|---|---|---|---|---|"]
        out += [f"| {k['group']} | {k['rate']:.0%} | {k['method']} | {k['mean']:.2f} | {k['min']:.2f}~{k['max']:.2f} |" for k in result["knockout"]]
    return "\n".join(out) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=Path, required=True)
    args = parser.parse_args()
    config.check_rules()
    for path, manifest in ((config.QUESTIONS, "e3_questions.sha256"),
                           (config.E3.passages, "e3_passages.sha256"), (config.E3.graph, "e3_graph.sha256")):
        config.check_fixed(path, manifest)
    questions = lines(config.QUESTIONS)
    checked = {q["id"]: {"tk": q["input"]["tk"]["value"]} for q in questions}
    paths = sorted(p for p in args.runs.glob("*.jsonl") if p.name != "knockout.jsonl")
    runs = score.load_runs(paths, checked, score.sha256(config.E3.passages))
    result = report(questions, runs, {p["passage_id"]: p for p in lines(config.E3.passages)},
                    json.loads(config.E3.graph.read_text(encoding="utf-8")), context.bge_offsets(), args.runs / "knockout.jsonl")
    for name, text in (("report.json", json.dumps(result, ensure_ascii=False, indent=1) + "\n"), ("report.md", markdown(result))):
        with (args.runs / name).open("x", encoding="utf-8") as f:
            f.write(text)
    print(markdown(result))


if __name__ == "__main__":
    main()
