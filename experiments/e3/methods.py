"""E3의 새 검색 방법(설계 2절): C2J, C5, 참고 조합, 링크 끊기.

모두 C1 결과를 받아 고치는 함수다. 정답과 문항의 다른 필드는 읽지 않는다.
"""
from __future__ import annotations

import copy
import random
from collections import defaultdict

import numpy as np

from experiments.e3 import config
from src.retrieval import filters, hybrid
from src.retrieval.hops import NO_SEED, Projection, visible

# 문서를 건너는 링크만 지운다. TRACKED_BY는 KEP 번호가 곧 이슈 번호이고 HAS_STATE는 게이트 문서 안의 관계다(보완 3절)
CUT_TYPES = ("LISTS_PR", "REFERENCES_KEP", "BACKPORT_OF", "INCLUDED_IN", "SEE_ALSO", "REPLACES", "HAS_GATE")


class Links:
    """C2J: passage가 링크로 이어진 KEP의 제목·게이트를 물려받는다. 한 번 물려받을 뿐 탐색하지 않는다."""

    def __init__(self, graph: dict, tk: str):
        nodes = {n["uid"]: n for rows in graph["nodes"].values() for n in rows if visible(n, tk)}
        by_type = defaultdict(list)
        for e in graph["edges"]:
            if e["from"] in nodes and e["to"] in nodes:
                by_type[e["type"]].append((e["from"], e["to"]))
        keps_of: dict[str, set] = defaultdict(set)  # 노드 -> 이름을 물려줄 KEP
        names = {}
        for n in graph["nodes"]["KEP"]:
            names[n["uid"]] = {n["title_norm"]}
            keps_of[n["uid"]].add(n["uid"])
        gate_keps = defaultdict(set)
        for kep, gate in by_type["HAS_GATE"]:
            names[kep].add(nodes[gate]["name_norm"])
            gate_keps[gate].add(kep)
        for a, b in by_type["REPLACES"] + by_type["SEE_ALSO"]:
            keps_of[a].add(b)
            keps_of[b].add(a)
        for kep, issue in by_type["TRACKED_BY"]:
            keps_of[issue] |= keps_of[kep]
        for pr, kep in by_type["REFERENCES_KEP"]:
            keps_of[pr].add(kep)
        tracked = {issue: kep for kep, issue in by_type["TRACKED_BY"]}
        for issue, pr in by_type["LISTS_PR"]:
            if issue in tracked:
                keps_of[pr].add(tracked[issue])
        originals = {pr: set(keps_of[pr]) for _, pr in by_type["BACKPORT_OF"]}
        for backport, original in by_type["BACKPORT_OF"]:
            keps_of[backport] |= originals[original]
        for gate, state in by_type["HAS_STATE"]:
            keps_of[state] |= gate_keps[gate]
        self.names: dict[str, set] = defaultdict(set)
        for uid, keps in keps_of.items():
            for passage in nodes[uid].get("source_ids", []) if uid in nodes else []:
                self.names[passage].update(*(names[k] for k in keps))

    def matches(self, passage: dict, wanted: list[str]) -> bool:
        inherited = self.names.get(passage["passage_id"], ())
        return any(t in name for t in wanted for name in inherited) or filters.mentions(passage, wanted)


def c2j(results: list, inputs: dict, links: Links) -> tuple[list, str | None]:
    kept = [(p, s) for p, s in results
            if links.matches(p, inputs["terms"]) and filters.in_version(p, inputs["ver_from"], inputs["ver_to"])]
    return (kept, None) if kept else (results, filters.NO_MATCH)


