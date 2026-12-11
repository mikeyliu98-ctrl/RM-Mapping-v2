# PARTIAL pages and compound targets (2026-11-26)

Run evidence: `2026-11-26_09-25-31` (Kenya Vision 2030 + Livestock Bill). Tests:
`tests/test_partial_pages_and_target_splits.py` (10 tests). Linux check without Docling/PyMuPDF/OpenAI:
existing failure set unchanged. Run `tools/Run Tests.command` on the Mac.

## 1. Stage 1 pages that could never be resolved (`extraction/text_quality.py`, source-text-repair-v4)

Every export was PARTIAL because the assertion "all imported content snapshots have complete delivery"
fails on any partial page. Three pages caused it in this run:

| Page | Cause | Change |
|---|---|---|
| Kenya p. 9 (full-page photo) | Docling OCR empty; high-resolution local OCR detected **zero** lines; vision repair only runs for flagged text blocks, so it never ran. Agents 1–2 received text only (`body_text` route), so nobody looked at the page. | If the only defect is "large image without text", there is no native text, and local OCR detects no text lines at all, the page is recorded as **verified image-only** (note on page and image block; image retained) and is complete. If OCR detects any line, the old path is unchanged. |
| Kenya p. 17 (two columns) | Only defect: "body text jumps backwards within a column" (blocks out of order; text clean). The OCR retry fixed the order but was rejected for a slightly higher damage score (0.017 vs 0.0). | When reading order is the only defect, blocks are reordered left column then right column between full-width bands. Accepted only if the order defect disappears; it is a pure permutation (text unchanged) and skips OCR. Verified on the real p. 17. |
| Livestock p. 64 | Reverse-side show-through (B00042). The 20 Nov source-content assessment handles it: same verdict (scan_artifact, no foreground text) in every run since, accepted at 0.96–0.98 in 12 runs, rejected at 0.90 (20 Nov 16:25) and 0.93 (this run) by the hard 0.95 cut. | **Threshold lowered to 0.90** (user decision, 26 Nov), so the 0.93 decision is accepted on its own. **Second opinion** between 0.85 and 0.90: one independent repeat classification must agree; both decisions stored in the receipt and re-checked by `confirmed_artifact`. All other artifact safeguards unchanged. Tests: `tests/test_artifact_second_opinion.py` (10). |

Stage 1 changes apply to new full runs (the Docling code hash is part of the page-reuse key). Reruns of
Stages 3–8 on an existing locked Stage 2 keep the old pages and the PARTIAL label.

## 2. Compound targets (`workflow/response_normalization.py`, v5 profiles only)

Agent 2 kept ranges and count+capacity pairs in one row and put the second quantity in `units`
("Disease Free Zones; range 4–5"; "dams; total capacity 2 billion m³"). Agent 2 rules §6 require separate
candidates. Python now splits exactly two shapes before validation, copying every value from the
source wording and logging `TARGET_RANGE_SPLIT` / `TARGET_COUNT_CAPACITY_SPLIT`:

- **Dash range** ("4–5", "1,000–1,500") whose lower or upper bound equals `target_numeric_value` →
  lower-bound and upper-bound candidates; "; range …" removed from `units`. Not split: "from X to Y"
  (baseline change), a lower bound equal to the stated baseline, years, or a value that is neither bound.
- **Count with capacity** ("22 dams with a total capacity of 2 billion m³") whose count equals
  `target_numeric_value` → a count candidate and a capacity candidate (value × thousand/million/billion,
  unit m³/MW/GW/kW/litres/tonnes/hectares; description "<original>: total capacity").

Replay on this run's 14 Kenya targets: 14 → 19 rows (three ranges, two dam pairs split); irrigation
"from 140,000 to 300,000" and access-to-finance left unchanged.

## 3. Severity of extraction notes (`extraction-warning-levels-1`)

Who decided these were "warnings": workflow code, not the methodology or rulebooks.
`extraction/importer.py::_warnings` copied every page, block and table note into one flat list, and
`workflow/controller.py` labelled Stage 2 "completed with warnings" whenever that list was non-empty
(always true: every document carries the zero-omission disclaimer). The 0.95 artifact threshold behind
Livestock p. 64 is specified in `docs/workflow-reference.md` (artifact-classification section).

Change (non-analytical; the list sent to agents and the PARTIAL rule are unchanged):
- `warning_level()` classifies each note as **information** (retained images, verified blank or
  image-only pages, completed repairs, the zero-omission disclaimer), **review** (model-derived table
  topology, low-confidence OCR, rejected repairs, any unrecognised wording) or **blocking** (partial or
  failed page, unresolved transcription, missing page).
- Stage 2 is "completed with warnings" only for review or blocking notes.
- The console separates "Extraction notes needing attention" from "Information only" and states when a
  blocking note will make the export PARTIAL. Import rows gain `attention_pages` and `warning_levels`.
- Tests: `tests/test_warning_levels.py` (15, using this run's wording).
