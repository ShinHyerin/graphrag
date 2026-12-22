"""C2의 필터: C1 순위에서 질문의 대상(terms)과 버전에 맞지 않는 passage를 뺀다.

점수는 다시 계산하지 않는다. C1과의 차이가 필터 하나가 되게 하기 위해서다.
"""
from __future__ import annotations

import re

from src.retrieval import hybrid, terms

NO_MATCH = "필터 뒤 남은 passage가 없음"


def release_ord(release: str | None) -> int | None:
    """v1.31.0-rc.0 -> 1031000. 사전 릴리스는 시점 규칙과 같이 그 마이너의 .0으로 본다."""
    found = re.match(r"v(\d+)\.(\d+)\.(\d+)", release or "")
    return int(found[1]) * 1_000_000 + int(found[2]) * 1_000 + int(found[3]) if found else None


def mentions(passage: dict, wanted: list[str]) -> bool:
    """메타데이터(KEP 제목, 게이트 이름)나 본문에 term이 하나라도 있는가.

    이슈·댓글 passage는 그 이슈의 KEP 제목과 게이트 이름을 물려받아 용어 없는 댓글이 지워지지 않는다.
    본문에는 머리말을 포함한다. BM25와 dense가 보는 문자열과 같고, PR 댓글의 PR 제목이 거기에 있다.
    """
    fields = [passage.get("kep_title"), *(passage.get("kep_gates") or []), passage.get("gate"),
              hybrid.document_text(passage)]
    normalized = [terms.norm(f) for f in fields if f]
    return any(term in f for term in wanted for f in normalized)


def in_version(passage: dict, ver_from: int | None, ver_to: int | None) -> bool:
    """릴리스에 속한 사실만 버전으로 거른다. PR, 댓글, KEP, 게이트 문서는 release가 없어 그대로 남는다."""
    number = release_ord(passage.get("release"))
    if ver_from is None or number is None:
        return True
    return number >= ver_from and (ver_to is None or number <= ver_to)


def c2(results: list[tuple[dict, float]], inputs: dict) -> tuple[list[tuple[dict, float]], str | None]:
    """(결과, 대체 사유). 남는 것이 없으면 C1 결과를 그대로 쓴다."""
    kept = [(p, score) for p, score in results
            if mentions(p, inputs["terms"]) and in_version(p, inputs["ver_from"], inputs["ver_to"])]
    return (kept, None) if kept else (results, NO_MATCH)
