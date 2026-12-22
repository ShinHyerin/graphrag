// T3: KEP 간 관계. KEP 관계의 Tk 필터는 KEP 파일 이력을 수집한 뒤에야 걸 수 있어 지금은 없다.
MATCH (k:KEP)
WHERE any(t IN $terms WHERE k.title_norm CONTAINS t)
   OR EXISTS { MATCH (k)-[:HAS_GATE]->(g:FeatureGate)
               WHERE any(t IN $terms WHERE g.name_norm CONTAINS t) }
OPTIONAL MATCH (k)-[r:REPLACES|SEE_ALSO]-(o:KEP)
RETURN k.uid AS kep, type(r) AS relation,
       startNode(r).uid AS from_kep, endNode(r).uid AS to_kep,
       k.source_ids AS kep_sources, o.source_ids AS other_sources
ORDER BY k.number, o.number, relation, from_kep
