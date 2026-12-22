"""E1 코드를 고치지 않고 다른 코퍼스로 실행하게 경로와 KEP 목록만 바꾼다(E2 계획 5절).

src/를 고치면 E1과 같은 코드라고 말할 수 없다. 경로는 import할 때 여러 모듈에 복사되므로 한곳에서 모두 바꾼다.
빠진 곳이 있으면 E2가 E1 파일을 읽게 된다. tests/e2/test_corpus.py가 남은 E1 경로를 찾는다.
"""
from __future__ import annotations

import json
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from src.chunking import build
from src.embedding import embed_passages
from src.graph import load
from src.ingestion import scope
from src.retrieval import run_c1

ROOT = Path(__file__).resolve().parents[2]
E1_DIR = ROOT / "data" / "processed" / "e1"
E1_MANIFEST = ROOT / "data" / "manifests" / "kubernetes_e1.jsonl"
E2_DIR = ROOT / "data" / "processed" / "e2"
E2_MANIFEST = ROOT / "data" / "manifests" / "kubernetes_e2.jsonl"
TK = "2026-12-22T03:00:00Z"  # E1과 같은 평가 시점


@dataclass(frozen=True)
class Corpus:
    manifest: Path
    out_dir: Path

    @property
    def passages(self) -> Path:
        return self.out_dir / "passages_v2.jsonl"

    @property
    def graph(self) -> Path:
        return self.out_dir / "graph_v1.json"

    @property
    def vectors(self) -> Path:
        return self.out_dir / "embeddings_v2_bge-m3.npz"

    def keps(self) -> list[int]:
        """KEP 목록도 manifest에서 얻는다. 목록을 따로 적으면 둘이 어긋날 수 있다."""
        return sorted(int(r["source_id"][3:].split("-")[0]) for r in lines(self.manifest)
                      if r["source_type"] == "kep_metadata" and r["collection_status"] == "collected")


E1 = Corpus(E1_MANIFEST, E1_DIR)
E2 = Corpus(E2_MANIFEST, E2_DIR)


def lines(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").split("\n") if line]


@contextmanager
def use(corpus: Corpus):
    """with 안에서만 바꾸고 되돌린다. release_dates와 quality의 결과는 CHANGELOG·PR이 같아 E1 것을 그대로 읽는다."""
    changes = [
        (scope, "KEPS", corpus.keps()),
        (build, "MANIFEST", corpus.manifest), (build, "OUT_DIR", corpus.out_dir),
        (build, "PASSAGES", corpus.passages), (build, "STATS", corpus.out_dir / build.STATS.name),
        (embed_passages, "PASSAGES", corpus.passages), (embed_passages, "OUTPUT", corpus.vectors),
        (embed_passages, "META", corpus.vectors.with_suffix(".json")),
        (run_c1, "PASSAGES", corpus.passages), (load, "OUTPUT", corpus.graph),
    ]
    before = [(module, name, getattr(module, name)) for module, name, _ in changes]
    try:
        for module, name, value in changes:
            setattr(module, name, value)
        yield corpus
    finally:
        for module, name, value in before:
            setattr(module, name, value)
