"""E3 코퍼스 조립 시험. 지어낸 원본을 임시 폴더에 두고 읽는다. 내려받지 않는다."""
import json

import pytest

from experiments.e3 import config, corpus, fetch, run
from src.graph import rules
from src.ingestion.store import RawStore, sha256
from tests.graph.test_rules import URL

GH = "https://github.com/kubernetes/"
KEP = 'title: Widget Cache\nkep-number: 700\nstatus: implemented\nfeature-gates:\n  - name: WidgetCache\nmilestone:\n  alpha: "v1.30"\n'
CHANGELOG = f"# v1.30.0\n\n## Changes by Kind\n\n- Fixed the widget cache ([#11]({URL}11), [@a]({GH}a))\n"


def words(text):
    return len(text.split())


@pytest.fixture
def world(tmp_path):
    old, new = RawStore(tmp_path / "old"), RawStore(tmp_path / "new")
    old.save("files/kep.yaml", KEP.encode(), {"source_url": "u"})
    body = {"user": {"type": "User"}, "created_at": "2024-01-01T00:00:00Z", "updated_at": "2024-01-02T00:00:00Z"}
    issue = {**body, "number": 700, "title": "Widget Cache", "html_url": f"{GH}enhancements/issues/700", "body": f"- Alpha\n  - {URL}11"}
    pull = {**body, "number": 11, "title": "Add cache", "html_url": f"{URL}11", "body": "KEP-700", "merged_at": "2024-01-03T00:00:00Z"}
    new.save("api/issues/700.p1.json", json.dumps(issue).encode(), {})
    new.save("api/pulls/11/pull.p1.json", json.dumps(pull).encode(), {})
    new.save("files/CHANGELOG/CHANGELOG-1.30.md", CHANGELOG.encode(), {"source_url": "u"})
    new.save("model/verdict.json", b'{"judge": "never read"}', {})
    kep = {"source_id": "KEP700-kep.yaml", "source_type": "kep_metadata", "repository": "kubernetes/enhancements",
           "source_url": "u", "published_at": "2024-01-01T00:00:00Z", "updated_at": "2024-01-01T00:00:00Z",
           "collection_status": "collected", "raw_path": "files/kep.yaml"}
    records = [kep, *corpus.linkrate_records(new, {"KEP700-kep.yaml"})]
    manifest, dates = tmp_path / "m.jsonl", tmp_path / "dates.json"
    manifest.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    dates.write_text(json.dumps({"v1.30.0": "2024-04-17T00:00:00Z"}), encoding="utf-8")
    builder = corpus.E3Builder(words, manifest, dates, {None: old, corpus.LINKRATE: new})
    builder.run()
    return builder, records, new


def test_known_records_are_skipped_and_model_output_is_not_read(world):
    _, records, store = world
    assert [r["source_id"] for r in records[1:]] == ["I700", "PR11", "CL-1.30"]
    assert records[2]["content_hash"] == sha256(b"KEP-700")  # API 기록은 본문의 해시(E1·E2 목록과 같음)
    assert records[2]["raw_sha256"] == sha256(store.read(records[2]["raw_path"]))
    assert corpus.linkrate_records(store, {"I700", "PR11", "CL-1.30"}) == []


def test_passages_come_from_both_raw_folders(world):
    builder, _, _ = world
    by_type = {p["source_type"]: p for p in builder.passages}
    assert set(by_type) == {"kep_metadata", "issue", "pull_request", "changelog"}
    assert by_type["changelog"]["release"] == "v1.30.0"
    assert by_type["changelog"]["published_at"] == "2024-04-17T00:00:00Z"  # 절의 태그 시각


def test_graph_follows_the_written_links(world):
    builder, _, _ = world
    graph = rules.build(**corpus.graph_inputs(builder, builder.passages, {}))
    assert rules.check(graph, {p["passage_id"] for p in builder.passages}) == []
    found = {(e["type"], e["from"], e["to"]) for e in graph["edges"]}
    assert {("LISTS_PR", "I700", "PR11"), ("REFERENCES_KEP", "PR11", "KEP-700"),
            ("INCLUDED_IN", "PR11", "v1.30.0")} <= found


def test_design_is_pinned_and_changes_are_refused(tmp_path):
    config.check_fixed(config.DESIGN, "e3_design.sha256")
    other = tmp_path / "x.md"
    other.write_text("changed", encoding="utf-8")
    with pytest.raises(SystemExit):
        config.check_fixed(other, "e3_design.sha256")
    with pytest.raises(SystemExit):
        config.check_fixed(other, "no_such.sha256")


def test_search_needs_pinned_questions(tmp_path):
    if (config.ROOT / "data" / "manifests" / "e3_questions.sha256").exists():
        pytest.skip("문항을 이미 고정함")
    with pytest.raises(SystemExit, match="아직 고정하지 않음"):
        run.main(["search", "--out", str(tmp_path)])


def test_fetch_lists_only_without_the_run_flag(monkeypatch, capsys):
    monkeypatch.setattr(fetch, "wanted_gates", lambda repo: ["GateA"])
    monkeypatch.setattr(fetch, "wanted_tags", lambda: ({}, ["v1.2.0"]))
    monkeypatch.setattr(fetch, "tag_dates", lambda tags: pytest.fail("받으면 안 됨"))
    fetch.main([])
    assert "게이트 문서 1개, 릴리스 태그 1개" in capsys.readouterr().out


def test_code_hashes_catch_changes_and_new_files(tmp_path):
    code = tmp_path / "experiments" / "e3"
    code.mkdir(parents=True)
    (code / "a.py").write_text("x = 1\n", encoding="utf-8")
    (code / "templates.json").write_text("{}", encoding="utf-8")
    manifests = tmp_path / "data" / "manifests"
    manifests.mkdir(parents=True)
    with pytest.raises(SystemExit, match="아직 고정하지 않음"):
        config.check_code(tmp_path)
    for name, file in zip(config.CODE_MANIFESTS, ("a.py", "templates.json")):
        (manifests / name).write_text(f"{sha256((code / file).read_bytes())}  experiments/e3/{file}\n", encoding="utf-8")
    config.check_code(tmp_path)
    (code / "b.py").write_text("", encoding="utf-8")
    with pytest.raises(SystemExit, match="목록에 없는"):
        config.check_code(tmp_path)
    (code / "b.py").unlink()
    (code / "templates.json").write_text("{ }", encoding="utf-8")
    with pytest.raises(SystemExit, match="해시와 다름"):
        config.check_code(tmp_path)
