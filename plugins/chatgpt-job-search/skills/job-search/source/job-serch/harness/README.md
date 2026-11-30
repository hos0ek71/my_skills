# Verified job-serch harness

The harness runs the repository's extraction, collection, packing and output scripts.
It enforces execution order and verifies inputs, scripts and artifacts.

## Workflow

1. start: new-job-list-csv/scripts/build.py, which calls html-job-list-to-csv/scripts/extract.py
2. start: rank-companies/scripts/collect_postings.py
3. start: rank-companies/scripts/pack_batches.py
4. Human/AI review: read all batch files AND unavailable.md, compare actual posting
   text and Notion project evidence, then create one decision for EVERY row_id.
5. finalize: verify the steps, full judgment coverage, then run
   rank-companies/scripts/build_outputs.py and verify rank/evidence CSVs.

The harness does NOT automatically fetch Notion data or make AI judgments.
Export the full Notion "지원한 회사 목록" into applied.json first, using an
authorized Notion connector. Read the employment criteria and project evidence
too. Include their actual read/total counts in the --notion-scope argument.
A manually supplied file does not independently prove a Notion query occurred.

## Usage

From the repository root, on Python 3.10+:

    python3 job-serch/harness/run.py start \
      --html 1.html 2.html \
      --applied applied.json \
      --notion-scope "지원목록 45/45 · 취업 기준 15/15 · 프로젝트 4/4" \
      --out ./job-runs/2026-11-21

Use a new EMPTY output directory for each independent run.

The first command stops at status "awaiting_judgments". Review the following
files under the output directory:

    input-report.json
    채용공고.csv
    postings.jsonl
    summary.json
    nonit_titles.md
    unavailable.md
    batches/batch_*.md
    manifest.json

Prepare a complete 판정.json array using the ORIGINAL
rank-companies/references/output-format.md format, with one item for every
row_id. Never infer missing requirements or scores from job titles. An
unreadable post must be marked insufficient/check without unsupported scores.
If the website is blocked, report the obstruction and use a permitted manual
browser review only when you have actually recovered and verified the same
posting ID. The harness does not bypass logins, anti-bot controls, or CAPTCHA.

    python3 job-serch/harness/run.py finalize \
      --out ./job-runs/2026-11-21 \
      --judgments ./job-runs/2026-11-21/판정.json \
      --date 2026-11-21 \
      --guro-estimate

Optional: --weights custom-weights.json.

    python3 job-serch/harness/run.py status \
      --out ./job-runs/2026-11-21

A failed Collect or Pack can be retried using start --resume with the same
workdir and script hashes. The harness checks sealed Collect checkpoints and
archives unsealed files before retrying. For changed scripts or input, use a
new workdir or the MCP replay tool to record the original Run relationship.

## Completion contract

* Every original script invoked by the harness must exit successfully.
* Input, original script and staged artifact SHA-256 fingerprints must match.
* All input CSV rows must have actual collector status records; not_collected
  is NOT a valid collected state.
* All rows must appear in the prepared batch/unavailable set.
* Every row must have a reviewed judgment with a reason.
* Unreadable postings cannot receive ungrounded scores or "pass".
* Rank/evidence CSVs must preserve row IDs and Notion read-scope, link proof
  rows, and meet the 50% fact-coverage rule for ranked entries.
* Final status is "complete" only if all input coverage checks pass and every collected job was text-readable.
  Otherwise final status is "partial", with statuses and remaining limitations. A verified zero-result list produces header-only CSVs.
* Missing/failed stages, inconsistent counts or invalid outputs are "failed";
  neither "partial" nor "failed" should be presented as a completed ranking.

This does not certify that the AI's semantic judgment is correct or that the
Notion snapshot was genuinely obtained. External source authenticity and
interpretation still require evidence checking. A real execution harness is
stronger than relying on prompt instructions, but it cannot force all ChatGPT
answers through itself without a connected execution tool or an external
delivery gate.

## Tests

    python3 -m unittest discover -s job-serch/harness/tests -v

Tests are offline: the collector network stage is replaced by a stub in the
integration test. It verifies that the real extraction/build, packing and
final-output scripts are used and that failed collection is reported as partial.
