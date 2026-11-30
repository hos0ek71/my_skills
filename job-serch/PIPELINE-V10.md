# Job Search MCP v10 Events 설계와 검증

## 출발점과 지원 범위

PR #11이 병합된 `4dc9d59`에서 v10을 별도 작업 트리로 개발했다. 기존 터널은 stdio로 v9를 실행한다. 관찰한 운영 Run은 입력 18개, 추출 812건, 필터 후 772건에서 Build가 검증됐고 Collect가 진행 중이었다. `advance_pipeline`의 최대 대기 10초는 서버 작업과 독립적이므로 도구가 먼저 돌아와도 Collect는 계속된다. v9는 이후 Work를 깨울 신호를 제공하지 않았고 하네스가 하위 프로세스 stdout/stderr을 단계 종료 시점까지 모았다.

| 항목 | 확인한 내용 |
| --- | --- |
| ChatGPT Work | 웹 및 데스크톱 Work의 Cloud, dots에서 유효한 이벤트 구독과 승인된 작업 지시를 사용할 수 있다. 이벤트가 비동기 작업을 시작할 수 있으며 작업 완료와 배송은 별도 확인이 필요하다. |
| 일반 ChatGPT 채팅 | 기존 17개 도구를 사용한다. Work의 이벤트 실행을 일반 채팅에 전제하지 않는다. |
| 이벤트 전송 | OpenAI는 `initialize`를 쓰는 Streamable HTTP 및 MCP 2.0 HTTP의 Webhook delivery를 문서화한다. v10 서버는 전자를 제공한다. |
| SDK | Mac에 설치된 Python SDK 1.30.0에는 Events 요청 타입이 없다. Streamable HTTP의 `event_store`는 SSE 재연결용이다. 기존 SDK가 처리하는 요청은 그대로 위임하고, 인증된 HTTP에서만 OpenAI의 세 JSON-RPC 메서드를 처리한다. 초안 저장소에는 wire 규격과 SDK 동작 설계가 있다. OpenAI 문서는 Python 콜백 서명과 전달 예제를 제공한다. |
| Secure MCP Tunnel | 공식 런타임은 Streamable HTTP를 전달하며 업스트림에 인증 헤더도 전달한다. v10은 loopback에만 바인딩한다. 현재 v9 stdio 프로필로 v10 Events 검색과 Work 구독을 확인할 수 없다. |
| 사용량 | Work 및 dots의 가용 여부, 이벤트 작업 승인과 한도는 플랜·워크스페이스 설정·배포에 달려 있다. Work와 Codex 사용량은 공유된다. 이 변경에는 별도 유료 LLM API 호출이 없다. |

