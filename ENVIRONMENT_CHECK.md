# GraphRAG 개발 환경 사전 점검

- 점검 일시: 2026-12-22 (WSL `nvidia-smi` 기준 10:42)
- 1차: 읽기 전용 명령만 실행. 설치·다운로드·설정 변경·삭제 없음. 새로 만든 파일은 이 문서 하나
- 2차(같은 날, 사용자 승인 후): Docker Desktop을 실행하고 Neo4j·Claude 연결 확인. 10·11번과 Claude API 항목에 반영
- 3차(같은 날, 사용자 승인 후): Windows Ollama 서버를 잠시 실행해 모델 응답과 접속 확인 후 종료. 12·13번에 반영
- 상태 구분: **정상 / 미설치 / 오류 / 미확인**

## 요약

| # | 항목 | 상태 | 핵심 결과 |
|---|---|---|---|
| 1 | WSL·Ubuntu | 정상 | WSL 2.6.3.0 (WSL2), Ubuntu 24.04.4 LTS |
| 2 | Python | 정상 | 3.11.9 (pyenv) |
| 3 | 가상환경 | 정상 | `.venv` (Python 3.11.9) |
| 4 | 디렉터리 구조 | 정상 | CLAUDE.md의 폴더 구조와 일치 |
| 5 | GPU 인식 | 정상 | WSL에서 `nvidia-smi` 동작 |
| 6 | GPU 모델·VRAM | 정상 | RTX 5060 Laptop, 8151 MiB |
| 7 | 드라이버·CUDA | 정상 (툴킷은 미설치) | 드라이버 621.47, CUDA 13.5까지 지원 |
| 8 | PyTorch | 미설치 | `.venv`, pyenv 3.11.9, `/usr/bin/python3` 모두 없음 |
| 9 | RAM·저장 공간 | 정상 (RAM 여유 적음) | 호스트 15.3 GB / WSL 7.4 GiB, C: 여유 244 GB |
| 10 | Docker | 정상 | 1차에는 꺼져 있었고, 실행 후 데몬 접속 성공 |
| 11 | Neo4j | 정상 (Docker) | 컨테이너 `neo4j` 5.26.35, 연결 성공, 노드 0개 |
| 12 | Ollama | 정상 (Windows) / 오류 (WSL에서 접속) | Windows 0.40.22 동작, WSL 배포판에서는 접속 실패 |
| 13 | 로컬 모델 | LLM 정상 / 임베딩 미설치 | EXAONE 3.5 2.4b, 7.8b Q4_K_M |
| 14 | Git·GitHub | 정상 | 원격 main과 로컬 HEAD 일치 |
| 15 | 패키지 충돌 | 정상 (정리 후보 1건) | `pip check` 통과, 불필요해 보이는 `pi` 패키지 |

## 상세 근거

### 1. WSL·Ubuntu — 정상
- `wsl.exe --version`: WSL 2.6.3.0, 커널 6.6.87.2-1, WSLg 1.0.71, Windows 10.0.26300.10251
- `wsl.exe -l -v`: Ubuntu-24.04 (Running, 2), docker-desktop (Stopped, 2)
- `/etc/os-release`: Ubuntu 24.04.4 LTS / `/etc/wsl.conf`: `systemd=true`
- `.wslconfig` 파일 없음, 네트워크 모드 `nat` (`wslinfo --networking-mode`)

### 2~3. Python·가상환경 — 정상
- `python3 --version`: 3.11.9 (`~/.pyenv/shims`). `/usr/bin/python3`도 있음
- `pyenv versions`: `system`, `3.11.9`(전역)
- `.venv/pyvenv.cfg`: 3.11.9, `include-system-site-packages = false`, pip 26.3.1
- `uv`, `conda`, `poetry`: 찾을 수 없음
- 점검 셸에서는 `VIRTUAL_ENV`가 비어 있었음 (활성화하지 않고 `.venv/bin/python`을 직접 실행)

