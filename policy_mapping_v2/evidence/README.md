# `evidence/`

Stage 5: source provenance, quote recovery and legislative/plan evidence checks.

Stage 5. Python checks that every quote, page and table cell is really in the source. Agent 5 checks evidence taken from images. Introduced Bills also get clause-level coverage checks, and strategic plans get prose commitment, programme-evidence and target-range checks.

| File | Lines | Purpose |
|---|---:|---|
| [`evidence_repair.py`](evidence_repair.py) | 215 | Repair quoted table evidence against uniquely anchored source cells. |
| [`legislative_context.py`](legislative_context.py) | 748 | Bind proposed legislative text, clauses and definitions to their source PDF. |
| [`legislative_coverage.py`](legislative_coverage.py) | 464 | Focused coverage checks for mandatory reporting clauses in legislative proposals. |
| [`legislative_discovery.py`](legislative_discovery.py) | 189 | Source-page navigation cues for legislative extraction and omission discovery. |
| [`legislative_gaps.py`](legislative_gaps.py) | 181 | Find numbered Bill measures that warrant a focused second look at the source image. |
| [`legislative_repairs.py`](legislative_repairs.py) | 862 | Source-bound repair of legislative evidence before policy adjudication. |
| [`linked_provisions.py`](linked_provisions.py) | 199 | Bounded views of independently sourced duties for Roadmap comparison. |
| [`measure_wording.py`](measure_wording.py) | 432 | Recall balance v4: faithful wording, one-subject regulation lists and clause citations. |
| [`plan_commitments.py`](plan_commitments.py) | 701 | Conservative recovery of independent commitments from frozen plan prose. |
| [`plan_coverage.py`](plan_coverage.py) | 282 | Coverage aids for plan documents (plan-robustness-1). |
| [`programme_evidence.py`](programme_evidence.py) | 161 | Bind related plan excerpts to the same physical page and original PDF. |
| [`prose_evidence.py`](prose_evidence.py) | 469 | Recover contiguous prose quotes against the owned PDF page. |
| [`source_fields.py`](source_fields.py) | 133 | Bind document years and comparable target quantities to the original PDF. |
| [`source_locators.py`](source_locators.py) | 109 | Build policy page references from the locked page inventory and PDF margins. |
| [`source_metadata.py`](source_metadata.py) | 73 | Use the source record for document identity and keep instruments candidate-specific. |
| [`table_routing.py`](table_routing.py) | 514 | Source-image table inputs and narrowly scoped visual evidence receipts. |
| [`target_ranges.py`](target_ranges.py) | 337 | Preserve both endpoints of a source-verified numerical target range. |
| [`visual_reuse.py`](visual_reuse.py) | 113 | Restore unchanged per-candidate visual decisions from frozen audit receipts. |
