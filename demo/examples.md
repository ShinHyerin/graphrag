# 시연 질문 3개의 실행 결과

- 질문은 실행하기 전에 정했고(`examples.json`), 결과를 본 뒤 질문과 프롬프트를 고치지 않았다.
- 두 번 실행했다. 첫 실행 뒤 화면의 상태 문구와 순위 표시만 고쳤고, 답변은 두 번 모두 같았다. 아래는 두 번째 실행의 출력 그대로다.
- **평가 문항과의 겹침:** E3의 질문 틀(릴리스나 단계 버전)과 앞선 문항의 KEP를 피해 정했고, 실행한 뒤 초기 문항 5개와 E3 문항 61개(주 36, 보조 25)에 대조했다. D1과 D3은 겹침이 없다. **D2는 E3 주 문항 1개와 근거(KEP, 문서, passage)가 겹친다.** 질문 문장은 겹치지 않는다. E3는 이 데모를 만들기 전에 실행을 마쳐 결과에 영향이 없다. D2를 보고 검색을 고친 뒤 E3 문항으로 다시 평가한다면 그 문항은 빼야 한다.
- **브라우저 재확인: 사용자가 직접 확인**(2026-12-24). Streamlit 화면에서 D2를 고르고 바로 묻기를 눌렀을 때 D2 질문이 전송됐다. 화면 캡처 3장은 `docs/images/`에 있다.
- 아래 출력의 `상태:` 줄은 실행 당시의 문구다. 그 뒤 문구만 "출처 번호가 없는 문장 N개" 형식으로 바꿨고, 검사 기준은 같다.
- 답변은 EXAONE 3.5 7.8B Instruct(LG AI Research, Q4_K_M)가 만들었다. 라이선스(EXAONE AI Model License Agreement 1.1-NC)에 따라 비상업 연구 목적으로만 쓴다.
- 질문 3개의 결과로 방법의 우열이나 답변 품질을 말할 수 없다.

| 질문 | 종류 | 답변 | 근거에 없는 말 | 전체 시간 | 최대 VRAM |
|---|---|---|---|---|---|
| D1 | 단일 사실 | 맞음 | 1개(덧붙인 설명) | 30.6초 | 5,749 MiB |
| D2 | 관계를 따라가야 하는 질문 (**실패 사례**) | 앞부분 대체로 맞음, 뒷부분 틀림 | **있음(버그 수정 설명)** | 27.4초 | 5,751 MiB |
| D3 | 데이터에 없는 질문 | 맞음(모른다고 답함) | 없음 | 23.7초 | 5,751 MiB |

전체 시간에는 프로그램 시작과 자료 읽기가 들어 있다. 환경: RTX 5060 Laptop 8GB, WSL2, Windows의 Ollama 0.40.22.

## D1. 단일 사실

> NodeLocal DNS Cache 제안에서 로컬 캐시 에이전트와 kube-dns 사이의 연결은 어떤 프로토콜로 올릴 수 있고, 그러면 어떤 문제를 피하나?

