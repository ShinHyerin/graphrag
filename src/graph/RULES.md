# E1 그래프 적재 규칙

관계는 규칙으로만 만든다. LLM 호출은 0회이고, 빠진 링크를 손으로 넣지 않는다. 코드는 `rules.py`, 노드 속성 형식은 `src/retrieval/cypher/SCHEMA.md`.

## 노드

| 노드 | 대상 | `source_ids`에 넣는 passage |
|---|---|---|
| `KEP` | 범위의 KEP 12개 | 그 KEP의 README, kep.yaml |
| `Issue` | KEP 번호와 같은 enhancements 이슈 | 그 이슈의 본문과 댓글 |
| `PullRequest` | 수집한 PR 15개 | 본문, 댓글, 리뷰, **이 PR을 `[#N](…/pull/N)`으로 인용한 CHANGELOG** |
| `Release` | 어떤 PR이 `INCLUDED_IN`으로 가리키는 릴리스 | 없음 |
| `FeatureGate` | kep.yaml의 게이트와 게이트 문서가 있는 게이트 | 없음 |
| `GateState` | 게이트 문서의 단계 항목, 태그 코드의 상태 | 게이트 문서 또는 코드 passage |

## 관계

| 관계 | 규칙 | 방식 |
|---|---|---|
| `TRACKED_BY` | KEP 번호 = 이슈 번호 | E |
| `LISTS_PR` | **이슈 본문**에 저장소가 명시된 `kubernetes/kubernetes` PR. 댓글의 언급은 넣지 않는다 | R |
| `REFERENCES_KEP` | PR 제목·본문의 KEP 표기(이슈 주소, `keps/...` 경로, `KEP-N`) | R |
| `BACKPORT_OF` | PR 본문의 `Cherry pick of #N` | R |
| `INCLUDED_IN` | 병합 커밋을 처음 포함한 태그(git 조상 관계, 0단계 품질 점검) 또는 PR을 인용한 CHANGELOG 절. 어느 근거인지 `basis`에 남긴다 | R |
| `HAS_GATE`, `REPLACES`, `SEE_ALSO` | kep.yaml의 `feature-gates`, `replaces`(·`superseded-by`의 반대), `see-also`. 범위 안 KEP만 | E |
| `HAS_STATE` | 게이트 문서 `stages`(E), 태그 코드의 게이트 정의(R) | E, R |

## 값과 시각

- 게이트 상태: 문서와 코드를 **합치거나 고치지 않고 각각 한 행**으로 둔다. 코드 행은 그 태그의 버전에만 해당한다. 코드의 `GA`는 문서의 `stable`로 적는다.
- `observed_at`: 문서 행은 고정 commit까지의 마지막 수정 시각, 코드 행은 태그 시각.
- `Release.published_at`: alpha·beta·rc는 그 마이너 `.0` 태그 시각(평가 기준 2절).
- `INCLUDED_IN`이 git 근거뿐이면 `source_ids`가 비고 `basis: ["git"]`이다.
- 신뢰도는 저장하지 않는다(모든 관계가 규칙 기반, 가중치 1.0).

## 그래프로 닿지 않는 자료 (C3·C4의 한계)

- 수집한 PR을 링크로 인용하지 않는 CHANGELOG passage (1,529개 중 1,506개)
- kube-proxy 코드 passage 8개
- 범위 밖 KEP, 수집하지 않은 PR

## 실행

`python -m src.graph.load`는 `data/processed/e1/graph_v1.json`을 만들고 Neo4j에 넣어 본 뒤 되돌린다. `--apply`를 붙이면 빈 DB에만 실제로 적재한다.
