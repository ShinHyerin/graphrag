"""BGE-M3 로더와 인코더.

FlagEmbedding을 쓰지 않는 이유: 의존성에 peft(파인튜닝 패키지)가 들어 있다.
대신 sentence-transformers로 모델을 읽고, sparse 가중치 계산만 여기서 직접 한다.
"""
from __future__ import annotations

from pathlib import Path

MODEL_ID = "BAAI/bge-m3"
# 결과를 다시 만들 수 있게 모델 버전을 commit으로 고정한다
REVISION = "5617a9f61b028005a4858fdac845db406aefb181"
# onnx(2.3GB)와 그림은 쓰지 않으므로 받지 않는다. colbert_linear.pt는 이번 검증 범위 밖이다.
FILES = [
    "1_Pooling/config.json", "config.json", "config_sentence_transformers.json", "modules.json",
    "pytorch_model.bin", "sentence_bert_config.json", "sentencepiece.bpe.model", "sparse_linear.pt",
    "special_tokens_map.json", "tokenizer.json", "tokenizer_config.json", "README.md",
]


def model_dir(download: bool = False) -> Path:
    """로컬 캐시의 모델 폴더. download=False면 네트워크를 전혀 쓰지 않는다."""
    from huggingface_hub import snapshot_download

    return Path(snapshot_download(MODEL_ID, revision=REVISION, allow_patterns=FILES,
                                  local_files_only=not download))


def sparse_from_token_weights(input_ids: list[int], weights: list[float], unused: set[int]) -> dict[int, float]:
    """토큰별 가중치를 {토큰 id: 가중치}로 모은다.

    FlagEmbedding과 같은 규칙: 특수 토큰과 0 이하는 버리고, 같은 토큰은 가장 큰 값만 남긴다.
    """
    result: dict[int, float] = {}
    for token_id, weight in zip(input_ids, weights):
        if token_id in unused or weight <= 0:
            continue
        if weight > result.get(token_id, 0.0):
            result[token_id] = weight
    return result


class BgeM3:
    def __init__(self, path: Path, device: str = "cuda", dtype: str = "fp16"):
        import torch
        from sentence_transformers import SentenceTransformer

        torch_dtype = {"fp16": torch.float16, "fp32": torch.float32}[dtype]
        self.device = device
        self.st = SentenceTransformer(str(path), device=device, local_files_only=True,
                                      model_kwargs={"dtype": torch_dtype})
        self.st.eval()
        self.tokenizer = self.st.tokenizer
        transformer = self.st[0]
        # sentence-transformers 버전에 따라 속성 이름이 다르다
        self.backbone = getattr(transformer, "auto_model", None) or transformer.model
        # weights_only=True: .pt는 pickle이라 텐서 외의 객체가 실행되지 않게 막는다
        state = torch.load(Path(path) / "sparse_linear.pt", map_location="cpu", weights_only=True)
        self.sparse_linear = torch.nn.Linear(self.backbone.config.hidden_size, 1)
        self.sparse_linear.load_state_dict(state)
        self.sparse_linear.to(device=device, dtype=torch_dtype).eval()
        t = self.tokenizer
        self.unused_ids = {t.cls_token_id, t.eos_token_id, t.pad_token_id, t.unk_token_id}

    def forward(self, input_ids, attention_mask):
        """한 번의 순전파로 dense(정규화된 CLS 벡터)와 토큰별 sparse 가중치를 함께 만든다."""
        import torch

        with torch.inference_mode():
            hidden = self.backbone(input_ids=input_ids, attention_mask=attention_mask).last_hidden_state
            # 모델의 modules.json 구성(CLS pooling → L2 Normalize)과 같다.
            # fp16 상태로 정규화하면 norm 오차가 커져서 float32로 바꾼 뒤 정규화한다.
            dense = torch.nn.functional.normalize(hidden[:, 0].float(), p=2, dim=-1)
            token_weights = torch.relu(self.sparse_linear(hidden)).squeeze(-1).float()
        return dense, token_weights

    def sparse_dicts(self, input_ids, token_weights) -> list[dict[int, float]]:
        ids, weights = input_ids.tolist(), token_weights.tolist()
        return [sparse_from_token_weights(i, w, self.unused_ids) for i, w in zip(ids, weights)]

    def encode(self, texts: list[str], max_length: int = 1024):
        batch = self.tokenizer(texts, padding=True, truncation=True, max_length=max_length,
                               return_tensors="pt").to(self.device)
        dense, token_weights = self.forward(batch["input_ids"], batch["attention_mask"])
        # 패딩 위치의 가중치는 pad 토큰이라 sparse_dicts에서 걸러진다
        return dense.cpu(), self.sparse_dicts(batch["input_ids"], token_weights)
