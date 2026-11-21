# herdr 백엔드 실행 절차

SKILL.md 1~3단계를 herdr로 실행할 때 이 문서를 따른다. 절대 규칙·Task 명세·DAG 모양은 Orca와 같고, **"누가 DAG를 들고 있고 워커가 어떻게 보고하는가"만 다르다.**

명령 문법은 설치된 바이너리가 기준이다. 처음 한 번 `herdr --skill`과 `herdr agent`, `herdr pane`, `herdr tab` 출력을 읽고, 이 문서와 다르면 바이너리를 따른다. 맨 `herdr`(인자 없음)는 TUI를 띄우므로 실행하지 않는다.

## Orca와 다른 점 (코디네이터가 대신 하는 일)

| 역할 | Orca | herdr (이 문서) |
|---|---|---|
| DAG·의존성 | `task-create --deps`로 Orca가 관리 | 코디네이터가 `{DIR}/.pipeline/herdr-state.md` 표로 관리 |
| 워커 시작 | `worker-start --agent codex` | 탭·pane을 만들고 `herdr agent start <이름> --kind codex --pane <id>` |
| 일 전달 | spec 파일을 Orca가 프리앰블과 함께 전달 | `herdr agent prompt`로 "spec 파일을 읽고 하라"는 짧은 지시 |
| 완료 보고 | `worker_done` | 워커가 `{DIR}/.pipeline/status/T<n>.md` 작성(STATUS: done/failed) |
| 워커 질문 | `ask` → 코디네이터 `reply` | 워커가 상태 파일에 STATUS: question을 쓰고 턴 종료 → 코디네이터가 `agent prompt`로 답 |
| 코디네이터 깨우기 | Orca가 깨움 | 백그라운드 Bash로 돌린 `herdr agent wait`가 끝나면 하네스가 깨움 |
| 완료 판단 | worker_done 내용 | 에이전트 상태(idle/done)는 "턴이 끝났다"만 뜻한다. **반드시 상태 파일로 판단한다** |
| 에이전트 확인 | 시작 receipt | `herdr agent get <이름>`의 kind가 codex인지 |

## 0단계 추가 점검 (herdr)
1. `test "${HERDR_ENV:-}" = 1` — 실패하면 herdr 밖이다. 멈추고 알린다.
2. `herdr status` — server `running`, `endpoint_compatible: yes`. 아니면 멈추고 알린다. 서버를 멈추거나 업데이트하지 않는다.
3. `herdr agent` 출력의 kinds에 `codex`가 있어야 한다.
4. `herdr agent list`로 `jp-t1`~`jp-t6` 이름이 이미 쓰이고 있는지 본다. 있으면 이전 실행의 잔여물이다. 닫지 말고 사용자에게 알린다(이름 접두사를 `jp2-`처럼 바꿔 진행해도 되는지 묻는다).
5. Codex가 `{DIR}` 상위(`/home/example-user/Desktop`)를 신뢰 폴더로 갖고 있는지 본다(`~/.codex/config.toml`의 `trust_level = "trusted"`). 없으면 시작 때 신뢰 확인 창이 떠 `blocked`가 된다.

## 1단계: 상태판과 배치 만들기
1. Task 명세는 Orca와 똑같이 `{DIR}/.pipeline/T1.md` … `T6.md`로 만든다. `{BACKEND}`는 `herdr`로 채운다.
2. `mkdir -p {DIR}/.pipeline/status`
3. 상태판 `{DIR}/.pipeline/herdr-state.md`를 만든다. 코디네이터만 쓴다.

   ```text
   | Task | deps | 에이전트 | pane | 상태 |
   |---|---|---|---|---|
   | T1 | - | jp-t1 | | 대기 |
   | T2 | - | jp-t2 | | 대기 |
   | T3 | T1,T2 | jp-t3 | | 대기 |
   | T4 | T3 | jp-t4 | | 대기 |
   | T5 | T4 | jp-t5 | | 대기 |
   | T6 | T5 | jp-t6 | | 대기 |
   ```
   상태 값: 대기 / 실행 / 질문 / 완료 / 실패.
