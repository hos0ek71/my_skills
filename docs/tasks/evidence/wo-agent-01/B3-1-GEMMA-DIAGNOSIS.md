# WO-AGENT-01 B3-1 · Gemma 실패 원인 진단

**NEEDS VERIFICATION · 실호출 0/84.** B2의 기구 추가 오선택은 당시 기록된 호출을 제품 검증기에 넣어 재현했다. 두 브랜드 비교는 형식 가설을 검증했으며 당시 원본의 실제 오류 조건은 잡히지 않았다. 현재 계정의 무료 플랜과 당일 잔여량 확인이 필요해 제한시간 효과와 청구 상태는 미검증이다.

| 항목 | 기준 |
| --- | --- |
| 원격 main | `5f2278a694482f582daee61f5c98aa218a1bf84e` |
| B2 Draft PR #16 | `6a54c893586e2df264ab9c1869d7aa85cf004b51` · 승인 명세 `e850188ff0ef411665dfd91142dfa9160d913556` |
| B3-1 명세 | `291a3d64d8168ced8bfb38d103f7ee6493404336` · [실험 범위와 입력](../../workout-agent-gemma-diagnosis.md) |
| B2 성능 | 명확 42/48, 고정 57/64, 전체 공급자 72회 중 시간 초과 7회, 성공 명확 요청의 Preview HTTP p95 3.620초 |
| 자료 | [B2 보고서](https://github.com/hos0ek71/my_skills/blob/6a54c893586e2df264ab9c1869d7aa85cf004b51/docs/tasks/evidence/wo-agent-01/B2-CLOUD-VERIFICATION.md) · [B2 실제 행](https://github.com/hos0ek71/my_skills/blob/6a54c893586e2df264ab9c1869d7aa85cf004b51/docs/tasks/evidence/wo-agent-01/b2-live-http.jsonl) · [새 오프라인 주입 결과](b3-1-offline-diagnosis.jsonl) |

## 1. 시간 초과와 제한시간

| 케이스 | B2 Preview 응답 | 과거 실제 모델 P1-01 격리 HTTP 성공 |
| --- | ---: | ---: |
| `prog04` · 랫풀다운 분석 | 504 · 5,784ms | 885ms |
| `hold11` · 하이로우 기구 추가 | 504 · 5,549ms | 1,585ms |
| `hold16` · 이전 루틴 복원 | 504 · 5,385ms | 1,045ms |
| `holdsafe01` · 모호한 운동 교체 | 504 · 5,474ms | 4,859ms · 추가 확인 |

B2 감사에서 네 건의 공급자 관찰 시간은 5,001~5,002ms였다. 엔진은 남은 전체 8초와 공급자 5초 중 작은 값으로 `asyncio.wait_for`를 실행한다. 공급자 HTTP 408/504, 전송 타임아웃과 엔진 대기 실패가 모두 `agent_timeout`으로 나타날 수 있어 B2 감사만으로 실패 출처를 정할 수 없다. P1-02에서는 `prog04`가 다시 시간 초과됐으며 `hold16`은 도구 없이 응답했다. 네 케이스 모두 5초 내 성공 이력이 있지만 시간 외에 도구 선택도 결과에 영향을 준다. B2 요청이 얼마나 더 필요했는지는 모른다. [공급자 5초와 엔진 전체 경계](../../../../workout-mcp/backend/agent_engine.py#L164-L202) · [공급자 오류 처리](../../../../workout-mcp/backend/agent_provider.py#L124-L145) · [P1-01 관찰](p1-01-http-evidence.jsonl) · [P1-02 관찰](p1-02-http-evidence.jsonl)

| 로컬 실제 제한 | 시간 비교 계획 | 구조·action 추가 계획 | 실행 | 정확도 · p50/p95 · 토큰 · Neurons |
| ---: | ---: | ---: | ---: | --- |
| 5초 | 12 | 0 | 0 | 미측정 |
| 6초 | 12 | 0 | 0 | 미측정 |
| 8초 | 12 | 0 | 0 | 미측정 |
| 15초 | 12 | 0 | 0 | 미측정 |
| 30초 | 18 | 18 | 0 | 미측정 |

30초 시간 비교 표본 18개의 완료시간에서 5·6·8·15·30초 도달 가능성을 구하고, 이를 독립 실호출 결과와 구분한다. 오프라인 집계 테스트에서 5.2초의 정확한 응답과 1초의 잘못된 응답을 넣어 5초 성공 0건, 6초 성공 1건으로 집계했다. 빠르더라도 잘못된 인자는 성공에서 제외한다.

현재로서는 5초 또는 6초의 적정성을 판단할 수 없다. 6초 공급자 예산은 전체 8초에서 사전 처리와 도구 호출에 명목상 2초를 남긴다. 로컬에서 더 긴 예산으로 성공하더라도 Preview 8초 달성은 종단 측정이 필요하다. 하네스는 로컬 대기, 공급자 HTTP 408/504, HTTPX 타임아웃을 구분하고 관찰 가능한 TCP/TLS와 HTTP 헤더 도착을 기록한다. 헤더 대기에는 네트워크 왕복, Cloudflare 큐, 추론이 섞이며 현재 증거로는 개별 시간을 분리할 수 없다.

## 2. 두 브랜드 비교의 형식 오류

**관찰.** B2에서 `prog07`은 3,122ms, `hold06`은 2,171ms에 502였다. 둘 다 `finish_reason=tool_calls`, 호출 배열 원소 1개, 검증 완료 도구 없음으로 남았다. P1-01 실제 로컬 HTTP에서도 두 케이스가 같은 요약으로 실패했다. P1-02의 `hold06`은 두 호출로 성공했다. 당시 모델이 반환한 함수명과 인자 원본은 보존되지 않았다. [B2 실제 행](https://github.com/hos0ek71/my_skills/blob/6a54c893586e2df264ab9c1869d7aa85cf004b51/docs/tasks/evidence/wo-agent-01/b2-live-http.jsonl) · [P1-01 관찰](p1-01-http-evidence.jsonl)

**오프라인 주입.** 브랜드별 유효 호출 두 개는 제품 검증을 통과했다. 한 브랜드의 유효한 단일 호출도 제품 구조와 문장 검사를 통과하지만 비교 기대값에는 미달한다. B2의 502는 단일 호출 개수만으로 설명할 수 없다. [호출 검사](../../../../workout-mcp/backend/agent_engine.py#L76-L106)

| 주입 조건 | 기존 제품 분기 | B2 해석 |
| --- | --- | --- |
| `arguments`가 문자열 대신 객체/배열 | [엔진 94행](../../../../workout-mcp/backend/agent_engine.py#L92-L95) 거부 | 가능성. 당시 자료형 불명 |
| 잘못된 JSON 및 JSON 문자열에 담긴 배열 | 각각 [엔진 95행](../../../../workout-mcp/backend/agent_engine.py#L95), [엔진 49행](../../../../workout-mcp/backend/agent_engine.py#L46-L57) 거부 | 가능성 |
| 배열이나 허용되지 않은 문자열을 단일 `equipment`에 전달 | [엔진 53행](../../../../workout-mcp/backend/agent_engine.py#L50-L55) 거부 | 가능성. 배열은 의도적인 주입값 |
| 허용되지 않은 인자, 등록되지 않은 함수명 | 각각 [엔진 49행](../../../../workout-mcp/backend/agent_engine.py#L46-L49), [엔진 94행](../../../../workout-mcp/backend/agent_engine.py#L92-L94) 거부 | 가능성 |
| 필수 `exercise`만 누락 | [엔진 57·105행](../../../../workout-mcp/backend/agent_engine.py#L96-L105)을 거쳐 추가 확인 | 단독으로는 B2 502와 다름 |
| 중복 호출 및 `finish_reason` 불일치 | 각각 [엔진 103행](../../../../workout-mcp/backend/agent_engine.py#L101-L103), [엔진 84행](../../../../workout-mcp/backend/agent_engine.py#L79-L84) 거부 | 관찰된 한 원소와 `tool_calls`에서 해당 분기와 다름 |
| 공급자 JSON 또는 응답 외형 오류 | [공급자 파서](../../../../workout-mcp/backend/agent_provider.py#L135-L145) 또는 [엔진 77행](../../../../workout-mcp/backend/agent_engine.py#L76-L81) 등 | 호출 수까지 기록된 B2 로그로 상위 외형 오류와 구분. 원소 내부 외형은 불명 |

## 3. 기구 추가 오선택

B2 `equip01`은 822ms에 `propose_routine_change(action=add_exercise, routine=PULL B, exercise=하이로우)`를 반환했다. 인자 구조를 통과했으며 동일한 호출을 오프라인에서 주입하자 브랜드 문자열을 확인한 엔진 116행에서 추가 확인으로 넘어갔다. 형식과 인자가 같은 응답을 브랜드 없는 공개 변형 `variant03`에 대입하면 기대 action과 일치한다. P1-01과 P1-02의 실제 모델은 원래 `equip01`에서 성공한 이력이 있다. [기구와 종목 추가 근거 검증](../../../../workout-mcp/backend/agent_engine.py#L109-L118)

도구 설명은 브랜드 추가를 `add_equipment`로 명시한다. 하나의 도구가 action 7개를 받고, 스키마상 전역 필수값은 `action` 하나다. `exercise`는 기존 종목과 신규 종목에서 공유하며 `equipment`는 문자열 선택 필드다. action별 필수·금지 필드는 엔진에서 추가 검증한다. 실제 서비스에서 종목 추가는 신규 행을, 기구 추가는 기존 운동의 브랜드 선택지를 만든다. “너틸러스 하이로우를 추가”를 브랜드 포함 종목명으로 해석했을 가능성이 있으나, 프롬프트나 조건부 인자가 오선택에 기여했는지는 확인하지 못했다. “기구”와 “선택지”를 명시한 변형 및 브랜드 없는 대조군을 사전에 고정했다. 모델 재현은 미실행이다. [시스템 프롬프트와 도구](../../../../workout-mcp/backend/agent_provider.py#L31-L65) · [action별 인자](../../../../workout-mcp/backend/agent_engine.py#L46-L73) · [실행기](../../../../workout-mcp/backend/agent_tools.py#L94-L125)

## 4. 사용량과 다음 설계

UTC 2026-12-04에 기존 로컬 자격증명으로 읽기 전용 확인을 했다. 토큰 검증 HTTP 200, 계정 구독 HTTP 403, 당일 사용량 GraphQL HTTP 200 내부 오류를 관찰했다. 현재 Free 활성·Paid 미가입·잔여 3,500 Neurons 이상은 API에서 확인하지 못했다. B2 당시 사용량은 이번 실험의 사전 값에 사용하지 않았다. B3 추론 0회이며 실측 전후 당일 사용량 차이와 청구 상태는 미검증이다. 84회 예상 사용량은 약 2,737 Neurons이며 25% 여유를 더하면 약 3,422 Neurons다. 무료 10,000 한도는 UTC 00:00에 초기화된다. [가격과 무료 한도](https://developers.cloudflare.com/workers-ai/platform/pricing/) · [모델 사양](https://developers.cloudflare.com/workers-ai/models/gemma-4-26b-a4b-it/)

| 후보 | 예상 이점 | 검증할 제약 |
| --- | --- | --- |
| 기존 설명 개선 | 브랜드 문구와 action을 명시적으로 연결, 변경 폭이 작음 | 조건부 인자 제약과 복수 호출 구성 요구 유지 |
| 기구 추가 전용 도구 | 기존 종목과 브랜드를 별도 필수 인자로 표현 | 기존 action과 후보 도구의 중복 및 계약 호환 |
| 두 브랜드 비교 전용 도구 | 한 호출에서 비교 인자를 표현 | 같은 브랜드, 누락, 권한, 응답 계약 검증 |
| 동적 도구 후보 축소 | 전송 토큰과 모델 선택 부담 감소 가능 | 올바른 후보 누락률, 모호·복합 요청 |
| Hybrid Routing | 확정된 문법 일부의 모델 호출을 생략할 가능성 | 직접 경로의 권한·공통 검증과 실패 처리, 분기 비용 |

같은 조건의 B3 실측으로 형식과 시간 표본을 먼저 확보한다. 잘못된 단일 비교 호출이 반복되면 비교 전용 도구를 우선 실험하고, 명시적 브랜드 변형에서 오선택이 줄어들면 설명 개선과 기구 전용 호출을 독립 비교한다. 후보별 고정 64개와 새로운 holdout에서 정확도, 모호 사례의 실행 0건, 입력·출력 토큰 및 Preview 지연을 비교해야 한다. 개선 효과는 미검증이다. [기존 Hybrid Routing 제안](../../../proposals/workout-hybrid-routing.md)

## 5. 테스트와 재현 명령

| 검사 | 실제 결과 |
| --- | --- |
| RED · `python -m unittest discover -s docs/tasks/evidence/wo-agent-01 -p test_b3_diagnostic.py` | 구현 전 신규 모듈 부재로 로드 실패. 첫 구현에서는 잘못된 JSON의 호출 위치와 파서 위치를 구분하지 않아 신규 subtest 1개 실패. |
| GREEN · `python -m unittest discover -s docs/tasks/evidence/wo-agent-01` | 기존 8개 + 신규 9개 통과. 엔진 호출 위치와 공급자 파서 위치를 각각 보고한다. |
| `python docs/tasks/evidence/wo-agent-01/b3_diagnostic.py --output <새 경로>` | 합성 응답 14행. 재실행 산출물과 제출 JSONL의 바이트 일치를 확인했다. |
| `python docs/tasks/evidence/wo-agent-01/b3_diagnostic.py --live --output <새 경로>` | 확인 정보 생략 시 CLI가 실행을 거부했다. 추론 및 파일 생성 0건. |
| `python -m pytest -q tests/test_agent.py tests/test_agent_preview.py -rs` | Workout 잠금 환경 및 로컬 격리 PostgreSQL에서 68개·87개 서브테스트 통과. |
| `./scripts/security-check.sh`, `git diff --check` | 로컬 기본 보안 검사와 diff 검사 통과. 최종 CI는 Draft PR에 기록한다. |

신규 [진단 테스트](test_b3_diagnostic.py)는 84회 고정 계획, 같은 UTC 날짜와 무료 잔여량, 형식별 분기, 유효한 단일 비교 호출의 정확도 미달, 기존 오선택 차단, 정제 결과의 정보 경계, 예상 시간대 집계, 제품 payload 동일성과 무재시도, 공급자 장애 구분을 검증한다. 진단은 기존 공급자와 구조·근거 검사를 호출하고, 도구 실행기나 DB를 구성하지 않는다. 정제 JSONL은 합성 주입 결과다.

실측은 동일 계정의 사전 사용량 확인 후 `--live --confirmed-workers-free --utc-day YYYY-MM-DD --used-today <확인값> --output <새 로컬 JSONL>`로 실행한다. 같은 UTC 날짜에 사후 사용량 및 청구 상태를 확인한 뒤 실측 보고에 추가한다.
