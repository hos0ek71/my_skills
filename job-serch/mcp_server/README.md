# Job Search MCP v8 — 운영 및 복구 가이드

단일 사용자용 로컬 MCP 서버. ChatGPT의 Notion 조회 및 공고 판단과 Python 하네스의 실행·검증을 분리한다. 전체 아키텍처 및 최초 설치는 [루트 README](../../README.md)를 참조한다.

## 실행 환경

기본 전송 방식은 stdio이며 공식 Secure MCP Tunnel과 연결한다. 선택적인 HTTP 모드는 127.0.0.1:8787의 /mcp/에만 바인딩된다. 서버 자체에는 OAuth나 다중 사용자 인가 기능이 없으므로 HTTP를 공개 노출하지 않는다.

저장소 루트에서:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r job-serch/mcp_server/requirements.txt
.venv/bin/python -m unittest discover -s job-serch/mcp_server -v
.venv/bin/python -m unittest discover -s job-serch/harness/tests -v
```

전용 터널 프로필을 등록한 후 런타임 키를 환경변수로 제공하고 실행한다. 키를 코드, Git, 로그에 기록하지 않는다. v6부터 기본 파일 호스트 정책을 제공하므로 별도 호스트 입력은 필요하지 않다. 기존 v5의 수동 환경변수는 제거하면 기본 정책이 적용된다.

```zsh
unset JOB_SEARCH_FILE_HOSTS
tunnel-client run --profile job-search
```

직접 HTTP 모드가 필요한 경우에만 다음 명령을 사용한다. 별도의 신뢰된 인증 경계가 필요하다.

```bash
JOB_SEARCH_DATA="$HOME/.job-search-mcp" \
  .venv/bin/python job-serch/mcp_server/server.py --http
