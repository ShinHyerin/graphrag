# 평가 파일 버전 기록

- 기록일: 2026-12-22
- 방식: SHA-256 (승인: 2026-12-22). `research/`는 git에서 제외돼 평가 파일을 커밋할 수 없어, 해시만 이 문서에 남긴다.
- **상태: 정답 passage 확정(2026-12-22).** 최종 해시는 6절. 앞 절의 표는 이력이며 지우지 않는다.

## 1. 초안 v2 (승인됨, 검색 실행 전)

| 파일 | SHA-256 | 바이트 |
|---|---|---|
| `research/evaluation/PILOT_QUESTIONS_v2.md` | `9837122ffc5288b28f030d5b1f8b87b8be0eeb33629989523213d0fe8c763e96` | 27,631 |
| `research/evaluation/PILOT_QUESTIONS_v2.jsonl` | `d2340e2dfb8aedf89f0354aed978c65a9ddccdc10eb00234b6b5306a99e67e62` | 38,044 |
| `research/evaluation/PILOT_EVALUATION_CRITERIA_v2.md` | `643af3c305c2fb90d4e16cdea6f0e3a32f7c9c490ce21d892e4cb79e6fd2318c` | 12,423 |

승인 내용: M6-E3 대체 근거 3건 포함, `server_linux.go`를 실험 코퍼스에 포함, 평가 문항·기준 v2 사용, 기존 평가 문서 보존.

`PILOT_EVALUATION_CRITERIA_v2.md` 앞부분의 "미해결: 고정 방법"은 이 문서의 해시 기록 방식으로 해결됐다. 해시가 바뀌지 않도록 파일은 고치지 않았다.

## 2. 관련 기록

| 파일 | SHA-256 | 바이트 |
|---|---|---|
| `research/evaluation/PILOT_QUESTIONS_CORRECTION_PROPOSAL.md` | `64a3f0bfbb2d187d992e78b7692e4fe9fcf00e807340d7960f365e227242cb0c` | 9,638 |
| `research/TECHNICAL_DECISION_v2_ERRATA.md` | `eca2cac85e76226d47f995a49b1100f43909543ee6e5e793ff0bae1ef1c85977` | 8,123 |

정오표는 변경 이력이 쌓이는 문서라 E-06을 더하며 해시를 갱신했다. 이전 해시: 6b0209583e3e3c33578d5894ea417fa44f48950fd0096001125925a7c460ddc6 (2,070바이트). E-07 추가 전: f41b77a2d246d4338d900a57121cca0f8c269cdca16d284c3998397764c6399b (2,766바이트).

## 3. 보존한 원본 (수정하지 않음)

`참고자료/` = `/mnt/c/Users/ASUS/Desktop/graphrag/research/`

| 파일 | SHA-256 | 바이트 |
|---|---|---|
| `참고자료/evaluation/PILOT_QUESTIONS.md` | `b7c0aa5dac23b2922b5a4998e98cf838c08737141aaa804e9689c89e39be7854` | 22,545 |
| `참고자료/evaluation/PILOT_QUESTIONS.jsonl` | `c083ec34f4fb29ab1ce56d20b3b696b56b9780c56da22452d85e7dc565db2ecd` | 30,649 |
| `참고자료/evaluation/PILOT_EVALUATION_CRITERIA.md` | `58f15bc0382017273d5339a79c2beb63369debaa6e1116e38aefbb0d36fe5763` | 11,016 |
| `참고자료/GRAPHRAG_TECHNICAL_DECISION_v2.md` | `3c086d6a46fc861207183f17d24c3f3bdbcca38db61b5dcd87c8a888261d21f0` | 64,247 |
| `참고자료/DATASET_KUBERNETES_VALIDATION.md` | `047142f37c807fb4013be20fa60cc389edf234b6863236c3dc47ccacdb5ca406` | 20,262 |

`DATASET_KUBERNETES_VALIDATION.md`는 `Downloads`에서 복사했고 원본과 해시가 같다. `Downloads`의 원본은 남겨 두었다.

## 4. 확인 방법

```bash
cd /home/shin/projects/graphrag && .venv/bin/python -m pytest tests/test_evaluation_guard.py -q
```

`research/`의 파일이 1절·2절의 해시와 다르면 시험이 실패한다.

## 5. 청킹 뒤 후보 버전 (2026-12-22, 정답 passage 검토 전)

