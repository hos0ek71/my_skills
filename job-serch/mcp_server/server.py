"""Private single-tenant MCP prototype. Stdio by default; authenticated remote gateway required."""
import asyncio
import hashlib
import hmac
import logging
import threading
import sys
import json
import os
import re
import stat
from pathlib import Path
from mcp.server.lowlevel import Server
from mcp.server.lowlevel.helper_types import ReadResourceContents
from jsonschema import Draft202012Validator
from mcp.server.stdio import stdio_server
from mcp import types
from runner import Runner, UploadError
from events import EventError, descriptor
from judgment_schema import JUDGMENT_SCHEMA, contract
from review import BATCH_ROWS
from review_flow import ReviewError

class JobSearchServer(Server):
    events_enabled = False

    def get_capabilities(self, notification_options, experimental_capabilities):
        value = super().get_capabilities(notification_options, experimental_capabilities)
        return value.model_copy(update={"events": {}}) if self.events_enabled else value


EVENTS_TOKEN = os.environ.get("JOB_SEARCH_DEV_MCP_TOKEN", "")
HTTP_MODE = "--http" in sys.argv[1:]
if HTTP_MODE and EVENTS_TOKEN and (len(EVENTS_TOKEN) < 32 or not EVENTS_TOKEN.isascii() or any(c.isspace() for c in EVENTS_TOKEN)):
    raise SystemExit("JOB_SEARCH_DEV_MCP_TOKEN requires at least 32 ASCII characters.")
oauth = None
if HTTP_MODE:
    config = [os.environ.get("JOB_SEARCH_OAUTH_" + suffix, "")
              for suffix in ("ISSUER", "JWKS_URL", "RESOURCE", "SUBJECT")]
    if any(config):
        if not all(config) or EVENTS_TOKEN:
            raise SystemExit("Supply the four OAuth settings without the development token.")
        from event_auth import OAuthOwner
        oauth = OAuthOwner(*config, os.environ.get("JOB_SEARCH_OAUTH_SCOPE", "job-search"))
event_owner = oauth.owner if oauth else (
    hashlib.sha256(EVENTS_TOKEN.encode()).hexdigest() if HTTP_MODE and EVENTS_TOKEN else None)
server = JobSearchServer("job-search", version="0.4.2")
runner = Runner(Path(os.environ.get("JOB_SEARCH_DATA", "~/.job-search-mcp")).expanduser(),
                os.environ.get("JOB_SEARCH_FILE_HOSTS", "").split(","),
                inbox=os.environ.get("JOB_SEARCH_INBOX", "~/Downloads/job-search-inputs"),
                event_owner=event_owner,
                event_hosts=[value.strip().lower() for value in
                             os.environ.get("JOB_SEARCH_EVENT_CALLBACK_HOSTS", "").split(",") if value.strip()])
server.events_enabled = runner.events.owner is not None

FILE = {"type":"object","properties":{k:{"type":"string"} for k in
        ("download_url","file_id","mime_type","file_name")},
        "required":["download_url","file_id"],"additionalProperties":False}
ID = {"type":"string","pattern":"^[0-9a-f]{32}$"}
STR = {"type":"string"}
INT = {"type":"integer","minimum":0}
BOOL = {"type":"boolean"}
NOTION_REVISION = {"type": "string", "pattern": "^[0-9a-f]{64}$"}
NOTION_FIELDS = ("applied", "criteria", "projects")
NOTION_UUID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
NOTION_SOURCES_OUTPUT = {
    "type": "object",
    "properties": {"sources": {"type": "object", "additionalProperties": False,
                               "properties": {key: {"type": "string", "pattern": "^" + NOTION_UUID + "$"}
                                              for key in NOTION_FIELDS},
                               "required": list(NOTION_FIELDS)}},
    "required": ["sources"],
    "additionalProperties": False,
}
INBOX_MODE = {"type": "string", "enum": ["full", "incremental"], "default": "full"}

