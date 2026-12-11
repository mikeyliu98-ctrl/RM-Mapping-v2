# Extraction item validation v1 (2026-11-25)

Affects Stages 3 and 4 (Agents 1 and 2) for every profile. Code changes: `core/schemas.py`,
`workflow/response_normalization.py`, `workflow/transport.py`. Regression tests:
`tests/test_extraction_validation_repairs.py` (fixture: the real failing p. 18 response).

## Why

Kenya Vision 2030 run `2026-11-25_23-33-15_gpt-6-luna+docling-local`: PDF p. 18 failed Agent 2
in all 8 calls across two stage attempts (chunk C0003 x 4, page retry x 4). Pages 13-17 were
recovered by the page retry; p. 18 was never recovered. Stage 4 closed at 31/32 pages and
Stages 5-8 failed on upstream coverage, so the export was PARTIAL.

The response was schema-valid JSON with 16 sound target candidates. Python validators rejected
the whole response because of:

| Error | Value | Cause |
|---|---|---|
| target_description must not contain numeric values | "Build Tier 1 retail markets" | `NUMBER_PATTERN` treats the "1" in the proper name "Tier 1" as a target value. Same false positive for "Vision 2030", "Phase 2", "SDG 2", "COVID-19". |
| target must contain a normalized numeric value | "Build one free trade port", "Attract five additional international hotels" | Number written as a word; `target_numeric_value` was correct. |

Three design weaknesses turned one bad field into a lost page:
1. One invalid candidate invalidated every candidate in the response.
2. Retries resend identical input without the validation error, so a deterministic rejection
   repeats (the same "Tier 1" error appeared 8 times).
3. The page-coverage gate correctly blocks Stages 5-8, so the loss cascaded to the export.

## What changed

| Fix | Where | Behaviour |
|---|---|---|
| Designation-aware description check | `core/schemas.py` `DESIGNATION_PATTERN`, `numeric_values_outside_designations` | Numbers inside a label + number designation (tier, phase, level, grade, class, category, stage, zone, window, component, pillar, schedule, part, article, section, chapter, annex, appendix, goal, SDG, vision, agenda, programme, strategy) or a letters-hyphen-number code (COVID-19) are names, not values. Verb-like labels (plan, target, act, table) are excluded on purpose: "Plan 5 markets" still fails. Any other numeral still fails. |
| Number-word repair | `workflow/response_normalization.py` `normalize_number_words` | In a digit-free `target`, exactly one cardinal word equal to `target_numeric_value` is written as digits and logged as `TARGET_NUMBER_WORD_NORMALIZED`. Mismatches or several number words are left for the validator. |
| Item quarantine on the final attempt | `quarantine_invalid_items`, called from `AgentFactory` transport | If the final attempt still fails and every error lies inside listed candidates (`targets.N` / `actions.N`), those candidates become `HUMAN_REVIEW_REQUIRED` screening rejections with the exact error, original quote, locator and page IDs; valid siblings are kept and the page completes. Logged as `INVALID_CANDIDATES_QUARANTINED` and in `field_normalizations` (`INVALID_CANDIDATE_QUARANTINED`). Completion or page-level errors are never quarantined, so the coverage gate keeps its meaning. Earlier attempts still retry normally. |

The replayed p. 18 response now validates with all 16 candidates and no quarantine.

## Analytical status and resumability

These are analytical changes (they change which candidates reach Stage 5). They are not
registered in `local_llm/storage-upgrade.json`; runs frozen before this change, including
`2026-11-25_23-33-15`, will not resume on the new code. Start a new run (or Stages 3-8 on the
locked Stage 2) to obtain the full Kenya Vision 2030 result.

## Tests

`tests/test_extraction_validation_repairs.py`: 16 tests (designations accepted, real numerals
still rejected, number-word repair only on exact match, real p. 18 response validates, a genuine
breach is quarantined with siblings kept, completion errors and non-extraction outputs never
quarantined). In a Linux check without Docling/PyMuPDF/OpenAI the existing suite's failure set
was identical with and without this change (189 environment failures, 385 passes before, 401
after). Run `tools/Run Tests.command` on the Mac to confirm the full suite.
