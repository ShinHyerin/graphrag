// T1: KEP → 이슈 → PR → 릴리스.
// Tk 조건을 각 MATCH 안에 둔다. 바깥에서 거르면 PR이 모두 미래인 KEP가 행째로 사라진다.
MATCH (k:KEP)
WHERE any(t IN $terms WHERE k.title_norm CONTAINS t)
   OR EXISTS { MATCH (k)-[:HAS_GATE]->(g:FeatureGate)
               WHERE any(t IN $terms WHERE g.name_norm CONTAINS t) }
OPTIONAL MATCH (k)-[:TRACKED_BY]->(i:Issue)
  WHERE i.published_at <= datetime($tk)
OPTIONAL CALL (k, i) {
  MATCH (i)-[:LISTS_PR]->(p:PullRequest) WHERE p.published_at <= datetime($tk) RETURN p
  UNION
  MATCH (p:PullRequest)-[:REFERENCES_KEP]->(k) WHERE p.published_at <= datetime($tk) RETURN p
  UNION
  MATCH (i)-[:LISTS_PR]->(:PullRequest)<-[:BACKPORT_OF]-(p:PullRequest)
  WHERE p.published_at <= datetime($tk) RETURN p
}
OPTIONAL MATCH (p)-[:INCLUDED_IN]->(r:Release)
  WHERE r.published_at <= datetime($tk)
RETURN k.uid AS kep, i.uid AS issue, p.uid AS pr, r.uid AS release,
       k.source_ids AS kep_sources, i.source_ids AS issue_sources, p.source_ids AS pr_sources
// 다시 실행해도 행 순서가 같도록 끝까지 정한다
ORDER BY k.number, p.merged_at, p.uid, r.ver_ord, i.uid
