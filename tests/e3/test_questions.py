"""문항 생성 시험. 자료는 모두 지어냈다."""
import ast
import json
import random
from pathlib import Path

import pytest

from experiments.e3 import config, questions as q
from tests.graph.test_rules import URL, passage

NOTE = "Fixed the widget cache so that stale entries are dropped after a node restart"
ENTRY = f"- {NOTE} ([#11]({URL}11), [@a](https://github.com/a)) [SIG Network]"


def kep_yaml(title, number, milestone='  alpha: "v1.30"\n  beta: "v1.31"\n', extra=""):
    return f'title: {title}\nkep-number: {number}\nstatus: implemented\nfeature-gates:\n  - name: Gate{number}\n{extra}milestone:\n{milestone}'


GATE_DOC = ('---\ntitle: Gate700\nstages:\n  - stage: alpha\n    defaultValue: false\n    fromVersion: "1.30"\n    toVersion: "1.30"\n'
            '  - stage: beta\n    defaultValue: true\n    fromVersion: "1.31"\n---\ntext\n')
ISSUE = f"- [x] Alpha\n  - Code PR(s): {URL}11\n- [x] Beta\n  - {URL}12\n  - {URL}13\n"


def world(note=NOTE, other_pr=False, extra="", later=None, doc=GATE_DOC, milestone=None):
    given = {} if milestone is None else {"milestone": milestone}
    texts = {700: kep_yaml("Widget Cache", 700, **given, extra='see-also:\n  - "/keps/sig-network/800-gizmo"\n'),
             800: kep_yaml("Gizmo Router", 800, extra=extra), 1880: kep_yaml("Dev Thing", 1880)}
    entry = ENTRY.replace(NOTE, note)
    passages = [passage(f"KEP{n}-kep.yaml#0", "kep_metadata", t, kep=n) for n, t in texts.items()]
    passages += [passage("I700#0", "issue", ISSUE), passage("PR11#0", "pull_request", "Implements KEP-700"),
                 passage("GATE-Gate700#0", "gate_doc", doc),
                 passage("CL-1.30#0", "changelog", entry, release="v1.30.0")]
    if later:  # 같은 PR이 다른 릴리스 절에도 있다
        passages.append(passage("CL-later#0", "changelog", entry, release=later))
    if other_pr:
        passages.append(passage("CL-1.31#0", "changelog", entry.replace("11", "14"), release="v1.31.0"))
    keps = {n: q.read_kep(t) for n, t in texts.items()}
    prs = {11: {"merged_at": "2024-01-01T00:00:00Z", "title": "t", "body": "Implements KEP-700"}}
    found = q.candidates(keps, {700: ISSUE}, prs, {"Gate700": doc}, q.Index(passages))
    return found, {p["passage_id"]: p for p in passages}


def test_each_type_takes_its_answer_from_the_records():
    found, _ = world()
    assert [c["values"]["stage"] for c in found["F"][700]] == ["alpha"]  # beta에는 PR이 둘이라 답이 하나가 아니다
    assert found["F"][700][0]["answer"]["entries"] == [ENTRY]
    assert found["F"][700][0]["answer"]["minor"] == "1.30"
    assert {(c["values"]["stage"], c["answer"]["version"]) for c in found["R"][700]} == {("alpha", "1.30"), ("beta", "1.31")}
    assert {c["answer"]["kep"] for c in found["K"][700]} == {800} and 800 not in found["K"]
    assert {(c["answer"]["version"], c["answer"]["default"]) for c in found["T"][700]} == {("1.30", False), ("1.31", True)}
    assert set(found["S"]) == {700, 800}  # 기존 문항에 쓴 KEP 1880은 뺀다


def test_f_needs_one_minor_release():
    assert world(later="v1.30.0-alpha.1")[0]["F"][700][0]["answer"]["minor"] == "1.30"  # 같은 마이너의 절은 하나로 본다
    assert not world(later="v1.31.0")[0]["F"]


def test_t_skips_a_stage_mismatch_and_an_unreleased_version():
    other = GATE_DOC.replace("stage: beta", "stage: deprecated")
    assert {c["values"]["stage"] for c in world(doc=other)[0]["T"][700]} == {"alpha"}
    late = world(milestone='  alpha: "v1.30"\n  beta: "v1.39"\n')[0]
    assert {c["values"]["stage"] for c in late["T"][700]} == {"alpha"}
    assert {c["values"]["stage"] for c in late["S"][700]} == {"alpha", "beta"}  # S는 계획 값을 물으므로 남는다


