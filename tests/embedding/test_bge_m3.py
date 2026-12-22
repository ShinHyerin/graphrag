"""BGE-M3 코드 검증. model 표시가 붙은 시험은 모델이 캐시에 없으면 건너뛴다."""
import os

import pytest

from src.embedding import bge_m3
from src.embedding.benchmark import exact_length_ids, next_batch_allowed

os.environ.setdefault("HF_HUB_OFFLINE", "1")


def test_sparse_drops_special_and_zero_and_keeps_max():
    ids = [0, 10, 11, 10, 12, 2, 1]
    weights = [9.0, 0.2, 0.0, 0.7, 0.3, 9.0, 9.0]
    assert bge_m3.sparse_from_token_weights(ids, weights, unused={0, 1, 2, 3}) == {10: 0.7, 12: 0.3}


@pytest.mark.parametrize("length", [8, 128, 1024])
def test_exact_length_ids(length):
    ids = exact_length_ids([5, 6, 7], bos=0, eos=2, length=length, offset=4)
    assert len(ids) == length and ids[0] == 0 and ids[-1] == 2


def test_batch_guard():
    # 기본 1000MB, 배치 4에서 2000MB → 배치 8은 3000MB, 32는 9000MB로 예측
    assert next_batch_allowed(1000, 2000, 4, 8, total_mb=8000)
    assert not next_batch_allowed(1000, 2000, 4, 32, total_mb=8000)


@pytest.fixture(scope="module")
def model():
    torch = pytest.importorskip("torch")
    try:
        path = bge_m3.model_dir()
    except Exception as error:  # 캐시에 없을 때
        pytest.skip(f"모델이 캐시에 없음: {type(error).__name__}")
    cuda = torch.cuda.is_available()
    return bge_m3.BgeM3(path, device="cuda" if cuda else "cpu", dtype="fp16" if cuda else "fp32")


@pytest.mark.model
def test_dense_is_1024_dim_and_normalized(model):
    dense, _ = model.encode(["hello world", "서비스 프록시"])
    assert tuple(dense.shape) == (2, 1024)
    assert dense.norm(dim=-1).tolist() == pytest.approx([1.0, 1.0], abs=1e-5)


@pytest.mark.model
def test_dense_matches_sentence_transformers(model):
    text = "The proxy writes forwarding rules on each node."
    dense, _ = model.encode([text])
    reference = model.st.encode([text])
    assert float((dense.numpy() * reference).sum()) == pytest.approx(1.0, abs=1e-3)


@pytest.mark.model
def test_padding_does_not_change_result(model):
    short = "kernel version"
    alone_dense, alone_sparse = model.encode([short])
    batch_dense, batch_sparse = model.encode([short, "a much longer sentence " * 20])
    assert float((alone_dense[0] * batch_dense[0]).sum()) == pytest.approx(1.0, abs=1e-3)
    assert alone_sparse[0]
    assert set(alone_sparse[0]) == set(batch_sparse[0])
    assert not set(alone_sparse[0]) & model.unused_ids
