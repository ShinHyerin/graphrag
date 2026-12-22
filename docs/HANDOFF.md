# 인수인계 (2026-12-22 갱신, E2 준비 커밋 완료, E2 평가 실행 승인 대기)

새 세션이나 다른 모델이 대화 기록 없이 이어서 작업하기 위한 문서다. 자세한 내용은 적힌 파일과 절을 읽는다.
줄임: **기록** = `docs/EVALUATION_VERSION_RECORD.md`, **계획** = `docs/E2_EXECUTION_PLAN.md`, **참고자료/** = `/mnt/c/Users/ASUS/Desktop/graphrag/research/`(읽기 전용)

## 0. 먼저 읽을 파일

토큰을 아끼려면 1~4번만 읽고 시작한다. 나머지는 해당 작업을 할 때 읽는다.

| 순서 | 파일 | 읽을 곳 |
|---|---|---|
| 1 | `CLAUDE.md` | 전체 (프로젝트 규칙) |
| 2 | 이 문서 | 전체. 새 세션은 3절의 "시작할 때 확인"부터 한다 |
| 3 | 계획 | 8절(순서, 진행 상황), 9~11절(분석, 판정, 멈추는 조건) |
| 4 | 기록 | 6.12(판정 규칙), 6.13(E2 고정 값) |
| 작업할 때 | `docs/E1_RESULTS_REPORT.md` | E2와 비교할 때 1, 3, 7절 |
| 작업할 때 | `research/TECHNICAL_DECISION_v2_ERRATA.md` | 결정이 바뀐 이유 E-01~E-15 (git 제외) |
| 작업할 때 | `참고자료/GRAPHRAG_TECHNICAL_DECISION_v2.md` | 9절(데이터셋 확정 기준) |

`docs/PILOT_DATA_COLLECTION_REPORT.md`와 `research/evaluation/`에는 정답이 있다. 그 내용을 커밋할 문서나 `src/`에 옮기지 않는다.

## 1. 지금 상태

목표: 공개 협업 기록으로 GraphRAG의 효과와 한계를 기존 RAG와 비교하는 포트폴리오.

| 항목 | 상태 | 자세한 곳 |
|---|---|---|
| E1 실행, 검토 | 완료 | `docs/E1_RESULTS_REPORT.md` |
| E2 코퍼스, 임베딩, 그래프 | 완료 | 계획 8절 "진행 상황" 3~6단계 |
| 정답 | **v7 유지 확정.** 새 문서의 `KEP6032-README#005`는 버전이 없어 근거에서 제외 | `research/evaluation/E2_GOLD_OVERLAP_REVIEW.md` 첫 절, 정오표 E-14 |
| E2 파일 14개 해시 고정 | 완료 | 기록 6.13 |
| 가상 질문 사전 점검, 시험 129개 | 통과, **사용자 승인함** | 기록 6.13 |
| 커밋 | 완료. 브랜치 `feat/e2-preparation`, 커밋 `1f3b09d`(25개). **push 안 함** | 3절 |
| E2 평가 문항 실행 | **안 함** | 4절 |
| 이슈→PR 연결률 측정 | **안 함** | 6절 |

LLM 호출과 API 비용은 지금까지 0이다. 데이터셋(Kubernetes SIG Network)은 아직 확정이 아니다.

### 주요 결정과 근거

| 결정 | 근거 | 자세한 곳 |
|---|---|---|
| 데이터 후보는 Kubernetes SIG Network | KEP→이슈→PR→릴리스 연결이 기록으로 확인되고, API와 git으로 받을 수 있다 | `참고자료/DATASET_KUBERNETES_VALIDATION.md` 0, 1절 |
| C1은 BM25+dense를 RRF(k=60)로 결합, 후보 깊이 없음 | 널리 쓰는 값을 써서 문항에 맞춰 조정할 여지를 줄인다 | 기록 6.3 |
| C2, C3, C4도 C1 순서로 정렬하고 토큰 예산(4000, 2000)으로 자른다 | 방법의 차이가 후보 선택 하나가 되게 한다 | 기록 6.5, 6.7, 6.8 |
| 그래프는 규칙으로만 만들고 빠진 링크를 손으로 넣지 않는다 | 정답을 아는 사람의 판단이 들어가지 않게 한다 | `src/graph/RULES.md` |
| 원문 회수가 주 지표, 사실 블록은 보조 지표 | C3만 사실 블록을 쓴다. E1 결과를 본 뒤 추가해 판정에는 쓰지 않는다 | 기록 6.11 |
| 링크로 닿았지만 예산 밖이면 `RANKING`(확정 보류) | 원래 규칙에 없던 경우다. E1 결과를 본 뒤 보완했다 | 기록 6.12, E-12 |
| E2는 KEP 문서만 12개에서 62개로 늘리고 `terms`는 v7을 쓴다 | E1과의 차이가 방해 문서 하나가 되게 한다 | 계획 2, 6절, E-13 |
| `src/`를 고치지 않고 `experiments/e2/`에서 경로만 바꾼다 | E1과 같은 코드임을 보장한다 | 계획 4, 5절 |

### 실험 설정과 검증 결과

- E1 평균 회수율(4000토큰, 참고값): C1 0.53, C2 0.61, C3 0.61, C4-1 0.48, C4-2 0.61. 음성 대조 M2는 모두 1.00. 놓친 이유는 대부분 순위(예산)다.
- E1 검증: 독립 재계산 170건 불일치 0, 재실행 결과 같음.
- E2 코퍼스: passage 6,416개(E1의 4,413개는 내용까지 그대로), 그래프 노드 205개, 관계 191개.
- E2 검증: 실행 틀에 E1 자료를 넣으면 E1의 passage, 벡터, 그래프, `config_hash`가 그대로 나온다. E1과 다른 설정은 코퍼스, 벡터, 그래프의 해시뿐이다.
- `terms`를 62개 어휘로 다시 뽑으면 M1에만 `api`가 더해진다. 참고 실행에만 쓴다.

## 2. 다음 작업 순서

0. ~~커밋(3절)~~ 완료: `1f3b09d`. 계획 8절 "진행 상황"의 0, 8단계에 적힌 "커밋 승인 대기"는 이 커밋으로 끝났다(계획 문서는 고치지 않았다).
1. 3절의 "시작할 때 확인"을 한다. 다르면 멈추고 보고한다.
2. **사용자 승인을 받아** E2 본 평가 2회와 참고 실행을 한다(4절). 계획 8절의 9단계다.
3. 채점, 독립 재계산, 재현성 확인, 판정(5절) → `docs/E2_RESULTS_REPORT.md` 작성(계획 9절의 분석 항목)
4. 사용자 승인을 받아 연결률을 측정한다(6절) → `docs/LINK_RATE_REPORT.md`
5. 결과를 커밋할지, push와 PR을 할지는 그때 사용자에게 묻는다.

## 3. Git과 커밋

### 현재 상태 (2026-12-22)

- 브랜치 `feat/e2-preparation`(`main`에서 만듦). **push 안 함, PR 없음.** `main`과 `origin/main`은 `69663ba`(PR 2까지 병합) 그대로다. E1 실행 코드는 커밋 `ec5d4dd`.
- 커밋 `1f3b09d` `feat: prepare E2 distractor corpus, fact-recall and verdict scoring` — 아래 25개. 비밀 값, 댓글 원문, 정답 문장이 없음을 커밋 직전에 다시 확인했다.
  - 수정 2: `.gitignore`, `docs/EVALUATION_VERSION_RECORD.md`
  - 문서 3: `docs/{E1_RESULTS_REPORT, E2_EXECUTION_PLAN, HANDOFF}.md`
  - 데이터 6: `data/manifests/{e1_files.sha256, kubernetes_e2.jsonl}`, `data/processed/e2/{embeddings_v2_bge-m3.json, general_words.txt, graph_v1.json, passage_stats_v2.json}`
  - 코드 8: `experiments/e2/`의 6개, `experiments/scoring/{fact_recall, verdict}.py`
  - 시험 6: `tests/e2/`의 4개, `tests/evaluation/test_{fact_recall, verdict}.py`
- 그다음 커밋: 이 문서만 갱신(`docs: update handoff after E2 preparation commit`). 해시는 `git log -2 --oneline`으로 본다.
- **커밋하지 않고 작업 트리에 두는 것(의도한 상태):**
  - `hello.py` 삭제(` D hello.py`). 사용자가 의도한 삭제다. **복원하지도, 커밋하지도 않는다.** 처리 방법은 사용자에게 묻는다.
  - `docs/PILOT_DATA_COLLECTION_REPORT.md`(`??`). 정답 내용이 있어 **커밋 금지.**
- 파일을 커밋할 때는 `git add -A`나 `git add .`를 쓰지 말고 파일을 지정한다. passage, 벡터, `data/processed/e2/runs/`는 `.gitignore`로 막혀 있다.

### 시작할 때 확인 (새 세션, 몇 초면 끝남)

```bash
cd /home/shin/projects/graphrag
export PYTHONDONTWRITEBYTECODE=1 HF_HUB_OFFLINE=1 GIT_NO_LAZY_FETCH=1
git branch --show-current; git log --oneline -3; git status --short   # 기대: feat/e2-preparation, 위 두 커밋, " D hello.py"와 "?? docs/PILOT_…"만
git diff --stat ec5d4dd -- src/                                         # 기대: 출력 없음
.venv/bin/python -m experiments.e2.checks e1                            # 기대: "문제 없음: e1" (E1 파일 378개)
.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_evaluation_guard.py   # 기대: 2 passed
```

- 기록 6.13의 14개는 `sha256sum`으로 표와 비교한다. 2026-12-22 커밋 직전에 모두 일치했다(6.12의 `verdict.py`도).
- Neo4j: 컨테이너 `neo4j` 켜져 있음, 노드 0개·관계 0개(2026-12-22 확인). C3 실행 전에 비어 있어야 한다.
- `data/processed/e2/runs/`는 아직 없다. 있으면 누가 평가를 실행한 것이므로 멈추고 보고한다.
- 시험 129개 전체는 다시 돌릴 필요가 없다(커밋한 파일이 마지막 통과 뒤 바뀌지 않았다). 파일을 고쳤을 때만 돌린다(8절).

## 4. E2 평가 실행

E2는 `experiments/e2/run.py`로만 실행한다. `src/`의 명령을 직접 실행하면 E1 파일을 읽는다. 파일 이름은 E1과 같게 둔다(설정 비교가 이름으로 짝짓는다).

```bash
cd /home/shin/projects/graphrag
export PYTHONDONTWRITEBYTECODE=1 HF_HUB_OFFLINE=1 GIT_NO_LAZY_FETCH=1
Q=research/evaluation/PILOT_QUESTIONS_v7.jsonl; R=data/processed/e2/runs/e2_20261222
.venv/bin/python -m experiments.e2.run c1 --queries $Q --out $R/c1.jsonl      # c2, c3도 같은 형식
.venv/bin/python -m experiments.e2.run c4 --hops 1 --queries $Q --out $R/c4_1.jsonl
.venv/bin/python -m experiments.e2.run c4 --hops 2 --queries $Q --out $R/c4_2.jsonl
```

- **재현:** 같은 다섯 개를 `…/e2_20261222_repeat/`에 한 번 더 실행한다.
- **참고 실행(정오표 E-13):** `Q`를 `research/evaluation/E2_TERMS_REFERENCE.jsonl`로 바꿔 **C2와 C3만** `…/e2_20261222_terms_ref/`에 실행한다. `terms`는 `config_hash`에 들어가지 않으므로 폴더로 구분한다.
- 방법마다 모델을 GPU에 올린다. 동시에는 2개까지만 돌린다(사전 점검에서 확인한 범위).
- C3은 Neo4j가 비어 있어야 실행된다. 그래프를 넣었다가 되돌린다. 컨테이너 `neo4j`는 끄지 않는다.
- 실행 뒤 `… -m experiments.e2.checks configs data/processed/e1/runs/e1_20261222 $R`이 "문제 없음"이어야 한다. `config_hash`는 기록 6.13의 표와 같아야 한다.

## 5. 채점, 검증, 판정

```bash
RUNS="$R/c1.jsonl $R/c2.jsonl $R/c3.jsonl $R/c4_1.jsonl $R/c4_2.jsonl"
.venv/bin/python -m experiments.e2.run score --questions $Q --runs $RUNS --out $R/report
.venv/bin/python -m experiments.e2.run facts --questions $Q --claims research/evaluation/FACT_CLAIMS_v1.json --runs $RUNS --out $R/fact_report
.venv/bin/python -m experiments.scoring.verdict --report $R/report.json
```

- **독립 채점:** `score.py`를 import하지 않고 요소 판정을 다시 계산해 `report.json`과 비교한다. 규칙: `contains_source_text`가 참인 항목이 정답 passage이고, 공백을 하나로 줄인 근거 구간이 그 항목의 `text`에 통째로 있으면 회수. 그룹끼리 OR, 그룹 안은 AND. 170건(17요소 × 5방법 × 2예산)의 불일치가 0이어야 한다. 예산 초과와 passage 원문과의 차이도 0건인지 본다. 저장된 스크립트는 없다.
- **재현성:** 두 실행의 `.jsonl`은 `latency_ms`를 뺀 모든 값이 같고, `.candidates.json`은 완전히 같아야 한다.
- **참고 판정:** 본 실행의 C1, C4-1, C4-2와 참고 실행의 C2, C3을 묶어 따로 채점하고 판정한다. 채점의 문항 파일은 v7을 쓴다. 판정 코드가 본 판정과 다르면 데이터셋을 확정하지 않는다.
- **판정 규칙(확정):** 기록 6.12의 표. 4000토큰의 M1·M3·M6·M10에 `EASY` → `UNDECIDED` → `ROOM` → `RANKING` → `LINK` 순서로 처음 맞는 하나를 쓴다. 판정별 다음 행동은 계획 10절.
- `ROOM`이어도 연결률 70%, 멀티홉 25/30, 시간 사례 15개를 채워야 확정한다. 뒤의 둘도 아직 재지 않았다.
- 문항이 적어 방법의 우열은 말하지 않는다. 해석의 한계는 계획 12절, 멈추는 조건은 계획 11절.

## 6. 이슈→PR 연결률 (미완료)

- 규칙과 절차: 계획 7절, 정오표 E-15. 47개 중 **33개부터 통과**. 이슈 본문만으로 잰 기존 값은 24/47이다.
- 분모인 `implemented` KEP 47개는 받은 `kep.yaml`로 확인했다. 측정 스크립트는 아직 없다.
- GitHub API를 쓰므로 승인이 필요하다. 원본은 `data/raw/kubernetes_linkrate/`에 두고 E2 코퍼스와 섞지 않는다.

## 7. 바꾸면 안 되는 것

- **E1 결과와 설정:** `data/processed/e1/`, `data/raw/kubernetes/`의 기존 파일, E1 manifest. `… -m experiments.e2.checks e1`로 378개 파일을 확인한다.
- `src/` 전체(커밋 `ec5d4dd`와 같아야 함), Cypher 템플릿, 검색 파라미터(기록 6.3~6.8)
- 문항·정답 v7, 평가 기준, `score.py`, `fact_recall.py`, `verdict.py`. **검색 결과에 맞춰 바꾸지 않는다.**
- 기록 6.13의 E2 파일 14개. 기록의 해시 표에 있는 파일을 고치면 `tests/test_evaluation_guard.py`가 실패한다.
- `src/ingestion/collect.py`는 실행하지 않는다. E1 manifest를 다시 쓴다(계획 4절).

## 8. 작업 규칙과 시험

- `CLAUDE.md`를 따른다. 커밋, push, 평가 실행, 새 수집, 패키지 설치, 파일 삭제는 사용자 승인 뒤에 한다. 평가 실행(4절)은 커밋 승인과 별도로 다시 승인받는다.
- 비밀 값은 `.env`에만 있고 출력하지 않는다. passage, 벡터, 실행 결과, `research/`는 커밋하지 않는다.
- 시험 129개: `.venv/bin/python -m pytest -q -p no:cacheprovider` (4절의 환경 변수 사용). `tests/embedding`(GPU), `tests/retrieval tests/graph`, `tests/e2`, 나머지로 나눠 동시에 돌리면 빠르다.

## 9. 미해결 문제

- `research/`의 문항·정답·정오표는 이 PC에만 있다. 백업 여부는 확인되지 않았다.
- 문항을 10개로 늘린 뒤의 판정 기준이 없다. 새 문항을 실행하기 전에 정한다(기록 6.12).
- 새 근거 후보를 찾는 도구는 확정 정답으로 재면 82%만 찾는다. 표현이 다른 근거는 놓쳤을 수 있다(계획 8절).
- E2의 방해 문서는 KEP뿐이다. 이슈 댓글과 PR의 방해 문서는 없다(계획 12절).
- 본 실험 전에 고칠 것: `terms`의 단수·복수, 패치 없는 버전 표기(기록 6.5).
- 게이트 문서와 태그 코드가 어긋나는 곳이 있어 답변 채점 전에 확인한다(`research/evaluation/GOLD_PASSAGES_REVIEW_v3.md`).
- 댓글의 재배포 조건은 미확인이다.
