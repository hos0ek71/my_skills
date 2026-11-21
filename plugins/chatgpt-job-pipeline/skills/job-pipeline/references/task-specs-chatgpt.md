# Portable job_pipeline stages — T0 to T6

Derived from `resume-forme/job_pipeline/references/task-specs.md` v3. These are **task specs for ChatGPT**, not Orca worker-prompt files. Adapted stages preserve the immutable rules in `SKILL.md`. A real full run requires the original application documents and verified connected evidence.

## T0 Preflight
Inputs: posting URL or pasted original, company name (if given), source resume DOCX, source cover letter DOCX or embedded cover-letter section, user-selected destination, connector access. Record `source_resume_sha256`, `source_cover_sha256`, date and source URLs; no assumption of local Mac file paths. If an original is missing, stop before T3 and T6. Do not treat a 2–3 sentence resume motivation as the full cover letter. Test runs use synthetic inputs named `_test` and never call APIs or submit.

## T1 Posting and company research (T0 dependency)
Build `01_회사조사.md`: legal name, title, team, duties, required/preferred criteria, location, employment type/duration, deadline, application document restrictions, job posting source URL and access timestamp. Gather at least two *relevant* independently cited company/product facts and record the official source; no guessed numbers. Mark unsupported fields "미확인". Build `.pipeline/keywords.txt` with `# 필수` / `# 우대` lines, synonyms separated by `|`; use job requirements actually read. Condition: public job page or user-supplied original checked, company facts >=2 with URLs, material missing fields surfaced.

## T2 Notion evidence (T0 dependency)
Read experience and context data sources **separately**; use Notion fetch for actual schema before query. Fetch all pages/cursors and detail text where needed; include page last edited timestamp. `02_근거팩.md`: `경험 DB 읽음 N/N행 · 컨텍스트 DB 읽음 M/M행 · 읽지 못함 0` (use actual numbers only), role, exact contribution, problem/action/result, qualifying proof, forbidden claims, job preferences. If Notion access is missing or partial, `blocked`, not fictitious `0/0` success. Notion remains read-only.

## T3 Draft matching (T1 + T2)
Consult upstream `tailor_cover_letter` (`resume-forme/tailor_cover_letter/SKILL.md`) when GitHub access exists and `references/motivation-guide.md`. `03_소재배분.md`: four entries for 성장과정 / 성격사항 / 교내외 활동 / 지원동기 및 입사 후 포부, each with unique primary anecdote, JD criterion, and exact original or Notion evidence location. Preserve applicant's original personal anecdotes in the first two entries. Separate row for resume motivation (may reuse experiences across **documents**). `03_지원동기수정안.md`: 2–3 sentence resume summary plus detailed cover-letter Why-us / experience / near-term plan. Gate: four supported entries and no duplicated primary experience across sections.

## T4 Writing and editing (T3)
Consult upstream `cover-letter` (`resume-forme/cover-letter/SKILL.md`) and local motivation guide. Draft `04_자기소개서.md` with four headings `## 항목 : 소제목`, full original content preserved, meaningful 500-ish-character paragraph structure where useful. No metadata, sources, or uncertain factual claims in the submitted body. Create `04_이력서지원동기.md` as 2–3 nonverbatim sentences. `04_자소서리포트.md`: per-section before/after length, keyword matched/required, not-invented sources, zero unapproved removed facts, forbidden wording fixes, risk and humanization review. Gate: no shortened section, source mapped claims, no prohibited wording.

## T5 Evidence audit (T4)
Generate `05_팩트체크.md`: every numerical, technical, affiliation, role, company and outcome assertion with sentence, location, evidence URL/path, verdict and proposed repair. Verdicts: `verified_external`, `user_original`, `weak`, `missing`, `violation`. `weak` requires a human-visible note; `missing` / `violation` / leakage of reviewer notes block T6. Compare against resume (except immutable 핵심역량); check location/institution-first project names; match 2–3 resume sentences to relevant job duties. If using `scripts/independent_t5.py`, record exact separate reviewer model, explicit data-transfer approval and response. The isolated reviewer only reviews the evidence supplied, not external live sources. If same ChatGPT conversation performs T5, explicitly report *not independent*.

## T6 Two-DOCX assembly and review (T5)
`이력서(회사).docx`: copy source Word and remove only embedded cover letter, replace the resume motivation slot; other sections unchanged, absolutely no changes in 핵심역량. `자기소개서(회사).docx`: preserve base cover letter formatting where safely supported, four full sections, title and company/role/applicant labels from verified source data. For unsupported layouts (e.g. motivation field in a table or content controls), **stop and require specialized OOXML manual adaptation** instead of silently flattening or recreating. `scripts/docx_guard.py` supports simple block-paragraph original templates and verifies strong invariants. Also check all pages visually with document renderer. Save `06_서류점검.md`, `면접예상질문-회사.md` (30–40 grounded questions), `.last-review.md`, `00_파이프라인_요약.md`, draft `99_Notion기록후보.md` only if needed. Decisions max 4, only for factual changes or job-sensitive disclosures. No automatic submission or Notion writes.

## Dependency and failure gates

| Stage | Dependencies | Minimum output files | Hard failure |
|---|---|---|---|
| T1 | T0 | `01_회사조사.md`, `.pipeline/keywords.txt` | no JD / unsupported company fact |
| T2 | T0 | `02_근거팩.md` | unread Notion rows / missing source |
| T3 | T1,T2 | `03_소재배분.md`, `03_지원동기수정안.md` | missing evidence or repeated primary material |
| T4 | T3 | `04_자기소개서.md`, `04_이력서지원동기.md`, `04_자소서리포트.md` | invented facts / shortened original section |
| T5 | T4 | `05_팩트체크.md` | uncured `missing` / `violation` |
| T6 | T5 | two DOCX plus `06_서류점검.md`, `면접예상질문-회사.md`, `.last-review.md`, `00_파이프라인_요약.md` | document diff / document validation / visual review fail |

A missing required source never becomes a blank successful artifact. New outputs must be kept separate from source files; check final document ZIP integrity and hashes. System state is recorded by the actual run, not by hidden background tasks.