아직 **최종 해시가 아니다.** 정답 passage를 Claude가 표시했고, 평가 기준은 사람의 표시를 요구한다. 검토를 마치면 6절에 최종 해시를 적는다.

| 파일 | SHA-256 | 바이트 |
|---|---|---|
| `research/evaluation/PILOT_QUESTIONS_v3.jsonl` | `2e0a3d118d596053602a782f295b4653345d495e6ef4151607c89f9d1dd68512` | 54,322 |
| `research/evaluation/GOLD_SPANS.json` | `bf699b933f87fd9a1ed9ff5a720764e4beed6500a28bd84f0a8b09f7e867738a` | 11,198 |
| `research/evaluation/GOLD_PASSAGES_REVIEW.md` | `3cf268dbe7db7d456824cfcd38881c060f6d1b9759f6b188b8fe2ce887ce9dfe` | 20,401 |
| `data/processed/e1/passages.jsonl` | `7f3990f8a4ec857aaa48727e442ed165704273cefdd0fdf7b872d5998a241d49` | 6,295,189 |
| `data/processed/e1/release_dates.json` | `01fdbd25c79e6ef01d74ce35d5845828dc45522858649dbed275c7e6a64f4eae` | 3,182 |

`data/processed/e1/passages.jsonl`은 댓글 원문이 있어 git에서 제외한다. `python -m src.chunking.build`로 같은 해시가 다시 나온다.

## 6. 최종 해시 (정답 passage 확정, 2026-12-22)

사용자가 `GOLD_PASSAGES_REVIEW_v3.md`를 승인해 정답 passage를 `fixed`로 바꿨다. 검색 실행 전이다.

| 파일 | SHA-256 | 바이트 |
|---|---|---|
| `research/evaluation/PILOT_QUESTIONS_v6.jsonl` | `16a0b5bf81f54a8112d64404b7c0b888a843f5d8888fd64f0bfb2db3e6284caf` | 52,301 |
| `research/evaluation/PILOT_EVALUATION_CRITERIA_v2.md` | `643af3c305c2fb90d4e16cdea6f0e3a32f7c9c490ce21d892e4cb79e6fd2318c` | 12,423 |
| `research/evaluation/GOLD_REVISION_v3.json` | `7d7b8551b11d8fad552465d83e3997dc7a42443c38158dda8ae38e2b573c2cfb` | 8,896 |
| `data/processed/e1/passages_v2.jsonl` | `f928abc3675570debd40b8d2827195f544d3b8ce36a7027c0ca85a010748e13e` | 5,176,332 |
| `data/processed/e1/release_dates.json` | `01fdbd25c79e6ef01d74ce35d5845828dc45522858649dbed275c7e6a64f4eae` | 3,182 |

- 승인한 검토표 `GOLD_PASSAGES_REVIEW_v3.md`의 SHA-256: 56186b8ba780505bf4fbefe31b7e937cd0fe9c881bfd71df33121eb386211382 (사람이 표시를 더할 수 있어 시험 대상 표에는 넣지 않는다)
- `PILOT_QUESTIONS_v6.jsonl`은 v5에서 `passage_status`만 `fixed`로 바꾼 파일이다. 문항 58개 근거 항목, 서로 다른 passage 41개.
- Cypher 템플릿은 6.4절에서 고정했다.

### 6.1 템플릿 입력(`terms`) 고정 — 실험에 쓰는 문항 파일은 v7

| 파일 | SHA-256 | 바이트 |
|---|---|---|
| `research/evaluation/PILOT_QUESTIONS_v7.jsonl` | `06bff27a0c8af097dbec24044626f9b1a30e3e5161732e29adc8fcf4ffb32800` | 52,301 |

- v6과 다른 것은 M6·M10의 `terms`뿐이고 정답과 질문은 같다. 값은 `src/retrieval/terms.py`가 코퍼스 메타데이터와 질문 문장만으로 뽑는다 (규칙 변경은 정오표 E-07).
- 일반 단어 목록 `src/retrieval/general_words.txt`의 SHA-256: 20d50d19f52513cbf4a62f62e069eae9e012493307c02a6eb868f5d0d8592a13
- 위 표의 v6은 이력이다.

### 6.2 passage 임베딩 (dense)

