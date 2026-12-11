# Nutrition workflow audit and performance recovery — 26 October 2026

The stopped parent run is `2026-10-26_15-54-41_gpt-6-luna`. The ready continuation is `2026-10-26_17-29-37_gpt-6-luna`. Original manifest and call receipts were checked unchanged. No new model requests were sent.

## Diagnosis and repaired results

- The parent logged 526 physical calls: 317 successful, 209 failed. All failures included invalid spaced year ranges such as `2024 – 2030`.
- 208 failed responses fully reparse after format-only normalization. One response still has a substantive numeric-target schema error and remains rejected; another valid response already covers that page.
- 28 complete, source-bound single-page responses were appended to new screening checkpoints: 25 Action responses and 3 Target responses. Original output order/candidate IDs remain stable.
- Action coverage increased from 79/106 to 104/106; Target coverage increased from 101/106 to 104/106. The checkpoints now contain 359 Action drafts and 245 Target drafts. These are candidates awaiting normal policy gates and mapping, not final spreadsheet rows.
- All 417 prior table decisions were independently reparsed and matched to identical source pixels, candidate snapshots, schema, profile and auditor settings: 311 confirmations and 106 rejections. Reuse retains both outcomes.
- There are 141 unaudited table-candidate checks across 29 pages. These require fresh independent audits. They can run concurrently rather than repeating all 71 relevant table pages.

## Remaining automated work

Actual PDF pages 105–106 have no native text. Visual inspection shows a blank page and Ministry contact/back cover. Their previous AI responses explicitly reported incomplete review because images were not sent. Both original page images are now prepared and required even with optional images disabled. Their completion still requires an actual automated image-aware screening response. No human review is required, and no completion receipt was invented.

Run the ready continuation to retry those two pages, complete the remaining visual audits, then perform Roadmap matching, omission closure and Excel export. The final policy workbook is not yet complete. The continuation is paused at ready; preparing it did not restart paid processing.

## Performance changes

- Stage 5 table audits use the shared scheduler with up to 100 active page slots; page failures preserve siblings and produce explicit progress.
- Year-range format errors are repaired before schema validation, avoiding repeat requests for unchanged wording/numbers.
- Evidence audits wait for complete Action and Target screening, avoiding paid checks on incomplete candidate pools.
- Exact saved visual decisions are reused without another API call. Changed candidate fields, pixels, settings or schema require a new check.
- Stage 5 progress reads a small per-document/page JSON file, with active/reused/failed counts and coloured page tiles.
- Image/PDF bytes remain in full hash-bound request files. Readable logs keep exact text plus binary references, hashes and JSON pointers. A real table request's logged input fell from 222,591 to 8,608 bytes (96.13% smaller); the original request is unchanged.
- New continuations preserve the full journal and requests/responses and reference the original derived workbook/snapshot, avoiding duplicate copies.
- The launcher uses a temporary Python bytecode cache outside cloud-synced Documents, preserving a user-selected cache setting. The launch command still opens the webpage.

## Verification

246 automated checks passed with zero failures/errors (217 workflow, 29 production). They cover parallel scheduling, failure/stop isolation, source ownership, receipt reuse/rejection, tampering, date-only repairs, mandatory empty-page images through closure, both API transports, PDF integration, logging and UI progress. The updated UI responds HTTP 200 on port 8504. Frozen continuation inputs and the final code snapshot were verified. No API credentials are included.

Initial cold test passes encountered cloud-offloaded dependency files and timed out while importing them. Relevant files were downloaded and the completed test pass uses the new temporary cache. OS-offloaded source/history files can still cause a first-read download delay; concurrency does not eliminate provider latency or rate limits.

## Audit files

- `audit.json`: parent/continuation coverage, raw-response recovery and remaining scope.
- `reused-table-decisions.json`: full bound visual proofs, including rejections.
- `performance.json`: log-size comparison and historical costs from the saved pricing snapshot.
- `tests.xml` and `verification.json`: final checks and code/input verification.
- `audit_and_prepare.py`: reproducible local audit/recovery driver. It explicitly forbids API calls during its recovery checks. Running `--prepare` creates another continuation; use `--child PATH` to inspect one already prepared.