4. 워커 전용 탭을 하나 만든다(코디네이터 pane을 좁히지 않기 위해서다. 이 스킬이 명시적으로 요구하는 배치다).

   ```bash
   herdr tab create --workspace "$HERDR_WORKSPACE_ID" --cwd "{DIR}" --label "job:{COMPANY}" --no-focus
   ```
   응답의 `.result.tab.tab_id`와 `.result.root_pane.pane_id`를 상태판 아래에 적는다. root pane은 T1이 쓴다.
5. ID는 항상 JSON 응답에서 읽는다. 예시 ID를 추측해 쓰지 않는다.

## 2단계: 준비된 Task 시작
상태판에서 deps가 모두 "완료"인 "대기" Task를 모두 시작한다(처음에는 T1·T2를 동시에).

1. **pane 확보**: 첫 Task는 탭의 root pane. 그 밖에는 같은 탭의 pane을 나눈다.

   ```bash
   herdr pane split <탭 안의 기존 pane> --direction right --cwd "{DIR}" --no-focus
   ```
   `herdr pane layout --pane <id>`로 보고 넓으면 right, 좁거나 길면 down. 같은 방향으로 계속 나누지 않는다. 새 ID는 `.result.pane.pane_id`.
2. **Codex 시작** (pane이 셸 프롬프트 상태여야 한다):

   ```bash
   herdr agent start jp-t1 --kind codex --pane <pane-id> --timeout 60000 -- \
     -C "{DIR}" --search -c sandbox_workspace_write.network_access=true
   ```
   - `--search`: T1 공고·회사 조사용 웹 검색. `network_access=true`: T1의 curl, T5의 `gh` 조회용.
   - 승인 정책은 사용자의 Codex 기본값(on-request + auto_review)을 그대로 쓴다. `--dangerously-bypass-approvals-and-sandbox`는 쓰지 않는다.
   - `agent_not_ready`(시작 중 blocked)면 `herdr agent read jp-t1 --source recent-unwrapped --lines 80`으로 화면을 보고, 무엇을 묻는지 사용자에게 알린 뒤 답한다. 대신 승인하지 않는다.
3. **에이전트 확인**: `herdr agent get jp-t1`의 kind가 `codex`인지 본다. 아니면 그 Task를 시작하지 않고 사용자에게 알린다.
4. **일 전달**: 명세를 붙여 넣지 않고 경로만 준다(긴 붙여넣기 실패 방지).

   ```bash
   herdr agent prompt jp-t1 "<워커 지시문>" --wait --timeout 5400000
   ```
   이 명령은 **Bash `run_in_background: true`로** 실행한다. 끝나면(워커 턴 종료·blocked·타임아웃) 하네스가 코디네이터를 깨운다. Task마다 백그라운드 명령 하나다. T1·T2는 두 개를 같은 응답에서 동시에 띄운다.

   워커 지시문(`{n}`만 바꾼다):

   ```text
   너는 job_pipeline의 herdr 워커 T{n}이다. {DIR}/.pipeline/T{n}.md 를 처음부터 끝까지 읽고 그대로 수행하라.
   보고는 Orca 명령(worker_done·ask)이 아니라 파일로 한다: {DIR}/.pipeline/status/T{n}.md
   - 끝나면 첫 줄 "STATUS: done", 이어서 산출 파일 경로·핵심 결과 3줄·남은 위험.
   - 실패면 "STATUS: failed", 실패 이유와 부분 결과 경로.
   - 코디네이터에게 물을 것이 있으면 "STATUS: question" 아래 번호 붙인 질문을 쓰고, 하던 일을 그 자리에서 멈춘 채 턴을 끝내라. 답은 다음 프롬프트로 온다. 답을 받으면 상태 파일을 덮어쓰고 이어서 하라.
   상태 파일 외에 채팅으로 사용자에게 질문하지 마라.
   ```
