"""7단계 도구의 시험. 뒤의 둘은 평가 파일이 있을 때만 E1 자료로 돌린다."""
import numpy as np
import pytest

from experiments.e2 import overlap, terms_reference
from experiments.e2.corpus import E1, lines
from src.retrieval import terms

needs_files = pytest.mark.skipif(not (E1.passages.exists() and terms_reference.QUESTIONS.exists()), reason="평가 파일이 없음")


def test_rare_words_weigh_more_and_both_lists_are_merged():
    texts = {"near": "the frobnicator is off", "common": "the thing is here", "far": "nothing"}
    bags = {i: overlap.words(t) for i, t in texts.items()}
    weight = overlap.rarity(list(bags.values()))
    span = overlap.words("the frobnicator is removed")
    assert overlap.coverage(span, bags["near"], weight) > overlap.coverage(span, bags["common"], weight) > 0
    dense = {"g": np.array([1.0, 0.0]), "near": np.array([0.0, 1.0]), "common": np.array([0.1, 0.9]), "far": np.array([1.0, 0.0])}
    found = overlap.candidates([span], ["g"], list(texts), bags, weight, dense)
    assert found[0] == "near" and "far" in found and len(found) == len(set(found))


def test_changed_terms_are_reported_and_other_inputs_are_kept():
    row = {"id": "Q", "input": {"question_en": "Is Frob Widget on?", "template_inputs": {"terms": ["old"], "ver_from": 1}}}
    new, changed = terms_reference.extracted([row], ["Frob Widget support"], set())
    assert new[0]["input"]["template_inputs"] == {"terms": ["frobwidget"], "ver_from": 1} and len(changed) == 1
    assert row["input"]["template_inputs"]["terms"] == ["old"]
    assert terms_reference.extracted(new, ["Frob Widget support"], set())[1] == []


@needs_files
def test_e1_vocabulary_gives_the_fixed_v7_terms():
    """같은 도구에 E1 어휘를 주면 v7이 나와야, E2에서 달라진 값을 어휘 때문이라고 말할 수 있다."""
    names = terms.corpus_names(lines(E1.passages))
    assert terms_reference.extracted(lines(terms_reference.QUESTIONS), names, terms.load_general_words())[1] == []


@needs_files
def test_general_word_builder_reproduces_the_fixed_list():
    import shutil

    if not shutil.which("vim"):
        pytest.skip("vim이 없음")
    output = terms_reference.ROOT / "data" / "processed" / "general_words_test.tmp"  # 생성 코드가 프로젝트 안의 경로를 요구한다
    try:
        assert terms_reference.general_words(E1.passages, output) == terms.load_general_words()
    finally:
        output.unlink(missing_ok=True)
