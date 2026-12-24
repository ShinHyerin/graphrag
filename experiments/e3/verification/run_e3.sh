#!/usr/bin/env bash
# E3 검색·채점 실행. 계획은 plan.md. 어떤 단계든 0이 아닌 코드로 끝나면 다음으로 가지 않는다.
set -euo pipefail
cd "$(dirname "$0")/../../.."
export PYTHONDONTWRITEBYTECODE=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 GIT_NO_LAZY_FETCH=1
PY=.venv/bin/python
V=experiments/e3/verification
OUT=data/processed/e3/runs/e3_20261223
mkdir -p data/processed/e3/runs
mkdir "$OUT"  # 이미 있으면 실패한다(덮어쓰지 않는다)

step() {  # step 이름 명령...  — 종료 코드와 걸린 시간을 남긴다. tee를 쓰지 않아 종료 코드가 사라지지 않는다
  local name=$1 start rc=0
  shift
  start=$(date +%s)
  "$@" > "$OUT/$name.log" 2>&1 || rc=$?
  echo "$name exit=$rc seconds=$(($(date +%s) - start))" >> "$OUT/exit_codes.txt"
  return "$rc"
}

step hashes bash -c 'for m in data/manifests/e3_*.sha256; do sha256sum -c --quiet "$m" || exit 1; done'
step neo4j_before $PY $V/checks.py neo4j
step guard $PY -m pytest -q -p no:cacheprovider tests/test_evaluation_guard.py
# 서로의 결과를 쓰지 않아 동시에 돌린다
step search $PY -m experiments.e3.run search --out "$OUT" & search=$!
step knockout $PY -m experiments.e3.run knockout --out "$OUT" & knockout=$!
failed=0
wait "$search" || failed=1
wait "$knockout" || failed=1
[ "$failed" -eq 0 ]
step neo4j_after $PY $V/checks.py neo4j
step budget $PY $V/checks.py budget "$OUT"
step analyze $PY -m experiments.e3.analyze --runs "$OUT"
step recompute $PY $V/recompute.py --questions research/evaluation/E3_QUESTIONS_v1.jsonl --runs "$OUT" --detail research/e3_results/detail_20261223.json
