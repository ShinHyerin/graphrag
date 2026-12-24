"""E3 주 분석 방법의 반복 실행(설계 외 재현성 확인). 고정한 run.search()를 방법만 줄여 그대로 부른다.

실행: python experiments/e3/verification/repeat.py <새 결과 폴더>
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from experiments.e2 import corpus as shared  # noqa: E402
from experiments.e3 import config, run  # noqa: E402


def main(out: Path) -> None:
    config.check_rules()
    for path, manifest in ((config.QUESTIONS, "e3_questions.sha256"), (config.E3.passages, "e3_passages.sha256"),
                           (config.E3.graph, "e3_graph.sha256")):
        config.check_fixed(path, manifest)
    if not out.resolve().is_relative_to(config.OUT / "runs"):
        raise config.Stop("결과 폴더 위치가 다름")
    out.mkdir()  # 이미 있으면 실패한다
    every = run.selectors
    run.selectors = lambda *args: {m: s for m, s in every(*args).items() if m in run.MAIN}
    with shared.use(config.E3):
        run.search(out)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
