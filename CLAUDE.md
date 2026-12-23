# graphrag

## 프로젝트
공개 협업 기록(1순위 Apache Kafka, 2순위 Kubernetes SIG — 사전 검증 후 확정)으로
컨텍스트 DB(지식그래프 + 벡터)를 만들고, GraphRAG의 효과와 한계를 기존 RAG와 비교 실험으로 증명하는 포트폴리오.
채용공고 분석은 필요 역량을 정하기 위한 근거 자료이며, 프로젝트 데이터로 쓰지 않는다.

## 환경
- WSL Ubuntu
- 작업 전 `source .venv/bin/activate`
- Neo4j: Docker 컨테이너 `neo4j` (bolt://localhost:7687)
- API 키·비밀번호는 `.env`에서만 읽는다. 코드에 직접 적지 않는다. (`.env.example`에 키 이름 목록)
- Claude 인증은 `ant auth login`으로 한다. `.env`에 `ANTHROPIC_API_KEY`를 두지 않는다 (빈 값이어도 로그인 정보보다 먼저 읽힐 수 있음).
- Neo4j 비밀번호를 바꿀 때는 `.env`만 고치지 않는다. Neo4j 안에서도 `ALTER CURRENT USER SET PASSWORD`로 같이 바꾼다 (`NEO4J_AUTH`는 컨테이너를 처음 만들 때만 적용됨).
- 연결 확인: `python src/check_connection.py`

## LLM 사용
- 개발·반복 작업은 로컬 LLM이 기본.
- 유료 API는 claude-haiku-5-5만 쓴다 (대량 작업은 Batch API). Sonnet·Opus 호출은 먼저 묻는다.
- 프롬프트는 10만 토큰 미만으로 유지한다 (넘으면 Haiku 단가가 5배).
- 실험마다 사용 토큰과 비용을 로그로 남긴다.

## 규칙
- 코드에는 한국어 주석으로 "왜 이렇게 했는지"를 적는다.
- 파일 삭제나 대량 수정 전에는 먼저 묻는다.
- 새 패키지를 설치하면 requirements.txt를 갱신한다.

## Git 커밋 메시지
- Conventional Commits를 따른다. 제목은 영어로 `type(scope): description`.
- 제목과 본문 사이에 빈 줄을 넣는다.
- 본문은 한글로 변경 내용, 변경 이유, 검증 결과를 적는다. **실제로 하지 않은 검증은 적지 않는다.**
- 이 규칙 이전의 커밋 메시지와 이력은 바꾸지 않는다.

```
docs(evaluation): finalize link rate criteria

* 이슈와 PR의 유효 연결 판정 기준 확정
* 사람 검토 및 불확실한 연결 처리 규칙 명문화
* 기존 평가 데이터와 고정 해시의 무결성 확인
```

## 폴더 구조
- docs/ 문서 · research/ 조사 메모 · papers/ 논문(PDF는 커밋 안 함)
- data/raw/ 원본(커밋 안 함) · data/processed/ 가공 결과
- experiments/ 실험 · src/ 소스 · tests/ 테스트

## 참고 자료 (읽기 전용, git에 올리지 않음)
- 위치: /mnt/c/Users/ASUS/Desktop/graphrag/research/
- 내용: 채용시장 분석 보고서, 데이터셋 선정 타당성 분석, Aside 원자료(graphrag_jobs_data.json 등), 진행 가이드
- 읽기만 한다. 수정·이동·삭제하지 않고, 프로젝트 폴더로 복사하지 않는다.
- 프로젝트 저장소의 research/ 폴더 내용도 커밋하지 않는다 (.gitignore로 막음, .gitkeep만 예외).
- 프로젝트 데이터(Kafka 등)의 원본은 data/raw/에 둔다. data/raw/는 .gitignore에 들어 있어 커밋되지 않는다.
