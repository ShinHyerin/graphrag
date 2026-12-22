"""passage 파일 전체의 dense 벡터를 만든다. 모든 검색 방법이 같은 벡터를 쓴다.

실행: python -m src.embedding.embed_passages   (결과 파일이 있으면 덮어쓰지 않고 멈춘다)
입력은 passage 파일뿐이고 네트워크를 쓰지 않는다. sparse 벡터는 C1(BM25+dense)에 필요 없어 만들지 않는다.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

from src.chunking.build import PASSAGES
from src.embedding import bge_m3

OUTPUT = PASSAGES.with_name("embeddings_v2_bge-m3.npz")
META = PASSAGES.with_name("embeddings_v2_bge-m3.json")
# 512토큰 입력의 처리량은 배치 2부터 거의 늘지 않는다(벤치마크). 8GB GPU에서 여유 있는 값
BATCH = 8
MAX_LENGTH = 1024


def passage_input(passage: dict) -> str:
    """임베딩 입력. passage의 tokens를 잴 때와 같은 형식이어야 길이 검사가 맞다."""
    return passage["header"] + "\n" + passage["text"]


def read_passages() -> list[dict]:
    return [json.loads(line) for line in PASSAGES.read_text(encoding="utf-8").split("\n") if line]


def encode(model, texts: list[str], batch_size: int):
    """길이가 비슷한 것끼리 묶어 패딩을 줄이고, 결과는 입력 순서로 돌려준다."""
    import numpy as np

    order = sorted(range(len(texts)), key=lambda i: (len(texts[i]), i))
    dense = np.zeros((len(texts), model.backbone.config.hidden_size), dtype=np.float32)
    for start in range(0, len(order), batch_size):
        rows = order[start:start + batch_size]
        batch = model.tokenizer([texts[i] for i in rows], padding=True, return_tensors="pt").to(model.device)
        dense[rows] = model.forward(batch["input_ids"], batch["attention_mask"])[0].cpu().numpy()
    return dense


def main() -> None:
    import numpy as np
    import sentence_transformers
    import torch
    import transformers

    if OUTPUT.exists() or META.exists():
        raise SystemExit(f"이미 있음: {OUTPUT.name} (덮어쓰지 않는다)")
    passages = read_passages()
    texts = [passage_input(p) for p in passages]
    started = time.perf_counter()
    model = bge_m3.BgeM3(bge_m3.model_dir(), device="cuda", dtype="fp16")
    loaded = time.perf_counter()
    # 잘림은 조용히 일어나므로 인코더의 토크나이저로 먼저 센다
    lengths = [len(ids) for ids in model.tokenizer(texts)["input_ids"]]
    assert max(lengths) <= MAX_LENGTH, "잘리는 passage가 있음"
    assert lengths == [p["tokens"] for p in passages], "저장한 토큰 수와 인코더 입력 길이가 다름"
    torch.cuda.reset_peak_memory_stats()
    before = time.perf_counter()
    dense = encode(model, texts, BATCH)
    seconds = time.perf_counter() - before
    assert np.isfinite(dense).all()

    with OUTPUT.open("xb") as f:
        np.savez(f, ids=np.array([p["passage_id"] for p in passages]), dense=dense)
    meta = {
        "model": bge_m3.MODEL_ID, "revision": bge_m3.REVISION, "device": "cuda", "dtype": "fp16",
        "input": "header + \"\\n\" + text", "batch": BATCH,
        "passages_file": PASSAGES.name, "passages_sha256": hashlib.sha256(PASSAGES.read_bytes()).hexdigest(),
        "count": int(dense.shape[0]), "dim": int(dense.shape[1]),
        "tokens_total": sum(lengths), "tokens_max": max(lengths),
        # npz에는 저장 시각이 들어가므로 재현 비교는 벡터 바이트의 해시로 한다
        "dense_sha256": hashlib.sha256(dense.tobytes()).hexdigest(),
        "load_seconds": round(loaded - started, 1), "encode_seconds": round(seconds, 1),
        "gpu_peak_mib": round(torch.cuda.max_memory_allocated() / 2**20), "api_cost_usd": 0,
        "versions": {"torch": torch.__version__, "transformers": transformers.__version__,
                     "sentence-transformers": sentence_transformers.__version__, "numpy": np.__version__},
    }
    with META.open("x", encoding="utf-8") as f:
        f.write(json.dumps(meta, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps(meta, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
