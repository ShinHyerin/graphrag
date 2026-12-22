# Cypher 템플릿이 가정하는 그래프 스키마 (E1)

템플릿 3개의 결과는 아래 약속을 지켜 적재해야 의도대로 나온다. 적재 규칙(어떤 링크를 어디서 뽑는지)은 `src/graph/RULES.md`에 있다.

## 노드

| 라벨 | 속성 (형) |
|---|---|
| `KEP` | `uid`, `number`(정수), `title_norm`, `status`, `source_ids`(passage ID 목록) |
| `Issue` | `uid`, `published_at`(datetime), `source_ids` — 본문과 **모든 댓글**의 passage |
| `PullRequest` | `uid`, `published_at`(datetime), `merged_at`(datetime 또는 없음), `source_ids` — 본문, 댓글, 리뷰의 passage와, 이 PR을 링크로 인용한 CHANGELOG passage |
| `Release` | `uid`, `ver_ord`(정수), `published_at`(datetime) |
| `FeatureGate` | `uid`, `name`, `name_norm` |
| `GateState` | `stage`, `default_value`, `from_ord`, `to_ord`, `observed_at`(datetime), `source_ids` |

## 관계

`(KEP)-[:TRACKED_BY]->(Issue)`, `(Issue)-[:LISTS_PR]->(PullRequest)`, `(PullRequest)-[:REFERENCES_KEP]->(KEP)`,
`(PullRequest)-[:BACKPORT_OF]->(PullRequest)`, `(PullRequest)-[:INCLUDED_IN]->(Release)`,
`(KEP)-[:HAS_GATE]->(FeatureGate)`, `(FeatureGate)-[:HAS_STATE]->(GateState)`, `(KEP)-[:REPLACES|SEE_ALSO]->(KEP)`

## 값의 형식

- `title_norm`, `name_norm`: `src/retrieval/terms.py`의 `norm()`과 같은 정규화(영숫자만, 소문자). `terms`와 같은 형식이어야 `CONTAINS`가 맞는다.
- `ver_ord` = `major×1000000 + minor×1000 + patch`.
- `GateState.from_ord`: 패치가 없는 버전(`1.32`)은 `.0`으로 본다.
- `GateState.to_ord`: 패치가 없는 버전(`1.32`)은 **그 마이너의 모든 패치**를 뜻하므로 patch를 999로 둔다(`1032999`). `.0`으로 두면 1.32.1이 범위에서 빠진다. 패치가 적힌 버전(`1.31.0`)은 그대로 쓴다. 끝이 없으면 null.

## 파라미터

`$terms`(문자열 목록), `$ver_from`, `$ver_to`(정수 또는 null), `$tk`(ISO 시각 문자열)

## 실행 규칙 (평가 기준 4.5)

모든 문항에 T1, T2, T3를 전부 실행한다. 반환된 `source_ids`의 합집합을 후보로 삼아 C1과 같은 점수로 정렬하고 같은 예산에서 자른다.