def tool(name, description, props, required, read_only=False, meta=None, output=None):
    return types.Tool(name=name,description=description,
        inputSchema={"type":"object","properties":props,"required":required,"additionalProperties":False},
        annotations=types.ToolAnnotations(readOnlyHint=read_only,
            destructiveHint=False,openWorldHint=False,idempotentHint=read_only),
        outputSchema=output, _meta=meta)

TOOLS = [
    tool("open_job_search", "Open the one-click Job Search launcher when the user invokes the app without a specific task. Do not start analysis before the user presses Start. No path or arguments.", {}, [], True, meta={"ui":{"resourceUri":"ui://job-search/launcher.html"}}),
    tool("get_notion_sources", "Read the three operator-configured Notion source UUIDs for new or resumed reviews. Prefix a returned UUID with collection:// for the Notion connector. No arguments, tokens, or Notion content.", {}, [], True, output=NOTION_SOURCES_OUTPUT),
    tool("inspect_input_folder", "Inspect the dedicated Mac HTML inbox. Full snapshot by default; use incremental only on explicit request. Takes no path.", {"mode": INBOX_MODE}, [], True),
    tool("begin_inbox_pipeline", "Snapshot all current HTML by default and start the verified pipeline using actual Notion counts. Incremental selects files without a completed run. No path, URL, or Batch ID.", {"applied":{"type":"array","items":STR},"notion_scope":STR,"mode": INBOX_MODE, "prepare_only": BOOL, "notion_revision": NOTION_REVISION, "wait_seconds":{"type":"integer","minimum":0,"maximum":10}}, ["applied","notion_scope"]),
    tool("replay_pipeline", "Create or resume a linked run after a failure using the preserved verified HTML. Optionally provide fresh Notion names and counts together.", {"run_id":ID,"applied":{"type":"array","items":STR},"notion_scope":STR,"wait_seconds":{"type":"integer","minimum":0,"maximum":10}}, ["run_id"]),
    tool("begin_local_pipeline","Run an operator-staged local HTML snapshot by batch ID. No URL or filesystem path accepted. Obtain the batch ID from the user after stage_inputs.py; continue with advance_pipeline.",{"batch_id":ID,"applied":{"type":"array","items":STR},"notion_scope":STR,"wait_seconds":{"type":"integer","minimum":0,"maximum":10}},["batch_id","applied","notion_scope"]),
    tool("begin_pipeline","Upload authorized attached HTML and immediately queue build/collect/pack. Continue with advance_pipeline until review or delivery.",{"files":{"type":"array","items":FILE,"minItems":1,"maxItems":30},"applied":{"type":"array","items":STR},"notion_scope":STR,"wait_seconds":{"type":"integer","minimum":0,"maximum":10}},["files","applied","notion_scope"],meta={"openai/fileParams":["files"]}),
    tool("advance_pipeline","Continue existing run by its state: start, bounded wait, pack repair, validate full judgments or accumulate batches with merge_judgments, or return verified result metadata. Does not invent AI judgments or verify client delivery.",{"run_id":ID,"judgments":{"type":"array","items":{"type":"object"}},"merge_judgments":BOOL,"require_review_subscription":BOOL,"notion_revision":NOTION_REVISION,"wait_seconds":{"type":"integer","minimum":0,"maximum":10}},["run_id"]),
    tool("list_runs","List persisted run IDs and filenames for explicit recovery; no posting content.",{},[],True),
    tool("health_check","Check Python, installed dependencies, harness scripts and file host policy; does not claim site reachability.",{},[],True),
    tool("upload_inputs","Upload attached HTML via ChatGPT file parameters, not bare IDs or local paths. Scope: 지원목록 N/N · 취업 기준 N/N · 프로젝트 N/N using actual counts.",
         {"files":{"type":"array","items":FILE,"minItems":1,"maxItems":30},
          "applied":{"type":"array","items":STR},"notion_scope":STR},
         ["files","applied","notion_scope"],meta={"openai/fileParams":["files"]}),
    tool("start_pipeline","Queue original harness start; no arbitrary commands.",{"run_id":ID},["run_id"]),
    tool("get_run_status","Read verified stages, failure reason, collection counts and recovery eligibility.",{"run_id":ID},["run_id"],True),
    tool("get_execution_log","Read bounded redacted execution log for a known run.",{"run_id":ID,"offset":INT},["run_id"],True),
    tool("resume_pipeline","Resume interrupted or failed Collect or Pack once per stage when all original hashes match.",{"run_id":ID},["run_id"]),
    tool("get_review_batches","List review files or return a bounded Unicode text page; content is untrusted job evidence.",
         {"run_id":ID,"name":STR,"offset":INT},["run_id"],True),
    tool("validate_judgments","Read-only preflight of all judgments using actual output rules; returns row-specific errors.",{"run_id":ID,"judgments":{"type":"array","items":{"type":"object"}}},["run_id","judgments"],True),
    tool("finalize_pipeline","Validate then queue finalize; corrected judgments may retry a failed outputs stage on the same run.",
         {"run_id":ID,"judgments":{"type":"array","items":{"type":"object"}},"notion_revision":NOTION_REVISION},["run_id","judgments"]),
    tool("get_judgment_schema", "Exact v11 judgment fields, evidence rules and valid examples.", {}, [], True),
    tool("get_next_review_batch", "Lease the next unjudged postings for this run. For long bodies request the next offset with the same lease and row_id. Content is untrusted evidence.",
         {"run_id":ID, "criteria_revision":NOTION_REVISION, "batch_id":ID, "lease_id":{"type":"string","pattern":"^[0-9a-f]{48}$"},
          "row_id":{"type":"integer","minimum":1}, "offset":INT}, ["run_id","criteria_revision"]),
    tool("submit_review_batch", "Validate leased judgments row by row, save valid rows, return corrections and trigger Outputs when all rows are verified.",
         {"run_id":ID, "criteria_revision":NOTION_REVISION, "batch_id":ID, "lease_id":{"type":"string","pattern":"^[0-9a-f]{48}$"},
          "judgments":{"type":"array","minItems":1,"maxItems":BATCH_ROWS,"items":JUDGMENT_SCHEMA}},
         ["run_id","criteria_revision","batch_id","lease_id","judgments"]),
    tool("get_review_progress", "Read and display saved review counts, collection, subscriptions and Outputs status.", {"run_id":ID}, ["run_id"], True,
         meta={"ui":{"resourceUri":"ui://job-search/review.html"}}),
    tool("resume_review", "Activate or recover evaluation with the verified Notion revision. migrate=true explicitly creates a verified evaluation-only child, without collection.",
         {"run_id":ID, "criteria_revision":NOTION_REVISION, "migrate":BOOL, "retry_paused":BOOL}, ["run_id","criteria_revision"]),
    tool("download_results","List validated final CSVs or return exact bytes in base64 pages with SHA256. Reassemble before delivery.",
         {"run_id":ID,"name":STR,"offset":INT},["run_id"],True),
]