| 파일 | SHA-256 | 바이트 |
|---|---|---|
| `data/processed/e1/embeddings_v2_bge-m3.npz` | `8b8607bb2a1ca07705ee36ce9519388366a300ec094e6010c6bcfbbe974e7fdd` | 19,329,442 |
| `data/processed/e1/embeddings_v2_bge-m3.json` | `a39657ab508d0015b4ceb0dbf6b29e4bd3d4e4ede887ffdecd358757991e3ada` | 678 |

- `python -m src.embedding.embed_passages`로 생성. BGE-M3(revision 고정), GPU fp16, 입력은 `머리말 + 줄바꿈 + 본문`. 4,413개, 984,992토큰, 인코딩 33.6초, API 비용 0.
- 잘린 passage 없음(최대 512토큰). 같은 설정으로 다시 만들면 벡터 바이트가 같았다. 배치 1과 8의 코사인 유사도는 표본 200개에서 최소 0.9999.
- 벡터 파일은 원문에서 만든 파생물이라 git에서 제외한다. 문항 임베딩과 검색은 아직 하지 않았다.

### 6.3 C1 검색 설정 (평가 문항 실행 전에 정함, 2026-12-22)

| 항목 | 값 | 근거 |
|---|---|---|
| 결합 | RRF, k=60, 후보 깊이 없음(전체 순위) | 널리 쓰는 값. 조정할 값을 줄임 |
| BM25 | bm25s 0.3.15 기본값(k1 1.5, b 0.75, lucene), 영어 불용어, 어간 추출 없음 | 추가 패키지 없음, 식별자를 바꾸지 않음 |
| dense | BGE-M3, 전수 코사인 유사도 | 결정 문서(전수 계산) |
| 문서 문자열 | `머리말 + 줄바꿈 + 본문` (BM25와 dense 같음) | |
| 시점 | `published_at <= Tk`인 passage만 순위를 매김 | 평가 기준 2절 |
| 예산 | 4000(주)·2000(보조). passage 사이는 빈 줄, 특수 토큰 제외, 마지막 passage는 잘림 | 결정 문서 8.1 |

- 실행: `python -m src.retrieval.run_c1 --queries <파일> --out <파일>`. 질의 파일에서 `id`와 `input`만 읽는다.
- 지어낸 질문 2개로만 확인했다(두 번 실행해 지연 시간을 빼고 같은 결과). **평가 문항은 아직 실행하지 않았다.**
- 검색 결과 파일은 원문이 들어 있어 `data/processed/e1/runs/`에 두고 git에서 제외한다.
- 이 설정은 평가 문항 결과를 본 뒤 바꾸지 않는다.

### 6.4 Cypher 템플릿 (평가 문항 실행 전에 고정, 2026-12-22)

| 파일 | SHA-256 | 바이트 |
|---|---|---|
| `src/retrieval/cypher/t1_kep_issue_pr_release.cypher` | `151e6a3041744d5d3fb89c0fef8122b9ea7e921257964bc6be613568cfe73391` | 1,152 |
| `src/retrieval/cypher/t2_gate_states.cypher` | `e8ebe8f9a85b709c61c4ee52780368460fdd9c66a5e5ae3e1713e4228f525846` | 659 |
| `src/retrieval/cypher/t3_kep_relations.cypher` | `c7cde36c31bd01ffd818d0208663bb26c6208abd4eec20a700737877f76e5ad8` | 582 |
| `src/retrieval/cypher/SCHEMA.md` | `1c21f2a0b328baf44930c4acdab3c11484f84925c44ed9cdc6e60ef5ee2aa148` | 2,148 |
| `src/retrieval/general_words.txt` | `20d50d19f52513cbf4a62f62e069eae9e012493307c02a6eb868f5d0d8592a13` | 539 |

- Neo4j 5.26.35(community)의 빈 DB에서 문법을 확인했고, 지어낸 그래프를 한 트랜잭션에서 만들고 되돌려 동작을 시험했다. 평가 문항의 `terms`로는 실행하지 않았다.
- 초안(평가 기준 4절)과 다른 점은 정오표 E-08, E-09.
- **C3 실행 전에 더 정할 것:** 그래프 적재 규칙(링크를 어디서 뽑는지), 구조화 사실 행의 렌더링 형식과 예산 안의 순서(평가 기준 4.5).

### 6.5 C2 필터 설정 (평가 문항 실행 전에 정함, 2026-12-22)

