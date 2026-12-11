# Extraction review - 2026-11-20 14:41:47

Page 64: the new source-content classification worked in a live Luna call. The low-confidence region was assessed as mirrored scan show-through, with no foreground text and intact surrounding content. Python accepted it as an incidental artifact. Its original OCR, measured box, page, region IDs, image reference and model decision remain retained in the structured audit record. All other page-64 text is unchanged. Stage 2 has no unreadable marker for this region and carries a nonblocking incidental-artifact record. Both Stages 1 and 2 are complete.

Source-image inspection supports the page-64 assessment. Stages 3-8 are still pending, so this is not yet an end-to-end confirmation that Agent 2 will complete its screening.

A separate page-60 error remains: the source says "registration or" but Luna transcribed "registration of". The correct source sentence permits conditions on registration or renewal; the new wording produces "registration of renewal". This is a single-word transcription error rather than the previous wrong-clause replacement. It passed the current structural and noise guards. Nine of the ten reviewed passage checks pass.

All 83 actual PDF pages are present. Strict schema validation, extraction artifact hashes and Stage 2 content identity pass. Stage 1 took 250.60 seconds (4m 11s). Five successful API requests have an estimated cost of $0.00266275 using the frozen pricing snapshot. No API calls were made during this evaluation.

Recommendation: retain the page-64 decision and correct only the page-60 word using the already source-reviewed reference. A whole-document rerun is unnecessary. The complete status is not a guarantee of perfect source transcription.

## Workflow data

```yaml
artifact_hashes_verified: true
cost:
  api_calls: 5
  by_model:
    gpt-6-luna:
      cache_write_accounting: Disjoint input partition; no additive double counting
      cache_write_cost: 0.00135075
      cached_input_cost: 0.0
      cost_per_page: null
      cost_per_record: null
      input_cost: 1.5000000000000002e-06
      output_cost: 0.0013105
      scope: Standard short-context token rates, including separately priced cache writes; regional premiums and other service
        tiers excluded
      status: Estimated USD
      total_estimated_cost: 0.00266275
      version: content-cache-partition-cost-v1
  input_tokens: 10821
  known_estimated_cost: 0.00266275
  output_tokens: 2621
  status: Estimated USD
  total_estimated_cost: 0.00266275
  usage_complete: true
duration_seconds: 250.60463375000108
evaluation_new_api_calls: 0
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
    registration or: false
    satisfied that the application: true
  '63':
    print or the label: true
page60_error:
  actual: regulations, impose conditions on the registration of
  severity: Word substitution changes the registration/renewal relationship; focused correction recommended.
  source: regulations, impose conditions on the registration or
page64:
  all_other_page64_text_unchanged: true
  artifact_block_id: P00064-B00042
  assessment:
    block_id: P00064-B00042
    classification_confidence: 0.96
    content_assessment: scan_artifact
    explanation: The marks in the target are mirrored show-through between intact foreground lines, not a readable foreground
      line.
    foreground_text_present: false
    surrounding_content_complete: true
    text: ''
    unreadable: false
    visual_evidence: The target consists of broken, reversed-looking letter shapes; the context shows them as faint ghosting
      between the intact “feedstuff:” and “the methods for sterilization…” lines.
  end_to_end_stage4_tested: false
  original_ocr_retained: true
  source_reference_retained: true
  stage2_has_unreadable_marker: false
  stage2_status: complete
  status: complete
pages_present: 83
partial_pages: []
passed_checks: 9
run_id: 2026-11-20_14-41-47_gpt-6-luna+docling-local
schema_valid: true
stage_statuses:
  actions: pending
  closure: pending
  evidence: pending
  export: pending
  import: completed
  mapping: pending
  pdf: completed
  targets: pending
total_checks: 10
verdict: Page 64 artifact classification passed; one separate word-level transcription error remains on page 60.
zero_omissions_certified: false
```
