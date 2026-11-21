# ChatGPT Job Pipeline (Skills-only plugin)

Original source: `resume-forme/job_pipeline/` in this private repository. **The Orca/herdr source is intentionally unchanged.** This adaptation is a new skills-only plugin, *not* a background worker, scheduler, or replacement MCP server. It uses tools connected to the current ChatGPT session; a plugin package cannot silently install or grant GitHub, Notion, or Google Drive permissions.

## Install

The root of this directory is a single Agent Plugins 1.0 package with `plugin.json` and `skills/job-pipeline/SKILL.md`. Package it as ZIP, create a private plugin, then **install/enable it in ChatGPT**. The original GitHub repository alone is not an auto-installed skill.

## Inputs

A publicly accessible job posting URL or user-supplied original posting, source resume DOCX, and source cover-letter DOCX (or embedded cover-letter section in the resume); accessible Notion experience and context databases are preferred. If the documents or DB are inaccessible, **stop and report missing input**, do not fabricate facts. You may use the local code runner to build and test documents; it does not gain access to the user's Mac path.

## Execution contract

T0 preflight → T1 job/company research ∥ T2 Notion evidence → T3 matching/draft → T4 final prose → T5 independent-evidence audit → T6 create two DOCX files and verify. Each task has explicit expected artifacts and stop conditions in `references/task-specs-chatgpt.md`. State tracking uses the local `scripts/stage_gate.py` JSON state machine when Python is available, otherwise a clearly reported in-session equivalent. **No unattended continuation after the conversation ends.**

- Never change the source resume or source cover letter. Resume body may change only in the designated top `지원동기` slot, and that must be 2–3 sentences. Leave `핵심역량` untouched; never put it in questions or proposed edits.
- Do not silently delete/shorten any original cover-letter fact, anecdote, paragraph or section; require approval if a formal length cap forces a reduction.
- No submission, application form entry, checkbox confirmation, email, or Notion mutation without user permission (for this pipeline, submit actions are out of scope entirely).
- Compare each factual claim with the original documents, Notion, or GitHub PR/commit; missing evidence must be flagged, not asserted.
- The ChatGPT-native T5 audit is **not** a new independent model session. Optional `scripts/independent_t5.py` calls the Responses API with fresh isolated context and explicit consent, but adds API cost and sends the supplied evidence payload to the API. See `references/validation.md`.
- DOCX handling is **fail-closed** for unsupported layouts, especially text distributed across multiple table cells or complex Word objects. Do not claim full template fidelity without whole-document visual review.

## Smoke-test

`python -m unittest discover -s skills/job-pipeline/tests -v` (from the plugin root) runs an offline, PII-free gate + XML/DOCX + reviewer parser test. `python skills/job-pipeline/scripts/demo_fixture.py --out /tmp/job-pipeline-demo` generates fabricated candidate documents and a 100%-synthetic T1–T5 run based on a **real public job-posting URL**. The demo checks technical gates, not live Notion connectivity or AI-authored writing quality. Always label synthetic evidence as synthetic.

Source public job posting used for the URL fixture: https://careers.kakao.com/jobs/S-4756 (카카오모빌리티 사내 IT 운영 담당자; this is a **test fixture**, not a job recommendation). The source job conditions can change; re-fetch the original in actual use.

## Files

- `skills/job-pipeline/SKILL.md` main instruction adapter
- `skills/job-pipeline/references/tool-map.md` tools, auth and failure handling
- `skills/job-pipeline/references/task-specs-chatgpt.md` portable T0–T6 specs
- `skills/job-pipeline/references/validation.md` invariant and acceptance checks
- `skills/job-pipeline/references/motivation-guide.md` paraphrased guidance from the original (no local path dependencies)
- `skills/job-pipeline/scripts/stage_gate.py` state machine
- `skills/job-pipeline/scripts/docx_guard.py` conservatively patches DOCX and validates it
- `skills/job-pipeline/scripts/independent_t5.py` opt-in external independent API audit
- `skills/job-pipeline/scripts/demo_fixture.py` offline smoke-test with fabricated data

## Real end-to-end prerequisites

A live job URL, source DOCX, connected Notion DB and GitHub project evidence, user-approved decisions, and a review of *all* rendered Word pages. Independent T5 further requires explicit API-data consent and `OPENAI_API_KEY`. Installing the plugin does not make those prerequisites available automatically.
