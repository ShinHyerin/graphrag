"""C4 고정 홉 확장 시험. 그래프는 지어낸 것이다: 이슈 - KEP - 게이트 - 상태, 그리고 미래의 PR."""
from src.retrieval import hops


def node(uid, sources, **extra):
    return {"uid": uid, "source_ids": sources, **extra}


GRAPH = {"nodes": {"X": [node("issue", ["i"], published_at="2024-01-01T00:00:00Z"), node("kep", ["k"]),
                         node("gate", []), node("state", ["s"], observed_at="2024-01-01T00:00:00Z"),
                         node("late", ["f"], published_at="2027-01-01T00:00:00Z"), node("behind", ["b"])]},
         "edges": [{"from": a, "to": b} for a, b in
                   (("kep", "issue"), ("kep", "gate"), ("gate", "state"), ("issue", "late"), ("late", "behind"))]}
TK = "2026-01-01T00:00:00Z"


def results(*ids):
    return [({"passage_id": i}, 1.0 / (n + 1)) for n, i in enumerate(ids)]


def test_each_hop_adds_the_next_ring_ignoring_direction():
    projection = hops.Projection(GRAPH, TK)
    assert projection.candidates(["i"], 0) == {"i"}
    assert projection.candidates(["i"], 1) == {"i", "k"}
    assert projection.candidates(["i"], 2) == {"i", "k"}  # 2홉의 게이트 노드에는 passage가 없다
    assert projection.candidates(["k"], 2) == {"k", "i", "s"}


def test_future_nodes_are_not_even_a_path():
    projection = hops.Projection(GRAPH, TK)
    assert "behind" not in projection.nodes_within(["i"], 2) and "late" not in projection.nodes_within(["i"], 2)
    assert "behind" in hops.Projection(GRAPH, "2028-01-01T00:00:00Z").nodes_within(["i"], 2)


def test_keeps_unlinked_seeds_and_c1_order():
    found = results("loose", "x1", "x2", "x3", "i", "far", "k")
    kept, reason = hops.c4(found, hops.Projection(GRAPH, TK), 1)
    assert [p["passage_id"] for p, _ in kept] == ["loose", "x1", "x2", "x3", "i", "k"] and reason is None


def test_only_the_top_results_are_seeds_and_no_seed_falls_back():
    found = results("a", "z", "c", "d", "e", "i", "k")
    assert hops.c4(found, hops.Projection(GRAPH, TK), 2) == (found, hops.NO_SEED)
