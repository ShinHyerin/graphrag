"""C2J, C5, 링크 끊기 시험. 자료는 모두 지어냈다."""
import random

import numpy as np
import pytest

from experiments.e3 import config, methods
from src.graph import rules
from src.retrieval import filters, hybrid
from src.retrieval.hops import NO_SEED
from tests.graph.test_rules import KEP, PR, URL, passage

TK = config.TK
OLD = "2024-01-01T00:00:00Z"
PASSAGES = [
    passage("kep#0", "kep_metadata", kep=700),
    passage("kep2#0", "kep_metadata", kep=800),
    passage("issue#0", "issue", "kubernetes/kubernetes#11", issue=700, kep=700),
    passage("pr#0", "pull_request", "KEP-700", pr=11),
    passage("back#0", "pull_request", "Cherry pick of #11", pr=12),
    passage("cl#0", "changelog", f"- fix ([#11]({URL}11), [@a](x))", release="v1.31.0"),
    passage("noise#0", "pull_request", "unrelated", pr=13),
]


def graph():
    keps = {700: {**KEP, "replaces": [800], "see_also": []},
            800: {**KEP, "title": "Old Gizmo", "gates": [], "replaces": [], "see_also": []}}
    prs = {11: {**PR, "body": "KEP-700"}, 12: {**PR, "body": "Cherry pick of #11 on release-1.31", "first_tag": None},
           13: {**PR, "body": "unrelated", "first_tag": None}}
    return rules.build(PASSAGES, keps, {700: {"published_at": OLD, "body": "kubernetes/kubernetes#11"}}, prs,
                       {"v1.31.0": "2024-08-13T00:00:00Z"}, {}, {})


def ranked(order):
    by_id = {p["passage_id"]: p for p in PASSAGES}
    return [(by_id[i], 1 / (60 + n)) for n, i in enumerate(order, 1)]


def ids(results):
    return [p["passage_id"] for p, _ in results]


EVERY = ["noise#0", "cl#0", "back#0", "pr#0", "issue#0", "kep2#0", "kep#0"]


def test_c2j_inherits_the_kep_name_over_explicit_links_only():
    kept, fallback = methods.c2j(ranked(EVERY), {"terms": ["widgetcache"], "ver_from": None, "ver_to": None},
                                 methods.Links(graph(), TK))
    # CHANGELOG는 PR을 거쳐, 백포트는 원래 PR을 거쳐, 옛 KEP는 replaces로 물려받는다. 링크 없는 PR은 빠진다
    assert ids(kept) == [i for i in EVERY if i != "noise#0"] and fallback is None


def test_c2j_keeps_the_version_rule_and_falls_back():
    links = methods.Links(graph(), TK)
    kept, _ = methods.c2j(ranked(EVERY), {"terms": ["widgetcache"], "ver_from": 1_032_000, "ver_to": None}, links)
    assert "cl#0" not in ids(kept)
    results = ranked(EVERY)
    assert methods.c2j(results, {"terms": ["nothing"], "ver_from": None, "ver_to": None}, links) == (results, filters.NO_MATCH)


def tiny(nodes, edges):
    return {"nodes": {"KEP": [{"uid": u, "source_ids": s} for u, s in nodes.items()]},
            "edges": [{"type": "SEE_ALSO", "from": a, "to": b, "source_ids": []} for a, b in edges]}


def test_pagerank_matches_the_linear_system():
    rank = methods.PageRank(tiny({"A": ["a"], "B": ["b", "c"]}, [("A", "B")]), TK, ["a", "b", "c"])
    names = ["A", "B", "p:a", "p:b", "p:c"]
    pairs = [("A", "B"), ("A", "p:a"), ("B", "p:b"), ("B", "p:c")]
    w = np.zeros((5, 5))
    for x, y in pairs:
        w[names.index(x), names.index(y)] = w[names.index(y), names.index(x)] = 1
    restart = np.eye(5)[names.index("p:a")]
    exact = np.linalg.solve(np.eye(5) - config.DAMPING * (w / w.sum(axis=0)), (1 - config.DAMPING) * restart)
    found = rank.scores(["a"])
    for p in "abc":
        assert found[p] == pytest.approx(exact[names.index("p:" + p)], rel=1e-8)
    assert found["b"] == found["c"]  # 같은 노드의 passage는 동점이어야 C1 순위로 갈린다


