"""E3 탐색적 진단(사후 분석): 링크를 40% 끊어도 C5의 회수율이 그대로인 이유를 본다.

결과를 본 뒤의 분석이라 판정에 쓰지 않는다. 기존 코드는 고치지 않고 함수만 가져다 쓴다.
저장된 결과를 먼저 쓰고, 경로가 필요한 문항만 같은 설정으로 메모리에서 다시 계산한다.
다시 계산한 값이 저장본과 다르면 그 자리에서 멈춘다.

실행: python experiments/e3/diagnostics/diagnose.py <상세 저장 파일(research/ 아래)>
화면에는 정답, 문항 문장, passage ID를 내지 않는다.
"""
import json
import random
import sys
from collections import Counter, deque
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from experiments.e2 import corpus as shared  # noqa: E402
from experiments.e3 import config, methods, run  # noqa: E402
from experiments.scoring import score  # noqa: E402
from src.retrieval import context, hops, hybrid, run_c1  # noqa: E402

RUN = config.OUT / "runs" / "e3_20261223"
MAIN_KINDS = ("F", "R", "K")
COMPARED = ("C5", "C4-1", "C2J+PPR", "C4-2+PPR")


def read(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").split("\n") if x]


def stop(message):
    raise SystemExit("중단: " + message)


# ---------- 그래프를 C5가 보는 모양으로 ----------
def cited(graph):
    """INCLUDED_IN이 PR에 붙여 준 CHANGELOG passage. knock_out은 이것도 함께 지운다."""
    out = {}
    for e in graph["edges"]:
        if e["type"] == "INCLUDED_IN":
            out.setdefault(e["from"], set()).update(e["source_ids"])
    return out


class View:
    """노드와 passage를 이은 그래프. PageRank가 만드는 것과 같은 연결에 관계 이름표만 더한다."""

    def __init__(self, graph, corpus_ids):
        self.projection = hops.Projection(graph, config.TK)
        self.labels = {}
        for e in graph["edges"]:
            if e["from"] in self.projection.sources and e["to"] in self.projection.sources and e["from"] != e["to"]:
                self.labels.setdefault(frozenset((e["from"], e["to"])), set()).add(e["type"])
        self.member = {(uid, p) for uid, found in self.projection.sources.items() for p in found if p in corpus_ids}
        self.owners = {}
        for uid, p in self.member:
            self.owners.setdefault(p, set()).add(uid)
        self.passages = {}
        for uid, p in self.member:
            self.passages.setdefault(uid, set()).add(p)
        self.type_of = {n["uid"]: kind for kind, rows in graph["nodes"].items() for n in rows}

    def near(self, x):
        if x.startswith("p:"):
            return sorted(self.owners.get(x[2:], ()))
        return sorted(self.projection.neighbors.get(x, ())) + sorted("p:" + p for p in self.passages.get(x, ()))


def cuttable(a, b, view, full_cited):
    """이 연결이 링크 끊기로 사라질 수 있는가(설계가 정한 관계, 또는 INCLUDED_IN이 붙인 소속)."""
    if a.startswith("p:") or b.startswith("p:"):
        passage, uid = (a[2:], b) if a.startswith("p:") else (b[2:], a)
        return passage in full_cited.get(uid, ())
    return view.labels[frozenset((a, b))] <= set(methods.CUT_TYPES)


def shortest(view, seeds, target, allowed=lambda a, b: True):
    """seed passage들에서 target passage까지의 가장 짧은 경로."""
    start = ["p:" + s for s in seeds]
    came = {s: None for s in start}
    queue = deque(start)
    while queue:
        x = queue.popleft()
        if x == "p:" + target:
            path = [x]
            while came[path[-1]] is not None:
                path.append(came[path[-1]])
            return path[::-1]
        for y in view.near(x):
            if y not in came and allowed(x, y):
                came[y] = x
                queue.append(y)
    return None


def describe(view, path, seeds):
    """passage ID 없이 경로를 적는다: 노드 유형과 관계 이름만."""
    if path is None:
        return "경로 없음"
    out = [f"seed{seeds.index(path[0][2:]) + 1}"]
    for a, b in zip(path, path[1:]):
        if not a.startswith("p:") and not b.startswith("p:"):
            out.append("-" + "/".join(sorted(view.labels[frozenset((a, b))])) + "-")
        if b.startswith("p:"):
            out.append("→ 근거" if b == path[-1] else "→ 공유 passage")
        else:
            out.append(f"[{view.type_of[b]}]")
    return " ".join(out)


def intact(view, path):
    """원래 경로의 연결이 이 그래프에 모두 남아 있는가."""
    return all(b in view.near(a) for a, b in zip(path, path[1:]))


def uncut_share(rank, view, full_cited, seeds, target):
    """PPR 점수 가운데 끊을 수 있는 연결을 한 번도 지나지 않은 걸음의 몫. 같은 계산을 둘로 나눈 것이다."""
    names = {i: n for n, i in rank.at.items()}
    keep = np.array([not cuttable(names[a], names[b], view, full_cited) for a, b in zip(rank.start, rank.end)])
    restart = np.zeros(len(rank.at))
    inside = [rank.at["p:" + s] for s in seeds if "p:" + s in rank.at]
    restart[inside] = 1 / len(inside)
    found = []
    for mask in (np.ones(len(keep), bool), keep):
        value = restart.copy()
        for _ in range(200):
            moved = np.bincount(rank.end, weights=(value / rank.degree)[rank.start] * mask, minlength=len(value))
            value = (1 - config.DAMPING) * restart + config.DAMPING * moved
        found.append(value[rank.at["p:" + target]] if "p:" + target in rank.at else 0.0)
    return float(found[1] / found[0]) if found[0] else None


def ppr_place(rank, results, seeds, target):
    scores = rank.scores(seeds)
    place = {p["passage_id"]: i for i, (p, _) in enumerate(results)}
    order = sorted((i for i in scores if i in place), key=lambda i: (-scores[i], place[i]))
    return order.index(target) + 1 if target in order else None


def position(ranked, target):
    ids = [p["passage_id"] for p, _ in ranked]
    return ids.index(target) + 1 if target in ids else None


# ---------- 1. 저장된 결과만 쓰는 비교 ----------
def same_results(report, questions, ids_by_kind):
    """C5, C4-1, C2J+PPR, C4-2+PPR이 문항·요소 단위로 같은가."""
    rows = {(r["method"], r["budget"], r["query_id"]): r for r in report["rows"]}
    records = {m: {(r["query_id"], r["budget"]): r for r in read(RUN / f"{m}.jsonl")} for m in COMPARED}
    candidates = {m: json.loads((RUN / f"{m}.candidates.json").read_text(encoding="utf-8"))
                  for m in (*COMPARED, "C1", "C2J", "C4-2")}
    out = {}
    for name, ids in ids_by_kind.items():
        for budget in (4000, 2000):
            for other in COMPARED[1:]:
                pairs = [(a, b) for i in ids for a, b in zip(rows["C5", budget, i]["elements"], rows[other, budget, i]["elements"])]
                out[f"{name} {budget} C5 vs {other}"] = {
                    "요소": len(pairs),
                    "회수 여부 다름": sum(a["recovered"] != b["recovered"] for a, b in pairs),
                    "둘 다 회수": sum(a["recovered"] and b["recovered"] for a, b in pairs),
                    "필요 순위 다름": sum(a["needed_rank"] != b["needed_rank"] for a, b in pairs),
                    "컨텍스트가 같은 문항": sum([x["source_chunk_uids"] for x in records["C5"][i, budget]["items"]]
                                       == [x["source_chunk_uids"] for x in records[other][i, budget]["items"]] for i in ids),
                    "문항": len(ids)}
    # PPR 변형은 C5의 순서에서 후보 밖을 뺀 것이다. 저장본으로 확인한다
    for variant, base in (("C2J+PPR", "C2J"), ("C4-2+PPR", "C4-2")):
        every = list(questions)
        out[f"{variant} = C5 순서 ∩ {base} 후보"] = sum(
            candidates[variant][i] == [p for p in candidates["C5"][i] if p in set(candidates[base][i])] for i in every)
        out[f"{variant}: C5의 4000 컨텍스트 중 {base} 후보 밖 passage"] = sum(
            sum(x["source_chunk_uids"][0] not in set(candidates[base][i]) for x in records["C5"][i, 4000]["items"]) for i in every)
    out["C4-1 = C1 순서에서 고른 것"] = sum(
        candidates["C4-1"][i] == [p for p in candidates["C1"][i] if p in set(candidates["C4-1"][i])] for i in questions)
    return out


def knockout_changes(report, questions, main_ids):
    """저장된 링크 끊기 기록: 전체 그래프의 C5와 요소 단위로 달라진 것. 평균이 같아도 서로 상쇄됐을 수 있다."""
    full = {r["query_id"]: [e["recovered"] for e in r["elements"]] for r in report["rows"]
            if r["method"] == "C5" and r["budget"] == 4000}
    changes = {}
    for r in read(RUN / "knockout.jsonl"):
        if r["method"] != "C5" or r["query_id"] not in main_ids:
            continue
        now = [score.satisfied(e, lambda s: score.in_context(s, r["items"]))
               for e in questions[r["query_id"]]["gold"]["required_elements"]]
        t = changes.setdefault((r["rate"], r["repeat"]), Counter())
        t["lost"] += sum(a and not b for a, b in zip(full[r["query_id"]], now))
        t["new"] += sum(b and not a for a, b in zip(full[r["query_id"]], now))
    return {f"{rate:.0%}": {k: [min(c[k] for (x, _), c in changes.items() if x == rate),
                                max(c[k] for (x, _), c in changes.items() if x == rate),
                                sum(c[k] for (x, _), c in changes.items() if x == rate)] for k in ("lost", "new")}
            for rate in config.KNOCKOUT_RATES}


# ---------- 2. 링크 끊기가 실제로 적용됐는지 ----------
def replay(graph):
    """run.knockout과 같은 시드, 같은 순서로 끊은 그래프를 다시 만든다(난수는 knock_out만 쓴다)."""
    rng = random.Random(config.SEED)
    for rate in config.KNOCKOUT_RATES:
        for repeat in range(config.KNOCKOUT_REPEATS):
            yield rate, repeat, methods.knock_out(graph, rate, rng)


def application(graph, trials, corpus_ids):
    base = View(graph, corpus_ids)
    base_names = sum(len(v) for v in methods.Links(graph, config.TK).names.values())
    keys = lambda g: Counter((e["type"], e["from"], e["to"]) for e in g["edges"])
    visible_types = lambda g, v: Counter(e["type"] for e in g["edges"] if e["from"] in v.projection.sources and e["to"] in v.projection.sources)
    total = Counter(e["type"] for e in graph["edges"])
    found = {}
    for rate, repeat, cut in trials:
        view = View(cut, corpus_ids)
        removed = keys(graph) - keys(cut)
        by_type = Counter(t for (t, _, _), n in removed.items() for _ in range(n))
        if set(by_type) - set(methods.CUT_TYPES) or any(by_type[t] != round(rate * total[t]) for t in methods.CUT_TYPES):
            stop(f"지운 관계 수가 설계와 다름: {rate} {repeat} {dict(by_type)}")
        row = {f"관계 {t}": n for t, n in visible_types(cut, view).items()}
        row |= {"C5 노드-노드 연결": len(view.labels), "C5 노드-passage 연결": len(view.member),
                "C2J 물려받은 이름": sum(len(v) for v in methods.Links(cut, config.TK).names.values()),
                "지웠지만 두 노드가 여전히 직접 이어진 관계": sum(n for (t, a, b), n in removed.items() if b in view.projection.neighbors.get(a, ()))}
        found.setdefault(rate, []).append(row)
    before = {f"관계 {t}": n for t, n in visible_types(graph, base).items()}
    before |= {"C5 노드-노드 연결": len(base.labels), "C5 노드-passage 연결": len(base.member), "C2J 물려받은 이름": base_names,
               "지웠지만 두 노드가 여전히 직접 이어진 관계": 0}
    summary = {}
    for name in before:
        summary[name] = {"전": before[name]}
        for rate, rows in found.items():
            values = [r.get(name, 0) for r in rows]
            summary[name][f"{rate:.0%}"] = [min(values), round(sum(values) / len(values), 1), max(values)]
    return summary


# ---------- 3. 이득 추적 ----------
def main(detail_path):
    config.check_rules()
    for path, manifest in ((config.QUESTIONS, "e3_questions.sha256"), (config.E3.passages, "e3_passages.sha256"),
                           (config.E3.graph, "e3_graph.sha256")):
        config.check_fixed(path, manifest)
    questions = {q["id"]: q for q in read(config.QUESTIONS)}
    report = json.loads((RUN / "report.json").read_text(encoding="utf-8"))
    main_ids = [i for i, q in questions.items() if q["kind"] in MAIN_KINDS]
    side_ids = [i for i in questions if i not in main_ids]
    rec = {(r["method"], r["query_id"]): r["elements"] for r in report["rows"] if r["budget"] == 4000}
    gains = [(i, n) for i in main_ids for n, (a, b) in enumerate(zip(rec["C5", i], rec["C1", i])) if a["recovered"] and not b["recovered"]]
    lost = sum(b["recovered"] and not a["recovered"] for i in main_ids for a, b in zip(rec["C5", i], rec["C1", i]))

    with shared.use(config.E3):
        passages, vectors, meta = run_c1.load_corpus()
    graph, _ = run.load_graph()
    corpus_ids = {p["passage_id"] for p in passages if p["published_at"] <= config.TK}
    trials = list(replay(graph))
    result = {"gains": len(gains), "lost": lost,
              "same": same_results(report, questions, {"주": main_ids, "보조": side_ids}),
              "knockout_changes": knockout_changes(report, questions, main_ids),
              "application": application(graph, trials, corpus_ids)}

    stored = {(r["query_id"], r["method"], r["rate"], r["repeat"]): r["items"] for r in read(RUN / "knockout.jsonl")}
    full = {m: {r["query_id"]: r["items"] for r in read(RUN / f"{m}.jsonl") if r["budget"] == 4000} for m in ("C1", "C5", "C2J")}
    ranked = {m: json.loads((RUN / f"{m}.candidates.json").read_text(encoding="utf-8")) for m in ("C1", "C5", "C2J")}
    encode, offsets = run.encoder(meta), context.bge_offsets()
    queries = {q["query_id"]: q for q in run_c1.load_queries(config.QUESTIONS)}
    ids = [p["passage_id"] for p in passages]
    rank = methods.PageRank(graph, config.TK, [p["passage_id"] for p in passages if p["published_at"] <= config.TK])
    links = methods.Links(graph, config.TK)
    view, full_cited = View(graph, corpus_ids), cited(graph)
    retriever = hybrid.Hybrid(passages, vectors, encode, config.TK)
    checks = Counter()

    def check(name, same):
        if not same:
            stop(f"다시 계산한 값이 저장본과 다름: {name}")
        checks[name] += 1

    c1 = {}
    for qid in sorted({i for i, _ in gains}):
        q = queries[qid]
        c1[qid] = retriever.search(q["question"])
        check("C1 전체 순위", [p["passage_id"] for p, _ in c1[qid]] == ranked["C1"][qid])
        for method, chosen in (("C1", c1[qid]), ("C5", methods.c5(c1[qid], rank)[0]), ("C2J", methods.c2j(c1[qid], q["template_inputs"], links)[0])):
            check(f"{method} 전체 순위" if method != "C1" else "C1 순위(재확인)", [p["passage_id"] for p, _ in chosen] == ranked[method][qid])
            check(f"{method} 4000 컨텍스트", context.cut(chosen, 4000, offsets) == full[method][qid])

    traced = []
    for number, (qid, index) in enumerate(gains, 1):
        element = questions[qid]["gold"]["required_elements"][index]
        results, q = c1[qid], queries[qid]
        seeds = [p["passage_id"] for p, _ in results[:config.SEEDS]]
        fused = methods.c5(results, rank)[0]
        items5, items1 = context.cut(fused, 4000, offsets), context.cut(results, 4000, offsets)
        group = next(g for g in element["evidence_groups"] if all(score.in_context(s, items5) for s in g))
        missing = [s for s in group if not score.in_context(s, items1)]
        if len(missing) != 1:
            stop(f"G{number}: C1에 없던 근거가 {len(missing)}개")
        target = next(p for x in items5 for p in x["source_chunk_uids"]
                      if p in missing[0]["passage_ids"] and score.squash(missing[0]["span"]) in score.squash(x["text"]))
        lexical = hybrid.ranking(retriever.bm25_scores(q["question"]), lambda s: s > 0)
        dense = hybrid.ranking(retriever.vectors @ encode(q["question"]), lambda s: True)
        at = [p["passage_id"] for p in retriever.passages].index(target)
        path = shortest(view, seeds, target)
        free = shortest(view, seeds, target, lambda a, b: not cuttable(a, b, view, full_cited))
        place = ppr_place(rank, results, seeds, target)
        by_seed = [rank.scores([s]).get(target, 0.0) for s in seeds]
        found = {"G": f"G{number}", "query_id": qid, "kind": questions[qid]["kind"], "element_id": element["element_id"],
                 "target": target, "seeds": seeds,
                 "target_node_types": sorted({view.type_of[u] for u in view.owners.get(target, ())}),
                 "seed_node_types": [sorted({view.type_of[u] for u in view.owners.get(s, ())}) for s in seeds],
                 "lexical_overlap": report["labels"][qid]["lexical_overlap"],
                 "bm25_rank": lexical.index(at) + 1 if at in lexical else None, "dense_rank": dense.index(at) + 1,
                 "c1_rank": position(results, target), "ppr_rank": place, "c5_rank": position(fused, target),
                 "c1_context_items": len(items1), "c5_context_items": len(items5),
                 "ppr_share": 1 / (hybrid.RRF_K + place) if place else 0.0,
                 "path": describe(view, path, seeds),
                 "path_uses_cuttable": any(cuttable(a, b, view, full_cited) for a, b in zip(path, path[1:])) if path else None,
                 "uncut_path": describe(view, free, seeds),
                 "uncut_score_share": uncut_share(rank, view, full_cited, seeds, target),
                 "seed_score_share": [round(x / sum(by_seed), 3) if sum(by_seed) else 0 for x in by_seed],
                 "trials": []}
        for rate, repeat, cut in trials:
            cut_rank = methods.PageRank(cut, config.TK, [p for p in ids if p in corpus_ids])
            after = methods.c5(results, cut_rank)[0]
            items = context.cut(after, 4000, offsets)
            check("링크 끊기 C5 컨텍스트", items == stored[qid, "C5", rate, repeat])
            joined = methods.c2j(results, q["template_inputs"], methods.Links(cut, config.TK))[0]
            check("링크 끊기 C2J 컨텍스트", context.cut(joined, 4000, offsets) == stored[qid, "C2J", rate, repeat])
            cut_view = View(cut, corpus_ids)
            now = shortest(cut_view, seeds, target)
            found["trials"].append({"rate": rate, "repeat": repeat,
                                    "c5": score.satisfied(element, lambda s: score.in_context(s, items)),
                                    "c2j": score.satisfied(element, lambda s: score.in_context(s, stored[qid, "C2J", rate, repeat])),
                                    "original_path_intact": intact(cut_view, path) if path else False,
                                    "path": describe(cut_view, now, seeds),
                                    "ppr_rank": ppr_place(cut_rank, results, seeds, target), "c5_rank": position(after, target)})
        traced.append(found)
    result["traced"], result["checks"] = traced, dict(checks)

    detail_path.parent.mkdir(parents=True, exist_ok=True)
    with detail_path.open("x", encoding="utf-8") as f:
        f.write(json.dumps(result, ensure_ascii=False, indent=1) + "\n")

    # 화면에는 passage ID, 문항 id 없이 낸다
    for name in ("gains", "lost", "checks"):
        print(name, result[name])
    for name, value in result["application"].items():
        print("적용", name, value)
    print("끊기 뒤 바뀐 요소 [시행 최소, 최대, 합]", result["knockout_changes"])
    for name, value in result["same"].items():
        print("동일성", name, value)
    for t in traced:
        print("\n" + t["G"], t["kind"], "근거 노드", t["target_node_types"], "seed 노드", t["seed_node_types"])
        print("  어휘겹침", t["lexical_overlap"], "| BM25", t["bm25_rank"], "dense", t["dense_rank"], "C1", t["c1_rank"],
              "PPR", t["ppr_rank"], "C5", t["c5_rank"], "| 컨텍스트 항목 C1", t["c1_context_items"], "C5", t["c5_context_items"])
        print("  경로:", t["path"], "| 끊을 수 있는 연결 사용:", t["path_uses_cuttable"])
        print("  끊을 수 없는 연결만의 경로:", t["uncut_path"], "| 그 걸음의 점수 몫",
              None if t["uncut_score_share"] is None else round(t["uncut_score_share"], 3), "| seed별 점수 몫", t["seed_score_share"])
        for rate in config.KNOCKOUT_RATES:
            rows = [x for x in t["trials"] if x["rate"] == rate]
            got = [x for x in rows if x["c5"]]
            print(f"  {rate:.0%}: C5 회수 {len(got)}/{len(rows)}, C2J 회수 {sum(x['c2j'] for x in rows)}/{len(rows)}, "
                  f"원래 경로가 끊긴 시행 {sum(not x['original_path_intact'] for x in rows)} (그중 C5 회수 {sum(x['c5'] and not x['original_path_intact'] for x in rows)})")
            print("     회수한 시행의 경로:", dict(Counter(x["path"] for x in got)))
            if len(got) < len(rows):
                print("     놓친 시행의 경로:", dict(Counter(x["path"] for x in rows if not x["c5"])))
            ppr = [x["ppr_rank"] for x in rows if x["ppr_rank"]]
            print("     PPR 순위 범위", (min(ppr), max(ppr)) if ppr else None, "C5 순위 범위", (min(x["c5_rank"] for x in rows), max(x["c5_rank"] for x in rows)))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
