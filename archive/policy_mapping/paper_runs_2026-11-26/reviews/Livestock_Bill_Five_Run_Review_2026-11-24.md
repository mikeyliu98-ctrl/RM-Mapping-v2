# Livestock Bill: review of the latest five runs

**Document:** The Livestock Bill 2024 (Kenya, 83 PDF pages, no numeric targets). **Benchmark:** `Policy_Mapping_Accuracy_Benchmark_Livestock_Bill_2024_v2_2026-11-23.xlsx`, 94 core reference measures. **Reviewed:** 24 November 2026. No API calls were made.

## Summary

- **Accuracy has improved, but it is erratic.** Correctly mapped core coverage ranged from **57 to 77 of 94** (61–82%), compared with 37–48 in the 23 November runs.
- **The pipeline already finds almost everything.** Between them, the five runs correctly mapped **87 of 94** core measures, but only **42** were correct in every run. Each run keeps a different random subset.
- **Stage 6 is where measures are lost.** 102 of the 129 lost measure instances (79%) were valid candidates that passed the evidence gate and were then excluded during Roadmap matching or Agent 5 validation. Only 3 were never extracted.
- **Two rules cause most exclusions:** "no qualifying outcome" (49) and "wrong instrument label" (38).
- **Stage 6 is also where the instability comes from.** Re-running it on identical inputs flipped **20%** of include/exclude decisions. Re-running Stage 7 on identical inputs flipped none.
- **No two runs had the same code.** Each of the five used a different rule-profile hash, so improvements cannot be told apart from noise. The 23 November replicates did share settings, and they still scored 37, 40 and 46.

## Runs reviewed

| ID | Run | Type | Reused from parent | Profile | Models (effort) |
|---|---|---|---|---|---|
| R1 | 2026-11-24_11-28-54_gpt-6-luna | Full run from saved Stage 1 | — | ff05 | Luna: A1–A4 low, A5 high |
| R2 | 2026-11-24_13-37-30_gpt-6-luna+docling-local | Full run from upload | — | 73ad | same |
| R3 | 2026-11-24_14-48-57_gpt-6-luna | Stage 6→8 test | R2 stages 1–5 | 5663 | same |
| R4 | 2026-11-24_15-43-01_gpt-6-luna+docling-local | Full run from upload | — | b4e3 | same |
| R5 | 2026-11-24_17-07-19_gpt-6-luna | Stage 7→8 test | R4 stages 1–6 | 0c22 | same |

The pairs isolate the stages. R2 and R3 differ only in stages 6–8, and R4 and R5 differ only in stages 7–8.

## Accuracy against the benchmark

| Run | Action rows | Full core measures | **Correctly mapped** | Wrong code | Partial only | Missing |
|---|---:|---:|---:|---:|---:|---:|
| R1 | 142 | 80 | **77 (82%)** | 3 | 0 | 14 |
| R2 | 104 | 59 | **57 (61%)** | 2 | 1 | 34 |
| R3 | 126 | 68 | **66 (70%)** | 2 | 3 | 23 |
| R4 | 135 | 72 | **70 (74%)** | 2 | 2 | 20 |
| R5 | 135 | 74 | **71 (76%)** | 3 | 2 | 18 |

When a measure is found, its Roadmap code is right 96–97% of the time. Almost all of the shortfall is recall: measures that end up in no final row.

## Where the measures are lost

Each lost measure instance (core measure × run, 129 in total) was traced through the candidate ledger. The trace follows extraction, the evidence gate, Agent 3 matching and Agent 5 validation, and then Stage 7.

| Where | Count | Share |
|---|---:|---:|
| **Stage 6, Agent 3 excluded** (Agent 5 agreed) | 77 | 60% |
| **Stage 6, Agent 3 matched, Agent 5 overturned** | 24 | 19% |
| Stage 7, recovered candidate excluded | 1 | 1% |
| Wrong Roadmap code | 12 | 9% |
| Only a narrower row survives | 8 | 6% |
| Merged into a broader row | 4 | 3% |
| Never extracted (Stage 3 and Stage 7) | 3 | 2% |
| Rejected at the Stage 5 evidence gate | 0 | 0% |

Reasons recorded for the 102 Stage 6/7 exclusions:

