"""저장한 passage 벡터가 지금의 passage 파일과 맞는지 확인한다. 파일이 없으면 건너뛴다. 모델은 읽지 않는다."""
import hashlib
import json

import pytest

from src.embedding import embed_passages as e


def test_embeddings_match_passage_file():
    if not (e.OUTPUT.exists() and e.META.exists() and e.PASSAGES.exists()):
        pytest.skip("임베딩이나 passage 파일이 없음")
    np = pytest.importorskip("numpy")
    meta = json.loads(e.META.read_text(encoding="utf-8"))
    assert meta["passages_sha256"] == hashlib.sha256(e.PASSAGES.read_bytes()).hexdigest()
    with np.load(e.OUTPUT, allow_pickle=False) as z:
        ids, dense = z["ids"], z["dense"]
    assert list(ids) == [p["passage_id"] for p in e.read_passages()]
    assert dense.shape == (len(ids), meta["dim"])
    assert hashlib.sha256(dense.tobytes()).hexdigest() == meta["dense_sha256"]
    assert np.allclose(np.linalg.norm(dense, axis=1), 1.0, atol=1e-4)
