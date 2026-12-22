"""C1(BM25 + dense, RRF)을 실행해 검색 결과를 JSONL로 남긴다.

실행: python -m src.retrieval.run_c1 --queries <질의 JSONL> --out <결과 JSONL>
질의 파일에서는 id와 input만 읽는다. 다른 필드는 읽는 즉시 버린다.
다른 방법(C2)은 select로 C1 순위를 고쳐 이 실행 코드를 함께 쓴다.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

from src.chunking.build import PASSAGES
from src.embedding import bge_m3, embed_passages
from src.retrieval import context, hybrid

METHOD = "C1"
BUDGETS = (4000, 2000)  # 주 예산, 보조 예산


def load_queries(path: Path) -> list[dict]:
    queries = []
    for line in path.read_text(encoding="utf-8").split("\n"):
        if not line:
            continue
        row = json.loads(line)
        query = {"query_id": row["id"], "question": row["input"]["question_en"], "tk": row["input"]["tk"]["value"]}
        if "template_inputs" in row["input"]:
            given = row["input"]["template_inputs"]
            query["template_inputs"] = {k: given[k] for k in ("terms", "ver_from", "ver_to")}
        queries.append(query)
    return queries


def config(meta: dict, method: str = METHOD) -> dict:
    return {"method": method, "rrf_k": hybrid.RRF_K, "depth": "all",
            "bm25": {"k1": hybrid.BM25_K1, "b": hybrid.BM25_B, "method": hybrid.BM25_METHOD,
                     "stopwords": hybrid.BM25_STOPWORDS, "stemmer": None},
            "model": bge_m3.MODEL_ID, "revision": bge_m3.REVISION, "dtype": meta["dtype"],
            "document": "header + \"\\n\" + text", "separator": context.SEPARATOR,
            "budget_tokenizer": "bge-m3, special tokens excluded",
            "passages_sha256": meta["passages_sha256"], "dense_sha256": meta["dense_sha256"]}


def load_corpus():
    """passage와 벡터를 읽고, 벡터가 지금 passage 파일로 만든 것인지 확인한다."""
    import numpy as np

    meta = json.loads(embed_passages.META.read_text(encoding="utf-8"))
    if hashlib.sha256(PASSAGES.read_bytes()).hexdigest() != meta["passages_sha256"]:
        raise SystemExit("passage 파일이 임베딩을 만든 때와 다름")
    passages = embed_passages.read_passages()
    with np.load(embed_passages.OUTPUT, allow_pickle=False) as z:
        ids, vectors = z["ids"], z["dense"]
    if list(ids) != [p["passage_id"] for p in passages]:
        raise SystemExit("벡터와 passage의 순서가 다름")
    return passages, vectors, meta


def run(queries: list[dict], passages, vectors, meta, encode_query, offsets, budgets=BUDGETS,
        method: str = METHOD, select=None, extra: dict | None = None, ranked: dict | None = None) -> list[dict]:
    """select(query, C1 결과) -> (결과, 대체 사유). 없으면 C1 결과를 그대로 쓴다.

    ranked를 주면 질의별 후보 passage를 순위 순서로 담는다. 채점에서 '예산 밖'과 '후보에 없음'을 가른다.
    """
    settings = {**config(meta, method), **(extra or {})}
    digest = hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()
    retrievers: dict[str, hybrid.Hybrid] = {}
    records = []
    for q in queries:
        retriever = retrievers.get(q["tk"])
        if retriever is None:
            retriever = retrievers[q["tk"]] = hybrid.Hybrid(passages, vectors, encode_query, q["tk"])
        started = time.perf_counter()
        results = retriever.search(q["question"])
        results, fallback = select(q, results) if select else (results, None)
        latency = round((time.perf_counter() - started) * 1000, 1)
        if ranked is not None:
            ranked[q["query_id"]] = [p["passage_id"] for p, _ in results if "type" not in p]
        for budget in budgets:
            records.append({
                "query_id": q["query_id"], "method": method, "budget": budget, "config_hash": digest,
                "corpus_version": meta["passages_sha256"], "graph_version": settings.get("graph_version"), "as_of": q["tk"],
                "items": context.cut(results, budget, offsets), "llm_calls": [], "latency_ms": latency,
                "fallback_used": fallback is not None, "fallback_reason": fallback, "parse_failures": 0})
    return records


def main(method: str = METHOD, select=None, extra: dict | None = None, argv: list | None = None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--queries", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.out.exists():
        raise SystemExit(f"이미 있음: {args.out} (덮어쓰지 않는다)")
    queries = load_queries(args.queries)
    if method in ("C2", "C3") and any("template_inputs" not in q for q in queries):
        raise SystemExit("필터 입력(template_inputs)이 없는 질의가 있음")
    passages, vectors, meta = load_corpus()
    model = bge_m3.BgeM3(bge_m3.model_dir(), device="cuda", dtype=meta["dtype"])
    ranked: dict[str, list] = {}
    records = run(queries, passages, vectors, meta, lambda text: model.encode([text])[0][0].numpy(),
                  context.bge_offsets(), method=method, select=select, extra=extra, ranked=ranked)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as f:
        f.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records))
    settings_path = args.out.with_suffix(".config.json")
    with settings_path.open("x", encoding="utf-8") as f:
        f.write(json.dumps({**config(meta, method), **(extra or {})}, ensure_ascii=False, indent=1) + "\n")
    with args.out.with_suffix(".candidates.json").open("x", encoding="utf-8") as f:
        f.write(json.dumps(ranked, ensure_ascii=False) + "\n")
    print(f"질의 {len(queries)}개, 기록 {len(records)}개 -> {args.out}")


if __name__ == "__main__":
    main()
