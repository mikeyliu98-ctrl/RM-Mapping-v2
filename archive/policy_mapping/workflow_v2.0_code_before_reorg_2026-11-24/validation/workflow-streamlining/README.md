# Whole-workflow audit and streamlining

## Follow-up · 24 November 2026

Stage 6 reuses the Roadmap index across candidate workers and snapshots only
their owned pages, explicit context pages and linked headers when verifying
matching receipts. Stage 7 assembles each chunk's ledger once and schedules its
work directly. An independent zero-row challenge still reads the whole document.
A follow-up to that challenge schedules only the batches with unconfirmed pages.
The saved Livestock Bill comparison retained the evidence, ledger and legislative
cues in all 21 omission chunks.

Stage 6 source preparation checks the original PDF hash once for its native
read and context binding. The selective OCR reuses one lazy PDF handle. The
[saved repair replay](../benchmark-gap-recovery/gap-audit-replay-2026-11-24.md)
produced identical results before and after these source changes.

Checkpoint reads verify the current hash before reusing decoded data. Lean
stage input records reference verified upstream files and retain derived values
with the attempt. Using the saved 83-page run, the same reconstructed export
input measured 1,469,782 bytes when compressed as a full snapshot and 554 bytes
as a compressed reference index. The seven upstream checkpoints loaded in a
median 0.43 seconds with repeated decoding and 0.03 seconds with warm reuse.
These are local measurements with no paid requests.

The full v2 test suite passed all 462 tests. The legacy regression subset passed
41 tests. Both benchmark applications imported, and 20 saved matching receipts
verified against their original candidate-specific schema names and hashes.

## Earlier audit · 23 November 2026

Audited and improved on 23 November 2026. Scope: the isolated v2 workflow,
from PDF preparation through Excel export, repeated tests, progress, accounting
and startup. No paid requests were made and historical results are preserved.

## What the workflow does

```mermaid
flowchart LR
    A[1 Local Docling extraction] --> B[2 Python assembly and source lock]
    B --> C[3 Policy Actions]
    B --> D[4 Policy Targets]
    C --> E[5 Source and image evidence checks]
    D --> E
    E --> F[6 Roadmap matching and validation]
    F --> G[7 Search for missing source measures]
    G --> H[8 Python reconciliation and Excel export]
    G --> I[Only new measures: source checks and matching]
    I --> H
```

Stages 3 and 4 already overlap. Pages/candidates use bounded parallel requests.
Stage 7 performs one full source-discovery pass and processes its additions;
it does not rerun every existing mapping. Python assembles the final workbook.

## Findings and implemented changes

| Area | Finding | Change |
| --- | --- | --- |
| Opening and polling | Every refresh reparsed all receipt bodies, and collapsed repeat controls reloaded historical manifests. | Cache only compact accounting/history projections with file-change invalidation; hydrate only the selected saved template; avoid disabled-control history scans. |
| Spending checks | The same receipt set was reparsed under the shared request lock; an unused duplicate cost calculation ran too. | Reuse fresh accounting projections, remove the redundant calculation, preserve unknown-charge handling and thresholds. |
| Request preparation | Each candidate copied the whole multi-document page catalogue. | Snapshot only referenced pages, required headers and the cover under the existing lock; preserve prepared messages. |
| Review input | Arbitration/recovery repeated full Roadmap criteria in options and two shortlist records. Claude/local validators missed existing compaction. | Share complete criteria once with ordered per-candidate references, for validation, arbitration and strict recovery across providers; rebuild the actual wire request after compaction. |
| Visual evidence | Proof restoration scanned history even with no pending candidates. Repeated checks decoded the same large request and images. | Stop empty/completed scans; bounded compact material cache, while rehashing current files/images and checking every candidate binding. |
| Recovery work | Source verification revisited accepted rows and ordinary agreed exclusions. | Check inexpensive eligibility first; verify only candidates that can actually enter recovery. |
| Receipt integrity | A same-source receipt was not sufficiently bound to the exact recovery request and model settings. | Require exact candidate, original PDF, context, canonical criteria, settings and explicit recovery binding. Resolve shared references before comparing. |
| Duplicate handling | Combining occurrence pages/locators changed a verified representative and invalidated its source-image proof. | Keep the representative's verified evidence fields unchanged; record other occurrences separately in the audit. |
| Late recovery | The last recovery path lacked governing context and full criterion assessments before finalization. | Supply the source package and require consistent complete component proof. Keep two independent reviews and a third only on disagreement. |
| Optional local LLM | Programmatic extraction enabled a per-page organizer that the UI disabled; launch always prepared an unused large model. | Align the default to disabled; normal online launch skips optional model setup; show its settings only when enabled. Explicit setup/local edition remain supported. |
| Empty Docling output | An empty conversion could miss selective repair and omit the original image in lean mode. | Retain measured native text when available; preserve scanned/vector source images and unresolved diagnostics; verify truly blank source pages. |

