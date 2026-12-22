"""C1 검색의 규칙 시험. 문장과 벡터는 시험용으로 지은 것이고 모델은 읽지 않는다."""
import json
import re

import numpy as np

from src.retrieval import context, hybrid, run_c1


def words(text):
    return [m.span() for m in re.finditer(r"\S+", text)]


def passage(i, text, published="2025-01-01T00:00:00Z"):
    return {"passage_id": f"P{i}", "header": f"h{i}", "text": text, "published_at": published}


PASSAGES = [passage(0, "zebra crossing rules"), passage(1, "apple harvest notes"),
            passage(2, "apple pie recipe", "2027-01-01T00:00:00Z"), passage(3, "river water levels")]
VECTORS = np.eye(4, dtype=np.float32)


def test_rrf_adds_reciprocal_ranks():
    fused = dict(hybrid.rrf([[0, 1], [1]], k=60))
    assert fused[1] == 1 / 62 + 1 / 61 and fused[0] == 1 / 61


def test_future_passages_are_removed_before_ranking():
    retriever = hybrid.Hybrid(PASSAGES, VECTORS, lambda q: VECTORS[2], "2026-01-01T00:00:00Z")
    assert "P2" not in [p["passage_id"] for p, _ in retriever.search("apple")]


def test_passage_without_query_words_gets_no_lexical_rank():
    retriever = hybrid.Hybrid(PASSAGES, VECTORS, lambda q: VECTORS[3], "2026-01-01T00:00:00Z")
    scores = {p["passage_id"]: s for p, s in retriever.search("zebra")}
    # P0은 어휘 1위 + dense 순위, P1은 dense 순위만 받는다
    assert scores["P0"] == 1 / 61 + 1 / 62 and scores["P1"] == 1 / 63


def test_search_is_deterministic_without_any_match():
    retriever = hybrid.Hybrid(PASSAGES, VECTORS, lambda q: np.zeros(4, dtype=np.float32), "2026-01-01T00:00:00Z")
    assert [p["passage_id"] for p, _ in retriever.search("qqq")] == ["P0", "P1", "P3"]


def test_budget_cut_counts_headers_and_truncates_last_item():
    results = [(passage(0, "a b c"), 1.0), (passage(1, "d e f"), 0.5), (passage(2, "g"), 0.1)]
    items = context.cut(results, 6, words)
    assert [i["text"] for i in items] == ["h0\na b c", "h1\nd"]
    assert [i["tokens"] for i in items] == [4, 2] and len(words(context.SEPARATOR.join(i["text"] for i in items))) == 6


def test_budget_cut_keeps_everything_that_fits():
    items = context.cut([(passage(0, "a"), 1.0)], 100, words)
    assert [i["text"] for i in items] == ["h0\na"] and items[0]["source_chunk_uids"] == ["P0"]


def test_query_loader_keeps_only_id_and_input(tmp_path):
    path = tmp_path / "q.jsonl"
    row = {"id": "X1", "input": {"question_en": "why", "tk": {"value": "2026-01-01T00:00:00Z"}},
           "gold": {"answer": "SECRET"}, "note": "SECRET"}
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    loaded = run_c1.load_queries(path)
    assert loaded == [{"query_id": "X1", "question": "why", "tk": "2026-01-01T00:00:00Z"}]
    assert "SECRET" not in json.dumps(loaded)


def test_run_records_every_budget():
    meta = {"dtype": "fp16", "passages_sha256": "p", "dense_sha256": "d"}
    queries = [{"query_id": "X1", "question": "apple", "tk": "2026-01-01T00:00:00Z"}]
    records = run_c1.run(queries, PASSAGES, VECTORS, meta, lambda q: VECTORS[1], words, budgets=(8, 3))
    assert [r["budget"] for r in records] == [8, 3]
    for r in records:
        assert sum(i["tokens"] for i in r["items"]) <= r["budget"] and r["items"][0]["source_chunk_uids"] == ["P1"]


def test_query_loader_passes_only_filter_inputs(tmp_path):
    path = tmp_path / "q.jsonl"
    given = {"terms": ["x"], "ver_from": None, "ver_to": None, "note": "SECRET"}
    row = {"id": "X1", "input": {"question_en": "why", "tk": {"value": "t"}, "template_inputs": given}, "gold": 1}
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    assert run_c1.load_queries(path)[0]["template_inputs"] == {"terms": ["x"], "ver_from": None, "ver_to": None}


def test_run_records_fallback_and_method():
    meta = {"dtype": "fp16", "passages_sha256": "p", "dense_sha256": "d"}
    queries = [{"query_id": "X1", "question": "apple", "tk": "2026-01-01T00:00:00Z"}]
    record, = run_c1.run(queries, PASSAGES, VECTORS, meta, lambda q: VECTORS[1], words, budgets=(8,),
                         method="C2", select=lambda q, results: (results, "reason"))
    assert (record["method"], record["fallback_used"], record["fallback_reason"]) == ("C2", True, "reason")
