# E3 실행 계획 (2026-12-23, 검색 실행 전에 씀)

- 고정 커밋: `64d5b750a0cdc8a62c8f09cbc2fd9ca4a460f4f2`. 규칙은 `docs/E3_DESIGN.md`와 `docs/E3_DESIGN_SUPPLEMENT_1.md`.
- 실행: `bash experiments/e3/verification/run_e3.sh` (`set -euo pipefail`, 단계별 종료 코드는 결과 폴더의 `exit_codes.txt`)
- 결과 폴더: `data/processed/e3/runs/e3_20261223/` (git 제외, 새로 만든다)
- 정답·문항이 든 상세: `research/e3_results/detail_20261223.json` (git 제외)

| 순서 | 명령 | 내용 | 횟수 |
|---|---|---|---|
| 1 | `sha256sum -c data/manifests/e3_*.sha256`, `checks.py neo4j`, `tests/test_evaluation_guard.py` | 고정 해시, Neo4j 비어 있음, 보호 시험 | 1 |
| 2 | `python -m experiments.e3.run search --out <폴더>` | C1, C2, C2J, C4-2, C5 (판정·비교), C4-1, C2J+PPR, C4-2+PPR, C3 (참고). 문항 61개 × 예산 4,000·2,000 | 1 |
| 2 | `python -m experiments.e3.run knockout --out <폴더>` | C2J, C5. 끊는 비율 20%·40%, 각 20번(난수 시드 고정), 4,000토큰 | 1 |
| 3 | `checks.py neo4j`, `checks.py budget <폴더>` | 실행 뒤 Neo4j 비어 있음, 예산 초과 0 | 1 |
| 4 | `python -m experiments.e3.analyze --runs <폴더>` | 설계 5절과 보완안의 지표·판정 | 1 |
| 5 | `recompute.py` | 주 분석 요소별 회수의 독립 재계산과 대조 | 1 |

- 2의 두 명령은 서로의 결과를 쓰지 않아 동시에 돌린다. 지연 시간은 E3의 지표가 아니다.
- 설계와 보완안에는 **같은 설정의 반복 실행이 없다.** 링크 끊기의 20번은 끊는 링크를 바꾸는 반복이다. 설계에 없는 실행은 더하지 않는다.
- reranker(D3)와 Haiku 문항 점검(D2)은 실행하지 않는다.
- 검색 코드는 문항 파일에서 `id`와 `input`만 읽는다(`run_c1.load_queries`). 정답은 채점(`analyze.py`)과 재계산만 읽는다.

## 추가 결정: 반복 실행 (사용자 승인, 18:00 기록)

- 결정한 때: 첫 실행을 시작한 뒤, **첫 실행의 결과 파일과 로그를 열기 전**. 위의 "반복 실행이 없다"에 더해 한 번 더 실행한다.
- 성격: **설계 외 재현성 확인, 판정에 사용하지 않음.** 판정과 통계에는 첫 실행 결과만 쓴다.
- 대상: 주 분석의 방법 C1, C2, C2J, C4-2, C5 (`run.py`의 `MAIN`). 같은 문항, 예산, 설정. 1회. 참고 방법과 링크 끊기는 반복하지 않는다.
- 결과 폴더: `data/processed/e3/runs/e3_20261223_repeat/`
- 실행: `bash experiments/e3/verification/run_repeat.sh`. `repeat.py`는 고정한 `run.search()`를 방법 목록만 위의 다섯으로 줄여 그대로 부른다.
- 비교: `compare.py`가 두 폴더의 기록에서 `latency_ms`를 뺀 값, 후보 순위, 설정이 같은지 센다.
- 첫 실행과 서로의 결과를 쓰지 않아 동시에 돌릴 수 있다. 첫 실행이 실패하면 반복 결과는 쓰지 않는다.
