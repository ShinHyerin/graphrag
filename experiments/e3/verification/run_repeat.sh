#!/usr/bin/env bash
# 설계 외 재현성 확인. 계획은 plan.md의 "추가 결정". 판정에 쓰지 않는다.
set -euo pipefail
cd "$(dirname "$0")/../../.."
export PYTHONDONTWRITEBYTECODE=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 GIT_NO_LAZY_FETCH=1
OUT=data/processed/e3/runs/e3_20261223_repeat
start=$(date +%s); rc=0
log=$(mktemp)  # 결과 폴더는 repeat.py가 만든다(이미 있으면 실패)
.venv/bin/python experiments/e3/verification/repeat.py "$OUT" > "$log" 2>&1 || rc=$?
if [ -d "$OUT" ]; then
  cp "$log" "$OUT/search.log"
  echo "search exit=$rc seconds=$(($(date +%s) - start))" >> "$OUT/exit_codes.txt"
fi
[ "$rc" -eq 0 ] || { tail -20 "$log"; exit "$rc"; }
rm "$log"
