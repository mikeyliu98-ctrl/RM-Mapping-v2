# Local streamlining measurements

Saved run: **2026-11-23_10-49-08_gpt-6-luna**. New API requests: **0**.

- Request preparation copies **2 referenced page(s)** instead of the full **83-page catalogue**. Median local preparation: **0.454 ms → 0.029 ms**, with identical prepared messages.
- Lossless compaction of **83 saved arbitration requests** reduces their combined text from **24,964,740 → 8,974,775 characters** (**64.1%**). Complete canonical criteria remain available through per-candidate references; source images are preserved.

These are local measurements. Text characters are not provider token counts or a billing estimate. Model latency, future API costs and final mapping accuracy require a new controlled run.

## Workflow data

```yaml
arbitration_compaction:
  full_criteria_preserved: true
  reduction_percent: 64.05019639699833
  requests: 83
  samples:
  - call_id: 2026-11-23_10-49-08_gpt-6-luna-REQ-041302323371-1
    text_characters_after: 97050
    text_characters_before: 261500
  - call_id: 2026-11-23_10-49-08_gpt-6-luna-REQ-077b766790bc-1
    text_characters_after: 103763
    text_characters_before: 294898
  - call_id: 2026-11-23_10-49-08_gpt-6-luna-REQ-08da08fa2a10-1
    text_characters_after: 104878
    text_characters_before: 293186
  - call_id: 2026-11-23_10-49-08_gpt-6-luna-REQ-099e1cb08919-1
    text_characters_after: 106623
    text_characters_before: 297527
  - call_id: 2026-11-23_10-49-08_gpt-6-luna-REQ-0a2b82467ec4-1
    text_characters_after: 104993
    text_characters_before: 294642
  source_images_preserved: true
  text_characters_after: 8974775
  text_characters_before: 24964740
limits: Local operations and text character counts only. No new API token usage, accuracy or end-to-end time was measured.
paid_api_requests: 0
preparation:
  catalogue_pages: 83
  median_seconds_per_request:
    selected_pages: 2.8724999477465948e-05
    whole_catalogue: 0.00045428889958808817
  prepared_messages_identical: true
  snapshot_pages: 2
  speed_ratio: 15.81510558231573
source_run: 2026-11-23_10-49-08_gpt-6-luna
```
