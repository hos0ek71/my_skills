# Job search MCP bridge (prototype)

Runs the unchanged job-serch harness on a dedicated Python host. No arbitrary shell tool.
Thirteen tools: health_check, upload_inputs, start_pipeline, get_run_status,
get_review_batches, finalize_pipeline, download_results, get_execution_log, resume_pipeline, validate_judgments, begin_pipeline, advance_pipeline, list_runs. The upload tool declares
openai/fileParams for a file array. No original HTML or private Notion data is stored in Git.

## Run locally
From repository root on a network-enabled host:
    python3 -m venv .venv
    .venv/bin/pip install -r job-serch/mcp_server/requirements.txt
    .venv/bin/python -m unittest discover -s job-serch/mcp_server -v
    JOB_SEARCH_DATA="$HOME/.job-search-mcp" JOB_SEARCH_FILE_HOSTS="<approved exact host>" .venv/bin/python job-serch/mcp_server/server.py --http

The HTTP listener is loopback-only, port 8787, /mcp/ (stdio is default).
Never expose this prototype publicly without a trusted authentication gateway,
single-user authorization, HTTPS, private persistent storage, request size/rate
limits and an egress firewall denying private/link-local/cloud metadata addresses
(including for the original collector and redirects). Configure actual platform
file hostnames from a verified integration; no wildcard hosts or untrusted URLs.
No public domain, OAuth provider, hosting account or ChatGPT MCP registration is
provisioned by this repository. A gateway must authenticate and authorize every
request; the prototype itself does not implement OAuth or multiple tenants.
Use a separate unprivileged process/container with no access to other files or
credentials. Never upload original saved browser HTML without user approval and
checking sensitive content. URL query tokens are not persisted. Operator must
purge expired runs and set disk/CPU quotas; one worker, max 20 stored runs.
Do not run more than one process against the same data directory.

## Connection gates
1. Confirm the account supports custom MCP write tools (official ChatGPT Help
Center: https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt).
2. Provision authenticated HTTPS gateway or supported secure tunnel; test with
MCP Inspector. Verify exact file host allowlist using a harmless test file.
3. Register server in ChatGPT, discover all 13 tools, and register an eligible
app dependency in the skills plugin package. Do not install a fake endpoint.
4. Obtain actual Notion read counts and applied list; upload a synthetic HTML
fixture and compare server-side SHA256 to original bytes.
5. Start, inspect manifest and all review pages, finalize with complete judgments.
Recover exact CSV byte chunks in order and check SHA256 before delivering.
This prototype returns base64 pages (not native ChatGPT file attachments);
end-to-end reassembly in ChatGPT is an explicit remaining integration test.
6. Only after all gates pass run the real 11 HTML files and record status.
A homepage probe alone does not validate individual postings.

Official file inputs: https://developers.openai.com/plugins/reference
Do not claim installed/working in ChatGPT merely because source exists.

## ChatGPT tunnel upload troubleshooting (v2)
The official file object schema and openai/fileParams declaration are unchanged.
The ChatGPT tool UI may show an array of file references; the runtime must
resolve those references to objects containing download_url and file_id.
Never synthesize a signed URL or fetch a bare ChatGPT file ID with an API key.

Use actual Notion counts, e.g. (illustrative only)
`지원목록 45/45 · 취업 기준 15/15 · 프로젝트 4/4`.
A malformed scope is rejected before any network call.
With the tunnel stopped, update the local checkout and restart it with the
existing CONTROL_PLANE_API_KEY environment variable. Check health_check for
upload_protocol=file-object-v2. Use a harmless attached HTML fixture first.
If FILE_HOST_NOT_APPROVED is returned, verify the reported exact hostname
against the trusted file integration before exporting JOB_SEARCH_FILE_HOSTS
and restarting the tunnel; do not blindly allow the hostname or use wildcards.
FILE_REFERENCE_NOT_RESOLVED means the attachment transport did not supply
the file object. Refresh/re-discover the app; do not replace the ID with a
local path. If SDK schema validation rejects the input before the handler,
inspect that error separately. No file bytes, signed URL, or query token are
included in the public diagnostics. FILE_HTTP_ERROR reports only HTTP status.
A successful health check does not verify actual site reachability.
The server/discover warning is a separate protocol compatibility issue:
do not downgrade the SDK blindly; standard tools/list and tools/call
already responded in the observed integration. Full live discovery and
file transfer remain integration tests.

## Diagnostics and recovery v3
After updating and restarting the tunnel, refresh app discovery. health_check reports Python and installed MCP dependencies; network_verified remains false until a real collection. get_run_status reports stage states and errors, not invented per-post progress. get_execution_log returns bounded redacted pages. resume_pipeline accepts only a failed pack with verified build and collect; original input/artifact hashes and all non-pack script hashes must still match. The manifest records old/new pack hashes and prior failure. No network recollection is needed. For local CLI use start --resume --repair-pack --out WORK; do not run concurrently with the MCP worker. A different failure or changed upstream script requires a new run. No arbitrary command or filesystem path is exposed remotely.

## Finalization diagnostics v4
Use validate_judgments before finalize_pipeline. It reads the pinned output assessment rules without writing CSVs. Invalid judgments return row_id, field and message. Finalize also runs the same preflight, refusing invalid submissions before queueing. If the outputs step failed and can_retry_finalize is true, resubmit corrected judgments using the same run ID. Verified upstream artifacts and script hashes must match. Previous judgment bytes are archived. No recollection is necessary. Notion saved views covering the full dataset take precedence over rows mode; respect pagination and quota errors.

## Workflow v5
- `begin_pipeline`: authorized HTML upload + queue start in one call, returns durable run ID.
- `advance_pipeline`: state-driven continuation, bounded wait (0–10 seconds), pack repair, validation and finalization of supplied judgments, or result metadata.
- `list_runs`: recover persisted IDs by filename/status after a chat interruption.
- `workflow.next_action`: advance_pipeline / review_and_submit_judgments / download_and_verify / inspect_execution_log.
- AI must read Notion and review actual posting evidence. The server cannot force ChatGPT to make another tool call or verify delivery on its behalf. A completed server run is not a delivered file; verify downloaded bytes locally against SHA256 before claiming delivery. Restarting the local worker during execution is still fail-closed; chat interruption alone does not stop a running worker. Old individual tools remain available.