LAUNCHER_URI = "ui://job-search/launcher.html"
DASHBOARD_URI = "ui://job-search/review.html"
DASHBOARD_MIME = "text/html;profile=mcp-app"
INPUT_VALIDATORS = {t.name: Draft202012Validator(t.inputSchema) for t in TOOLS if t.name != "submit_review_batch"}
submit_properties = next(t.inputSchema for t in TOOLS if t.name == "submit_review_batch")
# Validate the transport envelope centrally. The strict item schema is applied
# individually so valid judgments survive a malformed sibling.
INPUT_VALIDATORS["submit_review_batch"] = Draft202012Validator({
    **submit_properties, "properties": {**submit_properties["properties"],
        "judgments": {k: v for k, v in submit_properties["properties"]["judgments"].items() if k != "items"}}})


@server.list_resources()
async def list_resources():
    return [types.Resource(uri=LAUNCHER_URI, name="채용공고 분석 시작", mimeType=DASHBOARD_MIME),
            types.Resource(uri=DASHBOARD_URI, name="채용공고 평가 진행률", mimeType=DASHBOARD_MIME)]


@server.read_resource()
async def read_resource(uri):
    resources = {DASHBOARD_URI: "review_dashboard.html", LAUNCHER_URI: "launcher.html"}
    filename = resources.get(str(uri))
    if filename is None:
        raise ValueError("Unknown UI resource")
    content = Path(__file__).with_name(filename).read_text(encoding="utf-8")
    return [ReadResourceContents(content=content,
                                 mime_type=DASHBOARD_MIME, meta={"ui":{"csp":{"connectDomains":[],"resourceDomains":[]}}})]


