"""E3의 C5(그래프 순위) 검색을 그대로 불러 쓴다. 설정을 바꾸지 않았는지 config_hash로 확인한다.

문항 파일과 정답 파일은 읽지 않는다.
"""
from __future__ import annotations

import gc
from dataclasses import dataclass, field

from experiments.e2 import corpus as shared
from experiments.e3 import config, methods, run
from src.retrieval import context, run_c1

from demo.paths import Paths

# E3 본 실행의 C5와 같은 값. 다르면 "평가한 그 검색"이라고 말할 수 없으므로 멈춘다
CONFIG_HASH = "44c344bfc451afa8c2c400df5a1c87c63b346fae161f72f6bf85c5641b478b43"


@dataclass(frozen=True)
class Source:
    number: int
    text: str  # 컨텍스트에 실제로 들어간 부분
    title: str
    url: str
    rank_before: int  # 그래프를 더하기 전(C1)의 순위
    seed: int | None  # PPR의 시작점이면 몇 번째인지
    path: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Found:
    sources: list[Source]
    tokens: int
    config_hash: str
    fallback: str | None
    search_seconds: float


def location(passage: dict) -> str:
    url = passage["source_url"]
    # 파일 주소에만 줄 번호가 통한다. 이슈·PR의 줄 번호는 본문 안의 위치라 링크로 쓸 수 없다
    return f"{url}#L{passage['line_start']}-L{passage['line_end']}" if "/blob/" in url else url


def encode_and_release(meta: dict):
    """질문을 벡터로 바꾸고 바로 GPU를 비운다. 임베딩 모델과 LLM이 8GB에 함께 있으면 LLM 일부가 CPU로 밀린다."""
    def encode(text: str):
        import torch

        model = run.encoder(meta)
        vector = model(text)
        del model
        gc.collect()
        torch.cuda.empty_cache()
        return vector
    return encode


class Retriever:
    def __init__(self):
        config.check_rules()  # 고정한 C5 코드가 그대로인지
        config.check_fixed(config.E3.passages, "e3_passages.sha256")
        config.check_fixed(config.E3.graph, "e3_graph.sha256")
        with shared.use(config.E3):
            self.passages, self.vectors, self.meta = run_c1.load_corpus()
        self.by_id = {p["passage_id"]: p for p in self.passages}
        graph, self.version = run.load_graph()
        self.rank = methods.PageRank(graph, config.TK, [p["passage_id"] for p in self.passages if p["published_at"] <= config.TK])
        self.paths = Paths(graph, config.TK)
        self.offsets = context.bge_offsets()

    def search(self, question: str) -> Found:
        before: list[str] = []  # 그래프를 더하기 전의 순서

        def select(_, results):
            before.extend(p["passage_id"] for p, _ in results)
            return methods.c5(results, self.rank)

        query = {"query_id": "demo", "question": question, "tk": config.TK}
        record = run_c1.run([query], self.passages, self.vectors, self.meta, encode_and_release(self.meta), self.offsets,
                            budgets=(config.MAIN_BUDGET,), method="C5", select=select,
                            extra=run.settings("C5", self.version))[0]
        if record["config_hash"] != CONFIG_HASH:
            raise config.Stop("C5 설정이 E3 본 실행과 다름")
        place = {p: n for n, p in enumerate(before, 1)}
        seeds = before[:config.SEEDS]
        sources = []
        for item in record["items"]:
            uid = item["source_chunk_uids"][0]
            passage = self.by_id[uid]
            sources.append(Source(item["rank"], item["text"], passage["header"], location(passage), place[uid],
                                  seeds.index(uid) + 1 if uid in seeds else None, self.paths.find(seeds, uid)[1]))
        return Found(sources, sum(i["tokens"] for i in record["items"]), record["config_hash"],
                     record["fallback_reason"], record["latency_ms"] / 1000)
