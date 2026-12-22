"""C2(C1 + KEP·게이트·릴리스 필터)를 실행한다.

실행: python -m src.retrieval.run_c2 --queries <질의 JSONL> --out <결과 JSONL>
필터 입력은 질의의 input.template_inputs다. 값을 여기서 고치거나 채우지 않는다.
"""
from __future__ import annotations

from src.retrieval import filters, run_c1

METHOD = "C2"
# config_hash에 들어가 필터 규칙이 다른 결과가 섞이지 않게 한다
FILTER = {"match": "normalized substring in kep_title, kep_gates, gate, header + text; any term",
          "version": "passages with a release only; prerelease counts as its .0",
          "ranking": "C1 scores, filtered", "empty": "fall back to C1"}


def main() -> None:
    run_c1.main(METHOD, lambda query, results: filters.c2(results, query["template_inputs"]), {"filter": FILTER})


if __name__ == "__main__":
    main()
