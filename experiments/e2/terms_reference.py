"""KEP 62개 어휘로 terms를 다시 뽑아 v7과 비교한다(정오표 E-13). 결과는 참고 실행에만 쓴다.

실행: python -m experiments.e2.terms_reference
추출 규칙은 src/retrieval/terms.py 그대로다. 새 제목의 일반 단어도 걸러지도록 일반 단어 목록만 62개 어휘로 따로 만든다.
"""
from __future__ import annotations

import json
from pathlib import Path

from experiments.e2.corpus import E2, ROOT, lines
from experiments.query_inputs import build_general_words
from src.retrieval import terms

QUESTIONS = ROOT / "research" / "evaluation" / "PILOT_QUESTIONS_v7.jsonl"
OUTPUT = QUESTIONS.with_name("E2_TERMS_REFERENCE.jsonl")


def general_words(passages: Path, output: Path) -> set[str]:
    """기존 생성 코드를 다른 passage와 출력 경로로 실행한다. 기존 목록은 고치지 않는다."""
    before = build_general_words.PASSAGES, terms.GENERAL_WORDS
    build_general_words.PASSAGES, terms.GENERAL_WORDS = passages, output
    try:
        if not output.exists():
            build_general_words.main()
        return terms.load_general_words()
    finally:
        build_general_words.PASSAGES, terms.GENERAL_WORDS = before


def extracted(rows: list[dict], names: list[str], general: set[str]) -> tuple[list[dict], list[str]]:
    """terms만 새 값으로 바꾼 문항과, 값이 달라진 문항의 설명."""
    new, changed = [], []
    for row in rows:
        given = row["input"]["template_inputs"]
        found = terms.extract_terms(row["input"]["question_en"], names, general)
        if found != given["terms"]:
            changed.append(f"{row['id']}: {given['terms']} -> {found}")
        new.append({**row, "input": {**row["input"], "template_inputs": {**given, "terms": found}}})
    return new, changed


def main() -> None:
    general = general_words(E2.passages, E2.out_dir / "general_words.txt")
    rows, changed = extracted(lines(QUESTIONS), terms.corpus_names(lines(E2.passages)), general)
    if not changed:
        print("v7과 모두 같음. 참고 실행이 필요 없다")
        return
    print("\n".join(changed))
    with OUTPUT.open("x", encoding="utf-8") as f:
        f.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    print(f"-> {OUTPUT.name} (C2, C3 참고 실행용)")


if __name__ == "__main__":
    main()
