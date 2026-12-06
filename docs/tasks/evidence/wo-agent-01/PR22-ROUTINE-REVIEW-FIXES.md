# PR #22 · 루틴 점검 결함 수정 검증

## 검토 기준

저장소는 `hos0ek71/my_skills`, 브랜치는 `feat/workout-routine-review`다. 이 문서는 구현과 회귀 검사의 증거다. 독립 리뷰는 별도로 진행한다.

| 기준 | 커밋 또는 근거 |
|---|---|
| 최초 구현 기준 | `fc81bc8ae3338ed2cadba5c473cebd97f5a98b44` |
| 승인 명세 | [운동 루틴 종합 점검 및 선택 적용 @ 13a258adfaf4089c09f793d28844fdff14422afe](https://github.com/hos0ek71/my_skills/blob/13a258adfaf4089c09f793d28844fdff14422afe/docs/tasks/workout-routine-review.md) |
| 수정 전 HEAD | `ef3095c907111e5680adb23bf063be4a6ca1defd` |
| 테스트만 추가한 커밋 | [7개 결함 재현 · 4fd4afce3379c2b22afcc917cb41a31755af6371](https://github.com/hos0ek71/my_skills/commit/4fd4afce3379c2b22afcc917cb41a31755af6371), [보류 사유·계획 범위 추가 · 28c4d4914a5f6a18069d08f5d2687f02902dc9da](https://github.com/hos0ek71/my_skills/commit/28c4d4914a5f6a18069d08f5d2687f02902dc9da) |
| 제품 코드와 테스트의 최종 수정 HEAD | [08acd8228894b4bd0dda6035e093df344b6d5a2e](https://github.com/hos0ek71/my_skills/commit/08acd8228894b4bd0dda6035e093df344b6d5a2e) |
| 검증한 main | `30fad41213161c1423c699efc0e4ad24055cdc1d`. 최초 기준 이후 #20의 Hybrid Routing 설계 문서 3개가 추가·변경됐다. GitHub가 이 main과 수정 HEAD로 생성한 테스트용 병합 커밋은 `a357612fdfe0e24dc66247e89d4ae7681685a94e`다. |

GitHub에서 루트 `AGENTS.md`, `docs/REQUIREMENTS.md`, `docs/ARCHITECTURE.md`, `docs/DECISIONS.md`, `docs/REVIEW_POLICY.md`, `docs/tasks/TEMPLATE.md`, `BACKLOG.md`, `docs/proposals/workout-embedded-ai-agents.md`, `workout-mcp/README.md`와 해당 버전의 작업 명세를 확인했다. `docs/`와 `workout-mcp/` 트리에 하위 `AGENTS.md`와 `SKILL.md`는 없었다. 기존 PR의 명세에 승인 이후 추가된 첫 구현의 검증 기록은 과거 결과로 구분했다.

## 결함별 RED와 GREEN

아래 테스트 파일은 모두 [workout-mcp/tests](../../../../workout-mcp/tests)에 있다. 수정 전 재현에 사용한 합성 사례를 영구 테스트에 포함했다. 첫 RED 커밋에서 분석·선택·HTTP·브라우저·통합 재현 파일 5개를 다시 실행해 **17개 실패, 44개 BASELINE_PASS**를 확인했다. 추가로 종목 중복 안내와 자료 부족 원인 3개를 수정 전에 재현했다. 기존 토큰 호환을 점검하는 중 이미 적용된 선택을 취소로 표시하는 경우도 1개 실패, 미적용 사례는 1개 통과했다. 마지막 호환 검사는 중간 수정본에서 관찰한 결과다.

| 결함 | 대표 재현 테스트 | RED에서 관찰한 동작 | 동일 시나리오의 GREEN | 수정 위치 | 자체 판정 |
|---|---|---|---|---|---|
| F-001 | `test_routine_review_analysis.py::test_planned_sessions_are_not_observed_dates` | 두 계획 세션을 주 2일로 표시하고 실제 운동일과 비교 | 계획 세션 2회, 같은 날짜의 여러 종목·기구는 실제 운동일 1일. 미입력 시 계획 판단 보류 | `routine_review_metrics.weekly_plan`, `routine_review_analysis.frequency/program_advice` | RESOLVED |
| F-002 | `test_routine_review_analysis.py::test_coverage_includes_every_configured_exercise_and_machine`, `test_routine_review_web.py::test_mobile_review_explains_missing_exercise_data` | 세 종목 중 한 종목의 기록만 있어도 분모 1. 모바일에서 나머지 종목의 사유 누락 | 1/3, 전부 비면 0/3. 기구별 근거 부족은 공유 목표를 보류하고 독립 종목의 유효한 추천은 유지. 393px 브라우저에서 보류 사유 확인 | `routine_review_metrics.tracks`, `routine_review_analysis.progression/assemble` | RESOLVED |
| F-003 | `test_routine_review_regressions.py::test_same_progress_when_unchanged_exercise_history_spans_eight_week_boundary`, `test_sample_count_covers_the_sessions_used_for_the_declared_medians` | 기존 화면의 수행 감소가 점검에서 유지로 바뀜. 6회 판정의 표시 표본은 4회 | 50kg·3세트 총반복 중앙값 36→27, 기존 화면과 같은 수행 감소. 마지막 운동일이 20일 전이어도 판정과 표시 모두 6회 | `routine_review_store.snapshot`, `routine_review_metrics.tracks`, `progress.comparison_start` | RESOLVED |
| F-004 | `test_routine_review_regressions.py::test_weekly_priority_coverage_accounts_for_scheduled_routines`, `test_routine_review_analysis.py::test_overlap_advice_follows_the_planned_routine` | 주간 계획을 바꿔도 구성 근거 동일. 계획 밖에서 열린 루틴의 중복 안내도 노출 | PUSH B만 계획하면 등 직접 0세트, PULL A를 추가하면 9세트. 계획에 포함된 루틴에서만 중복을 안내 | `routine_review_analysis.composition/program_advice`, `routine_review_metrics.composition_counts` | RESOLVED |
| F-005 | `test_routine_review_regressions.py::test_identical_preview_retry_after_workout_save_recovers_valid_preview`, `test_routine_review_selection.py::test_concurrent_identical_preview_and_expired_token_recovery` | 발급 후 기록 추가 시 같은 요청이 stale. 만료된 제안도 기존 응답으로 복구 가능 | 유효하면 응답과 토큰 동일, 실제 미적용 제안 행 1개, 루틴 버전 0. 만료·기준 버전 변경 시 복구 차단 | `routine_review_service.RoutineReviewService._change` | RESOLVED |
| F-006 | `test_routine_review_regressions.py::test_cancel_of_first_selection_never_reports_second_selection_as_its_own` | A 취소 후 B 승인 시 A 취소 재전송에 B의 applied 반환 | 이전 revision은 409 충돌. B 재승인은 버전 1, 중복 적용 없음 | `routine_review_service.RoutineReviewService._change` | RESOLVED |
| F-007 | `test_routine_review_http.py::test_confirm_feature_activation_matrix`, `test_confirm_with_unavailable_review_and_older_proposals` | 한 기능만 켜져도 다른 기능의 미적용 토큰이 승인됨. 스키마 실패와 발급 기능 미상의 미적용 토큰도 적용됨 | 4개 조합 × 2개 발급 기능을 독립 합성 계정으로 검증. 차단된 경우 실제 버전 0, 첫 승인과 재시도 후 버전 1 | `app.create_app`, `agent_routes.add_confirm_route`, `neon_service`, `postgres_store.apply_routines` | RESOLVED |

## 시나리오별 추가 근거

- **F-001-01~05**. 두 루틴에 같은 부위를 넣고 주 1회씩 계획했다. 최근 완료한 4주에 주당 같은 날 두 기구를 사용하고 한 날짜에는 다른 종목도 추가했다. 가슴의 계획 볼륨은 주 6세트이고 실제 빈도는 4주 4일이다. 계획을 비워도 관찰 일수는 4일이다.
- **F-002-01~05**. `test_missing_or_incomparable_neighbor_does_not_suppress_supported_target`은 한 종목에 비교 불가 기록이 있어도 다른 종목의 정상 추천을 확인한다. `test_known_single_sample_and_unknown_weight_scale_have_distinct_reasons` 및 `test_record_from_other_routine_version_is_distinct_from_no_record`는 같은 조건 1회, 단위 미상, 다른 버전 기록, 기록 없음의 표시를 검증한다. 한 목표를 공유하는 두 기구 중 하나에만 근거가 있으면 수치 변경이나 유지 권고를 만들지 않는다.
- **F-003-01~07**. 주간 볼륨·빈도에는 기존 두 4주 구간과 이번 주를 사용한다. 과부하는 선택한 루틴의 현재 종목 이름·이전 이름·슬롯에 연결되는 과거 기록을 추가 조회한다. 기구·단위·세트 조건을 분리하고 기존 `progress.analyze`의 마지막 운동일 기준 비교 구간을 사용한다. `test_progress_window_boundary_is_relative_to_last_session`에서 마지막 운동일의 42일 전은 포함하고 43일 전은 제외했다. `test_drop_in_reps_on_first_heavier_session_is_adaptation_not_regression`, `test_equipment_progress_is_isolated_and_ineligible_history_stays_out_of_recommendations`, `test_old_known_record_and_current_unmapped_work_cannot_establish_current_stagnation`에서 증량 적응·서로 다른 기구·오래된 기록을 확인했다. `test_older_comparison_record_invalidates_new_preview`에서 64일 전 확정 기록을 추가한 후 신규 미리보기가 `stale_review`를 반환했다.
- **F-004-01~05**. 자료가 있는 저장 루틴도 계획 밖이면 주간 구성에서 제외한다. 계획이 없으면 저장 목록만 설명한다. `test_priority_scope_incomplete_and_unknown_weekly_plan`에서 미분류 종목이 있을 때 우선 부위 운동의 부재를 단정하지 않는지 확인했다.
- **F-005-01~07**. 요청의 분석 ID·선택 ID 집합·revision이 일치하면 계정 잠금 안에서 기존 미리보기의 소유자, 발급 기능, 만료, 적용, 기준 버전을 확인한다. 신규 요청에서는 입력 지문을 다시 비교한다. `test_preview_retry_rejects_changed_routine_version`, `test_foreign_stale_expired_and_unknown_choices_issue_no_token`, `test_reselection_cancels_only_prior_token_and_retries_are_idempotent`는 변경된 기준 버전·다른 계정·토큰 발급 전 기록 추가·잘못된 선택·동일 revision 충돌을 확인한다. 분석의 기존 만료 검사를 먼저 수행하며 새 토큰을 발급해 분석이나 제안의 15분 기한을 연장하지 않는다.
- **F-006-01~05**. `test_reselection_cancels_only_prior_token_and_retries_are_idempotent`에서 동일 취소 재시도와 취소 토큰 차단을 확인했다. `test_approval_racing_cancel_has_only_one_effect`에서 같은 선택의 승인·취소가 경합하면 취소/버전 0 또는 적용/버전 1만 가능하다. 저장 정보는 기존 마지막 명령·응답·revision으로 충분하다.
- **F-007-01~04 및 호환**. HTTP 입력에는 토큰만 받는다. 서버가 발급 때 기존 제안 행에 `chat` 또는 `review`를 붙이고, 승인에서는 실제 활성 기능과 대조한다. 일반 MCP 제안은 기존 채널에서 처리한다. 기능 미상의 미적용 agent 토큰은 새 미리보기가 필요하다. 이미 적용한 agent 토큰은 인증된 같은 계정의 승인 API가 열려 있으면 기존 버전을 반환한다. 두 기능이 모두 꺼지면 기존 API 비활성 응답을 유지한다. `test_legacy_selection_replay_preserves_only_committed_result`는 이전 점검의 실제 적용 결과를 보존하고 미적용 토큰의 복구를 차단한다. 기존 `test_owner_channel_and_concurrent_confirmation`, `test_expired_agent_confirmation_is_rejected`, `test_routine_changed_at_insert_or_before_confirmation`, `test_auth_origin_and_cache_boundary`, `test_live_deployment_rejects_an_alias_even_without_origin`, `test_review_disabled_by_default_and_on_production`, `test_review_preview_preserves_workout_when_its_schema_is_unavailable`도 포함했다.

## 실행 결과와 자체 리뷰

| 실행 | 환경과 결과 |
|---|---|
| 점검 분석·선택·HTTP·브라우저·통합·합성 holdout 및 모델 7개 파일 | 로컬 격리 PostgreSQL, Chromium, 79개 통과 |
| `cd workout-mcp && python -m pytest -q tests` | 제품 수정 HEAD에서 313개와 서브테스트 135개 통과(141.12초). 실패·스킵 0개. 기존 281개에서 회귀 테스트 32개 증가 |
| `./scripts/security-check.sh` | 기본 모드 통과. 이 모드의 전체 이력·확장 Semgrep·Cisco YARA·TruffleHog 검사는 미실행 |
| `python -m unittest discover -s security`, `git diff --check` | 정책 테스트 6개 통과, 공백 오류 0건 |
| GitHub Actions | [제품 수정 HEAD의 실행](https://github.com/hos0ek71/my_skills/actions/runs/47612068654) 및 [증거 문서를 포함한 최종 PR HEAD의 검사](https://github.com/hos0ek71/my_skills/pull/22/checks). 최종 문서 HEAD와 실행 ID는 PR 본문에 기록한다. |

기존 분석 화면과 점검의 판정 기준, 실제 제안 행·계정별 루틴 버전, 재전송과 순서가 바뀐 취소, 두 기능의 승인 경계를 자체 리뷰했다. 열린 P0·P1은 발견하지 못했다. 실기기·Vercel Preview·운영 환경·실제 외부 모델 품질/비용·대규모 실계정 기록의 지연은 미검증이다. 최종 독립 리뷰는 대기 중이다.

| 후속 항목 | 확인한 상태 |
|---|---|
| F-008 · P2 OPEN | 합성 최근 6회의 같은 kg 기록만 두면 반복 범위 후보 1개, 70일 전 단위 미기재 기록을 더하면 0개였다. 오래된 불확실한 기록을 최근 추천에서 어느 시점에 분리할지 후속 정책 결정이 필요하다. |
| F-009 · P2 OPEN | 여섯 축을 계산하며 선택 적용은 기존 네 종류를 유지한다. 여섯 결과를 추천에 더 폭넓게 활용하는 정책은 후속 설계 대상이다. |
