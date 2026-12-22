"""Cypher 템플릿 3개를 지어낸 그래프에서 확인한다.

한 트랜잭션 안에서 만들고 조회한 뒤 되돌리므로 DB에 노드가 남지 않는다.
Neo4j에 접속할 수 없거나 DB가 비어 있지 않으면 건너뛴다(실제 자료와 섞이지 않게).
"""
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CYPHER = ROOT / "src" / "retrieval" / "cypher"
T1, T2, T3 = sorted(CYPHER.glob("t*.cypher"))
TK = "2026-01-01T00:00:00Z"

GRAPH = """
CREATE (k1:KEP {uid:'K1', number:1, title_norm:'reservewidgetips', source_ids:['k1']}),
       (k2:KEP {uid:'K2', number:2, title_norm:'gadgetcache', source_ids:['k2']}),
       (k3:KEP {uid:'K3', number:3, title_norm:'oldwidgetplan', source_ids:['k3']}),
       (i1:Issue {uid:'I1', published_at:datetime('2024-01-01T00:00:00Z'), source_ids:['i1']}),
       (p1:PullRequest {uid:'P1', published_at:datetime('2024-02-01T00:00:00Z'), source_ids:['p1']}),
       (p2:PullRequest {uid:'P2', published_at:datetime('2027-01-01T00:00:00Z'), source_ids:['p2']}),
       (p3:PullRequest {uid:'P3', published_at:datetime('2024-03-01T00:00:00Z'), source_ids:['p3']}),
       (p4:PullRequest {uid:'P4', published_at:datetime('2024-04-01T00:00:00Z'), source_ids:['p4']}),
       (p5:PullRequest {uid:'P5', published_at:datetime('2027-01-01T00:00:00Z'), source_ids:['p5']}),
       (r1:Release {uid:'R1', ver_ord:1031000, published_at:datetime('2024-05-01T00:00:00Z')}),
       (r2:Release {uid:'R2', ver_ord:1040000, published_at:datetime('2027-05-01T00:00:00Z')}),
       (g:FeatureGate {uid:'G', name:'FrobGate', name_norm:'frobgate'}),
       (k1)-[:TRACKED_BY]->(i1), (i1)-[:LISTS_PR]->(p1), (i1)-[:LISTS_PR]->(p2), (p3)-[:REFERENCES_KEP]->(k1),
       (p4)-[:BACKPORT_OF]->(p1), (p1)-[:INCLUDED_IN]->(r1), (p3)-[:INCLUDED_IN]->(r2),
       (p5)-[:REFERENCES_KEP]->(k2), (k1)-[:HAS_GATE]->(g), (k1)-[:REPLACES]->(k3)
WITH g
UNWIND [['alpha', 1030000, 1030999, '2024-01-01'], ['beta', 1031000, 1031000, '2024-01-01'],
        ['off', 1031001, null, '2024-01-01'], ['minor', 1032000, 1032999, '2024-01-01'],
        ['future', 1030000, null, '2027-01-01']] AS s
CREATE (g)-[:HAS_STATE]->(:GateState {stage:s[0], default_value:false, from_ord:s[1], to_ord:s[2],
                                      observed_at:datetime(s[3] + 'T00:00:00Z'), source_ids:[s[0]]})
"""


@pytest.fixture(scope="module")
def run():
    neo4j = pytest.importorskip("neo4j")
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    uri, user, password = (os.getenv(k) for k in ("NEO4J_URI", "NEO4J_USERNAME", "NEO4J_PASSWORD"))
    if not (uri and user and password):
        pytest.skip(".env에 Neo4j 접속 정보가 없음")
    driver = neo4j.GraphDatabase.driver(uri, auth=(user, password), notifications_min_severity="OFF")
    try:
        driver.verify_connectivity()
    except Exception as error:  # 접속 정보는 메시지에 넣지 않는다
        driver.close()
        pytest.skip(f"Neo4j에 접속할 수 없음: {type(error).__name__}")
    with driver, driver.session() as session:
        if session.run("MATCH (n) RETURN count(n) AS n").single()["n"]:
            pytest.skip("DB가 비어 있지 않음")
        transaction = session.begin_transaction()
        try:
            transaction.run(GRAPH).consume()

            def query(path, terms, ver_from=None, ver_to=None):
                text = path.read_text(encoding="utf-8")
                return transaction.run(text, terms=terms, ver_from=ver_from, ver_to=ver_to, tk=TK).data()

            yield query
        finally:
            transaction.rollback()


def test_t1_follows_links_and_hides_the_future(run):
    rows = run(T1, ["widgetips"])
    assert [(r["pr"], r["release"]) for r in rows] == [("P1", "R1"), ("P3", None), ("P4", None)]
    assert {r["issue"] for r in rows} == {"I1"}


def test_t1_keeps_kep_whose_only_pr_is_in_the_future(run):
    assert [(r["kep"], r["pr"]) for r in run(T1, ["gadgetcache"])] == [("K2", None)]


def test_t2_selects_states_by_version_and_time(run):
    stages = lambda **v: [r["stage"] for r in run(T2, ["frobgate"], **v)]
    assert stages() == ["alpha", "beta", "off", "minor"]
    assert stages(ver_from=1031001, ver_to=1031001) == ["off"]
    assert stages(ver_from=1031000) == ["beta", "off", "minor"]
    assert stages(ver_from=1032002, ver_to=1032002) == ["off", "minor"]
    assert [r["gate"] for r in run(T2, ["widgetips"])][:1] == ["FrobGate"]  # KEP 제목으로도 게이트를 찾는다


def test_t3_returns_relation_direction_or_nothing(run):
    row, = run(T3, ["widgetips"])
    assert (row["relation"], row["from_kep"], row["to_kep"]) == ("REPLACES", "K1", "K3")
    row, = run(T3, ["gadgetcache"])
    assert row["relation"] is None and row["other_sources"] is None


def test_empty_terms_return_nothing(run):
    assert run(T1, []) == run(T2, []) == run(T3, []) == []
