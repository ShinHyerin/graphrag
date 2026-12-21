# graphrag

## 프로젝트
채용공고 데이터로 지식그래프를 만들고 Graph RAG로 질의하는 취업 포트폴리오.

## 환경
- WSL Ubuntu
- 작업 전 `source .venv/bin/activate`
- Neo4j: Docker 컨테이너 `neo4j` (bolt://localhost:7687)
- API 키·비밀번호는 `.env`에서만 읽는다. 코드에 직접 적지 않는다. (`.env.example`에 키 이름 목록)
- Claude 인증은 `ant auth login`으로 한다. `.env`에 `ANTHROPIC_API_KEY`를 두지 않는다 (빈 값이어도 로그인 정보보다 먼저 읽힐 수 있음).
- Neo4j 비밀번호를 바꿀 때는 `.env`만 고치지 않는다. Neo4j 안에서도 `ALTER CURRENT USER SET PASSWORD`로 같이 바꾼다 (`NEO4J_AUTH`는 컨테이너를 처음 만들 때만 적용됨).
- 연결 확인: `python src/check_connection.py`

## 규칙
- 코드에는 한국어 주석으로 "왜 이렇게 했는지"를 적는다.
- 파일 삭제나 대량 수정 전에는 먼저 묻는다.
- 새 패키지를 설치하면 requirements.txt를 갱신한다.

## 폴더 구조
- docs/ 문서 · research/ 조사 메모 · papers/ 논문(PDF는 커밋 안 함)
- data/raw/ 원본(커밋 안 함) · data/processed/ 가공 결과
- experiments/ 실험 · src/ 소스 · tests/ 테스트

## 원본 자료 (읽기 전용, git에 올리지 않음)
- 위치: /mnt/c/Users/ASUS/Desktop/graph_rag/채용공고분석
- 내용: 채용공고 원문·분석 보고서·논문 정리·graphrag_jobs_data.json, 프로젝트 진행 가이드
- 이 폴더의 파일은 읽기만 한다. 수정·이동·삭제하지 않는다.
- 이 폴더의 파일을 프로젝트 폴더(~/projects/graphrag) 안으로 그대로 복사하지 않는다.
- 가공한 결과물만 data/processed/에 저장한다. 공고 원문 문장은 넣지 않고 회사·직무·스킬·경력 같은 구조화 필드만 남긴다.
- 원본이 꼭 필요하면 data/raw/에 둔다. data/raw/는 .gitignore에 들어 있어 커밋되지 않는다.
