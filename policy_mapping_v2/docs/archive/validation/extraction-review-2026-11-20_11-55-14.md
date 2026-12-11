# Latest extraction evaluation - 11:55:14

Verdict: suitable to proceed with policy extraction under the practical readability standard.

- All 83 actual PDF pages are present. Strict content-schema validation and extraction artifact hashes pass.
- All 10 previously reviewed passage checks pass. The new crop-based repair recovered page 60 automatically.
- Extracted block text matches the corrected reference on all 83 pages. This comparison does not establish that every unchanged passage is correct.
- 18 pages received local retries, 17 were resolved, and five used Luna. No API request failed.
- Page 64 remains partial because a low-confidence region contains faint background show-through. Source-image inspection shows the main foreground provisions remain readable. Existing scan-noise tokens and a minor word-order artifact remain.
- Stage 1 took 240.65 seconds, versus 303.71 seconds previously: about 21% faster.
- Five requests cost an estimated $0.002619625 using the frozen pricing snapshot, versus $0.00566344: about 54% lower.

The latest 11:59:52 workflow is a saved-extraction continuation using exactly the same structured content. Its Stage 2 lock is complete with warnings; Stages 3-8 remain pending. It is ready for policy Actions and Targets extraction. It is not a second independent PDF extraction test.

No new API requests were made for this evaluation. These findings cover extraction and the inspected passages, not policy validity, Roadmap matching, a document-wide omission rate, or a guarantee of future semantic repeatability.

## Workflow data

```yaml
artifact_hashes_verified: true
continuation_status: ready
continuation_uses_identical_content: true
cost:
  api_calls: 5
  by_model:
    gpt-6-luna:
      cache_write_accounting: Disjoint input partition; no additive double counting
      cache_write_cost: 0.001127625
      cached_input_cost: 0.0
      cost_per_page: null
      cost_per_record: null
      input_cost: 1.5000000000000002e-06
      output_cost: 0.0014904999999999999
      scope: Standard short-context token rates, including separately priced cache writes; regional premiums and other service
        tiers excluded
      status: Estimated USD
      total_estimated_cost: 0.002619625
      version: content-cache-partition-cost-v1
  input_tokens: 9036
  known_estimated_cost: 0.002619625
  output_tokens: 2981
  status: Estimated USD
  total_estimated_cost: 0.002619625
  usage_complete: true
cost_reduction_percent: 53.74498537991044
duration_seconds: 240.64989237500413
evaluation_new_api_calls: 0
fresh_extraction_run: 2026-11-20_11-55-14_gpt-6-luna+docling-local
known_checks_passed: 10
known_checks_total: 10
known_passage_checks:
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
latest_continuation_run: 2026-11-20_11-59-52_gpt-6-luna
limitations: Focused visual review and known-passage regression, not a document-wide zero-omission certification or policy-output
  repeatability measurement.
missing_pages: []
page_texts_identical_to_corrected_reference: true
pages_present: 83
policy_stage_statuses:
  actions: pending
  closure: pending
  evidence: pending
  export: pending
  mapping: pending
  targets: pending
previous_duration_seconds: 303.7116764579987
previous_estimated_cost_usd: 0.00566344
remaining_partial_pages:
- 64
remaining_warning: Faint background show-through between readable clauses on PDF page 64. Some inherited OCR-noise tokens
  and a word-order artifact remain; not a demonstrated missing foreground policy clause.
schema_valid: true
speed_improvement_percent: 20.763700895021596
verdict: Suitable to proceed with policy extraction under the practical readability standard.
```
