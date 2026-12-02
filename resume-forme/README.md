# 지원서 작성 스킬

## 프로젝트 소개

채용공고 한 건에 맞춰 자기소개서를 작성하고 이력서와 함께 제출 전 검토하는 로컬 스킬 모음이다. 공고·회사에서 확인한 사실과 지원자의 프로젝트 경험을 연결하고, 작성 단계에서 근거를 남겨 최종 문서의 주장을 다시 확인할 수 있게 한다.

## 핵심 기능

| 기능 | 구현 |
| --- | --- |
| [Job Pipeline](job_pipeline/SKILL.md) | 공고 조사부터 팩트체크와 서류 조립까지 진행하고 이력서와 자기소개서를 별도의 DOCX로 만든다. |
| [지원동기 맞춤 작성](tailor_cover_letter/SKILL.md) | 회사의 사업과 직무 요구를 조사하고 기존 지원동기 초안을 실제 프로젝트 경험에 맞춰 다듬는다. |
| [자기소개서 작성 및 첨삭](cover-letter/SKILL.md) | 경험을 구조화하고 문항에 맞춰 작성하거나 첨삭한다. |
| [지원서류 통합 검토](review/SKILL.md) | 이력서, 자기소개서, 포트폴리오 등의 일관성과 제출 전 점검 항목을 확인한다. |

기술 스택은 Markdown 스킬과 작업 명세, Claude Code 코디네이터, Orca 또는 herdr의 Codex CLI 워커다. Notion과 GitHub는 사실 확인에 사용하고, 산출물은 Markdown과 DOCX로 저장한다. 일부 스킬의 Bash 프리앰블과 방어맵은 JobStack 런타임을 사용한다.

## 시스템 아키텍처

```mermaid
flowchart LR
    User["공고 URL · 원본 DOCX"] --> Coordinator["T0 사전 점검 · 로컬 코디네이터"]
    Coordinator --> Backend["Orca 또는 herdr · Codex 워커"]
    Backend --> T1["T1 공고·회사 조사"]
    Backend --> T2["T2 Notion 근거 팩"]
    T1 --> T3["T3 소재 배분 · 초안"]
    T2 --> T3
    T3 --> T4["T4 문안 다듬기"]
    T4 --> T5["T5 별도 워커의 팩트체크"]
    T5 --> T6["T6 문서 조립 · 통합 점검"]
    T6 --> Output["이력서 DOCX · 자기소개서 DOCX · 점검 보고서"]
```

코디네이터는 회사 폴더에 단계별 작업 명세를 만든다. T1과 T2는 병렬로 조사하고, 이후 각 워커는 앞 단계의 조사·초안·점검 파일을 다음 단계에 넘긴다. Orca는 Task 의존성과 완료 통지를 관리하며, herdr에서는 코디네이터가 같은 의존성을 상태표로 관리한다. T5는 작성 작업과 분리된 Codex 워커가 공고, Notion 근거, GitHub PR·커밋과 원본 문서를 대조한다. [작업별 입력과 산출물](job_pipeline/references/task-specs.md) · [herdr 실행 절차](job_pipeline/references/backend-herdr.md)

## 저장소 구성

```text
resume-forme/
├── job_pipeline/
│   ├── SKILL.md
│   └── references/
│       ├── backend-herdr.md
│       ├── motivation-guide.md
│       └── task-specs.md
├── tailor_cover_letter/
│   └── SKILL.md
├── cover-letter/
│   ├── SKILL.md
│   ├── references/
│   └── scripts/preamble.sh
├── review/
│   ├── SKILL.md
│   ├── references/
│   └── scripts/preamble.sh
├── jobstack
└── LICENSE.jobstack
```

| 경로 | 역할 |
| --- | --- |
| `job_pipeline/` | 실행 백엔드 선택, 작업 의존성, 회사별 산출물과 검증 규칙을 정의한다. |
| `tailor_cover_letter/`, `cover-letter/` | 공고·회사 조사, 지원동기 초안, 경험 배치와 문안 다듬기를 다룬다. |
| `review/` | 여러 지원서류의 사실·표현 일관성과 제출 전 점검을 다룬다. |
| `jobstack`, `LICENSE.jobstack` | 기존 JobStack의 Git 링크와 라이선스다. 런타임 가용성은 실제 실행 환경에서 확인한다. |

