# Acceptance criteria and safety checks

## Assertions

1. Origin unmodified: source resume and cover-letter SHA-256 equal to saved T0 snapshot before and after T6.
2. Resume integrity: only the short motivation block changed, and original embedded cover-letter elements removed if present; all other block XML, tables and paragraphs unchanged. In complex templates, `docx_guard.py` rejects mutation rather than treating a textual comparison as adequate.
3. `핵심역량` is immutable. No edits, proposals, or questions about that section.
4. Cover-letter sections retain their substantive facts, anecdotes, paragraphs and lengths. The content gate and character counts must be documented, with user approval for any mandatory exception.
5. No unsupported quantitative/technical claims, no "Notion에 없음" misinterpreted as contradiction, and every public company fact has URL and checked date.
6. No source citations, reviewer notes, fabricated affiliations, or limitation explanations in the user-facing application body.
7. T5: each statement has file/URL/row/commit pointer and verdict. `missing`, `violation`, and unremediated audit-leak blockers prevent T6. On repair, re-run T5. Even an independent model verdict is **not** proof of real-world truth without source verification.
8. DOCX must be valid ZIP, read by python-docx, rendered on **all pages**, visually checked, and if possible rendered/diffed. A passing `zipfile.testzip()` check alone is not a visual check.
9. Nothing is submitted externally; only drafts are generated. No Notion changes unless separately approved. Do not include API keys or connector tokens in output/zip/GitHub.
10. Tests must contain no actual personal resume, Notion export or API key. Only explicit private data consent may enable `independent_t5.py` API calls.

## Reviewer isolation modes

- `same_session`: default for ordinary ChatGPT skill. The model may audit sources and flag issues but is **not a separately spawned worker**; report as such.
- `api_independent`: optional external Responses API call with **fresh isolated request**, explicit `--allow-api` opt-in and env `OPENAI_API_KEY`. Data bundle is sent out to the user's OpenAI API project. The script emits machine-readable JSON. API cost applies. The validator checks response status/schema but cannot guarantee factual independence beyond a fresh context and explicit evidence boundary.
- `offline_fixture`: mocked reviewer response for unit tests; never use as real review evidence.

## Test strategy

- PII-free synthetic original resume and separate original cover letter, synthetic Notion facts; a real *public job posting URL* stored in fixture metadata (never claim actual authenticated Notion read).
- Positive: strict T0–T6 gating, 2 outputs, correct file words and source XML invariants, `zipfile` checks, document render and inspection.
- Negative: dependency bypass, missing artifact, duplicate source path, paragraph inside table, unapproved modification, API invocation without consent/key, malformed reviewer response, nonempty T5 blockers.
- A valid fixture does **not** prove an arbitrary live DOCX will preserve formatting; live integration requires a real job posting, real verified Notion page rows, a source DOCX, and a separate T5 if demanded.

## Manual reviewer checklist

Verify that company and applicant are accurate; paragraphs read naturally; job facts were not extrapolated; the two Word files have all original content under the allowed edit boundary; no leaking private sources to GitHub; no invalid line breaks/pages; and the reviewer correctly marks unknown data unknown.
