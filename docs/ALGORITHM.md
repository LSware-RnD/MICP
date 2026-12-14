# 알고리즘 설명

이 문서는 저장소의 코드가 구현하는 응답 모델을 알고리즘 관점에서 설명한다. 논문의 4장에 해당하며, 코드와 문서가 다르면 코드(`resolver/rules.py`, `resolver/core.py`)가 기준이다.

## 1. 풀려는 문제

녹음물과 저작물의 관계("녹음물 R은 저작물 W를 담고 있다")는 여러 기관이 따로 관리한다. Resolver가 여러 기관에 같은 질의를 보내면 기관마다 다른 목록이 돌아올 수 있다. 이때 응답을 하나로 합치는 흔한 방법은 둘 다 문제가 있다.

| 방법 | 문제 |
|---|---|
| 합집합(받은 관계를 모두 반환) | 잘못된 관계가 아무 표시 없이 반환된다. |
| 단순 목록 비교(목록이 다르면 충돌) | 어떤 기관이 관계를 **아직 등록하지 않은 것**까지 충돌로 표시한다. 출처가 늘수록 오탐이 급증한다. |

제안 모델은 판정에 쓰는 근거를 좁게 잡는다. 기관이 **말하지 않은 것(미언급)은 부정으로 보지 않고**, 기관이 명시적으로 부정했거나 자기 목록이 완전하다고 선언한 경우에만 충돌로 판정한다. 그 밖의 차이는 값을 고르거나 지우지 않고, 출처별 주장과 함께 "아직 판단할 수 없음"을 상태로 구분해 돌려준다.

## 2. 용어

| 용어 | 뜻 | 코드 |
|---|---|---|
| 질의 Q = (N, π) | 기준 자원 N(예: ISRC로 식별한 녹음물)과 조회 조건 π(예: 저작물 관계) | `resolve(world, net, subject, …)` |
| 조회처 | 질의에 응답하는 기관의 조회 서비스 | `core.Provider` |
| 레지스트리 | (식별체계, 조회 종류, 담당 범위) → 조회처 기록 | `core.Registry` |
| 긍정 주장 | 조회처가 "R은 W를 담고 있다"고 응답 | `Provider.embodies`, 응답의 `works` |
| 명시적 부정 | 조회처가 "R은 W를 담고 있지 않다"고 응답 | `Provider.not_embodies`, 응답의 `not_works` |
| 미언급 | 조회처가 W에 대해 아무 말도 하지 않음. 부정이 아니다. | (값 없음) |
| 목록 완전성 선언 | 조회처가 "R에 대한 내 저작물 목록은 이것이 전부"라고 선언. 선언 범위(대상·관계·적용 조건)와 선택적 유효기간을 가진다. | `rules.declaration()`, 응답의 `closed_list` |
| 원 주장 주체 | 관계를 처음 주장한 주체. 다른 조회처가 그 주장을 전달만 하면 출처 수에 더하지 않는다. | 응답의 `claimants` |
| Referral | 조회처가 "그 정보는 다른 조회처에 있다"고 안내하는 응답 | `Provider.work_referral`, `core.fetch_work()` |

## 3. 처리 단계

```
질의 Q ─▶ ① 조회처 선정 ─▶ ② 분산 수집 ─▶ ③ 판정(규칙 1~4) ─▶ 응답 (S, V, A, T, C, K)
            레지스트리        병렬 호출          rules.judge
            core.Registry     core.collect       rules.summary_status
```

### 3.1 수집 (`core.collect`)

1. 레지스트리에서 질의에 관련된 조회처 집합 P를 찾는다. 관계를 물어볼 조회처가 하나도 없으면 `no_route`로 끝낸다.
2. P의 조회처를 병렬로 호출한다.
3. 응답을 조회처별로 그대로 보존한다(C). 긍정 목록, 명시적 부정 목록, 완전성 선언, 원 주장 주체 정보를 합치거나 고치지 않는다.
4. 처리하지 못한 조회처는 사유와 함께 F에 기록한다.
5. (선택) 저작물 상세 조회 단계에서는 Referral을 따라간다. 방문 기록과 깊이 한도로 반드시 종료한다.

조회 처리 상태 S는 수집 단계에서만 정해진다.

| S | 조건 |
|---|---|
| `complete` | 선정한 모든 조회처와 따라간 모든 Referral을 처리했다. |
| `partial` | 하나라도 처리하지 못했다. 사유 코드는 아래와 같다. |

| 사유 코드 | 뜻 |
|---|---|
| `upstream_unavailable` | 조회처 호출 실패(일시 장애) |
| `access_denied` | 조회처가 접근을 거부 |
| `no_route` | 관련 조회처가 레지스트리에 없음 |
| `loop_detected` | Referral이 이미 방문한 조회처로 되돌아옴 |
| `limit_reached` | Referral 깊이 한도 도달 |

