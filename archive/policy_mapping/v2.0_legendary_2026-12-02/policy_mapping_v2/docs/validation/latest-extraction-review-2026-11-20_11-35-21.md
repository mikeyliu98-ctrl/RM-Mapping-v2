# Extraction evaluation: 2026-11-20 11:35:21

Verdict: mostly usable, with one substantive regression that should be corrected before treating the extraction as clean.

- All 83 actual PDF pages are present in Stage 1 and the Stage 2 lock.
- 17 of 18 targeted page repairs resolved; page 64 remains partial.
- 9 of the 10 previously reviewed passage checks pass.
- Stage 1 took 303.7 seconds. Five Luna requests have an estimated cost of $0.00566344 using the frozen pricing snapshot.
- Stages 3-8 have not started. No API requests were made during this evaluation.

## Page 60: meaningful repair error

Section 85(4) should include:

> regulations, impose conditions on the registration or

The new repair instead inserted:

> 85. (1) Every livestock breeder shall identify and

This text belongs higher on the same page. The registration-condition provision is now broken and another provision is repeated. The wrong repair was marked complete because the returned block ID was correct and the words were readable. The previous run restored this line correctly. Both runs used the same PDF, request payload, model and high reasoning setting.

This is a Stage 1 source-transcription repair error. Policy extraction and Roadmap matching have not run.

## Page 64: lower-priority warning

Visual inspection confirms faint background show-through between the warranty clause and sterilization clause, rather than a missing readable foreground provision. The new response explicitly marks it unreadable. The previous response copied an already present fragment into that position. The substantive clauses remain readable, although clause (i) has a word-order artifact and some scan-noise tokens remain.

## Comparison and next step

Only pages 60 and 64 have different extracted text compared with the previous run. This comparison does not certify the correctness of every unchanged page or establish a document-wide omission rate.

Send a measured crop of the actual damaged line plus its preceding/following text for any future repair. Check that a patch has not introduced a section number from elsewhere on the page. A correct block ID alone is insufficient evidence that the text belongs in that region. Repair page 60 selectively; a full PDF rerun is unnecessary. The previously locked 11:22:40 extraction retains the correct line and is the better input for immediate policy testing.

## Workflow data

```yaml
api_cost:
  api_calls: 5
  by_model:
    gpt-6-luna:
      cache_write_accounting: Disjoint input partition; no additive double counting
      cache_write_cost: 0.0
      cached_input_cost: 0.00016794
      cost_per_page: null
      cost_per_record: null
      input_cost: 1.5000000000000002e-06
      output_cost: 0.005494
      scope: Standard short-context token rates, including separately priced cache writes; regional premiums and other service
        tiers excluded
      status: Estimated USD
      total_estimated_cost: 0.00566344
      version: content-cache-partition-cost-v1
  input_tokens: 16809
  known_estimated_cost: 0.00566344
  output_tokens: 10988
  status: Estimated USD
  total_estimated_cost: 0.00566344
  usage_complete: true
changed_text_pages:
- 60
- 64
comparison_run: 2026-11-20_11-22-40_gpt-6-luna+docling-local
findings:
- actual: 85. (1) Every livestock breeder shall identify and
  block_id: P00060-B00019
  cause: Reader copied another line on the same page; region IDs passed but source-region fidelity was not validated.
  expected: regulations, impose conditions on the registration or
  page: 60
  severity: substantive
  stage: Stage 1 pdf_text_repair; incorrectly marked complete
- block_id: P00064-B00042
  finding: Unresolved faint background show-through between readable clauses (h) and (i), correctly identified as having no
    readable foreground text. Main clause (i) text has a word-order artifact and surrounding scan noise.
  page: 64
  severity: low
known_checks_passed: 9
known_checks_total: 10
new_api_calls_during_evaluation: 0
pages_present: 83
partial_pages:
- 64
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
    registration or: false
    satisfied that the application: true
  '63':
    print or the label: true
recommendation: Repair only page 60 using its measured source crop plus verified neighboring lines, and reject unrelated clause-number
  insertion. Use the previously locked 11-22-40 extraction for policy testing in the meantime.
run_id: 2026-11-20_11-35-21_gpt-6-luna+docling-local
same_pdf_sha256: true
zero_omissions_certified: false
```
