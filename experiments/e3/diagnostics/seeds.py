"""diagnose.py의 뒤를 잇는 확인: 근거와 같은 문서 노드에 있던 시작점이 C1 상위에 든 이유(BM25, dense 순위).

사후 탐색 분석이며 판정에 쓰지 않는다. 같은 설정으로 다시 계산하고, C1 순위가 저장본과 다르면 멈춘다.
실행: python experiments/e3/diagnostics/seeds.py <diagnose.py의 상세 파일> <상세 저장 파일(research/ 아래)>
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from diagnose import RUN, View, read  # noqa: E402
from experiments.e2 import corpus as shared  # noqa: E402
from experiments.e3 import config, run  # noqa: E402
from src.retrieval import hybrid, run_c1  # noqa: E402


def main(traced_path, out_path):
    config.check_rules()
    traced = json.loads(traced_path.read_text(encoding="utf-8"))["traced"]
    with shared.use(config.E3):
        passages, vectors, meta = run_c1.load_corpus()
    graph, _ = run.load_graph()
    view = View(graph, {p["passage_id"] for p in passages if p["published_at"] <= config.TK})
    queries = {q["query_id"]: q for q in run_c1.load_queries(config.QUESTIONS)}
    ranked = json.loads((RUN / "C1.candidates.json").read_text(encoding="utf-8"))
    rows = {(r["method"], r["query_id"]): r["elements"] for r in json.loads((RUN / "report.json").read_text(encoding="utf-8"))["rows"]
            if r["budget"] == 4000}
    encode = run.encoder(meta)
    retriever = hybrid.Hybrid(passages, vectors, encode, config.TK)
    ids = [p["passage_id"] for p in retriever.passages]
    out = []
    for t in traced:
        question = queries[t["query_id"]]["question"]
        if [p["passage_id"] for p, _ in retriever.search(question)] != ranked[t["query_id"]]:
            raise SystemExit("중단: C1 순위가 저장본과 다름")
        lexical = hybrid.ranking(retriever.bm25_scores(question), lambda s: s > 0)
        dense = hybrid.ranking(retriever.vectors @ encode(question), lambda s: True)
        owners = view.owners.get(t["target"], set())
        same = [{"seed": n, "bm25_rank": lexical.index(ids.index(s)) + 1 if ids.index(s) in lexical else None,
                 "dense_rank": dense.index(ids.index(s)) + 1} for n, s in enumerate(t["seeds"], 1) if owners & view.owners.get(s, set())]
        element = [e["element_id"] for e in rows["C5", t["query_id"]]].index(t["element_id"])
        c2j = rows["C2J", t["query_id"]][element]
        out.append({"G": t["G"], "element_number": element + 1, "target_owner_nodes": len(owners), "seeds_in_same_node": same,
                    "c2j_recovered": c2j["recovered"], "c2j_cause": c2j["cause"], "c2j_needed_rank": c2j["needed_rank"],
                    "c4_2_recovered": rows["C4-2", t["query_id"]][element]["recovered"]})
    with out_path.open("x", encoding="utf-8") as f:
        f.write(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    for row in out:
        print(json.dumps(row, ensure_ascii=False))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