정상적인 빈 응답은 "처리 완료"다. 부정도 아니고 완전성 선언도 아니다. 그리고 **S = complete는 "모두 응답했다"는 뜻일 뿐, 목록이 완전하다는 뜻이 아니다.**

### 3.2 판정 (`rules.judge`, `rules.summary_status`)

입력은 수집 결과뿐이다. 판정은 순수 함수이며 수집한 주장을 바꾸지 않는다.

**규칙 1 — 판정 대상 식별.** 녹음물, 대상 저작물, 적용 조건 중 하나라도 식별하지 못하면 출처 간 판정을 하지 않는다. A = {유보}, V = ∅, T = 유보. 수집한 주장은 C에 그대로 남는다.

**규칙 2 — 관계별 상태 V.** 긍정 주장이 하나라도 있는 관계 W마다 다음 순서로 정한다.

- (a) 어떤 조회처가 W를 명시적으로 부정했다 → **충돌** (`relation_conflict`)
- (b) W가 다른 조회처의 완전성 선언 목록 밖에 있고, 그 선언의 범위가 질의와 같으며 질의 시점에 유효하다 → **충돌**
- (c) 그 밖에: W를 긍정한 원 주장 주체가 2곳 이상 → **확인** (`confirmed`), 1곳 → **단일 출처** (`single_source`)

(b)의 선언은 다음 중 하나라도 해당하면 적용하지 않고, 사유를 `ignored_closed_lists`에 남긴다.

| 사유 | 뜻 |
|---|---|
| `no_successful_relation_response` | 선언한 조회처의 관계 응답을 받지 못함 |
| `no_explicit_true_complete_declaration` | 명시적인 `complete: true`가 아님 |
| `missing_scope` / `scope_mismatch` | 선언 범위가 없거나 질의(대상·관계·적용 조건)와 다름 |
| `expired` / `not_yet_valid` | 질의 시점이 유효기간 밖 |
| `validity_unverifiable` | 유효기간이 있는데 질의 시점을 알 수 없음 |

선언한 조회처 자신의 주장을 다른 조회처가 전달한 경우는 "목록 밖 긍정"으로 세지 않는다.

**규칙 3 — 질의 단위 알림 A.** 두 원 주장 주체가 각각 긍정 목록을 냈는데 공통 관계가 하나도 없으면 **불일치** (`divergent`) 알림을 붙인다. 불일치는 "서로 다른 대상을 말하고 있을 수 있으니 검토하라"는 뜻이며 충돌이 아니다. 목록이 일부라도 겹치면 알림을 붙이지 않는다. 나머지 차이는 관계별 상태(단일 출처)에 이미 드러나기 때문이다.

**규칙 4 — 대표 상태 T.** 다음 우선순위에서 처음 성립하는 것 하나를 고른다.

```
유보(deferred) > 충돌(relation_conflict) > 불일치(divergent) > 미언급(unmentioned) > 확인(confirmed) > 단일 출처(single_source)
```

- 미언급: 반환할 관계가 없다(V = ∅).
- 확인: 반환한 관계가 **모두** 확인이다.
- T는 요약일 뿐이다. 한 질의에서 여러 상태와 알림이 함께 생기면 V와 A에 모두 반환한다. T는 S를 반영하지 않으므로 S와 함께 읽어야 한다.

### 3.3 의사코드

```
judge(C, 질의):
    if 판정 대상 미식별:                       # 규칙 1
        return V = {}, A = {유보}
    for W in 긍정된 관계:                      # 규칙 2(c)
        n = W를 긍정한 원 주장 주체 수
        V[W] = 확인 if n >= 2 else 단일 출처
    for W in 긍정된 관계 ∩ 명시적으로 부정된 관계:   # 규칙 2(a)
        V[W] = 충돌
    for 선언 D in 유효하고 범위가 질의와 같은 완전성 선언:   # 규칙 2(b)
        for W in (다른 조회처가 긍정한 관계) − (D의 목록):
            V[W] = 충돌
    for (a, b) in 원 주장 주체 쌍:              # 규칙 3
        if 목록[a], 목록[b]가 비어 있지 않고 공통 관계가 없음:
            A += {불일치}
    return V, A

summary(V, A):                                # 규칙 4
    유보 ∈ A → 유보;  충돌 ∈ V → 충돌;  불일치 ∈ A → 불일치
    V = {} → 미언급;  V가 모두 확인 → 확인;  그 밖 → 단일 출처
```

## 4. 응답 구조

| 요소 | 내용 | 값 |
|---|---|---|
| S | 조회 처리 상태 | `complete` / `partial` + 사유 코드 + 미처리 기록 F |
| V | 관계별 상태 | 저작물마다 `relation_conflict` / `confirmed` / `single_source` |
| A | 질의 단위 검토 알림 | `deferred`, `divergent` (없으면 빈 목록) |
| T | 대표 상태 | 규칙 4의 여섯 값 중 하나 |
| C | 수집한 원 주장 | 조회처별 긍정, 부정, 완전성 선언, 원 주장 주체 |
| K | 잠정 연결 | 설계상 판정 없이 전달하는 자리. 현재 구현에서는 항상 빈 목록 |

