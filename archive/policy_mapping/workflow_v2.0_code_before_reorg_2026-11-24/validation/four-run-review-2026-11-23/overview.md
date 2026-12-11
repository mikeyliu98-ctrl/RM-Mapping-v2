# Four-run evaluation — Livestock Bill, 23 November 2026

## Verdict

All four runs completed and produced reconciled, non-empty workbooks with no unresolved mapping decisions. The three simultaneous tests do **not** demonstrate the desired 95% semantic repeatability. An analyst-reviewed content crosswalk gives approximately **71.7% mean pairwise content agreement**, with individual pairs ranging from **69.9% to 74.4%**. This is a diagnostic estimate with documented grouping judgments, not a mapping-accuracy or source-recall percentage.

The comparison uses the completed **09:51 recovery run** as Previous. The intervening 10:39 extraction and 10:48 template workflows did not produce comparable final policy outputs. The three independent tests are 10:49:02, 10:49:06 and 10:49:08.

## Results

| Metric | Previous 09:51 | Test 1 | Test 2 | Test 3 |
|---|---:|---:|---:|---:|
| Job status | Completed | Completed | Completed | Completed |
| Exported actions | 80 | 72 | 72 | 83 |
| Exported targets | 0 | 0 | 0 | 0 |
| Initial Stage 3 action drafts | 264, reused | 257 | 270 | 258 |
| Final action candidates considered | 363 | 355 | 356 | 333 |
| Unresolved human-review flags | 0 | 0 | 0 | 0 |
| Failed API attempt receipts | 0 | 0 | 0 | 0 |
| Physical API attempts | 625 | 633 | 651 | 625 |
| Estimated new API cost, frozen pricing | $3.24 | $3.02 | $3.09 | $3.09 |
| Job duration | 18m 31s | 29m 55s | 30m 09s | 27m 24s |
| Stage 6 duration | 6m 54s | 11m 41s | 11m 09s | 12m 03s |
| Stage 7 duration | 7m 58s | 12m 35s | 10m 38s | 10m 30s |

Every workbook's rows match its saved final mapping, and no Excel error cells were found. All export reconciliation assertions passed. These demonstrate execution and export integrity, not semantic correctness.

The parallel batch completed in **30m 19s** from experiment creation to completion and cost **$9.1958** across its three tests. All four runs' estimated new charges total **$12.4377**; inherited earlier extraction charges are not counted again. No API requests were made during this evaluation.

## Controlled conditions and limits of the baseline

The three parallel tests share the exact experiment identity `e83c4e9f6401bc4d7b09b0f4c16baed5525d3ca5a7d3011eb90ce281efb214e8`. Frozen settings, profile, code and source hashes agree across all three. They reused Stage 2 and independently ran both Stage 3 and Stage 4; the Stage 3 reuse option was off.

All four use the same original PDF hash `e98ca7c423ad4fb603657b9437ffa08eed95b864668fa2c9de8dea867cd17515`. The previous and current extraction snapshots have different structured hashes, but a direct comparison found identical page text on all 83 pages. The previous completed run used `include_images: false`, whereas all three tests use `include_images: true`. The profile fingerprint agrees, while code versions also differ because workflow/UI changes occurred between the baseline and the test series. The baseline reused initial policy-screening outputs and did not time fresh Stage 3/4 extraction. Therefore the Previous column is a useful historical comparison, not a fourth controlled repeat or a fair full-runtime benchmark.

## Semantic repeatability review

The complete [reviewed crosswalk](semantic-crosswalk.md) indexes every one of the 307 exported action rows across four runs. It groups paraphrases by substantive actor/commitment/object/scope, deduplicates repetitions, and credits explicitly stated components of combined rows. For example, Test 3's long research row is credited for eight explicit research/technology families rather than being counted as a single unmatched sentence.

The broad food-safety objective and corresponding national support measure are pooled permissively; county and national duties and different institutions are kept distinct. These are analyst grouping judgments. They are exposed for review, and the percentages should not be treated as a certified gold-reference score.

| Controlled comparison | Shared content families | Semantic content agreement, Dice/F1 | Exact Roadmap-code agreement on shared families |
|---|---:|---:|---:|
| Test 1–Test 2 | 51 | 69.9% | 44/51 = 86.3% |
| Test 1–Test 3 | 61 | 74.4% | 52/61 = 85.2% |
| Test 2–Test 3 | 58 | 70.7% | 54/58 = 93.1% |

Dice/F1 = `2 × shared semantic families / (families in A + families in B)`. It measures agreement in selected policy content, with wording and row-count differences removed. This is the main comparison relevant to the user's repeatability objective. Roadmap-code agreement is a separate comparison among shared content; duplicate records with conflicting codes retain both codes rather than arbitrarily choosing one.

The reviewed sets contain 73, 73 and 91 content families in Tests 1, 2 and 3 respectively. Their union contains 115 families, of which 48 appear in all three and 74 in at least two. The union is **not** a reference list of eligible actions: some one-run-only content may be overinclusive or weakly mapped. Zero exported targets in every run is consistent, but an empty target set provides no useful positive-target repeatability evidence.