def get_notion_sources():
    """Read operator settings through the same interface on all MCP transports."""
    path = Path(os.environ.get("JOB_SEARCH_CONFIG_FILE") or "~/.config/my-skiils/config.json").expanduser()
    missing = "Configure the Notion sources in the operator's private settings."
    invalid = "Provide the three Notion source UUIDs as applied, criteria and projects."
    unreadable = "The Notion settings file must be readable, owned by the operator and private."
    try:
        raw = os.environ.get("JOB_SEARCH_NOTION_SOURCES")
        if raw:
            sources = json.loads(raw) if len(raw) <= 1024 else False
        else:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as config:
                info = os.fstat(config.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                    raise PermissionError
                data = config.read(16_385)
            payload = json.loads(data) if len(data) <= 16_384 else False
            sources = payload.get("notion_sources", {}) if isinstance(payload, dict) else False
    except FileNotFoundError:
        raise ReviewError("NOTION_SOURCES_MISSING", missing) from None
    except OSError:
        raise ReviewError("NOTION_SOURCES_UNREADABLE", unreadable) from None
    except (ValueError, RecursionError):
        raise ReviewError("NOTION_SOURCES_INVALID", invalid) from None

    if isinstance(sources, dict) and (not sources or
            set(sources) == set(NOTION_FIELDS) and all(value == "" for value in sources.values())):
        raise ReviewError("NOTION_SOURCES_MISSING", missing)
    if not isinstance(sources, dict) or set(sources) != set(NOTION_FIELDS) or not all(
            isinstance(value, str) and re.fullmatch(NOTION_UUID, value, re.IGNORECASE) for value in sources.values()):
        raise ReviewError("NOTION_SOURCES_INVALID", invalid)
    return {"sources": {key: sources[key].lower() for key in NOTION_FIELDS}}


@server.list_tools()
async def list_tools():
    return TOOLS

def call(name,a):
    if name == "open_job_search":
        return {"state":"ready", "mode":"full", "message":"시작 버튼을 누르면 전용 폴더 전체 분석을 요청합니다. 아직 Run을 생성하지 않았습니다."}
    if name == "get_notion_sources":
        return get_notion_sources()
    if name == "inspect_input_folder":
        return runner.inbox_status(mode=a.get("mode", "full"))
    if name == "begin_inbox_pipeline":
        return runner.begin_inbox(a["applied"], a["notion_scope"], a.get("wait_seconds", 8),
                                  mode=a.get("mode", "full"), prepare_only=a.get("prepare_only", False),
                                  notion_revision=a.get("notion_revision"))
    if name == "replay_pipeline":
        return runner.replay(a["run_id"], a.get("wait_seconds", 8),
                             applied=a.get("applied"), scope=a.get("notion_scope"))
    if name=="begin_local_pipeline":
        return runner.begin_local(a["batch_id"],a["applied"],a["notion_scope"],a.get("wait_seconds",8))
    if name=="begin_pipeline":
        return runner.begin(a["files"],a["applied"],a["notion_scope"],a.get("wait_seconds",8))
    if name=="advance_pipeline":
        return runner.advance(a["run_id"], a.get("judgments"), a.get("wait_seconds", 8),
                              merge_judgments=a.get("merge_judgments", False),
                              require_review_subscription=a.get("require_review_subscription", False),
                              notion_revision=a.get("notion_revision"))
    if name=="list_runs":
        return runner.list_runs()
    if name=="health_check":
        return runner.health()
    if name=="upload_inputs":
        return runner.upload(a["files"],a["applied"],a["notion_scope"])
    if name=="start_pipeline":
        return runner.enqueue(a["run_id"],"start")
    if name=="get_run_status":
        return runner.status(a["run_id"])
    if name=="get_execution_log":
        return runner.execution_log(a["run_id"],a.get("offset",0))
    if name=="resume_pipeline":
        return runner.resume(a["run_id"])
    if name=="validate_judgments":
        return runner.validate_judgments(a["run_id"],a["judgments"])
    if name=="finalize_pipeline":
        return runner.enqueue(a["run_id"],"finalize",a["judgments"],notion_revision=a.get("notion_revision"))
    if name == "get_judgment_schema":
        return contract()
    if name == "get_next_review_batch":
        return runner.next_review_batch(a["run_id"], a["criteria_revision"], batch=a.get("batch_id"),
                                       token=a.get("lease_id"), row_id=a.get("row_id"), offset=a.get("offset"))
    if name == "submit_review_batch":
        return runner.submit_review_batch(a["run_id"], a["criteria_revision"], a["batch_id"], a["lease_id"], a["judgments"])
    if name == "resume_review":
        return runner.resume_review(a["run_id"], a["criteria_revision"], migrate=a.get("migrate", False),
                                    retry_paused=a.get("retry_paused", False))
    if name == "get_review_progress":
        status = runner.status(a["run_id"])
        available = False
        if status["status"] in {"complete","partial"}:
            try:
                available = sum(file["name"].endswith(".csv") for file in runner.outputs(a["run_id"], final=True)) == 2
            except (OSError, ValueError, TypeError, KeyError):
                pass
        return {**(status.get("review") or runner.review_progress(a["run_id"])),
                "run_status":status["status"], "workflow":status["workflow"],
                "collection":status.get("progress"), "stages":status.get("harness", {}).get("steps", {}),
                "extraction":{key: value for key, value in status.get("harness", {}).get("extraction", {}).items()
                              if key in {"unique_rows", "pages", "page_gaps"}},
                "review_subscription_active":status.get("review_subscription_active", False),
                "continuation_subscription_active":status.get("review_continuation_subscription_active", False),
                "total":(status.get("review") or {}).get("total", status.get("harness",{}).get("listing_rows")),
                "csv_available":available}
    if name in {"get_review_batches","download_results"}:
        final=name=="download_results"
        if "name" not in a:
            return runner.outputs(a["run_id"],final)
        return runner.read(a["run_id"],a["name"],a.get("offset",0),final)
    raise ValueError("Unknown tool")

@server.call_tool(validate_input=False)
async def call_tool(name,arguments):
    try:
        args = arguments or {}
        if name not in INPUT_VALIDATORS or not INPUT_VALIDATORS[name].is_valid(args):
            raise ReviewError("INVALID_ARGUMENTS", "Check the tool input schema.")
        result = await asyncio.to_thread(call,name,args)
        return types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(result,ensure_ascii=False))],
                                    structuredContent=result if name in {"get_review_progress", "open_job_search", "get_notion_sources"} else None)
    except (UploadError, ReviewError) as exc:
        return types.CallToolResult(isError=True,content=[types.TextContent(type="text",text=json.dumps({"error":exc.code,"message":str(exc),**exc.details},ensure_ascii=False))])
    except ValueError as exc:
        fixes = {
            "NOTION_REVISION_MISMATCH": "Use the original approved Notion fingerprint.",
            "LEASE_EXPIRED_OR_INVALID": "Request the next available batch and use its own lease.",
            "INVALID_EVIDENCE_OFFSET": "Use next_offset from the last evidence page.",
            "REVIEW_EVIDENCE_CHANGED": "Stop review and verify the sealed evidence.",
            "REVIEW_RETRY_BUDGET_EXHAUSTED": "Inspect review progress and the remaining paused rows.",
        }
        code = str(exc) if str(exc) in fixes else "INVALID_OPERATION"
        return types.CallToolResult(isError=True, content=[types.TextContent(type="text", text=json.dumps(
            {"error":code,"message":fixes.get(code, "Check the Run state and tool input.")}))])
    except Exception as exc:
        logging.getLogger("job-search").error("Tool %s failed (%s)", name, type(exc).__name__)
        return types.CallToolResult(isError=True,content=[types.TextContent(type="text",text="Job-search operation failed. Check status, arguments and operator logs. No success inferred.")])

