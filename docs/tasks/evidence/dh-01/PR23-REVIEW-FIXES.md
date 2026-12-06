# DH-01 · PR #23 독립 리뷰 수정 기록

독립 리뷰가 지적한 다섯 P1의 최초 검토 HEAD는 `bf17d0f071fd4d88c9bbd1ba4f0ccf2db906732a`다. 아래 상태는 구현자의 수정과 재현 결과다. 독립 리뷰어의 해결 판정은 최종 HEAD의 PR 리뷰에 기록한다.

| 기록 | 커밋 |
|---|---|
| 승인된 작업 기준 | `30fad41213161c1423c699efc0e4ad24055cdc1d` |
| 승인된 DH-01 명세·테스트 계약·매핑 | `c7ecc943a4bc8b716c963fc2e1890e6e33e479e9` |
| 합성 보호 테스트 픽스처를 바로잡은 테스트 전용 커밋 | `c801fa64556ecf0a6e7e010f78a2d74b371987ff` |
| P1 재현 테스트 전용 커밋 | `9899568d08d8dadd5c3152ea648dabf0d86d01fc` |
| P1-01~05 수정 커밋 | `d4ba160c3d10ba1b114aec63e14dd24a411d1ad7` |
| P1-04 실제 통합 기준 차이 추가 RED | `28a14e03a0e671ff6ff1d88a78d15c81135d0bef` |
| P1-04 통합 base·checkout 검증 보완 | `807c4d77e114bee4f4575061a3e717c23069f784` |
| 수정 시점 원격 main 통합 기준 | `0016c44fb617192aea665ab5b381f1ad82d94dde` |

## 누적 P1 기록

재현 테스트 파일은 `dev-harness/tests/test_review_fixes.py`다. 동일 입력의 수정 전후 결과를 기록했다.

| ID · 기준 | 발생 조건과 수정 전 관찰 | 수정과 재현 테스트 | 수정 후 |
|---|---|---|---|
| P1-01 · AC-3 | 합성 함수가 이미 2를 반환하는 신규 기능 테스트가 BASELINE_PASS였다. 1을 반환하는 보호 테스트도 지정 assertion에서 실패하면 RED였다. | `test_p1_01_reject_unexpected_baseline`에서 두 계약 각각에 verify-red와 verify-green을 실행한다. 각 TC·node의 승인 기대, 실제 call 결과와 일치한 assertion을 대조한다. | 2개 통과. 두 관문 모두 불일치를 INVALID_RED로 기록했다. |
| P1-02 · AC-3 | HTML 추출기만 수정하고 harness_self만 선언해도 GREEN이었다. start_mcp.py 변경에서 launcher도 빠졌다. | `test_p1_02_dependencies`, `test_p1_02_refuse_omitted_suite`. 런처·MCP·하네스의 실제 호출 관계와 두 Job Search workflow, Motivation/Pipeline 공유 입력을 기존 workflow 경로 조건과 연결했다. | 10개 통과. 추출기와 start_mcp.py는 3개 프로필을 요구한다. 누락된 계약은 실행 전에 실패한다. |
| P1-03 · AC-3 | 실제 합성 Git에서 A의 테스트를 B가 승인 후 이동했다. B는 GREEN이었지만 새 대체를 선언하지 않은 C가 A의 옛 nodeid 누락으로 실패했다. | `test_p1_03_approved_replacement_survives_followup`. 기준 커밋의 과거 계약과 현재 승인 계약에서 대체 이력을 읽고 최종 필수 nodeid의 통과를 검사한다. | B와 C 모두 GREEN. C에서 B의 후속 노드를 승인 없이 삭제하면 실패했다. |
| P1-04 · AC-4 | 성공 job 및 승인 리뷰가 있는 합성 PR에서 산출물이 없거나 다른 계약이어도 PASS였다. | `test_p1_04_review_requires_current_ci_artifact`. 실제 Git과 메모리 ZIP을 사용하고 GitHub 응답을 대역으로 제공한다. 현재 run·attempt, GitHub digest, 작업명/ID, base/spec/tests/head, 통합 base, TC와 실행별 노드·결과를 독립 재생과 대조한다. | 동일 계약 1개 PASS. 누락·다른 계약·다른 실행·손상 digest·불완전 사례 등 12개는 NEEDS_VERIFICATION. 아래 통합 기준 추가 사례 3개로 실제 checkout 식별도 검증했다. |
| P1-05 · AC-5 | 도입 이전에 열린 합성 PR의 HEAD에 하네스가 없으면 경로가 없는 자체 테스트를 실행해 종료 코드 1을 반환했다. | `test_p1_05_legacy_head_without_harness`. 기존 PR의 개설 시각과 도입 PR의 병합 시각을 판정한 뒤 해당 HEAD의 Git 저장소로 CI 진입점을 실행한다. | NOT_APPLICABLE, 종료 0. workflow에서도 하네스 이미지 준비·실행·산출물 단계를 건너뛴다. 기존 제품 및 보안 workflow는 각자 실행된다. |

