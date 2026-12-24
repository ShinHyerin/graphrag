"""판정 규칙과 보고 시험. 수치와 문항은 모두 지어냈다."""
import json

import pytest

from experiments.e3 import analyze, config

IDS = [f"F{i:02d}" for i in range(1, 37)]


def recall(**means):
    """앞쪽 문항부터 1, 나머지는 0."""
    return {m.replace("_", "-"): {q: float(i < n) for i, q in enumerate(IDS)} for m, n in means.items()}


def verdicts(**means):
    return [v["verdict"] for v in analyze.verdict(recall(**means), IDS)]


def test_all_three_steps_can_be_supported():
    assert verdicts(C5=30, C1=10, C2J=12, C4_2=14) == [claim for _, _, claim in analyze.STEPS]


def test_the_order_stops_at_the_first_unsupported_step():
    found = verdicts(C5=30, C1=10, C2J=30, C4_2=5)
    assert found[0] == analyze.STEPS[0][2] and found[1] == analyze.NOT_FOUND
    assert found[2].startswith("판정하지 않음")  # 차이가 커도 앞에서 멈추면 말하지 않는다


def test_a_worse_result_is_reported_as_worse():
    assert verdicts(C5=5, C1=30, C2J=5, C4_2=5)[0].startswith("반대 결과")


def test_too_few_questions_are_not_judged():
    with pytest.raises(SystemExit):
        analyze.verdict(recall(C5=1, C1=1, C2J=1, C4_2=1), IDS[:29])


def test_interval_is_repeatable_and_covers_the_mean():
    values = [1.0] * 10 + [0.0] * 26
    low, high = analyze.interval(values)
    assert (low, high) == analyze.interval(values) and low < 10 / 36 < high
    assert analyze.interval([0.5] * 36) == (0.5, 0.5)


def element(name, passage, span):
    return {"element_id": name, "evidence_groups": [[{"source_id": passage[0], "span": span, "passage_ids": [passage]}]]}


def test_report_end_to_end(tmp_path):
    passages = {p: {"passage_id": p, "header": "h", "text": t} for p, t in (("a#0", "first fact"), ("b#0", "second fact"))}
    graph = {"nodes": {"KEP": [{"uid": "A", "source_ids": ["a#0"]}, {"uid": "B", "source_ids": ["b#0"]}]},
             "edges": [{"type": "SEE_ALSO", "from": "A", "to": "B", "source_ids": []}]}
    questions = [{"id": i, "kind": "F", "cluster": n, "input": {"template_inputs": {"terms": ["second"]}},
                  "gold": {"required_elements": [element(f"{i}-E1", "a#0", "first fact"), element(f"{i}-E2", "b#0", "second fact")]}}
                 for n, i in enumerate(IDS)]

    def items(*names):
        return [{"text": passages[p]["text"], "source_chunk_uids": [p], "contains_source_text": True, "tokens": 2} for p in names]

    offsets = lambda text: [(0, len(text))]
    runs = {}
    for method, names in (("C1", ["a#0"]), ("C2J", ["a#0"]), ("C4-2", ["a#0"]), ("C5", ["a#0", "b#0"])):
        runs[method] = ([{"query_id": i, "budget": b, "items": items(*names), "fallback_used": False, "latency_ms": 1.0}
                         for i in IDS for b in (4000, 2000)], {i: names for i in IDS})
    knock = tmp_path / "knockout.jsonl"
    knock.write_text("".join(json.dumps({"query_id": i, "method": "C5", "rate": 0.2, "repeat": r, "items": items("a#0")}) + "\n"
                             for i in IDS for r in range(2)), encoding="utf-8")
    result = analyze.report(questions, runs, passages, graph, offsets, knock)
    assert result["recall"][4000]["주 분석"] == {"n": 36, "C1": 0.5, "C2J": 0.5, "C4-2": 0.5, "C5": 1.0}
    assert result["recall"][4000]["유형 R"] == {"n": 0}
    assert result["recall"][4000]["정답 경로 있음"]["n"] == result["recall"][4000]["어휘 겹침 있음"]["n"] == 36
    assert result["all_elements"]["C5"] == 36 and not result["ceiling"]
    assert result["knockout"] == [{"group": g, "rate": 0.2, "method": "C5", "repeats": 2, "mean": 0.5, "min": 0.5, "max": 0.5}
                                  for g in ("주 분석", "유형 F")]
    assert result["c2j_kept"] is None  # 지어낸 C2J 결과에는 둘째 근거가 없다
    assert result["recall"][4000]["C2J 근거 빠짐"]["n"] == 36 and result["recall"][4000]["KEP 구현됨"] == {"n": 0}
    runs["C2J"] = (runs["C2J"][0], {i: ["a#0", "b#0"] for i in IDS})
    assert analyze.report(questions, runs, passages, graph, offsets)["c2j_kept"]["n"] == 36
    text = analyze.markdown(result)
    assert "| C5 − C1 | +0.500 | [+0.500, +0.500] | 36 : 0 (n=36) |" in text
    json.dumps(result)


def test_same_kep_twice_is_refused():
    question = {"id": "F01", "kind": "F", "cluster": 1, "gold": {"required_elements": []}}
    with pytest.raises(SystemExit):
        analyze.report([question, {**question, "id": "F02"}], {}, {}, {"nodes": {}, "edges": []}, None)