def test_pagerank_skips_future_nodes_and_passages():
    future = tiny({"A": ["a"], "B": ["b"]}, [("A", "B")])
    future["nodes"]["KEP"][1]["published_at"] = "2027-01-01T00:00:00Z"
    assert set(methods.PageRank(future, TK, ["a", "b"]).scores(["a"])) == {"a"}
    assert "b" not in methods.PageRank(tiny({"A": ["a", "b"]}, []), TK, ["a"]).scores(["a"])


def test_c5_adds_one_rrf_share_and_leaves_unreached_passages():
    results = ranked(EVERY)
    order = [i for i in EVERY]
    rank = methods.PageRank(tiny({"A": ["noise#0", "kep#0"]}, []), TK, EVERY)
    fused, fallback = methods.c5(results, rank)
    assert fallback is None
    scores = {p["passage_id"]: s for p, s in fused}
    assert scores["noise#0"] == pytest.approx(1 / 61 + 1 / (hybrid.RRF_K + 1))  # 시작점이라 PPR 1위
    assert scores["kep#0"] == pytest.approx(1 / 67 + 1 / (hybrid.RRF_K + 2))
    assert ids(fused)[:2] == ["noise#0", "kep#0"]
    assert ids(fused)[2:] == [i for i in order if i not in ("noise#0", "kep#0")]


def test_c5_equals_a_three_list_rrf():
    a, b = ["x", "y", "z"], ["z", "x", "y"]
    parts = {i: {"passage_id": i} for i in a}
    two = {i: 1 / (60 + a.index(i) + 1) + 1 / (60 + b.index(i) + 1) for i in a}
    results = [(parts[i], two[i]) for i in sorted(a, key=lambda i: -two[i])]
    rank = methods.PageRank(tiny({"A": ["x", "y", "z"]}, []), TK, a)
    fused, _ = methods.c5(results, rank)
    third = [p["passage_id"] for p, _ in results]  # 셋 다 같은 노드의 시작점이라 PPR은 동점, C1 순위를 따른다
    for p, s in fused:
        i = p["passage_id"]
        assert s == pytest.approx(two[i] + 1 / (60 + third.index(i) + 1))


def test_c5_falls_back_when_no_seed_is_in_the_graph():
    results = ranked(EVERY)
    assert methods.c5(results, methods.PageRank(tiny({"A": ["elsewhere"]}, []), TK, ["elsewhere"])) == (results, NO_SEED)


def test_within_and_rerank_only_reorder():
    results = ranked(EVERY)
    assert ids(methods.within(results, results[3:5])) == EVERY[3:5]
    again, _ = methods.rerank(results, "q", lambda q, docs: [0, 5, 5], depth=3)
    assert ids(again) == [EVERY[1], EVERY[2], EVERY[0], *EVERY[3:]]


def test_knock_out_removes_links_and_the_changelog_they_brought():
    whole = graph()
    before = str(whole)
    cut = methods.knock_out(whole, 1.0, random.Random(1))
    assert not [e for e in cut["edges"] if e["type"] in methods.CUT_TYPES]
    assert [e for e in cut["edges"] if e["type"] == "TRACKED_BY"]  # 번호로 이어진 관계는 남긴다
    assert next(n for n in cut["nodes"]["PullRequest"] if n["uid"] == "PR11")["source_ids"] == ["pr#0"]
    assert str(whole) == before
    kept, _ = methods.c2j(ranked(EVERY), {"terms": ["widgetcache"], "ver_from": None, "ver_to": None},
                          methods.Links(cut, TK))
    assert "cl#0" not in ids(kept) and "pr#0" not in ids(kept)  # C2J도 같은 링크를 잃는다
    half = methods.knock_out(whole, 0.5, random.Random(1))
    for kind in methods.CUT_TYPES:  # 유형마다 같은 비율
        count = sum(e["type"] == kind for e in whole["edges"])
        assert count - sum(e["type"] == kind for e in half["edges"]) == round(0.5 * count)
