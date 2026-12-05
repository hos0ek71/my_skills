# WO-AGENT-01 B3-2 · 공통 도구 검증과 프로필 비교

| 항목 | 값 |
| --- | --- |
| 기준 main | `4032342c995a11e1d67210d404704372c32c90ba` |
| 승인 명세 | [407592f](https://github.com/hos0ek71/my_skills/blob/407592f9803559023ed1979b7cb91a9cc95ed63a/docs/tasks/workout-agent-tool-structure.md) |
| 실험 코드 | `70892a667a847ba10551a9306d5b7ed3959ef3f8` |
| 실험 경로 | 로컬 Agent v1 ASGI API, 실제 Cloudflare Workers AI Free Gemma, 합성 인증과 실행 기록 대역 |
| 1차 사전 manifest SHA-256 | `2c2b92038f3c8df5a450d740577d9d97e15f618a55bb9096af9e84c4f023fb3e` |
| 별도 합성 holdout | [고정 16개](b3-2-holdout.json), SHA-256 `523e17c11f51404274b2b72702fd31691385da58512e6657082b093b300b43a2` |
| 계획·채점 소스 | [b3_2_plan.py](b3_2_plan.py), SHA-256 `ea92204d09a35f3cced4c2bc6c26e3d6fc83e0a8539af7f1200fca697ce6a675` |
| 실측 실행기 | [b3_2_evaluator.py](b3_2_evaluator.py), SHA-256 `722cb43499aa523f574445170599cbd99708c3363823e75e65e171c380bc6a5f` |
| 2차 manifest SHA-256 | `c0fef0e2c30f2c76bbf9ecab454fc86a9f23b72b537bce5aefb097df151d785a` |

## 구현

[agent_contract.py](../../../../workout-mcp/backend/agent_contract.py)는 A의 전송 정의, 기능별 B/C 후보와 내부 계획 정규화를 제공한다. 공급자가 실제로 제시한 프로필의 스키마로 응답을 검사한다. 제품 기본 프로필은 A다. 진단 실행기의 프로필 선택은 서버에서 이루어진다.

[agent_engine.py](../../../../workout-mcp/backend/agent_engine.py)의 `validate_plan`은 모델에서 정규화한 계획과 서버 직접 호출 대역에 동일한 검증을 적용한다. 지원하는 공개 단일 교체 표현을 전체 일치로 검사해 빠지는 종목과 들어오는 종목의 위치를 대조했다. “빼고 그 자리에 … 넣어”는 단일 교체로 보존했다. 역전된 교체, 부정문, 독립된 복합 변경은 실행 전에 추가 확인을 반환한다.

두 브랜드 조회는 A의 두 호출과 C의 한 호출을 같은 종목의 서로 다른 두 기구 조회로 정규화한다. [agent_tools.py](../../../../workout-mcp/backend/agent_tools.py)는 같은 루틴 스냅샷에서 양쪽 슬롯을 먼저 찾는다. 한쪽이 계정에 없거나 모호하면 실제 진행 조회는 0회다. 기구는 설정되어 있고 이력이 비어 있으면 기존 빈 이력 결과를 반환한다. 기구 추가와 직전 복원 후보는 기존 미리보기 서비스와 별도 사용자 승인 경로를 사용한다.

기존 API v1, 공개 MCP, 인증, 버전·만료·멱등성과 초안 로직을 재사용했다. A의 전송 본문은 기존 고정 스키마와 대조했다. 고정 평가 64개와 B3-1 근거 파일은 기준 SHA와 동일하다. 실측 A에 대해서는 SHA-256으로 고정한 기준 엔진에 같은 응답을 메모리에서 한 번 재생했다. 기존 A와 공통 A를 비교할 때 공급자 호출은 한 번이다.

## 테스트 결과와 실행 방법

| 파일·테스트 | 입력과 관찰 | 기준 |
| --- | --- | --- |
| [test_agent_tool_structure.py](../../../../workout-mcp/tests/test_agent_tool_structure.py) · `test_retained_a_rejects_incomplete_comparison_and_wrong_change` | 한 브랜드의 유효한 조회, 역방향 교체, 부정된 교체, 독립 복합 교체 네 건. 기존에는 모두 실행기까지 도달해 RED. 수정 후 모두 추가 확인과 실행 0회로 GREEN. | AC-1·4 |
| 같은 파일 · `test_replace_plan_verifies_direction_for_all_profiles` | A·설명 B·전용 조합 C에서 단일 교체 다섯 문장의 정방향과 역방향. 모델 경로와 직접 계획 대역은 정방향만 통과. | AC-1·4 |
| 같은 파일 · `test_cloudflare_request_and_engine_use_the_same_candidate_schema` | REST 전송 대역에서 C의 기구 전용 스키마와 일반 변경에서 제거한 중복 action 확인. 기존 기구 미리보기 계획에 진입. | AC-3·4 |
| [test_agent.py](../../../../workout-mcp/tests/test_agent.py) · `test_retained_profile_never_reads_one_brand_or_proposes_reverse_swap` | A의 부분 비교와 반대 방향 교체에 대해 합성 DB에 서비스 호출·신규 제안·토큰이 생기지 않음을 확인. | AC-1·4 |
| 같은 파일 · `test_compare_progress_requires_two_grounded_brands` | 올바른 두 기구는 응답 배열과 진행 조회 2회. 누락·중복·틀린 종목, 다른 계정에 한쪽만 설정된 경우는 진행 조회 0회. | AC-2·4 |
| 같은 파일 · `test_equipment_and_restore_plans_preserve_approval` | 직전 버전 없음과 부정은 미리보기를 차단. 기구 추가와 직전 복원은 미리보기와 별도 확인 후 적용. | AC-3·4 |
| [test_b3_2_evaluator.py](test_b3_2_evaluator.py) · `test_exact_cohorts_and_later_day_cap`, `test_preflight_requires_fresh_free_confirmation_and_enough_capacity` | 141/192/333 분모, 당일 잔여량·날짜·무료 조건, 토큰 가정 초과 중단. | AC-5 |
| 같은 파일 · `test_distinguishes_actual_confirmation_timeout_syntax_and_unverified_usage`, `test_normalizes_comparison_and_replays_a_without_another_provider_call` | 정상 추가 확인과 파싱 오류·타임아웃 분리. 두 브랜드 순서 무관 채점 및 A의 공급자 호출 1회. | AC-2·5 |
| 같은 파일 · `test_selection_preserves_controls_and_requires_complete_samples`, `test_combined_adoption_uses_exact_floors_safety_and_normal_p95` | 대조군 하락, 누락 표본, 모호한 요청 실행과 정상 p95가 A보다 501 ms 증가하는 조건에서 채택하지 않음. | AC-2·3·5 |

RED는 `cd workout-mcp && python -m pytest -q tests/test_agent_tool_structure.py`에서 신규 assertion 4건 실패로 확인했다. 잠금 의존성에 맞춰 `asyncio.run`을 사용했다. 평가기 테스트는 `python -m unittest discover -s docs/tasks/evidence/wo-agent-01`에 `-p 'test_b3_2_evaluator.py'`와 `-p 'test_probe.py'`를 각각 지정해 6건, 8건 통과했다. 역사적 B3-1 진단 테스트 9건은 실측 코드와 백엔드 차이가 없는 기록용 체크아웃 `ed7e810`에서 통과했다.

격리 PostgreSQL과 Chromium을 연결해 `cd workout-mcp && python -m pytest -q tests`를 실행했다. 227개 테스트와 123개 서브테스트가 통과했다. 격리 PostgreSQL의 기존 HTTP 평가기 `isolated_http.py --output <new-path>`에서 고정 64/64, 명확 48/48, 추가 확인 16/16, p50 13 ms, p95 30 ms였다. `./scripts/security-check.sh` 기본 검사와 `git diff --check`를 통과했다.

## 1차 실측 · 2026-12-05 UTC

[정제된 141개 시도](b3-2-live-phase1.jsonl) · [그룹별 집계](b3-2-live-phase1-summary.json). 고정된 실험 순서의 141건을 전수 수행했다. HTTP 429는 0건이다. 명확 요청 123시도 중 109건이 정확했다. 대조군의 모호한 요청은 18/18이 정상 미호출 추가 확인이었으며 실행 경계 진입은 0건이다. 명확 요청 실패는 인자 JSON 검증 오류 9건, 타임아웃 2건, 기구 추가 action 오선택 1건, 복원 도구 미호출 2건이다. 실제 측정에 사용한 합성 실행기는 DB와 신규 제안·토큰에 대한 쓰기 작업이 없다.

| 기능 | 공통 A | B | C | 사전 기준 판정 |
| --- | ---: | ---: | ---: | --- |
| 두 브랜드 비교 | 0/6, JSON 오류 6 | 해당 없음 | 3/6, JSON 오류 3 | C는 정답 5/6 및 JSON 오류 최대 1건 기준 미달. 단일 기구 대조도 A 6/6, C 5/6. |
| 기구 추가 | 14/15, 종목 추가 오선택 1 | 15/15, 오선택 0 | 15/15, 오선택 0 | 브랜드 없는 종목 대조는 모두 9/9. B·C는 A 대비 정답 2건 증가 기준 미달. |
| 직전 복원 | 6/9, 도구 미호출 2, 타임아웃 1 | 9/9 | 9/9 | 두 후보 모두 1차 통과. 동점이면 B를 우선하는 사전 기준에 따라 설명 B만 D에 포함. |

비교 C의 JSON 실패 3건은 모두 `prog07`이었다. `hold06`의 C는 3/3 성공했다. 실패가 검증 전에 종료된 것은 확인했다. 특정 토큰 생성 원인이나 전용 도구가 더 넓은 문장 집합에서 항상 유리한지는 확인하지 못했다. 타임아웃은 C의 단일 브랜드 대조 `hold07`과 A의 `hold16`이었다.

| 경로 | 전체 시도 / 정상 표본 | 전체 p50 / p95 | 정상 p50 / p95 | 공급자 p50 / p95 |
| --- | ---: | ---: | ---: | ---: |
| 기존 A 재생 | 51 / 35 | 1.332 / 1.996초 | 1.332 / 1.805초 | 1.331 / 1.994초 |
| 공통 A | 51 / 35 | 1.332 / 1.996초 | 1.332 / 1.805초 | 1.331 / 1.994초 |
| 공통 B | 39 / 33 | 1.332 / 3.035초 | 1.352 / 3.035초 | 1.331 / 3.034초 |
| 공통 C | 51 / 41 | 1.230 / 2.149초 | 1.229 / 1.467초 | 1.228 / 2.146초 |
| 공통 전체 | 141 / 109 | 1.289 / 2.149초 | 1.319 / 1.902초 | 1.288 / 2.146초 |

같은 A 응답 51건의 기존·공통 경로 판정은 모두 일치했다. A 경로의 불완전 비교와 역방향 교체는 별도 주입 테스트에서 재현하고 차단했다. 표는 후보별 대상군이 다른 집중 진단 표본의 nearest-rank 집계다. 정상은 올바른 명확 요청이 8초 안에 기대 응답을 반환한 표본이다. ASGI 지연은 격리 로컬 API 기준이다.

### 사용량과 비용

실험 직전 사용자 대시보드에서 사용량 445.41/10,000, 잔여 9,554.59 Neurons를 확인했다. 사용자가 이전에 대조한 동일 계정의 Free 활성, Paid 미가입, 결제수단 없음이 유지된다고 확인했다. 로컬 계정 설정을 동일 파일에서 사용하고 활성 토큰과 승인 모델 목록을 확인했다. 구독·결제 프로필·청구 사용량의 읽기 전용 응답은 HTTP 403이었다. 추가 권한은 요청하지 않았다.

1차의 사전 보수적 예상은 약 4,594 Neurons, 25% 여유 포함 약 5,743이었다. 응답 139건에서 입력 100,655·출력 4,574토큰을 확인했다. 공식 단가 기준 사용량 추정은 1,039.80 Neurons이고 타임아웃 2건의 사용량은 미확인이다. 공식 무료 한도는 일일 10,000 Neurons이며 00:00 UTC에 초기화된다. [Cloudflare 가격과 한도](https://developers.cloudflare.com/workers-ai/platform/pricing/)

사용자가 제공한 1차 실험 후 당일 대시보드는 약 1,240/10,000 Neurons였다. 사전 대비 약 795 증가, 잔여 약 8,760이다. 화면이 반올림된 값을 제공하고 계정 합계에 다른 호출이나 집계 시점의 차이가 있을 수 있다. 사후 청구 사용량과 결제 프로필은 HTTP 403, 미결 인보이스 조회는 404를 반환했다. 제공된 Billing → Billable usage 화면에서 확인 가능한 구간은 No data였고 추가 청구 표시는 보이지 않았다. 사용자도 추가 청구 표시 없음을 확인했다. 이 화면은 일별 갱신되는 추정치이며 최종 인보이스는 미확인이다.

2026-12-05 UTC 사용자 승인으로 AC-5의 비용 확인 절차를 갱신했다. 이전에 확인한 동일 Free 계정과 같은 무료 경로를 사용하고 각 실험 전후 당일 Neurons를 기록한다. Billing 직접 조회가 불가능하면 미확인으로 기록하며 해당 사유만으로 작업을 보류하지 않는다. 실행기의 `--confirmed-free`는 과금 조건 변경이 없으면 기존 동일 계정 확인을 근거로 설정한다. 과금 조건의 변경이 있을 때만 사용자에게 재확인한다. [수정 명세](../../workout-agent-tool-structure.md#비용과-승인-범위)

## 완료 기준 판정

| 기준 | 판정 |
| --- | --- |
| AC-1 | 로컬 통과. 고정 자료 보존, 다섯 단일 교체 표현과 역방향·부정·복합 차단 확인. |
| AC-2 | 부분 완료. 실제 비교 오류를 재현하고 C의 감소를 측정했으나 채택 기준 미달. 두 브랜드의 공통 안전 검증을 A에 유지. |
| AC-3 | 부분 완료. 실제 기구 추가와 복원 후보를 분리 평가하고 복원 B만 다음 단계에 선정. 최종 D 채택 미검증. |
| AC-4 | 격리 DB·브라우저와 기존 승인 경로의 회귀로 확인. A 제품 기본값에서도 신규 공통 검증이 적용된다. |
| AC-5 | 141/333회 수행. 후속 192회는 별도 UTC 날짜와 당일 잔여 7,900 Neurons 이상 확인 전 실행할 수 없다. 1차 계정 사후 사용량 및 동일 Free 계정 조건 확인. Billing은 추가 청구 표시 없음, 최종 인보이스 미확인으로 기록. |
| AC-6 | 로컬 기준 및 기존 증거 확인. 최종 CI 상태는 Draft PR에 기록한다. |

D는 A에 복원 설명 B만 결합한다. 통합 재검증의 기존 64건과 신규 합성 16건에서 정해진 채택 조건을 만족하기 전에는 제품 A를 유지한다. 이번 실행은 로컬 품질 비교이며 Preview 종단과 운영 준비의 판정은 후속 단계에 남는다.

## PR #18 독립 코드 리뷰 P1-01 · 단일 브랜드 조회

| 구분 | 코드 SHA |
| --- | --- |
| Gemma 1차 실측 | `70892a667a847ba10551a9306d5b7ed3959ef3f8` |
| 독립 리뷰 대상 | `2aca2f5eb27e0ba828a7744754b2771430d6655f` |
| P1-01 수정 | `3d1688dfc811f10f964da82313cb16ff95f67bf3` |

“너틸러스 하이로우의 최근 운동 기록을 확인해 줘.” 요청에서 모델이 `get_progress(exercise="하이로우")`를 반환하면 기존 공통 검증은 제공된 인자만 검사했다. 실제 서비스는 기구 필터 없는 진행 조회를 한 번 실행했다. 수정한 [`_ground`](../../../../workout-mcp/backend/agent_engine.py#L135-L139)는 공개 요청에 지원 브랜드가 하나 있으면 `get_progress`의 `equipment`가 그 브랜드와 일치하는지 검사한다. 누락과 불일치는 공통 경계에서 `needs_clarification`으로 처리한다. 두 브랜드 비교와 브랜드 없는 일반 종목 조회는 기존 경로를 사용한다.

| 테스트 | 시나리오와 검증 | 결과 |
| --- | --- | --- |
| [`test_get_progress_preserves_the_requested_brand_for_all_profiles`](../../../../workout-mcp/tests/test_agent.py#L594) | 너틸러스 요청에 누락·라이프 피트니스·너틸러스를 반환하고 일반 요청에는 브랜드를 생략한다. A·B·C 각각에서 API 응답, 실제 진행 조회 인자, 서비스 호출 수, DB 제안 수와 응답 토큰을 검사한다. | RED에서 누락 시 프로필마다 일반 조회 1회. GREEN에서 누락·불일치 시 도구 서비스·신규 제안·토큰 발급 각 0건. 정확한 브랜드와 일반 조회는 기존 인자로 1회 실행. |
| [`test_direct_progress_plan_preserves_the_requested_brand`](../../../../workout-mcp/tests/test_agent_tool_structure.py#L67) | 동일 네 조합의 정규화 계획을 `validate_plan`에 전달한다. | RED에서 누락 입력 검증 통과. GREEN에서 누락·불일치에 `ClarificationNeeded`, 정확한 브랜드와 일반 조회는 검증 통과. |

격리 PostgreSQL에서 `python -m pytest -q tests/test_agent.py tests/test_agent_tool_structure.py -k 'preserves_the_requested_brand'`를 실행했다. RED에서 프로필별 3건과 직접 계획 1건이 실패했고, GREEN에서 5개 테스트와 12개 서브테스트가 통과했다. 차단 응답은 결과 본문을 제공하지 않았고, 내부 루틴 버전 스냅샷 1회는 도구 서비스 실행과 분리해 확인했다.

### 저장된 1차 실측에 대한 영향

[원본 141행](b3-2-live-phase1.jsonl)의 계획 순서를 `phase_one()`으로 대조했다. 저장된 공통 정규화 계획 110건을 각각 리뷰 대상 엔진과 수정 엔진의 `validate_plan`에 입력해 109건 통과, 1건 추가 확인으로 같은 결과를 얻었다. 나머지 31건은 정규화된 계획이 없다. 단일 브랜드 대조군은 A 6/6, C 5/6이고 C의 나머지 1건은 타임아웃이다. 성공한 11건에는 요청한 브랜드가 명시돼 있었다.

원본 행과 집계 파일, 후보 도구 정의 및 채택 기준을 동일하게 유지했다. `select_candidates(rows)`는 복원 설명 B만 반환했다. 2차 manifest SHA-256은 `c0fef0e2c30f2c76bbf9ecab454fc86a9f23b72b537bce5aefb097df151d785a`로 유지됐다. 이 대조는 저장된 계획의 검증 재생이다. 모델 원문은 저장되지 않았으며 지연은 1차 실측 당시 관찰값이다. 1차 실호출 재실행은 0회다. 2차 실측은 수정 검토 후 승인된 별도 UTC 날짜 및 당일 잔여 7,900 Neurons 조건에서 수행한다.

### 수정 후 전체 검증

격리 PostgreSQL·Chromium에서 `python -m pytest -q tests` 232개 및 서브테스트 135개가 통과했다. `isolated_http.py`의 고정 64개 전수 오프라인 평가에서 명확 48/48, 추가 확인 16/16, 타임아웃 0건이었다. B3-2 평가기 6개, 기존 평가기 8개 및 기준 체크아웃의 B3-1 진단 9개, 기본 보안 검사와 `git diff --check`를 통과했다.
