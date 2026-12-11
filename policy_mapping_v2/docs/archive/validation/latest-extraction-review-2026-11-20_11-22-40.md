# Latest extraction evaluation

Stage 1 delivered all 83 actual PDF pages. All 10 previously identified passage checks pass.

18 pages received targeted repair; five used the selected reader model. Stage 1 took 305.2 seconds.

Focused image comparison confirmed the recovered lines on pages 39 and 67. Page 64 retains a repeated fragment and scan noise; the inspected main provision remains readable. This review does not establish a document-wide omission rate.

Stage 2 has now assembled and locked the extracted content locally. No policy agents were started and no new API requests were made during this review.

The Stage 2 pause option has been restored and tested.

## Workflow data

```yaml
api_calls: 5
cost:
  api_calls: 5
  by_model:
    gpt-6-luna:
      cache_write_accounting: Disjoint input partition; no additive double counting
      cache_write_cost: 0.00209925
      cached_input_cost: 0.0
      cost_per_page: null
      cost_per_record: null
      input_cost: 1.5000000000000002e-06
      output_cost: 0.004784999999999999
      scope: Standard short-context token rates, including separately priced cache writes; regional premiums and other service
        tiers excluded
      status: Estimated USD
      total_estimated_cost: 0.0068857499999999995
      version: content-cache-partition-cost-v1
  input_tokens: 16809
  known_estimated_cost: 0.0068857499999999995
  output_tokens: 9570
  status: Estimated USD
  total_estimated_cost: 0.0068857499999999995
  usage_complete: true
known_checks_passed: 10
known_checks_total: 10
limitations:
- Focused source review, not a document-wide zero-omission certification.
- PDF page 64 retains a duplicated "concerning animal" fragment and scan-noise text near the warranty provision.
new_api_calls_during_evaluation: 0
partial_pages: []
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
pdf_pages_present: 83
policy_agents_started: false
run_id: 2026-11-20_11-22-40_gpt-6-luna+docling-local
stage_2_status: completed
```