| Reason (error code) | Count | Typical case |
|---|---:|---|
| No qualifying outcome (`WRONG_OUTCOME`, G11) | 49 | "Regulate production, processing, sale and importation of hive products" is excluded in all five runs because the clause itself states no outcome. Agents are told not to borrow the outcome from the institution's mandate or the Act's objects. |
| Instrument label (`WRONG_INSTRUMENT`, G6) | 38 | "Establish strategic livestock feed reserves": Agent 3 matched it to 1J (Medium), and Agent 5 rejected it only because the instrument type was wrong. The same happened to rehabilitating tsetse areas (6O) and breed satellite centres (1A). |
| Bundled clause (`COMPOSITE_ACTION`, G4) | 7 | §86(a)+(b) breeder rights and §33(b) standards plus certification were rejected as a bundle and never split. |
| Evidence incomplete (G7) | 5 | Feed licensing §93(1), Genetic Centre board seats |

The full lists are in [`docs/validation/five-run-review-2026-11-24/`](../docs/validation/five-run-review-2026-11-24/README.md).

### The seven measures never correctly mapped

| Ref | Measure | Why |
|---|---|---|
| S1-A28 | Regulate hive products (§12(1)(f)) | Extracted every time; no outcome in the clause |
| S1-A33 | Designate testing laboratories (§16) | No outcome; "tests' object not specified" |
| B38 | Leather industrial parks (§58(b)) | Instrument label, then no outcome |
| S3-03 | License commercial breeders (§83) | No outcome or genetics pathway |
| S3-12b | Sterilise carcass-derived feed (§96(2)(i)) | No outcome; once absorbed into a broad §96 row |
| S3-11 | Feed-container information and label approval (§94) | Split into two half-rows (Partial) |
| S3-18 | National–county coordination (§99(2)(o)) | Found every time, but coded 1J instead of 9O |

## Why stability is poor

1. **Exclusions get no independent check.** Agent 5 votes (a second review, then a third) run only when Agent 5 *disagrees* with Agent 3. When both lean towards exclusion, a single correlated judgment is final. Inclusions, by contrast, face adversarial review. Borderline valid measures therefore drop out at random: re-running Stage 6 on identical candidates (R2 vs R3) flipped **64 of 326** include/exclude decisions and 28 alignment ratings. Code: `matching/automatic_review.py`, `resolve_conflicts`.
2. **The outcome rule asks a question the text cannot settle.** A Bill lists agency *functions* without restating why. The supplement in `evidence/legislative_context.py` says Act-wide principles are "not proof" and that sibling functions must not be "borrowed", but it also says to use context "when its scope actually governs this measure". The model resolves that tension differently each time. "Produce and distribute germplasm" (§52(c), Genetic Resources Centre) was excluded in R2 and R3 and accepted in R1, R4 and R5.
3. **A label problem vetoes the mapping.** Instrument classification is a separate output field, yet `WRONG_INSTRUMENT` can turn a correct Roadmap match into EXCLUDE. Instrument-only exclusions skip voting and wait for focused review, which is capped at **12 per document**. All four runs hit the cap while roughly 250 candidates were excluded.
4. **The code changes faster than it is measured.** Each of the five runs had a different rule profile. The repeatability gate in the README (above 95% agreement) has never been tested on fixed code. Pairwise agreement on correctly mapped measures is **65–73%** between full runs and **99%** between R4 and R5, which differ only in Stage 7.
5. **Extraction granularity varies.** Stage 3 produced 287, 346 and 311 candidates in the three full runs. Usually something downstream catches the omission, but list items sometimes merge or split differently. The §80 training functions, for example, become sub-rows without the "establish institutions" parent (S3-01 is Partial in 4 runs).

Stage 7 is not a stability problem but it is inefficient. It proposed 92 new candidates and accepted 11, and its re-run changed one measure.

## Solutions

The first three address about 80% of the losses and most of the instability. Each can be tested offline, or with Stage 6→8 range tests on a fixed Stage 5.

