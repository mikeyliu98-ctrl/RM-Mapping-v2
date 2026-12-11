# Recall balance v1 · 24 November 2026

Profile `contextual_v2_8_recall_balance` is now the default for new workflows (`LATEST_PROFILE`). It is
`contextual_v2_8_clause_coverage` plus the seven fixes proposed in the
[five-run review](../../outputs/Livestock_Bill_Five_Run_Review_2026-11-24.md). Every new behaviour is
switched on by the frozen profile's `recall_balance_version`, so runs frozen under earlier profiles replay
unchanged.

## What changed

| # | Fix | Where | How it works |
|---|---|---|---|
| 1 | Exclusions get an independent check | `matching/recall_balance.py` (`challenge_exclusion`), called from `automatic_review.resolve_conflicts` | When Agent 3 and Agent 5 agree to exclude a candidate for a substantive Roadmap reason only (outcome, mechanism, object, qualifier, scale, better Action, instrument), one more Agent 5 review looks for the strongest supported linkage. It does not see the earlier reasons. Its answer must pass the full-criteria check used by the focused reviews. If it proposes an inclusion, a blind third ballot chooses between the exclusion and the inclusion, so two of three independent reviews decide. Source failures, non-policy text, composites, disqualifiers and corporate or staffing powers are never challenged. A failed or invalid challenge keeps the exclusion. |
| 2 | The instrument never excludes | `recall_balance.keep_linkage`; `exclusion_recovery.plan_recovery(uncapped_instrument=…)`; `mapping_recovery.review_exclusions` | If Agent 5's only objection is `WRONG_INSTRUMENT`, Agent 3's linkage is kept with G6 as the only failed gate. The existing checks then require Agent 3's full component assessment and a verified source, and export the label as `Unverified`. The bounded focused review still tries a source-bound correction of the label. Instrument-only reviews no longer count against the cap of 12 per document. |
| 3 | Governing mandate | `evidence/legislative_context.py` (`_governing_mandates`); rule text in `recall_balance.RULES` | For a Bill, each Part that establishes an institution and lists "The functions of the … shall be to (a) …" gets a `governing_mandate`: the institution heading, the stem and paragraph (a) only. It is attached to every candidate in that Part except corporate, financial and staffing powers. The rule lets the mandate's stated outcome satisfy the Roadmap outcome requirement; it cannot supply a missing intervention, object or mechanism. |
| 4 | Split function bundles | `evidence/legislative_repairs._split_lettered_functions` | Before Stage 6, a candidate quoting a list of separate functions or powers ("shall be to (a) …; (b) …") is split into one source-bound child per lettered item, each with its own §locator. Conditions ("unless"), definitions, membership lists, offences, rule-making lists and mostly administrative lists stay whole. The parent is kept in the audit log. |
| 5 | Cover every lettered item | `evidence/legislative_gaps` (`lettered=True`), `legislative_coverage.recover_numbered_measures` | Stage 5 lists every item of a function or power list that no accepted candidate covers (at least 60% word overlap with a quote on the same or a neighbouring page). Each becomes a cue for the existing original-image review, which must confirm the clause and quote before a candidate is created. Administrative items are not cues. |
| 6 | Calibrated code choices | `recall_balance.CALIBRATION` | Reviewed interpretations appended to 1C (disease control and quarantine), 1J (input and product quality regulation), 6O (rangeland stewardship) and 9O (national–county and stakeholder coordination). |
| 7 | Cheaper Stage 7 | `closure/omission_additions.filter_additions(near_duplicates=True)` | An action draft whose quote restates an existing candidate's quote on the same page (word overlap ≥ 85%) is dropped before matching. Targets keep the exact-match rule. |

The scoring used in the review is now a tool: `python -m policy_mapping_v2.tools.benchmark_score RUN.xlsx …`.
It reproduces the review's figures exactly (R1–R5: 77, 57, 66, 70, 71 correctly mapped Core measures).

## Decisions taken in your name

Fixes 3 and 6 change interpretation, which the review flagged for sign-off. They were implemented on your
instruction to proceed. They live in one file (`matching/recall_balance.py`) and are hashed into the profile.
To revert either one, edit `RULES` or `CALIBRATION` there. That produces a new profile fingerprint.

## Cost

Each challenged exclusion costs one Agent 5 call, plus one more ballot when the challenge proposes an
inclusion. On the Livestock Bill that is roughly 60–80 extra calls in Stage 6, partly offset by fix 7
(about 80 fewer Stage 7 candidates). Fix 5 adds at most one image review per page with uncovered items.

## Tests

`tests/test_recall_balance.py` (19 offline tests) covers every fix: challenge confirmed, challenge won and
lost on the third ballot, invalid challenge, cases never challenged, earlier profiles untouched,
instrument-only inclusion, the uncapped instrument queue, mandate binding, lettered cues, bundle splitting
and lists that stay whole, Stage 7 near duplicates, and benchmark label matching.

Full suite on the Mac: **539 passed** (520 before, plus the 19 new tests), with no failures. Log:
[`recall-balance-v1-test-run.log`](recall-balance-v1-test-run.log). Two existing tests were adjusted: one now
compares the legacy criteria with `contextual_v2_8_clause_coverage` (the latest profile intentionally changes
four criteria), and the instrument-export test passes unchanged once an inclusion kept with an `Unverified`
label still gets its uncapped correction review.

## How to measure it

Paid runs were not started. Proposed protocol:

1. Take R4's saved Stage 5 (`outputs/2026-11-24_15-43-01_gpt-6-luna+docling-local`) and run three Stage 6→8
   replicates with this profile, through the repeatability series. Fixes 1–3, 6 and 7 act in Stages 6–7.
2. Run one full run from saved Stage 1, because fixes 4 and 5 act at Stages 5 and 6.
3. Score all four workbooks together with `tools/benchmark_score.py`, and adjudicate the new descriptions
   it lists.
4. Accept if every replicate reaches at least 80/94 correctly mapped Core measures, pairwise agreement is
   at least 90%, there are no new wrong codes and no Exclude-row inclusions.
