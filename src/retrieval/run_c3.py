"""C3(Cypher 템플릿 3개 + C1 점수)를 실행한다.

실행: python -m src.retrieval.run_c3 --queries <질의 JSONL> --out <결과 JSONL>
그래프는 고정한 graph_v1.json을 빈 DB에 한 트랜잭션으로 넣고, 조회한 뒤 되돌린다.
이렇게 하면 DB에 남아 있던 다른 상태가 결과에 섞이지 않는다.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from src.graph import load, rules
from src.retrieval import facts, run_c1

METHOD = "C3"
CYPHER = Path(__file__).resolve().parent / "cypher"
TEMPLATES = {"T1": "t1_kep_issue_pr_release.cypher", "T2": "t2_gate_states.cypher",
             "T3": "t3_kep_relations.cypher"}


def template_rows(tx, query: dict) -> dict[str, list]:
    """모든 질문에 템플릿 3개를 전부 실행한다(고르면 정답을 아는 사람의 판단이 들어간다)."""
    params = {**query["template_inputs"], "tk": query["tk"]}
    return {name: tx.run((CYPHER / file).read_text(encoding="utf-8"), **params).data()
            for name, file in TEMPLATES.items()}


def settings(graph: dict) -> dict:
    """config_hash에 들어간다. 그래프나 템플릿이 바뀐 결과가 섞이지 않게 한다."""
    return {"graph_version": rules.version_of(graph),
            "templates": {name: hashlib.sha256((CYPHER / f).read_bytes()).hexdigest()
                          for name, f in TEMPLATES.items()},
            "facts": "one block per template before passages; one line per distinct fact",
            "ranking": "C1 scores, filtered to the union of template source_ids", "empty": "fall back to C1"}


def main() -> None:
    graph = json.loads(load.OUTPUT.read_text(encoding="utf-8"))
    with load.driver() as db, db.session() as session:
        tx = session.begin_transaction()
        try:
            if load.counts(tx) != (0, 0):
                raise SystemExit("DB가 비어 있지 않음 (C3는 그래프를 직접 넣었다가 되돌린다)")
            load.write(tx, graph)
            run_c1.main(METHOD, lambda query, results: facts.c3(results, template_rows(tx, query)), settings(graph))
        finally:
            tx.rollback()


if __name__ == "__main__":
    main()