### 4. 프로젝트 디렉터리 — 정상
- `data/{raw,processed}`, `docs`, `experiments`, `papers`, `research`, `src`, `tests` 존재
- 코드는 `src/check_connection.py`와 루트의 `hello.py`(한 줄 출력 예제) 두 개
- `.env` 존재, `NEO4J_URI`·`NEO4J_USERNAME`·`NEO4J_PASSWORD` 값 있음 (값은 출력하지 않음)
- `.env`는 `.gitignore`로 제외되고 커밋 이력에도 없음. 파일 권한은 `644`

### 5~7. GPU·드라이버·CUDA — 정상
- `nvidia-smi`: NVIDIA GeForce RTX 5060 Laptop GPU, VRAM 8151 MiB (점검 시 0 MiB 사용)
- NVIDIA-SMI 620.85.01, KMD(드라이버) 621.47, CUDA UMD 13.5
- `/usr/lib/wsl/lib`에 `libcuda.so` 있음
- `nvcc` 없음, `/usr/local/cuda*` 없음 → CUDA 툴킷 미설치
- 참고(명령으로 검증하지 않은 일반 지식): PyTorch 공식 wheel은 CUDA 런타임을 포함하므로 툴킷 없이 쓸 수 있는 것이 보통. RTX 50 시리즈는 CUDA 12.8 이상 빌드가 필요

### 8. PyTorch — 미설치
- `.venv`에서 `import torch`: `ModuleNotFoundError`
- 따라서 **PyTorch의 CUDA 사용 가능 여부는 미확인**
- `~/.cache/torch`(2.5 MB, `ultralytics_yolov5_master` 등)가 남아 있음. 어느 환경에서 만든 것인지는 미확인

### 9. RAM·저장 공간 — 정상 (RAM 여유 적음)
- WSL: RAM 7.4 GiB (가용 6.8 GiB), Swap 2.0 GiB, CPU 16스레드 (AMD Ryzen 7 260)
- Windows 호스트: RAM 15.3 GB, 내장 GPU AMD Radeon 780M
- WSL `/`: 1007 GB 중 940 GB 여유로 표시되나 가상 디스크 상한값임
- 실제 한도는 Windows C:의 여유 **244 GB** (953 GB 중 75% 사용)
- Ubuntu 가상 디스크 파일 크기: 37.8 GB

### 10. Docker — 정상
- CLI: Docker 29.10.2, Compose v5.8.1 (Docker Desktop 4.103.0)
- 1차: 데몬 접속 실패. Docker Desktop이 꺼져 있었음 (`AutoStart: false`)
- 2차: `docker desktop start` 후 서버 29.10.2 접속 성공. WSL에 `/usr/bin/docker`, `/var/run/docker.sock` 생성
- 사용자 `shin`은 `docker` 그룹에 속함
- Docker에 잡힌 메모리: 7,933,714,432 바이트 (약 7.4 GiB)
- 이미지: `neo4j:5`(936 MB), `hello-world`. 볼륨: `neo4j_data`와 익명 볼륨 2개

### 11. Neo4j — 정상 (Docker 컨테이너)
- WSL 네이티브 설치는 없음
- 컨테이너 `neo4j` (이미지 `neo4j:5`), 포트 7474·7687
- 재시작 정책 `unless-stopped`: Docker Desktop을 켜자 자동으로 시작됨
- 데이터는 볼륨 `neo4j_data`(`/data`)에 저장
- `python src/check_connection.py`: `[Neo4j] 연결 성공: ok`
- Neo4j Kernel 5.26.35 community, APOC 프로시저 190개, 노드 0개

### 12~13. Ollama·로컬 모델 — Windows 정상 / WSL 접속 오류 / 임베딩 미설치
- WSL에는 `ollama` 명령 없음. Windows에 `ollama.exe` 0.40.22 설치
- `ollama list`: `exaone3.5:2.4b`(1.6 GB), `hf.co/LGAI-EXAONE/EXAONE-3.5-7.8B-Instruct-GGUF:Q4_K_M`(4.8 GB), `exaone:latest`(ID `099a498b9cbf`, 7.8B와 동일)
- 응답 시험 (한국어 질문 1개, 모델당 1회, 컨텍스트 4096)

