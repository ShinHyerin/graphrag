"""E3의 단계를 실행한다. 단계마다 승인을 받는다(설계 8절).

실행: python -m experiments.e3.run passages | embed | graph
      python -m experiments.e3.run search --out <폴더>     (문항을 해시로 고정한 뒤)
      python -m experiments.e3.run knockout --out <폴더>
검색은 문항 파일의 id와 input만 읽는다. 정답은 analyze.py만 읽는다.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

from experiments.e2 import corpus as shared
from experiments.e3 import config, corpus, methods
from src.embedding import embed_passages
from src.graph import rules
from src.retrieval import context, filters, hops, run_c1, run_c2, run_c3

MAIN = ("C1", "C2", "C2J", "C4-2", "C5")


def selectors(graph: dict, links: methods.Links, rank: methods.PageRank) -> dict:
    """{방법: select(query, C1 결과)}. C3만 Neo4j가 필요해 따로 실행한다."""
    projection = hops.Projection(graph, config.TK)

    def join(q, r):
        return methods.c2j(r, q["template_inputs"], links)

    def crossed(q, r, narrowed):
        found, fallback = narrowed
        return methods.within(methods.c5(r, rank)[0], found), fallback

    return {"C1": None,
            "C2": lambda q, r: filters.c2(r, q["template_inputs"]),
            "C2J": join,
            "C4-1": lambda q, r: hops.c4(r, projection, 1),
            "C4-2": lambda q, r: hops.c4(r, projection, 2),
            "C5": lambda q, r: methods.c5(r, rank),
            "C2J+PPR": lambda q, r: crossed(q, r, join(q, r)),
            "C4-2+PPR": lambda q, r: crossed(q, r, hops.c4(r, projection, 2))}


def settings(method: str, graph_version: str) -> dict:
    """config_hash에 들어간다. 설정이 다른 결과가 섞이면 채점이 거부된다."""
    if method == "C1":
        return {}
    if method == "C2":
        return {"filter": run_c2.FILTER}
    return {"graph_version": graph_version, "seeds": config.SEEDS, "damping": config.DAMPING,
            "ppr_fusion": "rrf third list, ties by C1 rank", "join": "one step, design 2.1"}


def load_graph() -> tuple[dict, str]:
    graph = json.loads(config.E3.graph.read_text(encoding="utf-8"))
    return graph, rules.version_of(graph)


def encoder(meta: dict):
    from src.embedding import bge_m3

    model = bge_m3.BgeM3(bge_m3.model_dir(), device="cuda", dtype=meta["dtype"])
    return lambda text: model.encode([text])[0][0].numpy()


def write(path: Path, records: list[dict], extra: dict, ranked: dict) -> None:
    for target, text in ((path, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records)),
                         (path.with_suffix(".config.json"), json.dumps(extra, ensure_ascii=False, indent=1) + "\n"),
                         (path.with_suffix(".candidates.json"), json.dumps(ranked, ensure_ascii=False) + "\n")):
        with target.open("x", encoding="utf-8") as f:
            f.write(text)


def search(out: Path) -> None:
    passages, vectors, meta = run_c1.load_corpus()
    graph, version = load_graph()
    queries = run_c1.load_queries(config.QUESTIONS)
    chosen = selectors(graph, methods.Links(graph, config.TK),
                       methods.PageRank(graph, config.TK, [p["passage_id"] for p in passages if p["published_at"] <= config.TK]))
    encode, offsets = encoder(meta), context.bge_offsets()
    for method, select in chosen.items():
        ranked: dict = {}
        extra = settings(method, version)
        records = run_c1.run(queries, passages, vectors, meta, encode, offsets, method=method, select=select,
                             extra=extra, ranked=ranked)
        write(out / f"{method}.jsonl", records, {**run_c1.config(meta, method), **extra}, ranked)
        print(method, len(records), flush=True)


def knockout(out: Path) -> None:
    """링크를 끊은 그래프로 C2J와 C5를 다시 잰다. C1 검색은 문항마다 한 번만 한다."""
    passages, vectors, meta = run_c1.load_corpus()
    graph, _ = load_graph()
    queries = run_c1.load_queries(config.QUESTIONS)
    retriever = run_c1.hybrid.Hybrid(passages, vectors, encoder(meta), config.TK)
    found = {q["query_id"]: retriever.search(q["question"]) for q in queries}
    offsets, ids = context.bge_offsets(), [p["passage_id"] for p in retriever.passages]
    rng = random.Random(config.SEED)
    with (out / "knockout.jsonl").open("x", encoding="utf-8") as f:
        for rate in config.KNOCKOUT_RATES:
            for repeat in range(config.KNOCKOUT_REPEATS):
                cut = methods.knock_out(graph, rate, rng)
                chosen = selectors(cut, methods.Links(cut, config.TK), methods.PageRank(cut, config.TK, ids))
                for q in queries:
                    for method in ("C2J", "C5"):
                        results, _ = chosen[method](q, found[q["query_id"]])
                        f.write(json.dumps({"query_id": q["query_id"], "method": method, "rate": rate, "repeat": repeat,
                                            "items": context.cut(results, config.MAIN_BUDGET, offsets)}, ensure_ascii=False) + "\n")
            print("끊은 비율", rate, flush=True)


def main(argv: list[str]) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("step", choices=("passages", "embed", "graph", "search", "knockout"))
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    config.check_fixed(config.DESIGN, "e3_design.sha256")
    if args.step in ("search", "knockout"):
        config.check_rules()
        config.check_fixed(config.QUESTIONS, "e3_questions.sha256")
        config.check_fixed(config.E3.passages, "e3_passages.sha256")
        config.check_fixed(config.E3.graph, "e3_graph.sha256")
        # 원문이 든 결과가 git에 올라가지 않는 폴더에만 쓴다
        if not args.out or not args.out.resolve().is_relative_to(config.OUT / "runs"):
            raise config.Stop(f"--out은 {config.OUT / 'runs'} 아래여야 함")
        args.out.mkdir(parents=True, exist_ok=True)
    with shared.use(config.E3):
        if args.step == "passages":
            corpus.write_passages()
        elif args.step == "graph":
            corpus.write_graph()
        elif args.step == "knockout":
            knockout(args.out)
        else:
            before, sys.argv = sys.argv, ["e3", "--queries", str(config.QUESTIONS), "--out", str((args.out or Path()) / "C3.jsonl")]
            try:
                if args.step == "embed":
                    embed_passages.main()
                else:
                    search(args.out)
                    run_c3.main()  # 빈 Neo4j에 넣어 조회한 뒤 되돌린다(E1·E2와 같은 코드)
            finally:
                sys.argv = before


if __name__ == "__main__":
    main(sys.argv[1:])