## 실행 증거

- 구현 전 재현 파일을 기존 하네스에서 실행한 결과는 **25 failed, 2 passed**였다. 통과한 대조군은 하네스 자체 경로의 영향 프로필과 정상 CI 산출물 입력이다.
- 1차 수정 후 `python -m pytest -q dev-harness/tests`는 **48 passed**였다. 이후 실제 GitHub 실행에서 PR 이벤트 base와 테스트용 merge의 첫 부모가 달랐다. 같은 조건을 합성 Git 이력으로 재현한 3개가 모두 RED였다. 올바른 통합 커밋은 통과하고 이전 통합 base 또는 잘못된 checkout은 거절하도록 수정했다. 최종 하네스 **51 passed**는 기존 21개와 신규 재현 30개를 포함한다.
- `verify-green`은 명세의 TC-1에 BASELINE_PASS, TC-2~12에 RED를 재생했다. 1차 수정 커밋의 하네스 48개, 보안 6개가 통과했다. 기준에서 수집한 보안 6개 모두 보존됐고 `missing=[]`였다.
- `python -m unittest discover -s security` 6개, `./scripts/security-check.sh` 기본 모드, PR 커밋 범위 Gitleaks 및 `git diff --check`가 통과했다.
- 부트스트랩 당시 테스트 전용 커밋은 `989ddec0b917a62bc4da3eb798d792acba3e54c7`였다. 기존 `test_baseline`이 성공을 기대한 합성 보호 테스트에 신규 기능 기대값을 지정한 오류를 바로잡았다. 승인 명세의 직계 자식인 새 테스트 커밋에서 제품 파일 없이 pytest를 실행해 **12 failed, 1 passed**를 확인했다. 두 테스트 커밋 모두 PR 이력에 보존했다.
- `git merge-tree --write-tree origin/main HEAD`의 통합 트리에서 `workout-mcp/`, `docs/AGENT_ROLES.md`, `docs/tasks/agent-roles.md`를 최신 main과 비교했다. 차이는 0개이고 통합 AGENTS.md에는 #24 역할 문서와 DH-01 정책 참조가 모두 있다. GitHub의 최종 HEAD·통합 커밋·실제 CI run·artifact는 PR 본문에 기록한다.

## 재현

P1 RED 전용 커밋에서 아래 첫 명령을 실행하고 수정 커밋에서 동일한 명령을 다시 실행한다. 전체 검증은 두 번째 명령과 README의 고정 SHA 명령을 사용한다.

```bash
python -m pytest -q dev-harness/tests/test_review_fixes.py
python -m pytest -q dev-harness/tests
```

[하네스 실행 방법](../../../../dev-harness/README.md) · [Draft PR #23](https://github.com/hos0ek71/my_skills/pull/23)
