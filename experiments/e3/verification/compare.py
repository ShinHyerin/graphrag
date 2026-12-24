"""두 실행에서 지연 시간을 뺀 결과가 같은지 센다. 값은 출력하지 않는다.

실행: python experiments/e3/verification/compare.py <첫 실행 폴더> <반복 폴더>
"""
import json
import sys
from pathlib import Path


def records(path):
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").split("\n") if x]
    return {(r["query_id"], r["budget"]): {k: v for k, v in r.items() if k != "latency_ms"} for r in rows}


first, again = Path(sys.argv[1]), Path(sys.argv[2])
found = sorted(p.stem for p in again.glob("*.jsonl"))
if found != ["C1", "C2", "C2J", "C4-2", "C5"]:
    raise SystemExit(f"반복 결과의 방법이 다름: {found}")
for method in found:
    a, b = records(first / f"{method}.jsonl"), records(again / f"{method}.jsonl")
    differ = sum(a.get(k) != b.get(k) for k in set(a) | set(b))
    same = {s: (first / f"{method}{s}").read_bytes() == (again / f"{method}{s}").read_bytes()
            for s in (".candidates.json", ".config.json")}
    print(f"{method}: 기록 {len(a)}개 중 다른 것 {differ}개, 후보 순위 {'같음' if same['.candidates.json'] else '다름'}, 설정 {'같음' if same['.config.json'] else '다름'}")
