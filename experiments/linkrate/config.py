"""고정 값과 경로.

기준 문서에 이미 정해진 값만 여기에 둔다. 아직 정하지 않은 값(I1~I5)은 details.py에 따로 둔다.
섞어 두면 시험용 가정이 확정 기준처럼 읽힐 수 있다.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from src.ingestion import scope
from src.ingestion.store import sha256

ROOT = Path(__file__).resolve().parents[2]
KK_REPO = "kubernetes/kubernetes"
ENH_REPO = "kubernetes/enhancements"
KK_PIN = scope.REPOS["kubernetes"]["pin"]
ENH_PIN = scope.REPOS["enhancements"]["pin"]
MERGE_CUTOFF = datetime(2026, 12, 22, 3, 0, 0, tzinfo=timezone.utc)  # 기준 4절 ④
CALL_LIMIT = 1000          # 기준 9절: 재시도와 추가 페이지를 포함한 누적 상한
BULK_LIMIT = 900           # 계획 3절: 이 이하면 후보를 한 번에 받는다 (100회는 재시도 여유)
BATCH_SIZE = 3
# 기준 보완 1: 이 표시가 붙은 줄은 A안 병기 값에서 V1로 센다
GA_TAG = "[GA조건제거]"


class Stop(Exception):
    """계속하면 결과를 믿을 수 없거나 한도를 넘는 경우. 비율을 계산하지 않고 멈춘다."""


@dataclass(frozen=True)
class Paths:
    """시험이 임시 폴더를 쓸 수 있게 모든 경로를 root에서 만든다."""
    root: Path = ROOT

    @property
    def e1_raw(self) -> Path:  # 읽기 전용
        return self.root / "data" / "raw" / "kubernetes"

    @property
    def raw(self) -> Path:
        return self.root / "data" / "raw" / "kubernetes_linkrate"

    @property
    def state(self) -> Path:
        return self.raw / "_state"

    @property
    def review(self) -> Path:
        return self.raw / "review"

    @property
    def processed(self) -> Path:
        return self.root / "data" / "processed" / "kubernetes_linkrate"

    @property
    def details(self) -> Path:
        return self.root / "experiments" / "linkrate" / "details.confirmed.json"


def check_criteria(paths: Paths) -> str:
    """기준 문서가 고정한 해시와 다르면 멈춘다. 결과를 본 뒤 기준이 바뀌는 것을 막는다."""
    manifest = (paths.root / "data" / "manifests" / "linkrate_criteria.sha256").read_text(encoding="utf-8")
    expected, name = manifest.split()
    actual = sha256((paths.root / name).read_bytes())
    if actual != expected:
        raise Stop(f"기준 문서의 해시가 다름: {name}")
    return actual


def check_clarification(paths: Paths) -> str | None:
    """기준 보완 문서도 고정한 해시와 같아야 한다. 문서만 있고 해시가 없으면 고정되지 않은 것이라 멈춘다."""
    manifest = paths.root / "data" / "manifests" / "linkrate_clarification_1.sha256"
    document = paths.root / "docs" / "LINK_RATE_CRITERIA_CLARIFICATION_1.md"
    if not manifest.exists() and not document.exists():
        return None
    if not (manifest.is_file() and document.is_file()):
        raise Stop("기준 보완 문서와 해시 파일 중 하나가 없음")
    actual = sha256(document.read_bytes())
    if actual != manifest.read_text(encoding="utf-8").split()[0]:
        raise Stop("기준 보완 문서의 해시가 다름")
    return actual
