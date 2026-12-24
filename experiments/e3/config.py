"""E3의 경로와 고정값(docs/E3_DESIGN.md, 다른 곳은 docs/E3_DESIGN_SUPPLEMENT_1.md)을 따른다. 값은 검색 결과를 보기 전에 정했고 결과를 본 뒤 바꾸지 않는다."""
from __future__ import annotations

from pathlib import Path

from experiments.e2.corpus import Corpus
from src.ingestion.store import sha256

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "kubernetes"
LINKRATE_RAW = ROOT / "data" / "raw" / "kubernetes_linkrate"  # 읽기만 한다
OUT = ROOT / "data" / "processed" / "e3"
E3 = Corpus(ROOT / "data" / "manifests" / "kubernetes_e3.jsonl", OUT)
DATES = OUT / "release_dates.json"
GENERAL_WORDS = ROOT / "data" / "processed" / "e2" / "general_words.txt"  # KEP 62개의 어휘가 E2와 같다
QUESTIONS = ROOT / "research" / "evaluation" / "E3_QUESTIONS_v1.jsonl"  # 정답이 있어 git에 올리지 않는다
DESIGN = ROOT / "docs" / "E3_DESIGN.md"
TEMPLATES = Path(__file__).with_name("templates.json")
SUPPLEMENT = ROOT / "docs" / "E3_DESIGN_SUPPLEMENT_1.md"
CODE_MANIFESTS = ("e3_code.sha256", "e3_templates.sha256")

TK = "2026-12-22T03:00:00Z"  # E1·E2와 같은 평가 시점
LATEST_STABLE = "1.38"  # Tk 시점의 최신 안정판. 이보다 뒤의 버전은 T에 쓰지 않는다(보완 S3)
SEED = 20261223
DEV_KEPS = frozenset({1880, 2593, 3866, 4004, 5343, 5495})  # 기존 문항에 쓴 KEP. E3 문항에서 뺀다
TARGET = {"F": 14, "R": 14, "K": 8}
MAIN_TOTAL, MAIN_MIN = sum(TARGET.values()), 30
SIDE = {"T": 15, "S": 10}
STAGES = ("alpha", "beta", "stable")

SEEDS = 5  # C4와 같다
DAMPING = 0.5  # 링크를 따라갈 확률
KNOCKOUT_RATES, KNOCKOUT_REPEATS = (0.2, 0.4), 20
BOOTSTRAP = 10_000
MAIN_BUDGET = 4000


class Stop(SystemExit):
    """규칙에 어긋나 멈춘다."""


def check_fixed(path: Path, manifest: str) -> None:
    """해시로 고정한 파일이 그대로인지 본다."""
    target = ROOT / "data" / "manifests" / manifest
    if not target.exists():
        raise Stop(f"아직 고정하지 않음: {path.name}")
    if target.read_text(encoding="utf-8").split()[0] != sha256(path.read_bytes()):
        raise Stop(f"고정한 해시와 다름: {path.name}")


def check_code(root: Path = ROOT) -> None:
    """생성·검색·채점을 하는 코드와 질문 틀이 고정한 그대로인지 본다(보완 5절)."""
    listed = {}
    for name in CODE_MANIFESTS:
        target = root / "data" / "manifests" / name
        if not target.exists():
            raise Stop(f"아직 고정하지 않음: {name}")
        for line in target.read_text(encoding="utf-8").splitlines():
            digest, path = line.split()
            listed[path] = digest
    # 목록에 없는 코드가 끼어들어도 잡는다
    here = {p.relative_to(root).as_posix() for p in (root / "experiments" / "e3").glob("*.py")}
    if here - set(listed):
        raise Stop(f"고정 목록에 없는 코드: {sorted(here - set(listed))}")
    for path, digest in listed.items():
        if not (root / path).exists() or sha256((root / path).read_bytes()) != digest:
            raise Stop(f"고정한 해시와 다름: {path}")


def check_rules() -> None:
    """문항 생성부터 채점까지 지켜야 하는 문서와 코드."""
    check_fixed(DESIGN, "e3_design.sha256")
    check_fixed(SUPPLEMENT, "e3_supplement_1.sha256")
    check_code()
