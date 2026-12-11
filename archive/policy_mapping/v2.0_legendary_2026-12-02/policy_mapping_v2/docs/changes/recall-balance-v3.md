# Recall balance v3: one crosswalk for all ten Roadmap domains (2026-11-25)

Profile: `contextual_v2_8_recall_balance` (latest). `recall_balance.VERSION = 'recall-balance-v3'`,
rules_version ends `+recall-balance-3`. Runs frozen under v2 or earlier replay unchanged.

## Why

The v2 fixes worked on the Kenya Livestock Bill (00:13 run: 84/94, 0 wrong codes), but several were
written as Livestock-specific code rules. Applied to other documents they would misroute measures with
the same root problem:

| v2 rule | Problem in another domain | v3 reading |
|---|---|---|
| Board seats and appointment safeguards go to 9O | The Roadmap has sector participation Actions: 5F (forests and wetlands), 6K (land and water), 2E/2C (fisheries) | Sector home first; 9O only where the sector has none |
| National-county coordination goes to 9O | 6M covers land and water coordination across levels of government; 2C covers fisheries governance | 6M / 2C first, else 9O |
| A statutory regulator function qualifies for 1J without stating an outcome | The same root problem (an outcome-free regulator function was excluded) exists for 3N, 5N, 6O, 7J, 8R | One sector-regulator reading frozen into every domain Other |
| Eradication-agency coordination stays out of 1C | Same delivery-versus-governance confusion for 3F (IPM), 3K (extension) and 5A (protection) | One delivery-versus-governance principle naming the sector governance Actions (2C, 6M, 6K, 5F, 9N) |
| Leather capacity building never saw 1J (routed to Inclusive Policies) | Sector words missing from routing in every domain (timber, charcoal, seaweed, biofuel, maize...) | Expanded sector lexicon and mechanism routing |

## What changed

1. `matching/recall_balance.py`
   - `PRINCIPLES`: nine mechanism families stated once (inherent outcome, delivery vs governance,
     participation, coordination across governments, records and information, finance, rights,
     food safety, not-a-measure). Frozen into the action matching, target matching, validation,
     omission audit and zero-row prompts, and into the matching protocol.
   - `CALIBRATION`: per-Action readings for 28 codes generated from the same families (each sector's
     data, finance, governance and participation home, plus the sector-regulator reading for every
     domain Other). The Livestock examples (1A genetics, 1C delivery-only, 6O rangelands) are kept.
   - `recall_routes(text)` and `sector_cue`: routing cues that offer each mechanism's sector home
     for comparison. They add options; they never decide a match.
2. `matching/matching_v28.py`: `DomainCriteria` applies the routing cues only when the frozen
   Roadmap rows carry the v3 calibration, and opens three cross domains instead of two.
3. `evidence/legislative_repairs.py`: seat lists join across item markers such as "(g)" (the v2 bug
   that left S1-A23c split), seats are recognised in any sector (fishers, pastoralists, women, youth,
   communities, associations, cooperatives, users...), and committee/commission bodies count.
4. `matching/measure_reconciliation.py`: in Stage 7, an operative provision supersedes a protected
   explanatory-memorandum row of the same measure (the S3-12a loss in the 00:13 run).

## Tests

`tests/test_recall_balance.py` adds cross-domain regressions: forest committee seats offered 5F and
9O; water national-county coordination offered 6M; fisheries licensing offered 2C; fish market
information offered 2F and 0L; leather training labelled Inclusive Policies offered 1J; livestock board
seats offered 9O; crop credit offered 9J and 3M; fish food safety offered 4K; every code named exists
in the Roadmap; routing is off for older profiles; forest seat items join across item markers with ex
officio seats kept apart; memorandum rows superseded only under recall balance.

## Limits

- Not yet measured: the benchmark is the Livestock Bill, which v1-v3 were tuned against. A held-out
  document in another domain (fisheries, forest or water law) is needed to confirm the generalisation.
- Precision is not yet addressed in code beyond the "not a measure" principle; the 00:13 run had 34
  rows matching no benchmark measure, mostly from the broad regulator reading.
- Wider routing (three cross domains) adds prompt tokens per matching call.