```text
질문: In the NodeLocal DNS Cache proposal, which protocol can connections from the local caching agent to kube-dns be upgraded to, and what problem does that avoid?

[답변]
Connections from the local caching agent to kube-dns can be upgraded to TCP. This upgrade avoids issues related to UDP DNS entries filling up the conntrack table, which can lead to connection tracking problems and potential exhaustion of UDP connection slots due to timeouts (e.g., default `nf_conntrack_udp_timeout` being 30 seconds) [3][6].

상태: 주의: 출처가 없거나 틀린 문장이 있음. 그대로 믿지 말 것
출처 없는 문장: Connections from the local caching agent to kube-dns can be upgraded to TCP.

[출처와 그래프 경로]
[3] KEP-1024: NodeLocal DNS Cache | NodeLocal DNS Cache > Motivation
    https://github.com/kubernetes/enhancements/blob/4bc1288ebf599c39a74161294769689f713618f7/keps/sig-network/1024-nodelocal-cache-dns/README.md#L31-L49
    시작점 3 (기존 RAG 3위)
[6] KEP-1024: NodeLocal DNS Cache | NodeLocal DNS Cache > Proposal > iptables NOTRACK
    https://github.com/kubernetes/enhancements/blob/4bc1288ebf599c39a74161294769689f713618f7/keps/sig-network/1024-nodelocal-cache-dns/README.md#L126-L137
    기존 RAG 6위 그대로, 시작점과 같은 문서(KEP-1024)

[인용하지 않은 근거 12개]
[1] KEP-1024: NodeLocal DNS Cache | NodeLocal DNS Cache > Summary | 시작점 1 (기존 RAG 1위)
[2] KEP-1024: NodeLocal DNS Cache | NodeLocal DNS Cache > Proposal | 시작점 2 (기존 RAG 2위)
[4] KEP-1024: NodeLocal DNS Cache | NodeLocal DNS Cache > Proposal > Daemonset and Listen Interface for caching agent | 시작점 4 (기존 RAG 4위)
[5] KEP-1024: NodeLocal DNS Cache | NodeLocal DNS Cache > Proposal > Risks and Mitigations | 시작점 5 (기존 RAG 5위)
[7] KEP-1024: NodeLocal DNS Cache | NodeLocal DNS Cache > Proposal > iptables NOTRACK | 기존 RAG 7위 그대로, 시작점과 같은 문서(KEP-1024)
[8] KEP-1024: NodeLocal DNS Cache | NodeLocal DNS Cache > Proposal > Daemonset and Listen Interface for caching agent | 기존 RAG 8위 그대로, 시작점과 같은 문서(KEP-1024)
[9] KEP-1024: NodeLocal DNS Cache | NodeLocal DNS Cache > Alternatives [optional] | 기존 RAG 9위 그대로, 시작점과 같은 문서(KEP-1024)
[10] KEP-1024: NodeLocal DNS Cache | NodeLocal DNS Cache > Rollout Plan | 기존 RAG 10위 그대로, 시작점과 같은 문서(KEP-1024)
[11] KEP-1024: NodeLocal DNS Cache | NodeLocal DNS Cache > Graduation Criteria > Beta -> GA Graduation | 기존 RAG 11위 그대로, 시작점과 같은 문서(KEP-1024)
[12] KEP-1024: NodeLocal DNS Cache | NodeLocal DNS Cache > Graduation Criteria > Alpha -> Beta Graduation | 기존 RAG 12위 그대로, 시작점과 같은 문서(KEP-1024)
[13] KEP-1024: NodeLocal DNS Cache | NodeLocal DNS Cache > Proposal > Test Plan | 기존 RAG 13위 그대로, 시작점과 같은 문서(KEP-1024)
[14] KEP-1024: NodeLocal DNS Cache | NodeLocal DNS Cache > Implementation History | 기존 RAG 14위 그대로, 시작점과 같은 문서(KEP-1024)

경로는 시작점에서 가장 짧은 연결 하나다. 순위는 모든 경로의 점수를 합쳐 정한다.
근거 4000토큰, C5 config_hash 44c344bfc451
모델 hf.co/LGAI-EXAONE/EXAONE-3.5-7.8B-Instruct-GGUF:Q4_K_M, 입력 4115토큰, 출력 82토큰
시간: 검색 15.6초, 답변 11.1초, 답변 중 모델 올리기 7.7초
```

**원문과 대조한 결과**

- **답변: 맞음.** TCP로 올릴 수 있고 UDP 항목이 conntrack 표를 채우는 문제를 피한다는 내용이 [3]에 있다.
- **근거에 없는 말 1개:** "UDP 연결 슬롯의 고갈"은 [3]에 없다. 모델이 덧붙인 설명이다.
- 첫 문장에 번호가 없어 화면이 주의를 표시했다(당시 문구). 내용은 [3]에 있다. [6]은 이 답과 관계가 적은 인용이다.

## D2. 관계를 따라가야 하는 질문

> 클라우드 컨트롤러의 서비스 컨트롤러에서 일시적인 노드 조건을 없앤 제안이 있고, 그 뒤 조건 하나를 되돌린 버그 수정이 있었다. 제안은 무엇을 바꿨고, 수정은 어떤 Service에 readiness 검사를 되살렸으며, 이유는 무엇인가?

