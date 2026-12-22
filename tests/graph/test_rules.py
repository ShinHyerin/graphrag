"""그래프 적재 규칙 시험. 앞쪽은 지어낸 입력, 마지막은 수집 원본이 있을 때만 돌린다."""
import pytest

from src.embedding import embed_passages
from src.graph import load, rules


def passage(pid, source_type, text="", **meta):
    base = {"passage_id": pid, "source_type": source_type, "header": "h", "text": text, "kep": None,
            "issue": None, "pr": None, "release": None, "gate": None, "source_id": pid.split("#")[0],
            "published_at": "2024-01-01T00:00:00Z"}
    return {**base, **meta}


URL = "https://github.com/kubernetes/kubernetes/pull/"
PASSAGES = [
    passage("kep#0", "kep_metadata", kep=700),
    passage("issue#0", "issue", "- kubernetes/kubernetes#11", issue=700, kep=700),
    passage("comment#0", "issue_comment", "see kubernetes/kubernetes#12", issue=700, kep=700),
    passage("pr#0", "pull_request", "KEP-700", pr=11),
    passage("pr12#0", "pull_request", "Cherry pick of #11", pr=12),
    passage("cl#0", "changelog", f"- fix ([#11]({URL}11), [@a](x))", release="v1.31.0-alpha.1"),
    passage("cl#1", "changelog", f"- bare {URL}11", release="v1.32.0"),
]
KEP = {"title": "Widget Cache", "status": "implemented", "gates": ["WidgetCache"],
       "replaces": [99], "see_also": [700], "superseded_by": []}
PR = {"published_at": "2024-01-01T00:00:00Z", "merged_at": None, "title": "t", "first_tag": "v1.31.0"}


def graph():
    return rules.build(PASSAGES, {700: KEP}, {700: {"published_at": "2024-01-01T00:00:00Z",
                                               "body": "kubernetes/kubernetes#11 and #13"}},
                       {11: {**PR, "body": "KEP-700"}, 12: {**PR, "body": "Cherry pick of #11 on release-1.31"}},
                       {"v1.31.0": "2024-08-13T00:00:00Z"}, {}, {})


def links(kind):
    return [(e["from"], e["to"], e["source_ids"]) for e in graph()["edges"] if e["type"] == kind]


def test_only_the_issue_body_lists_prs():
    assert links("LISTS_PR") == [("I700", "PR11", ["issue#0"])]


def test_links_come_from_text_and_stay_in_scope():
    assert links("REFERENCES_KEP") == [("PR11", "KEP-700", ["pr#0"])]
    assert [e[:2] for e in links("BACKPORT_OF")] == [("PR12", "PR11")]
    assert links("REPLACES") == links("SEE_ALSO") == []  # 범위 밖 KEP와 자기 자신은 만들지 않는다


def test_changelog_entry_that_links_a_pr_is_part_of_that_pr():
    pr = next(n for n in graph()["nodes"]["PullRequest"] if n["uid"] == "PR11")
    assert pr["source_ids"] == ["cl#0", "pr#0"]  # 링크 없이 주소만 적힌 cl#1은 넣지 않는다
    assert links("INCLUDED_IN")[:2] == [("PR11", "v1.31.0", []), ("PR11", "v1.31.0-alpha.1", ["cl#0"])]
    assert rules.check(graph(), {p["passage_id"] for p in PASSAGES}) == []


def test_version_bounds_and_code_state():
    states = rules.doc_states('---\nstages:\n  - stage: beta\n    defaultValue: true\n    fromVersion: "1.31"\n'
                              '    toVersion: "1.32"\n---\n')
    assert states == [{"stage": "beta", "default_value": True, "from_ord": 1031000, "to_ord": 1032999}]
    code = ('X: {\n {Version: version.MustParse("1.30"), Default: false, PreRelease: featuregate.Alpha},\n'
            ' {Version: version.MustParse("1.33"), Default: true, PreRelease: featuregate.GA},\n},\n')
    assert rules.code_state(code, "X", "v1.32.0")["stage"] == "alpha"
    assert rules.code_state(code, "X", "v1.33.1") == {"stage": "stable", "default_value": True,
                                                      "from_ord": 1033001, "to_ord": 1033001}


@pytest.mark.skipif(not (load.OUTPUT.exists() and embed_passages.PASSAGES.exists()), reason="수집 자료가 없음")
def test_stored_graph_is_what_the_rules_give():
    import json

    passages = embed_passages.read_passages()
    built = rules.build(**rules.read_inputs(passages))
    assert rules.check(built, {p["passage_id"] for p in passages}) == []
    assert built == json.loads(load.OUTPUT.read_text(encoding="utf-8"))
