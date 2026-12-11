# Kenya Vision 2030 review and workflow improvement plan (2026-11-26)

Status: steps 1–5 and the prompt parts of 7–10 implemented as recall-balance-v5 (`docs/changes/recall-balance-v5.md`).

Run: `2026-11-25_23-57-38_gpt-6-luna+docling-local` (first full run after extraction-item-validation-v1).
Benchmark: `outputs/Policy_Mapping_Accuracy_Benchmark_Kenya_Vision_2030_v3_2026-11-26.xlsx`
(reference v1.2.0 = ChatGPT v1.1.0 + Claude corrections, looser Core reading chosen by the user).
Row-level scoring is in its sheet `Run 2026-11-25_23-57-38`.

## Score against reference v1.2.0

| | Denominator | Full | Accepted code | Missed |
|---|---|---|---|---|
| Core actions | 21 | 17 | 14 | A19, A22, A43, A44 |
| Contextual actions | 19 | 10 | 10 | 9 |
| Core targets | 13 | 7 | 7 | T05, T06, T08, T09, T10, T12 |
| Contextual targets | 8 | 2 | 2 | 6 |
| Exclude breaches | – | 13 rows | – | X01, X11, X12, X23, X24, X27, X29, X30, X31 |

Wrong codes on Core: A17 (processing facilities merged into the 1C DFZ row), A21 (Producer Business
Groups as 9O), A40 (social protection fund as 9O; the agents' reading of the 9D delivery-system
disqualifier is defensible, consider accepting 9O).

The Livestock Bill gates (≥80% Core correct, no Exclude rows) both fail here. The failures are
different from the Livestock runs: precision on out-of-scope governance text and routing outside
the Livestock vocabulary, not clause coverage.

## Root causes, with evidence from the decision records

### R1. Inclusive Policies codes act as a catch-all for general governance (13 Exclude rows)
- 11 of 13 breach rows are 9A or 9O, 1 is 9N.
- Agent 3 matched anti-corruption, "culture of compliance" and support to Parliament/press to 9A as
  "rule-of-law strengthening" and Agent 5 approved. 9A's own disqualifier ("justice reform unrelated
  to agrifood, climate, natural resources or vulnerable groups") was not applied.
- 5 breaches were correct Agent 3 exclusions that Agent 5 reversed: informal trade, informal-sector
  support, housing (9O), parliamentary research centre (9N), Producer Business Groups (9O). The
  reasoning used the section heading ("Gender, Youth and Vulnerable Groups", "More Inclusive Trade")
  as the inclusion outcome. 9O's required outcome says "... in agrifood transformation"; that clause
  is ignored.
- Why now: recall-balance v1–v4 were tuned on a Bill where every measure is in-domain, so every
  change pushed toward inclusion. A national plan is mostly out of domain.

### R2. Routing never offers the right Action for market and planning measures
- Tier 1 markets (action and target) and the PBG target were offered only 0L, 4F, 9O. Agent 5:
  "the supplied options contain no applicable producer-market-linkage Action". 3L was never shown.
- `recall_balance.SECTOR_TERMS['Crops']` has crop/seed/fertilizer terms but nothing for agriculture,
  farm, farmer, smallholder, producer, co-operative, market, wholesale, value addition or
  agro-processing. Routing cues were written from the Livestock Bill.

### R3. Domain-Other calibrations are Livestock-shaped
- National land use policy, Agriculture Land Use Master Plan: Agent 3 and 5 say "6O cannot serve as a
  general land-policy match" and "no soil- or water-related object". The 6O calibration only admits
  plans for rangeland/grazing land. Land is a Soil and Water object (6K, 6L, 6M are land Actions).
- Niche-export processing of "local agriculture products": Agent 3 matched 3N, Agent 5 rejected as
  "not crop-specific". There is no general-agriculture home, so general agricultural measures fall
  between 3N and 1J and are dropped.

### R4. Target semantics cause wrong fields and wrongful rejections
- 6 of 10 exported targets say "Absolute increase from the baseline" with no baseline (counts of new
  dams, stations, towers).
- Three valid targets (pastoral boarding schools, Rahole canal, vouchers) were rejected at Stage 6
  because of that same field, or because the wording said "build" where the source says
  "rehabilitate or build". Agent 5: "REVISE cannot alter the target text", so it rejects.

