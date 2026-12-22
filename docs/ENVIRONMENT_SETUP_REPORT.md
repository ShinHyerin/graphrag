# 검색 실험 환경 구축 보고서 (Phase 1-A)

- 작성일: 2026-12-22
- 범위: 환경 구축과 임베딩 모델 실행 검증까지. **검색 실험은 실행하지 않았고, 검색 성능은 판단하지 않는다.**
- 실측 결과: [EMBEDDING_MODEL_BENCHMARK.md](EMBEDDING_MODEL_BENCHMARK.md) / 평가 파일 해시: [EVALUATION_VERSION_RECORD.md](EVALUATION_VERSION_RECORD.md)

## 1. 보안·파일 관리

| 항목 | 결과 |
|---|---|
| `.env` 권한 | 644 → **600** |
| `.env`의 git 추적 | 아님 (`.gitignore:3`, 추적 파일 0개, 커밋 이력 0건) |
| 검증 문서 복사 | `Downloads` → 참고 자료 `research/`, SHA-256 일치, 원본 유지 |
| 평가 v2 해시 | 기록함 (초안 식별용) |
| 기술 결정 문서 변경 | 원본은 두고 `research/TECHNICAL_DECISION_v2_ERRATA.md`에 E-01~E-05 기록 |

## 2. 하드웨어와 시스템

| 항목 | 값 |
|---|---|
| OS | WSL2 (커널 6.6.87.2) |
| CPU | AMD Ryzen 7 260, 논리 16개 (PyTorch 기본 스레드 8) |
| WSL RAM / swap | 7.4 GiB / 2 GiB |
| GPU | RTX 5060 Laptop, 8,151 MiB, `sm_120` (Blackwell) |
| 드라이버 | 621.47 (CUDA UMD 13.5) |
| Python | 3.11.9, `.venv` |
| 함께 실행 중 | Neo4j 컨테이너 (약 519 MiB) |

## 3. 설치한 패키지와 선정 근거

| 패키지 | 버전 (배포일) | 근거 |
|---|---|---|
| torch | 2.14.1+cu130 (2026-09-30) | `sm_120`은 CUDA 12.8 이상 빌드가 필요해 cu126은 제외. 2.14의 패치 버전이며 드라이버가 CUDA 13.0을 지원. 최신 2.16.0은 배포 5일째라 제외 |
| transformers | 5.20.2 (2026-10-19) | 5.20의 패치 버전. 최신 5.27.1은 배포 11일째 |
| sentence-transformers | 6.2.0 (2026-10-21) | 아래 비교. transformers 5.20.2와 같은 시기 배포 |
| huggingface-hub | 1.33.0 | transformers(>=1.31)와 sentence-transformers를 함께 만족하는 1.x |
| numpy | 2.4.6 | Python 3.11을 지원하는 마지막 계열 (2.5부터 3.12 이상) |
| bm25s | 0.3.15 | 의존성이 numpy뿐이고 유지보수 중. `rank-bm25`는 2022-02 이후 배포 없음 |
| pytest | 9.1.1 (2026-06-19) | 9.1의 패치 버전 |

**FlagEmbedding을 설치하지 않은 이유:** 1.4.2의 필수 의존성에 `peft`(파인튜닝), `accelerate`, `datasets`, `ir-datasets`가 있어 작업 제한과 맞지 않는다. 대신 sentence-transformers로 모델을 읽고, sparse 계산만 `src/embedding/bge_m3.py`에 직접 구현했다.

설치 결과:
- `peft`, `trl`, `bitsandbytes`, `unsloth`, `accelerate`, `datasets`는 설치되지 않았다.
- 기존 패키지 중 바뀐 것은 `setuptools` 65.5.0 → 84.2.1 하나다 (torch 요구). `pip check` 문제 없음.
- `.venv` 5.9 GB, 모델 캐시(`~/.cache/huggingface`) 2.2 GB.

버전 기록: [`requirements.txt`](../requirements.txt)(직접 의존성), [`requirements.lock.txt`](../requirements.lock.txt)(전체).

## 4. GPU 동작 확인

- `torch.cuda.is_available()` = True, CUDA 13.0, cuDNN 9.24
- 빌드 지원 아키텍처에 `sm_120` 포함
- 2000×2000 행렬곱이 GPU에서 FP32·FP16 모두 성공
- BGE-M3 파라미터가 `cuda:0`에 올라가고 순전파 성공

## 5. 코드와 테스트

| 파일 | 내용 |
|---|---|
| `src/embedding/bge_m3.py` | 고정 revision 로더, dense·sparse 인코딩 |
| `src/embedding/benchmark.py` | 설정별 별도 프로세스 실측, VRAM·RAM 보호 조건 |
| `tests/embedding/test_bge_m3.py` | sparse 규칙, 입력 길이, 배치 보호, 모델 출력 (모델 시험 3개 포함) |
| `tests/test_bm25_smoke.py` | BM25 동작 확인 (지어낸 문장 3개) |
| `tests/test_evaluation_guard.py` | 평가 정답 누출 방지, 평가 파일 해시 확인 |
| `pytest.ini` | 시험 경로, `model` 표시 |

```bash
cd /home/shin/projects/graphrag && .venv/bin/python -m pytest -q
```

결과: **30개 통과** (기존 수집 시험 19개 포함).

```bash
cd /home/shin/projects/graphrag && .venv/bin/python -m src.embedding.benchmark
```

## 6. 데이터·평가 주의사항

- E1 원본과 manifest는 바꾸지 않았다 (작업 전후 파일 586개의 SHA-256 비교).
- **E1에는 PR 방해 문서가 없다.** PR 15개가 모두 정답 관련 KEP의 것이라 PR 검색은 실제보다 쉬울 수 있다.
- E1 결과만으로 전체 데이터의 이슈→PR 연결률 70% 기준을 판정하지 않는다.
- **gold 정보 분리:** 실측 입력은 지어낸 문장이고, `src/`의 코드는 평가 파일을 읽지 않는다 (시험으로 확인. 주석·docstring 제외).
  - 주의: `src/ingestion/scope.py`의 KEP·PR 목록은 정답 근거를 바탕으로 정한 **수집 범위**다. 검색·순위 코드에서 이 목록을 쓰면 안 된다.
  - 다음 단계의 검색 실행기는 문항 파일에서 `id`와 `input`만 읽고 `gold`는 채점기만 읽게 나눠야 한다 (아직 구현 안 함).

## 7. 하지 않은 것

파인튜닝 패키지 설치, Ollama 모델 다운로드, GraphRAG·PPR 구현, Neo4j 스키마 확정, 평가 문항 검색, 데이터 추가 수집. LLM 호출 비용 0 (Claude 연결 확인은 모델 정보 조회만 함).

## 8. 남은 사항

1. 청킹 방식과 정답 passage 표시 → 평가 파일 최종 해시 기록
2. RAM 여유: FP16 모델 로딩 중 최대 RSS가 약 4.0 GB다. Neo4j와 함께 쓸 수는 있으나, 다른 큰 프로세스(로컬 LLM 등)와 동시에 올리는 것은 확인하지 않았다.