| 모델 | 처리 장치 | 첫 로드 | 생성 속도 | VRAM 사용 |
|---|---|---|---|---|
| 2.4b | 100% GPU | 5.7초 | 160.5 토큰/초 | 1900 MiB |
| 7.8b Q4_K_M | 100% GPU | 12.8초 | 66.7 토큰/초 | 5062 MiB |

- 생성 토큰이 42·44개인 짧은 시험이라 속도는 참고치. 답변 품질과 긴 컨텍스트는 평가하지 않음
- 접속 확인

| 접속 위치 | 결과 |
|---|---|
| Windows `127.0.0.1:11434` | 성공 |
| WSL `localhost:11434` | 실패 (curl 종료 코드 7) |
| WSL → 게이트웨이 IP | 실패 (시간 초과, 종료 코드 28) |
| `neo4j` 컨테이너 → `host.docker.internal:11434` | 성공 |

- 서버는 `127.0.0.1`에서만 수신하고 WSL 네트워크 모드는 `nat`. 이것이 WSL 접속 실패의 원인으로 판단됨
- 임베딩 모델: `ollama list`에 없음. Hugging Face 캐시 폴더(WSL·Windows)와 LM Studio 모델 폴더도 없음
- 시험 후 서버를 종료함 (11434 수신 없음, VRAM 0 MiB)

### 14. Git·GitHub — 정상
- git 2.43.0, `user.name=shin`, `user.email`은 GitHub noreply 주소
- origin: `https://github.com/ShinHyerin/graphrag.git`, `ls-remote` 성공
- 로컬 `main` HEAD = 원격 `main` (`f4fb460`), 점검 시작 시 작업 트리 깨끗, stash 없음
- `gh` 2.45.0, 계정 `ShinHyerin` 로그인 (scope: gist, read:org, repo, workflow)
- 병합이 끝난 원격 브랜치 `docs/update-claude-md`가 남아 있음

### 15. 패키지·의존성 — 정상 (정리 후보 1건)
- `pip check`: `No broken requirements found.`
- `requirements.txt`: `anthropic==2.23.0`, `neo4j==6.4.1`, `python-dotenv==1.2.4` — 설치 버전과 일치
- `pi 0.1.2`("Simpler python package installation"): requirements에 없고 다른 패키지가 요구하지 않음. 실수로 설치한 것으로 추정되나 설치 경위는 미확인
- 하위 의존성 버전은 고정되어 있지 않음
- PyTorch·임베딩 라이브러리 추가 시의 충돌 여부는 **미확인** (설치 대상이 정해지지 않음)

### 추가 확인: Claude API 인증 — 정상
- `ant` 2.22.0. 1차에는 OAuth 액세스 토큰이 만료로 표시됨
- 2차: `src/check_connection.py`에서 `[Claude] 연결 성공: Claude Opus 5.5` (모델 정보 조회만, 메시지 호출 없음), 종료 코드 0
- 이후 `ant auth status`의 만료 시각이 2026-12-22 18:49 KST로 갱신됨. 재로그인은 필요 없었음
- 점검 셸에 `ANTHROPIC_BASE_URL`이 설정되어 있음 (값은 `ant` 출력상 `https://api.anthropic.com`)

## 파인튜닝 확장 점검 (4차, 조회만)

현재 우선순위는 파인튜닝 없는 검색·지식그래프 검증이다. 아래는 나중에 LoRA·QLoRA 실험을 더할 수 있는지 본 것으로, 설치·다운로드·코드 작성은 하지 않았다.

### A. 설치 상태 — 모두 미설치
`.venv`, pyenv 3.11.9, `/usr/bin/python3`의 `pip list`에서 torch, transformers, peft, trl, bitsandbytes, unsloth, accelerate, datasets가 모두 없음. `~/.cache/huggingface`도 없음.

