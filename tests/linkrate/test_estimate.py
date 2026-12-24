"""모델 추정 집계의 시험. 판정과 diff는 지어낸 것이다."""
from experiments.linkrate.assisted import estimate


def run(verdict, problem=None):
    return {"verdict": verdict, "problem": problem}


def files(line, name="pkg/a.go"):
    return [{"filename": name, "patch": f"@@ -1 +1 @@\n+{line}"}]


def test_definitions():
    meta = {"1": {"gates": ("Foo",)}, "2": {"gates": ("Bar",)}, "3": {"gates": ()}, "4": {"gates": ("Baz",)}}
    pairs = [{"review_id": i, "kep": i[0]} for i in ("1a", "1b", "2a", "3a", "4a")]
    judged = {"1a": [run("V1"), run("V2b")], "1b": [run("R1"), run("R1")],
              "2a": [run("V1"), run("U", "근거 줄이 없음")], "3a": [run("V1"), run("V1")],
              "4a": [run("U", "입력 초과"), run("U", "응답 실패")]}
    diffs = {"1a": files("if Enabled(features.Foo) {"), "3a": files("x")}
    result = estimate.summarize(pairs, judged, meta, lambda p: diffs[p["review_id"]])
    assert result["stable"]["numbers"] == ["1", "3"] and result["stable"]["percent"] == 50.0
    assert result["loose"]["numbers"] == ["1", "2", "3"]
    assert result["stable_v1"]["numbers"] == ["3"]
    assert result["rule_supported"]["numbers"] == ["1"] and result["rule_supported"]["of"] == 3
    assert result["same_code_pairs"] == {"same": 3, "of": 5}
    assert result["forced_U"] == {"입력 초과": 1, "근거 줄 오류": 1, "응답 실패": 1, "of_pair_runs": 10}


def test_gate_must_be_a_whole_word_in_code():
    assert estimate.has_gate(files("Foo: true"), ["Foo"])
    assert not estimate.has_gate(files("FooBar: true"), ["Foo"])
    assert not estimate.has_gate(files("Foo", "pkg/a_test.go"), ["Foo"])
    assert not estimate.has_gate(files("Foo"), [])
