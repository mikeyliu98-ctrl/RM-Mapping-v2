# Provenance and differences from the full workflow

## Where the rules come from
- Profile: `contextual_v2_8_recall_balance` (the working paper's baseline, commit 14418b7), as frozen in run
  `outputs/2026-11-26_20-44-24_gpt-6-luna+docling-local/profile/` (profile sha256
  `bb26e97243274ada7e3e5bd9a5eb734532c6d6d11e392c713ee18bede51f2b88`).
- `rules_*.md`: the agents' instruction texts from that frozen profile, verbatim. Omitted: the
  "System audit logging and traceability (non-analytical)" sections, the v2.7 status boilerplate, and repeated
  copies of shared supplement paragraphs (each appears once per file, in profile order). The omission-audit file
  leaves out the row-validation sections, which are in `rules_validation.md`.
- `roadmap_criteria.json`: the profile's 129 Roadmap Actions (Matching Criteria v2.8 with the workflow
  calibrations folded into each Action's minimum match rule). The matching-logic flags shared by all Actions are
  stored once; flags that differ (domain Other markers and their specific-Action ranges) stay with the Action.
- Deterministic checks ported from the workflow code: `recall_routes` (required comparisons), the agrifood-nexus
  scope gate and the 6O water-service gate (`matching/recall_balance.py`, recall-balance-v5), the
  instrument-only rule (an instrument objection never excludes; label exported as Unverified), the
  Other-after-specific check, the inclusion-challenge eligibility rules (`CHALLENGE_CODES`, `ADMINISTRATIVE`),
  the status notices (proposal-status-1), range pairs (target-range-pairs-1) and the export format and checks
  (`core/excel_writer.py`, `core/export_validator.py`, with the paper's 13-column Policy Actions sheet).

## What is different (so results will not be identical to a workflow run)
1. One model plays all five agents. Agents 1 and 2 screen the same batch in one reading (separate action and
   target lists), not as two independent calls.
2. Page text comes from pdfplumber with a column-aware reading order, not Docling. Pages with no text layer are
   transcribed by viewing the page image. The workflow's targeted OCR repair, table-cell recovery and image audits
   of damaged quotes are not reproduced; the quote check accepts OCR-level differences and stores the exact page
   text, as the workflow's automatic-review rule allows.
3. The workflow's source-specific Python repairs and coverage scans (legislative coverage and gap scans, plan
   commitment cues, measure-wording repairs, source corrections, multiplier normalisation) are replaced by
   (a) the quote and number checks and (b) a general cue list (clauses, list items, commitment sentences,
   quantities) used in the omission audit.
4. Contested mappings are decided by one validation pass, not by Agent 5's two or three independent ballots.
   A second-look inclusion goes back to validation, which acts as the tie-break.
5. The omission audit is one full pass over the cue list (items it adds go through the normal steps), not up to
   three automatic passes.
6. Duplicate review happens once, before export, on pairs flagged by similarity.
7. The audit trail is `ledger.json` plus the review workbook, not hash-chained receipts and a logbook.
8. `tools/benchmark_score.py` labels rows by matching exact descriptions seen in earlier reviews, so it cannot
   score new wording; use `pm.py compare` against a workflow or benchmark workbook instead.

## Author decisions
- Included as an opt-in only: the one-row rule for list items sharing a Roadmap Action (30 Nov 2026), via
  `build --one-row-lists`. It is not part of the paper baseline.
- Consistent with the baseline already: a wrong code with no qualifying replacement is excluded, not mapped to
  Other (4 Dec 2026).
- Not included: general-v1 rulings (multi-sector targets, past/present-tense commitments, second linkage on
  Actions), which await the author's decision.

## Skill changes after testing (versions 1.1 and 1.2, 8 Dec 2026)
Principle: the skill must work on any policy document. Changes after a test address general patterns in how the
model applied the rules; they never add cues, regexes, readings or examples written from one test document's
misses (the same rule as `policy_mapping_v2/AGENTS.md`). SKILL.md examples are invented, not taken from the
Kenya benchmark documents.
- Options are not tied to the extractor's domain hint: the first matching screen prints all 129 Actions once,
  suggestions come from the hinted domain and from all other domains, and they include the "commonly confused
  with" codes named in the required options' own criteria. Suggestions only add comparisons; they never decide.
- Domain Other criteria are always printed in full, because their readings say which measures belong where.
- SKILL.md quotes, next to the matching and validation steps, rules the model under-applied: disqualifiers,
  the inherent-outcome principle, the Low rule, proposal-status on alignment, and burden-of-proof ruling H. The
  rule texts themselves are unchanged.
- The omission audit marks at most 8 pages per call, only pages that `coverage` has shown, with a note naming what
  was dismissed. The duplicate flag threshold is 0.8 description similarity.
- Removed in 1.2: comparison cues added in 1.1 from the first Vision 2030 test (land registries, irrigation,
  water works, land area). They were written from that document's misses.
- Known in-sample content in the baseline itself: the paper rules (plan-robustness-1 and the omission rules)
  quote one Kenya Vision 2030 sentence as an example ("KSh 80-90 billion…"), and some Roadmap readings were
  calibrated on the Kenya reviews. They are kept verbatim because they are the paper baseline. For a fair test of
  the skill, use documents that are not the two Kenya benchmarks, as the working paper's Section 8 recommends.
