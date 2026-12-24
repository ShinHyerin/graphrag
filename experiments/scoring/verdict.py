"""결정 문서 9.5의 판정 규칙(정오표 E-12로 보완). 채점 보고서를 읽어 다음 행동을 정한다.

실행: python -m experiments.scoring.verdict --report <score.py가 만든 JSON>
방법의 우열을 말하지 않는다. MVP로 갈지, 데이터셋을 확정할지를 정하는 용도다.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from experiments.scoring.score import BASELINES, REFERENCE

BUDGET = 4000  # 9.5는 4k 기준이다
GRAPH = ("C4-1", "C4-2")
# 9.5는 E2 결과로만 판정한다. E1 코퍼스의 보고서가 들어오면 판정이 아니라 참고라고 표시한다.
E1_CORPUS = "f928abc3675570debd40b8d2827195f544d3b8ce36a7027c0ca85a010748e13e"

VERDICTS = {
    "EASY": ("D 유형이 예상보다 쉬움", "더 어려운 D 유형을 만들 수 있는지 확인. 못 만들면 KG-RAG(Cypher)와 H2 중심으로 전환"),
    "ROOM": ("그래프 검색을 검증할 여지가 있음", "9.3의 나머지 기준(이슈→PR 연결률 70% 포함)을 채우면 데이터셋 확정"),
    "RANKING": ("링크로는 닿지만 순위가 낮아 예산에 들지 못함", "확정 보류. D 유형을 10개로 늘려 새 문항에서 순위 방식을 비교"),
    "LINK": ("연결이나 추출의 문제", "링크 규칙을 보완해 한 번 재시험. 그래도 안 되면 확정 보류"),
    "UNDECIDED": ("판단하기에 부족", "D 유형을 10개로 늘려 다시 확인"),
}


def decide(rows: list[dict]) -> dict:
    """위에서부터 처음 맞는 규칙 하나를 쓴다. M2(음성 대조)는 판정에 넣지 않고 경고로만 쓴다."""
    table = {(r["query_id"], r["method"]): r for r in rows if r["budget"] == BUDGET}
    lacking = [(q, m) for q in REFERENCE for m in BASELINES + GRAPH if (q, m) not in table]
    if lacking:
        raise ValueError(f"판정에 필요한 결과가 없음: {lacking}")

    def missed(query, method):
        return {d["element_id"] for d in table[query, method]["elements"] if not d["recovered"]}

    def having(method, key, wanted, skip_fallback=False):
        """대체된 문항의 C4 후보는 C1의 전체 순위라 모든 passage가 들어 있다. 링크로 닿은 것이 아니므로 뺀다."""
        return sorted(d["element_id"] for q in REFERENCE for d in table[q, method]["elements"]
                      if d["element_id"] in wanted and d[key] and not (skip_fallback and table[q, method]["fallback"]))

    questions = {m: [q for q in REFERENCE if missed(q, m)] for m in BASELINES}
    shared = {e for q in REFERENCE for e in set.intersection(*(missed(q, m) for m in BASELINES))}
    recovered = {m: having(m, "recovered", shared) for m in GRAPH}
    reached = {m: having(m, "reachable", shared, skip_fallback=True) for m in GRAPH}

    if not all(questions.values()):
        code = "EASY"
    elif any(len(found) < 2 for found in questions.values()) or not shared:
        code = "UNDECIDED"  # 셋이 서로 다른 요소를 놓쳤다면 C4가 메울 공통의 빈틈이 없다
    elif any(recovered.values()):
        code = "ROOM"
    elif any(2 * len(found) >= len(shared) for found in reached.values()):
        code = "RANKING"
    else:
        code = "LINK"
    control = [m for m in BASELINES + GRAPH if ("M2", m) not in table or missed("M2", m)]
    return {"code": code, "verdict": VERDICTS[code][0], "next": VERDICTS[code][1],
            "questions_with_misses": questions, "missed_by_all_baselines": sorted(shared),
            "recovered_by_c4": recovered, "reached_by_c4": reached, "control_failed": control}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    report = json.loads(args.report.read_text(encoding="utf-8"))
    result = decide(report["rows"])
    if report["corpus_version"] == E1_CORPUS:
        print("참고: E1 결과다. 9.5는 E2로만 판정하므로 아래는 판정이 아니다.")
    if result["control_failed"]:
        print(f"경고: M2(음성 대조)를 놓친 방법 {result['control_failed']}. 판정 전에 검색 설정을 확인한다.")
    print(json.dumps(result, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