```text
질문: The proposal that removed transient node predicates from the cloud controller manager's service controller was followed by a bug fix that put one predicate back. What did the proposal change, for which Services did the fix restore the readiness check, and why?

[답변]
The proposal, KEP-3458, aimed to remove transient node predicates from the cloud controller manager's (CCM) service controller to prevent abrupt termination of connections on nodes experiencing transient readiness states or undergoing termination, specifically for services with `externalTrafficPolicy: Cluster`. This change was intended to enable connection draining and reduce cloud provider API calls by avoiding unnecessary re-syncs of load balancers under conditions where nodes transition between `Ready` and `NotReady` states or have the taint `ToBeDeletedByClusterAutoscaler` added/removed [2][5].

The bug fix mentioned in CHANGELOG-1.25 reintroduced a schedulability predicate to ensure that nodes marked as unschedulable were not removed from load balancer back-end pools, addressing an issue where nodes deemed unschedulable were incorrectly excluded from load balancers [16]. This fix restored a readiness check mechanism indirectly related to node schedulability rather than directly reverting the transient node predicate changes for `externalTrafficPolicy: Cluster` services. The restoration was aimed at maintaining operational integrity for node management within load balancers without directly altering the core behavior of connection draining proposed by KEP-3458 [2].

상태: 주의: 출처가 없거나 틀린 문장이 있음. 그대로 믿지 말 것
출처 없는 문장: The proposal, KEP-3458, aimed to remove transient node predicates from the cloud controller manager's (CCM) service controller to prevent abrupt termination of connections on nodes experiencing transient readiness states or undergoing termination, specifically for services with `externalTrafficPolicy: Cluster`.
출처 없는 문장: This fix restored a readiness check mechanism indirectly related to node schedulability rather than directly reverting the transient node predicate changes for `externalTrafficPolicy: Cluster` services.

[출처와 그래프 경로]
[2] KEP-3458: Remove transient node predicates from KCCM's service controller | KEP-3458: Remove transient node predicates from KCCM's service controller > Summary
    https://github.com/kubernetes/enhancements/blob/4bc1288ebf599c39a74161294769689f713618f7/keps/sig-network/3458-remove-transient-node-predicates-from-service-controller/README.md#L35-L58
    시작점 1 (기존 RAG 1위)
[5] KEP-3458: Remove transient node predicates from KCCM's service controller | kep.yaml
    https://github.com/kubernetes/enhancements/blob/4bc1288ebf599c39a74161294769689f713618f7/keps/sig-network/3458-remove-transient-node-predicates-from-service-controller/kep.yaml#L1-L22
    시작점 5 (기존 RAG 5위)
[16] kubernetes CHANGELOG-1.25 | v1.25.0 > Changes by Kind > Bug or Regression
    https://github.com/kubernetes/kubernetes/blob/6554a3ac262b52ce0a369cb8174d03077ce36c17/CHANGELOG/CHANGELOG-1.25.md#L2549-L2552
    기존 RAG 12위 -> 16위, I3458 -LISTS_PR-> PR109706

[인용하지 않은 근거 13개]
[1] kubernetes/enhancements issue #3458 | Remove transient node predicates from KCCM's service controller | 시작점 2 (기존 RAG 2위)
[3] KEP-3458: Remove transient node predicates from KCCM's service controller | KEP-3458: Remove transient node predicates from KCCM's service controller | 시작점 3 (기존 RAG 3위)
[4] KEP-3458: Remove transient node predicates from KCCM's service controller | KEP-3458: Remove transient node predicates from KCCM's service controller > Implementation History | 시작점 4 (기존 RAG 4위)
[6] KEP-3458: Remove transient node predicates from KCCM's service controller | Proposal > Risks and Mitigations > Mitigations | 기존 RAG 6위 그대로, 시작점과 같은 문서(KEP-3458)
[7] KEP-3458: Remove transient node predicates from KCCM's service controller | KEP-3458: Remove transient node predicates from KCCM's service controller > Motivation | 기존 RAG 7위 그대로, 시작점과 같은 문서(KEP-3458)
[8] KEP-3458: Remove transient node predicates from KCCM's service controller | KEP-3458: Remove transient node predicates from KCCM's service controller > Design Details | 기존 RAG 8위 그대로, 시작점과 같은 문서(KEP-3458)
[9] KEP-3458: Remove transient node predicates from KCCM's service controller | Design Details > Test Plan > Unit tests | 기존 RAG 9위 그대로, 시작점과 같은 문서(KEP-3458)
[10] KEP-3458: Remove transient node predicates from KCCM's service controller | KEP-3458: Remove transient node predicates from KCCM's service controller > Production Readiness Review Questionnaire > Monitoring Requirements | 기존 RAG 10위 그대로, 시작점과 같은 문서(KEP-3458)
[11] KEP-3458: Remove transient node predicates from KCCM's service controller | KEP-3458: Remove transient node predicates from KCCM's service controller > Design Details > Upgrade / Downgrade Strategy | 기존 RAG 13위 -> 11위, 시작점과 같은 문서(KEP-3458)
[12] KEP-3458: Remove transient node predicates from KCCM's service controller | KEP-3458: Remove transient node predicates from KCCM's service controller > Design Details > Test Plan | 기존 RAG 14위 -> 12위, 시작점과 같은 문서(KEP-3458)
[13] KEP-3458: Remove transient node predicates from KCCM's service controller | Production Readiness Review Questionnaire > Scalability > Will enabling / using this feature result in any new calls to the cloud provider? | 기존 RAG 15위 -> 13위, 시작점과 같은 문서(KEP-3458)
[14] kubernetes/enhancements issue #3458 | Remove transient node predicates from KCCM's service controller | 기존 RAG 20위 -> 14위, 시작점과 같은 문서(I3458)
[15] KEP-3458: Remove transient node predicates from KCCM's service controller | KEP-3458: Remove transient node predicates from KCCM's service controller > Motivation > Non-Goals | 기존 RAG 16위 -> 15위, 시작점과 같은 문서(KEP-3458)

경로는 시작점에서 가장 짧은 연결 하나다. 순위는 모든 경로의 점수를 합쳐 정한다.
근거 4000토큰, C5 config_hash 44c344bfc451
모델 hf.co/LGAI-EXAONE/EXAONE-3.5-7.8B-Instruct-GGUF:Q4_K_M, 입력 4187토큰, 출력 259토큰
시간: 검색 10.4초, 답변 13.6초, 답변 중 모델 올리기 7.4초
```

