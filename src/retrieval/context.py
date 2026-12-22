"""검색 결과를 순서대로 렌더링하고 토큰 예산에서 자른다. 모든 검색 방법이 이 파일을 쓴다.

순위 k가 아니라 토큰 예산으로 맞춘다. 머리말과 구분자도 예산에 들어가고, 마지막 passage는 중간에서 잘린다.
"""
from __future__ import annotations

from typing import Callable

SEPARATOR = "\n\n"
Offsets = Callable[[str], list]  # 문자열 -> 토큰마다 (시작, 끝) 글자 위치


def bge_offsets() -> Offsets:
    """예산을 재는 단일 토크나이저(BGE-M3). 특수 토큰은 컨텍스트가 아니므로 세지 않는다."""
    from tokenizers import Tokenizer

    from src.embedding import bge_m3

    tokenizer = Tokenizer.from_file(str(bge_m3.model_dir() / "tokenizer.json"))
    tokenizer.no_truncation()
    return lambda text: tokenizer.encode(text, add_special_tokens=False).offsets


def render(passage: dict) -> str:
    return passage["header"] + "\n" + passage["text"]


def cut(results: list[tuple[dict, float]], budget: int, offsets: Offsets) -> list[dict]:
    """예산 안에 들어가는 항목들. 각 항목의 text는 실제로 컨텍스트에 들어간 부분이다."""
    items: list[dict] = []
    context, used = "", 0
    for passage, score in results:
        start = len(context) + (len(SEPARATOR) if context else 0)
        candidate = context + (SEPARATOR if context else "") + render(passage)
        spans = offsets(candidate)
        if len(spans) > budget:
            candidate = candidate[:spans[budget - 1][1]]
            spans = spans[:budget]
        if len(candidate) <= start:
            break  # 구분자만 들어가고 본문이 한 글자도 남지 않음
        # C3의 사실 블록은 type과 출처를 스스로 갖는다. 원문이 아니므로 근거 회수로 세면 안 된다
        items.append({"rank": len(items) + 1, "type": passage.get("type", "passage"), "text": candidate[start:],
                      "tokens": len(spans) - used, "score": score,
                      "source_chunk_uids": passage["source_chunk_uids"] if "type" in passage else [passage["passage_id"]],
                      "contains_source_text": "type" not in passage})
        context, used = candidate, len(spans)
        if used >= budget:
            break
    return items
