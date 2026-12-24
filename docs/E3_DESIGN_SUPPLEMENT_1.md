# E3 설계 보완 1 (확정 2026-12-23)

- 사용자가 "확정하고 수정"으로 승인했다. 해시: `data/manifests/e3_supplement_1.sha256`. **고치지 않는다.**
- 승인받은 초안에서 더 정확히 고친 곳 두 군데: 4절의 `terms` 설명, 6절의 "구현 전"이 가리키는 KEP. 규칙은 그대로다.
- 대상: `docs/E3_DESIGN.md` (SHA-256 `b68f2ff8053b68629c429ae556176bf32b01fe005e2d9db2d435ad465c813594`). **원본은 고치지 않는다.** 두 문서가 다른 곳은 이 문서를 따른다.
- 작성 시점: passage·임베딩·그래프를 만든 뒤, **문항 고정과 검색 실행 전**.
- 본 것: 후보 수, 값이 어긋난 수, 질문 틀에서 뽑히는 용어 수. 검색 결과는 없다. 이 규칙들은 그 개수를 본 뒤에 정했다.

## 1. 바꾸지 않는 것

비교할 방법과 설정, 유형별 목표 수(F 14, R 14, K 8, T 15, S 10), 주 분석 최소 30개, 난수 시드, 지표, 판정 순서와 문구.

## 2. 바꾸는 것

| 번호 | 문제 | 바꾸는 규칙 |
|---|---|---|
| S1 | F는 릴리스 절을 묻는데 정답에 그 값이 없다. 후보 28개 중 25개는 항목이 절 2곳 이상에 있다 | **마이너 버전**을 묻고 정답에 기록한다. 마이너 버전이 2개 이상이면 후보에서 뺀다(지금 0개) |
| S2 | 단계 버전은 KEP의 계획 값인데 질문이 그렇게 말하지 않는다 | 질문에 "planned"를 쓴다. 정답은 kep.yaml의 값이다 |
| S3 | T는 계획 버전과 문서의 기본값을 잇는데, 둘이 어긋날 때의 규칙이 없다 | T에서 다음을 뺀다: 그 버전을 덮는 문서의 단계명이 물은 단계와 다름, 또는 버전이 1.38보다 뒤. 두 조건에 걸리는 것은 같은 후보 3개다(81 → 78, KEP 29개 그대로) |
| S4 | 링크 끊기가 K와 T의 링크를 지우지 않는다 | `SEE_ALSO`, `REPLACES`, `HAS_GATE`를 더한다(3절) |
| S5 | 틀과 코드가 해시로 고정돼 있지 않다 | 문항 생성 **전에** 고정한다(5절) |
| S6 | 틀이 검색 경로를 알려 준다 | 새 틀을 쓴다(4절) |

R, K, S는 게이트 문서와 값이 달라도 빼지 않는다. 묻는 것이 계획 값이라 정답이 달라지지 않기 때문이다. 대신 표시한다(6절).

S1은 회수율 판정에는 영향이 없다. 채점은 근거 구간만 본다. 정답 값은 문항 점검(D2)에 쓴다. 마이너 버전은 CHANGELOG passage의 머리말에 있어 회수한 컨텍스트에 함께 들어간다.

## 3. 링크 끊기

- 대상: `LISTS_PR`, `REFERENCES_KEP`, `BACKPORT_OF`, `INCLUDED_IN`, **`SEE_ALSO`, `REPLACES`, `HAS_GATE`**.
- **관계 유형마다** 같은 비율(20%, 40%)을 지운다. 수가 적은 유형이 우연히 남지 않게 하기 위해서다. 지울 개수는 반올림하므로 `REPLACES`(1개)는 지워지지 않는다.
- `TRACKED_BY`는 지우지 않는다. KEP 번호가 곧 이슈 번호라 원문 링크가 아니다. `HAS_STATE`는 게이트 문서 안의 관계라 지우지 않는다.
- 전체 주 분석과 함께 F, R, K, T를 따로 보고한다.

## 4. 새 질문 틀