## Measured improvements

Measurements use the saved 83-page Livestock Bill run, without new inference.

| Operation | Before | After | Scope |
| --- | ---: | ---: | --- |
| Repeated accounting for 628 receipts | 1.217 s | 0.037 s | About 32× faster local refresh, identical cost result. |
| Listing 52 historical workflows | 0.347 s cold | 0.0065 s warm | About 53× faster local history lookup. |
| Candidate request preparation | 0.454 ms | 0.029 ms | 2 pages copied instead of 83; prepared messages identical. |
| Text in 83 arbitration prompts | 24,964,740 characters | 8,974,775 characters | 64.1% less text; complete criteria and source images retained. |

The last row measures characters, not provider tokens or bill reduction. None of
these figures establishes an end-to-end runtime or a new mapping accuracy rate.
See [local-measurements.md](local-measurements.md) and
[historical-timings.md](historical-timings.md) for evidence and limitations.

## What still takes time

The last three policy tests reused their PDF extraction. Stage 6 still took
about **11–12 minutes**, and Stage 7 about **10.5–12.6 minutes**. The latest run
included 56 mapping-validation calls with a median of about 107 seconds and
a 95th percentile of 230 seconds. Stage 7 includes matching and validation of
new discoveries. OCR is therefore not the main delay in those policy tests.

An independent 83-page Docling extraction took about **265 seconds**. The
current Docling backend converts pages/documents serially; the API concurrency
setting does not make that local converter parallel. Converter/process isolation
and bounded memory need a separate performance experiment before changing this.

The next model-performance experiment should reuse one saved extraction and
compare the new compact inputs with the earlier baseline, measuring semantic
coverage, mapped actions/targets, actual latency and cost. Stable schema/template
reuse is another candidate: singleton matching schemas currently vary by
candidate ID. Any change must retain exact Python identity checks and be tested
for receipt compatibility and output stability. No model downgrade or removal
of evidence/omission checks was made in this audit.

## Storage and reproducibility

Current directory sizes: historical v2 outputs approximately **14 GB**,
the v2 environment **1.9 GB**, optional model assets **1.2 GB**, runtime
**57 MB**, and local distribution builds **3.3 GB**. Historical outputs are the
largest retained component. Existing lean exports and request compression stay
in place. Historical reference runs need a deliberate retention/archive policy;
they are not redundant just because their outputs are mostly text.

New caches are in memory and bounded: compact accounting/history entries and
visual material at 32 entries / 8 MiB. Raw page images/base64 are not retained
by those projection caches. Native source bytes and original visual receipts
remain authoritative; no cache can authorize a changed source or an unsupported
policy mapping.

## Verification

- Full v2 workflow suite: **406 passed** in 104.10 seconds.
- Legacy workflow and shared production regression checks: **62 passed**.
- Existing model benchmark, PDF content benchmark and workflow entry points
  parse/import without starting a job; Streamlit interface controls are covered
  by the workflow tests.
- End-to-end tests exercise the real controller, request receipts, strict
  response parsing, source gates, omission recovery, reconciliation and Excel
  export with locally scripted provider responses.
- Source-proof tests reject changed candidates, images, headers, requests and
  receipts, including same-size replacements with preserved modification times.
- Shared-criteria tests cover OpenAI, Claude and local transports; the recorded
  request matches the actual sent wire payload and expands to the same criteria.
- Empty-conversion cases cover readable native text, scanned/visual sources,
  blank pages, faint/small native text and source-fallback failures.

The tests validate the implementation and failure handling, not fresh model
accuracy. No paid inference was used for these checks.

Use the same launcher for the online workflow and start a new workflow to use
the updated code. Reuse saved Stage 1/2 extraction for policy-only testing.
The final deliverable remains the Policy Actions / Policy Targets Excel workbook,
with Markdown stage reports and detailed audit records.

**New API requests: 0. New API cost: $0.** Model quality, future billing and the
five-minute goal still require measurement in a controlled model run.
