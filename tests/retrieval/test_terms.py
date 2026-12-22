"""입력 추출 규칙 시험. 이름과 질문은 시험용으로 지은 것이다."""
from src.retrieval import terms

NAMES = ["Reserve Widget IP Ranges", "DisableFooBarCache", "Make quux the default widget backend"]
GENERAL = {"default", "cache", "widget", "ip", "ranges", "the", "make"}


def test_split_name_splits_camel_case_and_acronyms():
    assert terms.split_name("WidgetIP") == ["widget", "ip"]
    assert terms.split_name("IPVSMode-based_x") == ["ipvs", "mode", "based", "x"]


def test_general_single_word_is_dropped_but_identifier_and_unknown_are_kept():
    assert terms.extract_terms("Which cache is used?", NAMES, GENERAL) == []
    assert terms.extract_terms("What is WidgetIP for quux?", NAMES, GENERAL) == ["widgetip", "quux"]


def test_longest_overlapping_candidate_wins_and_stopwords_split():
    assert terms.extract_terms("How does foo bar cache work?", NAMES, GENERAL) == ["foobarcache"]
    assert terms.extract_terms("Is the Foo feature gate on?", NAMES, GENERAL) == ["foo"]


def test_versions():
    assert terms.extract_versions("from Kubernetes 1.31 onward?") == {
        "ver_from": 1031000, "ver_to": None, "version_strings": ["v1.31.0"]}
    assert terms.extract_versions("in Kubernetes 1.31.1?") == {
        "ver_from": 1031001, "ver_to": 1031001, "version_strings": ["v1.31.1"]}
    assert terms.extract_versions("kernel 5.13 and v1.2x?")["version_strings"] == []


def test_function_words_split_candidates():
    assert terms.extract_terms("Why is quux the default now?", NAMES, GENERAL) == ["quux"]