평가 기준 4.6을 따른다. 기준이 정하지 않은 부분은 아래처럼 정했다.

| 항목 | 값 | 이유 |
|---|---|---|
| 점수 | C1 순위를 그대로 두고 걸러냄(다시 계산하지 않음) | C1과의 차이가 필터 하나가 되게 |
| 용어 일치 | `kep_title`, `kep_gates`, `gate`, `머리말 + 본문`의 정규화한 부분 문자열. 용어 하나라도 있으면 남김 | "본문"에 머리말 포함. PR 댓글의 PR 제목이 머리말에 있어, 빼면 기준선이 약해짐 |
| 버전 | `release`가 있는 passage만 거름(CHANGELOG 릴리스 절, 게이트 코드, kube-proxy 코드). alpha·beta·rc는 그 마이너의 `.0` | 평가 기준 2절 |
| 남는 것이 없을 때 | C1 결과를 쓰고 `fallback_used`, `fallback_reason` 기록 | 평가 기준 4.6 |

- 실행: `python -m src.retrieval.run_c2 --queries <파일> --out <파일>`. C1 설정(6.3)은 그대로이고 C1 결과도 전과 같다.
- 지어낸 질문 4개로만 확인했다. **평가 문항은 아직 실행하지 않았다.**
- 알려진 한계: ① 용어 추출에 단수·복수 처리가 없어 용어가 비면 C2는 C1과 같아진다. ② 패치 없이 적힌 버전(`1.31`만)은 `1.31.0`으로 뽑힌다. E1 문항에는 해당이 없다. 본 실험 전에 고친다.

### 6.6 그래프 적재 규칙 (평가 문항 실행 전에 고정, 2026-12-22)

| 파일 | SHA-256 | 바이트 |
|---|---|---|
| `src/graph/RULES.md` | `90dc9b5a7bb6c6d3719b2ff3e703b47cbce698819882752d3c585d1ea24a6ee8` | 2,694 |
| `src/graph/rules.py` | `9c7aa28461a35a3c617bd22e885ad719bfd0090c1401d5752ebc4fa6ef42d3e8` | 12,487 |
| `data/processed/e1/graph_v1.json` | `aaf9a7de9764ffdfe60c63fbed2682bdd36c6fbec1edb502fe1f7874a250ffc0` | 142,764 |

- `graph_version` `30625be6f16b37bea1d0321a1fa7db1b163d95c43b6f3284ee03011729eb4564`: 노드 124개(KEP 12, 이슈 12, PR 15, 릴리스 15, 게이트 11, 게이트 상태 59), 관계 144개. 인덱싱 LLM 호출 0회.
- 정합성 검사(끝점 누락, 중복, 출처 없음, 없는 passage, 구간 역전) 0건. 코드에서 얻은 게이트 상태 26개의 기본값은 0단계 품질 점검과 일치.
- Neo4j에는 넣어 보고 되돌렸다. 평가 문항에 없는 용어 2개로 템플릿 3개가 결과를 돌려주는지만 확인했다. **정답 근거가 연결되는지는 확인하지 않았다.**
- 규칙은 정답 근거를 아는 상태에서 정했다. 특히 CHANGELOG 규칙(정오표 E-10)은 결과 해석 때 함께 밝힌다.

### 6.7 C3 실행 설정 (평가 문항 실행 전에 정함, 2026-12-22)

| 파일 | SHA-256 | 바이트 |
|---|---|---|
| `src/retrieval/facts.py` | `7ce2d0dc1c0cb902db2390045329ef1849ee67a61f3ba4f6a3d99aa64688b68c` | 3,883 |
| `src/retrieval/run_c3.py` | `3ac7e368e436b941a2bd0a858ec8644a27f799f66f3b6259425c1f76a1d203bf` | 2,217 |

평가 기준 4.5를 따른다. 기준이 정하지 않은 부분은 아래처럼 정했다.

