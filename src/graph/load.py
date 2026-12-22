"""규칙으로 만든 그래프를 파일로 저장하고 Neo4j에 적재한다.

실행: python -m src.graph.load           (파일을 만들고, Neo4j에는 넣어 본 뒤 되돌린다)
      python -m src.graph.load --apply   (빈 DB에만 실제로 적재한다)
"""
from __future__ import annotations

import argparse
import json
import os
from collections import Counter
from pathlib import Path

from dotenv import load_dotenv
from neo4j import GraphDatabase

from src.embedding import embed_passages
from src.graph import rules

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "data" / "processed" / "e1" / "graph_v1.json"
DATETIMES = ("published_at", "merged_at", "observed_at")  # 템플릿이 datetime($tk)와 비교한다


def write(tx, graph: dict) -> None:
    for label, rows in graph["nodes"].items():
        converted = "".join(f", n.{k} = datetime(row.{k})" for k in DATETIMES if rows and k in rows[0])
        tx.run(f"UNWIND $rows AS row CREATE (n:{label}) SET n = row{converted}", rows=rows).consume()
    for kind in sorted({e["type"] for e in graph["edges"]}):
        rows = [{"from": e["from"], "to": e["to"],
                 "props": {k: v for k, v in e.items() if k not in ("type", "from", "to")}}
                for e in graph["edges"] if e["type"] == kind]
        tx.run(f"UNWIND $rows AS row MATCH (a {{uid: row.from}}), (b {{uid: row.to}}) "
               f"CREATE (a)-[r:{kind}]->(b) SET r = row.props", rows=rows).consume()


def counts(tx) -> tuple[int, int]:
    return (tx.run("MATCH (n) RETURN count(n) AS n").single()["n"],
            tx.run("MATCH ()-[r]->() RETURN count(r) AS n").single()["n"])


def driver():
    load_dotenv(ROOT / ".env")
    uri, user, password = (os.getenv(k) for k in ("NEO4J_URI", "NEO4J_USERNAME", "NEO4J_PASSWORD"))
    if not (uri and user and password):
        raise SystemExit(".env에 Neo4j 접속 정보가 없음")
    return GraphDatabase.driver(uri, auth=(user, password), notifications_min_severity="OFF")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="되돌리지 않고 실제로 적재한다")
    args = parser.parse_args()
    passages = embed_passages.read_passages()
    graph = rules.build(**rules.read_inputs(passages))
    problems = rules.check(graph, {p["passage_id"] for p in passages})
    if problems:
        raise SystemExit("\n".join(problems[:20]))
    payload = json.dumps(graph, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    if not OUTPUT.exists():
        OUTPUT.write_text(payload, encoding="utf-8")
    elif OUTPUT.read_text(encoding="utf-8") != payload:
        raise SystemExit(f"{OUTPUT.name}이 지금 규칙의 결과와 다름 (덮어쓰지 않는다)")
    print("graph_version", rules.version_of(graph))
    print("노드", {k: len(v) for k, v in graph["nodes"].items()})
    print("관계", dict(Counter(e["type"] for e in graph["edges"])))
    with driver() as db, db.session() as session:
        tx = session.begin_transaction()
        try:
            if counts(tx) != (0, 0):
                raise SystemExit("DB가 비어 있지 않음")
            write(tx, graph)
            expected = (sum(map(len, graph["nodes"].values())), len(graph["edges"]))
            if counts(tx) != expected:
                raise SystemExit(f"적재 수가 다름: {counts(tx)} != {expected}")
            if args.apply:
                tx.commit()
                print("적재함", expected)
            else:
                tx.rollback()
                print("적재 확인 후 되돌림", expected)
        finally:
            tx.close()


if __name__ == "__main__":
    main()
