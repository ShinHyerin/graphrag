// T2: 릴리스별 게이트 상태. to_ord가 null이면 "종료 미확인"이다.
MATCH (g:FeatureGate)
WHERE any(t IN $terms WHERE g.name_norm CONTAINS t)
   OR EXISTS { MATCH (k:KEP)-[:HAS_GATE]->(g)
               WHERE any(t IN $terms WHERE k.title_norm CONTAINS t) }
MATCH (g)-[:HAS_STATE]->(s:GateState)
WHERE s.observed_at <= datetime($tk)
  AND ($ver_to IS NULL OR s.from_ord <= $ver_to)
  AND ($ver_from IS NULL OR s.to_ord IS NULL OR s.to_ord >= $ver_from)
RETURN g.name AS gate, s.stage AS stage, s.default_value AS default_value,
       s.from_ord AS from_ord, s.to_ord AS to_ord, s.source_ids AS sources
ORDER BY gate, from_ord, to_ord, stage
