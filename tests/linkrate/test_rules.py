"""후보 병합, 자동 확인, CHANGELOG 규칙, 모집단, 확정 전 값의 분리."""
import dataclasses
import json
import re

import pytest

from experiments.linkrate import changelog, population
from experiments.linkrate.candidates import auto_check, merge
from experiments.linkrate.config import ROOT, Stop
from experiments.linkrate.details import SYNTHETIC, load_confirmed, pin

from .fakes import changed, pr

LINK = "[#{n}](https://github.com/kubernetes/kubernetes/pull/{n})"


def with_(**kw):
    return dataclasses.replace(SYNTHETIC, **kw)


def test_candidates_are_merged_once_and_ordered_by_path_then_number():
    body = "- k/k PR: https://github.com/kubernetes/kubernetes/pull/30\n- kubernetes/kubernetes#10"
    items = [{"number": 30, "title": "KEP-9001: x", "body": ""},
             {"number": 5, "title": "y", "body": "see KEP-9001"},
             {"number": 5, "title": "y", "body": "see KEP-9001"},          # 두 검색어에 모두 나옴
             {"number": 6, "title": "KEP-9999 other", "body": ""}]          # 검색에는 걸렸지만 이 KEP가 없음
    result = merge(9001, body, items, {2: ["e"], 30: ["e2"]})
    assert [(c["pr"], c["paths"]) for c in result] == [(10, "A"), (30, "ABC"), (5, "B"), (2, "C")]
    assert len(result[2]["evidence"]) == 1


@pytest.mark.parametrize("info, files, reason", [
    (pr(1, merged=None), None, "병합되지 않음"),
    (pr(1, merged="2026-12-22T03:00:01Z"), None, "기준 시각 뒤에 병합됨"),
    (pr(1, body="Cherry pick of #5 on release-1.99"), None, "cherry-pick"),
    (pr(1, base="release-1.99"), None, "cherry-pick"),
    (pr(1), changed("pkg/a_test.go", "test/e2e/b.go", "docs/x.md", "CHANGELOG/y"), "시험·문서·CHANGELOG만 바꿈"),
])
def test_automatic_exclusions(info, files, reason):
    assert auto_check(info, files, SYNTHETIC) == ("자동 제외", [reason])


def test_cutoff_instant_and_one_feature_file_pass():
    assert auto_check(pr(1, merged="2026-12-22T03:00:00Z"), changed("a_test.go", "pkg/a.go"), SYNTHETIC)[0] == "통과"


def test_test_directory_meaning_is_an_open_choice():
    files = changed("staging/src/x/test/helper.go")
    assert auto_check(pr(1), files, SYNTHETIC)[0] == "통과"
    assert auto_check(pr(1), files, with_(test_dir="any_segment"))[0] == "자동 제외"


def test_truncated_file_list_is_not_called_tests_only():
    assert auto_check(pr(1, changed=5000), changed("a_test.go"), SYNTHETIC)[0] == "확인 못 함"


TEXT = f"""# v1.99.0
## Changes
- Add ExampleGate support ({LINK.format(n=1)}, [@someone](https://github.com/someone))
  see also {LINK.format(n=2)}
- Unrelated ({LINK.format(n=3)})
  - nested ExampleGateExtra, MyExampleGate, ExampleGate_v2
- examplegate in lower case ({LINK.format(n=4)})
- Old style ExampleGate (#5, @someone) kubernetes/enhancements#77
* ExampleGate가 켜짐 ({LINK.format(n=1)})
"""


def scan(details):
    return changelog.scan({"1.99": TEXT}, {9001: ("ExampleGate",), 9002: ()}, details)


def test_entry_word_link_and_duplicate_assumptions():
    hits, bare = scan(SYNTHETIC)
    assert sorted(hits[9001]) == [1, 2] and bare[9001] == [5]
    assert len(hits[9001][1]) == 1 and hits[9002] == {}


def test_each_open_choice_changes_the_result():
    assert sorted(scan(with_(changelog_entry_unit="line"))[0][9001]) == [1]
    assert sorted(scan(with_(gate_match="ascii_word_ignore_case"))[0][9001]) == [1, 2, 4]
    assert sorted(scan(with_(changelog_link="url_or_number"))[0][9001]) == [1, 2, 5]
    assert len(scan(with_(changelog_duplicates="every_occurrence"))[0][9001][1]) == 2


def test_missing_changelog_stops(tmp_path):
    from experiments.linkrate.config import Paths
    with pytest.raises(Stop):
        changelog.read_files(Paths(tmp_path))
    assert len(changelog.VERSIONS) == 37 and len(changelog.MISSING_VERSIONS) == 31


class Repo:
    """지어낸 keps 폴더."""

    def __init__(self, keps):
        self.files = {f"keps/sig-network/{folder}/kep.yaml": text for folder, text in keps.items()}
        self.folders = list(keps)

    def list_tree(self, rev, directory):
        return [("tree", "x", f"{directory}/{f}") for f in self.folders]

    def blob_sha(self, rev, path):
        return "x" if path in self.files else None

    def read_blob(self, rev, path):
        return self.files[path].encode()


def test_population_keeps_only_implemented_and_rejects_duplicates_and_differences():
    meta = "title: t\nstatus: implemented\nfeature-gates:\n  - name: Beta\n  - name: Alpha\n"
    numbers, keps = population.load(Repo({"0001-a": meta, "2-b": "status: provisional\n"}), expected_all=2)
    assert numbers == [1, 2] and list(keps) == [1] and keps[1]["gates"] == ("Alpha", "Beta")
    population.verify(keps, {1: ("Alpha", "Beta")})
    with pytest.raises(Stop):
        population.verify(keps, {1: ("Alpha",)})
    with pytest.raises(Stop):
        population.load(Repo({"1-a": meta, "0001-b": meta}), expected_all=2)


def test_expected_population_matches_the_fixed_criteria_document():
    text = (ROOT / "docs" / "LINK_RATE_CRITERIA.md").read_text(encoding="utf-8")
    section = text[text.index("**게이트가 있는 KEP 29개**"):text.index("## 3.")]
    table, ungated = section.split("**게이트가 없는 KEP 18개:**")
    gated = {int(n): tuple(sorted(g.split(", "))) for n, g in re.findall(r"\| (\d+) \| ([A-Za-z0-9, ]+?) (?=\|)", table)}
    expected = {**gated, **{int(n): () for n in re.findall(r"\d+", ungated)}}
    assert len(gated) == 29 and len(expected) == 47 and population.EXPECTED == expected


def confirmed(**kw):
    data = {**dataclasses.asdict(SYNTHETIC), "status": "confirmed", "approved_by": "tester",
            "approved_on": "2099-01-01", **kw}
    return json.dumps(data)


def test_real_run_needs_a_complete_approved_file(tmp_path):
    path = tmp_path / "details.confirmed.json"
    for content in (None, confirmed(status="synthetic-test-only"), confirmed(approved_by=""),
                    confirmed(test_dir=""), confirmed(changelog_link="guess")):
        if content:
            path.write_text(content)
        with pytest.raises(Stop):
            load_confirmed(path)
    path.write_text(confirmed())
    assert load_confirmed(path) == SYNTHETIC
    pin(tmp_path / "_state", path)
    path.write_text(confirmed(test_dir="any_segment"))
    with pytest.raises(Stop):
        pin(tmp_path / "_state", path)
