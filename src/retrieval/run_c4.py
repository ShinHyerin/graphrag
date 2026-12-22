"""C4(C1 상위 결과를 seed로 한 고정 홉 확장)를 실행한다.

실행: python -m src.retrieval.run_c4 --hops 1 --queries <질의 JSONL> --out <결과 JSONL>  (--hops 2도 따로 실행)
고정한 graph_v1.json을 직접 읽으므로 Neo4j가 필요 없다(결정 문서의 '투영 스냅샷' 방식).
"""
from __future__ import annotations

import argparse
import json

from src.graph import load, rules
from src.retrieval import hops, run_c1


def settings(graph: dict, count: int) -> dict:
    """config_hash에 들어간다. 그래프나 확장 규칙이 다른 결과가 섞이지 않게 한다."""
    return {"graph_version": rules.version_of(graph), "hops": count, "seeds": hops.SEEDS,
            "direction": "ignored", "facts": None,
            "ranking": "C1 scores, filtered to seeds plus source_ids of nodes within the hops",
            "empty": "fall back to C1"}


def selector(graph: dict, count: int):
    projections: dict[str, hops.Projection] = {}

    def select(query: dict, results: list):
        projection = projections.get(query["tk"])
        if projection is None:
            projection = projections[query["tk"]] = hops.Projection(graph, query["tk"])
        return hops.c4(results, projection, count)

    return select


def main() -> None:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--hops", type=int, choices=(1, 2), required=True)
    args, rest = parser.parse_known_args()
    graph = json.loads(load.OUTPUT.read_text(encoding="utf-8"))
    run_c1.main(f"C4-{args.hops}", selector(graph, args.hops), settings(graph, args.hops), argv=rest)


if __name__ == "__main__":
    main()