Historical content agreement with Previous is 74.4% for Test 1, 75.6% for Test 2 and 73.6% for Test 3 under the same crosswalk. Those are not controlled-repeatability scores because of the condition differences above.

## Where the variations arise

### Existing measures are still dropped downstream for repairable fields

**Livestock water access/harvesting/storage, PDF p. 15, §6(2)(i):** all three initial extractors found the measure. Test 1's `D001-A00023` was rejected solely for `WRONG_INSTRUMENT`: its validator says the water-security contribution supports 6O, but the provisional Public investment label requires correction. Tests 2 and 3 export the same measure under 6O. This is a Stage 6 repair failure, not a Stage 3 omission or missing PDF text.

**County-specific veterinary services, PDF p. 71:** all three initial extractors found the measure. Tests 1 and 3 export it under 1C, with High and Medium alignment respectively. Test 2's `D001-A00221` is excluded for unsupported Public investment and lack of a separately stated outcome. Its intervention and source are present; the field correction and pathway threshold differ between runs.

### Outcome/context standards still vary

**National veterinary-vaccine reserve, PDF p. 39:** all three initial extractors found it. Tests 1 and 2 reject it for instrument, outcome and/or locator issues. Test 3 includes it under 1C at Medium. High-reasoning voting resolved each run's disagreement, but did not make their underlying standards identical.

**Leather and leather-goods data, PDF p. 49:** all three extractors found it and all three final tests exclude it for missing qualifying outcomes; the previous completed run included it under 0L. This is another example of matching-standard sensitivity rather than a PDF omission.

### The same exported measure still receives different Roadmap codes

- The tsetse/trypanosomiasis knowledge/communication/database system is 1C in Test 1 and 0L in Tests 2 and 3.
- County animal-disease control is 1J in Tests 1 and 2, but 1C in Test 3.
- Tsetse public-private partnerships are 1C in Test 1 and 1J in Tests 2 and 3.
- The animal genetic-resources gene bank has both 1J and 1A records within Test 1, while Tests 2 and 3 use 1A for the covered measure.

These are substantive category differences, not merely paraphrasing or capitalization.

### Grouping and omission discovery still alter the inventory

Test 3 puts many research duties in one very long action and retains some related research content separately. Tests 1 and 2 split most of those duties. Combined conservation/gene-bank summaries still overlap primary-clause rows. Administrative measures such as appointing a research-institute director or establishing sector bodies also appear inconsistently. Not every additional row should be considered a recovered legitimate omission.

Stage 7 compares against the full prior candidate ledger and preserves its decisions. It therefore does not rescue a known action merely because Stage 6 rejected it over a repairable instrument or quote field. That source-field repair must happen before final exclusion, rather than relying on additional omission scans.

## Speed diagnosis

The three runs started about 10 milliseconds apart, confirming genuinely simultaneous execution. Their observed peak was **69 simultaneous API requests**, well below the configured 1,000 ceiling. The shared in-flight upload byte budget produced significant waits:

| Run | Median wire-capacity wait | 95th-percentile wait | Maximum wait |
|---|---:|---:|---:|
| Previous | 0s | 26s | 84s |
| Test 1 | 3.5s | 68s | 229s |
| Test 2 | 2.8s | 77s | 152s |
| Test 3 | 1.3s | 87s | 219s |

The batch shares a 16 MiB upload-capacity budget across all three tests. The request ceiling was not reached. Simply raising that ceiling again would not remove the measured byte-budget waits. Parallel execution reduced the time needed to obtain all three results compared with adding their observed individual durations, but this is not a controlled serial-versus-parallel speedup measurement. A single recovery run's 18.5-minute duration is also not directly comparable to three fresh screening runs with images enabled.

## Recommended next changes

1. **Complete source-field correction before exclusion.** An otherwise supported measure with a wrong provisional instrument or incomplete quote should receive one bounded, source-grounded correction and revalidation. Keep the original and correction in its audit trail.
2. **Freeze pathway/outcome calibration cases.** Specify consistently whether named veterinary services, vaccine reserves, gene banks and disease information systems satisfy each pathway, with accepted and excluded source-grounded examples. Voting cannot compensate for contradictory standards or repair fields it is forbidden to edit.
3. **Stabilize commitment units and overlap checks.** Maintain source-anchored measure identities and test combined-versus-separate coverage so a long row neither hides distinct duties nor creates duplicate counts.
4. **Optimize the actual shared bottleneck.** Reduce repeated image/context preparation where proof permits and measure a suitable shared upload budget against available memory. Keep necessary original images for tables and ambiguous source text.
5. **Use focused saved-output tests first.** Test the water, veterinary-service, vaccine-reserve, data-system and gene-bank cases before paying for another full three-run experiment. Repeat the controlled batch only after those decisions and repair paths are stable.

No code, workbooks, run manifests or provider requests were changed during this audit. The only new persistent artifacts are this overview and its semantic crosswalk.
