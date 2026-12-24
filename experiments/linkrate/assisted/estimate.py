"""모델 추정 집계 (docs/LINK_RATE_HUMAN_REVIEW_STOP.md 3절). 실행: python -m experiments.linkrate.assisted.estimate

저장해 둔 응답만 읽는다. API를 부르지 않고, 검토 계획·카드·검토표를 읽지 않는다.
사람이 확인한 값이 아니므로 70% 조건에 대 보지 않는다.
"""
from __future__ import annotations

import json
import re
import sys

from ..config import Paths, Stop
from src.ingestion.store import sha256
from . import batch, judge

DENOMINATOR, GATED = 47, 29
CAUSES = {"입력 초과": "입력 초과", "근거 줄이 diff에 없음": "근거 줄 오류", "근거 줄이 없음": "근거 줄 오류",
          "응답 실패": "응답 실패"}


def has_gate(files: list, gates) -> bool:
    """시험·문서·생성 파일을 뺀 변경 줄에 게이트 이름이 온전한 단어로 있는가."""
    if not gates:
        return False
    word = re.compile(r"(?<![A-Za-z0-9_])(?:%s)(?![A-Za-z0-9_])" % "|".join(map(re.escape, gates)))
    return any(sign in "+-" and word.search(text) for f in judge.code_files(files)
               for sign, _, text in judge.diff_lines(f.get("patch")))


def summarize(pairs: list, judged: dict, meta: dict, files_of) -> dict:
    """pairs는 {review_id, kep}, judged는 {review_id: [1회, 2회]}, files_of(pair)는 변경 파일."""
    found = {name: set() for name in ("stable", "loose", "stable_v1", "rule")}
    forced = {cause: 0 for cause in dict.fromkeys(CAUSES.values())}
    same = 0
    for pair in pairs:
        kep, runs = pair["kep"].strip(), judged[pair["review_id"]]
        codes = [r["verdict"] for r in runs]
        valid = [c in judge.VALID for c in codes]
        same += len(set(codes)) == 1
        for run in runs:
            if run["problem"]:
                forced[CAUSES[run["problem"]]] += 1
        if any(valid):
            found["loose"].add(kep)
        if all(valid):
            found["stable"].add(kep)
            if kep not in found["rule"] and has_gate(files_of(pair), meta[kep]["gates"]):
                found["rule"].add(kep)
        if all(c == "V1" for c in codes):
            found["stable_v1"].add(kep)

    def value(keps, total):
        return {"keps": len(keps), "of": total, "percent": round(100 * len(keps) / total, 1),
                "numbers": sorted(keps, key=int)}

    gated = sum(bool(m["gates"]) for m in meta.values())
    return {"label": "모델 추정 (사람 확인 아님)",
            "stable": value(found["stable"], len(meta)), "loose": value(found["loose"], len(meta)),
            "stable_v1": value(found["stable_v1"], len(meta)), "rule_supported": value(found["rule"], gated),
            "same_code_pairs": {"same": same, "of": len(pairs)},
            "forced_U": {**forced, "of_pair_runs": len(pairs) * len(judge.RUNS)}}


def run(paths: Paths) -> dict:
    judge.check_design(paths)
    record = paths.root / "docs" / "LINK_RATE_HUMAN_REVIEW_STOP.md"
    manifest = paths.root / "data" / "manifests" / "linkrate_human_review_stop.sha256"
    if manifest.read_text(encoding="utf-8").split()[0] != sha256(record.read_bytes()):
        raise Stop("집계 규칙 문서의 해시가 다름")
    meta, pairs = judge.population(paths), judge.pairs(paths)
    if len(meta) != DENOMINATOR or sum(bool(m["gates"]) for m in meta.values()) != GATED:
        raise Stop("모집단 수가 규칙 문서와 다름")
    result = summarize(pairs, batch.judgments(paths), meta, lambda p: judge.material(paths, p)[1])
    result["spent_usd"] = round(batch.spent(paths), 4)
    return result


def main() -> int:
    paths = Paths()
    try:
        result = run(paths)
        target = paths.processed / "model_estimate.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("x", encoding="utf-8") as f:  # 먼저 낸 값을 덮어쓰지 않는다
            json.dump(result, f, ensure_ascii=False, indent=1)
    except (Stop, OSError) as e:
        print(f"[멈춤] {e}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=1))
    print(f"저장: {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
