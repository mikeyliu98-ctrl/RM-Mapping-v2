# Yelemat PDF model test — 26 October 2026

## Live result

**Passed with advisory warnings.** The user explicitly approved the expanded PDF payload. The live recovery completed in **187.561 seconds**, with **24 successful model requests, zero failed requests, and an estimated $0.13371908 in new API charges**. The hard limit was 100 new requests. Actual usage was reported for every new request. The follow-up import and source-image handoff checks were local and made no policy-model calls.

- Source: `Yelemat Tirufat 2022.pdf`, 44 actual PDF pages.
- SHA-256: `aa074422b49860fd0c4bcaab8b5474e2fe0594c354e321553a2b7b9035905f29`.
- Prepared run: `policy_mapping_workflow/outputs/2026-10-26_09-48-45_gpt-6-luna+gpt-6-sol`.
- Reuse: 28 pages (21 saved model responses and 7 reliable native pages).
- Missing extraction pages: 1, 2, 3, 5, 6, 7, 34, 35, 36, 37, 38, 39, 40, 41, 43 and 44.
- Extraction: `gpt-6-luna`, low effort; selective content audit: `gpt-6-luna`, high effort.
- Scope: PDF content extraction/audit and local handoff validation, stopping before policy analysis.
- Page 43 has no native text. Visual inspection confirmed a blank orange divider; Luna correctly returned no content blocks. Native text availability is not proof of visual completeness.

All 44 actual PDF pages are delivered; none are failed or missing. The strict source schema retains 41 `complete` and three `partial` page statuses (19, 22 and 28), with explanatory notes. Automatic delivery requires no human review. The workflow's policy-import checkpoint completed with warnings and retains all 44 page units. Downstream policy stages remain pending.

The 16 new low-effort extraction requests succeeded, and eight selective high-effort audit requests succeeded for pages 16, 19, 22, 23, 24, 28, 30 and 40. Twenty-eight pages were reused. Call timestamps show up to 15 physical API requests overlapping; all missing pages were scheduled within the configured 100-page window. Eight audit pages were scheduled together.

## Content and handoff checks

- Authoritative JSON passes the strict document schema. Actual pages are exactly 1–44, and globally unique block IDs, block page assignments and reading-order positions validate.
- Source PDF, frozen configuration/code and the 216-row logbook hash chain verify.
- The JSON/JSONL handoff preserves the exact ordered block sequence and hashes. All 119 referenced source images/crops exist.
- Seven table pages (16, 23, 24, 38, 39, 40 and 41) have original-source page images available to the configured policy table reader, bound to the verified frozen PDF.
- Page 3's title is retained. Page 36 retains both the Bahir Dar University quotation and the Firew Tegegne attribution. Page 37's numbered footnote remains a footnote. Page 41 has the complete Day 2 title. The blank page has no invented text.

These are coverage, provenance and targeted correctness checks, not a zero-omission certificate. See [machine-readable verification](verification.json) and [table-image handoff checks](table_image_handoff.json).

## Remaining advisory diagnostics

- **Page 19:** all native words are present. The high-effort auditor accepted the substantive content but noted tiny incidental lettering on a portrait's badge. This uncertainty does not stop delivery.
- **Page 23:** the supposed missing word is the preserved source ligature fragment `identiﬁ ed`; asymmetric comparison normalization produces the warning. Printed ranges are present as `200 - 300` / `%` and `100 - 160` / `%`. The auditor removed duplicated percent units, while literal metric-field checks still expect the percent sign inside the value field. This is a representation warning rather than missing range data.
- **Page 30:** all native words are present, including the locally recovered `Finishers` label. Diagram association/conversion remains uncertain. The source image is retained, and delivery proceeds with the warning.
- **Pages 22 and 28:** the content auditor accepted both. Their original strict partial statuses and geometry notes remain as provenance.

No additional paid reruns were performed to clear cosmetic or picture-OCR diagnostics.

## Reading the timing and cost correctly

The workflow manifest's $0.13371908 is the cost of the **24 new requests**. The nested extraction workflow also retains the 21 reused successful receipts and reports $0.237639505 cumulatively; that is not an additional charge for this test. The original failed attempts retain unavailable charges rather than being silently treated as free.

The test-driver duration of 187.561 seconds measures this recovery through final logbook delivery. Historical raw extraction timing is inherited from the seed; the nested efficient-workflow duration measures the post-recovery audit/assembly phase. Use the driver report and stage timestamps for the actual live test duration.

## Observed failure

The initial test used the restricted execution environment. Its recorded error chain was `APIConnectionError → ConnectError → gaierror`, with `nodename nor servname provided, or not known`. All 55 recorded model attempts failed without reported usage. The test was stopped; its partial output and receipts remain in the older `2026-10-23_17-54-06_gpt-6-luna+gpt-6-sol` run. Charges are recorded as unavailable, rather than declaring the attempts free.

An unauthenticated request outside that environment reached OpenAI in 0.25 seconds and returned the expected HTTP 401. A separate authenticated, read-only model lookup confirmed access to `gpt-6-luna`; it sent no document content and made no generation request. This establishes that the configured account and transport work outside the restricted environment. It does not establish the underlying cause of historical October 23 connection failures whose older receipts lack detailed causes.

## Test-driver safeguards

`validation/live_yele2026_10_26.py` verifies frozen configuration/code and the selected source PDF hash before execution. It rejects configurations permitting more than 100 new model requests. It checks model access before scheduling pages, keeps credentials in memory, redacts credentials in failure diagnostics, and records the workflow's actual usage/cost summary. The CLI permits stopping at PDF extraction or its local import checkpoint only. No production extraction or policy behavior was changed during this test preparation.

The seven network/recovery regression tests pass. The test driver compiles. The completed run's frozen inputs/configuration/code and handoff verification pass. No production extraction or policy behavior was changed during this test.

## Approval boundary

Automatic approval review initially rejected the network-enabled generation command because the retained explicit approvals covered particular pages rather than the broader payload. The user then explicitly approved this 44-page document's text/images/crops and saved candidates, with at most 100 new generation requests. The approved test used 24 requests and stopped before policy-model execution.

Existing saved pages and the immutable parent are preserved. [Open the completed workflow](http://localhost:8504/?run=2026-10-26_09-48-45_gpt-6-luna%2Bgpt-6-sol).
