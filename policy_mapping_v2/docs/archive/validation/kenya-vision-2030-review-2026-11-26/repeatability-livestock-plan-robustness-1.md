# Repeatability: The Livestock Bill 2024 on plan-robustness-1

Runs: `2026-11-26_20-44-24` (Stages 1–8, new Docling extraction), plus `2026-11-26_21-29-26` and
`2026-11-26_21-29-30` (Stages 3–8 in parallel, as a repeat series on that saved extraction). All three
share profile sha256 `bb26e972…` and code sha256 `697fb954…`, the same as the three Kenya Vision 2030
runs in `repeatability-plan-robustness-1.md`.

Scoring: benchmark v2, 94 Core measures. `tools/benchmark_score.py` was run first. It matches exact
wording only, so every reference it could not match was then checked by hand against the run rows by
page, clause and meaning.

| | 20-44-24 | 21-29-26 | 21-29-30 | Mean |
|---|---:|---:|---:|---:|
| Core correct (of 94) | 90 | 89 | 91 | 90.0 (96%) |
| Wrong code | 0 | 2 | 0 | 0.7 |
| Partial | 3 | 3 | 3 | 3.0 |
| Missing | 1 | 0 | 0 | 0.3 |
| Exclude-reference rows (benchmark labels) | 0 | 0 | 0 | 0 |
| Exported action rows | 267 | 263 | 255 | 261.7 |
| Rows with legislative framing | 8 | 100 | 55 | 54.3 |

Pairwise agreement on correct Core measures: 94.6%, 94.6% and 93.5%. 85 of the 94 are correct in all
three runs. All three acceptance gates from the five-run review pass: at least 80 correct per run, at
least 90% agreement, and no Exclude matches.

**Measures not correct in every run:**
- S3-08: partial ×3, because the regulation-making power is split into 11 rows.
- S1-A33: partial ×2, because laboratory designation is missing.
- S1-A26b: wrong code in 21-29-26 (0L instead of 1A).
- B21b: wrong code in 21-29-26 (9N instead of 1J).
- S3-03: partial in 20-44-24, because the licensing requirement is missing.
- S3-09: partial in 21-29-26, because only the approval declaration is present.
- S3-04: partial in 21-29-30.
- B07: partial in 21-29-30, because the quarantine half is coded 1J.
- S1-A23c: missing in 20-44-24.

**Rows in excluded clause ranges that the benchmark labels as context:**
- "Domesticate and implement international protocols…" (First Schedule item 2), in all runs;
- §59(1)(k) cooperation, in 20-44-24 and 21-29-30;
- §67(2) thematic committees, in 21-29-26;
- §65(b) agency strategies and budgets, in 21-29-30.

**Wording regression:** the status note "Proposal only. Adoption or commencement is unverified." now
often opens the action description itself (89 rows in 21-29-26, 54 in 21-29-30). Codes are unaffected,
but exact-wording scoring drops to 33–46 correct until the prefix is stripped. This is the main fix to
make after the paper runs.

These are in-sample results: the rules were developed using this Bill. The combined two-document table
is the "Performance summary" sheet of
`outputs/Policy_Mapping_Accuracy_Benchmark_Kenya_Vision_2030_v4_2026-11-26.xlsx`.
