---
name: job-search
description: "첨부한 채용공고 HTML을 Notion 지원 이력과 취업 기준으로 검증하여 지원순위 및 평가근거 CSV를 생성하거나 기존 CSV를 비교할 때 사용."
---
# ChatGPT 채용공고 검색

## 필수 실행 계약 (v5)
- 플러그인 호출과 HTML 첨부는 전체 파이프라인 실행 요청이다. 상태 점검만 요청한 경우에만 health_check로 종료한다. 명시적 기존 Run ID는 새 업로드보다 우선한다.
- Notion 실제 전체 view 조회 후 begin_pipeline으로 업로드와 실행을 한 번에 요청한다. 반환된 run_id를 즉시 기록한다. 중단 후 ID를 잃었으면 list_runs에서 파일명과 상태를 대조하고 명확한 동일 작업만 선택한다. 새 실행을 임의로 생성하지 않는다.
- advance_pipeline의 workflow.next_action이 advance_pipeline이면 같은 run_id로 다시 호출한다. queued/running은 성공이나 실패가 아니다. review_and_submit_judgments이면 모든 review_files의 페이지를 읽고 실제 Notion 증빙에 따라 전체 row_id 판정을 작성하여 advance_pipeline에 judgments를 전달한다. validation.valid=false이면 errors를 수정해 최대 3회 재제출한다. 판단 근거를 조작하지 않는다.
- download_and_verify이면 download_results로 두 CSV 및 manifest의 모든 바이트 페이지를 수집하여 원본 바이트를 복원하고 로컬 SHA256 및 행 수를 대조한다. server_terminal은 서버 산출물 생성 상태일 뿐이며 delivery_verified는 서버가 클라이언트 전달을 증명하지 못함을 의미한다. 실제 파일 링크가 확보되기 전에는 완료라고 말하지 않는다. partial은 미판독 공고 등 제한을 명시한다.
- inspect_execution_log 또는 실제 도구 오류, 사용 권한/파일 전달 실패, 검증 실패 재시도 한도, 실행 환경의 시간 제한 등 구체적인 차단이 있을 때만 중단하고 실제 오류와 run_id, 다음 호출을 보고한다. 단순 health 성공이나 도구 명세 확인은 종료 조건이 아니다. 상태 조회와 다음 호출은 같은 응답에서 가능한 범위까지 이어서 실행한다.
- 다른 채팅 또는 라이브러리의 파일 ID가 실제 첨부 객체로 변환되지 않으면 현재 채팅에 원본 파일 재첨부를 요청한다. URL을 추측하거나 파일 객체를 위조하지 않는다.


