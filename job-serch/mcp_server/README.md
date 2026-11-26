# Job search MCP bridge (prototype)

Runs the unchanged job-serch harness on a dedicated Python host. No arbitrary shell tool.
Seven tools: health_check, upload_inputs, start_pipeline, get_run_status,
get_review_batches, finalize_pipeline, download_results. The upload tool declares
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
3. Register server in ChatGPT, discover all 7 tools, and register an eligible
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
