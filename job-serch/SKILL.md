---
name: job-serch
description: End-to-end verified job-search workflow for saved recruitment HTML, Notion applied-company filtering, detailed posting collection, evidence judgments, rank/evidence CSV, and optional Jobplanet ratings.
---

# Required entry point: verified harness

When executing the full job-serch process, read harness/SKILL.md and
harness/README.md, then use harness/run.py.

DO NOT produce a final ranking directly from the HTML list, or substitute an
ad-hoc CSV generator for a skipped collector. The verified sequence is:

1. For MCP workflows, read the three source UUIDs with the authenticated `get_notion_sources({})` tool before querying Notion, including when resuming evaluation. Export applied companies and verified Notion read counts for the local harness.
2. harness/run.py start: run the ORIGINAL build.py (which invokes extract.py),
   collect_postings.py, and pack_batches.py with stage gates.
3. Review all batch files and unavailability results; verify same posting IDs,
   the real job descriptions, and Notion evidence. Create a complete 판정.json.
4. harness/run.py finalize: invoke the ORIGINAL build_outputs.py under gates.
5. Only if ranking is verified, follow jobplanet-ratings/SKILL.md for the
   companies assigned to the ranked tier.

If local Python/script execution is unavailable, or Notion source evidence
cannot be obtained, stop and report the exact blocker. Never claim that source
scripts ran, invent stage logs, mark unreadable postings as ranked, or label
a partial execution as complete.

The source skill files and Python programs are preserved unchanged.
