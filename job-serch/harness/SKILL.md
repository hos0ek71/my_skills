---
name: job-serch-verified-harness
description: Enforce the full job-serch pipeline using original Python scripts, SHA256 stage manifests, output validators, and fail-closed finalization.
---

# Verified job-serch entry point

For a user request to execute job-serch on uploaded HTML, use the repo-local
harness/run.py, not an improvised CSV generator. Read README.md first.
The original SKILL.md files and Python scripts remain authoritative.

The harness requires:
- Full applied-company names exported from the specified Notion database.
- Genuine read/total counts for employment criteria and project evidence.
- Input HTML files and a writable Python environment.
- A separate AI/human judgment stage between start and finalize.

Run start, inspect manifest.json and all collector/batch outputs, create a
complete and sourced 판정.json according to rank-companies/references/output-format.md,
then run finalize. If access to Python execution or source evidence is missing,
report the blocker; NEVER fabricate a verified manifest, ranking, or command
execution. "partial" is NOT equivalent to "complete".

See README.md for command examples and exact completion contract.
