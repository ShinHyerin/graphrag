"""E2 실행 틀의 시험. 지어낸 값만 쓰고 네트워크와 GPU를 쓰지 않는다."""
import importlib
import json
import pkgutil
from pathlib import Path

import pytest

import src
from experiments.e2 import collect, corpus, run

# E1과 같은 자료라 일부러 그대로 읽는 것. collect와 release_dates의 나머지 값은 E2에서 실행하지 않는 수집 코드다
KEPT = {("src.chunking.release_dates", "OUTPUT"), ("src.ingestion.quality", "OUTPUT"),
        ("src.ingestion.quality", "MANIFEST"), ("src.ingestion.collect", "MANIFEST")}


@pytest.fixture
def small(tmp_path):
    manifest = tmp_path / "manifest.jsonl"
    rows = [{"source_id": f"KEP{n}-kep.yaml", "source_type": "kep_metadata", "collection_status": "collected"}
            for n in (752, 536)]
    manifest.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return corpus.Corpus(manifest, tmp_path / "out")


def e1_bindings() -> set:
    """src의 모든 모듈에서 E1 파일을 가리키는 전역 변수."""
    found = set()
    for info in pkgutil.walk_packages(src.__path__, "src."):
        module = importlib.import_module(info.name)
        for name, value in vars(module).items():
            if isinstance(value, Path) and (value == corpus.E1_MANIFEST or value.is_relative_to(corpus.E1_DIR)
                                            or "e1" in value.name.split("_")):
                found.add((info.name, name))
    return found


def test_no_module_still_points_to_e1_files(small):
    before = e1_bindings()
    assert ("src.retrieval.run_c1", "PASSAGES") in before  # 찾는 방법 자체가 동작하는지
    with corpus.use(small):
        assert e1_bindings() <= KEPT
        assert corpus.scope.KEPS == [536, 752]
    assert e1_bindings() == before


def test_settings_are_restored_after_an_error(small):
    before = corpus.build.PASSAGES
    with pytest.raises(RuntimeError), corpus.use(small):
        raise RuntimeError
    assert corpus.build.PASSAGES == before


def test_runner_never_writes_to_the_e1_folder(small, monkeypatch):
    called = []
    monkeypatch.setitem(run.STEPS, "c1", lambda: called.append(1))
    for argv in (["--as-e1", str(corpus.E1_DIR), "c1"],
                 ["--as-e1", str(small.out_dir), "c1", "--out", str(corpus.E1_DIR / "runs" / "x.jsonl")],
                 ["--as-e1", str(small.out_dir), "c1", f"--out={corpus.E1_DIR / 'x.jsonl'}"]):
        with pytest.raises(SystemExit):
            run.main(argv)
    assert not called


def test_passages_are_not_overwritten(small, monkeypatch):
    monkeypatch.setitem(run.STEPS, "passages", lambda: pytest.fail("실행되면 안 됨"))
    small.out_dir.mkdir()
    (small.out_dir / "passages_v2.jsonl").write_text("x")
    with pytest.raises(SystemExit):
        run.main(["--as-e1", str(small.out_dir), "passages"])


def test_folder_with_leading_zero_is_matched_and_duplicates_stop():
    entries = [("tree", "", "k/0752-slices"), ("tree", "", "k/536-topology"), ("blob", "", "k/OWNERS"), ("tree", "", "k/NNNN-template")]
    folders = collect.kep_folders(entries)
    assert folders == {752: "k/0752-slices", 536: "k/536-topology"}
    assert [t[0] for t in collect.targets(folders, {536})] == ["KEP752-README", "KEP752-kep.yaml"]
    with pytest.raises(SystemExit):
        collect.kep_folders(entries + [("tree", "", "k/752-again")])


def test_manifest_keeps_e1_text_and_rejects_repeats():
    text = '{"source_id":  "A"}\n'
    assert collect.combined(text, [{"source_id": "B"}]).startswith(text)
    with pytest.raises(SystemExit):
        collect.combined(text, [{"source_id": "A"}])