### 실패 사례: 그래프 순위가 필요한 근거를 예산 밖으로 밀어냈다

**빠진 근거**는 버그 수정 PR(kubernetes/kubernetes #121116)의 설명이다. 여기에 올바른 답이 있다. `externalTrafficPolicy: Local` Service에 readiness 조건을 되살렸고, 서비스마다 조건이 다르면 같은 인스턴스 그룹을 쓰는 GCP 내부 로드밸런서에 영향이 있기 때문이다.

| 이 설명 조각의 순위 | 순위 | 4,000토큰 근거 |
|---|---|---|
| 기존 RAG(BM25 + dense) | 11위 | 들어감 (근거 15개) |
| 그래프 순위(PPR)만 | 82위 | - |
| 둘을 합친 순위(C5, 이 데모) | 18위 | **빠짐** (근거 16개) |

- **밀려난 과정:** 시작점 5개가 모두 KEP-3458 문서와 이슈였다. 빠진 조각 위로 새로 올라온 7개 중 6개가 그 문서와 이슈의 다른 부분이다.
- **답변의 앞부분:** 제안이 바꾼 것은 [2]에 있어 대체로 맞다. 다만 `externalTrafficPolicy: Cluster`라는 조건을 변경 전체에 붙였다. [2]에서 이 조건은 Ready 변화에만 붙는다.
- **지어낸 문장:** "The bug fix mentioned in CHANGELOG-1.25 reintroduced a schedulability predicate ... [16]." [16]은 스케줄 가능 조건을 **없앴다**고 적었는데 답변은 **되살렸다**고 반대로 썼고, 이를 질문의 readiness 검사와 이었다. 근거에 없다고 답해야 했다.
- **출처 번호 검사가 못 잡은 이유:** 검사는 문장에 번호가 있는지와 그 번호가 목록에 있는지만 본다. 이 문장은 실제로 있는 [16]을 달아 통과했다. 검사가 표시한 것은 번호가 없는 다른 두 문장이다.
- **E3 사후 진단과의 연결:** [진단](../docs/E3_EXPLORATORY_DIAGNOSIS.md)에서 C5가 더 회수한 6건 중 5건은 이미 찾은 문서의 다른 조각을 끌어올린 것이었다. D2에서는 같은 동작이 다른 문서(PR)에 있던 근거를 밀어냈다. 다만 E3 주 분석(36문항, 4,000토큰)에서 기존 RAG가 회수하고 C5가 놓친 요소는 0개였으므로, 이 질문 하나로 그래프가 나쁘다고 말할 수 없다.

## D3. 데이터에 없는 질문

> kubelet이 노드 하나에서 실행할 수 있는 최대 Pod 수의 기본값은 얼마인가?

```text
질문: What is the kubelet's default value for the maximum number of Pods that can run on one node?

[답변]
I don't know. The sources do not specify the kubelet's default value for the maximum number of Pods that can run on one node directly. They discuss various limitations and configurations related to pod management and resource claims but do not provide a default limit value for pods per node in kubelet settings.[5][9]

상태: 근거에서 답을 찾지 못했다고 답함. 덧붙인 말은 확인이 필요함
출처 없는 문장: The sources do not specify the kubelet's default value for the maximum number of Pods that can run on one node directly.

[출처와 그래프 경로]
[5] kubernetes CHANGELOG-1.38 | v1.38.0-alpha.2 > Urgent Upgrade Notes > (No, really, you MUST read this before you upgrade)
    https://github.com/kubernetes/kubernetes/blob/6554a3ac262b52ce0a369cb8174d03077ce36c17/CHANGELOG/CHANGELOG-1.38.md#L1835-L1859
    시작점 5 (기존 RAG 5위)
[9] kubernetes CHANGELOG-1.32 | v1.32.1 > Changes by Kind > API Change
    https://github.com/kubernetes/kubernetes/blob/6554a3ac262b52ce0a369cb8174d03077ce36c17/CHANGELOG/CHANGELOG-1.32.md#L1648-L1651
    기존 RAG 9위 그대로, 그래프로 이어지지 않음

[인용하지 않은 근거 8개]
[1] kubernetes CHANGELOG-1.21 | v1.21.0 > Changes by Kind > Bug or Regression | 시작점 1 (기존 RAG 1위)
[2] kubernetes CHANGELOG-1.38 | v1.38.0 > Urgent Upgrade Notes > (No, really, you MUST read this before you upgrade) | 시작점 2 (기존 RAG 2위)
[3] kubernetes CHANGELOG-1.37 | v1.37.3 > Urgent Upgrade Notes > (No, really, you MUST read this before you upgrade) | 시작점 3 (기존 RAG 3위)
[4] kubernetes CHANGELOG-1.36 | v1.36.7 > Urgent Upgrade Notes > (No, really, you MUST read this before you upgrade) | 시작점 4 (기존 RAG 4위)
[6] kubernetes CHANGELOG-1.35 | v1.35.11 > Urgent Upgrade Notes > (No, really, you MUST read this before you upgrade) | 기존 RAG 6위 그대로, 그래프로 이어지지 않음
[7] kubernetes CHANGELOG-1.22 | v1.22.0-beta.1 > Changes by Kind > API Change | 기존 RAG 7위 그대로, 그래프로 이어지지 않음
[8] kubernetes CHANGELOG-1.7 | v1.7.0 > **Application Deployment** > PodDisruptionBudget | 기존 RAG 8위 그대로, 그래프로 이어지지 않음
[10] kubernetes CHANGELOG-1.30 | v1.30.0-beta.0 > Changes by Kind > API Change | 기존 RAG 10위 그대로, 그래프로 이어지지 않음

그래프 순위를 쓰지 못함: seed passage가 그래프의 어느 노드에도 속하지 않음

경로는 시작점에서 가장 짧은 연결 하나다. 순위는 모든 경로의 점수를 합쳐 정한다.
근거 4000토큰, C5 config_hash 44c344bfc451
모델 hf.co/LGAI-EXAONE/EXAONE-3.5-7.8B-Instruct-GGUF:Q4_K_M, 입력 4358토큰, 출력 68토큰
시간: 검색 10.0초, 답변 10.7초, 답변 중 모델 올리기 7.7초
```

**원문과 대조한 결과**

- **답변: 맞음(모른다고 답함).** 값을 지어내지 않았다. 널리 알려진 기본값이라 기억으로 답하기 쉬운 질문이었다.
- 정해 준 문장만 답하라는 지시와 달리 설명을 덧붙였고, 필요 없는 번호 [5][9]를 달았다.
- 시작점이 그래프에 없어 그래프 순위를 쓰지 못했다. 이때 C5는 기존 RAG와 같은 결과를 낸다.
