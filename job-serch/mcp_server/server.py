"""Private single-tenant MCP prototype. Stdio by default; authenticated remote gateway required."""
import asyncio
import json
import os
from pathlib import Path
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server
from mcp import types
from runner import Runner, UploadError

server = Server("job-search")
runner = Runner(Path(os.environ.get("JOB_SEARCH_DATA", "~/.job-search-mcp")).expanduser(),
                os.environ.get("JOB_SEARCH_FILE_HOSTS", "").split(","),
                inbox=os.environ.get("JOB_SEARCH_INBOX", "~/Downloads/job-search-inputs"))

FILE = {"type":"object","properties":{k:{"type":"string"} for k in
        ("download_url","file_id","mime_type","file_name")},
        "required":["download_url","file_id"],"additionalProperties":False}
ID = {"type":"string","pattern":"^[0-9a-f]{32}$"}
STR = {"type":"string"}
INT = {"type":"integer","minimum":0}
BOOL = {"type":"boolean"}
INBOX_MODE = {"type": "string", "enum": ["full", "incremental"], "default": "full"}

def tool(name, description, props, required, read_only=False, meta=None):
    return types.Tool(name=name,description=description,
        inputSchema={"type":"object","properties":props,"required":required,"additionalProperties":False},
        annotations=types.ToolAnnotations(readOnlyHint=read_only,
            destructiveHint=False,openWorldHint=False,idempotentHint=read_only),
        _meta=meta)

TOOLS = [
    tool("inspect_input_folder", "Inspect the dedicated Mac HTML inbox. Full snapshot by default; use incremental only on explicit request. Takes no path.", {"mode": INBOX_MODE}, [], True),
    tool("begin_inbox_pipeline", "Snapshot all current HTML by default and start the verified pipeline using actual Notion counts. Incremental selects files without a completed run. No path, URL, or Batch ID.", {"applied":{"type":"array","items":STR},"notion_scope":STR,"mode": INBOX_MODE, "wait_seconds":{"type":"integer","minimum":0,"maximum":10}}, ["applied","notion_scope"]),
    tool("replay_pipeline", "Create or resume a linked run after a failure using the preserved verified HTML. Optionally provide fresh Notion names and counts together.", {"run_id":ID,"applied":{"type":"array","items":STR},"notion_scope":STR,"wait_seconds":{"type":"integer","minimum":0,"maximum":10}}, ["run_id"]),
    tool("begin_local_pipeline","Run an operator-staged local HTML snapshot by batch ID. No URL or filesystem path accepted. Obtain the batch ID from the user after stage_inputs.py; continue with advance_pipeline.",{"batch_id":ID,"applied":{"type":"array","items":STR},"notion_scope":STR,"wait_seconds":{"type":"integer","minimum":0,"maximum":10}},["batch_id","applied","notion_scope"]),
    tool("begin_pipeline","Upload authorized attached HTML and immediately queue build/collect/pack. Continue with advance_pipeline until review or delivery.",{"files":{"type":"array","items":FILE,"minItems":1,"maxItems":30},"applied":{"type":"array","items":STR},"notion_scope":STR,"wait_seconds":{"type":"integer","minimum":0,"maximum":10}},["files","applied","notion_scope"],meta={"openai/fileParams":["files"]}),
    tool("advance_pipeline","Continue existing run by its state: start, bounded wait, pack repair, validate full judgments or accumulate batches with merge_judgments, or return verified result metadata. Does not invent AI judgments or verify client delivery.",{"run_id":ID,"judgments":{"type":"array","items":{"type":"object"}},"merge_judgments":BOOL,"wait_seconds":{"type":"integer","minimum":0,"maximum":10}},["run_id"]),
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
         {"run_id":ID,"judgments":{"type":"array","items":{"type":"object"}}},["run_id","judgments"]),
    tool("download_results","List validated final CSVs or return exact bytes in base64 pages with SHA256. Reassemble before delivery.",
         {"run_id":ID,"name":STR,"offset":INT},["run_id"],True),
]

@server.list_tools()
async def list_tools():
    return TOOLS

def call(name,a):
    if name == "inspect_input_folder":
        return runner.inbox_status(mode=a.get("mode", "full"))
    if name == "begin_inbox_pipeline":
        return runner.begin_inbox(a["applied"], a["notion_scope"], a.get("wait_seconds", 8),
                                  mode=a.get("mode", "full"))
    if name == "replay_pipeline":
        return runner.replay(a["run_id"], a.get("wait_seconds", 8),
                             applied=a.get("applied"), scope=a.get("notion_scope"))
    if name=="begin_local_pipeline":
        return runner.begin_local(a["batch_id"],a["applied"],a["notion_scope"],a.get("wait_seconds",8))
    if name=="begin_pipeline":
        return runner.begin(a["files"],a["applied"],a["notion_scope"],a.get("wait_seconds",8))
    if name=="advance_pipeline":
        return runner.advance(a["run_id"], a.get("judgments"), a.get("wait_seconds", 8),
                              merge_judgments=a.get("merge_judgments", False))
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
        return runner.enqueue(a["run_id"],"finalize",a["judgments"])
    if name in {"get_review_batches","download_results"}:
        final=name=="download_results"
        if "name" not in a:
            return runner.outputs(a["run_id"],final)
        return runner.read(a["run_id"],a["name"],a.get("offset",0),final)
    raise ValueError("Unknown tool")

@server.call_tool()
async def call_tool(name,arguments):
    try:
        result = await asyncio.to_thread(call,name,arguments or {})
        return types.CallToolResult(content=[types.TextContent(type="text",text=json.dumps(result,ensure_ascii=False))])
    except UploadError as exc:
        return types.CallToolResult(isError=True,content=[types.TextContent(type="text",text=json.dumps({"error":exc.code,"message":str(exc),**exc.details},ensure_ascii=False))])
    except Exception as exc:
        import logging
        logging.getLogger("job-search").error("Tool %s failed (%s)", name, type(exc).__name__)
        return types.CallToolResult(isError=True,content=[types.TextContent(type="text",text="Job-search operation failed. Check status, arguments and operator logs. No success inferred.")])

async def main():
    async with stdio_server() as (read,write):
        await server.run(read,write,server.create_initialization_options())

def http_main():
    import uvicorn
    from contextlib import asynccontextmanager
    from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
    from starlette.applications import Starlette
    from starlette.routing import Mount
    manager = StreamableHTTPSessionManager(app=server,stateless=True,json_response=True)
    @asynccontextmanager
    async def lifespan(app):
        async with manager.run():
            yield
    async def handle(scope,receive,send):
        await manager.handle_request(scope,receive,send)
    app = Starlette(routes=[Mount("/mcp",app=handle)],lifespan=lifespan)
    # Do not expose this listener directly. A trusted auth gateway/tunnel must front it.
    uvicorn.run(app,host="127.0.0.1",port=8787,access_log=False)

if __name__=="__main__":
    import sys
    if sys.argv[1:]==["--http"]:
        http_main()
    elif not sys.argv[1:]:
        asyncio.run(main())
    else:
        raise SystemExit("usage: server.py [--http]")