`rules.paper_view(response)`가 구현 응답을 이 구조로 바꾼다. 예시(충돌·불일치·조회 미완료가 함께 생긴 경우, 부록 C의 C.5):

```json
{"S": {"status": "partial", "reasons": ["upstream_unavailable"],
       "F": [{"provider": "P4", "item": "recording", "code": "upstream_unavailable"},
             {"provider": "P4", "item": "embodies", "code": "upstream_unavailable"}]},
 "V": {"W1": "relation_conflict", "W2": "single_source"},
 "A": ["divergent"],
 "T": "relation_conflict",
 "C": {"positive": {"P1": ["W1"], "P2": ["W2"], "P3": []}, "negative": {"P1": [], "P2": [], "P3": ["W1"]}},
 "K": []}
```

전체 메시지 6개는 [부록 C](../appendix/C_message_examples.md)에 있다.

## 5. 상태를 읽는 법

| 상태 | 뜻 | 뜻하지 않는 것 |
|---|---|---|
| 확인 | 서로 다른 원 주장 주체 2곳 이상이 같은 관계를 긍정했다. | 관계가 사실이라는 보장. 두 기관이 같은 오류를 가지면 확인으로 나온다(공동 오류). |
| 단일 출처 | 다른 출처의 긍정이 아직 없다. | 오류나 충돌 |
| 충돌 | 긍정과 양립할 수 없는 근거(명시적 부정, 유효한 완전성 선언)가 있다. | 어느 쪽이 맞는지 |
| 불일치 | 두 출처의 긍정 목록에 공통 관계가 없다. | 충돌 |
| 유보 | 판정 대상을 식별하지 못해 판정하지 않았다. | 관계가 없다는 뜻 |
| 미언급 | 반환할 관계가 없다. | 관계가 없다는 뜻 |
| partial | 처리하지 못한 조회처가 있다. | 받은 주장이 틀렸다는 뜻 |

## 6. 비교 방식과 절제 (규모 실험)

모든 방식은 한 질의에 대해 **같은 수집 응답**에 적용한다. 따라서 반환하는 관계는 같고 표시만 다르다(`experiments/run_experiments.py`의 `evaluate_query`).

| 이름 (`method`) | 정의 |
|---|---|
| `union` | 합집합. 아무 표시도 하지 않는다. |
| `simple_closed_world` | 모든 조회처 목록(빈 목록 포함)에 공통으로 있지 않은 관계를 모두 충돌로 표시 |
| `simple_nonempty` | 위와 같되 비어 있지 않은 목록끼리만 비교 |
| `negation_only` | 규칙 2(a)만 |
| `negation_declaration` | 규칙 2(a) + 2(b) |
| `full` | 제안 전체: 규칙 1~4와 조회 처리 상태 S |
| `full_minus_negation` | 제안에서 규칙 2(a) 제외 |
| `full_minus_declaration` | 제안에서 규칙 2(b) 제외 |
| `full_minus_divergence` | 제안에서 불일치 알림 제외 |
| `full_minus_partial` | 제안에서 조회 처리 상태(partial) 알림 제외 |
| `full_minus_claimant` | 원 주장 주체가 아니라 조회처 수로 확인을 판정 |

## 7. 코드 대응

| 내용 | 위치 |
|---|---|
| 조회처, 레지스트리, 모의 네트워크 | `resolver/core.py` — `Provider`, `Registry`, `Net` |
| 분산 수집, S와 F, Referral 종료 | `resolver/core.py` — `collect`, `fetch_work` |
| 규칙 1~3 | `resolver/rules.py` — `judge` |
| 완전성 선언과 유효기간 | `resolver/rules.py` — `declaration`, `_validity_reason` |
| 규칙 4 | `resolver/rules.py` — `summary_status` |
| 논문 표기(S, V, A, T, C)로 변환 | `resolver/rules.py` — `paper_view` |
| 단위 시나리오 38개 | `tests/scenarios.py`, `tests/report_unit.py`, `tests/test_rules.py` |
| 모의 기관 구성과 오류 주입 | `experiments/run_experiments.py` — `make_world` |
| 방식별 평가 | `experiments/run_experiments.py` — `evaluate_query`, `run_job` |

## 8. 구현 범위

구현하고 검증한 것은 조회처 선정, 분산 수집, 응답 판정이며 모두 한 프로세스 안의 시뮬레이션이다. 다음은 포함하지 않는다.

- 실제 기관 시스템과의 연동, 기관별 통신 규격을 맞추는 Adapter
- 잠정 연결 K의 생성과 근거 형식
- 응답 서명, 완전성 선언 주체의 인증
- 계층적 조회처 탐색
- 네트워크 지연과 기관 처리 비용의 측정(판정 비용만 측정)