### R5. Extraction gaps that Stage 7 does not close
- §5.7 equity list on p. 25 ("including: girls and nomadic enrolment; essential health care; water;
  transport; gender parity in justice") produced no candidate in Agent 1 or Stage 7, although Stage 7
  had the page text. Stage 7 checks lettered legislative items, not prose lists.
- The DFZ "4-5" range stayed inside the action row ("Preserves the explicit 4-5 quantity"); Agent 2
  never extracted it. Agent 1's numeric-target flag has no follow-up.
- Composite rows survived: DFZ + processing facilities (two mechanisms, two codes), co-operatives +
  branding.

### R6. Status, metadata and run state
- 50 of 52 action explanations say "Implementation status unverified"; one target says "Proposal
  only"; four have no notice. The document is a Cabinet-adopted plan with scheduled flagships
  ("Approved measure. Implementation is planned or pending.").
- `policy_document` is "VISION 2030" (cover logo), not the title.
- The run is PARTIAL only because Stage 1 marks p. 9 (photo only, no text) and p. 17 (text-quality
  warning, content fully extracted) as unresolved.

## Proposed changes, in order

| # | Change | Where | Fixes | Risk / check |
|---|---|---|---|---|
| 1 | **Agrifood-nexus qualifier** for all Inclusive Policies Actions and every domain Other: the measure (quote + controlling context) must name an agrifood, natural-resource, rural or food object or actor, or a vulnerable group in an agrifood livelihood context. A section heading alone never supplies it. Python pre-check flags 9*/Other inclusions with no nexus term for a focused Agent 5 recheck. | v2.8 calibration (`recall_balance.CALIBRATION` 9A–9O, Others), new `matching/scope_gate.py` | R1: up to 13 breach rows | Livestock seats/boards contain livestock terms, so the gate should not fire there; confirm on the Livestock Bill. |
| 2 | **Inclusion challenge cannot promote a scope failure.** Skip the challenge when Agent 3 found no sector object, and never let the challenge land on a domain Other unless a sector term is present. | `matching/recall_balance.py` (fix 1 rules), exclusion recovery | R1: the 5 Agent 5 reversals | Re-score Livestock: v4 recall must hold. |
| 3 | **Routing cues for general agriculture and markets**: farm/farmer/smallholder/producer/co-operative/market/wholesale/value addition/agro-processing → offer 3L and 3N (plus 1J/2J when livestock/fish terms appear); land use policy/plan → 6O, 0H, 6M. | `recall_balance.SECTOR_TERMS`, `recall_routes` | R2: A21 code, A22, T08–T10 | Adds comparisons only. |
| 4 | **Cross-document Other calibrations**: 6O admits land-use policies and plans for agricultural or national land; 3N admits measures on "agricultural products" generally (1J accepted when livestock is named). | `CALIBRATION['6O']`, `['3N']` | R3: A03, A10, A19, A26 | Wrong-code tests (6G, 3D, 8P) must still fail. |
| 5 | **Deterministic target_context**: with no baseline and no added-amount wording ("additional", "more", "by N", "increase by"), set "... target value". | `workflow/response_normalization.py` | R4: 6 field errors, 3 rejections | Logged as a normalization. |
| 6 | **Agent 5 may REVISE target fields** (context, wording narrowed or broadened against the quote) instead of rejecting; mirror v4 action wording repair. | mapping validation schema + `evidence/measure_wording.py` | R4 | Revisions stay source-bound. |
| 7 | **Prose-list coverage checkpoint**: generalise lettered-item coverage to "including: …; …" lists and bullet lists in prose; each item must be a candidate, a rejection or context. | `evidence/` coverage, Stage 7 checkpoints | R5: A43, A44 | Adds Stage 7 calls on list-heavy pages only. |
| 8 | **Action → target handoff**: when Agent 1 sets `numeric_target_present` and no target shares the span, run a focused Agent 2 call on that span. | Stage 4 / Stage 7 | R5: T05, T06 | Small cost. |
| 9 | **Split by mechanism**: a row whose description joins two mechanisms with different Roadmap homes goes back for splitting. | existing composite check | R5: A17 | — |
| 10 | **Document-level status and title** decided once in Stage 2 (Bill → proposal; adopted plan → planned; law → in force) and applied to every row; title from cover/copyright text. | Stage 2 metadata, `rules/proposal_status.py` | R6 | Deterministic. |
| 11 | **Photo-only pages are "verified no text"**, not unresolved; a text-quality warning on a fully extracted page is a warning, not PARTIAL. | `extraction/` | R6 | — |
| 12 | **Generalise `benchmark_score.py`** to take a benchmark path and a saved row→reference link file; add Kenya to the repeatability tool; gates per document type. | `tools/` | evaluation | — |

Upper-bound effect on this run if 1–9 work as intended: Core actions correct 14 → about 19 of 21;
Core targets 7 → about 12 of 13; Exclude rows 13 → near 0. These are estimates from the decision
records, not measurements.

## Testing discipline
- Implement 1–2 together, then 3–4, then 5–11; re-run Kenya and the Livestock Bill (Stages 3–8 on the
  locked Stage 2) after each group. Changes 1–2 trade recall for precision; the Livestock v4 gates
  (≥80/94, ≥90% agreement, no Exclude rows) must still pass.
- Hold out a third document type (an NDC, sector strategy or regulation) before accepting the
  calibrations, so the workflow is not tuned to two documents.
- Both benchmarks are AI adjudications. Contested calls (Inclusive Policies scope, 9D vs 9O,
  water towers) should get one human review before they become gates.
