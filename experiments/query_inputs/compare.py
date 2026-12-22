"""문항의 질문에서 코드로 뽑은 입력을 손으로 적은 예상값과 대조한다. 추출에는 질문 문장만 쓴다.

실행: python experiments/query_inputs/compare.py           # 대조만 함
      python experiments/query_inputs/compare.py --write   # 코드 값으로 v7 문항 파일을 새로 만든다
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from src.chunking.build import PASSAGES  # noqa: E402
from src.retrieval import terms  # noqa: E402

QUESTIONS = ROOT / "research" / "evaluation" / "PILOT_QUESTIONS_v6.jsonl"
OUTPUT = QUESTIONS.with_name("PILOT_QUESTIONS_v7.jsonl")


def lines(path: Path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").split("\n") if line]


def main() -> None:
    names = terms.corpus_names(lines(PASSAGES))
    general = terms.load_general_words()
    rows = lines(QUESTIONS)
    for row in rows:
        question, expected = row["input"]["question_en"], row["input"]["template_inputs"]
        actual = terms.template_inputs(question, names, general)
        print(row["id"], question)
        for key, value in actual.items():
            mark = "같음" if value == expected.get(key) else f"다름 (예상 {expected.get(key)})"
            print(f"  {key}: {value}  {mark}")
        # 평가 기준 3절: 다르면 코드의 값을 쓴다. 정답(gold)은 그대로 옮긴다
        row["input"]["template_inputs"] = {**expected, **actual}
    if "--write" not in sys.argv[1:]:
        return
    payload = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    with OUTPUT.open("x", encoding="utf-8") as f:  # 있으면 실패: 덮어쓰지 않는다
        f.write(payload)
    print("작성:", OUTPUT.name, hashlib.sha256(payload.encode()).hexdigest())


if __name__ == "__main__":
    main()
