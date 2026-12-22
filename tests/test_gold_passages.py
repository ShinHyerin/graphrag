"""표시한 정답 passage가 지금의 passage 파일과 맞는지 확인한다. 평가 파일이 없는 환경에서는 건너뛴다."""
import json
from pathlib import Path

import pytest

from src.retrieval import terms

ROOT = Path(__file__).resolve().parents[1]
QUESTIONS = ROOT / "research" / "evaluation" / "PILOT_QUESTIONS_v7.jsonl"
PASSAGES = ROOT / "data" / "processed" / "e1" / "passages_v2.jsonl"


def lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").split("\n") if line]


def test_every_evidence_span_is_inside_its_passage():
    if not (QUESTIONS.exists() and PASSAGES.exists()):
        pytest.skip("평가 파일이나 passage 파일이 없음")
    index = {p["passage_id"]: p for p in lines(PASSAGES)}
    checked = 0
    for row in lines(QUESTIONS):
        for element in row["gold"]["required_elements"]:
            for group in element["evidence_groups"]:
                for source in group:
                    assert source["passage_ids"], (element["element_id"], source["source_id"])
                    assert source["passage_status"] == "fixed", (element["element_id"], source["source_id"])
                    for pid in source["passage_ids"]:
                        assert " ".join(source["span"].split()) in " ".join(index[pid]["text"].split()), pid
                        assert index[pid]["published_at"] <= row["input"]["tk"]["value"], pid
                        checked += 1
    assert checked


def test_no_group_contains_another_group():
    """그룹끼리는 OR이므로 다른 그룹을 포함하는 그룹은 채점에 영향이 없다. 남아 있으면 AND 짝을 빠뜨린 것이다."""
    if not QUESTIONS.exists():
        pytest.skip("평가 파일이 없음")
    for row in lines(QUESTIONS):
        for element in row["gold"]["required_elements"]:
            groups = [{(s["source_id"], tuple(s["passage_ids"])) for s in g} for g in element["evidence_groups"]]
            assert not [1 for i, a in enumerate(groups) for j, b in enumerate(groups) if i != j and b <= a], element["element_id"]


def test_template_inputs_are_what_the_code_extracts():
    """문항 파일의 값이 손으로 고쳐지지 않았고, 코드로 다시 뽑아도 같은지 확인한다."""
    if not (QUESTIONS.exists() and PASSAGES.exists()):
        pytest.skip("평가 파일이나 passage 파일이 없음")
    names, general = terms.corpus_names(lines(PASSAGES)), terms.load_general_words()
    for row in lines(QUESTIONS):
        actual = terms.template_inputs(row["input"]["question_en"], names, general)
        assert {k: row["input"]["template_inputs"][k] for k in actual} == actual, row["id"]
