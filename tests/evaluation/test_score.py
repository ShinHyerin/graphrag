"""채점 규칙 시험. 정답과 기록은 모두 지어낸 것이다."""
import json
import re
from pathlib import Path

import pytest

from experiments.scoring import score

words = lambda text: [(m.start(), m.end()) for m in re.finditer(r"\S+", text)]
PASSAGES = {i: {"text": f"alpha {i} beta gamma"} for i in ("a", "b", "c")}


def source(pid, span=None):
    return {"passage_ids": [pid], "span": span or f"{pid} beta"}


ELEMENT = {"element_id": "E", "evidence_groups": [[source("a"), source("b")], [source("c")]]}


def item(pid, text=None, contains=True, ids=None):
    text = text if text is not None else f"head\nalpha {pid} beta gamma"
    return {"source_chunk_uids": ids or [pid], "text": text, "tokens": len(words(text)), "contains_source_text": contains}


def test_and_inside_a_group_or_between_groups():
    has = lambda *items: score.satisfied(ELEMENT, lambda s: score.in_context(s, list(items)))
    assert not has(item("a")) and has(item("a"), item("b")) and has(item("c"))


def test_a_span_cut_by_the_budget_or_only_cited_is_not_recovered():
    assert not score.in_context(source("a"), [item("a", "head\nalpha a be")])
    assert not score.in_context(source("a"), [item("a", "a beta", contains=False)])
    assert not score.in_context(source("a"), [item("b", "a beta")])  # 정답 passage가 아닌 곳의 같은 문장
    assert score.in_context(source("a"), [item("a", "head\nalpha a\nbeta")])  # 줄바꿈은 무시
    assert score.linked(ELEMENT, {"c", "zzz"}) and not score.linked(ELEMENT, {"a"})


def test_cause_follows_the_group_that_came_furthest():
    cause = lambda ranks, items=(), method="C1": score.miss_cause(ELEMENT, list(items), ranks, method, PASSAGES)
    assert cause({"a": 1, "b": 2, "c": 90}, [item("a")]) == "BUDGET"
    assert cause({"a": 1}, [item("a")], "C3") == "NOLINK" and cause({"a": 1}, [item("a")], "C2") == "LEX"
    assert score.needed_rank(ELEMENT, {"a": 1, "b": 50, "c": 9}) == 9 and score.needed_rank(ELEMENT, {"a": 1}) is None
    broken = {"element_id": "E", "evidence_groups": [[source("a", "not there")]]}
    assert score.miss_cause(broken, [], {"a": 1}, "C1", PASSAGES) == "CHUNK"


def test_token_precision_counts_overlapping_spans_once():
    element = {"evidence_groups": [[source("a", "a beta")], [source("a", "beta gamma")]]}
    assert score.token_precision([item("a")], [element], words) == pytest.approx(3 / 5)


def record(method, items, budget=10, **extra):
    base = {"query_id": "M1", "method": method, "budget": budget, "items": items, "fallback_used": False,
            "latency_ms": 1.0, "config_hash": method, "corpus_version": "corpus", "as_of": "t"}
    return {**base, **extra}


def test_report_and_link_reach():
    missed = [item("a")]
    runs = {m: ([record(m, missed)], {"M1": ["a"]}) for m in ("C1", "C2", "C3")}
    runs["C4-1"] = ([record("C4-1", [item("c")])], {"M1": ["c"]})
    rows = score.score({"M1": [ELEMENT]}, runs, PASSAGES, words)
    assert [(r["method"], r["element_recall"]) for r in rows] == [("C1", 0), ("C2", 0), ("C3", 0), ("C4-1", 1)]
    assert score.link_reach(rows) == [{"budget": 10, "query_id": "M1", "element_id": "E",
                                       "C4-1": {"recovered": True, "reachable": True}}]
    text = score.markdown(rows, score.link_reach(rows), score.summary(rows))
    assert "| 10 | M1 | E | 예 | 예 | - | - |" in text


def test_refuses_mixed_or_incomplete_runs(tmp_path):
    def save(records):
        path = tmp_path / f"r{len(list(tmp_path.glob('*.jsonl')))}.jsonl"
        path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
        path.with_suffix(".candidates.json").write_text("{}", encoding="utf-8")
        return path

    questions = {"M1": {"tk": "t"}}
    assert list(score.load_runs([save([record("C1", [])])], questions, "corpus")) == ["C1"]
    for bad in ([record("C1", [], corpus_version="other")], [record("C1", [], as_of="u")],
                [record("C1", [], query_id="M9")], [record("C1", []), record("C2", [], budget=5)]):
        with pytest.raises((SystemExit, KeyError)):
            score.load_runs([save(bad)], questions, "corpus")


def test_retrieval_code_never_imports_the_scorer():
    for path in (Path(__file__).resolve().parents[2] / "src").rglob("*.py"):
        assert "scoring" not in path.read_text(encoding="utf-8"), path.name


def test_main_writes_the_report_once(tmp_path, monkeypatch):
    corpus = tmp_path / "passages.jsonl"
    corpus.write_text("".join(json.dumps({"passage_id": i, "text": p["text"]}) + "\n" for i, p in PASSAGES.items()),
                      encoding="utf-8")
    monkeypatch.setattr(score.embed_passages, "PASSAGES", corpus)
    monkeypatch.setattr(score.context, "bge_offsets", lambda: words)
    questions = tmp_path / "q.jsonl"
    row = {"id": "M1", "input": {"tk": {"value": "t"}}, "gold": {"required_elements": [ELEMENT]}}
    questions.write_text(json.dumps(row) + "\n", encoding="utf-8")
    run = tmp_path / "c1.jsonl"
    run.write_text(json.dumps(record("C1", [item("c")], corpus_version=score.sha256(corpus))) + "\n", encoding="utf-8")
    run.with_suffix(".candidates.json").write_text(json.dumps({"M1": ["c"]}), encoding="utf-8")
    argv = ["score", "--questions", str(questions), "--runs", str(run), "--out", str(tmp_path / "report")]
    monkeypatch.setattr("sys.argv", argv)
    score.main()
    assert json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))["rows"][0]["element_recall"] == 1
    assert "| 10 | M1 | C1 | 1.00 |" in (tmp_path / "report.md").read_text(encoding="utf-8")
    with pytest.raises(SystemExit):
        score.main()
