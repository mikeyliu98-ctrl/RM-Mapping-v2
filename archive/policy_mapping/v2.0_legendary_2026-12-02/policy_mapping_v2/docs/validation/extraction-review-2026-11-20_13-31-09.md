# Extraction evaluation - 2026-11-20 13:31:09

Verdict: suitable to proceed with policy extraction under the practical readability standard.

- All 83 actual PDF pages are present; strict content-schema validation and extraction artifact hashes pass.
- Stage 2 contains the identical structured extraction that Stage 1 produced.
- All ten previously reviewed passage checks pass. Page 60 remains correctly repaired.
- All 83 pages have identical extracted block text to the previous independent 11:55:14 extraction. No new text regression was found by this comparison.
- Page 64 retains the same low-priority background show-through warning and inherited OCR noise. This warning is not a newly missing foreground policy provision.
- Stage 1 took 258.49 seconds (4m 18s), versus 240.65 seconds previously.
- Five successful Luna requests cost an estimated $0.003957625 using the frozen pricing snapshot. The prior estimate was $0.002619625. More reasoning output tokens account for the difference while the extracted text is unchanged.
- Policy stages 3-8 remain pending. No extra API calls were made during this evaluation.

These are two consistent extraction results for this PDF. They do not establish a document-wide omission rate, perfect text fidelity, or the repeatability of policy Actions and Targets, which have not run yet.

## Workflow data

```yaml
artifact_hashes_verified: true
comparison_run: 2026-11-20_11-55-14_gpt-6-luna+docling-local
cost:
  api_calls: 5
  by_model:
    gpt-6-luna:
      cache_write_accounting: Disjoint input partition; no additive double counting
      cache_write_cost: 0.0011276250000000002
      cached_input_cost: 0.0
      cost_per_page: null
      cost_per_record: null
      input_cost: 1.5000000000000002e-06
      output_cost: 0.0028285
      scope: Standard short-context token rates, including separately priced cache writes; regional premiums and other service
        tiers excluded
      status: Estimated USD
      total_estimated_cost: 0.003957625
      version: content-cache-partition-cost-v1
  input_tokens: 9036
  known_estimated_cost: 0.003957625
  output_tokens: 5657
  status: Estimated USD
  total_estimated_cost: 0.003957625
  usage_complete: true
duration_seconds: 258.49404474999756
known_passage_checks_passed: 10
known_passage_checks_total: 10
limitations: Two matching extraction runs on one document do not establish document-wide perfect fidelity or policy action/target
  repeatability.
missing_pages: []
new_api_calls_during_evaluation: 0
pages_present: 83
pages_with_identical_block_text: 83
passage_checks:
  '19':
    animal genetic resources: true
    exportation, distribution and sale of animal: true
    stud identification: true
  '20':
    compel the production of any information required: true
    training needs: true
  '23':
    by notice in the gazette: true
  '60':
    ownership precedes sections 86 and 87: true
    registration or: true
    satisfied that the application: true
  '63':
    print or the label: true
previous_reasoning_tokens: 2674
reasoning_tokens: 5353
remaining_partial_pages:
- 64
run_id: 2026-11-20_13-31-09_gpt-6-luna+docling-local
schema_valid: true
stage_two_content_matches_stage_one: true
verdict: Suitable to proceed with policy extraction under the practical readability standard.
warning_assessment: Unchanged faint background show-through. Main foreground text remains readable; inherited OCR noise and
  word-order artifacts remain.
```
