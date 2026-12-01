# Job Search MCP v11 운영 가이드

## 처음 한 번

[터널 설치](../../README.md#최초-설치-macos) 후 `job-serch/`에서 [`./start.sh`](../../README.md#터널-시작과-업데이트)를 실행해 Mac의 `server.py`를 연결한다. 실행 프로필에는 Mac의 Python과 서버 경로를 설정한다. 서버가 실행될 때 쓰는 `JOB_SEARCH_DATA`의 기본값은 `~/.job-search-mcp`다.

```sh
mkdir -m 700 -p ~/Downloads/job-search-inputs
```

전용 폴더를 바꿀 때만 서버 시작 환경에 `JOB_SEARCH_INBOX`를 설정한다. 자신이 소유한 비공개 폴더를 사용한다. 기본 폴더와 서버 데이터 경로를 웹이나 다른 사용자에게 직접 공개하지 않는다. 터널에서 연결을 보호해야 하며 서버 자체에는 작업별 인증이나 다중 사용자 인가가 없다.

서버를 업데이트하면 재시작한 뒤 ChatGPT의 커스텀 MCP 연결에서 Refresh를 실행한다. 스킬 패키지도 설치 방식에 맞게 갱신한다. 새 채팅에서 `health_check`의 `diagnostics_version=11`, `inbox_protocol=local-inbox-v2`과 `inspect_input_folder`, `begin_inbox_pipeline`, `replay_pipeline`을 확인한다. [OpenAI 연결과 도구 갱신 문서](https://developers.openai.com/plugins/deploy/connect-chatgpt)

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

## Work의 최초 설정

기존 실행이 끝나고 당시 revision의 판정과 Outputs까지 확인한 뒤 전환한다. `~/.job-search-mcp`는 한 프로세스가 사용한다. 운영 검증을 분리하려면 별도의 비공개 `JOB_SEARCH_DATA` 및 전용 입력 폴더와 검증용 터널을 사용한다.

1. 기존 가상환경에 `python -m pip install -r job-serch/mcp_server/requirements.txt`로 의존성을 설치한다. 사용자 인증은 기존 OAuth 2.1 발행자에서 설정한다. OAuth access token은 RS256 서명, 이 서버의 canonical 리소스 audience, 운영자 subject와 승인된 scope를 포함해야 한다. 발행자는 ChatGPT가 요구하는 등록 방식과 리소스 지정을 지원해야 한다.
2. Mac의 프로세스 환경에 아래 항목을 설정한 뒤 `python job-serch/mcp_server/server.py --http`로 실행한다. HTTP는 `127.0.0.1:8787/mcp`에만 바인딩한다. 개발용 정적 Bearer 옵션은 로컬 계약 테스트에 사용한다.

   | 설정 | 값 |
   | --- | --- |
   | `JOB_SEARCH_OAUTH_ISSUER` | 발행자의 정확한 HTTPS issuer |
   | `JOB_SEARCH_OAUTH_JWKS_URL` | 발행자 공개 키의 HTTPS URL |
   | `JOB_SEARCH_OAUTH_RESOURCE` | ChatGPT의 터널 연결에서 사용하는 canonical MCP resource URI와 JWT audience |
   | `JOB_SEARCH_OAUTH_SUBJECT` | 이 서버에서 허용한 단일 사용자 subject |
   | `JOB_SEARCH_OAUTH_SCOPE` | 승인할 scope. 기본값 `job-search` |
   | `JOB_SEARCH_EVENT_CALLBACK_HOSTS` | 필요할 때 설정하는 확인된 callback 호스트의 쉼표 구분 목록 |
3. 기존 Secure MCP Tunnel 또는 권한 있는 검증용 프로필의 `mcp.server_urls`에서 main 채널을 `http://127.0.0.1:8787/mcp`로 연결한다. 기존 런타임 키는 터널 프로세스에서 사용한다. 터널 문서의 Streamable HTTP 및 OAuth 발견 흐름을 따른다. 같은 터널의 운영 프로세스와 시험 프로세스를 동시에 실행하지 않는다.
4. ChatGPT에서 같은 터널과 OAuth 연결을 구성하고 도구·이벤트를 Rescan 또는 Refresh한다. `health_check`에서 `diagnostics_version=11`, `events_transport_enabled=true`와 도구 24개를 확인하고 플러그인 상세에서 이벤트 5개를 확인한다. 패키지 스킬은 0.4.2을 사용한다. [OpenAI 연결 및 테스트](https://developers.openai.com/plugins/deploy/connect-chatgpt) · [Secure MCP Tunnel](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels) · [ChatGPT MCP 인증](https://developers.openai.com/plugins/build/auth)

## Work에서 실행

전용 폴더에 HTML을 저장하고, Work 웹 또는 데스크톱 Cloud에서 “전용 폴더를 분석하고 검토 준비 이후 자동으로 판정해 CSV를 전달해 줘”라고 요청한다. 최초 Work 실행에서 해당 Run에 대해 이벤트 구독과 후속 작업 승인을 설정한다. Work가 신청을 처리한 뒤 서버의 `review_subscription_active=true`를 확인하면 작업을 시작할 수 있다. 시작 전에 선택적으로 완료·실패 알림도 구독한다.

Notion 지문을 처음과 후속 작업에서 같은 방식으로 계산한다. 평가에 사용하는 승인된 속성 목록을 최초 Work 작업의 지시에 보존한다. 레코드의 `source`, `url`은 고정 식별자이고, `properties`에는 최초 작업에서 선언한 Notion 필드만 넣는다. 아래 코드는 같은 내용을 바탕으로 해시만 생성한다.

```python
import hashlib
import json

payload = {
    "applied": sorted(applied),
    "records": sorted(records, key=lambda row: (row["source"], row["url"])),
}
encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                     separators=(",", ":"), allow_nan=False).encode("utf-8")
notion_revision = hashlib.sha256(encoded).hexdigest()
```

콜백 수신이나 자동 평가 권한을 확인할 수 없으면 일반 시작·재개를 사용한다. 진행률은 `get_run_status.progress`, 상세 진단은 `get_execution_log.collector_diagnostics`에서 확인한다. `get_run_status.event_deliveries`는 구독별 전달 상태 집계이며 사용자가 결과를 수신했는지는 별도로 확인한다. `stalled=true`는 최근 행 기록이 5분 이상 없었다는 관측이다. 장시간 실행 중에는 Mac의 절전·네트워크 상태도 확인한다.

재해 복구, 멱등성, 실제 통합 확인 범위는 [v10 설계와 검증](../PIPELINE-V10.md)을 참고한다.

## 수집 성능과 기업 조사

기본 Collect는 공고 본문만 수집한다. 필요한 기업은 검증된 Run에서 명시한 row_id로 별도 조사한다. 진행률은 사이트별 처리 상태와 이번 시도의 캐시 재사용 건수를 함께 표시한다. CLI의 기업 조사, 프로파일링, 재개와 오프라인 벤치마크는 [수집 성능 보고서](../COLLECTOR-PERFORMANCE.md)를 참고한다.


## v11 평가 임대와 복구

`health_check.review_protocol=leased-review-v1`에서 평가 큐를 사용할 수 있다. 승인된 Notion 기준의 전체 조회와 지문 계산은 기존 스킬을 따른다. 새 Work Run에는 시작 전에 같은 Run ID로 `pipeline.review_ready`와 `review.continuation_ready`를 구독한다. 결과 전달을 승인했다면 `pipeline.completed`도 구독한다. 일반 채팅은 같은 평가 도구로 저장된 작업부터 이어갈 수 있다.

| 도구 | 계약 |
| --- | --- |
| `get_judgment_schema` | 각 판정·점수·근거의 공통 스키마와 예제 |
| `get_next_review_batch` | 미평가 행을 배정. 배치·임대·행·offset으로 큰 본문의 다음 페이지 조회 |
| `submit_review_batch` | 정상 판정 보존, 오류 행과 수정 정보 반환, 최종 행 이후 Outputs 예약 |
| `get_review_progress` | 저장·미평가·배정·실패·CSV 상태 읽기. 지원 호스트에서 대시보드 표시 |
| `resume_review` | 기존 기준으로 활성화·복구. `migrate=true`는 원본을 보존하고 검증된 연결 Run 생성 |

기존 17개 도구는 남아 있다. 평가 큐가 활성화된 Run의 판정은 해당 큐로 제출한다. `download_results`는 서버가 검증한 CSV의 정확한 바이트를 제공한다. ChatGPT의 사용자 다운로드 여부를 서버가 확인할 수 있는 신호는 없다.

`job-serch/start.sh` (루트 `start.sh`도 호환 지원)는 기존 stdio 방식의 `job-search` 프로필을 검사하고 시작한다. MCP 서버의 평가 SQLite와 복구 초기화는 기존 진입점에서 처리한다. OAuth를 설정한 HTTP 프로필은 위 Work 절차를 사용한다. [시작 옵션과 키체인 설정](../../README.md#터널-시작과-업데이트) · [v11 설계 및 검증](../EVALUATION-V11.md)

## 원클릭 실행 화면

`open_job_search`는 인수 없는 읽기 전용 MCP 도구로 Run을 생성하지 않고 `ui://job-search/launcher.html`을 연다. 사용자가 전체 분석 시작 버튼을 누르면 호스트의 `ui/message`로 전용 폴더 full 분석 지시를 전달한다. 중복 클릭을 차단하며 요청 전달 확인이 실패하면 자동 재전송하지 않는다. 인증된 읽기 전용 `get_notion_sources({})`를 포함해 총 24개 도구를 노출한다. 원클릭 요청, 일반 웹, Work 및 평가 재개는 같은 도구에서 `sources.applied`, `sources.criteria`, `sources.projects` UUID를 받아 Notion에서 조회한다. 설정 누락, 형식 오류, 파일 권한 오류는 각각 `NOTION_SOURCES_MISSING`, `NOTION_SOURCES_INVALID`, `NOTION_SOURCES_UNREADABLE`로 반환된다. Notion 원문 전송, 자동 migration, 실행 한도 우회는 하지 않는다. Work Events 및 실제 호스트 전달은 배포 후 검증한다.
