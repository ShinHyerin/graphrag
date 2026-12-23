"""E2 결과의 독립 구현 검증: 비교부. 다시 계산한 값을 저장된 보고서와 맞춰 본다.

값을 맞추려고 계산부를 고치지 않는다. 다르면 목록으로 돌려주고, 분류는 사람이 읽는 보고서에서 한다.
"""
from __future__ import annotations

import json
from collections import defaultdict
from statistics import mean

from experiments.e2.independent.recompute import BASE, GRAPH, JUDGED, MAIN, REF

FIELDS = ("recovered", "linked", "reachable")


def load_stored() -> dict:
    def verdict(folder):
        text = (folder / "verdict.txt").read_text(encoding="utf-8")
        return json.loads(text[text.index("{"):])

    read = lambda p: json.loads(p.read_text(encoding="utf-8"))
    return {"main": {"report": read(MAIN / "report.json"), "facts": read(MAIN / "fact_report.json"), "verdict": verdict(MAIN)},
            "ref": {"report": read(REF / "report.json"), "facts": None, "verdict": verdict(REF)}}


def close(a, b) -> bool:
    return a is b is None or (a is not None and b is not None and abs(a - b) < 1e-9)


def compare(computed: dict, stored: dict) -> tuple[list, dict]:
    bad, count = [], defaultdict(int)

    def check(step, what, key, mine, theirs, same=lambda a, b: a == b):
        count[f"{step} {what}"] += 1
        if not same(mine, theirs):
            bad.append((step, what, *key, {"독립": mine, "기존": theirs}))

    for name, C in computed.items():
        bad += [(p[0], p[1], name, *p[2:]) for p in C["problems"]]
        for k, n in C["counts"].items():
            count[k] += n
        S = stored[name]
        theirs = {(r["budget"], r["query_id"], r["method"], e["element_id"]): e for r in S["report"]["rows"] for e in r["elements"]}
        mine = {(r["budget"], r["query"], r["method"], r["element"]): r for r in C["elements"]}
        check("V3", "요소 목록", (name,), sorted(mine), sorted(theirs))
        for key in sorted(mine.keys() & theirs.keys()):
            a, b, at = mine[key], theirs[key], (name, *key)
            for field in FIELDS:
                check("V3", field, at, a[field], b[field])
            check("V3", "필요 순위", at, a["rank"], b["needed_rank"])
            check("V3", "C1 순위", at, a["c1_rank"], b["c1_rank"])
            check("V3", "순위: ID 기준 = 원문 기준", at, a["rank"], a["rank_by_text"])
            # 회수됐으면 필요 순위가 컨텍스트 안, 후보에 있는데 놓쳤으면 마지막 항목이거나 그 뒤여야 한다
            fits = a["rank"] is not None and a["rank"] <= a["shown"] if a["recovered"] else a["rank"] is None or a["rank"] >= a["shown"]
            check("V3", "순위와 회수의 모순 없음", at, fits, True)
            check("V4", "놓친 원인", at, a["cause"], [] if b["cause"] is None else [b["cause"]])
        by_row = defaultdict(list)
        for r in C["elements"]:
            by_row[r["budget"], r["query"], r["method"]].append(r)
        for r in S["report"]["rows"]:
            key = (r["budget"], r["query_id"], r["method"])
            check("V3", "문항별 회수율", (name, *key), mean(x["recovered"] for x in by_row[key]), r["element_recall"], close)
        for t in S["report"]["summary"]:
            value = mean(mean(x["recovered"] for x in by_row[t["budget"], q, t["method"]]) for q in JUDGED)
            check("V3", "평균 회수율", (name, t["budget"], t["method"]), value, t["mean_element_recall_M1_M3_M6_M10"], close)
        reach = {(r["budget"], r["query_id"], r["element_id"]): {m: r[m] for m in GRAPH} for r in S["report"]["link_reach"]}
        own = {}
        for (b, q, m, e) in mine:
            if m == "C1" and not any(mine[b, q, x, e]["recovered"] for x in BASE):
                own[b, q, e] = {g: {k: mine[b, q, g, e][k] for k in ("recovered", "reachable")} for g in GRAPH}
        check("V6", "링크 도달 표", (name,), own, reach)

        if S["facts"]:
            facts = {(r["budget"], r["query"], r["method"], r["element"]): r["fact"] for r in C["facts"]}
            for r in S["facts"]["rows"]:
                key, yes, either = (r["budget"], r["query_id"], r["method"]), [], []
                for e in r["elements"]:
                    k = (*key, e["element_id"])
                    check("V5", "사실 판정", (name, *k), facts.get(k), e["fact"])
                    yes.append(facts.get(k) == "yes")
                    either.append(yes[-1] or mine[k]["recovered"])
                check("V5", "문항별 사실 회수율", (name, *key), mean(yes), r["fact_recall"], close)
                check("V5", "문항별 원문 또는 사실", (name, *key), mean(either), r["text_or_fact_recall"], close)

        v, w = C["verdict"], S["verdict"]
        check("V6", "공식 판정(6.12)", (name,), v["amended_6.12"], w["code"])
        for k in ("questions_with_misses", "missed_by_all_baselines", "recovered_by_c4", "reached_by_c4"):
            check("V6", k, (name,), v[k], w[k])
        check("V6", "음성 대조", (name,), v["control_missed"], sorted(w["control_failed"]))
    return bad, dict(count)
