# Yelemat Tirufat workflow review — 23 October 2026

The analytical run failed despite the UI reporting “completed with warnings”. The final workbook has zero accepted Actions and zero accepted Targets because upstream page-completion gates blocked the document; it does not establish that the source contains no qualifying policies.

31 API calls all returned schema-valid responses: 14 Action extraction and 17 Target extraction. No Roadmap matching or Agent 5 request was made. Execution took approximately 6 minutes 54 seconds; estimated token charges were $0.072073275, using the run’s frozen verified pricing snapshot.

Both branches retain accepted completion for 26 of 44 pages. Rejected parent batches cover actual PDF pages 19–30 and 37–42. Successful stage checkpoints retain 29 Action drafts and 6 Target drafts; these are not validated final rows. Additional responses remain in the calls folder.

Page 19 illustrates an overly strict handoff: its extraction uncertainty concerns unreadable lettering on a photographed badge, while readable body paragraphs are present. The Target agent explicitly treats unresolved visual content as preventing page clearance. The transport also attaches all document warnings to each page rather than limiting them to that page.

The shared split helper stops at the first unresolved leaf. This can skip other sibling pages and prevents returned partial sibling success from reaching the branch checkpoint. A failed source then blocks all its candidates at the evidence barrier. The controller nevertheless marks later all-failed stages completed_with_warnings, giving a misleading impression that matching and high-reasoning validation ran.

One draft-quality issue is already visible: actual PDF page 16 (printed 12) has the target-column heading “2025/6 plan”, but five extracted target deadlines are shortened to 2025. Those need preservation of the source period and validation. Broad multi-commodity action drafts also still require atomicity and policy-commitment checks. Because this is a workshop report, proposals and observations cannot automatically be accepted as adopted government commitments.

Fix status reporting first. Then separate completion of readable policy screening from lower-priority visual uncertainty, pass only page-relevant diagnostics, preserve all successful partial work, and retry only unresolved scope. Available candidates can proceed through evidence and Agent 5 checks with explicit partial coverage; this must not be labelled complete until coverage is resolved. A stronger audit model cannot help while the workflow never invokes it.

See review.json for exact counts and page IDs. This review made no API requests and changed no source outputs.

## Correction after inspecting raw responses

Luna actually returned **2025/6** correctly for five target deadlines, and **2021/2** for their baseline periods. The existing Python date normalizer shortened those values to single years. This was a software normalization defect, rather than an error in Luna's raw response. Workflow 0.2 preserves the complete periods before validation; the original responses are unchanged. See `../table_images_2026_10_23/saved_period_replay.json` for the no-API replay.