| # | Change | Where | Losses addressed | How to test |
|---|---|---|---|---|
| **1** | **Give exclusions an independent check.** Send any candidate that passed Stage 5 and is excluded only for outcome (G11), instrument (G6), mechanism or object (G9/G10) to an independent Agent 5 review in *inclusion-challenge* mode ("find the strongest supported match, or confirm none"). Decide by majority with Agent 3 and the first validation, reusing the existing voting code with a trigger on exclusions as well as conflicts. Leave clear non-policy text (corporate powers, accounting, staffing) out of it. | `matching/automatic_review.py` | 77 exclusions and most of the 20% flip rate | 3× Stage 6→8 on R4's Stage 5, same profile. Expect R4's 70 to approach the 87 union, with pairwise agreement ≥ 90%. |
| **2** | **Never exclude on instrument alone.** `WRONG_INSTRUMENT` should not change the Roadmap outcome. Correct the label, or export it as `Unverified`, which the schema already allows, for every case, with no 12-review cap. | `automatic_review.py` (instrument-only branch), `mapping_recovery.py` `INSTRUMENT_RULES`, `exclusion_recovery.py` `max_candidates=12` | 38 | Replay the saved R2 cases: feed reserves (S1-A02), tsetse rehabilitation (B23), satellite centres (B35), leather inputs (B45). They should map with a corrected or `Unverified` label. |
| **3** | **Bind the governing mandate.** When a function sits under an institution whose establishing or purpose clause states an outcome (the Genetic Resources Centre, the Regulatory Authority over input quality), attach that clause as `governing_mandate`. A substantive function then inherits the outcome. Keep the negative controls: corporate powers, borrowing, staffing, generic "perform functions". | `evidence/legislative_context.py`, `matching/reviewed_matching.py` | 49 outcome exclusions, including five of the seven never-correct measures | Offline replay of B30, B34, B35, S3-03, S3-10, S3-12b, S1-A28, S1-A33, B38, B41 and S1-A22, plus the negative controls in the benchmark's Exclude rows |
| 4 | **Split bundles instead of rejecting them.** On G4, split the candidate into source-bound children, one per lettered item, and re-match only the children. The split logic already exists in `evidence/legislative_repairs.py`. | `automatic_review.py`, `legislative_repairs.py` | 7, plus 3 never-extracted (S1-A23c board seats) | §86(a)/(b), §33(b), §9(1)(e)–(g), §38(1)(f)–(i) |
| 5 | **Cover every lettered item.** For function lists (§12(1), §33, §46, §52, §58, §96(2), §99(2)), Python checks that every lettered item has its own candidate, plus a parent candidate for "establish institution X" provisions. Extend the existing reporting-duty coverage check. | `evidence/legislative_coverage.py` | 12 partial or merged rows (S3-01, S3-11, S3-12a/b, S3-19) | Deterministic check on the saved Stage 5 outputs, with no API calls |
| 6 | **Calibrate recurring code choices.** Add reviewed interpretations: national–county coordination mechanisms → 9O; rangeland conservation strategies → 6O; disease control and quarantine → 1C. | `matching/reviewed_matching.py` | 12 wrong codes | Code-only replay of the affected rows |
| 7 | **Make Stage 7 cheaper.** Drop candidates whose clause is already covered by an accepted or validly excluded candidate before matching them. | `closure/omission_additions.py` | Cost only (≈ 80 wasted candidates per run) | Compare Stage 7 calls and accepted rows on R4's Stage 6 |

**Needs your decision:** fixes 3 and 6 change *interpretation*: when an agency's mandate supplies the outcome, and which code a coordination mechanism belongs to. They should go into the rules (rule supplement or reviewed interpretations) with your sign-off, not appear only as code.

## How to measure from now on

1. **Freeze a profile before every evaluation.** Run three Stage 6→8 replicates from one saved Stage 5, using the existing repeatability series. Change one thing at a time.
2. **Score automatically.** Turn the scoring used here into a tool (`tools/benchmark_score.py`) that reuses the benchmark labels and [the 222 new adjudications](../docs/validation/five-run-review-2026-11-24/adjudications.md), and flags only unseen descriptions for review.
3. **Set acceptance gates:**
   - correctly mapped core coverage of at least 80/94 on every replicate
   - pairwise agreement of at least 90% on correctly mapped measures
   - no new wrong codes
   - zero Exclude-row inclusions, so precision is held

## Method and limits

- **Scoring rules:** the benchmark's own. **Full** means the final description asserts the same operative measure. **Correct** means the code is among the accepted Roadmap Actions. One credit is given per measure per run.
- **Labels:** 301 of the 642 output rows reused the benchmark's existing labels. The other 222 distinct descriptions were judged for this review, following the workbook's precedents. Like the benchmark itself, this is an AI adjudication and has not been validated by a person.
- **Attribution:** stage attribution links each measure to ledger candidates through labelled descriptions, overlap between the evidence quote and the reference excerpt, or clause and page. Where several candidates share one clause it is approximate; ambiguous links were checked by hand.
- **Scope:** one document with no targets. These results do not generalise to target-rich strategies or to other countries.
