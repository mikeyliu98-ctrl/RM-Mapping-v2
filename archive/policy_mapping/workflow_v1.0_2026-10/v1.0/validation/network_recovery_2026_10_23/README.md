# Connection handling and interrupted-page recovery

Validated on 23 October 2026. The original Yelemat Tirufat run is preserved, stopped, and unlocked. Earlier receipts contain 14 connection/timeout failures and 21 successful model responses. The older logs contain only generic error messages, so they do not establish the precise underlying network failure. A new unauthenticated GET to OpenAI's models endpoint returned the expected 401 in 0.39 seconds, confirming current transport reachability without sending credentials, PDF content, or a model request.

## Changes

- The page pool uses the actual document count; one uploaded document receives its full configured extraction/audit window, up to 100 individual requests. Effective limits are recorded in the logbook.
- Page workers borrow shared provider clients instead of constructing/closing a separate HTTP client per page. Clients remain open through all relevant workers and close at the coordinator boundary.
- Workflow connections use up to 30 seconds for connection establishment. Configured response timeouts remain unchanged. TLS verification and zero SDK retries are retained; the existing adapter logs each physical attempt and bounds retries.
- Failed calls retain the SDK/HTTP cause chain, error type, provider request ID and HTTP status when available. Active API credentials are redacted. Network policy and diagnostics are included in call receipts and the full logbook.
- Recovery freezes original PDFs, prepared pages, source inputs, calls and hashes into a new workflow. It validates schema, model, prompt, parameters, source-page assignment, input hashes and measured preparation before reusing responses. Schema-valid successes are recovered even if a stop occurred before the model coordinator's final checkpoint.
- Only missing extraction pages generate new extraction requests. Selective high-effort audits and normal policy checks still run. Historical receipts remain in the immutable parent/seed; the new workflow cost display counts only newly issued requests. Recovered calls do not count as new API attempts in extraction optimization statistics.
- Standalone content behavior is unchanged by default. The efficient engine accepts an optional verified prepared run for the new recovery path. Standalone Claude clients retain their existing connection default unless a workflow supplies the explicit connection override.

## Actual document recovery

[Ready-run metadata](ready_run.json) identifies the new workflow. Local recovery found **28 reusable pages**: 21 successful model responses and 7 reliable native pages. **16 pages** need new extraction requests: 1, 2, 3, 5, 6, 7, 34, 35, 36, 37, 38, 39, 40, 41, 43 and 44. The prepared recovery is `ready`, with **zero new model calls**. Frozen inputs, parameters and code were verified. The UI opened the recovery deep link without exceptions and displayed the 28/16 recovery banner. Paid extraction/audit/policy calls have not been started.

## Tests

**1,830 tests passed**: 152 workflow, 1,511 content benchmark, 79 model benchmark, 88 production. The recovery integration test preserves a successful page, sends only the missing page, completes efficient audit/assembly, and verifies that the parent checkpoint bytes are unchanged. Other new tests cover concurrent shared-client borrowing/closure, separate extractor/auditor settings, OpenAI timeout/retry configuration, optional Claude workspace handling, actual nested timeout diagnostics, and rejection of altered request payloads. All model responses in tests are simulated; no paid model calls were made. Both interfaces on ports 8503 and 8504 returned HTTP 200 / `ok` after the idle Roadmap server was restarted.

Reference: [official OpenAI Python SDK error and timeout guidance](https://developers.openai.com/api/reference/python). Future external outages can still interrupt requests; this verification does not claim that network failures can never recur.
