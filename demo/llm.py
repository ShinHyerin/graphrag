"""LLM 호출부. 제공자를 바꿀 수 있게 generate() 하나만 약속한다.

새 제공자는 LLM과 같은 모양의 클래스를 만들어 PROVIDERS에 더하면 된다. 지금은 Ollama만 있다.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Protocol


class LLMError(RuntimeError):
    """답변을 믿고 쓸 수 없는 상태. 부분 결과를 답처럼 보여 주지 않고 멈춘다."""


@dataclass(frozen=True)
class Reply:
    text: str
    model: str
    prompt_tokens: int = 0
    output_tokens: int = 0
    load_seconds: float = 0.0  # 모델을 GPU에 올린 시간. 생성이 느린 것과 구분한다


class LLM(Protocol):
    def generate(self, system: str, user: str) -> Reply: ...


class Ollama:
    # 이 PC에 이미 있던 모델. 라이선스가 비상업 연구용(EXAONE 1.1-NC)이다
    MODEL = "hf.co/LGAI-EXAONE/EXAONE-3.5-7.8B-Instruct-GGUF:Q4_K_M"
    # 근거 4,000토큰(BGE-M3 기준)과 지시문, 답변이 들어가는 크기. 더 키우면 8GB VRAM을 넘을 수 있다
    CONTEXT, MAX_OUTPUT = 8192, 700

    def __init__(self, model: str | None = None, url: str | None = None, timeout: float = 600):
        self.model = model or self.MODEL
        self.url = (url or os.getenv("OLLAMA_URL") or "http://127.0.0.1:11434").rstrip("/")
        self.timeout = timeout

    def generate(self, system: str, user: str) -> Reply:
        body = {"model": self.model, "stream": False,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                # 답을 내면 바로 내린다. 다음 질문의 임베딩 모델과 8GB VRAM을 나눠 써야 한다
                "keep_alive": 0,
                # 같은 질문에 되도록 같은 답이 나오게 무작위성을 끈다
                "options": {"temperature": 0, "seed": 0, "num_ctx": self.CONTEXT, "num_predict": self.MAX_OUTPUT}}
        request = urllib.request.Request(self.url + "/api/chat", json.dumps(body).encode(),
                                         {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                data = json.load(response)
        except urllib.error.HTTPError as error:
            raise LLMError(f"Ollama 오류 {error.code}: {error.read().decode('utf-8', 'replace')[:300]}") from error
        except (urllib.error.URLError, TimeoutError) as error:
            raise LLMError(f"Ollama에 연결하지 못함({self.url}). `ollama serve`가 켜져 있는지 확인: {error}") from error
        return self.read(data)

    def read(self, data: dict) -> Reply:
        used, made = data.get("prompt_eval_count", 0), data.get("eval_count", 0)
        # Ollama는 넘친 입력을 알리지 않고 자른다. 근거가 빠진 채 답하게 두지 않는다
        if used + self.MAX_OUTPUT > self.CONTEXT:
            raise LLMError(f"입력 {used}토큰이 커서 근거가 잘렸을 수 있음(한도 {self.CONTEXT})")
        if data.get("done_reason") == "length":
            raise LLMError(f"답변이 {self.MAX_OUTPUT}토큰에서 끊김")
        return Reply(data["message"]["content"].strip(), data.get("model", self.model), used, made,
                     data.get("load_duration", 0) / 1e9)


PROVIDERS = {"ollama": Ollama}
