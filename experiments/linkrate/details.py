"""구현 세부 I1~I5와 I6 (기준 문서에 없어 아직 확정하지 않은 것).

`SYNTHETIC`은 지어낸 자료로 코드를 시험하기 위한 가정이다. 실제 측정은 이 값을 쓰지 않는다.
실제 측정은 사용자가 승인한 값이 적힌 `details.confirmed.json`이 있어야만 시작한다.
이 파일은 승인 전에는 만들지 않는다.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, fields
from pathlib import Path

from src.ingestion.store import sha256

from .config import Stop

CHOICES = {
    "changelog_entry_unit": ("top_level_bullet", "line"),                     # I2
    "gate_match": ("ascii_word_case_sensitive", "ascii_word_ignore_case"),    # I3
    "changelog_link": ("url_only", "url_or_number"),                          # I4
    "changelog_duplicates": ("once_per_pr", "every_occurrence"),              # I5
    "test_dir": ("top_level_only", "any_segment"),                            # I6
}


@dataclass(frozen=True)
class Details:
    search_queries: tuple          # I1. "{n}"에 KEP 번호가 들어간다
    changelog_entry_unit: str
    gate_match: str
    changelog_link: str
    changelog_duplicates: str
    test_dir: str                  # I6. 기준 4절 ③의 `test/`가 어느 위치까지인지

    def __post_init__(self):
        if not self.search_queries or any("{n}" not in q for q in self.search_queries):
            raise Stop("I1: 검색어마다 {n}이 있어야 한다")
        for name, allowed in CHOICES.items():
            if getattr(self, name) not in allowed:
                raise Stop(f"{name}: {allowed} 중 하나여야 한다")


SYNTHETIC = Details(
    search_queries=('repo:kubernetes/kubernetes type:pr in:title,body "enhancements/issues/{n}"',
                    'repo:kubernetes/kubernetes type:pr in:title,body "KEP-{n}"'),
    changelog_entry_unit="top_level_bullet",
    gate_match="ascii_word_case_sensitive",
    changelog_link="url_only",
    changelog_duplicates="once_per_pr",
    test_dir="top_level_only",
)


def load_confirmed(path: Path) -> Details:
    """승인 기록이 없는 값으로는 실제 측정을 하지 않는다. 빠진 항목을 기본값으로 메우지 않는다."""
    if not path.is_file():
        raise Stop(f"확정한 구현 세부가 없음: {path.name} (I1~I6을 승인받은 뒤 만든다)")
    data = json.loads(path.read_text(encoding="utf-8"))
    names = [f.name for f in fields(Details)]
    missing = [k for k in ["status", "approved_by", "approved_on", *names] if not data.get(k)]
    if missing:
        raise Stop(f"{path.name}에 빠진 항목: {missing}")
    if data["status"] != "confirmed":
        raise Stop(f"{path.name}의 status가 confirmed가 아님")
    return Details(**{k: tuple(data[k]) if k == "search_queries" else data[k] for k in names})


def pin(state: Path, path: Path) -> str:
    """첫 실제 실행 때 해시를 남기고, 그 뒤에 파일이 바뀌면 멈춘다 (결과를 본 뒤 바꾸지 않기 위해)."""
    current = sha256(path.read_bytes())
    saved = state / "details.sha256"
    if saved.exists():
        if saved.read_text(encoding="utf-8").strip() != current:
            raise Stop("첫 실행 뒤에 구현 세부가 바뀜. 바꾸지 말고 보고한다")
    else:
        state.mkdir(parents=True, exist_ok=True)
        with saved.open("x", encoding="utf-8") as f:
            f.write(current + "\n")
    return current
