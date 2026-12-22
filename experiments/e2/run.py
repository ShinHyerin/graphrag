"""E1의 각 단계를 E2 코퍼스로 실행한다. 단계의 인자는 원래 명령과 같다.

실행: python -m experiments.e2.run passages | embed | graph
      python -m experiments.e2.run c1 | c2 | c3 | c4 --queries <파일> --out <파일>   (c4는 --hops 1|2)
      python -m experiments.e2.run score | facts <원래 인자>
      python -m experiments.e2.run --as-e1 <빈 폴더> <단계>   (E1 자료로 실행해 E1 결과가 그대로 나오는지 본다)
"""
from __future__ import annotations

import sys
from pathlib import Path

from experiments.e2 import corpus
from experiments.scoring import fact_recall, score
from src.chunking import build
from src.embedding import embed_passages
from src.graph import load
from src.retrieval import run_c1, run_c2, run_c3, run_c4

STEPS = {"passages": build.main, "embed": embed_passages.main, "graph": load.main, "c1": run_c1.main, "c2": run_c2.main,
         "c3": run_c3.main, "c4": run_c4.main, "score": score.main, "facts": fact_recall.main}


def refuse_e1(paths) -> None:
    """E1 폴더에는 어떤 단계도 쓰지 않는다."""
    for path in paths:
        if Path(path).resolve().is_relative_to(corpus.E1_DIR):
            raise SystemExit(f"E1 폴더에는 쓰지 않는다: {path}")


def main(argv: list[str]) -> None:
    target = corpus.E2
    if argv[:1] == ["--as-e1"]:
        target = corpus.Corpus(corpus.E1_MANIFEST, Path(argv[1]).resolve())
        argv = argv[2:]
    if not argv or argv[0] not in STEPS:
        raise SystemExit(f"단계: {', '.join(STEPS)}")
    step, rest = argv[0], argv[1:]
    refuse_e1([target.out_dir] + [rest[i + 1] for i, a in enumerate(rest[:-1]) if a == "--out"]
              + [a.split("=", 1)[1] for a in rest if a.startswith("--out=")])
    # build.main()은 있는 파일을 덮어쓴다. 고정한 passage가 바뀌지 않게 여기서 막는다
    if step == "passages" and target.passages.exists():
        raise SystemExit(f"이미 있음: {target.passages} (덮어쓰지 않는다)")
    target.out_dir.mkdir(parents=True, exist_ok=True)
    before = sys.argv
    sys.argv = [step, *rest]  # 각 단계가 자기 인자를 sys.argv에서 읽는다
    try:
        with corpus.use(target):
            STEPS[step]()
    finally:
        sys.argv = before


if __name__ == "__main__":
    main(sys.argv[1:])
