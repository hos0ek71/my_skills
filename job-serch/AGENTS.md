# Instructions for coding agents working under job-serch/

For end-to-end job searches, the canonical execution path is
harness/run.py start -> reviewed judgment JSON -> harness/run.py finalize.
Read SKILL.md, harness/SKILL.md, and harness/README.md first.

- Do not replace original extractor/collector/batch/output scripts with
  improvised CSV writing.
- Do not skip collection or use a nonexistent/placeholder "ok" run manifest.
- Every stage must record a successful command exit AND validated outputs.
- Missing Notion evidence, lost row IDs, unreadable job descriptions, and
  incomplete judgments must be reported honestly, not guessed.
- Blocked sites: stop/recover using approved, non-bypassing means. No stealth
  scraping, CAPTCHA bypass, or fabricated text.
- Results with missing body coverage must stay PARTIAL even when a CSV exists.
- Never edit original scripts or skills as a workaround unless explicitly tasked.
- Run the harness offline test suite and preserve the GitHub CI workflow.