def test_labels_do_not_drop_candidates():
    keps = {700: q.read_kep(kep_yaml("Widget Cache", 700, milestone='  alpha: "v1.29"\n').replace("implemented", "implementable"))}
    found = {"kind": "S", "kep": 700, "values": {"stage": "alpha"}, "answer": {"version": "1.29"}}
    assert q.labels(found, keps, {"Gate700": GATE_DOC}) == {"gate_doc_differs": True, "not_implemented": True}
    assert q.labels(found, keps, {}) == {"gate_doc_differs": None, "not_implemented": True}
    assert q.labels({**found, "kind": "F"}, keps, {"Gate700": GATE_DOC})["gate_doc_differs"] is None


def test_ambiguous_or_leaking_notes_are_not_used():
    assert not world(other_pr=True)[0]["R"]  # 같은 문장을 쓴 PR이 둘
    assert not world(note=NOTE + " (KEP-700)")[0]["R"]  # 질문이 답을 알려 준다
    assert not world(note="Short note")[0]["R"]


def test_evidence_must_be_verbatim_in_one_passage():
    index = q.Index([passage("A#0", "issue", "one two"), passage("A#1", "issue", "three")])
    assert index.evidence("A", "one  two")["passage_ids"] == ["A#0"]
    assert index.evidence("A", "two three") is None


def test_gate_stages_keep_the_original_text():
    stages = q.gate_stages(GATE_DOC)
    assert [(s["from"], s["to"], s["default"]) for s in stages] == [("1.30", "1.30", False), ("1.31", None, True)]
    assert all(s["span"] in GATE_DOC for s in stages)


def test_rows_pass_the_check_and_hide_numbers():
    found, passages = world()
    picked = [found[kind][700][0] for kind in "FRKTS"]
    templates = json.loads(config.TEMPLATES.read_text(encoding="utf-8"))
    keps = {n: q.read_kep(kep_yaml(t, n)) for n, t in ((700, "Widget Cache"), (800, "Gizmo Router"))}
    rows = q.rows(picked, templates, ["Widget Cache", "Gizmo Router"], set(), keps, {"Gate700": GATE_DOC})
    assert "names as related" in rows[2]["input"]["question_en"] and "see-also" not in rows[2]["input"]["question_en"]
    assert rows[0]["labels"] == {"gate_doc_differs": None, "not_implemented": False}
    assert [r["id"] for r in rows] == ["F01", "R01", "K01", "T01", "S01"]
    assert {r["id"]: q.problems(r, passages) for r in rows if q.problems(r, passages)} == {}
    assert all("700" not in r["input"]["question_en"] and "#" not in r["input"]["question_en"] for r in rows)
    assert "widgetcache" in rows[0]["input"]["template_inputs"]["terms"]


def test_check_reports_a_wrong_span_and_a_late_passage():
    found, passages = world()
    keps = {700: q.read_kep(kep_yaml("Widget Cache", 700))}
    row = q.rows([found["F"][700][0]], {"F": "{title} {stage}"}, [], set(), keps, {})[0]
    row["gold"]["required_elements"][1]["evidence_groups"][0][0]["span"] = "not there"
    passages["I700#0"] = {**passages["I700#0"], "published_at": "2027-01-01T00:00:00Z"}
    assert len(q.problems(row, passages)) == 2


def pool(**kinds):
    return {kind: {k: [{"kind": kind, "kep": k}] for k in kinds.get(kind, ())} for kind in "FRKTS"}


def test_assignment_fills_the_scarce_type_and_uses_a_kep_once():
    found = pool(F=range(1, 15), R=range(1, 37), K=range(1, 9))
    chosen = q.assign(found, random.Random(1))
    assert len(chosen) == config.MAIN_TOTAL
    # F와 K에 쓸 수 있는 KEP가 겹쳐도 짝을 바꿔 자리를 최대로 채운다
    assert sum(k == "K" for k in chosen.values()) + sum(k == "F" for k in chosen.values()) == 14
    assert all(kep in found[kind] for kep, kind in chosen.items())


def test_selection_is_repeatable_and_stops_below_the_minimum():
    found = pool(F=range(1, 20), R=range(10, 42), K=range(30, 41), T=range(1, 30), S=range(1, 50))
    assert q.select(found) == q.select(found)
    assert len(q.select(found)) == config.MAIN_TOTAL + 25
    with pytest.raises(SystemExit):
        q.select(pool(F=range(1, 30)))


def test_question_code_does_not_touch_the_graph():
    tree = ast.parse(Path(q.__file__).read_text(encoding="utf-8"))
    names = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    names |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert not [n for n in names if n and ("graph" in n or "hops" in n or "methods" in n)]
    attributes = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert not attributes & {"graph", "write_graph", "graph_inputs"}