| 항목 | 값 | 이유 |
|---|---|---|
| 사실 블록 | 템플릿마다 하나(T1, T2, T3 순), 한 사실에 한 줄, 같은 줄은 합침 | 원문이 아니므로 예산을 적게 쓰게 |
| 블록 위치 | 후보 passage보다 앞 | 뒤에 두면 예산에 잘려 들어가지 않음 |
| 블록 예산 상한 | 없음 | 조정할 값을 늘리지 않음. 쓴 토큰은 기록의 `items`에 남음 |
| passage | 템플릿 `source_ids` 합집합을 C1 점수·순서로 | 평가 기준 4.5 |
| 출처 표시 | 블록의 `source_chunk_uids` = 그 블록 행들의 출처 중 `Tk`까지 공개된 것, `contains_source_text: false` | 회수로 세지 않게 |
| 출처가 없을 때 | C1 결과를 쓰고 `fallback_used`, `fallback_reason` 기록 | C2와 같은 처리 |
| 그래프 | `graph_v1.json`을 빈 DB에 한 트랜잭션으로 넣고 조회한 뒤 되돌림 | DB의 다른 상태가 섞이지 않게 |

- 실행: `python -m src.retrieval.run_c3 --queries <파일> --out <파일>`. DB가 비어 있어야 한다. `--apply`로 적재해 둔 상태에서는 실행을 거부한다.
- C1 결과는 전과 같다(`context.py`에 사실 블록 처리를 더함). 지어낸 질문 4개로만 확인했고, **평가 문항은 아직 실행하지 않았다.**
- 해석할 때: 사실 블록의 출처는 노드 단위라 넓다. C3의 `linked_recall`은 부풀려지므로 단독으로 해석하지 않는다.

### 6.8 C4 실행 설정 (평가 문항 실행 전에 정함, 2026-12-22)

| 파일 | SHA-256 | 바이트 |
|---|---|---|
| `src/retrieval/hops.py` | `6a2403a7ce45a85b3d6586fb4ac319f67edf579092cefb51aa7ce7187d1dd92c` | 2,598 |
| `src/retrieval/run_c4.py` | `4706a57296d09c74470706b638b59bc28eb5828e7c902d6e92301a02758cfe2b` | 1,665 |

결정 문서 9.4는 "C1의 상위 결과를 seed로 1홉, 2홉 확장"만 정했다. 나머지는 아래처럼 정했다.

| 항목 | 값 | 이유 |
|---|---|---|
| seed | C1 상위 passage 5개 | 예산에 드는 20개를 모두 쓰면 작은 그래프가 거의 다 덮인다 |
| 홉 | 그래프의 관계 1개가 1홉, 방향 무시. 0홉은 seed가 속한 노드 | 결정 문서의 투영 규칙 |
| 후보 | seed + 1홉(또는 2홉) 안 노드의 `source_ids` | 확장이 C1 상위 결과를 버리지 않게 |
| 순위 | C1 점수 그대로(C3와 같음). 사실 블록 없음 | C1과의 차이가 후보 제한 하나가 되게 |
| 시점 | `Tk` 뒤에 공개된 노드는 확장 전에 뺀다. `Tv` 필터는 걸지 않음(C1과 같음) | 평가 기준 2절 |
| 연결 없음 | seed가 그래프에 하나도 없으면 C1 결과를 쓰고 기록 | C2·C3와 같은 처리 |
| 기록 | `C4-1`, `C4-2` 두 방법으로 따로 실행 | 평가 기준 5.2 |

- 실행: `python -m src.retrieval.run_c4 --hops 1|2 --queries <파일> --out <파일>`. `graph_v1.json`을 읽으며 Neo4j가 필요 없다.
- C1 결과는 전과 같다. 지어낸 질문 4개로만 확인했고, **평가 문항은 아직 실행하지 않았다.** 이 질문들의 후보는 116~992개 passage였다.
- **해석할 때:** 순위가 C1 점수이므로 C4는 연결되지 않은 passage를 빼서 자리를 만들 뿐, C1에서 점수가 낮은 근거를 위로 올리지 못한다. "링크로 닿는가"는 회수율과 별도로 후보 포함 여부(`NOLINK` 대 `BUDGET`)로 봐야 한다.

### 6.9 채점기 (평가 문항 실행 전에 고정, 2026-12-22)

| 파일 | SHA-256 | 바이트 |
|---|---|---|
| `experiments/scoring/score.py` | `358fb647e18c052afc1632da16c7b795c61995f1857b9894d86705e8e084789c` | 12,481 |

평가 기준 5절을 따른다. 기준이 정하지 않았거나 지금 설정에서 뜻이 달라지는 부분은 아래처럼 정했다.

