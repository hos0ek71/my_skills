# 레거시: Drive 엑셀 모드

처음 프로토타입은 Mac에서 서버를 띄우고, 확정 기록을 Google Drive의 `workout_log.xlsm`에 직접 쓰는 구조였다. 2026-11-28 Drive 기록을 Neon으로 이관한 뒤로 **운영에서는 쓰지 않는다.** Drive 원본은 읽기 전용 보관본이다.

코드는 남아 있다. 엑셀 읽기(`backend/workbook.py`)는 이관 스크립트가 쓰고, 로컬 모드(`LocalRepo` + SQLite)는 `tests/test_service.py`, `tests/test_mcp.py`, `tests/test_ui.py`와 위젯 미리보기가 쓴다. Drive 쓰기(`DriveRepo`)는 실제 인증과 쓰기 검증을 한 적이 없고 기본으로 꺼져 있다.

## 구조

```
frontend/widget.html -> MCP Apps bridge -> backend/mcp_server.py
                                    -> backend/service.py
                                         |-- config/routines.json
                                         |-- SQLite drafts + confirmations
                                         |-- backend/workbook.py
                                         `-- LocalRepo / DriveRepo
```

## 로컬 미리보기 (엑셀 데모 데이터, 로그인 없음)

```sh
cd workout-mcp
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
export WORKOUT_DATA_DIR="$HOME/Library/Application Support/workout-mcp/demo"
python -m backend.preview
```

`http://127.0.0.1:8787`을 연다. 서버는 `WORKOUT_DATA_DIR`에 합성 운동 파일 `demo.xlsm`과 초안 DB `drafts.sqlite3`를 만든다. 합성 파일은 앱 검증에 필요한 최소 OOXML 구조만 갖춘다. 위젯 화면을 빠르게 볼 때 쓸 수 있다.

## 로컬 MCP 서버

```sh
python -m backend.mcp_server
```

엔드포인트는 `http://127.0.0.1:8788/mcp`다. MCP Inspector에서 `tools/list`, `resources/read`, `open_workout`을 확인할 수 있다. ChatGPT에 연결하려면 운동 기록 전용 Secure MCP Tunnel이 필요하고, Mac에서 서버와 터널 클라이언트가 계속 실행 중이어야 한다. 이 모드는 로그인과 계정 분리가 없다.

## 엑셀 저장 흐름

1. 원본 ID 또는 데모 파일 확정 → 최신 다운로드 → 시트/헤더/테이블/셀 검증.
2. 완료 종목의 활성 세트만 정규화한다. 엑셀 행은 종목당 중량 하나만 담으므로 세트마다 중량이 다르면 저장을 막는다.
3. 저장 전 원본 재조회 → 동일 기록 중복 제거, 날짜/종목 충돌 차단, 기존 행에 추가(최대 8종목) 또는 새 날짜 행 삽입.
4. 원본 ZIP 안의 시트와 테이블 XML만 수정한다. 다른 ZIP 구성 요소는 그대로 둔다. 병합 범위·테이블 필터 조정, 최근 요약 갱신, 기존 운동 내역과 추가 셀을 검증한다. 수식, 차트, 정의 이름 같은 미지원 구조는 쓰기를 막는다.
5. 15분 유효한 확인 토큰을 만든다. 실제 저장 전 버전을 다시 확인하고, 결과가 불명확하면 `verification_pending`으로 두고 무조건 재업로드하지 않는다.
6. 같은 파일에 업데이트한 뒤 바이트 해시와 실제 셀을 재검증한다.

## Google Drive 연결 (미완료, 기본 비활성화)

ChatGPT의 Google Drive 연결은 별도 MCP 서버가 쓸 수 없으므로 별도 Google Cloud 프로젝트와 Drive API 인증(서비스 계정 또는 사용자 OAuth, `google-auth` ADC)이 필요하다. Drive adapter는 `files.get` + `alt=media`, `files.update` media upload를 구현했지만 실제 인증과 원본 쓰기 통합 테스트는 하지 않았다. Drive API 업데이트에 원자적 CAS가 확인되지 않았으므로 단일 쓰기 프로세스와 외부 편집 중지가 전제다.

| 변수 | 설명 |
| --- | --- |
| `WORKOUT_DATA_DIR` | 로컬 모드 데이터 폴더(데모 엑셀, SQLite) |
| `WORKOUT_MODE=drive` | Drive 모드로 기동 |
| `WORKOUT_SOURCE_ID` | Drive 원본 파일 ID |
| `WORKOUT_PRIVATE_GATEWAY=yes` | Drive 모드 기동 전 수동 안전 게이트(인증 구현 아님) |
| `WORKOUT_ENABLE_DRIVE_WRITE=yes` | 실제 Drive 쓰기 허용. 비워 둔다 |

## 레거시 테스트

```sh
python -m pytest -q tests/test_service.py
WORKOUT_TEST_SOURCE=/path/to/downloaded-copy.xlsm python -m pytest -q tests/test_service.py
python -m pip install playwright && python -m playwright install chromium
CHROMIUM_PATH=/path/to/chromium python -m pytest -q tests/test_ui.py
```

`test_ui.py`는 브라우저 DOM에서 `widget.html`을 실행하고 테스트 바인딩으로 로컬 Service를 호출한다.
