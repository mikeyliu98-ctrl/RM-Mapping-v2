# Historical pipeline timing evidence

Read from the three saved 83-page Livestock Bill workflows. All three reused the same PDF extraction. These timings precede the changes in this audit; no model was rerun.

| Run | Actions | Targets (parallel with Actions) | Evidence | Roadmap matching | Omission + new-candidate processing | Export |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Test 1 | 101.2s | 58.5s | 198.4s | 701.9s | 755.9s | 30.1s |
| Test 2 | 109.7s | 57.6s | 359.4s | 671.2s | 639.8s | 24.9s |
| Test 3 | 99.9s | 55.0s | 162.4s | 723.8s | 635.4s | 18.2s |

Stage 7 includes checking source pages and sending newly discovered measures through evidence checks, matching and validation. It does not revalidate every existing Stage 6 decision. Summed request durations overlap and must not be added to obtain workflow wall time.

The main remaining bottleneck is model processing in Stages 6 and 7. Local interface improvements alone cannot establish a five-minute end-to-end runtime.

## Workflow data

```yaml
new_api_requests: 0
runs:
- call_count: 634
  call_statistics:
    agent_1_action_extraction:
      cached_input_tokens: 115956
      calls: 21
      failed: 0
      input_tokens: 275708
      maximum_seconds: 99.3
      p50_seconds: 36.38
      p95_seconds: 77.74
      retry_attempts: 0
      summed_request_seconds: 766.39
    agent_2_target_extraction:
      cached_input_tokens: 264331
      calls: 21
      failed: 0
      input_tokens: 279152
      maximum_seconds: 15.59
      p50_seconds: 8.55
      p95_seconds: 15.53
      retry_attempts: 0
      summed_request_seconds: 179.3
    agent_3_action_matching:
      cached_input_tokens: 402621
      calls: 356
      failed: 1
      input_tokens: 10623753
      maximum_seconds: 103.74
      p50_seconds: 21.65
      p95_seconds: 76.68
      retry_attempts: 0
      summed_request_seconds: 10901.24
    agent_5_automatic_arbitration:
      cached_input_tokens: 378505
      calls: 61
      failed: 0
      input_tokens: 4434778
      maximum_seconds: 83.19
      p50_seconds: 18.78
      p95_seconds: 58.55
      retry_attempts: 0
      summed_request_seconds: 1492.07
    agent_5_mapping_validation:
      cached_input_tokens: 401436
      calls: 60
      failed: 0
      input_tokens: 3930257
      maximum_seconds: 288.84
      p50_seconds: 72.19
      p95_seconds: 248.74
      retry_attempts: 0
      summed_request_seconds: 6474.35
    agent_5_measure_reconciliation:
      cached_input_tokens: 0
      calls: 3
      failed: 0
      input_tokens: 119739
      maximum_seconds: 41.37
      p50_seconds: 11.82
      p95_seconds: 11.82
      retry_attempts: 0
      summed_request_seconds: 56.55
    agent_5_omission_audit:
      cached_input_tokens: 167118
      calls: 21
      failed: 0
      input_tokens: 636521
      maximum_seconds: 216.85
      p50_seconds: 52.87
      p95_seconds: 168.91
      retry_attempts: 0
      summed_request_seconds: 1217.45
    agent_5_shortlist_revalidation:
      cached_input_tokens: 0
      calls: 1
      failed: 0
      input_tokens: 114111
      maximum_seconds: 12.18
      p50_seconds: 12.18
      p95_seconds: 12.18
      retry_attempts: 0
      summed_request_seconds: 12.18
    legislative_numbered_measure_review:
      cached_input_tokens: 0
      calls: 2
      failed: 0
      input_tokens: 7136
      maximum_seconds: 8.6
      p50_seconds: 7.48
      p95_seconds: 6.37
      retry_attempts: 0
      summed_request_seconds: 14.96
    legislative_reporting_review:
      cached_input_tokens: 0
      calls: 1
      failed: 0
      input_tokens: 5644
      maximum_seconds: 8.95
      p50_seconds: 8.95
      p95_seconds: 8.95
      retry_attempts: 0
      summed_request_seconds: 8.95
    prose_action_wording_recovery:
      cached_input_tokens: 0
      calls: 5
      failed: 0
      input_tokens: 19006
      maximum_seconds: 21.84
      p50_seconds: 8.43
      p95_seconds: 12.8
      retry_attempts: 0
      summed_request_seconds: 57.1
    prose_quote_recovery:
      cached_input_tokens: 0
      calls: 37
      failed: 0
      input_tokens: 150482
      maximum_seconds: 39.98
      p50_seconds: 13.37
      p95_seconds: 30.61
      retry_attempts: 0
      summed_request_seconds: 533.27
    prose_visual_source_audit:
      cached_input_tokens: 219194
      calls: 43
      failed: 0
      input_tokens: 392528
      maximum_seconds: 35.41
      p50_seconds: 10.04
      p95_seconds: 27.03
      retry_attempts: 0
      summed_request_seconds: 524.15
    table_visual_source_audit:
      cached_input_tokens: 10122
      calls: 2
      failed: 0
      input_tokens: 15383
      maximum_seconds: 35.98
      p50_seconds: 21.39
      p95_seconds: 6.8
      retry_attempts: 0
      summed_request_seconds: 42.78
  failed: 1
  recorded_status: completed
  retry_attempts: 0
  run: 2026-11-23_10-49-02_gpt-6-luna
  stage_wall_seconds:
    actions: 101.15
    closure: 755.89
    evidence: 198.42
    export: 30.12
    mapping: 701.94
    targets: 58.52
- call_count: 651
  call_statistics:
    agent_1_action_extraction:
      cached_input_tokens: 252590
      calls: 21
      failed: 0
      input_tokens: 275708
      maximum_seconds: 85.71
      p50_seconds: 36.28
      p95_seconds: 82.77
      retry_attempts: 0
      summed_request_seconds: 802.78
    agent_2_target_extraction:
      cached_input_tokens: 189825
      calls: 21
      failed: 0
      input_tokens: 279152
      maximum_seconds: 23.74
      p50_seconds: 8.06
      p95_seconds: 16.16
      retry_attempts: 0
      summed_request_seconds: 175.04
    agent_3_action_matching:
      cached_input_tokens: 340550
      calls: 356
      failed: 0
      input_tokens: 10683678
      maximum_seconds: 184.3
      p50_seconds: 29.02
      p95_seconds: 111.14
      retry_attempts: 0
      summed_request_seconds: 14070.79
    agent_5_automatic_arbitration:
      cached_input_tokens: 428145
      calls: 69
      failed: 0
      input_tokens: 4938001
      maximum_seconds: 77.09
      p50_seconds: 13.86
      p95_seconds: 49.44
      retry_attempts: 0
      summed_request_seconds: 1236.21
    agent_5_mapping_validation:
      cached_input_tokens: 421848
      calls: 62
      failed: 0
      input_tokens: 3968405
      maximum_seconds: 194.3
      p50_seconds: 60.71
      p95_seconds: 176.59
      retry_attempts: 0
      summed_request_seconds: 5073.33
    agent_5_measure_reconciliation:
      cached_input_tokens: 0
      calls: 3
      failed: 0
      input_tokens: 143969
      maximum_seconds: 50.64
      p50_seconds: 34.69
      p95_seconds: 34.69
      retry_attempts: 0
      summed_request_seconds: 94.93
    agent_5_omission_audit:
      cached_input_tokens: 167118
      calls: 21
      failed: 0
      input_tokens: 638512
      maximum_seconds: 150.56
      p50_seconds: 46.1
      p95_seconds: 140.91
      retry_attempts: 0
      summed_request_seconds: 1151.4
    legislative_numbered_measure_review:
      cached_input_tokens: 0
      calls: 2
      failed: 0
      input_tokens: 7058
      maximum_seconds: 87.68
      p50_seconds: 54.48
      p95_seconds: 21.28
      retry_attempts: 0
      summed_request_seconds: 108.96
    legislative_reporting_review:
      cached_input_tokens: 0
      calls: 1
      failed: 0
      input_tokens: 5675
      maximum_seconds: 7.03
      p50_seconds: 7.03
      p95_seconds: 7.03
      retry_attempts: 0
      summed_request_seconds: 7.03
    prose_action_wording_recovery:
      cached_input_tokens: 0
      calls: 2
      failed: 0
      input_tokens: 6757
      maximum_seconds: 18.68
      p50_seconds: 13.09
      p95_seconds: 7.49
      retry_attempts: 0
      summed_request_seconds: 26.17
    prose_quote_recovery:
      cached_input_tokens: 0
      calls: 45
      failed: 0
      input_tokens: 178489
      maximum_seconds: 44.02
      p50_seconds: 17.04
      p95_seconds: 28.4
      retry_attempts: 0
      summed_request_seconds: 769.08
    prose_visual_source_audit:
      cached_input_tokens: 239833
      calls: 46
      failed: 0
      input_tokens: 416403
      maximum_seconds: 31.87
      p50_seconds: 8.45
      p95_seconds: 21.3
      retry_attempts: 0
      summed_request_seconds: 488.36
    table_visual_source_audit:
      cached_input_tokens: 10122
      calls: 2
      failed: 0
      input_tokens: 15029
      maximum_seconds: 22.83
      p50_seconds: 14.86
      p95_seconds: 6.9
      retry_attempts: 0
      summed_request_seconds: 29.72
  failed: 0
  recorded_status: completed
  retry_attempts: 0
  run: 2026-11-23_10-49-06_gpt-6-luna
  stage_wall_seconds:
    actions: 109.65
    closure: 639.84
    evidence: 359.42
    export: 24.9
    mapping: 671.16
    targets: 57.57
- call_count: 628
  call_statistics:
    agent_1_action_extraction:
      cached_input_tokens: 272520
      calls: 21
      failed: 0
      input_tokens: 275708
      maximum_seconds: 91.36
      p50_seconds: 26.41
      p95_seconds: 79.12
      retry_attempts: 0
      summed_request_seconds: 782.47
    agent_2_target_extraction:
      cached_input_tokens: 213064
      calls: 21
      failed: 0
      input_tokens: 279152
      maximum_seconds: 17.19
      p50_seconds: 8.88
      p95_seconds: 14.16
      retry_attempts: 0
      summed_request_seconds: 176.82
    agent_3_action_matching:
      cached_input_tokens: 13881
      calls: 336
      failed: 3
      input_tokens: 9961193
      maximum_seconds: 138.93
      p50_seconds: 16.96
      p95_seconds: 93.9
      retry_attempts: 0
      summed_request_seconds: 9435.56
    agent_5_automatic_arbitration:
      cached_input_tokens: 508810
      calls: 83
      failed: 0
      input_tokens: 5976780
      maximum_seconds: 77.58
      p50_seconds: 11.45
      p95_seconds: 41.74
      retry_attempts: 0
      summed_request_seconds: 1412.36
    agent_5_mapping_validation:
      cached_input_tokens: 381024
      calls: 56
      failed: 0
      input_tokens: 3684254
      maximum_seconds: 284.51
      p50_seconds: 106.88
      p95_seconds: 229.7
      retry_attempts: 0
      summed_request_seconds: 6459.12
    agent_5_measure_reconciliation:
      cached_input_tokens: 0
      calls: 3
      failed: 0
      input_tokens: 131783
      maximum_seconds: 55.28
      p50_seconds: 24.11
      p95_seconds: 24.11
      retry_attempts: 0
      summed_request_seconds: 90.34
    agent_5_omission_audit:
      cached_input_tokens: 159160
      calls: 21
      failed: 0
      input_tokens: 636827
      maximum_seconds: 194.96
      p50_seconds: 50.43
      p95_seconds: 122.34
      retry_attempts: 0
      summed_request_seconds: 1192.87
    legislative_numbered_measure_review:
      cached_input_tokens: 0
      calls: 3
      failed: 0
      input_tokens: 10516
      maximum_seconds: 9.44
      p50_seconds: 7.97
      p95_seconds: 7.97
      retry_attempts: 0
      summed_request_seconds: 25.17
    legislative_reporting_review:
      cached_input_tokens: 0
      calls: 1
      failed: 0
      input_tokens: 5635
      maximum_seconds: 11.07
      p50_seconds: 11.07
      p95_seconds: 11.07
      retry_attempts: 0
      summed_request_seconds: 11.07
    prose_action_wording_recovery:
      cached_input_tokens: 0
      calls: 3
      failed: 0
      input_tokens: 10390
      maximum_seconds: 17.02
      p50_seconds: 5.74
      p95_seconds: 5.74
      retry_attempts: 0
      summed_request_seconds: 25.72
    prose_quote_recovery:
      cached_input_tokens: 0
      calls: 36
      failed: 0
      input_tokens: 151103
      maximum_seconds: 49.22
      p50_seconds: 9.43
      p95_seconds: 38.36
      retry_attempts: 0
      summed_request_seconds: 472.69
    prose_visual_source_audit:
      cached_input_tokens: 187864
      calls: 40
      failed: 0
      input_tokens: 368883
      maximum_seconds: 27.34
      p50_seconds: 9.52
      p95_seconds: 26.54
      retry_attempts: 0
      summed_request_seconds: 487.16
    table_visual_source_audit:
      cached_input_tokens: 10122
      calls: 4
      failed: 0
      input_tokens: 31017
      maximum_seconds: 14.19
      p50_seconds: 11.14
      p95_seconds: 12.78
      retry_attempts: 0
      summed_request_seconds: 45.22
  failed: 3
  recorded_status: completed
  retry_attempts: 0
  run: 2026-11-23_10-49-08_gpt-6-luna
  stage_wall_seconds:
    actions: 99.91
    closure: 635.41
    evidence: 162.44
    export: 18.24
    mapping: 723.79
    targets: 54.97
```
