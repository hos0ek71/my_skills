# 미래 개발 계획 (Backlog)

이 목록은 사용자가 나중에 검토하고 싶은 개발 아이디어를 보존한다. **등록은 구현 승인이 아니다.** 현재 요구사항·작업 명세·리뷰 정책을 변경하지 않는다. 이전 세션의 기억이 아니라 저장소의 문서와 고정된 참조를 사용한다.

| ID | 아이디어 | 상태 | 다음 단계 | 상세 제안 |
| --- | --- | --- | --- | --- |
| IDEA-001 | Dev Workflow MCP — 사용자 중심 AI 개발 자동화 | DEFERRED | 선행 [DH-01 테스트 명세 기반 하네스](docs/tasks/dev-harness-foundation.md) 구성·실행기 승인; Work 이벤트 자동화는 보류 | [제안서](docs/proposals/dev-workflow-mcp.md) |
| IDEA-002 | Workout Hybrid Routing — 자체 의도 판단과 Gemma 결합 | DESIGNING | [B3-3 명세 초안](docs/tasks/workout-agent-hybrid-routing.md)의 직접 처리 범위·응답 계약·평가 기준 승인 대기 | [제안서](docs/proposals/workout-hybrid-routing.md) |
| IDEA-003 | Workout Routine Presets — 운동 프로그램 저장 및 전환 | DEFERRED | 버전 기반 저장과 루틴 ID·초안·이력 보존 설계 | [제안서](docs/proposals/workout-routine-presets.md) |
| IDEA-004 | Workout Embedded AI Agents — 운동 기능 내장형 분석·추천·실행 | IN_REVIEW | [루틴 종합 점검 B안](docs/tasks/workout-routine-review.md) 격리 구현 리뷰 · 개인 지표 외부 전송은 별도 결정 | [제안서](docs/proposals/workout-embedded-ai-agents.md) |

## 운영 방법

- 새 아이디어는 안정적인 ID를 부여하고 [제안서 양식](docs/proposals/TEMPLATE.md)으로 상세 문서를 작성한다. 완료된 항목도 삭제하지 않고 근거를 연결한다.
- 상태: IDEA(수집), DEFERRED(보류), DESIGNING(설계 논의), APPROVED(별도 작업 명세 승인), IN_PROGRESS(구현), IN_REVIEW(검토), DONE(승인된 완료 및 병합 확인), CANCELLED(취소). 상태 변경의 근거와 명세·PR 링크를 기록한다.
- 재개 시 [AGENTS.md](AGENTS.md) 및 관련 공통 문서와 최신 코드를 실제 조회한다. 제안서의 과거 SHA와 현재 상태를 구분한다. [작업 명세 양식](docs/tasks/TEMPLATE.md)에 따라 별도 작업을 확정하고 사용자 승인 전 구현하지 않는다.
- 개발 후 무엇을 왜 어떻게 만들었는지, 신규/수정 테스트의 목적·입력·기대값·실제 결과, 미검증 사항, 독립 리뷰를 사용자에게 설명한다.

새 세션 시작 예시: “AGENTS.md와 BACKLOG.md, IDEA-002 제안서를 읽고 최신 코드를 확인한 뒤 기존 논의를 이어서 설계해 줘. 아직 구현하지 마.”
