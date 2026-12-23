"""연결률 계산과 판정의 경계값. KEP 번호와 판정은 모두 지어낸 값이다."""
import pytest

from experiments.linkrate.config import Stop
from experiments.linkrate.metrics import compute

POPULATION = {str(9000 + i) for i in range(47)}


def build(specs):
    """specs는 KEP마다의 (후보 [(상태, 판정)], 끝내지 못한 경로). 남는 KEP는 '없음'."""
    states, verdicts = {}, {}
    numbers = sorted(POPULATION)
    specs = list(specs) + [([], [])] * (len(numbers) - len(specs))
    for n, (rows, incomplete) in zip(numbers, specs):
        candidates = []
        for pr, (state, verdict) in enumerate(rows, 1):
            candidates.append({"pr": pr, "paths": "A", "state": state, "reasons": []})
            if verdict:
                verdicts[(n, pr)] = {"verdict": verdict,
                                     "exclude_reason": "R1" if verdict == "R" else ""}
        states[n] = {"candidates": candidates, "incomplete_sources": incomplete}
    return states, verdicts


def run(*groups):
    specs = [spec for count, spec in groups for _ in range(count)]
    return compute(*build(specs), POPULATION)


V1 = ([("pass", "V1")], [])
U = ([("pass", "U")], [])
FAILED = ([], ["B1"])
GATE = ([("pass", "V2b")], [])


@pytest.mark.parametrize("confirmed, uncertain, failed, verdict", [
    (33, 0, 0, "통과"),
    (32, 0, 0, "미충족"),
    (32, 1, 0, "보류"),
    (32, 0, 1, "보류"),
    (0, 33, 0, "보류"),
    (0, 32, 0, "미충족"),
    (24, 0, 0, "미충족"),
    (23, 0, 0, "탈락"),
    (23, 1, 0, "미충족"),
    (22, 0, 2, "미충족"),
    (22, 0, 1, "탈락"),
])
def test_boundaries(confirmed, uncertain, failed, verdict):
    result = run((confirmed, V1), (uncertain, U), (failed, FAILED))
    assert result["official_verdict"] == verdict
    # 불확실과 조회 실패는 기본 연결률에 넣지 않고 분모에는 남긴다
    assert result["base"]["rate"].startswith(f"{confirmed}/47 ")
    assert result["base"]["upper"] == confirmed + uncertain + failed
    assert sum(result["base"]["counts"].values()) == 47


def test_example_from_the_criteria_keeps_base_and_strict_apart():
    result = run((31, V1), (4, GATE), (2, U))
    assert result["base"]["rate"] == "35/47 = 74.5%"
    assert result["base"]["upper_rate"] == "37/47 = 78.7%"
    assert result["strict_sensitivity"]["rate"] == "31/47 = 66.0%"
    assert result["official_verdict"] == "통과" and result["base_minus_strict"] == 4
    assert {k: len(v) for k, v in result["gate_only_confirmed"].items()} == {"V2b만": 4}
    assert result["feature_code_unverified"] == {}


def statuses(spec):
    result = run((1, spec))
    return result["kep_status"]["9000"], result


def test_v1_after_v2_counts_in_both():
    status, result = statuses(([("pass", "V2b"), ("pass", "V1")], []))
    assert status == {"base": "확인", "strict": "확인"} and result["base_minus_strict"] == 0


def test_rejected_first_candidate_then_v1_is_confirmed():
    assert statuses(([("pass", "R"), ("pass", "V1")], []))[0]["base"] == "확인"


@pytest.mark.parametrize("spec, strict", [
    (([("pass", "V2a")], ["B2"]), "조회 실패"),
    (([("pass", "V2a"), ("failed", "")], []), "조회 실패"),
    (([("pass", "V2a"), ("pass", "U")], []), "불확실"),
])
def test_unfinished_search_is_not_called_gate_only(spec, strict):
    status, result = statuses(spec)
    assert status == {"base": "확인", "strict": strict}
    assert result["gate_only_confirmed"] == {}
    assert result["feature_code_unverified"] == {"V2a만": ["9000"]}
    assert result["strict_sensitivity"]["upper"] == 1


def test_both_gate_codes_are_listed_separately():
    result = statuses(([("pass", "V2a"), ("pass", "V2b")], []))[1]
    assert result["gate_only_confirmed"] == {"V2a와 V2b": ["9000"]}


@pytest.mark.parametrize("rows", [
    [("pass", "V2a"), ("pending", "")],   # 게이트 변경 뒤에 아직 받지 않은 후보
    [("pass", "V2a"), ("pass", "")],
    [("pending", "")],
    [("pass", "")],
])
def test_remaining_candidates_block_the_calculation(rows):
    with pytest.raises(Stop):
        run((1, (rows, [])))


def test_pending_candidates_after_v1_do_not_block():
    assert statuses(([("pass", "V1"), ("pending", "")], []))[0]["strict"] == "확인"


def test_population_must_be_exactly_the_47():
    states, verdicts = build([])
    states.pop("9000")
    with pytest.raises(Stop):
        compute(states, verdicts, POPULATION)
    with pytest.raises(Stop):
        compute(states, verdicts, POPULATION - {"9000"})


def test_reported_side_values():
    states, verdicts = build([([("pass", "V1")], []), ([("pass", "R"), ("excluded", "")], []),
                              ([("not_pr", "")], [])])
    states["9000"]["candidates"][0]["paths"] = "C"
    states["9001"]["candidates"][1]["reasons"] = ["cherry-pick"]
    result = compute(states, verdicts, POPULATION)
    assert result["path_contribution"] == {"A 또는 B": 0, "C만": 1}
    assert result["exclude_reasons_human"] == {"R1": 1}
    assert result["exclude_reasons_auto"] == {"cherry-pick": 1}
    assert result["any_link_ratio"].startswith("2/47")
    assert result["auto_pass_only_ratio"].startswith("2/47")
    assert result["issue_body_link_ratio"].startswith("1/47")


@pytest.mark.parametrize("verdict, base, strict, a_base, a_strict", [
    ("V2b", 1, 0, 1, 1),   # 선택은 엄격에만 영향
    ("U", 0, 0, 1, 1),     # 동작 유지를 확인 못 한 줄
])
def test_tagged_rows_count_as_v1_only_in_alternative_a(verdict, base, strict, a_base, a_strict):
    states, verdicts = build([([("pass", verdict)], [])])
    verdicts[("9000", 1)]["note"] = "[GA조건제거] 지어낸 메모"
    result = compute(states, verdicts, POPULATION)
    other = result["alternative_a_sensitivity"]
    assert (result["base"]["confirmed"], result["strict_sensitivity"]["confirmed"]) == (base, strict)
    assert (other["base"]["confirmed"], other["strict"]["confirmed"], other["tagged_rows"]) == (a_base, a_strict, 1)
    assert verdicts[("9000", 1)]["verdict"] == verdict       # 원래 판정은 바꾸지 않는다


def test_untagged_rows_are_the_same_in_both():
    result = run((2, GATE))
    assert result["alternative_a_sensitivity"]["strict"] == result["strict_sensitivity"]
