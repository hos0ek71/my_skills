# IDEA-002 · Workout Hybrid Routing

- 최초 논의 및 기록: 2026-12-04 (KST)
- 상태: DESIGNING / [B3-3 명세 초안](../tasks/workout-agent-hybrid-routing.md) / 구현 승인 대기
- 논의 당시 main: 9c42b42e89a5babd0bcb662b65877188b87e5553
- 참고 PR: [#11](https://github.com/hos0ek71/my_skills/pull/11), 당시 HEAD `56d159671b2cad493d6a6b6baf19f3c34f5c4f1a` (미병합)
- A1 승인 명세 SHA: `0a64e058553081eea452e2efc1c376edf46d0e11`
- 승인 범위: 미래 계획 보관만. A1 종료/현재 계약 확인 후 별도 설계 승인.

## 1. 배경 및 사용자 의도

현재 Gemma에게 전체 도구를 전달하고 사용자 자연어에 맞는 도구·인자를 선택하게 한다. 모델 오분류 가능성, 반복 도구 명세의 토큰 비용과 지연이 있다. 사용자는 서비스가 명확한 요청을 먼저 판단하고 해당 도구를 확정하거나 후보를 좁혀 Gemma의 불필요한 판단을 줄일 수 있는지 검토하고 싶다. 정확도·속도·사용량 개선은 아직 가설이며 안전성을 희생하지 않는다.

## 2. 현재 구현 근거 (당시 미병합 PR)

- [agent_provider.py](https://github.com/hos0ek71/my_skills/blob/56d159671b2cad493d6a6b6baf19f3c34f5c4f1a/workout-mcp/backend/agent_provider.py#L31-L106): Cloudflare Workers AI Free 고정 모델 @cf/google/gemma-4-26b-a4b-it, tool_choice auto, temperature 0, max_tokens 512, thinking 비활성, 시스템 프롬프트와 공개 합성 사용자 문장, 도구 5개를 한 번에 보낸다. open_workout, list_routines, get_routine, get_progress, propose_routine_change. 마지막 도구는 7개 변경 action을 가진다. 고정 enum은 합성 검증 범위이며 실제 계정 루틴/운동 기록을 모델에 보내지 않는다.
- [agent_engine.py](https://github.com/hos0ek71/my_skills/blob/56d159671b2cad493d6a6b6baf19f3c34f5c4f1a/workout-mcp/backend/agent_engine.py): 허용 문구, 전체 도구/인자 구조, 동작·대상 근거, 기한 검증. P1-01에서 모호한 교체 요청의 잘못된 삭제 제안 차단을 보완했다. [agent_tools.py](https://github.com/hos0ek71/my_skills/blob/56d159671b2cad493d6a6b6baf19f3c34f5c4f1a/workout-mcp/backend/agent_tools.py): 기존 서비스에 연결하고 변경은 미리보기만 생성한다. 실제 적용은 사용자 별도 확인.
- [승인 A1 명세](https://github.com/hos0ek71/my_skills/blob/0a64e058553081eea452e2efc1c376edf46d0e11/docs/tasks/workout-gemini-agent-isolated-backend.md)는 규칙 기반 의도 라우팅을 추가하지 않는다고 명시했다. 이 아이디어를 현재 PR에 적용하거나 기존 승인 기준을 바꾸면 안 된다.
- [P1-01 근거](https://github.com/hos0ek71/my_skills/blob/56d159671b2cad493d6a6b6baf19f3c34f5c4f1a/docs/tasks/evidence/wo-agent-01/P1-01.md): 당시 오프라인 64/64, 실호출 기존 명확 29/32, 새 표현 15/16, 추가 확인 15/16, 로컬 p50 1.159초/p95 4.884초(실패 포함). 제품 UI/Preview 측정 아님. 미래 비교 시 새로운 동일 조건 baseline을 측정하며 과거 수치를 현재 성능으로 가정하지 않는다.

## 3. 목표 구조

```mermaid
flowchart TD
    U[사용자 자연어 요청] --> A[인증 및 입력·외부 전송 경계]
    A --> R[서버 의도 판단]
    R -->|도구와 필수 인자 모두 명확| D[직접 호출 계획 생성 / Gemma 생략]
    R -->|도구 후보 확실, 인자 해석 필요| N[제한된 도구 후보로 Gemma 호출]
    R -->|자연어 해석 필요| G[Gemma 직접 도구 선택]
    R -->|명백히 모호 또는 금지| Q[추가 확인 / 거절]
    D --> V[공통 서버 최종 검증]
    N --> V
    G --> V
    V -->|통과| E[기존 서비스 조회 또는 변경 미리보기]
    V -->|불충분·불일치| Q
    E -->|변경인 경우| C[별도 사용자 승인 후 기존 적용 경로]
```

사용자가 제시한 Hybrid Routing의 핵심은 명확한 요청은 Gemma를 생략하고, 자연어 해석이 필요할 때만 Gemma를 사용한다는 것이다. 위 도구 후보 제한 분기는 이전 논의의 확장 후보이며 확정 구현은 아니다. “직접 호출” 역시 검증된 호출 계획을 만들고 **실제 서비스 실행 전에 공통 검증**을 통과해야 한다. 먼저 실행하고 나중에 검사해서는 안 된다.

예시(설계 설명용): 정확히 정의된 조회 요청과 인자가 확정되면 직접 조회 후보, “하이로우 요즘 얼마나 늘었지?”처럼 해석이 필요한 문장은 Gemma 후보, “랫풀다운을 다른 운동으로 바꾸고 싶어”는 교체 대상 누락으로 추가 질문, “빼지 말아 줘”는 단순 키워드 삭제 금지. 조회와 변경이 섞인 문장·부정문·동의어·동명이종목도 고려한다.

## 4. 설계 후보와 미결정 사항

| 후보 | 장점 | 검토할 한계 |
| --- | --- | --- |
| 현행 Direct Tool Calling | 모델 한 번, 단순 구조 | 도구 오선택, 전체 schema 반복 |
| 명확한 문법/규칙 라우터 | 결정적 처리, 일부 모델 호출 생략 | 표현 확장·부정·복합 의도, 규칙 유지 비용 |
| 경량 의도 분류기 (BERT/KoBERT 등) | 분류 후보 축소 | 학습 자료·정확도·신뢰도 보정·모델 운영 비용 |
| 임베딩 기반 후보 선택 | 유사 표현 대응 | 애매한 의미, 후보 누락, 임베딩 비용 |
| Hybrid Routing | 확실한 요청의 직접 경로와 불확실한 자연어 해석 결합 | 분기 정확성, 공통 검증, fallback 비용과 복잡도 |

분류 모델·학습 방식·확신 기준·도구 세분화·후보 수·fallback 조건은 미확정. 도구 선택을 강제해도 세부 action·인자 오추출은 남는다. 불확실할 때 억지로 호출하지 않는 설계를 비교한다. 먼저 기존 방식과 최소 규칙 후보를 동일 조건에서 비교하고, 모델 학습은 필요성이 증명될 때만 검토한다. 64개 평가 문장의 정답을 하드코딩하거나 평가 문장을 수정하여 점수를 높이지 않는다. 새 표현 holdout은 설계·튜닝에서 분리한다.

## 5. 유지 조건 및 제외 범위

INV-01~06, WO-01~03, 승인된 A1 계약·계정 격리·버전·만료·토큰 멱등성·사용자 최종 승인을 보존한다. 모델이 실제 데이터 변경/승인하거나 검증 전에 읽기·쓰기 도구를 실행하지 않는다. 모호한 요청은 실행 및 토큰 0건. 개인 데이터의 모델 외부 전송 확대, 새 유료 API, 운영 DB·배포·main 병합은 별도 승인. 현재 A1 및 PR #11의 범위에 추가하지 않는다. 제품 UI, 동적 사용자 루틴/도구 스키마, 복합 요청 지원 및 모델 변경은 별도 검토 대상이다.

## 6. 후보 평가 및 테스트 계획

| 항목 | 검증 방법 |
| --- | --- |
| 도구/action/인자 정확도 | 동일 고정 42+22건 baseline 및 새 비공개 holdout, 정확 일치와 분모 기록 |
| 모호·부정·복합·승인 요청 | 누락·부정·동음이의·잘못된 직접 분기, 잘못된 모델 구조 응답 주입; 서비스 실행/토큰 발급 0건 |
| 경로별 공통 검증 | direct/제한 후보/전체 후보 모두 동일 권한·인자·버전·마감 검증; 인증·계정 간 접근·변경 토큰 경합 |
| 모델 장애·fallback | 429/401/503/timeout/잘린 JSON/잘못된 두 번째 호출, 재호출/유료 fallback 정책과 실행 0건 |
| 모델 사용량 | 요청당 호출 횟수, 직접 경로 비율, 입력·출력 토큰, 실패/타임아웃 포함 비용 |
| 성능 | 같은 격리 HTTP 경로 및 환경에서 baseline과 후보의 전체 p50/p95, 라우터·공급자·서버 시간 구분 |
| 기존 기능 회귀 | 격리 PostgreSQL, Chromium, 기존 Workout 테스트, 오프라인 평가기 및 보안 검사 |

승인 전 개선율·임계값을 정하지 않는다. 안전 조건과 현행 계약을 유지한 후보만 비교하며 측정 결과가 나쁘면 기존 Direct Tool Calling을 유지하는 선택도 가능하다. 새로 작성/수정한 테스트의 함수·목적·fixture·기대값·실제 결과·고정 SHA 링크와 RED/GREEN 근거를 사용자에게 설명한다.

## 7. 다른 AI의 재개 절차

최신 main과 관련 PR 상태, AGENTS.md, REQUIREMENTS.md, ARCHITECTURE.md, DECISIONS.md, REVIEW_POLICY.md, 승인 명세와 실제 provider/engine/tools/테스트·평가 근거를 조회한다. 과거 PR이 병합됐는지 및 실제 제품 통합 상태를 확인한다. 현재 기준·목표 차이를 사용자에게 설명하고 위 후보의 비교 실험 범위와 완료 기준을 논의한다. 별도 [작업 명세](../tasks/TEMPLATE.md) 작성 및 사용자 승인 전 구현하지 않는다. 실호출/외부 데이터 범위도 별도 확인한다.

상태 이력: 2026-12-04 DEFERRED. 사용자가 향후 설계 요소로 보관 요청. 라우터 구현·성능 비교·운영 변경 없음.

2026-12-06 DESIGNING. PR #19 병합 후 main `b7674de`에서 설계 논의를 재개했다. 현재 적용 범위와 승인 항목은 [B3-3 명세 초안](../tasks/workout-agent-hybrid-routing.md)에 기록했다.