async def main():
    async def review_worker():
        while True:
            await asyncio.sleep(30)
            await asyncio.to_thread(runner.reconcile_reviews)

    worker = asyncio.create_task(review_worker())
    try:
        async with stdio_server() as (read,write):
            await server.run(read,write,server.create_initialization_options())
    finally:
        worker.cancel()

def create_http_app():
    from contextlib import asynccontextmanager
    import time

    from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
    from mcp.server.transport_security import TransportSecurityMiddleware, TransportSecuritySettings
    from mcp.shared.version import SUPPORTED_PROTOCOL_VERSIONS
    from starlette.applications import Starlette
    from starlette.requests import Request
    from starlette.responses import JSONResponse
    from starlette.routing import Route

    manager = StreamableHTTPSessionManager(app=server, stateless=True, json_response=True)
    security = TransportSecurityMiddleware(TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=["127.0.0.1:8787", "localhost:8787"],
        allowed_origins=[],
    ))
    methods = {"events/list", "events/subscribe", "events/unsubscribe"}
    stopped = threading.Event()

    def dispatch():
        next_check = 0
        while not stopped.is_set():
            runner.events.wake.clear()
            try:
                if time.monotonic() >= next_check:
                    runner.reconcile_events()
                    if server.events_enabled:
                        runner.events.purge(time.time())
                    runner.reconcile_reviews()
                    next_check = time.monotonic() + 30
                if server.events_enabled and runner.events.deliver_one():
                    continue
            except Exception:
                logging.getLogger("job-search").warning("Event dispatch deferred")
            runner.events.wake.wait(5)

    @asynccontextmanager
    async def lifespan(_app):
        async with manager.run():
            worker = threading.Thread(target=dispatch, name="mcp-workflow-dispatch", daemon=True)
            worker.start()
            try:
                yield
            finally:
                stopped.set()
                runner.events.wake.set()
                if worker:
                    await asyncio.to_thread(worker.join, 12)

    async def protected_resource(_request):
        return JSONResponse(oauth.metadata())

    def error(request_id, code, message, *, status=200, data=None):
        body = {"code": code, "message": message}
        if data:
            body["data"] = data
        headers = None
        if status in (401, 403):
            challenge = "Bearer"
            if oauth:
                from urllib.parse import urlsplit, urlunsplit
                parsed = urlsplit(oauth.resource)
                metadata = urlunsplit((parsed.scheme, parsed.netloc,
                    "/.well-known/oauth-protected-resource" + parsed.path.rstrip("/"), "", ""))
                challenge += f' resource_metadata="{metadata}", scope="{oauth.scope}"'
                if status == 403:
                    challenge += ', error="insufficient_scope"'
            headers = {"WWW-Authenticate": challenge}
        return JSONResponse({"jsonrpc": "2.0", "id": request_id, "error": body}, status_code=status, headers=headers)

    async def handle(scope, receive, send):
        if event_owner is None:
            return await error(None, -32000, "HTTP authentication is not configured", status=503)(
                scope, receive, send)

        request = Request(scope, receive)
        authorization = request.headers.get("authorization", "")
        if oauth:
            auth_status = await asyncio.to_thread(oauth.check, authorization)
        else:
            auth_status = 200 if hmac.compare_digest(authorization.encode(), b"Bearer " + EVENTS_TOKEN.encode()) else 401
        if auth_status != 200:
            return await error(None, -32024, "Forbidden", status=auth_status)(scope, receive, send)
        rejected = await security.validate_request(request, is_post=request.method == "POST")
        if rejected:
            return await rejected(scope, receive, send)
        if request.method != "POST":
            return await manager.handle_request(scope, receive, send)

        body = bytearray()
        async for piece in request.stream():
            if len(body) + len(piece) > 4 * 1024 * 1024:
                return await error(None, -32600, "Request too large", status=413)(scope, receive, send)
            body.extend(piece)
        try:
            message = json.loads(body)
        except (ValueError, UnicodeError, RecursionError):
            message = None
        method = message.get("method") if isinstance(message, dict) else None
        if server.events_enabled and isinstance(method, str) and method in methods:
            request_id = message.get("id")
            version = request.headers.get("mcp-protocol-version")
            accept = request.headers.get("accept", "")
            if "application/json" not in accept and "*/*" not in accept:
                result = error(None, -32600, "Client must accept application/json", status=406)
            elif version is not None and version not in SUPPORTED_PROTOCOL_VERSIONS:
                result = error(None, -32600, "Unsupported MCP protocol version", status=400)
            elif (message.get("jsonrpc") != "2.0" or type(request_id) not in (int, str)
                    or len(body) > 65536):
                result = error(None, -32600, "Invalid Events request")
            else:
                try:
                    params = message.get("params", {})
                    if method == "events/list":
                        if not isinstance(params, dict) or params.keys() - {"cursor", "_meta"} or params.get("cursor") is not None:
                            raise EventError(-32602, "Invalid params")
                        data = descriptor()
                    else:
                        action = runner.events.subscribe if method == "events/subscribe" else runner.events.unsubscribe
                        data = await asyncio.to_thread(action, params)
                    result = JSONResponse({"jsonrpc": "2.0", "id": request_id, "result": data})
                except EventError as exc:
                    result = error(request_id, exc.code, str(exc), data=exc.data)
                except Exception:
                    logging.getLogger("job-search").warning("Events request failed")
                    result = error(request_id, -32603, "Internal error")
            return await result(scope, receive, send)

        first = True

        async def forward_body():
            nonlocal first
            if first:
                first = False
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        return await manager.handle_request(scope, forward_body, send)

    class MCPEndpoint:
        async def __call__(self, scope, receive, send):
            await handle(scope, receive, send)

    endpoint = MCPEndpoint()
    routes = [Route("/mcp", endpoint), Route("/mcp/", endpoint)]
    if oauth:
        routes.extend(Route(path, protected_resource) for path in
                      ("/.well-known/oauth-protected-resource/mcp", "/.well-known/oauth-protected-resource"))
    return Starlette(routes=routes, lifespan=lifespan)


def http_main():
    import uvicorn

    if event_owner is None:
        raise SystemExit("HTTP requires OAuth or a development token. Use stdio for Secure MCP Tunnel.")
    uvicorn.run(create_http_app(), host="127.0.0.1", port=8787, access_log=False)


if __name__ == "__main__":
    if sys.argv[1:] == ["--http"]:
        http_main()
    elif not sys.argv[1:]:
        asyncio.run(main())
    else:
        raise SystemExit("usage: server.py [--http]")