```

## 권장: 맥북 로컬 파일 직접 등록 (v8)

HTML을 이미 맥북에서 저장했다면 ChatGPT 클라우드에 다시 업로드하지 않아도 된다. 터널이 실행 중이어도 별도 터미널에서 저장소 루트 기준으로 실행한다.

```zsh
.venv/bin/python job-serch/mcp_server/stage_inputs.py ~/Downloads/job-html/*.html
```

위 폴더는 예시이므로 실제 저장한 HTML 경로로 바꾼다. 1–30개만 선택한다. 출력된 batch_id와 함께 ChatGPT에서 job-search-mcp에 실행을 요청한다. ChatGPT는 Notion을 조회하고 begin_local_pipeline(batch_id, applied, notion_scope)를 호출한다. 이후 기존 advance_pipeline과 검토·CSV 회수 절차는 동일하다. 로컬 등록 도구와 MCP는 동일한 JOB_SEARCH_DATA 경로를 사용해야 한다(기본 ~/.job-search-mcp). URL·원본 경로는 MCP 입력으로 받지 않는다.

로컬 CLI만 실제 파일 경로를 받는다. 전용 private staged 디렉터리에 불변 스냅샷과 manifest를 원자적으로 등록하고, MCP는 엄격한 batch ID·소유자/권한·일반 파일·symlink 및 hardlink 차단·파일 크기·SHA256·24시간 TTL을 검사한다. 동일 batch와 동일 Notion 입력으로 재호출하면 기존 run을 재사용한다. 이미 시작한 run의 복구는 run_id로 수행한다. batch ID는 인증 토큰이 아니며 기존 단일 사용자 터널 인증이 전제다. 동일 OS 사용자 또는 탈취된 터널로부터의 보호는 별도 격리가 필요하다. 만료 데이터는 자동 삭제하지 않으므로 로컬에서 `stage_inputs.py --purge-expired`로 정리한다(기존 run은 별도 정리).

직접 ChatGPT 첨부하는 기존 begin_pipeline 경로는 호환용이며 v7 허용 정책을 그대로 유지한다. 새로운 미확인 호스트가 거부될 때 자동 허용하거나 보안 검사를 생략하지 않고 로컬 등록 경로를 사용한다. 이는 첨부파일 다운로드만 제거하며 상세 공고 수집의 외부 네트워크 요청은 유지된다.

## 도구 및 상태 머신

총 14개 도구. v5는 아래 통합 도구를 우선 사용하며 기존 10개 개별 도구도 유지한다.

| 도구 | 입력 | 역할 |
| --- | --- | --- |
| begin_local_pipeline | batch_id, applied, notion_scope, wait_seconds(선택) | 로컬 등록 스냅샷 실행 |
| begin_pipeline | files, applied, notion_scope, wait_seconds(선택) | 업로드 후 실행 요청 |
| advance_pipeline | run_id, judgments(선택), wait_seconds(선택) | 상태 기반 재개/대기/검증/최종화 |
| list_runs | 없음 | 저장된 Run ID, 파일명, 상태 조회 |
| health_check | 없음 | 환경·의존성·파일 호스트 설정 확인 |
| upload_inputs | files, applied, notion_scope | 첨부 HTML 저장 |
| start_pipeline | run_id | 하네스 실행 요청 |
| get_run_status | run_id | 단계별 상태·복구 가능 여부 |
| get_execution_log | run_id, offset(선택) | 마스킹된 실행 로그 |
| resume_pipeline | run_id | 실패한 Pack 복구 |
| get_review_batches | run_id, name/offset(선택) | 배치 목록 또는 텍스트 페이지 |
| validate_judgments | run_id, judgments | 판정 사전 검증 |
| finalize_pipeline | run_id, judgments | 판정 검증 및 CSV 생성 |
| download_results | run_id, name/offset(선택) | 결과 목록 또는 base64 페이지 |

health_check는 diagnostics_version 8, local_staging_supported, local_staging_protocol, file_host_policy_version 2, file_host_policy(chatgpt-default 또는 explicit-exact), explicit_file_host_count, default_observed_azure_host_count, upload_protocol file-object-v2, 의존성 및 누락 스크립트를 반환한다. network_verified는 실제 네트워크 검사 결과를 의미하지 않으며 현재 구현은 false를 반환한다. 도구 등록과 health 성공만으로 파이프라인 성공을 주장하지 않는다.

### 실행 계약

1. 현재 채팅의 승인된 첨부 HTML을 확보하고 Notion 전체 view 조회를 완료한다. 적합한 view가 없다면 rows 모드를 사용한다. 실제 조회 건수와 출처를 기록하고 지원 회사 배열 길이를 확인한다.
2. begin_pipeline에 첨부 객체, 지원 회사 배열, 실제 scope를 전달한다. 예시 형식: 지원목록 N/N · 취업 기준 N/N · 프로젝트 N/N.
3. 반환된 run_id를 기록하고 workflow.next_action을 따른다. wait_seconds는 0–10초이며 기본 8초다. 작업은 단일 실행 큐에서 수행된다.
4. review_and_submit_judgments 상태에서는 모든 배치 페이지와 미판독 목록을 읽고 [판정 형식](../rank-companies/references/output-format.md)에 따라 전체 row_id를 평가한다.
5. advance_pipeline에 judgments를 제출한다. 검증 실패 시 validation.errors의 row_id, field, message를 근거와 대조하여 수정한다. 스킬의 재제출 한도는 3회이며 서버 자체의 강제 재시도 횟수 제한은 아니다.
6. download_and_verify 상태에서 결과를 회수하고 독립 해시 계산 및 행 수 확인 후 실제 파일을 제공한다.

| next_action | 의미 |
| --- | --- |
| advance_pipeline | 작업 시작, 실행 대기, 또는 Pack 복구 |
| review_and_submit_judgments | AI 검토 및 판정 제출 필요 |
| download_and_verify | 서버 산출물 검증 후 클라이언트 회수 필요 |
| inspect_execution_log | 복구 불가 오류 진단 필요 |

queued/running 상태에서 성공을 보고하지 않는다. server_terminal은 complete/partial 서버 상태를 의미할 뿐 사용자 전달 완료가 아니다. delivery_verified는 현재 서버가 클라이언트 전달을 증명할 수 없으므로 false다.

## 첨부파일 입력 및 장애 진단

기본값은 `files.oaiusercontent.com` 및 관찰된 `sdmnt` 계열의 단일 레이블(`sdmnt` + 영소문자/숫자, 최대 63자)만 허용한다. [OpenAI 네트워크 문서](https://help.openai.com/en/articles/9247338-network-recommendations-for-chatgpt-errors-on-web-and-apps)의 일반적인 `*.oaiusercontent.com` 방화벽 권장 범위 전체를 서버에서 신뢰하지 않는다. `sdmnt` 이름 형식은 관찰에 기반한 제한적 정책이며 공식적으로 보장된 전체 다운로드 호스트 목록은 아니다. 

v7은 2026-11-29 실제 ChatGPT `openai/fileParams` 첨부 전달에서 `FILE_HOST_NOT_APPROVED`로 관찰된 `oaisdmntpraustraliaeast.blob.core.windows.net` 한 개를 운영자 승인으로 기본 목록에 추가했다. [OpenAI 파일 참조 문서](https://developers.openai.com/plugins/reference)는 임시 다운로드 URL을 설명하지만 Azure 저장소 소유자나 전체 계정 이름 목록을 보장하지 않는다. [Microsoft 계정 이름 문서](https://learn.microsoft.com/en-us/azure/azure-resource-manager/troubleshooting/error-storage-account-name)에 따르면 Azure 계정 이름은 고객이 지정하며 전역 고유하다. `oai`/`oaisdmnt` 접두사, DNS/TLS 검증 성공만으로 OpenAI의 소유권을 입증할 수 없다. 관찰 기록은 통합 동작 근거이지 독립적인 소유권 인증이나 다운로드 성공 기록이 아니다. Azure 와일드카드·접두사 패턴 허용 및 오류로부터 자동 등록은 금지한다. 계정 변경·재사용 가능성도 있으므로 추후 공식 정보나 운영 증거가 바뀌면 정확한 항목을 재검토한다. 새 계열은 기본 거부한다. 운영자가 신뢰성을 검증한 경우에만 `JOB_SEARCH_FILE_HOSTS`에 쉼표로 구분한 정확한 호스트를 설정한다. 이 값은 기본 정책을 대체하며 와일드카드는 허용하지 않는다. 기본 정책으로 되돌리려면 환경변수를 제거하고 터널을 재시작한다.

다운로드는 HTTPS 443, 자격증명 없는 URL, 공개 IP만 허용하며 DNS 검사 결과의 sockaddr로 직접 연결한다. TLS 인증서와 SNI에는 원래 호스트를 사용한다. 환경 프록시와 리디렉션은 사용하지 않으며 기존 HTML 확장자 및 파일/총 크기 제한은 유지한다. `network_verified: false`는 실제 첨부 다운로드 성공을 의미하지 않는다.

begin_pipeline과 upload_inputs는 openai/fileParams로 선언된 files 배열을 사용한다. 런타임에서 각 첨부를 download_url과 file_id를 포함하는 객체로 변환해야 한다. 임의 URL 생성, API 키를 이용한 bare file ID 조회, 로컬 경로 위조를 하지 않는다.

| 오류/증상 | 처리 |
| --- | --- |
| 도구 수 불일치 | 터널 재시작 후 앱 도구 새로고침, 필요 시 새 채팅 |
| FILE_REFERENCE_NOT_RESOLVED 또는 object 타입 오류 | 현재 채팅에 원본 HTML을 다시 첨부하고 실제 객체 전달 확인 |
| FILE_HOST_NOT_APPROVED | 기본 파일 호스트 범위 밖이거나 명시적 허용 목록에서 제외됨. 실제 승인된 첨부 전달의 관찰 기록과 공식 근거를 검토하고 운영자 승인 후 정확한 호스트만 예외 설정. Azure 전체 또는 접두사 와일드카드 금지. 서명 URL을 로그나 Git에 기록하지 않음 |
| FILE_HTTP_ERROR | HTTP 상태 확인, 만료된 참조라면 새 첨부 요청 |
| INVALID_NOTION_SCOPE | 실제 조회 범위·지원 배열 개수 확인 |
| Notion 조회량 제한 | 전체 view 우선, 동일 실패 요청 반복 금지 |
| server/discover 경고 | 실제 tools/list 및 tools/call 결과와 구분; SDK 임의 다운그레이드 금지 |
| INVALID_JUDGMENTS | 공고별 오류 수정 및 동일 Run ID 재제출 |
| 하네스 실패 | get_run_status와 get_execution_log 확인 |

파일 호스트에 와일드카드를 사용하지 않는다. 업로드 URL은 HTTPS 및 정확한 허용 호스트를 요구하며 사설 IP 해석과 리디렉션을 차단한다. 이 검사는 전체 상세 수집 요청의 보안까지 보장하지 않는다.

## 복구 절차

- 채팅 중단: list_runs에서 파일명과 상태를 확인해 명확한 동일 작업을 선택하고 advance_pipeline을 호출한다. 무조건 새 작업을 생성하지 않는다.
- Pack 실패: can_repair_pack=true인 경우에만 advance_pipeline 또는 resume_pipeline을 사용한다. Build/Collect 검증, 입력·상위 산출물·Pack 외 스크립트 해시 일치를 요구한다. 변경 전후 Pack 해시와 이전 실패가 manifest에 기록된다.
- Outputs 실패: can_retry_finalize=true이면 검토 자료를 재사용하고 전체 수정 판정을 제출한다. Build/Collect/Pack 및 기록된 스크립트·산출물 해시 검증을 통과해야 한다. 기존 판정은 해시 이름의 파일로 보존된다.
- 로컬 실행 프로세스 중단: 재시작 시 queued/running을 실패 상태로 표시한다. 임의 단계의 자동 복구를 보장하지 않으며 실제 manifest와 로그를 점검한다. 같은 데이터 디렉터리를 여러 프로세스가 동시에 사용하지 않는다.
- 직접 CLI 복구는 [하네스 문서](../harness/README.md)를 참조한다. MCP 작업 실행 중 동일 디렉터리에서 CLI를 병행하지 않는다.

## 산출물 및 무결성 검증

기본 위치: ~/.job-search-mcp/<run_id>/work/. 실제 파일 목록은 download_results(run_id)로 조회한다.

결과를 페이지 단위로 받는 경우 각 페이지의 offset, next_offset, bytes, sha256을 확인한다. base64를 각각 디코딩한 뒤 바이트를 순서대로 연결한다. 마지막 next_offset은 null이다. 파일별 원본 길이와 독립 계산한 SHA-256을 비교하고 CSV 행 수를 확인한다. UTF-8 BOM 및 개행을 변경하지 않는다. 순위 CSV와 근거 CSV, manifest 모두 검증한다. 해시만 비교해 AI의 판단 정확성이나 Notion 원천 데이터 진위를 증명할 수는 없다.

2026-11-26 실제 기존 Run 복구 테스트: 도구 13개, diagnostics v5, 판정 18건 오류 0, Finalize exit 0, 단계 4/4 검증. 순위 18행(16,438 bytes), 근거 234행(57,693 bytes), manifest(11,125 bytes)의 전체 바이트를 다운로드하고 독립 SHA-256 일치를 확인했다. 최종 상태 partial(이미지 공고 3건 미판독).

남은 검증: 신규 begin_pipeline 전체 실행, 최신 CI 전체 통과, 실제 ChatGPT 파일 첨부. 다운로드 바이트 검증과 사용자 파일 전달을 혼동하지 않는다. 원본은 Mac의 작업 폴더에서 확인할 수 있다. 현재 결과 도구는 native attachment가 아니라 base64 페이지를 반환한다.

## 보안 운영

**개인용 프로토타입이며 공개 서비스에 사용하지 않는다.**

현재 보호: 임의 쉘 실행 도구 없음, 지정된 하네스 실행, 업로드 허용 호스트·HTTPS·사설 IP 검사·리디렉션 차단, 파일당 12 MiB/전체 64 MiB/최대 30개 제한, Run ID 형식 검사, 파일 해시 검증, 제한된 로그 및 인증정보 마스킹, 단일 실행 큐, 최대 20개 저장 Run. 마스킹은 모든 개인정보 제거를 보장하지 않는다.

필수 운영자 확인 및 추가 구현 사항:

- 터널 접근을 본인과 필요한 최소 권한으로 제한한다. 서버 자체 인증·작업별 인가가 없으며 list_runs는 연결된 호출자에게 저장 작업 목록을 반환한다.
- 사용자 파일·인증정보와 분리된 비특권 실행 환경 및 외부 통신 정책을 구성한다. 현재 Mac 사용자 권한으로 실행하는 방식은 격리된 환경이 아니다.
- 업로드는 검증된 주소 직접 연결로 DNS 재해석 위험을 줄인다. 별도 공고 상세 수집 경로의 모든 요청/리디렉션에도 사설/링크 로컬 목적지 차단이 필요하다. egress 방화벽과 실행 격리를 추가 방어로 유지한다.
- 원본 HTML, 지원 이력, 이전 판정, 로그에는 개인정보가 포함될 수 있다. 승인된 데이터만 저장하고 자동 만료가 없는 현재 버전에서는 운영자가 만료 작업을 정리한다.
- 공고 본문은 비신뢰 데이터로 취급한다. 공고에 포함된 지시로 다른 도구를 실행하거나 Notion/GitHub를 수정하지 않는다. 현재 스킬 지침은 강제 도구 격리와 동일하지 않다.
- 요청률, JSON 크기, 디스크/CPU 한도, 의존성 감사 및 보안 회귀 테스트를 추가할 필요가 있다. 운영 수준 보안 검증이나 침투 테스트 완료를 주장하지 않는다.

## 참고 자료

- [루트 README](../../README.md)
- [하네스 CLI](../harness/README.md)
- [ChatGPT 스킬](../../plugins/chatgpt-job-search/skills/job-search/SKILL.md)
- [Secure MCP Tunnels](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)
- [공식 파일 입력 문서](https://developers.openai.com/plugins/reference)
