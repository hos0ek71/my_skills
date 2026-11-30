# Job Search MCP v9 운영 가이드

## 처음 한 번

기존 [터널 설치와 실행 절차](../../README.md#최초-설치-macos)로 Mac의 `server.py`를 연결한다. 실행 프로필에는 Mac의 Python과 서버 경로를 설정한다. 서버가 실행될 때 쓰는 `JOB_SEARCH_DATA`의 기본값은 `~/.job-search-mcp`다.

```sh
mkdir -m 700 -p ~/Downloads/job-search-inputs
```

전용 폴더를 바꿀 때만 서버 시작 환경에 `JOB_SEARCH_INBOX`를 설정한다. 자신이 소유한 비공개 폴더를 사용한다. 기본 폴더와 서버 데이터 경로를 웹이나 다른 사용자에게 직접 공개하지 않는다. 터널에서 연결을 보호해야 하며 서버 자체에는 작업별 인증이나 다중 사용자 인가가 없다.

서버를 업데이트하면 재시작한 뒤 ChatGPT의 커스텀 MCP 연결에서 Refresh를 실행한다. 스킬 패키지도 설치 방식에 맞게 갱신한다. 새 채팅에서 `health_check`의 `diagnostics_version=9`, `inbox_protocol=local-inbox-v2`과 `inspect_input_folder`, `begin_inbox_pipeline`, `replay_pipeline`을 확인한다. [OpenAI 연결과 도구 갱신 문서](https://developers.openai.com/plugins/deploy/connect-chatgpt)

## 매번 실행

1. 전용 폴더에 검색 결과가 렌더링된 페이지를 HTML로 저장한다. 폴더 바로 아래의 `.html`, `.htm`만 읽는다.
2. ChatGPT에서 Job Search MCP와 채용공고 검색 스킬을 호출한다. 예를 들어 “전용 폴더의 채용공고를 분석해 줘”라고 요청한다.

기본값인 `mode=full`은 현재 폴더의 전체 HTML을 하나의 스냅샷으로 처리한다. 1~5쪽 중 3쪽이 바뀌거나 한 쪽이 빠져도 현재 폴더의 전체 입력이 대상이다. 동일한 파일 내용은 SHA-256으로 중복을 제거한다. 동일한 스냅샷의 Run이 있으면 상태를 확인해 이어간다. 완료 기록과 실패 기록도 다시 확인할 수 있다.

신규 파일만 처리하고 싶다면 “이전에 완료한 파일은 빼고 증분 분석해 줘”라고 요청한다. `mode=incremental`은 완료 Run이 있는 SHA-256만 제외한다. 실패 및 일부 완료 파일은 성공 처리로 집계하지 않는다. 이전 실패 Run과 선택한 전체 입력이 일치하면 상태를 이어서 확인하고, 필요한 경우 `replay_pipeline`을 사용한다. 이전 Run과 범위가 달라 신규로 처리하면 해당 파일을 포함한다.

파일 저장 중에는 임시 확장자, 최소 3초 경과 여부, 파일 읽기 전후와 폴더 훑기가 끝난 시점의 inode·크기·변경 시각을 검사한다. 스냅샷이 진행 중인 다른 작업과 겹치면 먼저 작업을 식별한다. `inspect_input_folder`의 `unique_files`는 폴더 전체, `selected_files`는 이번 실행 대상, `new_files`는 완료 Run 기록이 없는 입력의 개수다.

첨부 HTML은 `begin_pipeline`으로, 사용자 수동 스냅샷은 `stage_inputs.py`와 `begin_local_pipeline`으로 계속 실행할 수 있다. 첨부의 허용 호스트와 기존 staged batch의 24시간 만료 정책은 유지한다. 스테이징 폴더를 정리하는 명령은 운영자가 명시적으로 실행한다.

## MCP 계약

| 도구 | 동작 |
| --- | --- |
| `inspect_input_folder(mode?)` | 입력 범위와 일치하는 Run 확인 |
| `begin_inbox_pipeline(applied, notion_scope, wait_seconds?, mode?)` | 선택한 범위의 HTML 스냅샷을 만들고 Build → Collect → Pack 시작 |
| `begin_pipeline(files, applied, notion_scope, wait_seconds?)` | 호스트의 실제 첨부 객체로 새 실행 시작 |
| `begin_local_pipeline(batch_id, applied, notion_scope, wait_seconds?)` | 기존 수동 staged batch 방식 |
| `advance_pipeline(run_id, judgments?, wait_seconds?, merge_judgments?)` | 상태 기반 대기, 복구, 판정 검증 및 최종 결과 메타데이터 |
| `replay_pipeline(run_id, applied?, notion_scope?, wait_seconds?)` | 기존 입력 무결성 검증 후 연결 Run 생성 또는 재사용 |
| `health_check()`, `list_runs()` | 버전·환경과 복구 가능한 Run 목록 |
| `get_run_status`, `get_execution_log`, `get_review_batches` | 단계별 상태, 마스킹한 로그, 검토 배치 |
| `upload_inputs`, `start_pipeline`, `resume_pipeline` | 기존 분리 호출 및 검증된 단계 재개 |
| `validate_judgments`, `finalize_pipeline`, `download_results` | 기존 판정 검증, 산출물 생성 및 다운로드 |

Notion 조회는 사용자 권한이 있는 ChatGPT 연결에서 수행한다. 서버는 지원 회사 이름 배열과 세 자료의 실제 조회 건수를 받으며 읽은 범위가 빠진 요청을 거절한다. 클라이언트는 전체 사용자 컨텍스트와 평가에 적용한 기준 범위의 조회 건수를 각각 기록한다. 실제 조회는 연결된 클라이언트가 검증한다. 작업 시간이 긴 경우 다음 채팅에서도 동일 Run을 재개할 수 있다. MCP 결과가 도착해도 서버가 ChatGPT의 후속 AI 호출을 강제할 수는 없다.

## 상태와 복구

- `harness.extraction.files`에서 정상, 확인된 0건, 구조 미지원, 동적 콘텐츠 미저장 징후, 형식 오류, 필수 필드 누락, 파싱 예외를 확인한다. 일부 실패 시 검증된 행을 이어서 처리한다. 관찰 범위 안의 페이지 공백이나 미처리 입력이 있으면 최종 결과는 `partial`이다. 검증 대상이 전혀 없으면 Build가 실패한다.
- `awaiting_judgments`에서 검토 배치를 읽고 판정을 제출한다. 큰 작업은 `merge_judgments=true`로 검증된 묶음을 저장하고 누락된 행이 없을 때 종료한다. 검증 실패는 동일 Run에 수정 제출한다. 검증된 0건은 빈 판정을 자동 제출한다.
- 동일 스크립트와 아티팩트 해시가 유지된 Collect, Pack의 실패 또는 중단은 같은 Run에서 각각 한 번 재시도한다. 실패한 Collect에서 봉인한 체크포인트의 성공 자료는 재사용한다. 강제 종료로 체크포인트가 봉인되지 않았으면 기존 파일을 보관하고 검증된 Build부터 Collect를 다시 시작한다.
- 스크립트 해시가 달라졌거나 Build가 실패했으면 원인을 해결한 뒤 `replay_pipeline`을 사용한다. 변경된 HTML은 입력 폴더에서 새 스냅샷으로 받는다. 연결 Run은 `parent_run`을 기록하고 기존 Run의 파일과 manifest를 보존한다. 기존 Notion 범위를 대체할 때는 회사 배열과 조회 건수를 함께 넘긴다.
- Outputs에서 오류가 났으면 같은 스크립트·입력·산출물 조건에서 전체 판정을 다시 제출한다. 네트워크 차단이나 이미지 공고를 확인할 수 없으면 그 제한을 유지한다.

## 결과 파일

Mac에서 `~/.job-search-mcp/<run_id>/work/`의 순위·근거 CSV를 열 수 있다. `download_results`는 원본 바이트를 base64 페이지로 반환한다. 페이지를 순서대로 연결한 뒤 같은 바이트 길이, SHA-256, 헤더 및 행 수를 실제 확인해야 한다. 다운로드를 보조할 수 있는 ChatGPT 실행 도구가 제공될 때만 채팅 파일 링크를 생성한다. 결과 생성과 링크 전달 여부는 각각 확인한다.

입력은 파일당 12 MiB, 총 64 MiB, 최대 30개다. 큐는 한 번에 한 Run을 처리한다. 저장된 작업은 최대 20개이며 필요할 때 운영자가 확인하고 정리한다. 기존 타임아웃, 이동 검증 및 사설 IP 차단을 포함한 상세 보안 정책과 검증 기록은 [연구 보고서](../PIPELINE-V9.md)를 참고한다.