| 유형 | 틀 |
|---|---|
| F | The enhancement tracking issue for "{title}" records one code change for its {stage} stage. In which minor Kubernetes release did that change ship, and what did the release notes say about it? |
| R | A Kubernetes release note says: "{note}" Which enhancement proposal is this change part of, and which release was planned for the {stage} stage of that proposal? |
| K | Which release was planned for the {stage} stage of the one proposal that "{title}" {relation}? |
| T | Which release was planned for the {stage} stage of "{title}", and according to the documentation, what was its default setting in that release? |
| S | Which release was planned for the {stage} stage of "{title}"? |

`{relation}`은 `see-also` → "names as related", `replaces` → "says it replaces", `superseded-by` → "says it was superseded by"로 바꾼다.

- **남는 경로 정보:** F는 "추적 이슈"를 남긴다. 빼면 한 단계에 여러 변경이 있을 수 있어 답이 하나가 아니다. K의 관계 문구도 대상을 하나로 정하는 데 필요하다.
- **용어 추출에 주는 영향:** 모든 후보에서 뽑히는 `terms`가 기존 틀과 같다. 틀 자체에서 뽑히는 용어는 0개다. 따라서 C2와 C2J의 필터 입력은 틀 교체로 달라지지 않는다. 순위는 C1을 따르므로 질문 문장의 영향은 받는다.

## 5. 고정 순서

1. 이 문서를 승인하면 `data/manifests/e3_supplement_1.sha256`으로 고정한다.
2. 코드를 2~4절과 6절에 맞춰 고치고 지어낸 자료로 시험한다. `src/`는 고치지 않는다.
3. `experiments/e3/`의 `.py` 파일과 `templates.json`의 해시를 `e3_code.sha256`, `e3_templates.sha256`에 적는다. 생성·검색·채점은 이 해시가 맞을 때만 실행한다.
4. 문항을 만들고 자동 검사를 거쳐 `e3_questions.sha256`으로 고정한다. 그다음은 설계 8절의 5단계다.

고정한 코드에서 결함을 찾으면 멈추고, 무엇을 왜 바꿨는지 문서로 남긴 뒤 다시 고정한다. 검색 결과를 본 뒤에는 문항, 설정, 판정 규칙을 바꾸지 않는다.

자동 검사에 걸리는 문항이 있으면 **생성 전체를 멈춘다.** 설계 4.2의 "버린다"를 이렇게 바꾼다. 후보는 고르기 전에 조건으로 거르므로, 검사에 걸리면 코드의 결함이다.

## 6. 보고에 더하는 표시

문항을 고정한 뒤 붙이며, 문항을 빼거나 판정을 바꾸는 데 쓰지 않는다.

| 표시 | 뜻 |
|---|---|
| C2J가 근거를 남겼는지 | C2J의 후보에 필수 근거가 모두 있는가. C5 − C2J는 이 묶음의 수치도 함께 적는다 |
| 게이트 문서와 다름 | kep.yaml의 단계 버전이 문서의 같은 단계 시작 버전과 다르거나, 문서에 그 단계가 없음 |
| 구현 전 | 정답 값을 가져온 KEP(F는 질문의 KEP)의 상태가 `implemented`가 아님 |

부트스트랩은 95% 백분위 구간이며 시드는 20261223이다(설계에 적지 않았던 값).

## 7. 더하는 한계

- 용어 추출 규칙은 E1의 M6·M10을 본 뒤 고친 것이다(정오표 E-07).
- 코퍼스에는 E1 문항 주변에서 고른 KEP 12개(댓글 포함), PR 15개, CHANGELOG 6개가 들어 있다. 이 KEP들은 문서 양이 다른 KEP보다 많다.
- 문항과 그래프 관계는 같은 필드에서 나온다. 링크 끊기와 C2J 비교로 줄일 뿐 없애지 못한다.
- R의 노트 문장에는 용어가 없거나 다른 기능의 이름이 든 것이 있다. 이때 C2J는 링크를 제대로 쓰지 못한다(후보 349개 중 정답 KEP의 이름과 맞는 것은 276개).
- 문항 점검(D2)의 코드는 아직 없고, reranker(D3)는 실행에 연결하지 않았다. 둘 다 실행 전에 따로 승인받는다. D3는 참고 결과이므로 승인이 없으면 뺀다.