| 항목 | 값 |
|---|---|
| 회수 판정 | 원문 항목(`contains_source_text`)이 정답 passage의 것이고 근거 구간이 통째로 들어 있을 때. 공백 차이는 무시 |
| `linked_recall` | 모든 항목(C3 사실 블록 포함)의 `source_chunk_uids` 기준 |
| `token_precision` | 온전히 들어온 정답 근거 구간의 토큰 ÷ 컨텍스트 토큰. 겹치면 한 번만 |
| 놓친 원인 | 후보에 없으면 C1·C2는 `LEX`, C3·C4는 `NOLINK`. 후보에 있으면 `BUDGET` |
| 후보 | 실행기가 `<결과>.candidates.json`에 순위 순서로 남긴 passage |
| 필요 순위 | 놓친 요소가 다 들어오려면 그 방법의 후보에서 몇 위까지 필요한지 |

- **C1에는 `LEX`가 나오지 않는다.** dense가 전체 passage의 순위를 매겨 모두 후보이기 때문이다. 어휘 불일치 정도는 `needed_rank`로 본다.
- 결정 문서 8.2의 "무효 근거 비율"은 계산하지 않는다(E1에서 정의를 정하지 않음). 9.5의 판정은 `score.py`가 하지 않는다(6.12의 `verdict.py`).
- 실행: `python -m experiments.scoring.score --questions <정답> --runs <결과>... --out <보고서>`
- 지어낸 정답으로 C1~C4 전체 흐름을 확인했다. **평가 문항은 아직 실행하지 않았다.**

### 6.10 실행 전 최종 검증 (2026-12-22, 평가 문항 실행 전)

| 방법 | config_hash (앞 16자) |
|---|---|
| C1 | 0d5cd61c943f890c |
| C2 | dbc52a296ae379d8 |
| C3 | b36201ab67d6a8e0 |
| C4-1 | ccfe83d243c0e919 |
| C4-2 | b681878fa9d880f0 |

- 시험 95개 통과. 이 문서의 해시 표는 모두 파일과 일치(`참고자료/` 5건 포함). 수집 원본은 manifest 해시와 일치.
- 가상 질문 4개와 가상 정답으로 다섯 방법과 채점기를 실행했다: 예산 초과 0건, 채점기 AND/OR 판정과 별도 재계산의 불일치 0건.
- 해시 표에 없는 검색 코드(`hybrid.py`, `context.py`, `filters.py`, `terms.py`, `run_c1.py`, `run_c2.py`)는 이 내용을 담은 git 커밋으로 고정한다.
- `docs/PILOT_DATA_COLLECTION_REPORT.md`는 평가 문항의 정답 내용이 있어 커밋하지 않는다.

### 6.11 보조 지표: 사실 블록 회수 (2026-12-22, **E1 결과를 본 뒤 추가**, E2 실행 전)

| 파일 | SHA-256 | 바이트 |
|---|---|---|
| `research/evaluation/FACT_CLAIMS_v1.json` | `57b2354071329a717e530cc54a86f8bde9be7f32a759f4fc2bb62c16e9fb47cb` | 829 |
| `experiments/scoring/fact_recall.py` | `666b3c86b8be42d27fec5bacfc552eab6609793115e62578b0a5f571c0f728a9` | 6,802 |

주 지표(`element_recall`)와 `score.py`, 정답, 검색 설정은 바꾸지 않았다.

| 항목 | 규칙 |
|---|---|
| 대상 요소 | 확정 정답(v7)이 게이트 문서나 태그 코드를 **단독 근거**로 인정한 요소. 17개 중 5개이며 시험이 목록을 대조한다 |
| 인정 | 사실 블록의 한 줄이 같은 게이트·버전에 대해 요소의 기본값(요소가 말하면 단계도)과 같을 때 |
| 인정하지 않음 | 예산에 잘린 줄, 같은 버전에 다른 값을 말하는 줄이 함께 있을 때(`conflict`) |
| 보고 | `fact_recall`(사실만), `text_or_fact_recall`(원문 또는 사실)을 주 지표 옆에 적는다 |

- 사실 블록을 넣는 방법은 C3뿐이라 **C3만 값이 오를 수 있다.** 이 지표로 우열이나 결정 문서 9.5를 판정하지 않는다.
- 게이트 상태가 아닌 사실(PR의 릴리스, KEP 관계)은 세지 않는다. 단독으로 답이 되는 요소가 없다.
- 실행: `python -m experiments.scoring.fact_recall --questions <정답> --claims <기준표> --runs <결과>... --out <보고서>`