## 최초 설치

1. 코디네이터가 `job_pipeline`, `tailor_cover_letter`, `cover-letter`, `review` 스킬과 각 `references/`를 읽을 수 있게 준비한다. `job_pipeline` 안의 일부 지침은 `${HOME}/.claude/skills/job_pipeline/`에 있는 가이드를 참조하므로 로컬 스킬과 참조 문서를 함께 설치한다.
2. Orca 터미널 또는 herdr pane에 Claude Code를 준비하고, Codex CLI와 `gh`를 설치해 로그인한다. 코디네이터는 Notion 프로젝트 경험과 취업 기준의 읽기 권한을, 팩트체크 워커는 필요한 GitHub 근거의 읽기 권한을 확인한다.
3. 지원 작업 폴더, 기존 이력서 DOCX, 원본 자기소개서 DOCX를 준비한다. Orca는 지원 작업 폴더가 포함된 워크스페이스를 사용하고, herdr는 회사 폴더를 워커의 작업 위치로 사용한다. Bash 프리앰블·JobStack 상태 또는 방어맵을 쓰는 단계는 설치된 런타임 경로를 확인한다. [사전 점검](job_pipeline/SKILL.md#0단계-사전-점검-하나라도-실패하면-실행하지-않고-사용자에게-알린다) · [JobStack 정책](cover-letter/references/guardrails.md)

```sh
codex login status
gh auth status
```

## 터널 시작

**해당 없음.** 코디네이터와 워커는 로컬 세션에서 실행한다. Orca에서는 워크스페이스 터미널을 열고 런타임의 실행 가이드를 확인한다. herdr에서는 pane을 열고 실행기 상태와 Codex 지원 여부를 확인한다. 실행기·스킬 갱신과 세션 종료는 사용 중인 로컬 호스트의 절차를 따른다. [Orca와 herdr 분기](job_pipeline/SKILL.md#백엔드-orca--herdr) · [herdr 상태와 정리](job_pipeline/references/backend-herdr.md)

## 매번 실행

1. 지원 작업 세션에서 공고 URL, 기본 이력서, 필요한 경우 별도 자기소개서 경로를 지정한다. 원본 자기소개서는 지정 파일, 기본 이력서의 자기소개서 부분 또는 미리 준비한 확정본 순으로 확인한다.
2. 코디네이터가 회사 폴더를 만들고 조사, 초안, 교차 팩트체크, 조립을 진행한다. 원문 사실을 바꾸거나 삭제해야 하면 사용자가 결정한다.
3. 별도로 생성한 두 DOCX와 점검 보고서를 열고, 전체 페이지의 내용과 서식을 확인한 뒤 직접 제출한다. 단독 첨삭이나 서류 일관성 점검은 용도에 맞는 스킬을 사용한다. [실행 및 최종 보고](job_pipeline/SKILL.md#4단계-최종-보고-모든-task가-끝났을-때)

코디네이터 세션에서 입력하는 예시다.

```text
/job_pipeline https://careers.example.com/postings/123 --backend orca --resume ./resume.docx --cover ./cover.docx
```

## Work 실행

**전용 실행 경로 미지원.** 이 로컬 파이프라인의 작업 상태와 후속 실행은 Orca 또는 herdr가 관리한다. ChatGPT에서 실행하는 별도 Job Pipeline 플러그인은 활성 대화에서 이미 연결된 도구와 승인된 자료를 사용한다. 채팅에서는 공고와 Notion 경험을 바탕으로 지원동기만 작성하는 별도 플러그인도 사용할 수 있다. 현재 대화의 실행과 후속 이벤트를 이용한 Work 실행은 검증 범위가 다르며, 이 로컬 파이프라인의 Work 이벤트 및 자동 재개 검증 기록은 확인되지 않았다. [ChatGPT Job Pipeline](../plugins/chatgpt-job-pipeline/README.md) · [회사별 지원동기](../plugins/chatgpt-job-motivation/README.md)

## 데이터 저장 구조

| 단계 | 데이터와 저장 위치 |
| --- | --- |
| 입력 | 공고 URL, 원본 이력서·자기소개서 DOCX, 읽기 권한을 받은 Notion·GitHub 근거를 사용한다. 원본 문서는 그대로 보관한다. |
| 중간 | 회사 폴더의 `.pipeline/`에 `T1.md`~`T6.md` 작업 명세와 조립 자료를 둔다. herdr는 별도 상태표와 `.pipeline/status/`를 쓴다. `01_회사조사.md`, `02_근거팩.md`, 소재 배분, 지원동기 초안, `05_팩트체크.md`를 단계별로 쓴다. |
| 결과 | `이력서({COMPANY}).docx`, `자기소개서({COMPANY}).docx`, `06_서류점검.md`, `00_파이프라인_요약.md`를 회사 폴더에 둔다. Notion에 남길 후보는 `99_Notion기록후보.md`에 보관한다. |

이력서 사본에는 상단 지원동기 2~3문장을 반영하고, 자기소개서 문서는 지원동기·입사 후 포부를 포함한 네 항목으로 구성한다. 세부 파일 이름과 단계별 완료 조건은 작업 명세를 따른다. [산출물 명세](job_pipeline/references/task-specs.md)

## 검증 결과

구현 확인 기준은 `18f39d2d7c3b1e40fa58050ac2d792b632593f3f`다.

| 구분 | 확인 결과 |
| --- | --- |
| 기준 브랜치 CI | 해당 SHA에서 이 로컬 Orca·herdr 전 과정을 검증한 CI 기록은 확인되지 않았다. |
| 과거 어댑터 CI | `2a71fd928b4f7d62d32c3b50a10c1c5e15e43eeb`에서 별도 ChatGPT Job Pipeline의 오프라인 회귀 단계가 통과했다. [어댑터 CI](https://github.com/hos0ek71/my_skills/actions/runs/46599926835) |
| 이번 로컬 검사 | 스킬·작업 명세·참조 문서와 README를 대조했다. README 목차·링크·Mermaid 검사 기록은 작업 PR에서 확인할 수 있다. |
| 미검증 | 실제 공고, 승인된 Notion 자료와 원본 DOCX를 사용한 Orca·herdr 전체 실행 및 최종 Word 페이지 검토는 이 작업의 실행 범위 밖이다. |

## 보안 및 한계

- 워커는 Notion을 읽기 전용으로 사용한다. 코디네이터는 사용자가 승인한 기록만 이후에 반영한다. 제출 및 메시지 발송은 사용자가 직접 한다.
- 원본 지원 서류는 별도 보존한다. 이력서 사본의 지정 지원동기 칸만 회사에 맞춰 바꾸며 핵심역량은 사용자 작성 영역으로 둔다. 서류와 근거는 비공개 작업 폴더에 보관한다.
- T5는 별도 워커가 작성 단계의 파일을 검토한다. 같은 Codex 계열을 사용하므로 모델 자체를 교차 검증하는 방식에는 한계가 있다. 확인하지 못한 주장은 점검 보고서에 남긴다.
- 최종 품질은 회사 자료·근거에 대한 접근과 사용자 검토에 의존한다. Word에서 항목과 문단의 누락, 페이지 흐름과 서식을 직접 확인한다. [코디네이터 규칙](job_pipeline/SKILL.md#절대-규칙-코디네이터와-모든-워커) · [서류 검토 스킬](review/SKILL.md)

## 개발 로드맵

| 상태 | 내용 |
| --- | --- |
| 구현 완료 | 공고·근거 조사, Orca·herdr 실행 명세, 초안과 다듬기, 별도 워커의 사실 검토, 이력서·자기소개서 DOCX 분리 규칙이 스킬에 정의되어 있다. |
| 승인된 계획 | 기준 커밋에서 별도 승인된 후속 기능 계획을 확인하지 못했다. |
| 미확정 제안 | 기준 커밋에서 문서화된 별도 기능 제안을 확인하지 못했다. Orca·herdr 전체 실행 검증은 위 검증 범위를 참고한다. |