### B. 버전 호환성 — 설치 시험 전이라 미확인
PyPI 메타데이터(2026-12-22 조회) 기준.

| 패키지 | 최신 | 주요 요구사항 | Unsloth 2026.12.14가 허용하는 범위 |
|---|---|---|---|
| torch | 2.16.0 | Python 3.11 이상 | 2.4.0 이상 **2.15.0 미만** |
| transformers | 5.27.1 | torch 2.6 이상 | **5.18.0 이하** (일부 버전 제외) |
| trl | 1.20.0 | torch 2.6 이상, datasets 4.7 이상 | 1.20.0 이하 |
| datasets | 5.2.0 | | **5.0.0 미만** |
| peft | 0.22.0 | torch 1.13 이상 | 0.18.0 이상 |
| bitsandbytes | 0.51.0 | torch 2.6 이상 | 0.45.5 이상 (일부 제외) |
| accelerate | 1.16.0 | torch 2.6 이상 | 0.34.1 이상 |

- Unsloth를 쓴다면 **최신 torch·transformers·datasets를 그대로 설치하면 안 됨**
- PyTorch의 cp311 Linux wheel: cu128은 2.11.0까지, cu130은 2.14.1까지, cu132는 2.16.0까지 있음. 드라이버는 CUDA 13.5까지 지원
- 후보 조합: torch 2.14.x (cu130) + Unsloth 허용 범위. 실제 의존성 해석과 GPU 동작은 미확인
- [Unsloth 요구사항](https://unsloth.ai/docs/get-started/fine-tuning-for-beginners/unsloth-requirements): Linux·WSL(Ubuntu 20.04 이상), RTX 50 지원, Blackwell은 CUDA 12.8 이상, Python 3.11~3.13
- [bitsandbytes 설치 문서](https://huggingface.co/docs/bitsandbytes/main/en/installation): 4bit NF4는 Compute Capability 6.0 이상, Linux CUDA 12.8 wheel에 `sm120`(RTX 50) 포함, glibc 2.24 이상 (현재 2.39)
- 빌드 도구: gcc 13.3.0 있음, cmake·nvcc 없음

### C. RTX 5060 8GB 경량 파인튜닝 — 작은 모델은 가능성 있음 (미측정)
Unsloth 문서의 QLoRA 최소 VRAM은 3B 3.5 GB, 8B 6 GB이며 "절대 최소치"라고 적혀 있다. LoRA(4bit 아님)는 3B 8 GB, 8B 22 GB.

| 대상 | 판단 (추정) |
|---|---|
| 2.4~3B QLoRA | 가능성 높음. 첫 시험 대상으로 적합 |
| 7.8~8B QLoRA | 빠듯함. 배치 1, 짧은 시퀀스부터 확인 필요 |
| 8B LoRA (비양자화) | 8 GB로는 불가 |

- 학습 전에 Ollama 모델을 내려야 함 (7.8B가 VRAM 5062 MiB 사용)
- WSL RAM 7.4 GiB가 먼저 걸릴 수 있음. 7.8B 원본 가중치는 16bit 기준 약 16 GB로 계산되어, 로드·병합 때 부족할 수 있음

### D. Ollama와 Hugging Face 환경 분리 — 가능
- 현재 Ollama는 Windows에서 실행되고 모델은 `C:\Users\<사용자>\.ollama`에 있음. 학습 환경은 WSL에 따로 만들 수 있음
- 권장: 앱용 `.venv`와 학습용 `.venv-train`을 분리 (버전 제한이 앱 환경에 번지지 않게). `.gitignore` 추가 필요
- 공유 자원: GPU VRAM, 호스트 RAM, C: 드라이브 여유 공간
- Ollama의 GGUF 파일은 학습 원본으로 쓰지 않고 Hugging Face 원본 가중치를 따로 받는 것이 일반적 (일반 지식)
- [Ollama 가져오기 문서](https://docs.ollama.com/import): safetensors 모델 디렉터리와 GGUF를 `FROM`으로 가져올 수 있음. **LoRA 어댑터를 직접 가져오는 방법은 이 문서에 없어 미확인**. 병합 후 가져오는 경로를 우선 검토
- EXAONE의 Transformers·Unsloth 지원 여부는 미확인

### E. 주의: EXAONE 라이선스
[EXAONE-3.5-7.8B-Instruct 라이선스](https://huggingface.co/LGAI-EXAONE/EXAONE-3.5-7.8B-Instruct/raw/main/LICENSE) (1.1 - NC) 확인 결과. 2.4B는 따로 확인하지 않음.

- 연구 목적에 한해 허용, 모델·파생 모델·**출력물**의 상업적 이용 금지
- 모델·파생 모델·**출력물을 다른 모델의 개발·개선에 쓰는 것 금지** (EXAONE이 만든 데이터로 다른 모델을 학습시키면 해당)
- 파생 모델 이름은 `EXAONE`으로 시작해야 함. 외부 배포는 조항상 제한이 커서 서면 동의를 전제로 보는 편이 안전
- 연구 결과 공개는 허용 (모델 이름·버전 표기)
- 판단: 포트폴리오에서 파인튜닝 모델을 공개할 계획이면 라이선스가 더 자유로운 모델을 비교 후보에 넣을 것. 법률 해석은 확정이 아님

### F. LLM Provider 교체 구조 (설계 제안, 구현 안 함)

```
RAG / GraphRAG 파이프라인
   ├─ LLMProvider.generate(messages, options) → 텍스트 + 사용 토큰
   │     ├─ OpenAI 호환 어댑터 : Ollama, llama.cpp server, vLLM
   │     └─ Anthropic 어댑터   : claude-haiku-5-5
   └─ EmbeddingProvider.embed(texts) → 벡터
```

- 파이프라인은 인터페이스만 알고, provider·`base_url`·모델명은 설정 파일에서 읽음
- 파인튜닝 모델은 서빙 도구에 새 모델명으로 올리고 설정만 바꿔 연결
- 역할별 설정 분리: 그래프 추출용 / 답변 생성용 / 평가용. 한쪽을 바꿔도 다른 조건이 고정되어 비교가 가능
- 실험 로그에 provider, 모델, 어댑터 버전, 양자화, 토큰, 비용을 남김
- 임베딩 모델을 바꾸면 벡터 색인을 다시 만들어야 하므로 색인에 모델명을 함께 저장
- WSL → Windows Ollama 접속 문제(12번)는 `base_url` 설정과 별개로 해결해야 함. 4차 점검 시점의 네트워크 모드는 아직 `nat`

## 후속 작업 (승인 후 진행)

### 먼저 해결할 것
1. WSL → Windows Ollama 접속: `C:\Users\<사용자>\.wslconfig`를 새로 만들어 `networkingMode=mirrored`를 설정함 (사용자 승인, **아직 적용·검증 전**)
   - 적용: PowerShell에서 `wsl --shutdown` 후 WSL 다시 열기
   - 확인: Ollama 실행 후 WSL에서 `curl http://localhost:11434/api/version`, Docker Desktop 실행 후 `python src/check_connection.py`
   - 되돌리기: `.wslconfig` 파일 삭제 후 `wsl --shutdown`

### 논문·데이터셋 확정 후 결정할 것
2. PyTorch 설치 (CUDA 12.8 이상 빌드, 버전은 파인튜닝 확장 점검 B 참고) 후 `torch.cuda.is_available()` 확인
3. 임베딩 모델 선정·다운로드
4. LLM 실행 위치 결정: Windows Ollama 유지 / WSL 설치
5. 메모리 배분 검토: Neo4j + 7.8B 모델 + 임베딩을 동시에 쓰면 호스트 15.3 GB, VRAM 8 GB가 빠듯할 수 있음 (추정, 미측정). `.wslconfig` 조정 여부 결정

### 선택적 정리
6. `pi` 패키지 제거
7. `.env` 권한을 `600`으로 변경
8. 병합된 원격 브랜치 삭제, `hello.py` 정리