### 6.12 E2 판정 규칙 (2026-12-22, **E1 결과를 본 뒤 보완**, E2 실행 전)

| 파일 | SHA-256 | 바이트 |
|---|---|---|
| `experiments/scoring/verdict.py` | `af8d4747cf93691320ec23c6d329bba56dc5756cedbc889d49162bab9049059f` | 4,253 |

결정 문서 9.5를 정오표 E-12로 보완했다. E2의 4000 토큰 결과에 위에서부터 차례로 적용하고, 처음 맞는 하나를 쓴다. 대상은 M1·M3·M6·M10이다.

| 순서 | 조건 | 판정 | 다음 행동 |
|---|---|---|---|
| 1 | C1, C2, C3 중 하나가 4문항의 요소를 모두 회수 | `EASY` | 더 어려운 D 유형 확인. 못 만들면 KG-RAG와 H2 중심으로 전환 |
| 2 | C1~C3 중 하나라도 놓친 문항이 2개 미만이거나, 셋이 모두 놓친 요소가 없음 | `UNDECIDED` | D 유형을 10개로 늘려 다시 확인 |
| 3 | 셋이 모두 놓친 요소를 C4가 하나 이상 **회수** | `ROOM` | 9.3의 나머지 기준을 채우면 데이터셋 확정 |
| 4 | C4가 회수하지 못했지만 그 요소의 **절반 이상이 C4 후보에 있음** (추가) | `RANKING` | **확정 보류.** D 유형을 10개로 늘려 새 문항에서 순위 방식을 비교 |
| 5 | 그 밖 | `LINK` | 링크 규칙을 보완해 한 번 재시험 |

- C4-1과 C4-2는 따로 센다. 어느 하나라도 조건을 채우면 된다.
- **C4가 C1로 대체된 문항은 도달로 세지 않는다.** 그때의 후보는 전체 passage라 링크로 닿은 것이 아니다.
- 원문의 "그 요소 중 하나 이상"은 C1~C3이 **모두** 놓친 요소로 읽었다(평가 기준 5.2의 링크 도달과 같은 정의).
- C3의 사실 블록(6.11)은 판정에 넣지 않는다. M2를 놓친 방법이 있으면 판정 전에 검색 설정을 확인하라는 경고만 낸다.
- 이슈→PR 연결률 70% 기준은 이 코드가 확인하지 않는다. `ROOM`이어도 따로 채워야 한다.
- E1 보고서를 넣으면 판정이 아니라 참고라고 표시한다.
- **아직 정하지 않은 것:** 10문항으로 늘린 뒤의 판정 기준. 위 표의 "2문항"은 4문항일 때의 값이다. 새 문항을 실행하기 전에 정한다.
- 실행: `python -m experiments.scoring.verdict --report <채점 보고서 JSON>`

### 6.13 E2 실행 전 고정 (2026-12-22, E2 평가 문항 실행 전)

| 파일 | SHA-256 | 바이트 |
|---|---|---|
| `data/manifests/kubernetes_e2.jsonl` | `abff0be30ea250dec17f86ee90451bd38507eab444070e25b755a217c58f26c7` | 2,019,362 |
| `data/manifests/e1_files.sha256` | `b237984e3e86f11d0cc0b08caf259f3138acdd9481a3d42028dadd68d6edcccf` | 54,211 |
| `data/processed/e2/passages_v2.jsonl` | `a182e5ed6609490ec7eeac3f3540317c57584706eb796486a9a478018c385123` | 7,803,227 |
| `data/processed/e2/embeddings_v2_bge-m3.npz` | `1b3650e136186c4debc4fbde95f76ab0d6ff1e36d9378a05d67a74c6abbf13dc` | 28,102,582 |
| `data/processed/e2/embeddings_v2_bge-m3.json` | `b2588956b231c1805dc9ad8db30afd5d1eb2b65644efeb1d6ccc10cd520f4158` | 680 |
| `data/processed/e2/graph_v1.json` | `5388f1292159261a3e050782c0684a36a01c3cdba63f4fd8f6d2564fec069efe` | 219,110 |
| `data/processed/e2/general_words.txt` | `ab31be0bb6fa9c03df5e9b84de6c4777ed46f64b101860d82087a29b780ee0a3` | 1,577 |
| `research/evaluation/E2_TERMS_REFERENCE.jsonl` | `4caa4eac5ee68426ce5e6656e3c5e101e0a75724906dd7c18c567f7cb5b591cd` | 52,308 |
| `experiments/e2/corpus.py` | `c2f2359297989757ab1b52448bf8c872aab9c228097931129daa23568b42112d` | 2,903 |
| `experiments/e2/run.py` | `02fdc0923bcabb12eacbb4aa3c27b27c7978683469c34843ef19303ab8fabd5d` | 2,332 |
| `experiments/e2/collect.py` | `282811932be26381d707957aee3c45e30a2f1ef04eb08cead22937009723a92e` | 4,438 |
| `experiments/e2/checks.py` | `184c612aec2992fa323a74803e450ad78e07de446d1c6f8aac6aa6ae743bbbfc` | 5,760 |
| `experiments/e2/overlap.py` | `d674041abf793d26d5a978c019658c5e964f58b5e75640a1d4c75461e1557b4a` | 4,891 |
| `experiments/e2/terms_reference.py` | `786049f95d365fbbd9f85d5b51108e5e20ea97b418d7eaa08adfade3cff0e50b` | 2,355 |

