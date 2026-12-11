# plan-robustness-1 (26 Nov 2026)

Source: `docs/validation/kenya-vision-2030-review-2026-11-26/failure-analysis-2026-11-26.md`, which traces
every reference measure through six Vision 2030 runs. User ruling: quantified expected results of adopted
interventions count as targets.

Every rule is general. Nothing here matches a sentence from one document.
New code: `matching/plan_robustness.py` and `evidence/plan_coverage.py`, plus hooks in `workflow/bridge.py`.
Runs with a frozen profile that lacks `plan_robustness_version` behave as before.

## Stage 3–4 (plan documents only; Bills keep their clause rules)
- **Chunk size.** Chunks hold at most 3 pages and 12,000 characters (`split_plan_chunks`).
  - Why: Agent 1's output for one 6-page chunk ranged from 16 to 66 candidates across runs.
- **Cue list for Agents 1 and 2.** Each agent receives a navigation list of the list items, commitment
  sentences and (for Agent 2) quantified sentences on its pages (`with_plan_checklist`).
  - The cues are untrusted and are not evidence or quotas.
  - Why: whole flagship lists were skipped silently, e.g. 13-33, p. 22.
- **New extraction rules** in the frozen prompts:
  - coordinated items each get their own row, keeping the governing verb ("Facilitate …");
  - sectors are never dropped from a multi-sector measure;
  - quantified delivery commitments give both an action and a target;
  - a flagship restatement is merged into the prose measure;
  - expected results are targets;
  - quotes are complete sentences.

## Stage 5
- **Quote completion** (`complete_quotes`). Each verbatim prose quote is completed from the locked page text:
  - a bullet item becomes the whole item, plus the lead-in paragraph directly above it when that
    paragraph ends with ':';
  - running prose becomes the whole sentence, cut at ';' items, with the first item keeping its
    introduction;
  - the result is never longer than 1,200 characters and never takes in another list item;
  - table and image evidence keep their own proof route.
  - Why: Agent 5 rejected land registries, spatial data and dispute law (13-33) and high-potential lands
    (14-17, 15-48) because the governing words were outside the quote.
- **Baseline qualifiers** (`normalize_baseline_qualifiers`). "Less than 3%" is recorded as a qualifier in
  the audit notes, not as baseline 3; the target context becomes the absolute target.
  - Why: forest cover was lost in 3 runs.
- **Number words.** "a million hectares" is now written with digits.
  - Why: T03 was quarantined in 13-33.

## Stage 6 final step (`finalize_mapping`, the last decision step in `_run_full_mapping`)
1. **A field defect does not exclude.**
   - When does it apply? All of these must hold:
     - Agent 3/4 matched the measure;
     - Agent 5's only codes are INCOMPLETE_EVIDENCE, NON_VERBATIM_QUOTE or LOCATOR_MISMATCH;
     - its failed gates are only G6, G7, G8, G16 or G18;
     - its reason names a field correction or a failed source repair;
     - its reason does not say the quote shows a different measure or the page is a memorandum.
   - Then the linkage is kept: the one Agent 5 named as plausible or strongest, otherwise the match.
     Alignment is capped at Medium, and the defect stays in the explanation.
   - The replay over all six runs selects 37 decisions (Kenya and Livestock). Examples: computerised
     registries, spatial data, Tier 1 markets, Producer Business Groups, forest cover, water towers
     (6F), Livestock B52 (locator).
2. **Expected results count as targets** (user ruling). Agent 4 matched the target, and Agent 5's only
   objection was PROJECTION_NOT_TARGET or NOT_POLICY_TARGET on an "expected to generate" statement that
   is not a scenario. In that case the target is kept.
3. **Range endpoints.** Both verified endpoints are restored when each was rejected only as a duplicate
   or incomplete representation and Agent 4 matched both to the same Action.
   - Why: in 15-48 both bounds of 1,000–1,500 Producer Business Groups were rejected.
4. **Final agrifood-nexus gate.** It covers the cross-cutting codes, every domain's Other Action, and 9J:
   - domestic or urban water-and-sanitation wording is removed before the word search;
   - energy words alone do not link Clean Energy;
   - 9A needs a named vulnerable group with a justice, rights or legal-protection object, and is never
     about electoral or political processes;
   - 9O and 9J need a social-protection, or a fund or credit mechanism for a vulnerable or equity group;
   - a sector-named law still covers its sector.
   - Why: every excluded-reference row in the v5 runs came from an Agent 5 or majority overturn, or from
     a focused review that re-included a measure after the earlier gate. The replay over all six runs
     gates 40 included rows. All of them are Exclude or Borderline references; none is an Include
     reference.

## Prompts (frozen into the profile)
Agents 3, 4 and 5, the votes and the omission audit receive a burden-of-proof rule and an
interpretation ledger:
- agrifood actors;
- the domain Other action after a disqualifier;
- value chains;
- education access;
- general public services;
- expected results;
- field defects;
- composites;
- range endpoints.

## Stage 7
On plan documents, the omission inventory carries `plan_commitment_checklist`. It lists the cues no
existing candidate covers (judged by quote plus wording) and the delivery targets that have no matching
action.

## App process
`workflow/code_freshness.py`: `_create_run` and `start_run` refuse to proceed when a loaded workflow module
changed on disk after the app started. Runs 13-33-55, 14-17-48 and 15-48-25 recorded the new code hashes
but froze an older profile, because the open app still held the old modules. **Restart the app after
every code change.**

## Tests
`tests/test_plan_robustness.py` (71) uses real page text and Stage 6 decisions from the Kenya runs. The fixtures are
`tests/fixtures/kenya_vision_2030_plan_pages.json` and `tests/fixtures/kenya_vision_2030_stage6_decisions.json`.

## Not done here
- The Kenya-sentence patterns in `evidence/plan_commitments.py` stay active. The general mechanisms
  above now cover the same failures, so retire them after a three-run comparison.
- A composite candidate is still split by the Stage 7 source-repair ticket, not deterministically in
  Stage 5.
