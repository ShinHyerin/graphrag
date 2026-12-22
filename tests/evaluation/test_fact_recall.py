"""보조 지표 시험. 앞쪽은 지어낸 값, 마지막 둘은 평가 파일이 있을 때만 돌린다."""
import json
from pathlib import Path

import pytest

from experiments.scoring import fact_recall, score
from src.retrieval import facts

ROOT = Path(__file__).resolve().parents[2]
QUESTIONS = ROOT / "research" / "evaluation" / "PILOT_QUESTIONS_v7.jsonl"
CLAIMS = ROOT / "research" / "evaluation" / "FACT_CLAIMS_v1.json"
GRAPH = ROOT / "data" / "processed" / "e1" / "graph_v1.json"
PASSAGES = ROOT / "data" / "processed" / "e1" / "passages_v2.jsonl"


def block(*lines, contains=False):
    return [{"contains_source_text": contains, "text": "\n".join(("header",) + lines), "source_chunk_uids": []}]


def claim(version="1.32.0", stage="beta", default="off"):
    return {"gate": "Frob", "version": version, "stage": stage, "default": default}


def test_ranges_cover_the_claimed_version():
    judge = lambda line, **c: fact_recall.judge(block(line), claim(**c))
    assert judge("Frob | 1.31 to 1.32 | beta | default off") == "yes"
    assert judge("Frob | 1.32 | beta | default off", version="1.32.4") == "yes"
    assert judge("Frob | 1.31.1 onward (end not confirmed) | beta | default off") == "yes"
    assert judge("Frob | 1.32.0 | beta | default off", version="1.32.1") == "no"
    assert judge("Frob | 1.31 | beta | default off") == "no"


def test_other_gates_values_cut_lines_and_source_text_do_not_count():
    assert fact_recall.judge(block("Other | 1.32 | beta | default off"), claim()) == "no"
    assert fact_recall.judge(block("Frob | 1.32 | alpha | default off"), claim()) == "no"
    assert fact_recall.judge(block("Frob | 1.32 | alpha | default off"), claim(stage=None)) == "yes"
    assert fact_recall.judge(block("Frob | 1.32 | beta | default of"), claim()) == "no"
    assert fact_recall.judge(block("Frob | 1.32 | beta | default off", contains=True), claim()) == "no"


def test_contradicting_lines_are_not_an_answer():
    lines = ("Frob | 1.31.1 onward (end not confirmed) | beta | default on", "Frob | 1.32 | beta | default off")
    assert fact_recall.judge(block(*lines), claim()) == "conflict"


def test_main_metric_is_unchanged_and_facts_are_added_beside_it():
    element = {"element_id": "E", "evidence_groups": [[{"passage_ids": ["a"], "span": "not there"}]]}
    record = {"query_id": "M1", "budget": 10, "items": block("Frob | 1.32 | beta | default off")}
    row, = fact_recall.evaluate({"M1": [element]}, {"E": claim()}, {"C3": ([record], {})})
    assert (row["element_recall"], row["fact_recall"], row["text_or_fact_recall"]) == (0, 1, 1)
    row, = fact_recall.evaluate({"M1": [element]}, {}, {"C3": ([record], {})})
    assert row["text_or_fact_recall"] == 0 and row["elements"][0]["fact"] == "not_applicable"


needs_files = pytest.mark.skipif(not all(p.exists() for p in (QUESTIONS, CLAIMS, GRAPH, PASSAGES)), reason="평가 파일이 없음")


@needs_files
def test_claims_are_exactly_the_elements_gold_accepts_from_gate_sources_alone():
    """대상을 결과에 맞춰 고르지 못하게 한다: 확정한 정답에서 기계적으로 나온 목록과 같아야 한다."""
    kinds = {p["passage_id"]: p["source_type"] for p in score.lines_of(PASSAGES)}
    expected = {e["element_id"] for row in score.lines_of(QUESTIONS) for e in row["gold"]["required_elements"]
                if any(len(g) == 1 and all(kinds[p] in ("gate_doc", "gate_code") for p in g[0]["passage_ids"])
                       for g in e["evidence_groups"])}
    assert set(json.loads(CLAIMS.read_text(encoding="utf-8"))["claims"]) == expected


@needs_files
def test_every_claim_value_is_stated_by_a_gold_source_in_the_graph():
    """기준표의 값이 정답 passage에서 나온 상태와 같은지 본다(손으로 잘못 옮긴 값 방지)."""
    states = json.loads(GRAPH.read_text(encoding="utf-8"))["nodes"]["GateState"]
    gold = {e["element_id"]: {p for g in e["evidence_groups"] if len(g) == 1 for p in g[0]["passage_ids"]}
            for row in score.lines_of(QUESTIONS) for e in row["gold"]["required_elements"]}
    for name, c in json.loads(CLAIMS.read_text(encoding="utf-8"))["claims"].items():
        rows = [{"gate": s["uid"].split(":")[1], **s, "sources": s["source_ids"]}
                for s in states if set(s["source_ids"]) & gold[name]]
        lines = list(facts.t2_lines(rows))
        assert "yes" in {fact_recall.judge(block(line), c) for line in lines}, name
