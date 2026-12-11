# Kenya Vision 2030: repeatability on frozen rules (plan-robustness-1)

Runs `2026-11-26_17-52-01`, `2026-11-26_18-18-10` and `2026-11-26_18-18-11`:
- one profile (sha256 `bb26e972…`, rules `…+plan-robustness-1`) and one code version (sha256 `697fb954…`);
- Stages 3–8 on the same saved PDF extraction, with the same models;
- 18-18-10 and 18-18-11 ran in parallel as a repeat series;
- the test suite passed 808/808 before the runs.

Scored against reference v1.2.1. The row-level verdicts are in
`outputs/Policy_Mapping_Accuracy_Benchmark_Kenya_Vision_2030_v3_2026-11-26.xlsx`, on sheet
"Repeatability plan-robustness-1" and the three run sheets.

| Metric | 17-52-01 | 18-18-10 | 18-18-11 | Mean | Range |
|---|---|---|---|---|---|
| Core actions found / correct code (of 21) | 21 / 21 | 21 / 21 | 21 / 20 | 21.0 / 20.7 | 21 / 20–21 |
| Contextual actions found (of 19) | 15 | 15 | 15 | 15.0 | 15 |
| Core targets found / correct code (of 13) | 13 / 12 | 9 / 9 | 11 / 11 | 11.0 / 10.7 | 9–13 / 9–12 |
| Contextual targets found (of 8) | 6 | 5 | 6 | 5.7 | 5–6 |
| Exclude-reference rows | 0 | 0 | 0 | 0 | 0 |
| Rows not in the reference | 7 | 5 | 3 | 5.0 | 3–7 |
| Borderline or context rows | 6 | 6 | 4 | 5.3 | 4–6 |
| Exported rows | 69 | 63 | 61 | 64.3 | 61–69 |
| API requests | 388 | 334 | 382 | | |
| Wall time | 17 min | 20 min | 20 min | | parallel |

Of the 61 included reference measures, **47 are found with an accepted code in all three runs**, 7 in two runs,
1 in one run, and 6 in none.

## Variation
- **Core targets (9–13).** In 18-18-10, Agent 2 returned 0 targets and 1 rejection for PDF pp. 16–18. The other
  runs returned 29–32 targets there. The chunk counted as complete. Stage 7 recovered the disease-free zones and
  the uncultivated land, but not the hubs, the producer groups or Tier 1 markets (T07–T10). This single event
  is the whole difference between the runs.
- **Tier 1 markets (T10).** Found in one run, and there under 9O rather than 3L. In the other two runs it was
  excluded: Agent 3 and Agent 5 agreed in 18-18-11, and it was not extracted in 18-18-10.
- **Single-run misses:** the disease-free-zones upper bound (rejected as a composite target in 18-18-11), the
  1.2 million hectares target, and strategic investors as an action (rejected as an intention).
- **Wrong code in 18-18-11:** the publicly accessible land registries row (A18) came out under 0L; the
  reference accepts 0H only.

## Never found
- A01 (ASAL investment): the source says "has been given", which Agent 1 reads as background.
- A25 (sugar restructuring): rejected as a composite.
- T01/T02 (KSh 80–90 billion of GDP): Agent 4 excludes them as multi-sector.
- A07 (processing in agriculture, livestock and fisheries) is only ever partial: one sector per row.

## For the working paper
These are development-document results: the rules were written against this document's misses, so they
are in-sample.
- The reference was drafted by Claude and adjudicated by the author.
- Claude did the row-to-reference scoring.
- A second-person check of a sample, and one held-out plan document, would strengthen the claim.

Precision cost: about 5 duplicate, split or extra rows per run, plus about 5 borderline rows. None of them is
an Exclude reference.
