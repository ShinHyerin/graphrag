# E2 결과의 독립 구현 검증

저장된 E2 결과를 기존 채점 코드 없이 다시 계산해 맞춰 본다. 검색, 임베딩, Neo4j, 네트워크는 쓰지 않는다.
결과와 해석은 `docs/E2_INDEPENDENT_VERIFICATION.md`에 있다.

## 실행

```bash
cd /home/shin/projects/graphrag
PYTHONDONTWRITEBYTECODE=1 HF_HUB_OFFLINE=1 GIT_NO_LAZY_FETCH=1 .venv/bin/python -m experiments.e2.independent.main
```

약 30초 걸린다. 불일치가 있으면 종료 코드 1이다. 실행할 때마다 `results/summary.json`을 새로 쓰고 `results/runs.jsonl`에 한 줄을 더한다.

## 파일

| 파일 | 하는 일 |
|---|---|
| `recompute.py` | V1~V6 계산. 채점 보고서를 읽지 않는다 |
| `compare.py` | 계산이 끝난 뒤 저장된 보고서와 비교 |
| `selftest.py` | V7. 판정 규칙 시험과 오류 주입(메모리와 임시 복사본만) |
| `extras.py` | C4 경로, 공유 근거, C1과 C4의 후보, 벡터, 정답 ID 노출, 기존 스크립트의 의존 |
| `main.py` | V0과 전체 실행 |
| `results/summary.json` | 항목별 결과와 코드·상세 파일의 해시. 정답 문장과 정답 passage ID는 없다 |
| `results/runs.jsonl` | 실행마다의 코드 해시와 불일치 수 |
| `SHA256SUMS` | 이 폴더 파일의 해시. 확인: 이 폴더에서 `sha256sum -c SHA256SUMS` |

정답 ID가 들어 있는 상세 결과는 git에서 제외되는 `research/e2_independent/run_<시각>/`에 있다.

## 필요한 것

- Python 3.11.9, numpy 2.4.6, tokenizers 0.23.3, SQLite 3.45.1(표준 라이브러리). 새로 설치한 패키지는 없다.
- 로컬 캐시의 BGE-M3 토크나이저(revision `5617a9f61b02…`). `HF_HOME`을 따르고, 없으면 `~/.cache/huggingface`를 본다.
- git에 없는 자료: `data/processed/e1`과 `e2`의 passage·벡터·`runs/`, `data/raw/kubernetes/`, `research/evaluation/`. **이 PC 밖에서는 실행할 수 없다.**