class PageRank:
    """노드와 passage를 이은 무방향 그래프의 Personalized PageRank."""

    def __init__(self, graph: dict, tk: str, passages):
        keep = set(passages)  # Tk 뒤의 passage는 C1 결과에 없다
        projection = Projection(graph, tk)
        pairs = {tuple(sorted((a, b))) for a, near in projection.neighbors.items() for b in near if a != b}
        # passage ID가 노드 uid와 겹치지 않게 앞에 표시를 붙인다
        pairs |= {(uid, "p:" + p) for uid, found in projection.sources.items() for p in found if p in keep}
        names = sorted({x for pair in pairs for x in pair})
        self.at = {name: i for i, name in enumerate(names)}
        a = np.array([self.at[x] for x, _ in sorted(pairs)], dtype=np.int64)
        b = np.array([self.at[y] for _, y in sorted(pairs)], dtype=np.int64)
        self.start, self.end = np.concatenate([a, b]), np.concatenate([b, a])
        self.degree = np.bincount(self.start, minlength=len(names)).astype(float)

    def scores(self, seeds: list[str]) -> dict:
        """{passage: 점수}. 시작점이 하나도 그래프에 없으면 빈 값."""
        inside = [self.at["p:" + s] for s in seeds if "p:" + s in self.at]
        if not inside:
            return {}
        restart = np.zeros(len(self.at))
        restart[inside] = 1 / len(inside)
        value = restart.copy()
        for _ in range(200):
            moved = np.bincount(self.end, weights=(value / self.degree)[self.start], minlength=len(value))
            following = (1 - config.DAMPING) * restart + config.DAMPING * moved
            done = np.abs(following - value).sum() < 1e-12
            value = following
            if done:
                break
        # 한 노드의 passage들은 점수가 같다. 계산 오차가 순서를 정하지 않게 자릿수를 맞춘다
        return {name[2:]: float(f"{value[i]:.9e}") for name, i in self.at.items() if name.startswith("p:") and value[i] > 0}


def c5(results: list, rank: PageRank) -> tuple[list, str | None]:
    """BM25 + dense + PPR의 RRF. C1 점수가 앞 두 항의 합이므로 PPR의 몫만 더하면 된다."""
    scores = rank.scores([p["passage_id"] for p, _ in results[:config.SEEDS]])
    if not scores:
        return results, NO_SEED
    place = {p["passage_id"]: i for i, (p, _) in enumerate(results)}
    order = sorted((i for i in scores if i in place), key=lambda i: (-scores[i], place[i]))
    share = {i: 1 / (hybrid.RRF_K + n) for n, i in enumerate(order, 1)}
    fused = [(p, s + share.get(p["passage_id"], 0.0)) for p, s in results]
    return sorted(fused, key=lambda x: (-x[1], place[x[0]["passage_id"]])), None


def within(ranked: list, candidates: list) -> list:
    """candidates에 든 것만 ranked의 순서로. 후보의 효과와 순위의 효과를 나눠 보는 참고 조합에 쓴다."""
    ids = {p["passage_id"] for p, _ in candidates}
    return [(p, s) for p, s in ranked if p["passage_id"] in ids]


def rerank(results: list, question: str, scorer, depth: int = 100) -> tuple[list, None]:
    """C1 상위 depth개만 reranker 점수로 다시 놓는다. scorer(질문, [문서]) -> [점수]."""
    top = results[:depth]
    scores = [float(s) for s in scorer(question, [hybrid.document_text(p) for p, _ in top])]
    order = sorted(range(len(top)), key=lambda i: (-scores[i], i))
    return [(top[i][0], scores[i]) for i in order] + results[depth:], None


def knock_out(graph: dict, rate: float, rng: random.Random) -> dict:
    """문서 사이 링크의 일부를 지운 그래프(설계 4.3, 보완 3절). 원래 그래프는 바꾸지 않는다."""
    gone = set()
    for kind in CUT_TYPES:  # 수가 적은 유형이 우연히 남지 않게 유형마다 같은 비율로 지운다
        rows = [i for i, e in enumerate(graph["edges"]) if e["type"] == kind]
        gone.update(rng.sample(rows, round(rate * len(rows))))
    out = {"nodes": copy.deepcopy(graph["nodes"]), "edges": [e for i, e in enumerate(graph["edges"]) if i not in gone]}

    def cited(edges):
        found = defaultdict(set)
        for e in edges:
            if e["type"] == "INCLUDED_IN":
                found[e["from"]].update(e["source_ids"])
        return found

    before, after = cited(graph["edges"]), cited(out["edges"])
    for n in out["nodes"]["PullRequest"]:
        lost = before[n["uid"]] - after[n["uid"]]
        n["source_ids"] = [s for s in n["source_ids"] if s not in lost]
    return out