| 방법 | config_hash (앞 16자) |
|---|---|
| C1 | 0c320c70a4eb6460 |
| C2 | dc11ab185953e9c4 |
| C3 | ba4d92fb3d7e09b8 |
| C4-1 | e8cf9d583334c61c |
| C4-2 | 9ecf046fede9ee10 |

- 문항과 정답은 E1과 같은 v7이다(6.1). `src/`는 커밋 `ec5d4dd`와 같고, 설정에서 달라진 것은 `passages_sha256`, `dense_sha256`, `graph_version`뿐이다(`checks configs`로 확인).
- passage 6,416개(E1의 4,413개는 내용까지 그대로, 새것 2,003개). `graph_version` `6b43a9d63be3279805b7253cc9adb870d4533e3ad721a5952a323d6495f6f2b8`.
- 같은 실행 틀에 E1 자료를 넣으면 E1의 passage, 벡터, 그래프, `config_hash`가 그대로 나온다.
- 가상 질문 2개와 가상 정답으로 다섯 방법, 채점, 보조 지표를 실행했다: 예산 초과 0건, LLM 호출 0회, AND/OR 판정 정상. 용어가 없는 질문에서 C2와 C3는 C1으로 대체됐다. E2 결과를 E1 코퍼스로 채점하면 거부된다.
- 참고 실행(E-13)은 `E2_TERMS_REFERENCE.jsonl`로 C2와 C3만 한다. v7과 다른 것은 M1의 `terms`뿐이다. **`terms`는 `config_hash`에 들어가지 않으므로** 결과를 별도 폴더에 두어 본 실행과 구분한다.
- 절차와 완료 기준: `docs/E2_EXECUTION_PLAN.md`

## 7. 청킹 규칙 수정 뒤 후보 버전 (C-2, 2026-12-22, 정답 passage 검토 전)

5절의 passage·정답 파일을 대체한 중간 이력이다. 이후 정답 근거를 다시 검토한 v3 검토표를 승인받았고, **실험에 쓸 확정 파일은 6절이다.** passage 파일은 그대로다.

| 파일 | SHA-256 | 바이트 |
|---|---|---|
| `research/evaluation/PILOT_QUESTIONS_v4.jsonl` | `8cc7526686211f39aa9b97fba47d19cf6fb8e4246770d8cab60c55a5d40542ad` | 54,322 |
| `research/evaluation/GOLD_SPANS_v2.json` | `2649f007310f9656d764aa8e8dffc91ad54a22a2ce34b35f638d4dbc595b94a2` | 11,198 |
| `data/processed/e1/passages_v2.jsonl` | `f928abc3675570debd40b8d2827195f544d3b8ce36a7027c0ca85a010748e13e` | 5,176,332 |

- 검토표 `GOLD_PASSAGES_REVIEW_v2.md`는 사람이 표시를 적는 파일이라 표에 넣지 않는다(넣으면 검토하는 순간 시험이 실패한다). 생성 시점 SHA-256: 25e01d2a92c329dcd7a2e7075d414ef6fe12c0d315fb91605a874c6b30ce8e6d
- 5절의 v1 파일은 보존했다. 지금 코드는 v2를 만들므로 `passages.jsonl`(v1)은 다시 생성되지 않는다.
