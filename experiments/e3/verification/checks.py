"""E3 실행 앞뒤의 확인.

실행: python experiments/e3/verification/checks.py neo4j          (노드 0, 관계 0이 아니면 실패)
      python experiments/e3/verification/checks.py budget <폴더>  (예산을 넘은 컨텍스트가 있으면 실패)
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))


def neo4j():
    from src.graph import load

    with load.driver() as db, db.session() as session:
        tx = session.begin_transaction()
        try:
            found = load.counts(tx)
        finally:
            tx.rollback()
    print("Neo4j 노드, 관계:", found)
    if found != (0, 0):
        raise SystemExit("Neo4j가 비어 있지 않음")


def budget(folder):
    over = records = 0
    for path in sorted(Path(folder).glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").split("\n"):
            if line:
                row = json.loads(line)
                records += 1
                over += sum(i["tokens"] for i in row["items"]) > row.get("budget", 4000)  # 링크 끊기 기록은 4,000토큰
    print(f"컨텍스트 {records}개 중 예산 초과 {over}개")
    if over or not records:
        raise SystemExit("토큰 예산 확인 실패")


if __name__ == "__main__":
    neo4j() if sys.argv[1] == "neo4j" else budget(sys.argv[2])