[OpenAI MCP Events](https://developers.openai.com/plugins/build/mcp-events) · [연결된 MCP Events 초안](https://github.com/modelcontextprotocol/experimental-ext-triggers-events/blob/main/docs/design-sketch-proposal.md) · [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) · [Secure MCP Tunnel](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels) · [터널 런타임 인증 전달](https://github.com/openai/tunnel-client/blob/main/docs/configuration.md) · [Work 사용량](https://learn.chatgpt.com/docs/pricing) · [dots 접근 범위](https://learn.chatgpt.com/docs/dots)

## 이벤트부터 평가까지

1. Work가 Notion을 읽고 `begin_inbox_pipeline`의 `prepare_only=true`와 `notion_revision`으로 HTML 스냅샷을 예약한다. 예약의 Run은 `uploaded`이고 큐에 들어가지 않는다.
2. 승인된 Work 작업이 예약의 정확한 Run ID로 `pipeline.review_ready`를 구독한다. 결과 전달을 별도 작업으로 이어야 하면 `pipeline.completed`도 구독한다. 실패 알림이 필요하면 `pipeline.failed`를 선택한다.
3. `advance_pipeline(run_id, require_review_subscription=true, wait_seconds=0)`은 유효한 리뷰 구독을 검사한 뒤 한 번 큐에 넣는다. Work의 최초 실행은 여기서 반환될 수 있다. 예약·구독 순서가 빠른 Run에서의 이벤트 유실을 막는다.
4. Python이 Build, Collect, Pack을 검증한다. 검토 파일의 해시가 일치하고 행이 있는 경우 `review_ready`를 기록한다. 검증된 0건은 빈 판정으로 Outputs를 시작한다.
5. 후속 Work는 이벤트 데이터의 Run과 서버의 최신 상태 버전을 대조하고, 같은 Notion 근거를 재조회한 뒤 저장된 판정 행을 제외하고 검토한다. 묶음별 `merge_judgments=true`와 동일한 `notion_revision`을 제출한다. 마지막 묶음 검증이 Outputs를 예약한다. 완료 상태의 오래된 리뷰 이벤트는 처리를 건너뛴다.
6. Outputs 해시 검증 후 `completed`를 기록한다. 데이터의 상태는 `complete` 또는 `partial`이다. 전달 처리는 `download_results`의 바이트 길이·SHA-256·행 수와 사용자 파일 링크를 확인한다.

Run별 구독에는 선택된 Run의 ID가 필요하다. 새 Run에는 새 구독을 설정한다. 일반 채팅은 기존 시작과 재개 경로를 쓴다. 이미 리뷰 상태인 Run은 과거 이벤트를 재생하는 대신 현재 상태를 조회하고 수동 재개한다. 동일 Run에 활성 리뷰 구독은 하나다. 행별 진행 신호는 상태 도구에만 노출한다.

### Notion 근거 복구

Work는 기존과 같은 승인된 데이터 소스와 필드를 조회하고 초기 평가와 후속 평가에 같은 정규화 규칙을 사용한다. 권장 입력은 지원 회사 문자열 배열과 평가에 사용하는 두 소스의 `{source, url, properties}` 레코드다. `properties`는 최초 작업에서 선택한 평가에 필요한 안정적인 필드이며 같은 고정 목록을 후속 작업에서도 사용한다. 배열은 `(source, url)`과 지원 회사 이름순으로 정렬하고 JSON 객체 키를 정렬한 UTF-8 직렬화의 SHA-256을 계산한다. 최초 작업의 지시에 필드 목록을 남긴다. JSON 직렬화의 구체적인 설정은 [Work 운영 가이드](mcp_server/README.md#work의-최초-설정)를 참조한다. 서버는 지문만 기록하고 판정 제출과 대조한다. 연결 권한이 없거나 값이 바뀌면 판정을 중지하고 변경 내용을 확인한다. 지문은 클라이언트가 실제 자료를 읽었다는 증명과 별개다.

워크스페이스가 부여한 실행 시간이나 문맥 한도에 도달하면 서버에 저장된 판정 행부터 재개한다. 한 이벤트가 772건 전체 검토 또는 여러 Work 작업을 보장하지 않는다. 구독 없는 새 자동화, 자체 호출 루프와 시간 기반 Work 재실행은 추가하지 않았다.

## 프로토콜과 영속화

- 인증된 HTTP `initialize`는 `capabilities.events: {}`를 광고한다. `events/list`는 4종을 한 페이지로 제공한다. 필터는 정확히 `{run_id}`이며 데이터는 ID, 상태, 단계, 상태 버전, 건수, 준비·복구 여부와 제한된 오류 코드다. 이벤트 봉투는 `eventId`, `name`, `timestamp`, `data`, `cursor`다.
- `events/subscribe`는 `name`, `arguments`, `delivery:{mode,url,secret}`, 선택적 `cursor`와 `ttlMs`를 받는다. 응답은 `id`, `refreshBefore`, `cursor:null`, `truncated:false`다. OpenAI 문서의 callback error `-32015`를 적용했다. 연결된 상위 초안은 이 오류에 `-32027`을 사용한다. 호출 계약은 ChatGPT 문서 기준이다. `events/unsubscribe`는 동일한 구독 식별 인수와 비밀값을 제외한 Webhook 설정을 받고 `{}`를 반환한다.
- 콜백 검증 성공 후 소유자·URL·이름·정규화된 필터로 구독 ID를 만든다. 기본·최대 TTL은 24시간이며 요청이 더 짧으면 그 값을 쓴다. 같은 구독의 갱신에서 비밀값이 바뀌면 새 값을 검증하고 5분 동안 두 서명을 사용한다. 해제는 멱등이다.
- `state.json`을 원자적으로 교체할 때 상태 전환과 최소 이벤트 저널을 같이 저장한다. 같은 이벤트 ID는 Run, 상태 버전, 이벤트 이름으로 고정한다. SQLite는 이벤트 및 구독별 전달 인덱스다. 쓰기 실패나 재시작 후 30초 이내의 대조가 저널과 인덱스를 다시 맞춘다. SQLite가 열리지 않으면 일반 도구와 상태 저널을 유지한다.
- 유효한 구독에서 발생한 이벤트만 전달한다. 2xx는 Webhook 수신 확인이다. 연결 오류, 408·425·429와 5xx는 동일 ID로 최대 5회 지수 간격 재시도한다. 410은 구독을 비활성화하고 413과 기타 영구 오류는 해당 전달을 포기한다. 수신 후 ACK 저장 전 종료되면 동일 ID가 다시 도착할 수 있다. 수신 측은 Run과 상태 버전을 대조한다.
- 이 버전은 protocol cursor replay를 열지 않는다. 기존 활성 구독의 보류 전달만 복구한다. 구독보다 먼저 끝난 Run 또는 구독 만료 기간의 상태는 도구로 확인한다. SQLite 이벤트를 7일간 유지하며 Run 저널은 해당 Run에 남는다. 재시작 시 실행 완료가 manifest와 해시로 증명되면 결과 상태를 복구한다. 그 외 중단은 실패와 기존 재개·연결 Run 정책으로 처리한다.

## 인증, 보안과 진행률

- OpenAI의 ChatGPT 인증 문서가 지정한 OAuth 2.1 resource server 방식으로 보호한다. JWT RS256 서명, 발행자, 리소스 audience, 만료, scope, 구성된 한 명의 subject를 검증한다. JWKS는 운영자가 지정한 HTTPS URL에서 검증하고 캐시한다. 터널 제어 평면 키는 MCP 사용자의 OAuth 권한과 별도다. 권한을 철회하려면 Work 구독을 해제하거나 로컬 허용 주체를 교체한다. 구독은 Run 접근, 활성 소유자, 만료, 설정된 콜백 호스트를 전달 전에 다시 검사한다. 외부 IdP의 동의 철회 상태를 백그라운드에서 실시간 조회하지 않는다.
- 동일한 요청 바이트에 Standard Webhooks 서명을 적용하고 일회성 challenge를 상수 시간 비교한다. 콜백과 JWKS는 공개 DNS 주소를 검증한 뒤 해당 주소에 연결하고 원래 도메인으로 TLS 인증을 검증한다. 리다이렉션은 따라가지 않는다. 콜백 요청과 응답 크기, 도전 빈도, 구독 수 및 재시도를 제한한다. 콜백 secret은 접근 권한 0600인 SQLite 파일 안에 저장되며 로그와 이벤트 본문에서 제외된다. 로컬 사용자 권한 및 디스크 보호가 저장 비밀의 경계다.
- Collect는 `collect-progress.json`을 파일 교체로 갱신한다. 그 파일이 없는 v9 실행에서는 기존 `postings.jsonl`의 행 ID 및 관측된 상태를 제한된 크기에서 집계할 수 있다. `get_run_status.progress`의 수집 성공 수는 본문이나 이미지가 수집된 건수다. 빈 본문·마감 상태는 상태별 집계에 표시한다. 처리 속도와 ETA는 관측치이며 3건 미만 또는 정체 시 ETA를 비운다. 프로세스 heartbeat와 실제 행 진행 시각을 분리하고 5분 동안 행 기록이 없으면 정체 표시만 한다. 진단 로그는 건수만 약 30초 간격으로 별도 기록한다.
- Notion 원문, HTML, 외부 URL, API 키, 서명 비밀, AI 지시는 Webhook 데이터에서 제외한다. 기존 입력, 상세 수집, 검토 자료와 CSV의 보안 정책을 계속 적용한다.

[ChatGPT MCP 인증](https://developers.openai.com/plugins/build/auth) · [MCP HTTP 인증 명세](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization) · [Standard Webhooks 사양](https://github.com/standard-webhooks/standard-webhooks/blob/main/spec/standard-webhooks.md)

## 검증

- 로컬과 CI의 통합 테스트는 실제 Streamable HTTP 초기화, capability 및 도구 검색, 인증 제어, 구독, challenge, 서명, 필터, 회전, 만료, 해제, 재시도·재시작과 상태 저널 대조를 검증한다. 가상 콜백을 사용한다. 별도 하네스 테스트에서 예약과 구독 게이트, 0건 검증, 완료 이벤트를 검증한다.
- 운영에서 기존 v9 터널 `/readyz` HTTP 200과 ChatGPT 연결의 v9 응답을 확인했다. v9 Run을 재시작하거나 동일 입력으로 다시 큐에 넣지 않았다. v10 진행률 리더의 읽기 전용 확인에서 772건 중 377건이 기록돼 있었고 해당 시점에 Collect가 살아 있었다. 이후 스냅샷은 457건을 기록했다.
- 실제 Work의 v10 이벤트 검색, 이벤트 구독 승인, ChatGPT 콜백, 후속 AI 판정과 채팅 CSV 전달은 운영 검증 대기다. 운영 v9 실행 종료와 OAuth 제공자 설정 후 [MCP 운영 가이드](mcp_server/README.md)의 순서로 확인한다.
