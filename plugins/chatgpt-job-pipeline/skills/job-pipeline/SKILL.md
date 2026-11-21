---
name: job-pipeline-chatgpt
description: Use when asked to run job_pipeline, prepare company-specific application documents, verify a Korean cover letter against Notion/GitHub evidence, or produce separate resume and cover-letter DOCX files. ChatGPT adaptation of the hos0ek71 job_pipeline workflow; preserves originals and never submits applications.
---

# ChatGPT Job Pipeline — portable T0–T6 coordinator

This is an **instructional skill**, not an implicit Orca/herdr/Codex subprocess launcher. Use connected services and available file/code tools. Do not attempt Mac absolute paths, `orca`, `herdr`, `gh auth status`, `task-create`, `send`, `worker_done` or Claude shell preambles in ChatGPT. For step details, read `references/task-specs-chatgpt.md`, `references/tool-map.md`, `references/validation.md`, and `references/motivation-guide.md`. The original upstream source is `hos0ek71/my_skiils/resume-forme/job_pipeline`.

## Input & preflight (T0)

1. Confirm a job URL **or the user's pasted posting**, the user's selected source resume DOCX, and the original cover-letter DOCX or a cover-letter section *within* the resume. A single `지원동기` section alone is not a cover letter. Never guess which local Mac file to use.
2. Read the original DOCX; preserve an immutable copy/hash. Source Word docs may come from ChatGPT attachments or Google Drive. If missing/unreadable, pause document creation; do not replace the source with invented text.
3. Connectors: GitHub (code/PR evidence), Notion (experience/context), Google Drive (file source or approved output storage), web (the official posting/company facts). If a required source is unavailable, report precise scope and stop the dependent stage; no fake rows or evidence.
4. The original supports only one company per run. If no custom company is given, use the job posting's legal company name. Keep verification times (Asia/Seoul) and source URLs.
5. Before calling any optional external API validation, require explicit user permission for sending the draft and evidence; `OPENAI_API_KEY` is a *local developer secret*, never put into the repo, logs, output files or prompts.

## Immutable policy carried over from the original

- **Resume stays fixed** except the short 2–3 sentence top `지원동기`. `핵심역량` is never edited, questioned, or recommended for edit.
- **Cover-letter four sections**: 성장과정, 성격사항, 교내외 활동, 지원동기 및 입사 후 포부. The last is detailed; the resume's `지원동기` is its nonverbatim 2–3 sentence summary.
- Preserve all original paragraphs, facts, anecdotes, numbers and section lengths unless the user explicitly resolves a mandated field limit. Preserve personal source facts even if absent from Notion. Do not misclassify "Notion에 없음" as contradiction.
- External evidence (Notion DB, verified GitHub PR/commit, official posting/company documents) and user-provided original documents are accepted fact sources. No new factual claims based on guesswork. Honor Notion's exact "하지 않은 것(주의)" limits and report automatic word corrections without changing source facts.
- For each project's *first mention in an answer section*, use verified **institution/course + project name**, not project name presented as a location. Don't invent institutional affiliations.
- No submission or field submission, mailing, checkbox acceptance, or form writing. Notion read-only; write candidates to `99_Notion기록후보.md` and obtain separate explicit approval for any later Notion mutation.
- Ask only about material **decisions** (deletion/change/replacement of verified applicant facts or job-sensitive disclosures), batch up to four at final gate; do not request facts already available in sources.
- Do not add audit notes, raw citation URLs, unverified claims, or limitation statements to submission documents. Keep citations and uncertainty in the evidence/audit files.

## State machine and evidence-first workflow

Create an isolated per-company output directory. With Python available, use `scripts/stage_gate.py init` and `mark`/`check` to enforce dependency and artifact checks; otherwise maintain equivalent in-chat state. Do **not** claim Python scripts run automatically from the skills-only plugin. Stage transitions:

```text
T0 → T1 ─┐
         ├→ T3 → T4 → T5 → T6
T0 → T2 ─┘
```

T1/T2 are independently collectible and can run concurrently if the runtime supports it. The remaining steps are sequential. Never mark a stage passed until input evidence and expected files are verified. Use stage labels as *verified/blocked/failed*, not artificial "worker done" receipts.

- **T1:** web or browser to obtain posting + official company proof; save `01_회사조사.md`, `.pipeline/keywords.txt`. Include legal name, role, location, employment terms, qualifications, deadlines, a minimum of two verified company facts with URLs and access date. If not verified, identify missing items and gate the stage.
- **T2:** use Notion `fetch` (to inspect data sources), `query_data_sources` separately for each source; page fetches when needed for details. Save `02_근거팩.md` with true read/total counts, page timestamps, and exact "하지 않은 것(주의)" strings. If the entire required DB cannot be read, block stage; do not replace with memory/assumptions.
- **T3:** consult `tailor_cover_letter` upstream principles; make `03_소재배분.md` (four unique primary experiences, one per section, each matched to a job requirement and evidence pointer) and `03_지원동기수정안.md` (detailed cover-letter motivation and separate 2–3 sentence resume motivation). Never fabricate four experiences when source coverage is short—block/ask for one missing decision/evidence.
- **T4:** consult `cover-letter` upstream principles and portable motivation guide; create `04_자기소개서.md`, `04_이력서지원동기.md`, `04_자소서리포트.md`. Verify no shortening, no evidence-free assertions, accurate program-first project mentions, and keywords with evidence. No DOCX conversion yet.
- **T5:** build `05_팩트체크.md` with each numerical, role, tech, outcome and company claim, evidence pointer, classification (verified external / user original / weak / missing / restriction violation), and suggested corrections. GitHub connector verifies actual PR/commit, not commit-shaped words. A same-session GPT audit has **less independence** than a separate Codex worker: disclose limitation. Optional `scripts/independent_t5.py` provides distinct stateless API review with explicit permission and **does not automatically verify the truth of cited facts**. Block T6 on `missing`, `violation`, or uncorrected audit notes; correct and re-run T5.
- **T6:** create two separate `이력서(회사).docx` and `자기소개서(회사).docx` from user originals; run `scripts/docx_guard.py` for supported layouts and invariants, otherwise use a deliberately reviewed equivalent (and document the differences). Verify complete Word pages visually where rendering tools are available. Save `06_서류점검.md`, `면접예상질문-회사.md`, `.last-review.md`, `00_파이프라인_요약.md`. If validation fails, report it; never pass an invalid document as submission-ready.

## Reporting

Output two Word files plus verified artifact links and a short audit: official company/job facts and date, Notion rows read (or access failure), source file checks, origin of every disputed statement, keyword coverage, allowed edits, T5 execution mode (same session or separate API), unresolved decisions/risks. End with "본인 말투 점검 → Word에서 전 페이지 확인 → PDF 저장 후 본인이 직접 제출". Only claim successful completion for stages actually completed. Do not run automatically in the background or claim a private plugin enables arbitrary external app permissions.
