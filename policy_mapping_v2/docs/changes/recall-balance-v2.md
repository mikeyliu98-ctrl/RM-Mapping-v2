# Recall balance v2 · 25 November 2026

The first full run on recall balance v1 (`outputs/2026-11-24_22-51-14_gpt-6-luna+docling-local`) correctly
mapped **77 of 94** Core measures. That ties the best earlier run (11:28) and is three short of the
80-measure gate. Missing measures fell from 14 to 7. Twelve measures were newly correct and twelve lost
credit. The table below traces every Core measure that was not correct to its cause. Scores come from
`tools/benchmark_score.py`. The 99 new descriptions it flagged were adjudicated and added to the
adjudications file under "Run 2026-11-24 22:51". The result agrees with Codex's independent review
(`outputs/2026-11-24_22-51-14_gpt-6-luna+docling-local/benchmark-evaluation.md`).

## Why 17 Core measures were not correct

| Cause | Measures | What happened | v2 change |
|---|---|---|---|
| v1 calibration too broad (1C) | B21a, B21c, B21f | The 1C rule pulled standards enforcement, programme planning and research coordination by the Tsetse Council into 1C. The benchmark keeps them in 1J. | 1C is now direct animal-health delivery only. Planning, coordination, enforcement, policy advice, research coordination and resource mobilisation by an eradication agency stay in 1J, and tsetse land rehabilitation goes to Soil and Water. |
| v1 calibration too narrow (9O) | B14-R | The phrase "internal administration of a single body" made Agent 5 exclude the Vaccines Institute's stakeholder board seats, with a disqualifier code that blocked the challenge. | 9O now names stakeholder board and council seats, and their appointment safeguards, as participation mechanisms. Ex officio seats, quorum, meetings and staffing are excluded. |
| Outcome not restated | S1-A28 hive products, S1-A22 infrastructure standards, B41 leather-goods manufacturers, S1-A25 performance recording | Agents 3 and 5 both excluded these because the clause states no outcome. The challenge confirmed three exclusions. On S1-A25 the challenge proposed 1A, and the tie-break ballot rejected it. | New 1J reading: a statutory function to regulate, license, register, inspect or set standards for a livestock value chain qualifies for Livestock Other without restating its outcome. New 1A reading: genetic-improvement services (performance recording, genetic evaluation, pedigree, germplasm, breeding programmes and centres) carry their productivity outcome. |
| Instrument label still excluded | S3-28 abattoir food safety, B05-E nomination safeguards | Agent 5 excluded on the instrument alone, and both focused reviews failed with "Instrument status cannot waive…". The model writes gates as "G6 (Instrument type)" or "G6: reason", which failed the strict check for G6. Three other reviews failed over an unsupported or unchanged label correction. | Gate IDs are normalised. Under recall balance an instrument problem never fails a review. An unsupported correction is dropped and the label exported as `Unverified`, and a confirmed original label is kept. |
| Extraction split one measure | B06 (§33(b) in three rows), S1-A23c (board seats §9(1)(f) and (g) in two rows) | Agent 1 split one lettered paragraph, and one board's stakeholder seats, into fragments. Each fragment earns only partial credit. | Before matching, Python joins source-adjacent fragments that share one lettered paragraph, or are consecutive stakeholder seats of one board list. The joined candidate has a verbatim span quote. Function lists remain split, and ex officio seats are not joined. |
| Bundled reference definitions | S3-08, S3-01, S3-03, S3-11, S1-A33 (partial) | The benchmark defines these as bundles across several clauses or sections. Extraction captured the parts separately. | Not changed: a general rule cannot know these groupings. |

## Cost and time

Stage 6 took 27 minutes, against 17 for the 15:43 run.

- **Focused reviews:** 72, against 12. They ran four at a time. In v2 they use the page-scheduler width (up to 16).
- **Inclusion challenges:** 84 confirmed the exclusion and 9 went to a vote; 4 were included. None of the four was a Core measure. v2 challenges only near misses, where Agent 3 matched the intervention and object of some option. On this run that would have meant 46 challenges instead of 75.

## Operational note

One focused review (D001-A00140) failed with a `KeyError` on a module name at 22:19 UTC. At that moment the console code was being edited while the run was executing inside the console's process. The candidate still ended correctly mapped. Code should not be edited while a run is in progress.

The project folder is in iCloud Drive. Sync created `progress/index 2.md` and `checkpoints/exclusion-recovery/e7a52d984e7ed5b1 2.md` in this run. A duplicate of a checkpoint or call receipt could be read as a second record. Keeping `outputs/` out of iCloud sync avoids this.

## Tests

`tests/test_recall_balance.py` adds tests for:

- labelled instrument gates
- unsupported or confirmed label corrections
- the near-miss challenge filter
- the narrowed calibrations
- joining paragraph fragments and stakeholder seats, while keeping separate functions and ex officio seats apart

Full offline suite on the Mac: **545 passed**, with no failures ([log](recall-balance-v2-test-run.log)).

## Expected effect

If each change works as intended on a rerun, the 10 Core measures above (3 + 1 + 4 + 2) and the 2 joined partials would become correct. That would be at most 89/94. Run-to-run variance still applies: compare at least three runs.
