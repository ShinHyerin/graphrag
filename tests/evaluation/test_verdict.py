"""9.5 판정 규칙 시험. 문항마다 요소 2개를 지어내 규칙의 각 갈래와 경계를 본다."""
import pytest

from experiments.scoring import verdict

ALL = {f"{q}-{n}" for q in verdict.REFERENCE for n in "ab"}


def report(baseline_missed, recovered=(), reached=(), fallback=(), only=None):
    """baseline_missed: C1~C3이 놓친 요소. only: {방법: 그 방법만 놓친 요소}. C4는 recovered만 찾고 reached만 닿는다."""
    rows = []
    for method in verdict.BASELINES + verdict.GRAPH:
        for q in verdict.REFERENCE + ("M2",):
            elements = []
            for e in (f"{q}-a", f"{q}-b"):
                lost = e in ((only or {}).get(method, baseline_missed) if method in verdict.BASELINES
                             else set(baseline_missed) - set(recovered))
                near = not lost or method in verdict.BASELINES or e in reached or q in fallback
                elements.append({"element_id": e, "recovered": not lost, "reachable": near})
            rows.append({"query_id": q, "method": method, "budget": 4000, "fallback": q in fallback, "elements": elements})
    return rows


FOUR = {"M1-a", "M1-b", "M3-a", "M3-b"}


@pytest.mark.parametrize("rows, code", [
    (report(set()), "EASY"),
    (report(FOUR, only={"C2": set()}), "EASY"),                          # 하나만 모두 회수해도 쉬운 것
    (report({"M1-a", "M1-b"}), "UNDECIDED"),                             # 한 문항에서만 놓침
    (report(FOUR, only={"C3": {"M1-a"}}), "UNDECIDED"),                  # '각각' 두 문항이어야 한다
    (report(set(), only={"C1": {"M1-a", "M3-a"}, "C2": {"M1-b", "M3-b"}, "C3": {"M6-a", "M10-a"}}), "UNDECIDED"),
    (report(FOUR, recovered={"M1-a"}), "ROOM"),                          # 하나라도 실제로 회수하면 원래 규칙
    (report(FOUR, reached={"M1-a", "M3-a"}), "RANKING"),                 # 정확히 절반은 도달
    (report(FOUR, reached={"M1-a"}), "LINK"),
    (report(FOUR), "LINK"),
])
def test_each_rule_and_its_boundary(rows, code):
    assert verdict.decide(rows)["code"] == code


def test_reach_through_a_fallback_is_not_link_reach():
    result = verdict.decide(report(FOUR, fallback={"M1", "M3"}))
    assert result["code"] == "LINK" and not any(result["reached_by_c4"].values())


def test_control_question_only_warns():
    rows = report(FOUR | {"M2-a"}, recovered={"M1-a"})
    result = verdict.decide(rows)
    assert result["code"] == "ROOM" and "C1" in result["control_failed"]
    assert "M2-a" not in result["missed_by_all_baselines"]


def test_other_budgets_are_ignored_and_missing_results_stop():
    small = [{**r, "budget": 2000} for r in report(FOUR)]
    assert verdict.decide(report(set()) + small)["code"] == "EASY"
    with pytest.raises(ValueError):
        verdict.decide(small)