원본 job-serch 스킬의 ChatGPT 어댑터. 원본은 이 스킬 디렉터리의 source/job-serch 아래에 동일한 구조로 포함한다.
전체 검색은 source/job-serch/SKILL.md, AGENTS.md, harness/SKILL.md, harness/README.md를 먼저 읽는다. 필요한 하위 SKILL.md와 references도 읽는다. 원본 하네스가 우선한다.
1. 로컬 등록 batch_id를 사용자가 제공한 경우 실제 첨부를 다시 요청하지 않는다. Notion 조회 이후 begin_local_pipeline(batch_id, applied, notion_scope)를 호출하고 반환된 run_id로 advance_pipeline을 진행한다. 임의 로컬 경로를 MCP에 전달하지 않는다. 그 외에는 첨부 HTML을 실제 파일로 확보한다. 없으면 요청한다. 현재 환경에서 Python 3.10+ 실행, 파일 접근, 네트워크 수집 가능 여부와 Notion 읽기 도구를 확인한다. 원본 스크립트가 실행 가능한 경로에 존재하는지 확인한다. 스킬 파일 읽기만으로 실행 가능하다고 가정하지 않는다.
2. Notion 연결 도구로 지원 목록 데이터 소스 00000000-0000-4000-8000-000000000101, 취업 기준 00000000-0000-4000-8000-000000000102, 경험 증빙 00000000-0000-4000-8000-000000000103 를 조회한다. 먼저 각 데이터베이스를 fetch하여 실제 저장된 view URL 및 필터를 확인한다. 전체 행을 포함하는 view가 있으면 query_data_sources mode=view를 우선 사용하고 has_more=false까지 페이지네이션한다. 필터된 view는 전체 조회로 간주하지 않는다. 적합한 view가 없을 때만 rows 모드를 사용하고, usage_limit_reached이면 같은 요청을 반복하지 않는다. 실제 행 수와 출처를 기록한다. 지원 회사 이름 배열을 applied.json으로 저장한다. 읽기 전용. 기존 Codex CLI 도구 이름은 현재 연결 도구에 맞춰 매핑한다.
3. job-search MCP 도구(기존 13개, v8은 14개)가 실제 연결되어 있고 health_check 및 파일 왕복 검증이 완료된 경우 우선 MCP를 사용한다. 첨부 HTML의 개인정보 및 외부 전송 승인 여부 확인 후 upload_inputs에 호스트가 제공하는 실제 파일 참조 배열, 지원 회사 목록, 검증된 Notion 조회 범위를 전달한다. download_url을 만들어내거나 원본 HTML을 모델이 재구성하지 않는다. notion_scope는 반드시 실제 조회 수를 `지원목록 N/N · 취업 기준 N/N · 프로젝트 N/N` 형식으로 전달한다(지원목록 수와 applied 배열 길이 일치). v8 로컬 등록 경로는 파일 호스트에 의존하지 않는다. FILE_HOST_NOT_APPROVED인 경우 사용자가 원본 HTML을 로컬 stage_inputs.py로 등록하고 batch_id를 제공하도록 안내한다. v7 기본 호스트 정책은 알려진 호스트에 별도 수동 설정이 필요 없다. FILE_HOST_NOT_APPROVED는 기본 정책 밖 또는 명시적 허용 목록의 거부로, 실제 첨부 전달 관찰 기록과 공식 근거를 검토하여 운영자 승인 후 정확한 호스트만 설정한다. Azure 전체/접두사 와일드카드 및 자동 등록은 금지한다. FILE_REFERENCE_NOT_RESOLVED는 실제 첨부파일 전달 실패로 간주한다. 허용 호스트를 임의로 추가하거나 다운로드 URL을 추측하지 않는다. v5의 begin_pipeline을 우선 사용하여 반환된 run_id, 파일 수, SHA256을 보존하고 advance_pipeline으로 이어간다. 구버전에서는 upload_inputs → start_pipeline → get_run_status를 사용한다. awaiting_judgments 상태에서 get_review_batches로 모든 배치와 미수집 목록을 마지막 페이지까지 읽는다. 최종 판정은 validate_judgments로 먼저 검사한다. valid=false이면 errors의 row_id, field, message를 근거와 대조해 수정하고 동일 Run ID로 재검증한다(최대 3회; 근거 부족은 미확인으로 남기며 검증 우회 금지). valid=true일 때만 finalize_pipeline을 호출하고 get_run_status로 검증한다. outputs 실패 후 can_retry_finalize=true이면 검토 배치를 재사용하고 수정된 전체 판정을 같은 finalize_pipeline에 제출한다. pack 실패의 경우 can_repair_pack=true일 때만 resume_pipeline을 사용한다. 실패 시 get_execution_log로 실제 오류를 확인한다. download_results의 정확한 바이트 페이지를 순서대로 복원하고 SHA256을 검증한 뒤 실제 파일이 확보된 경우에만 링크한다. 연결·파일 전송·상태 조회·결과 복원이 미지원이면 성공으로 간주하지 않는다. 서버는 저장소 job-serch/mcp_server/README.md에 명시된 검증 절차를 따른다.
3a. MCP가 연결되지 않은 경우 로컬 네트워크 및 원본 스크립트 실행이 가능하면 새 작업 디렉터리에서 원본 harness/run.py start를 실행한다. 불가능하면 저장소의 job-serch/harness/REMOTE.md에 따라 GitHub Actions 원격 실행 경로를 사용한다. 원격 probe, 입력 전달, start 실행, artifact 회수 가능 여부를 실제 확인한다. 연결 도구에 workflow dispatch 또는 파일 전달 기능이 없다면 사용자에게 필요한 수동 단계를 명시하고 중단한다. 원본 HTML에는 로그인 정보나 개인정보가 포함될 수 있으므로 검토·최소화 및 사용자 승인 없이 GitHub에 업로드하지 않는다. 모든 stage exit code, manifest, row coverage를 확인한다. 수집 실패나 접근 차단은 우회하지 않는다.
4. 모든 배치와 unavailable.md를 읽고 원본 output-format.md에 따라 모든 row_id에 대해 판정.json을 작성한다. 미열람 공고는 추정 채점하지 않는다.
5. start와 동일한 실행 경로를 사용한다. MCP 실행이면 위 3번의 finalize_pipeline 및 download_results를 사용한다. 그 외 경로에서는 아래 원본 CLI 절차를 적용한다. 원격 실행이면 start run ID의 artifact와 동일한 소스 revision을 사용하고, 검토된 judgments.json을 전달한다. harness/run.py finalize 및 status를 실제 실행하고 SHA, 행 수, 근거 연결, 상태를 검증한다. complete/partial/failed를 구분하고 실제 존재하는 CSV만 링크한다. Notion 또는 실행 환경이 없으면 정확한 차단 원인을 알리고 중단한다. 임의 CSV 생성으로 대체하지 않는다.
6. 검증된 순위 CSV를 전달한 뒤 순위권에 한해 jobplanet-ratings/SKILL.md를 읽고 평점을 조사한다. 평점은 채팅 표로만 전달한다.
CSV 비교만 요청하면 source/job-serch/compare-job-list-csv/SKILL.md와 원본 스크립트를 사용한다.
ChatGPT 예약 실행에서 스킬/Notion/파일/실행 도구가 모두 접근 가능한지는 별도 검증해야 한다. 자동 실행이나 설치 성공을 가정하지 않는다.
