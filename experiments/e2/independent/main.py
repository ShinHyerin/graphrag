"""E2 결과의 독립 구현 검증을 실행한다. 검색, 임베딩, Neo4j, 네트워크를 쓰지 않는다.

실행: python -m experiments.e2.independent.main
상세 결과(정답 ID 포함)는 git에서 제외되는 research/e2_independent/에, 요약은 이 폴더의 results/에 둔다.
"""
from __future__ import annotations

import hashlib
import json
import platform
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path

from experiments.e2.independent import compare, extras, recompute, selftest
from experiments.e2.independent.recompute import ROOT

HERE = Path(__file__).resolve().parent
LISTS = {"E1 파일": ROOT / "data/manifests/e1_files.sha256", "E2 결과": ROOT / "data/manifests/e2_results.sha256",
         "기존 검증 스크립트": ROOT / "experiments/e2/verification/SHA256SUMS"}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_list(rows: list[tuple[str, str]], base: Path) -> list[str]:
    return [name for want, name in rows if not (base / name).is_file() or digest(base / name) != want]


def integrity() -> dict:
    """V0. 해시 목록 3개와 버전 기록의 해시 표, 결과 폴더의 파일 목록."""
    out = {}
    for label, path in LISTS.items():
        rows = [tuple(line.split("  ", 1)) for line in path.read_text(encoding="utf-8").split("\n") if line]
        out[label] = {"파일": len(rows), "불일치": check_list(rows, path.parent if path.name == "SHA256SUMS" else ROOT)}
        if label == "E2 결과":
            real = {str(p.relative_to(ROOT)) for p in (ROOT / "data/processed/e2/runs").rglob("*") if p.is_file()}
            out[label]["목록과 다른 파일"] = sorted(real ^ {name for _, name in rows})
    table = re.findall(r"^\| `((?:research|data|src|experiments)/[^`]+)` \| `([0-9a-f]{64})` \|",
                       (ROOT / "docs/EVALUATION_VERSION_RECORD.md").read_text(encoding="utf-8"), re.M)
    out["버전 기록의 해시 표"] = {"파일": len(table), "불일치": check_list([(d, p) for p, d in table], ROOT)}
    changed = extras.git("status", "--porcelain", "--", "src", "tests", "experiments/scoring", "experiments/e2/verification")
    out["src의 ec5d4dd 대비 변경"] = extras.git("diff", "--stat", "ec5d4dd", "--", "src").strip()
    out["코드 폴더의 git 상태"] = changed.strip()
    return out


def clean(v0: dict) -> bool:
    return not any(x.get("불일치") or x.get("목록과 다른 파일") for x in v0.values() if isinstance(x, dict)) and not v0["src의 ec5d4dd 대비 변경"]


def repeat_same() -> dict:
    """반복 실행은 지연 시간 말고 본 실행과 같아야 한다."""
    differ = []
    for m, name in recompute.FILES.items():
        a, b = ([{**r, "latency_ms": 0} for r in recompute.jsonl(d / f"{name}.jsonl")] for d in (recompute.MAIN, recompute.REPEAT))
        same = [(recompute.MAIN / f"{name}.{x}.json").read_bytes() == (recompute.REPEAT / f"{name}.{x}.json").read_bytes()
                for x in ("candidates", "config")]
        if a != b or not all(same):
            differ.append(m)
    return {"기록": 50, "다른 방법": differ}


def write(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=1, default=sorted) + "\n", encoding="utf-8")


def main() -> None:
    started = datetime.now(timezone.utc)
    code = {p.name: digest(p) for p in sorted(HERE.glob("*.py"))}
    local = ROOT / "research/e2_independent" / started.strftime("run_%Y%m%dT%H%M%SZ")
    before = integrity()
    if not clean(before):
        raise SystemExit(f"V0 실패. 멈춘다: {before}")

    D, tok = recompute.load(), recompute.tokenizer()
    computed = recompute.recompute(D, tok)
    write(local / "computed.json", computed)  # 저장된 채점 결과를 열기 전에 먼저 남긴다
    frozen = digest(local / "computed.json")
    stored = compare.load_stored()
    bad, count = compare.compare(computed, stored)
    write(local / "mismatches.json", bad)

    ambiguous = {n: sum(len(r["cause"]) > 1 for r in c["elements"]) for n, c in computed.items()}
    result = {
        "실행 시각(UTC)": started.isoformat(timespec="seconds"), "코드 SHA-256": code,
        "환경": {"python": platform.python_version(), **{p: version(p) for p in ("numpy", "tokenizers")}, "sqlite": __import__("sqlite3").sqlite_version},
        "V0 실행 전": before, "반복 실행 비교": repeat_same(),
        "비교 건수": count, "비교 합계": sum(count.values()), "불일치 합계": len(bad),
        "불일치(단계별)": dict(Counter(b[0] for b in bad)), "원인이 둘 이상인 요소": ambiguous,
        "원인별 건수": {n: dict(Counter(x for r in c["elements"] if r["budget"] == 4000 for x in r["cause"])) for n, c in computed.items()},
        "판정": {n: c["verdict"] for n, c in computed.items()},
        "저장된 판정": {n: s["verdict"]["code"] for n, s in stored.items()},
        "V7": selftest.run(D, stored, tok)}
    result["추가 확인"], detail = extras.run(D)
    write(local / "details.json", detail)
    after = integrity()
    result["V0 실행 후"] = after
    result["실행 전후 같음"] = before == after and frozen == digest(local / "computed.json")
    result["로컬 상세 파일"] = {str(p.relative_to(ROOT)): digest(p) for p in sorted(local.iterdir())}
    write(HERE / "results" / "summary.json", result)
    # 실행할 때마다 코드 해시와 불일치 수를 쌓는다. 결과를 보고 코드를 고쳤다면 여기서 드러난다
    with (HERE / "results" / "runs.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"시각": result["실행 시각(UTC)"], "코드": code, "비교": sum(count.values()), "불일치": len(bad)}, ensure_ascii=False) + "\n")
    print(json.dumps({k: result[k] for k in ("비교 합계", "불일치 합계", "불일치(단계별)", "실행 전후 같음")}, ensure_ascii=False))
    if bad:
        print("앞의 불일치 20건:", *map(str, bad[:20]), sep="\n")
        sys.exit(1)


if __name__ == "__main__":
    main()
