# Recall balance v5 (2026-11-26)

Profile: `contextual_v2_8_recall_balance` (latest). `recall_balance.VERSION = 'recall-balance-v5'`,
rules_version ends `+recall-balance-5`. Runs frozen under v4 are not resumable on this code.
Review and evidence: `docs/validation/kenya-vision-2030-review-2026-11-26/improvement-plan.md`.

## Why
First test on a non-legislative document (Kenya Vision 2030, run `2026-11-25_23-57-38`). v1–v4 were
tuned on the Livestock Bill, where every measure is in-domain, so each change pushed toward
inclusion. On a national plan this produced 13 rows matching Exclude references, mostly general
governance coded 9A/9O, and missed market and land-use measures because routing and Other
readings were written from livestock vocabulary.

## What changed

| Plan step | Change | Where |
|---|---|---|
| 1–2 | **Agrifood-nexus scope gate.** A final decision on 9A, 9M, 9N, 9O or 0L is excluded (MISSING_QUALIFIER, event `SCOPE_GATE_EXCLUDED`) unless the measure's own description, quote or coverage names an agrifood, food, natural-resource, land, water or rural term (9A may instead name a vulnerable group, per its disqualifier; 9O may instead be a social-protection mechanism or an equity- or vulnerable-group-targeted fund or credit). Headings and surrounding context are not read. Runs on every final decision in `resolve_conflicts` (first validation, inclusion challenge, majority vote) and on late recoveries in `settle_mapping`. Matching instructions, 9A/9M/9N/9O calibrations and a new "Agrifood nexus" principle state the same rule. | `matching/recall_balance.py` (`scope_gate`, `scope_failure`), `matching/automatic_review.py` |
| 3 | **Routing.** Crops terms now include agriculture, farm, smallholder, agro-, primary producer, producer business, sugar, coffee. New routes: producer markets/value addition/co-operatives → 3L, 3N (+1J/2J); general agriculture → 3N; land-use policy/plan → 6O, 0H, 6M. | `SECTOR_TERMS`, `_PATTERNS`, `recall_routes` |
| 4 | **Other readings.** 6O admits national or agricultural land-use policies and master plans, irrigation expansion without an efficiency condition, and water conveyance or harvesting works. 3N admits measures on agriculture or agricultural products generally. | `CALIBRATION['6O']`, `['3N']` |
| 5 | **target_context repair.** "... from the baseline" with no baseline and no added-amount wording becomes "... target value" (`TARGET_CONTEXT_ENDPOINT_NORMALIZED`). Deadlines such as "by 2012" are not read as amounts. | `workflow/response_normalization.py`, `workflow/transport.py` (v5 profiles only) |
| 7–9 (prompt) | Agent 1: screen every item of a prose list; one mechanism per candidate; decide status from the whole document. Agent 2: a count or range inside an action sentence is also a target; context rule. | `EXTRACTION_SUPPLEMENT`, `TARGET_SUPPLEMENT` |
| 10 (prompt) | Matching and validation: an adopted national vision, plan or strategy with scheduled projects uses "Approved measure. Implementation is planned or pending." | `apply_profile` |

Not done in this version (see plan): Agent 5 revision of target fields (6), a deterministic
prose-list coverage checkpoint (7), a focused Agent 2 call on action spans (8), title metadata,
photo-only pages in Stage 1 (11; an OCR-empty image page cannot be told from a failed scan without
another vision call), and a generalised `benchmark_score.py` (12).

## Offline replay on run 2026-11-25_23-57-38 (deterministic parts only, benchmark reference 1.2.1)
- Scope gate: removes 12 of 13 Exclude-reference rows (remaining: electoral non-discrimination for
  women, 9A) and 11 Borderline rows. Keeps every row with an accepted code (land disputes 9A,
  hydro-met 0L ×2, social protection fund 9O, youth enterprise fund 9O, human-rights alignment 9A).
- 9O exception (user decision 26 Nov, reference 1.2.1): a social-protection mechanism, or a fund or
  credit mechanism aimed at equity or a named vulnerable group (devolved funds against inequality,
  youth enterprise fund), passes without an agrifood term. Housing, facilities, training, informal
  finance without an equity target and general governance still fail.
- target_context: all 6 wrong values corrected; would also have prevented the three Stage 6
  rejections (boarding schools, canal, vouchers).
- Routing and prompt changes need a live run to measure.

## Tests
`tests/test_recall_balance_v5.py` (38 tests, Kenya run wording and Livestock controls). Linux check
without Docling/PyMuPDF/OpenAI: the existing suite's failure set is unchanged (189 environment
failures; 401 → 439 passes). Run `tools/Run Tests.command` on the Mac for the full suite.

## Next measurement
Run Stages 3–8 on the locked Stage 2 for Kenya Vision 2030 and for the Livestock Bill. Gates:
Livestock ≥80/94 correct and no Exclude rows (no regression from v4); Kenya Exclude rows ≤1 and
Core actions correct ≥ the 23-57-38 run (14/21).


## Live measurement and fixes (26 Nov, run 2026-11-26_09-25-31)
See `docs/validation/kenya-vision-2030-review-2026-11-26/score-2026-11-26_09-25-31.md`.
- Kenya: Core actions 15/21 correct (0 wrong), Core targets 11/13, Exclude rows 13 → 2.
- Livestock: 88/94 correct core by manual adjudication (v4: 83–85), 0 Exclude rows.
- Fix 1 (10:18): the scope gate also reads the Python-verified governing clause of a legislative
  measure and a sector-named document title, with OCR-spaced long terms; it had removed six Livestock
  9O/0L measures whose quotes only say "the Board".
- Fix 2 (10:20): Agent 1 supplement rewritten as recall-first; "candidate or rejection" had raised Kenya
  discovery WRONG_OBJECT rejections from 10 to 43.
- Tests: 43 in `tests/test_recall_balance_v5.py`.
