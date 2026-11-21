# ChatGPT porting audit (automatically generated)

This report is a **compatibility checklist**, not a completed ChatGPT plugin.
Skill originals are preserved. Do not install or execute unreviewed shell commands.

## Needed adaptations

- Treat `SKILL.md` as instruction data, not as automatically executable code.
- Replace Claude-only tool calls with available ChatGPT tools/connectors.
- Replace shell preambles and machine-local state with portable user-provided or connected data.
- Validate references, dependencies, and scripts before declaring a skill usable.
- Package the vetted instructions/tools as a ChatGPT plugin if automatic reuse is desired.

## Per-skill flags

### `job-serch/compare-job-list-csv`
- Shell execution / preamble: 1 match(es) requiring review
- External state / scripts: 1 match(es) requiring review

### `job-serch/html-job-list-to-csv`
- Shell execution / preamble: 1 match(es) requiring review
- External state / scripts: 2 match(es) requiring review

### `job-serch/jobplanet-ratings`
- Shell execution / preamble: 1 match(es) requiring review
- External state / scripts: 1 match(es) requiring review

### `job-serch/new-job-list-csv`
- Shell execution / preamble: 1 match(es) requiring review
- External state / scripts: 2 match(es) requiring review

### `job-serch/rank-companies`
- Shell execution / preamble: 2 match(es) requiring review
- External state / scripts: 3 match(es) requiring review

### `resume-forme/cover-letter`
- Claude runtime / env: 42 match(es) requiring review
- Claude tool names: 12 match(es) requiring review
- Shell execution / preamble: 20 match(es) requiring review
- External state / scripts: 8 match(es) requiring review

### `resume-forme/job_pipeline`
- Absolute machine paths: 6 match(es) requiring review

### `resume-forme/review`
- Claude runtime / env: 27 match(es) requiring review
- Claude tool names: 5 match(es) requiring review
- Shell execution / preamble: 24 match(es) requiring review
- External state / scripts: 10 match(es) requiring review

### `resume-forme/tailor_cover_letter`
- No obvious portability markers; manual review still required.
