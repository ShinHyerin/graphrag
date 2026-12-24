"""단계별 확인이 문제를 실제로 잡는지 본다."""
import copy
import json

import numpy as np

from experiments.e2 import checks


def record(**change):
    return {"source_id": "KEP1-README", "source_type": "kep_readme", "collection_status": "collected",
            "published_at": "2020-01-01T00:00:00+09:00", **change}


def test_sources():
    e1 = '{"source_id": "A"}\n'
    after = lambda *rows: e1 + "".join(json.dumps(r) + "\n" for r in rows)
    assert checks.sources(e1, after(record()), 1) == []
    assert checks.sources(e1, after(record()), 2)
    assert checks.sources(e1, after(record(source_type="issue")), 1)
    assert checks.sources(e1, after(record(published_at=None)), 1)
    assert checks.sources(e1, after(record(published_at="2026-12-22T12:00:01+09:00")), 1)  # Tk 1초 뒤
    assert checks.sources(e1, after(record()).replace('"A"', '"Z"'), 1)


def test_passages():
    old = {"passage_id": "a", "text": "x", "tokens": 3, "source_type": "issue"}
    new = {"passage_id": "b", "text": "y", "tokens": 3, "source_type": "kep_readme", "kep_title": "T"}
    assert checks.passages([old], [new, old]) == []
    assert checks.passages([old], [new])
    assert checks.passages([old], [{**old, "text": "z"}])
    assert checks.passages([old], [old, {**new, "tokens": 513}])
    assert checks.passages([old], [old, {**new, "kep_title": None}])
    assert checks.passages([old], [old, {**new, "source_type": "gate_doc"}])
    assert checks.passages([old], [old, old])


def test_vectors_are_compared_by_id_not_by_position():
    a, b = np.array([1.0, 0.0]), np.array([0.0, 1.0])
    assert checks.vectors(["a", "b"], np.stack([a, b]), ["b", "new", "a"], np.stack([b, b, a])) == []
    assert checks.vectors(["a"], np.stack([a]), ["a"], np.stack([b]))
    assert checks.vectors(["a"], np.stack([a]), ["b"], np.stack([b]))


def test_graph():
    old = {"nodes": {"KEP": [{"uid": "K1"}], "Issue": [{"uid": "I1"}]}, "edges": [{"type": "TRACKED_BY", "from": "K1", "to": "I1"}]}
    new = copy.deepcopy(old)
    new["nodes"]["KEP"].append({"uid": "K2"})
    new["edges"].append({"type": "SEE_ALSO", "from": "K2", "to": "K1"})
    assert checks.graph(old, new) == []
    for change in (lambda g: g["nodes"]["Issue"].append({"uid": "I2"}), lambda g: g["edges"].pop(0),
                   lambda g: g["nodes"]["KEP"][0].update(title="x"),
                   lambda g: g["edges"].append({"type": "LISTS_PR", "from": "I1", "to": "K2"})):
        broken = copy.deepcopy(new)
        change(broken)
        assert checks.graph(old, broken)


def test_configs_allow_only_corpus_hashes_to_differ():
    e1 = {"c1.config.json": {"rrf_k": 60, "passages_sha256": "1"}}
    assert checks.configs(e1, {"c1.config.json": {"rrf_k": 60, "passages_sha256": "2"}}) == []
    assert checks.configs(e1, {"c1.config.json": {"rrf_k": 61, "passages_sha256": "2"}})
    assert checks.configs(e1, {"c1.config.json": {"passages_sha256": "2"}})
    assert checks.configs(e1, {}) and checks.configs({}, {})


def test_e1_files(tmp_path):
    import hashlib

    (tmp_path / "a b").write_bytes(b"x")
    line = hashlib.sha256(b"x").hexdigest() + "  a b\n"
    assert checks.e1_files(line, tmp_path) == []
    (tmp_path / "a b").write_bytes(b"y")
    assert checks.e1_files(line, tmp_path) == ["바뀜: a b"]
    assert checks.e1_files(line.replace("a b", "c"), tmp_path) == ["없어짐: c"]
