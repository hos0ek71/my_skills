# GitHub Actions remote runner

Use when the ChatGPT Python environment cannot reach recruitment sites.
The original harness and source scripts are unchanged. The new workflow is
`.github/workflows/job-search-remote.yml`.

## Probe first

After the workflow is on the default branch, open Actions → Job search remote
runner → Run workflow → phase=probe. Confirm offline tests, DNS and HTTPS.
A home-page probe does not establish posting-level readability. Never bypass
anti-bot restrictions or claim a probe passed without the actual run logs.

## Start

Obtain all required Notion evidence in the authorized connector, read-only.
Export the applied company names and exact verified read counts as before.
Review HTML for account data, cookies, tokens and personal information; remove
unnecessary sensitive content and verify the extractor still works. Do not
commit original saved browser pages or personal data without explicit approval.
Git history persists even after branch deletion. Use a private repository and
a dedicated input branch; do not merge input commits into main.
The current runner requires an explicitly approved, minimized input commit
containing:

    job-search-input/html/*.html
    job-search-input/applied.json
    job-search-input/notion-scope.txt

The scope file must use the canonical harness format. Pass the full 40-character
input commit SHA in the workflow dispatch, phase=start. Do not use the input
branch as the workflow execution revision; use the reviewed main branch.
Download the successful run's job-search-start artifact. It contains input and
work directories including manifest, all batches and unavailable.md.
Review every row against the original output-format and Notion evidence.
Record start run ID and source commit. Artifacts expire after three days.

## Finalize

Create a separate approved input commit containing
`job-search-input/judgments.json`, one judgment per row. Dispatch phase=finalize
with that commit SHA and the successful start run ID. The runner restores the
original artifact to the same absolute directory, checks out the start source
revision, then runs the original finalize and status commands. This preserves
the existing absolute-path SHA validation without rewriting manifests.
Download job-search-final and verify status, CSV hashes, row coverage and
evidence links. Partial is not complete. No ratings until verified ranking.

## Integration limitations

The GitHub connector available in ChatGPT may support file writes, run logs and
artifact downloads but not workflow dispatch or transfer of local attachment
bytes. Check actual tool capabilities per session. When absent, manual dispatch
and input/artifact transfer are required; do not claim autonomous execution.
The remote workflow does not fetch Notion itself, and cannot independently
authenticate Notion read counts. Do not include private Notion project details
in inputs unless explicitly approved; retain them locally for review.
The first network probe and full real-data run are required before declaring
production readiness. If collector timeouts or site restrictions prevent
completion, report failure/partial according to the original contract.
