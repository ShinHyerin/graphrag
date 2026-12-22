"""C3의 사실 블록과 후보 선택 시험. 행은 템플릿 결과 모양을 흉내 내어 지은 것이다."""
from src.retrieval import context, facts

ROWS = {
    "T1": [{"kep": "KEP-700", "issue": "I700", "pr": "PR11", "release": release, "kep_sources": ["k"],
            "issue_sources": ["i"], "pr_sources": ["p"]} for release in ("v1.31.0", "v1.31.0-alpha.1")]
          + [{"kep": "KEP-700", "issue": "I700", "pr": None, "release": None, "kep_sources": ["k"],
              "issue_sources": ["i"], "pr_sources": None}],
    "T2": [{"gate": "G", "stage": "beta", "default_value": True, "from_ord": 1031000, "to_ord": 1032999,
            "sources": ["g"]},
           {"gate": "G", "stage": "beta", "default_value": True, "from_ord": 1031000, "to_ord": 1032999,
            "sources": ["code"]}],
    "T3": [{"kep": "KEP-700", "relation": None, "from_kep": None, "to_kep": None, "kep_sources": ["k"],
            "other_sources": None},
           {"kep": "KEP-8", "relation": "REPLACES", "from_kep": "KEP-700", "to_kep": "KEP-8",
            "kep_sources": ["k8"], "other_sources": ["k"]}],
}


def passage(pid):
    return {"passage_id": pid, "header": "h", "text": f"text {pid}"}


def test_facts_are_one_line_each_in_template_order():
    t1, t2, t3 = facts.blocks(ROWS, {"k", "i", "p", "g", "code", "k8"})
    assert t1["text"] == ("KEP-700 | issue #700 | PR #11 | released in v1.31.0, v1.31.0-alpha.1\n"
                          "KEP-700 | issue #700")
    assert t2["text"] == "G | 1.31 to 1.32 | beta | default on" and t2["source_chunk_uids"] == ["code", "g"]
    assert t3["text"] == "KEP-700 replaces KEP-8"


def test_version_ranges_read_as_recorded():
    assert facts.version_range(1031000, 1031000) == "1.31.0"
    assert facts.version_range(1031000, 1031999) == "1.31"
    assert facts.version_range(1031001, None) == "1.31.1 onward (end not confirmed)"
    assert facts.version_range(1033000, 1035999) == "1.33 to 1.35"


def test_candidates_keep_c1_order_and_hidden_sources_are_not_cited():
    results = [(passage(i), score) for i, score in (("x", 0.9), ("p", 0.5), ("k", 0.4))]
    kept, reason = facts.c3(results, ROWS)
    assert reason is None and [p.get("passage_id") for p, _ in kept] == [None, None, None, "p", "k"]
    assert kept[0][0]["source_chunk_uids"] == ["k", "p"]  # 후보에 없는(공개 전) 출처는 싣지 않는다


def test_falls_back_to_c1_without_sources():
    results = [(passage("x"), 0.9)]
    assert facts.c3(results, {"T1": [], "T2": [], "T3": []}) == (results, "템플릿이 돌려준 출처가 없음")


def test_fact_blocks_spend_budget_but_are_not_source_text():
    words = lambda text: [(m.start(), m.end()) for m in __import__("re").finditer(r"\S+", text)]
    block = {"type": "relation", "header": "Graph facts", "text": "a b c", "source_chunk_uids": []}
    items = context.cut([(block, None), (passage("p"), 0.5)], 7, words)
    assert [(i["type"], i["contains_source_text"], i["tokens"]) for i in items] == [
        ("relation", False, 5), ("passage", True, 2)]
    assert items[0]["source_chunk_uids"] == [] and items[1]["source_chunk_uids"] == ["p"]
