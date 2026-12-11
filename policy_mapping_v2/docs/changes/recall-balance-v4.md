# Recall balance v4 (2026-11-25)

Profile: `contextual_v2_8_recall_balance` (latest). `recall_balance.VERSION = 'recall-balance-v4'`,
rules_version ends `+recall-balance-4`. Runs frozen under earlier versions replay unchanged.

## Why

The 09:27 run (v3) scored 85/94, the best so far, but lost six measures, and ChatGPT's row audit
(239 rows: 170 keep, 69 changes) found the same root causes. Details:
`docs/validation/five-run-review-2026-11-24/score-2026-11-25_09-27.md`.

## What changed, by root cause (all domain-general)

| Root cause | Example | Change |
|---|---|---|
| v3 coordination reading too broad | B21c tsetse programme planning "in consultation with" counties coded 9O | Coordination principle covers only standing intergovernmental mechanisms; a sector programme planned with counties is mapped by its own mechanism. Routing to 9O needs a mechanism word. (`matching/recall_balance.py`) |
| v3 "not a measure" reading too broad | S3-01 training institutions rejected as "designation of a body" | Only administrative, regulatory or advisory bodies are context; service-delivering institutions and facilities are measures. |
| Descriptions overstate force or role | B09 "establish" for "support the establishment"; rows 75 and 235 (ChatGPT) | New faithful-wording principle (Agents 1, 3, 5). Python flags a description that writes a power as a duty, "may be subject to" as always applying, or a supporting role as doing it; one Agent 5 call rewrites only the flagged descriptions before matching. (`evidence/measure_wording.py`) |
| Lettered items of one regulation power split too finely | S3-08 breeding regulations as 5 partial rows | The same call partitions each regulation-making list into measures; Python joins only consecutive items on one page, bound to the exact source span. |
| Missing clause citations | Many rows cited only "PDF p. 19" (ChatGPT: 18 citation fixes) | Python derives section, subsection and paragraph printed before the quote, only when the next printed section is exactly one higher (a lost number is never guessed). |
| Routing query from OCR text | S1-A11 "l ivestock" in the page text, so 1J never offered | Under recall balance the option query includes the candidate's own description. (`core/orchestrator.py`) |
| Quote check intolerant of OCR errors | S3-19 "dh" vs "on" | A quote that omits its paragraph marker is matched to the unique paragraph within 3 character changes and confirmed on the page image. (`evidence/legislative_repairs.py`) |
| Late seat added separately | B05-R seat (d) added in Stage 7 | A late seat next to an existing seat row of the same body is extended to the whole list; Stage 7 reconciliation lets the fuller row replace the row it contains. (`closure/omission_additions.py`, `matching/measure_reconciliation.py`) |
| Memorandum rows standing alone | Rows 205, 206 (ChatGPT) | Stage 7 reconciliation pairs every memorandum row with operative rows that share content words and tells Agent 5 that a memorandum summary of an operative row is the same measure even with other words or a different clause number; the operative row wins. |

## Tests

`tests/test_recall_balance.py` adds v4 regressions for each change above. Full suite log:
`docs/changes/recall-balance-v4-test-run.log`.

## Cost and limits

- One extra Agent 5 call per Proposed Bill (wording and lists), cached by fingerprint for resumes.
- Description rewrites change wording, so the next run will have new descriptions to adjudicate.
- Beekeeping regulations (§97) are not joined: each extracted quote repeats the section stem, so its
  position in the source is not unique.
- Still measured on one document only.
