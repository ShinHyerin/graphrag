"""Neo4j와 Claude API 연결 확인 스크립트.

실행: python src/check_connection.py
"""
import os
import sys

import anthropic
from dotenv import load_dotenv
from neo4j import GraphDatabase

# 키·비밀번호는 코드에 적지 않고 .env에서만 읽는다 (git에 올라가지 않게)
load_dotenv()


def check_neo4j() -> bool:
    uri = os.getenv("NEO4J_URI")
    user = os.getenv("NEO4J_USERNAME")
    password = os.getenv("NEO4J_PASSWORD")
    # 값이 비어 있으면 접속 오류보다 원인을 바로 알 수 있게 먼저 알려준다
    if not (uri and user and password):
        print("[Neo4j] .env에 NEO4J_URI / NEO4J_USERNAME / NEO4J_PASSWORD 중 빈 값이 있음")
        return False
    try:
        # with 문: 확인 후 드라이버 연결을 확실히 닫기 위해
        with GraphDatabase.driver(uri, auth=(user, password)) as driver:
            driver.verify_connectivity()
            record = driver.execute_query('RETURN "ok" AS result').records[0]
            print(f"[Neo4j] 연결 성공: {record['result']}")
        return True
    except Exception as e:
        print(f"[Neo4j] 연결 실패: {type(e).__name__}: {e}")
        return False


def check_claude() -> bool:
    try:
        # 키를 넘기지 않음: `ant auth login` 로그인 정보를 SDK가 자동으로 찾게 하기 위해
        client = anthropic.Anthropic()
        # 모델 정보 조회는 과금되지 않아서, 메시지 호출 대신 연결 확인용으로 쓴다
        model = client.models.retrieve("claude-opus-5-5")
        print(f"[Claude] 연결 성공: {model.display_name}")
        return True
    except anthropic.AuthenticationError:
        print("[Claude] 인증 실패: 터미널에서 `ant auth login`을 다시 실행하세요")
        return False
    except anthropic.APIConnectionError:
        print("[Claude] 네트워크 연결 실패")
        return False
    except anthropic.APIStatusError as e:
        print(f"[Claude] API 오류 ({e.status_code}): {e.message}")
        return False


if __name__ == "__main__":
    ok_neo4j = check_neo4j()
    ok_claude = check_claude()
    # 둘 다 성공해야 종료 코드 0: 나중에 자동 점검에서도 쓸 수 있게
    sys.exit(0 if (ok_neo4j and ok_claude) else 1)
