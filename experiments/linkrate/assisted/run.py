"""실행: python -m experiments.linkrate.assisted.run <단계>

count   토큰 수와 예상 비용 (M2, API 접속, 과금 없음)
submit  다음 묶음 하나 보내기 (M3, 과금. --approve-cost 필요)  --round main|retry
fetch   보낸 묶음의 응답 받기 (M3)
cards   다음 검토 카드와 검토표 (M4, 접속 없음)
compute 신규 지표 (M5, 접속 없음)
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from ..config import Paths, Stop
from . import batch, cards, judge


def make_client():
    # .env의 키가 로그인보다 먼저 읽히는 일을 막는다 (CLAUDE.md)
    if "ANTHROPIC_API_KEY" in os.environ:
        raise Stop("ANTHROPIC_API_KEY가 설정돼 있음. 지우고 ant auth login을 쓴다")
    import anthropic
    return anthropic.Anthropic()


def main(argv=None, paths: Paths = None, client_factory=make_client) -> int:
    parser = argparse.ArgumentParser(description="모델 선별 + 사람 확인")
    parser.add_argument("stage", choices=["count", "submit", "fetch", "cards", "compute"])
    parser.add_argument("--round", choices=batch.ROUNDS, default="main")
    parser.add_argument("--approve-cost", action="store_true")
    args = parser.parse_args(argv)
    paths = paths or Paths()
    try:
        judge.check_design(paths)
        if args.stage == "count":
            result = batch.count(paths, client_factory())
        elif args.stage == "submit":
            if not args.approve_cost:  # 승인 표시가 없으면 접속도 하지 않는다
                raise Stop("과금되는 실행이다. 승인받은 뒤 --approve-cost를 붙인다")
            result = batch.submit(paths, client_factory(), args.round, True)
        elif args.stage == "fetch":
            result = batch.fetch(paths, client_factory())
        elif args.stage == "cards":
            result = {"sheet": str(cards.export_round(paths) or "더 볼 것이 없음")}
        else:
            result = cards.compute(paths)
            paths.processed.mkdir(parents=True, exist_ok=True)
            (paths.processed / "assisted_result.json").write_text(
                json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    except Stop as e:
        print(f"[멈춤] {e}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