5. 상태판을 "실행"으로 바꾸고 pane ID를 적은 뒤 **턴을 끝낸다.** 포그라운드에서 기다리거나 폴링 루프를 돌리지 않는다.

## 3단계: 깨어났을 때 (백그라운드 명령 종료 알림)
1. 어느 워커의 명령이 끝났는지 확인하고 `herdr agent get jp-t<n>`으로 상태를 본다.
2. 판단은 상태 파일 `{DIR}/.pipeline/status/T<n>.md` 첫 줄로 한다.
   - **done**: 상태판 "완료". 2단계로 돌아가 새로 준비된 Task를 시작한다.
   - **failed**: 상태판 "실패". 완료로 바꾸지 않는다. 다시 시킬지는 SKILL.md 실패 처리를 따른다.
   - **question**: SKILL.md 3단계 question 규칙으로 처리한다. 명세·규칙으로 답이 정해지면 바로 답하고, 사용자 결정이면 모아 둔다(막히면 바로 묻는다). 답은 다음처럼 백그라운드로 보낸다.
     `herdr agent prompt jp-t<n> "코디네이터 답: 1) … 2) … 이어서 진행하라." --wait --timeout 5400000`
   - **파일 없음 + 에이전트 idle/done**: 워커가 보고 없이 턴을 끝낸 것이다. `herdr agent read jp-t<n> --source recent-unwrapped --lines 150`으로 마지막 응답을 읽는다. 채팅으로 질문했으면 question처럼 처리하고, 중간에 멈췄으면 "상태 파일 규칙대로 이어서 끝내라"를 백그라운드로 보낸다. 같은 Task에서 두 번 연속이면 사용자에게 알린다.
   - **blocked**: Codex가 승인·질문 창을 띄운 것이다. `agent read`로 화면을 보고 사용자에게 무엇을 승인하는지 알린 뒤, 사용자가 정한 대로 `herdr agent send-keys`로 답한다. 대신 승인하지 않는다.
   - **timeout / agent_prompt_stalled**: 전달 실패를 단정하지 않는다. `agent get`·`agent read`로 확인하고, 일하는 중이면 `herdr agent wait jp-t<n> --timeout 5400000`를 백그라운드로 다시 건다. 같은 지시를 그대로 다시 보내지 않는다.
3. **T5 → T4 수정 루프** (SKILL.md 3단계와 같은 규칙):
   - `herdr agent prompt jp-t4 "05_팩트체크.md 의 다음 문장을 고쳐라: … 고친 뒤 status/T4.md 를 STATUS: done 으로 덮어써라." --wait …` (백그라운드)
   - 끝나면 `herdr agent prompt jp-t5 "04_자기소개서.md 의 다음 문장만 다시 검사해 05_팩트체크.md 에 반영하라: …" --wait …` (백그라운드)
   - 그래서 T4·T5 pane은 T6이 끝날 때까지 닫지 않는다.
4. 상태판을 갱신하고 턴을 끝낸다.

## pane 정리
- 코디네이터가 만든 pane만 닫는다(`herdr pane close <id>`). 사용자 pane·다른 탭은 건드리지 않는다.
- T1·T2는 T3가 완료되면, T3는 T4가 완료되면 닫아도 된다(질문이 남아 있지 않을 때).
- T4·T5·T6과 워커 탭은 4단계 보고까지 남겨 둔다. 보고 끝에 "워커 탭(job:{COMPANY})을 닫을까요?"를 Notion 기록 질문과 함께 묻고, 승인하면 `herdr tab close <tab_id>`.
- `herdr server stop`, 메인 herdr 프로세스 종료, `workspace close --group`은 하지 않는다.

## 한계 (최종 보고에 적는다)
- herdr는 Task·의존성·보고 프로토콜이 없다. DAG 진행과 완료 판정은 코디네이터의 상태판과 워커가 쓴 상태 파일에 의존한다.
- 에이전트 상태 idle/done은 턴 종료일 뿐 작업 완료의 증거가 아니다.
- 작성과 팩트체크가 같은 Codex 모델이라는 한계는 Orca와 같다.
