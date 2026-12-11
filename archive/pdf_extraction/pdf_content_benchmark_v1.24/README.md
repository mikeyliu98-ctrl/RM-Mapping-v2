# PDF content extraction benchmark

**Audit compatibility and cleanup (1.24.0).** Claude audit calls use
`claude-messages-v2`: a flat, required `response_json` string envelope with no
nullable unions or nested correction objects in the compiled wire grammar. The
full canonical response schema is supplied as format instructions. Python decodes
the envelope and validates the original `AuditCorrection` / `PageVerification`
schema, source references, page identity and omission guards. Native response text,
decoded canonical text, exact wire request and version are recorded separately;
replay verifies that they agree. Extraction requests keep their existing schema.
Historical `claude-messages-v1` replies retain their original replay semantics.

The first actual Claude audit per model/effort/wire schema is the compatibility
check. Its response is used normally, so no throwaway preflight request is added.
Waiting audits are released after HTTP acceptance of the schema. A shared
grammar/schema rejection blocks unsent audits: they are marked **skipped**, have
zero API calls and retain available extraction with a warning. A batch shares this
gate across all document workflows, including two-pass verification. Transient
network, rate-limit and page-specific image errors allow another single probe;
they do not mark the schema incompatible. Compatibility never carries across
independent runs. This limits repeated schema failures without certifying content.

New correction contract `source-bound-page-patches-v5` accepts `after_block_id` as
an explicit `insert_after` anchor. When both insertion-anchor fields are supplied,
they must match. Empty block replacements/insertions are deferred as advisory
cleanup, preserving original source content; useful nonempty corrections still
apply together. Duplicate removal remains independently source-proven. Legacy
v1–v4 patch application and v4 operation provenance remain frozen for replay.
`audit_binding.recover_saved_correction` evaluates saved v4 responses under v5
without editing original verdicts or files. Nutrition PDF59's saved insertion
now applies, and PDF1's empty visual cleanup is safely deferred. Evidence is in
`validation/audit_fixes_2026_10_23/`. No new paid requests were needed for those
recoveries. A live Claude compiler check requires a Claude key in the UI; offline
tests use a schema-rejecting HTTP fixture and exercise 128 concurrent audits.

**OpenAI and Claude providers (1.23.0).** The sidebar has separate password fields
for **OpenAI API key** and **Claude API key**, plus an **API provider** selector.
Only the selected key is sent to its provider. OpenAI defaults to `gpt-6-luna`;
Claude defaults to **Claude Haiku 5.5** (`claude-haiku-5-5`). Both default to low
extraction effort and high audit effort. Model rows, discovery caches and verifier
model selections are independent between providers. Keys can also come from
`OPENAI_API_KEY` and `ANTHROPIC_API_KEY` (or `CLAUDE_API_KEY`) in environment or
Streamlit secrets. Keys stay in memory and are never written into run artifacts.

Use **Refresh Claude Models** to discover the account's exact IDs and supported
efforts. The bundled Haiku default is an official documentation snapshot checked
on 2026-10-23, not proof of account access. Pricing refresh preserves the last
verified rates when documentation is unavailable or ambiguous; unsupported
long-context charges are marked unavailable rather than guessed. A workspace
scoped Claude key needs no workspace field; otherwise enter the optional Claude
workspace ID (`ANTHROPIC_WORKSPACE_ID` is also supported).

Claude uses the native Anthropic Messages API, version `2026-10-21`, via HTTPX.
Temperature is disabled because that API version does not accept sampling
parameters. Shared prepared text, page/crop pixels and original PDF data are
converted to the native input blocks without adding extraction instructions.
OpenAI's image-detail hint has no Claude equivalent; the same prepared pixels
are retained and that difference is recorded. Claude's wire schema moves
unsupported numeric/length constraints into descriptions; every reply is still
validated against the original versioned Pydantic schema. Each call records the
exact native request, response, provider, endpoint, effort, token/cache partitions
and pricing snapshot. Python audit receipts bind the wire request as well as the
logical source, and replay checks both. No API keys or authorization headers are
saved. Claude uses the standard-only service tier; no OpenAI cache controls are
sent to Claude. Its default prompt-cache behavior is left unchanged.

New single-document and batch folders include the selected extraction and audit
model IDs (deduplicated), for example
`2026-10-23_12-30-00_batch+claude-haiku-5-5`. Document subfolders remain separate;
historical folders and outputs are not renamed. Automatic delivery, native-text
recovery, shared concurrency limits and the existing batch cost confirmation
continue to apply. This adds no policy/action/target extraction.

**Independent correction and cleanup validation (1.22.0).** New efficient audits
use `source-bound-page-patches-v4`. Number, text and table corrections are validated
as one content group, preserving dependencies between table splits and insertions.
Python then checks each duplicate deletion independently. An unproven deletion
retains the text and records an advisory warning; it no longer discards valid
content corrections or creates a human-review requirement. Schema, source binding
and native-text omission guards remain mandatory. Per-operation application
provenance is saved and checked during replay/export. Historical v1–v3 proposals
retain their original atomic application rules.

The saved nutrition correction for actual PDF page 91 (printed page 81) is
recovered without new API calls under
`validation/partial_corrections_2026_10_22/corrected-nutrition-document/`.
This separate derived export preserves all 105 other pages and the original run.

**Python-owned audit identity (1.21.0).** New efficient audits use
`source-bound-page-patches-v3`. The API response contains content decisions and
corrections only (`AuditCorrection`); Luna no longer copies page hashes or request
IDs. Python saves a unique, hash-bound request receipt before the API attempt and
attaches the original page number/hash to the internal proposal after receiving
the response. Receipts bind the document, parent candidate, prepared page/input,
source review and exact API transport. They are local metadata, not API parameters.

Before applying corrections, Python checks the saved request/call evidence and
that the selected candidate is still the frozen parent. A changed page or newer
selection is rejected as `stale_audit`; content/source guards still apply normally.
Parallel replies remain associated with their originating requests. The saved
receipt, raw content response and Python-bound proposal replay independently at
load/export. Historical v1/v2 records keep their original hash-validation rules.

`audit_binding.recover_legacy_hash` provides read-only recovery of v2 hash-copy
errors when the saved request independently proves the exact candidate/source.
It preserves the original response and verdict and attempts all normal content
checks. Hash recovery does not authorize deleting unproven duplicates. The two
known rejected responses (nutrition page 1 and food-safety page 49) have proven
request bindings but still fail their duplicate-deletion checks; their original
outputs remain the available results. Evidence is in
`validation/python_bound_audits_2026_10_22/`. No new paid requests were made.

**Balanced delivery (1.20.0).** Efficient mode keeps one primary pass (Luna low),
selective high audits, native routing, 10 preparation workers, 100 extraction and
100 audit slots, and 200 document coordinators. It adds local source-backed table
grouping and duplicate cleanup before auditing and after a correction. No new
paid audit round or human-review step is added.

- New efficient preparations use `source_comparison_version: 3`. Complete,
  uniquely matched measured source cells and adjacent same-cell native lines can
  establish line-break hyphen equivalence, even when PDF serialization interleaves
  table columns. Source/output wording and real repeated occurrences stay intact.
  Existing version-1/2 runs retain their comparison rules.
- Source table rows and spanning headings are matched uniquely. Python splits
  combined tables into section groups only when every row has a source anchor
  and no merged cell crosses a split. Every cell string and span is preserved;
  unavailable section bounding boxes remain null. Ambiguous associations enter
  the selective audit queue rather than passing solely on word coverage.
- Native recovery fragments are removed only when their own measured native
  occurrence survives in a complete, source-matched cell. Identical words or
  numbers elsewhere never justify deletion. Parent candidates stay immutable.
- The version-2 patch contract also supports source-proven `delete_duplicate`
  and verbatim `move_block` operations. `accept` with remaining uncertainties is
  valid transport, but local checks retain the uncertainty and do not certify a
  resolved grid. Returned patches rejected locally are labelled `patch_validation`.
  Version-1 patch records still replay under their original contract.
- Each completed audit writes a recoverable workflow checkpoint. Full source
  replay, exact assembly and export validation run at completion and saved-run
  load, avoiding a full replay of every prior page after each concurrent result.
- New efficient exports include `agent-input.json` and `agent-input.jsonl`, also
  downloadable in the UI and included in document/batch source bundles. They
  carry the authoritative document hash, ordered verbatim blocks, actual PDF pages,
  printed labels, preceding heading/table references and unresolved table/grid
  diagnostics. Chunks preserve page boundaries and keep tables/blocks atomic,
  with a soft 16,000-character limit. All blocks are hash/copy checked exactly
  once. Context references indicate reading order, not inferred policy or a
  verified continuation. Missing cells/column labels must not be invented.

For a downstream agent, use `agent-input.json` for one document or the JSONL
manifest followed by its ordered chunk records for streaming. `assembled.json`
remains authoritative. This pipeline performs no policy/action/target extraction
and does not automatically send these packages to another service.

Local replay of the latest saved 199-page batch corrected heading groups on
nutrition PDF pages 90, 91 and 93, and removed 43 source-proven duplicate blocks.
Every table cell string stayed in its original order. The projected audit queue
fell from 43 to 39 using the same saved primary responses. This is a local replay,
not a fresh model run or a measured live cost/latency claim. Reproduce it with:

```bash
.venv/bin/python -m pdf_content_benchmark.validation.balanced_replay \
  pdf_content_benchmark/outputs/batches/2026-10-21_22-47-42_batch \
  pdf_content_benchmark/validation/balanced_workflow_2026_10_21/replay
```

The audit response schema is generated from Pydantic; Python separately enforces
source/provenance and cross-field constraints. See the official OpenAI
[Structured Outputs guide](https://developers.openai.com/api/docs/guides/structured-outputs).

**Efficient delivery architecture (introduced in 1.19.0).** The Streamlit default is **Efficient extraction
and Python assembly**. It applies five cost controls:

1. Reliable plain-text pages use their measured native text and local reading-order
   checks without an API client. Missing/unreliable native text, tables, pictures,
   charts, rotated pages, preparation errors and unresolved visual evidence route
   to the selected model. Local acceptance compares source-word occurrences;
   block counts never establish completeness. Printed labels are identified from
   visible native text and remain separate from actual PDF page numbers.
2. Complex pages get one primary extraction pass (Luna low by default), followed
   by local omission recovery and checks. Only blocking text/source issues queue
   a high-reasoning audit. Cosmetic and low-priority picture OCR warnings remain
   recorded without triggering paid verification. There is no automatic second
   extraction pass; configured retries still apply to failed primary attempts.
3. High audits return content corrections bound by Python under `source-bound-page-patches-v3`:
   replace/insert a block, correct a cell, move a block, or remove a
   source-proven duplicate. Python preserves untouched content. Wrong-page/hash/target/evidence references, schema-invalid changes,
   and corrections introducing any additional missing native word occurrence are
   rejected. Ungrounded geometry remains unavailable. Failed/unresolved audits retain available content;
   no human-review queue is created. Raw responses and source-bound repair records
   remain immutable, and patches are replayed when results are loaded/exported.
4. Full-page and required picture-scope views remain supplied. Other overlapping
   crops are omitted only when a retained view covers their complete measured
   rectangle at equal or higher pixel density. High-resolution details survive
   when the full view is lower resolution. Unknown measurements keep the crop.
   Source images are archived unchanged; omission/covering-view receipts record
   exactly what was supplied. OCR failure never establishes text absence.
5. Supported GPT-6/GPT-5.6 models use explicit 30-minute caching with a breakpoint
   after reusable developer instructions. Page text/images and one-off audit
   candidates follow that boundary and incur no cache-write charge. Older or
   unverified model families retain the implicit API default. Actual cache reads,
   writes, request settings and token costs are recorded; hits are not guaranteed.
   The minimum cacheable prefix still applies. See the official
   [prompt caching guide](https://developers.openai.com/api/docs/guides/prompt-caching).

This mode optimizes delivery, rather than measuring independent two-pass agreement.
**Single-pass model comparison** and **Two-pass verification and Python assembly**
remain available with their existing model-comparison behavior. Comparisons keep
identical preparation/instructions/schema across models. Historical frozen inputs,
verdicts and source-review parameter snapshots remain valid. In efficient mode,
`input_manifest` records each page's route, locally produced candidate and actual
prepared input types. A local route explicitly records no API transmission;
API attempt records establish what was submitted for model routes. Workflow
provenance, `optimization_summary`, JSON/Markdown/Excel and the source ZIP use the
same authoritative `pdf-content-v1` document schema.

Efficient mode works for one document or up to 200 concurrent document workflows,
sharing the existing 10 local preparation, 100 extraction and 100 audit worker
limits. Batch confirmation freezes the actual optimized preparation/cache settings
and includes an upper request scenario of one extraction and one possible audit
per page, before local skips. The multi-document cost confirmation remains required.

CLI opt-in (the CLI's previous default and `--two-pass` remain available):

```bash
.venv/bin/python -m pdf_content_benchmark "document.pdf" --efficient
```

`--efficient` and `--two-pass` are mutually exclusive. Programmatic callers can use
`efficient.run_efficient` with `OptimizationConfiguration`; native routing, crop
selection and explicit caching may be disabled independently for controlled tests.
Efficient delivery permits one bounded audit round; its default is Luna high,
180 seconds, one attempt, with no repeat after timeout. It never certifies zero
omissions or perfect OCR. These changes do not add the separate overnight Batch API.

The latest saved 199-page batch was replayed read-only without API calls. Eleven
pages passed conservative native routing, the projected audit queue fell from 99
to 44, and supplied images fell from 988 to 834 per extraction pass. This uses
saved first-pass outputs, not new optimized-prompt responses. It does not measure
live savings or establish unchanged visual fidelity. Test/replay evidence is in
`validation/cost_optimization_2026_10_21/`. Reproduce the local replay with:

```bash
.venv/bin/python -m pdf_content_benchmark.validation.cost_optimization_replay \
  pdf_content_benchmark/outputs/batches/2026-10-21_20-33-20_batch \
  pdf_content_benchmark/validation/cost_optimization_2026_10_21
```

**False-omission prevention and bounded audits (1.18.0).** New preparations use
`source_comparison_version: 2`. Native coverage checks recognize a discretionary
line-end hyphen only when both missing fragments have an unused exact joined-word
occurrence in the output, and native source regions confirm adjacent lines in the
same column/band. Repeated occurrences are counted separately; numbers, codes,
case/spelling changes, unsupported geometry and genuinely missing wording remain
disagreements. Caption exclusions are applied before this check. The source and
extracted text remain unchanged, and every match is recorded in diagnostic evidence.
Older preparations/snapshots retain version 1.

New UI/CLI/programmatic default audit settings are **Luna high, 180 seconds, one
attempt**. Primary extraction keeps Luna low and its existing settings. New workflow
transport records `retry_audit_timeouts: false`: a timed-out high-effort audit is
not automatically repeated, either as another attempt or in a later verification
round. Available raw/native output is delivered automatically with the timeout
recorded. Retryable connection/rate-limit errors still follow the explicitly selected
attempt limit. Timeout/attempt controls remain adjustable; these are per-request API
timeouts, not a total-document processing deadline. Saved workflows retain their
recorded timeout, attempt count and legacy timeout retry behavior.

CLI audit settings are independent of extraction: `--verification-timeout 180` and
`--verification-attempts 1`. Changing `--timeout` or `--attempts` affects extraction.

A read-only replay of the completed 106-page/93-page batch reduced the food-safety
document's detected native-token mismatches from **249 to 71**, affecting **7 pages
instead of 23**, without editing any output. The projected raw audit queue decreased
from 69 to 56 pages when only the resolved native flags were removed. This is a local
diagnostic projection, not measured live speed or proof of zero omissions; genuine
table/source uncertainties remain recorded. Evidence and regression results are in
`validation/workflow_prevention_2026_10_21/`.

**Document batches (1.17.0).** Select up to **200 PDFs** in the uploader. The
**Concurrent documents** control defaults to **200** and accepts 1–200. Multiple
documents use a background batch coordinator; the page remains usable while the
batch runs. A single uploaded PDF retains the existing single-document workflow.

Click **Run Content Extraction Benchmark** to open **Confirm potentially costly
batch**. Local preflight counts actual PDF pages without sending content to an API.
The dialog shows valid/invalid document totals, pages, model/reasoning settings,
maximum configured request attempts (including retries and audit rounds), and the
frozen pricing snapshot. When verified rates are available, it shows an explicitly
labelled output-token allowance scenario. Input text/images/crops/audit candidates
cost extra; the scenario is neither an expected bill, a total-cost ceiling nor a
spending cap. Acknowledging the cost and clicking **Confirm and start batch** is
required before batch API work begins. Cancel/dismiss starts nothing. Confirmation
is bound to the exact PDF hashes, filenames, settings, prices and code snapshot.

The pricing dialog uses compact separate tables for **base USD rates per million
tokens** and the **batch output allowance**. Dollar labels preserve sub-cent rates
(including cache writes); unavailable prices/costs are labelled explicitly. Pricing
dates, source links and conditional-rate scope appear in a separate expander. A
conditional pricing snapshot can show verified standard base rates while retaining
an unavailable batch scenario. Presentation does not change the frozen billing
calculation or treat base rates as a guaranteed total bill.

Document concurrency and page concurrency are separate. All active documents share
one pool of **10 local preparation processes**, up to **100 extraction requests**,
and up to **100 audit requests**, according to the selected settings. MuPDF page
work runs in spawned processes; parent-process metadata probes are serialized.
Bounded per-document queues prevent a large PDF from submitting every page ahead
of other documents. A document coordinator runs its model cases/passes in sequence
using the shared page pool; independent document workflows run concurrently. The
account's API rate limits and local resources still determine actual throughput.

The batch monitor has one total progress bar and a separate labelled page-grid section
for each document (all PDFs visible for batches of up to five; choose up to ten visible
PDFs for larger batches). Each section shows its filename, document ID, actual page
count, progress and current message. Page numbering restarts in each PDF. Yellow
means processing/auditing/finalizing, green means delivered
(possibly with warnings), and red means failure. Invalid PDFs and document failures
are isolated; other documents continue. Two-pass batch delivery remains automatic,
with native-text priority and no human-review queue. Reviewed reference uploads are
available for single-document runs only, to prevent applying one reference to 200
unrelated PDFs.

An unresolved/failed AI audit in automatic delivery mode shows **Finalizing · warnings**
until the configured attempts finish and Python selects the available output. It is
not a request for human review. Audit requests waiting two minutes show **Audit slow**,
with elapsed time, attempt and per-attempt timeout. Final delivered warnings remain
green; pages without usable content remain red. Quality checks and delivery status
are separate columns in the automatic workflow comparison. Saved batches retain the
separate document grids, and `?batch=<batch-folder-name>` opens a saved batch without
new API work.

Batch folders live under `outputs/batches/<batch-id>/`. `batch.json` records the
plan/confirmation, document hashes, individual run folders, status, failed/warning
pages, tokens, calls, timing and available cost estimates. Each document retains
the existing full run artifacts under its own `documents/D0001/...` folder, including
duplicate filenames as distinct jobs. `batch-summary.xlsx` compares documents.
**Build all document results ZIP** packages each document's JSON, Markdown, workbook
and referenced source images on disk. Detailed provenance/API records and original
PDFs remain in the individual run folders. Saved batches and individual results can
be loaded without new API calls. Checkpoints preserve partial results after a server
restart; processing is not automatically restarted or rebilled.

Offline tests cover 200 simultaneously active document coordinators, shared worker
limits, the complete extraction/audit/assembly/export path, invalid/failed-document
isolation, duplicate filenames, exact confirmation binding, dialog cancellation and
UI reruns. They do not establish production speed or account capacity for 200 live
documents. No paid batch is started as part of these checks.

**Two-pass workflow (introduced in 1.17.0): Luna low extraction, Luna high audit.** Selecting
two-pass mode uses exact model `gpt-6-luna` with `low` effort for both
independent extraction passes, and `gpt-6-luna` with `high` effort for source audit.
Each phase supports up to 100 concurrent page requests. The CLI uses the same
model/effort defaults when invoked with `--two-pass`; all settings remain explicit
and adjustable. Saved workflows retain their recorded settings.

**Native-text priority and ten-page local preparation (1.16.0).** New UI/CLI
two-pass runs prefer reliable native PDF wording when a model omits words. Python
can restore source-owned paragraphs, missing lines within columns, headers and
footnotes, and incomplete cells with measured source geometry. For an unanchored
plain-text page whose model wording is contained in the native source, the complete
native layer takes priority. AI-only visual/chart wording remains retained. A failed
AI response can still yield partial native text. Every correction is a separate
candidate with source/parent hashes and a replayable record; raw AI responses and
verdicts remain unchanged. This is text recovery, not a claim that PDF text layers
are always correct or that every omission can be resolved. Unreliable native glyphs
never override AI/OCR wording, and unresolved issues remain warnings without human
approval.

The UI defaults to **Local preparation pages at a time: 10**. Each independent
process opens its own PDF and renders/extracts/OCRs one page; only ten jobs are queued
at once. The coordinator records results in actual PDF page order and handles errors
per page. Spawned processes avoid sharing MuPDF objects across Streamlit threads.
OCR workers default to one OpenMP thread. Diagnostic timing/process IDs are recorded
separately from source text and geometry. Extraction/audit still allow up to 100
concurrent API requests; local preparation makes no model calls.

CLI defaults: `--preparation-workers 10`, native priority enabled in two-pass mode.
Use `--no-native-text-priority` only for an explicit comparison experiment. Python
API callers can select `PreparationConfiguration(preparation_workers=10)` and
`run_two_pass(..., native_text_priority=True, delivery_policy="automatic_best_effort_v1")`.
Their historical defaults remain available for compatibility.

To apply native priority to a separate saved delivery without API calls:

```bash
.venv/bin/python -m pdf_content_benchmark.delivery \
  pdf_content_benchmark/outputs/EXISTING_RUN \
  --output pdf_content_benchmark/outputs/NEW_NATIVE_PRIORITY --native-text-priority
```

A local 44-page Yelemat preparation comparison observed approximately 77.4 seconds
serially and 18.3 seconds with ten processes (4.23× faster). All 44 pages retained
identical native text/regions, source-image hashes and model input payloads; timing
diagnostics differ naturally. No preparation pages failed and no API calls were made.

**Automatic best-effort delivery (1.15.0).** New UI/CLI two-pass runs use
`automatic_best_effort_v1`: no human review, page selection or source-review
approval is allowed in this mode. The audit still tries to correct omissions,
and exact native-source recovery still runs. After the configured audit limit,
Python exports the best available candidate even when quality checks retain
omissions, uncertainty or disagreement. A valid source-bound audit selection is
preferred; when the audit fails or remains unresolved, raw candidates are selected
by usable page status and native-word coverage, with deterministic ties. Block
count is not a completeness score. Missing content is never invented.

Delivery and quality results are separate. `completed_with_warnings` means output
is ready with recorded issues; it does not turn a failed text check into a pass.
`completed_with_failures` still exports the document, retaining failed placeholders
for pages with no usable response. The manifest records delivered, warning and
failed pages, `human_review_required: false`, and an empty human-review queue.
JSON, Markdown and Excel remain available. Finished pages are green, including
pages labelled “Finished · warnings”; failed pages stay red with the label “Failed”.

New automatic audits use `source-page-verification-v10`. Extraction remains Luna
low, audit Luna high, with up to 100 concurrent page requests per phase. Existing
saved runs retain their recorded delivery policy, and historical strict experiments
remain available. Programmatic callers opt in with
`run_two_pass(..., delivery_policy="automatic_best_effort_v1")`; the Python API’s
historical default remains review-gated for compatibility. The CLI returns success
for delivered output with warnings and a nonzero status when pages actually failed.

To convert a saved result into a separate automatic delivery without API calls:

```bash
.venv/bin/python -m pdf_content_benchmark.delivery \
  pdf_content_benchmark/outputs/EXISTING_RUN \
  --output pdf_content_benchmark/outputs/NEW_AUTOMATIC_DELIVERY
```

This preserves original candidate text and AI verdicts. Its audit prompt/call records
remain historical; conversion does not resume the old experiment with a new prompt.

The progress display has one overall bar and a tile per actual PDF page.
Preparation, both extraction passes, source checks/audit decisions and final
exports contribute to the total. The bar stays below 100% until the workflow and
exports finish; it measures completed work rather than elapsed/remaining time.
Gray tiles are queued/prepared, yellow tiles are processing or auditing, green
tiles are accepted, and red tiles failed or need attention. Retried API errors
stay yellow until the page's final result is known. Agreement plus passing source
checks may finish a page without an extra paid audit request. Saved runs also
show the total bar and per-page delivery status.

**Automatic completion (1.14.0).** Text acceptance revision
`text-completeness-checks-v3` lets the source-aware audit settle low-pass picture
classification conflicts when the selected picture assessment is bound to the
supplied crop, native text has no missing words, and chart-data checks pass.
It recognizes both generated geometry-warning variants. It never excludes
protected native, table or chart content. New rules-5 text-focused audits use
`source-page-verification-v9`; historical strict prompts and raw verdicts remain
unchanged.

After each audit round, Python attempts local completion before scheduling another
round. It can recover wholly omitted trailing native lines on reliable single-column
pages, using their exact text, measured boxes and source IDs. Partial lines,
ambiguous placement, tables and unreliable native text remain unresolved. Repairs
create separate candidates with replayable source/parent hashes; original model
responses are preserved. Genuine document-text failures stay explicit rather than
being automatically accepted. This step requires no human selection or new API call.

To apply automatic completion to a separate copy of a saved run:

```bash
.venv/bin/python -m pdf_content_benchmark.validation.text_completeness_review \
  pdf_content_benchmark/outputs/EXISTING_RUN \
  --output pdf_content_benchmark/outputs/NEW_AUTOMATIC_RESULT --automatic-completion
```

**Picture and diagram-link fixes (1.12.0).** Text acceptance revision
`text-completeness-checks-v2` treats a protected-geometry picture warning as
advisory only after a source-aware verdict, positive native-text coverage with
zero missing words, and clean chart-data checks. This accepts delivery with a
portrait/badge warning; it does not authorize picture exclusions or remove any
native text, table or chart protection. Actual missing words, unreadable document
text, chart values and unknown source errors remain blocking.

The visual formatter now preserves `Chart labels:` and `Chart title:` metadata
on image/diagram blocks before validating the linked table. Previously it could
replace the marker with a generic picture note and then report its own missing
link. The output guard records `visual-content-output-v4` for useful-picture runs.
To repair existing formatting metadata using an unchanged saved verifier result:

```bash
.venv/bin/python -m pdf_content_benchmark.validation.text_completeness_review \
  pdf_content_benchmark/outputs/EXISTING_RUN \
  --output pdf_content_benchmark/outputs/NEW_FIXED_RUN --repair-chart-links
```

The repair creates a separate local candidate with a replayable parent/hash proof;
only the chart-link notes, their generated warnings and formatter-induced status
may change. Literal wording, tables, source references and reading order remain
unchanged. Original AI candidates and verdicts stay preserved, and no API calls
are made. The saved-workflow picker lists the most recently saved result first.

**New UI/CLI runs default to a maximum of 100 simultaneous page requests.**
Each request still extracts one assigned PDF page. One shared extraction pool
spans all model cases and both independent passes, so two passes do not double
the limit to 200. Completed pages are checkpointed immediately and assembled
in actual PDF page order; failures and partial responses remain page-specific.
Independent page workers use separate clients, call IDs and response records.
Verification is a later phase, also configurable from 1 to 100 concurrent pages.
Native/OCR preparation still precedes extraction. API rate limits can reduce
achieved concurrency; retries respect numeric `Retry-After`/`retry-after-ms`
headers (and HTTP-date retry hints) or use bounded exponential backoff.

Use **Concurrent extraction page requests** and **Concurrent page verifications**
in the interface, or `--page-workers 100 --verification-workers 100` in the CLI.
The values are recorded in JSON and the comparison workbook. Existing saved
workflow settings are preserved. Programmatic callers retain serial extraction
unless they pass `page_workers=100` to `run_benchmark` or `run_two_pass`.
This changes scheduling, not extraction prompts, source inputs or output schema.

**Text-completeness quality checks remain recorded.** Missing native
word occurrences, unreadable document text, missing chart data/cells, invalid
source references and unresolved text disagreements remain quality-check failures.
Automatic best-effort delivery exports the selected content with those warnings.
Picture OCR, decorative glyphs, picture-eligibility disagreements and cosmetic
layout diagnostics are warnings. Measured reading-order disagreements receive
the source-aware Luna audit; detailed geometry no longer blocks a source-verified
selection with no remaining text uncertainty. Python copies selected pages exactly.
The recorded acceptance policy is `text_completeness_v1`; passing means no blocking
text issue was detected, not independently proven zero omissions. Page 41 can be
delivered with its original `partial` status when its only uncertainty is picture
scope; the content and historical model verdict remain unchanged.

Saved runs without that policy keep their historical acceptance rules. To apply
the new policy locally, without API calls or rewriting old results:

```bash
.venv/bin/python -m pdf_content_benchmark.validation.text_completeness_review \
  pdf_content_benchmark/outputs/EXISTING_RUN \
  --output pdf_content_benchmark/outputs/NEW_TEXT_REVIEW
```

The separate review includes JSON, Markdown and an Excel workbook, with all
warnings retained. Programmatic `run_two_pass` defaults to text-completeness for
rules 5; historical rules retain their defaults. Set
`acceptance_policy="text_completeness_v1"` explicitly to use it with earlier rules.
Extraction scope stays unchanged: all document text, tables and printed chart
data, useful picture text, no picture captions, and no policy interpretation.

**New runs use rules 5 for autonomous layout decisions** in the UI and CLI.
The **Let AI resolve routine layout decisions** setting is enabled by default
with useful-picture scope. Extraction and verification now use explicit rules
for separate serial paragraphs, complete subtitle headings, grouped quote
attributions, table titles outside the cell grid, footnotes and reading order.
The two-pass queue sends structure-only disagreements to the AI verifier instead
of automatically deferring them to local review. The verifier may select a
source-supported candidate or return a corrected whole page; Python assembles it.
Source and literal-text checks still apply, and bounded verification rounds limit
calls. Picture-consensus and cosmetic checks are advisory under the new acceptance
policy; their historical strict behavior remains reproducible in saved runs.
Single-pass extraction gets the same
layout conventions; independent verification requires the two-pass workflow.

Extraction prompt `faithful-transcription-v8`, verification prompt
`source-page-verification-v8`, and queue `autonomous-layout-review-v3` are recorded
with each rules-5 run. The authoritative JSON schema stays `pdf-content-v1`.
Uncheck the setting or use `--content-rules-version 4` to use the preceding
profile. Historical rules 1–4 and saved runs keep their instructions and behavior.
The programmatic `PreparationConfiguration` default remains rules 2 for backwards
compatibility; explicitly set `content_rules_version=5` for new programmatic runs.
See the [rules and validation record](validation/autonomous_layout_rules_2026_10_20).

The [completed human feedback revision](outputs/2026-10-20_human_feedback_complete_Yelemat_Tirufat)
has **44/44 pages accepted for the flagged review queue**: 35 through automated
checks and nine through scoped user feedback. No queue items remain pending.
Page 32 now has one complete subtitle heading beneath the main title; page 37's
existing footnote 5 and its superscript reference are confirmed and preserved.
The earlier C–I paragraph and Day 2 table-title corrections remain. This closes
the issue queue; it does not certify full-document fidelity or approve an
independent reference. See the [final validation record](validation/human_feedback_final_2026_10_20).

The [recorded human feedback revision](outputs/2026-10-20_human_feedback_Yelemat_Tirufat)
has **42/44 pages accepted for the review queue**: 35 through automated checks and
seven through user feedback. Actual PDF pages **32 and 37** remain pending. Page
25 now gives C–I separate paragraphs; page 36 retains the confirmed attribution;
page 41 places its Day 2 title above the table. Exact feedback, source hashes and
deterministic replay are recorded separately. All original model outputs remain
unchanged. Scoped feedback does not approve the full six-dimensional reference.

The [20 October source-review follow-up](validation/followup_2026_10_20/implementation-and-results.md)
produced a [35/44-page automatically accepted assembled draft](outputs/2026-10-20_source_reviewed_Yelemat_Tirufat_final_v2).
Nine pages remain pending; human reference approval is still pending. This is a
mixed-source repair draft, not a new full-document model score. The Streamlit
interface includes its source/page viewer and JSON, Markdown, source ZIP,
human-pending reference and five-page retest workbook downloads.

New inventory v3 binds opaque image hashes in Python while preserving raw model
classifications. Two source-only Luna readings can supply separately recorded
OCR/classification evidence; uncertain or conflicting regions remain unresolved.
Painted-cell geometry and reading-order v4.2 locate repeated table wording in its
actual cells. Native text, charts/data, uncertainty notes and original runs stay
protected. See the follow-up report for exact limits, inputs and receipts.

This standalone experiment compares faithful transcription of **every actual PDF page** into the same versioned content schema. It does not extract policy actions or targets, interpret policies, match the Roadmap, or invoke the production agents.

The interface and CLI default to **useful picture text**: extract picture text only
when it contains at least **one complete sentence**. Logos, short labels, incidental
lettering and picture captions are excluded. Document body text, scanned pages,
headings, printed page labels, tables and meaningful chart/diagram data remain in
scope independently of sentence length. Charts become structured tables using
explicitly printed values; unavailable values are never estimated by default. The earlier
**All readable picture text**, including short labels, and
**All content, including pictures and captions** scope remains selectable. The chosen
scope is shared by all models and recorded with the experiment.

Rules 4 use separately versioned extraction/verification instructions and explicit
picture scope assessments bound to measured source regions and supplied crop hashes.
Diagnostic assessments are archived separately from authoritative content. Two-pass
automatic exclusions require agreeing assessments; missing, conflicting or uncertain
decisions retain source fallback and require review. Machine agreement is not a
fidelity certificate. Programmatic configuration retains its historical rules-2 default;
set `content_rules_version=4` to select the useful-picture task explicitly.

The v2 picture inventory groups complete measured margin graphics using transitive
source-path connections. A later connecting path merges earlier components, so a
logo is not cropped into incomplete letter fragments. Components overlapping native
text, document panels, scans, tables or required data graphics are rejected. Group
provenance records every source path; grouping alone never permits an exclusion.
Saved v1 inventories retain their original image selection and frozen inputs.

All implementation, tests, caches and run outputs are inside `pdf_content_benchmark/`. The production application and `model_extraction_benchmark/` are unchanged.

## Start the interface

From the project root, using the existing environment:

```bash
.venv/bin/python -m streamlit run pdf_content_benchmark/app.py --server.port 8503 --server.headless false --browser.serverAddress localhost
```

On macOS, double-click `Launch Content Benchmark.command` to start the app and automatically open its webpage. If the app is already running, the launcher opens the existing instance. This application uses port 8503; the existing benchmark uses 8502. Stop this process with Control-C before restarting it. Code changes detected by the UI require a restart so a run cannot silently mix loaded and edited code.

1. Set `OPENAI_API_KEY` in the environment, use the existing Streamlit secret, or enter it in the sidebar. Keys are not saved in benchmark artifacts.
2. Click **Refresh OpenAI Models** to discover account model IDs. Click **Refresh verified pricing and capabilities** to fetch official documentation and verified rates. Missing or ambiguous prices remain unavailable; last verified cached prices retain their original timestamp and cache marker.
3. Upload one PDF or a batch of up to 200 PDFs. Configure shared input preparation;
   a document-specific reference is optional for a single upload. Batch runs require
   confirmation of potential API costs before processing.
4. Add one or more model runs. The same model may appear several times with different reasoning efforts. Each run has independent reasoning, temperature, output-token limit, API timeout and retry settings. Omitted parameters are recorded as API defaults. Unsupported combinations fail explicitly for that model.
5. Click **Run Content Extraction Benchmark**. Inspect source pages, side-by-side outputs, tables, diagnostic logs and page reviews. Download authoritative JSON, readable Markdown, the comparison workbook, and the source-image/output ZIP.

## Two independent passes and Python assembly

Select **Two-pass verification and Python assembly** in **Extraction workflow**.
Configure exactly one primary model run (for Luna, choose the explicit `low` setting),
then choose the verification model and its independent settings (for example Luna
`medium`). Both extraction passes use the same primary model/settings and frozen
page inputs; neither sees the other output. Preparation runs only once. Single-pass
model comparison remains available as the default mode.

Python compares every actual page, ignoring whitespace, IDs, geometry and adjacent
paragraph splits while preserving wording, punctuation, numbers, repeated occurrences,
reading order, printed labels, list items, and table cell positions/spans. Descriptive
visual-note paraphrases are recorded as advisories; they do not alone trigger a paid
verification. Captions represented as table rows versus separate blocks remain explicit
structural differences. Agreement is not proof of completeness: both passes may omit
the same source content. Local native/OCR/layout checks still flag agreeing pages.

For measured contents rows, reading-order validation accepts a list or individual
heading/paragraph blocks only when each complete entry and its destination number
match the source wording and row order. Separate page-label blocks for destination
numbers, added punctuation, swapped numbers, missing lines and duplicate rows fail
the check. This proof preserves the selected text without rewriting its block type.

Unflagged complete agreeing pages receive an explicit automatic acceptance decision.
Disputed, uncertain, failed, or source-flagged pages remain drafts and can receive a
bounded source-verification round. Verification is a separately versioned task that
sees the original prepared source plus both raw candidates. It returns acceptance of
A/B, a corrected page, or unresolved, with supplied region/image references as evidence.
The original PDF and the candidates are transcription data, never instructions.
Acceptance requires valid source references and no remaining uncertainty; Python
rejects automatic approval of partial/unreadable pages, uncertain cells, incomplete
grids, and unresolved high-priority native-text or column-order discrepancies even
when a model calls them resolved. Source-supported partial corrections remain draft
candidates instead of disappearing when the verifier reports uncertainty. OCR-only
disagreement remains an advisory because recognition can be noisy. Corrections are
retained for inspection.
Human reviewers may explicitly accept a partial page while retaining all its notes.

Use page inspection to compare raw A/B and any correction, inspect the source, select a
version, record a reason, and accept or leave it pending. Changing candidates resets
inherited acceptance. **Verify this page against source** makes calls only for that
actual page, with the stored verifier settings and unchanged source input. The saved
round limit is enforced in Python, including unsuccessful rounds; HTTP retry attempts
are separately bounded and logged. There is no unbounded majority-vote loop. Saved
workflows can be loaded without re-uploading the PDF or repeating successful extraction.

`assembly.py` copies whole selected page dictionaries without an AI rewrite. It validates
document identity, every page index, block IDs, reading positions and table spans, and
records exact source-page and assembled-page hashes in a separate manifest. Missing or
failed selections become explicit failed placeholders. Selected unaccepted content is
retained exactly as a draft. Every page `1..N` appears once; `require_accepted=True`
refuses unresolved final exports. The authoritative document schema remains
`pdf-content-v1`; acceptance and provenance do not alter its content fields.

Raw extraction files remain frozen after the two passes. Verification lives under
`verification/`, and workflow files are separate:

```text
workflow.json                 # Comparisons, candidates, decisions, settings and usage
verification/V0001.json       # Source decision, raw calls, failures and usage
verification/inputs/*.json    # Separately labelled source + candidates requests
verification/calls/*/*.json   # Every verifier API attempt
assembled.json               # Authoritative content, copied by Python
assembled.md                 # Readable output, explicitly labelled accepted/draft
assembly-manifest.json       # Selection lineage and exact preservation hashes
workflow.xlsx                # Raw passes, differences, decisions and assembled content
assembled-sources.zip        # Output plus referenced, hash-checked original source images
```

Frozen raw-run, page-input, preparation, candidate, and source-image hashes are checked
on resume/export. Loading a saved workflow rechecks automatic acceptance and logs any
local downgrade separately, retaining historical verifier decisions and raw content.
Explicit human decisions are retained. Verification settings, prompt versions and
pricing are recorded independently; a saved verifier prompt cannot silently change
when the software is updated.
Raw benchmark scores remain separate from delivered assembled-content evaluation.
Aggregate reported usage includes both extraction passes and all verifier attempts;
unreported usage or unverified pricing keeps dollar totals unavailable.

The API's recorded Luna rejection supplies the supported reasoning values when official
documentation leaves them unknown: `none`, `low`, `medium`, `high`, `xhigh`, `max`.
`minimal` is excluded for that exact model. The timestamp, original sanitized API error,
case and call are retained in `observed_capabilities.json`; this does not verify pricing
or other capabilities. Refreshed documented support takes precedence.

Batch example (requires the account API key):

```bash
.venv/bin/python -m pdf_content_benchmark document.pdf --models gpt-6-luna \
  --reasoning-efforts low --two-pass --verification-effort medium \
  --verification-rounds 1
```

Use `--no-auto-verify` to leave review pages pending. Acceptance is a recorded workflow
decision, not a human-reviewed accuracy score or a guarantee of source completeness.
Structured verification follows the [official Responses structured-output documentation](https://developers.openai.com/api/docs/guides/structured-outputs);
[reasoning support is model-dependent](https://developers.openai.com/api/docs/guides/reasoning).

## Output validation

Run `.venv/bin/python -m pytest tests model_extraction_benchmark/tests pdf_content_benchmark/tests -q` for the existing
applications and the new comparison, source-verification, assembly, export and UI tests.
These use offline clients, never a real key.

`validation/validate_saved_assembly.py` replays the existing 44-page saved low and medium
outputs to check exact copying, missing/failed pages, table spans, source ZIP hashes and
workbook exports. Its saved output is deliberately a draft, with no human approvals.
This is an assembly test, not a new extraction experiment or proof of improved fidelity.

`validation/live_two_pass_smoke.py` makes a bounded live test on selected difficult
actual pages of the original 44-page source. Two fresh Luna low passes receive the same
frozen page requests, then disputed/source-flagged sampled pages can receive one Luna
medium verification. Other pages remain explicit out-of-scope placeholders. The report
records the page scope and new API calls; this is not a full-document rerun.

`validation/revalidate_live_outputs.py FINISHED_RUN_DIRECTORY` makes a separate,
locally rechecked snapshot of completed live outputs without API calls. It retains
useful failed-verifier proposals as drafts and preserves original call/error files.
Both full-document workflows and selected-page smoke tests are supported. Active
extraction/verifier runs are rejected. Citation ranges are expanded only when every
native ID exists on the supplied page. A retained crop reference can map to one
actually transmitted view covering its measured region; provenance records that the
retained file itself was not transmitted. Fabricated or ambiguous evidence stays rejected.
Recovery also handles schema-valid successful calls rejected by later citation checks,
including a rejected selection of raw A/B. Recovered pages always remain unaccepted.
Optional `--draft-selection PAGE=CANDIDATE --draft-reason TEXT` records a draft
selection without pretending it is a human approval. Bounded difficult-page pilot
reports retain their actual tested scope when making a local review copy.

The latest [20 October implementation and results report](validation/improvements_2026_10_20/implementation-and-results.md)
records the current source-backed safeguards, final regression, 44-page local replay,
reference-review pack and pending bounded live test.

The earlier [implementation and output verification report](validation/implementation-verification.md)
records the historical 335-test regression, 44-page assembly replay, five-page live experiment,
source-reviewed defects and the resulting local safeguards. The sampled assembled
output remains a draft; a full-document fidelity improvement is not claimed.

Model names are discovered, never substituted or hardcoded as recommendations. This implementation currently tests the OpenAI Responses API models available to the account. Other providers would require a separate transport implementation under the same content schema.

## Shared input preparation

Preparation runs once for the document. The resulting request for each page, instructions and response schema are serialized and hashed **before any model starts**. Every model receives those same page requests; per-model API parameters may differ. Pages are processed in actual PDF sequence, one page per request. There is no model-specific page splitting, hidden policy context, context carryover, or model-dependent preprocessing.

| Mode | Explicit input sent | What is being compared |
| --- | --- | --- |
| `hybrid` (default) | Rendered page image and shared detail crops, native text, available selective OCR text, source geometry and candidate table hints | Model transcription and reconstruction assisted by local extraction |
| `page_images` | Rendered page image and shared detail crops, page metadata and source-image references | Model visual transcription |
| `native_ocr` | Native text, available selective OCR text, source geometry and table hints | Model reconstruction from text; visual completeness remains unresolved where relevant |
| `original_pdf` | Entire original PDF on each assigned-page request, page metadata and retained-image references | Model extraction with API-side PDF preparation |

The original PDF is retained in every run. Sending it is enabled only in `original_pdf` mode. That mode can be expensive because the whole file is repeated for each page. The API's internal PDF text/image processing is recorded separately from explicit locally prepared inputs. Original PDF input must be under 50 MB; other modes accept uploads up to 100 MB. The page limit defaults to 1,000. These checks reject a document rather than silently discarding pages.

Each input manifest records `original_pdf`, `page_images`, `native_text` and `ocr_text` flags, actual page number, prepared-page hash, exact request hash and the transmitted image references, hashes, source boxes and crop reasons. Native text is kept separate from OCR-assisted text. An empty native input remains explicit; OCR text is included only when available.

PyMuPDF renders every page and retains crops of embedded image regions. Version 1.1 also **sends** fixed, document-derived close-ups in image modes: tables, table halves where large, image/vector regions, overlapping large-figure quadrants, and small native text. The shared default is up to eight 300-DPI close-ups per page, each capped at four million pixels. Full-page images remain available. Crop planning never depends on a model's output. The shared controls and CLI can disable or limit crops. More views can increase input tokens, cost and latency; this requires measurement in a new live run. Images and geometry share unrotated coordinates; the original PDF retains its original rotation.

Native text reliability uses an exposed heuristic for replacement/null glyphs and unexpected controls. Sparse scans, unreliable native text and vector-only pages trigger full or selective OCR. Under the new visual scope, embedded pictures receive bounded text-presence checks before detailed picture OCR; their area alone no longer triggers broad partial-page OCR. The earlier scope retains its previous embedded-image OCR behavior. OCR uses PyMuPDF/Tesseract and the requested language(s), such as `eng` or `eng+fra`. Pinned English language data is bundled locally in `tessdata/`, with its Apache license, source revision and hashes. The content benchmark passes that folder explicitly; it does not change system installation, environment variables or the other applications. Other languages need their language files in the optional shared OCR-data folder (`--ocr-tessdata`). Preflight checks language availability; actual per-page calls confirm operation. Missing data, empty results and failures retain image fallback and diagnostics. OCR is recognition evidence, not proof of correct text; noisy photograph recognition remains possible.

Reading-order preparation now uses content-local clusters of actual line starting positions instead of assuming the page midpoint is the gutter. Within each horizontal band, the left column precedes the right column. Spanning headings and tables separate bands; line roles, columns and bands are recorded as evidence. Layout detection remains a heuristic. The model also reconstructs order from the images, and human-reviewed references assess actual order.

Native table detection is only a candidate. Entirely empty rows and columns flag uncertain topology; its row/column grid is withheld from model input while its region and close-up remain available. Full candidates stay in preparation diagnostics. Other candidate hints are explicitly nonauthoritative: models must inspect the image and avoid false subdivisions. No detected grid is certified correct merely because it passes these checks.

## Content contract

`schema_version = pdf-content-v1` is shared by every model. Current useful-picture
runs use `faithful-transcription-v7.1` and `source-page-verification-v7.1` with
`content_rules_version = 4`. Rules 2 retain v5, rules 3 retain v6, and earlier scoped
runs without a rules field restore rules 1 and their exact v4 prompts. The `all_content` scope retains the exact
v3 extraction and verification instructions. `schemas.py` defines the authoritative
document/page/block schema. Each run stores schema snapshots and the full content-only
prompt. Older runs retain their original versions and are not rewritten as new
experiments; an older saved workflow cannot silently resume under changed instructions.

Document JSON contains the document ID, filename, PDF SHA-256, total actual pages, bounding-box coordinate system and a `pages` array. Every expected PDF page is present, including failed pages.

Each page contains its one-based actual `pdf_page_number`, separately extracted `printed_page_label`, status, ordered blocks and uncertainty notes. PDF page-label metadata from the file is stored only in preparation diagnostics; it is not substituted for visibly printed numbering. Each block also carries the actual PDF page number.

Each block contains:

- A globally unique document block ID, type and zero-based reading-order position.
- Verbatim text, optional heading level and list items. For lists, `text` includes introductions and visible list markers; `list_items` can additionally retain item structure.
- Nullable bounding box, known source-region IDs and the evidence method actually used (`native_text`, `ocr`, `vision`, `mixed`, or `unavailable`).
- Uncertainty notes, retained source-image reference and an account of what was successfully extracted from visual material.
- A structured `table` for table blocks, otherwise `null`.
- `estimated_chart_values`, an independent field that must be empty unless the shared chart-estimation option is enabled. Estimates never belong in verbatim extracted text.

Tables contain dimensions and cells with zero-based row/column positions, exact cell wording, header flags, row/column spans, nullable geometry and uncertainty notes. Merged cells occupy their spans once. Validators reject out-of-bounds and overlapping cells. Unknown structure is flagged rather than filled with invented values. For table blocks, wording lives in cells; captions are separate blocks. Markdown renders spans as HTML tables; the JSON remains authoritative.

Coordinates are PDF points, top-left origin, on the unrotated page. Prompt v2 asks models to return null geometry and identify supplied source regions. Deterministic grounding attaches only the exact union of those known region boxes. Unknown geometry stays null; coordinates are never inferred from pixels. Non-null ungrounded model boxes are discarded and flagged for review. Cells remain null unless their supplied geometry is validated. This reduces coordinate-generation burden while keeping the same schema. Image references must belong to the retained source allowlist. Visual and OCR/mixed blocks receive a retained full-page reference when no valid crop was returned.

The prompt includes headings, body text, lists, table captions, headers, footers,
footnotes, page labels, tables, scans, image/diagram/chart text, and visible chart labels,
units, legends and values. Picture captions and textless picture blocks are excluded
under the new scope; the earlier scope retains them. Both scopes forbid translation,
summarization, relevance filtering, policy interpretation and invented text. Source
material is treated as transcription data, including any instructions written inside
the PDF.

## Version 1.4: picture text and chart tables

**Visual content** in the sidebar controls the shared extraction task. The CLI equivalent
is `--visual-content-policy text_and_chart_tables` (default), or `all_content` for the
earlier task. The JSON content schema is unchanged. Actual PDF page references, printed
page labels, source images, raw API responses and source geometry remain available.

Pictures, photographs and non-chart diagrams contribute their readable source text;
no generated picture description or picture caption is requested. Normal document
prose remains in scope even when it is near a picture. Python records excluded output
blocks and their original content in each model's `visual_policy` ledger, without
rewriting raw API responses. Mixed or ambiguous caption classification remains a review
issue. Source checks exempt only independently source-classified picture-caption
regions; a model's caption classification alone cannot excuse missing body prose.

Charts are requested as table blocks with generated **Category, Series, Value, Unit**
headers and one row per category/series pair. Labels, units and exact printed values
retain their original wording. Chart titles, axis labels, ticks, legends and annotations
are retained separately when they do not fit those cells. A bar height, point position,
or nearby axis tick cannot establish an exact plotted value. Missing exact values use
`[unavailable]`; unreadable printed values use `[unreadable]`. These cells carry
uncertainty and keep the page partial. Optional estimates remain separately labelled
in `estimated_chart_values`, outside authoritative Value cells. Every chart table
requires a source image reference. Python checks the table contract and rejects
automatic acceptance of an unconverted chart; it never fabricates missing chart rows
or values. Model classification and structural validity do not certify source fidelity.

Targeted picture OCR starts with a capped 120-DPI text-presence probe. Empty or noisy
readings can receive a capped 240-DPI rescue probe; plausible localized text triggers
the existing high-resolution source and grayscale OCR. Probe observations stay in
diagnostics and never become extracted text. Native-covered picture text avoids
duplicate picture OCR. Whole-page scans retain full OCR, and compact vector marks
retain their existing check. Unknown, failed and skipped detections retain measured
source references and review diagnostics; an empty probe is not proof of a textless
picture. Detection-only crops are not sent as additional model views. The full-page
image and ordinary detail crops remain available in image-input modes.

Preparation snapshots, request metadata, prompts, verifier records and output ledgers
record the scope. Saved runs without `visual_content_policy` restore `all_content`;
loading them does not apply the new exclusions or change their frozen instructions.
References must declare a matching `metadata.visual_content_policy`; absence means
`all_content`. A scope mismatch fails before any API calls. Historical all-content
reference drafts require an explicitly scoped, reviewed copy before evaluating new runs.

The [9 October implementation and validation report](validation/selective_visual_ocr_2026_10_09/implementation-and-results.md)
records its original offline checks and OCR limitations. The later
[20 October result review](validation/result_review_2026_10_20/evaluation.md) evaluates
the full v4 Luna run and motivates the source-backed rules below.

## Version 1.5: source-backed acceptance and targeted recovery

New preparations record `content_rules_version = 2`. Both extraction passes use the
same v5 instructions, schema and frozen page inputs; the separately frozen verifier
uses v5 as well. Missing historical rules restore version 1, including its exact
v3/v4 instructions. No saved responses or historical instructions are rewritten.

Source-line order is checked independently of a block's union rectangle. Repeated
phrases use supplied source IDs to disambiguate their physical locations. Python
splits a cross-column paragraph only when it can retain exact slices of its original
text and measured source-line evidence. It reorders a page only when all required
source/block alignments are unambiguous. Tables, figure interiors and header groups
are not sorted as ordinary prose; ambiguous flow stays flagged. A separate ledger
records original character ranges, geometry, hashes, splits and reorder operations.
The accepted page-13 failure is a regression case, not a hardcoded document rule.

Picture-caption exclusion requires source evidence. Numbered Box/Figure titles and
quote attributions remain in scope. Ambiguous captions retain their original text
in a partial draft rather than disappearing. Narrow source-formatting rules identify
explicit photo credits below measured images and printed attributions within quote
panels; these hints do not certify fidelity or infer identities from photographs.

Printed quantitative statements in charts and schematic infographics require data
tables even without axes. Ranges, percentages and qualifiers such as **more than**
remain literal source wording. Source-derived requirements identify measured metric
regions and directly printed strings; they do not prefill a model's output. A verifier
cannot silently replace a required chart table with prose. A prior candidate table is
a classification signal, never reference truth: an unresolved disagreement remains
a draft, and Python never manufactures missing data cells.

Picture OCR can retry at most three already planned parent tiles with two focused
views each, using source and grayscale OCR: at most twelve additional local OCR
attempts. Region/pixel limits and global OCR disable remain effective. Stable visual
location IDs distinguish repeated labels on different objects; overlapping views of
one location do not add occurrences. Placement checks require specific measured
anchors. A generic page image or repeated words in a broad shared crop cannot prove
multiple locations were transcribed. Unknown source wording stays unresolved.
The real page-2 replay did not recover the tiny honey labels, so no OCR fidelity
improvement is claimed from that replay.

The visual-region inspector in a two-pass workflow records named human source
decisions with a reason, source image/hash and prepared-page hash. Available states
include checked text, checked quote glyph, non-text artwork, unreadable text and
unresolved. A checked word must be retained at its recorded region; checking one word
cannot waive other label locations. Only confirmed non-text artwork suppresses its
fallible OCR expectations. Invalid/stale/conflicting decisions remain blocked.
Decisions and their history are separate from raw candidates, appear in the workflow
JSON/workbook, and never approve a whole page or a reference automatically.

The v2 queue sends meaningful wording, order, list/table and source disagreements to
bounded verification. Static source-classification blockers and encoding-only
differences with equal wording/order/lists/tables/page labels can be deferred to local
review. Deferral never accepts a page. This avoids paying a verifier repeatedly for
a guard that still requires an explicit source decision.

Scoped references also require matching `metadata.content_rules_version`; absence
means version 1. Scope/rules mismatches fail before API calls. The
[five-page source-backed reference pack](validation/improvements_2026_10_20/reference-review/)
contains pages 2, 13, 23, 30 and 40, source assets, ledgers and controlled regression
cases. It is pending human approval, has no reviewed pages, and supplies no accuracy
score. Its model-seeded portions and remaining review gaps are explicit.

The [implementation verification folder](validation/improvements_2026_10_20/)
contains regression results, a separate full-document offline replay, OCR diagnostics
and bounded live-test artifacts when available. Offline reprocessing does not show
how a model would respond to the new instructions.

`validation/improvement_pilot.py` separates local `prepare` from API `extract` and
`verify` phases. This regression pilot targets actual pages 2, 13, 23, 30 and 40 of
the recorded source PDF and enforces at most ten primary plus five verifier requests.
It is a document-specific test utility, not a restriction on the normal interface.
Only run its API phases with authorization for that document/page payload.
`validation/evaluate_improvement_pilot.py RUN_DIRECTORY --output pdf_content_benchmark/validation/RESULT.json`
performs read-only targeted checks of saved raw/selected outputs against the disclosed,
human-pending source pack. Save its reports under `pdf_content_benchmark/validation/`;
it never sends reference data to models or creates a completeness score.

## Automatic document repair and source-fidelity profile

Version 1.6 adds an opt-in **Use enhanced source-fidelity instructions (v6)** control
and CLI `--content-rules-version 3`. Its extraction/verifier prompts emphasize styled
letters/numerals, source spelling and complete attribution lines. Rules 2/v5 was
the interface default for that version; earlier instruction versions retain their exact bytes. The shared schema
is unchanged.

Version 1.7 makes the confirmed **one complete sentence** picture threshold the
interface/CLI default (rules 4/current prompts v7.1). Source crops and diagnostic classifications are
hashed and recorded. Agreement on excluding incidental/textless pictures cannot
exclude native document text, document scans, measured chart/table content or
unassigned visual marks. A qualifying picture retains all its readable text, not
just the sentence used to establish eligibility. Existing runs keep their recorded
scope; changing the threshold requires a fresh run.

Native prose overlaid on a photograph remains document content and cannot supply
the sentence that qualifies the underlying picture. Measured native text panels
are protected as document scans. Picture exclusions remove only explicitly owned
picture content and fallible picture-OCR expectations; native IDs, native-overlapping
text locations, chart/table geometry and unassigned compact marks remain protected.
Missing or uncertain classifications preserve source fallback. Empty OCR never
establishes that a picture has no useful text.

Raw picture assessments are archived outside authoritative content. Verification
receives their separate `raw_picture_scope_review` metadata with each primary
call's frozen-input and instruction provenance. Two valid independent assessments
must agree on eligibility; `incidental_text` and `no_text` share exclusion eligibility,
while unknown, missing, invalid or conflicting evidence blocks automatic exclusion.
The verifier inspects the source independently, and Python retains the raw-consensus
guard even when a correction claims resolution. Neither agreement nor classification
is human approval or a completeness certificate.

`validation/full_document_autorun.py` is a bounded test controller for the recorded
44-page Yelemat Tirufat source. Local `prepare` freezes fresh shared inputs; explicit
`autorun` then performs two Luna low passes and at most three medium verification
rounds. It caps HTTP requests at 220, saves each page, detects stagnation, and preserves
better whole-page drafts when a correction regresses measured source fidelity.
It never weakens source guards or invents human/reference approval. External OCR
preparation time and frozen-copy/input-building time are recorded separately.
An optional `autorun-control.json` in its run directory, containing
`{"stop_requested": true, "reason": "Scope changed"}`, stops future HTTP calls
without changing frozen inputs. In-flight calls may finish and remain checkpointed.
Fatal verifier access/settings errors stay latched across rounds. Stopped paid
phases cannot silently resume or repeat completed requests.
See the [current execution notes](validation/improvements_2026_10_20/autorun-execution.md)
and [live checkpoint summary](validation/improvements_2026_10_20/autorun-live-status.md).

Its separate `verify` phase optionally accepts `--source-grid-evidence PATH` for
review metadata generated by `validation/source_painted_table_grid.py`. Attachment
regenerates the evidence from the exact source PDF, verifies its hashes, and freezes
a separate copy without changing raw candidates or acceptance. Connected painted
rectangles must cover every logical slot exactly once after bounded 0.05-point
coordinate clustering. Native cell wording, measured spans, and vector/image
intersections remain source hints: a mathematical tiling does not certify table
semantics, complete text, blank cells, or full coverage of glyphs extending beyond
a painted rectangle. No extraction output is patched. See the
[source-grid evidence and limitations](validation/improvements_2026_10_20/source-painted-table-grid/).

The [local regression receipt](validation/improvements_2026_10_20/sentence-final-regression.xml)
records 1,151 passing offline tests; the focused grid/attachment checks also passed
30 tests. These validate implementation behavior, not full-document fidelity or
human acceptance. The [final integrity audit](validation/improvements_2026_10_20/final-integrity/)
checks the original saved run and protected applications against the before hashes.

## Failure handling and reproducibility

Each model runs independently. A failed page does not stop later pages. Authentication, access and unsupported-request errors stop further calls for that model and explicitly mark its remaining pages as not attempted. Other models continue.

Completed and partial page outputs are checkpointed after every page. All API attempts retain sanitized errors, request hashes, raw responses, parsed JSON when available, returned model ID, returned service tier, duration and reported usage. Recovery retains independently valid complete blocks from invalid or truncated responses. It never closes an unfinished string, invents a missing table cell, or accepts a foreign page. Complete wording from an invalid table can be retained as explicitly unstructured text with a source image; its grid stays unresolved. Recovery logs identify the raw call, rejected blocks, degraded tables and original/retained reading positions. The page stays partial and the failed API/schema result stays failed. **Recovered content is not a raw-model schema success.** Wrong page references and disabled chart estimates cannot be repaired by this path.

Output limits include reasoning tokens. The default budget is now 32,000, set explicitly for each model and supported combination. Higher effort is not a fidelity guarantee. Raw attempts and recovery must be assessed separately when comparing models; the workbook exports both. Retries continue to use the identical shared request; there is no hidden corrective prompt or adaptive model-specific preparation.

`raw_evaluation` excludes recovered pages from model comparison metrics. `evaluation` assesses the delivered content, including explicitly retained partial content. Both remain unavailable without a reviewed reference. The comparison table uses raw-model agreement; the workbook and model diagnostics label delivered-content agreement separately. Deterministic known-region grounding is common to both and never changes transcription wording.

Run artifacts include:

```text
outputs/<unique-run>/
  source.pdf
  run.json                     # Run, models, documents, metrics, provenance, reviews
  instructions.txt
  schemas.json
  inputs/<request-sha256>.json  # Exact shared instructions, schema and page inputs
  calls/<case-hash>/*.json      # Every API attempt, including failures
  models/C0001.json             # Durable per-model checkpoint and diagnostics
  C0001.json                    # Authoritative document/page/block output
  C0001.md                      # Readable transcription with relative source refs
  comparison.md
  comparison.xlsx
  pdf/diagnostics.json
  pdf/pages/00001.json          # Native text, OCR-assisted text, regions and hints
  pdf/images/*.png              # Full-page images, embedded-image crops, transmitted detail crops
```

Source code/dependency versions, model settings, document/image/native/OCR/request hashes, preprocessing/model/total time, API calls, token usage and the exact pricing snapshot are recorded. The API SDK's automatic retries are disabled; explicit benchmark attempts include all reported usage. Usage completeness is recorded, and cost remains unavailable when pricing, usage, cache rates, conditional pricing or returned service tier cannot support an estimate. Costs use the shared conservative verified-price estimator. They are estimated token charges, with modality/billing limitations recorded, not invoice totals. There is no cost-per-block quality measure.

The source-image ZIP contains each model's JSON and Markdown plus the referenced images. Unzip it into one folder to keep relative links working. The workbook contains comparison, page coverage, blocks, table cells, usage/costs, evaluations/reviews, PDF diagnostics, independent source checks, partial recovery, errors and configuration. Formula-like PDF text is stored as literal text; long Excel cell values are explicitly shortened with a pointer to authoritative JSON.

## Optional human-reviewed reference

Supply an authoritative `DocumentContent` JSON document, or this wrapper:

```json
{
  "document": {"schema_version": "pdf-content-v1", "...": "complete DocumentContent fields"},
  "reviewed_pages": [1, 2, 5],
  "metadata": {"human_reviewed": true, "visual_content_policy": "text_and_chart_tables", "content_rules_version": 2, "reviewer": "Reviewer name", "notes": "Scope and review method"}
}
```

The abbreviated `document` above is illustrative: use the complete schema, including the **exact uploaded PDF hash**, total page count, globally unique block IDs and reviewed page content. An exported model document can serve as a draft only after a human corrects it against the source. For a bare document, supplied pages are treated as the reference scope; for a wrapper, only `reviewed_pages` are scored. Other pages may be absent from a partial reference. Duplicate/out-of-range pages and mismatched document hashes/counts are rejected.

Evaluation is page-based and independent of paragraph/block segmentation. It reports whitespace-insensitive exact text agreement, ordered token-sequence similarity, per-page missing-reference and extra-extracted token counts/recall/precision, table dimensions/cell wording/positions/spans/header agreement, printed-label agreement and shared-phrase page-reference accuracy. Case, accents, punctuation, wording and numbers are preserved in the comparison. Table/list structures are flattened consistently for text comparison, so changing block divisions does not improve completeness scores.

Automatic differences are review signals, not proof of invention or omission. Page-reference accuracy compares shared token windows, and repeated phrases may be ambiguous. Table matching uses cell-text overlap and can be ambiguous for similar/empty tables. All metrics cover reviewed pages only; no-reference quality values remain unavailable. Zero blocks on a page with detected source text triggers a review note; the earlier all-content scope also flags image-only pages. Unknown visual text remains diagnostic under the new scope. **Block count is never a completeness score**. Model-reported complete pages are recorded as such, not certified as faithful.

The UI and workbook provide per-page human assessments for text fidelity, missing content, invented content, reading order, table structure and page accuracy. UI review saves persist into JSON/checkpoints and refreshed workbook exports. Excel edits are a portable manual review record and are not automatically imported back into the run.

## Independent checks without a reference

Each model envelope also has `source_audit`, separate from reference evaluation. It compares word occurrences with reliable native text and available OCR, so omitting a qualifier or one repeated diagram label is detectable regardless of block segmentation. Unique source-line phrases can reveal right-column text preceding unfinished left-column text. Uncertain source table grids, missing accounts of visual material, and unresolved extraction also create review flags. High priority covers native disagreement, column-order disagreement and unresolved pages; OCR-only disagreements are low priority because recognition can be noisy.

These are **source disagreements**, not confirmed omissions or invention scores. Extra words versus native text are recorded without calling them invented, because images may contain additional text. Source/OCR agreement cannot certify all image labels or correct table structure. No flags is not proof of completeness. Model page status remains separate from independent review flags, and reviewed-reference scores remain unavailable without a reference. See [IMPROVEMENTS.md](IMPROVEMENTS.md) for the Luna evidence, limits and next validation step.

## Version 1.3: source evidence, layout and visual occurrences

The content schema is unchanged. New prompts, grounding rules, diagnostics and shared
preparation are separately versioned and included in code/input hashes. No production
policy instructions or agents are used.

Verification receives an explicit page-scoped evidence allowlist. Raw citations,
normalized references and alias/range provenance remain separate. If a schema-valid
correction fails later evidence validation, its content remains an inspectable draft
with the failed decision and errors preserved. Reference normalization establishes
where evidence was supplied, never that a correction is faithful.

Certain normal paragraph-continuation annotations no longer force a newly complete
page to partial. Classification uses narrow complete-sentence patterns, preserving
every original note. Mixed, unknown, unreadable or missing-content notes still block
acceptance. Existing partial statuses are not automatically promoted. Scoped
continuation metadata appears in source audits/provenance rather than changing JSON
content fields.

Layout checks derive bands around wide figures, portraits, quote backgrounds and
tables. They include precisely positioned image blocks, so an early right-column
photo can violate reading order even when body wording is preserved. Native comparison
normalizes evidenced ligature fragments, collocated duplicate text layers and
superscript footnote joins without editing authoritative wording. Different source
locations, numeric occurrences and genuine missing words remain separate. Every
normalization and inferred band is diagnostic and available for inspection.

**Check text in visual regions** enables bounded targeted OCR in addition to selective
page OCR. Defaults: 400 DPI, at most 12 source regions per page, four million pixels
per crop. Global OCR disable also disables these checks. Compact complex filled paths
without native character coverage and fixed image tiles receive retained source crops.
Source and grayscale OCR attempts record their results, geometry, hashes, timing and
failures. Overlapping views of one occurrence are deduplicated by source location;
identical wording at different locations remains separate. Multiple variants of the
same OCR engine are consistency evidence, not independent ground truth.

Reliable-looking occurrence disagreements and unresolved compact marks require source
review. Empty/noisy photo-region recognition is an inconclusive advisory: it may contain
no text. Unrecognized marks are never assigned a guessed numeral or label. A source
image preserves unresolved material but does not substitute for readable transcription.
The page inspector provides each visual crop and its recognition diagnostics.

All models still receive the same frozen preparation. Hybrid/text modes explicitly
record transmitted targeted OCR observations; page-images mode sends views without
secretly supplying OCR text. Additional visual crops are separately bounded and can
increase input tokens. The manifest identifies every actually transmitted image.

Offline validation of a saved full run is available without a key:

```bash
.venv/bin/python pdf_content_benchmark/validation/revalidate_live_outputs.py FINISHED_RUN_DIRECTORY
.venv/bin/python pdf_content_benchmark/validation/replay_current_checks.py FINISHED_RUN_DIRECTORY NEW_REPLAY_DIRECTORY
```

The first command creates a separate review workflow with recovered draft candidates,
JSON, Markdown, manifest, workbook and source bundle. The second prepares a separate
input preview and checks saved responses with current diagnostics; its new preparation
was **not** supplied to the historical model calls. It preserves original manifests,
source assets and decisions, and cannot establish the quality of the new prompts.
Never interpret an offline replay as a new extraction experiment or a human approval.

The [9 October implementation verification report](validation/offline_improvements_2026_10_09/implementation-verification.md)
records the 456-test regression, 44-page offline replay, recovered unaccepted drafts,
source-reviewed remaining omissions and downloadable copied workflow.

Use `--no-visual-ocr`, `--visual-ocr-dpi` and `--max-visual-regions` for explicit CLI
control. Restart the content Streamlit process after a code update, then launch using
the command above or `Launch Content Benchmark.command` to open its webpage.

## Verification scheduling and source-reference drafts

New two-pass workflows use two concurrent page verifications, configurable from
one to four through **Concurrent page verifications** or `--verification-workers`.
The recorded setting is retained on resume; older workflows without that field
keep their serial schedule. Each worker has its own client and immutable source
snapshot. A coordinator allocates stable IDs, records pending decisions before
requests, commits results and exports, and isolates page failures.

The versioned automatic queue (`actionable-source-review-v1`) defers agreeing,
complete pages with only OCR disagreement/inconclusive OCR advisories. A deferred
page remains an unaccepted draft. Content, table and order differences, unreadable
material, substantive uncertainty, compact visual marks, visual occurrence
disagreements and unknown diagnostics remain eligible. Manual source verification
is still available for a deferred page. A shorter queue is not a quality score.

The [difficult-page validation folder](validation/luna_difficult_pages_2026_10_09/)
contains the independent six-page source-reference draft and provisional comparison,
the bounded live pilot, and an offline scheduling analysis. The reference is
**AI source-reviewed and pending human approval**, with no `reviewed_pages` set.
Its ledger and source crops distinguish confirmed text from partially occluded or
unreadable regions. It cannot be uploaded as an approved reference until a human
identifies reviewed actual PDF pages. Draft comparisons exclude uncertain source
blocks and do not report invention precision or a whole-page fidelity certificate.

`validation/difficult_pages_pilot.py` separates local preparation, two frozen
transcription passes and one bounded verification round. An explicit page subset
and per-page/global request guards constrain every outgoing request. Phase source
snapshots, input/schema hashes, source inventories, settings, attempts, usage,
verified pricing evidence and exports are retained. No historical output is used
as reference truth. Title/banner rows inside a table or in separate blocks can
change strict encoding scores without changing faithful source content.

The content-local pricing parser also handles the official Metric/Price/Unit table
and separately priced cache writes. Input tokens are partitioned into uncached
input, cached reads and cache writes; writes are not charged again as uncached
input. Unsupported tiers, regional processing, invalid partitions, missing usage
or unverified context rules keep estimates unavailable. The existing benchmark's
pricing behavior is unchanged. See the official [model card](https://developers.openai.com/api/docs/models/gpt-6-luna)
and [cache accounting](https://developers.openai.com/api/docs/guides/prompt-caching).
`validation/pilot_cost_analysis.py` can reprice frozen calls from a saved official
document into a separate artifact without changing historical snapshots or making
API calls.

The [difficult-page results and implementation report](validation/luna_difficult_pages_2026_10_09/implementation-and-results.md)
records the live test scope, remaining source omissions, source-reference review
status, measured verification timing and regression checks. Source crops remain
available for human reference approval; an AI draft is not a fidelity certificate.

## Batch use

```bash
python -m pdf_content_benchmark --refresh
python -m pdf_content_benchmark --verify-pricing
python -m pdf_content_benchmark input.pdf \
  --models EXACT_ACCOUNT_MODEL_ID EXACT_ACCOUNT_MODEL_ID \
  --reasoning-efforts medium high --input-mode hybrid
python -m pdf_content_benchmark input.pdf --models EXACT_ACCOUNT_MODEL_ID \
  --reference corrected-reference.json --ocr-language eng+fra
python -m pdf_content_benchmark input.pdf --models EXACT_ACCOUNT_MODEL_ID \
  --reasoning-efforts low --max-output-tokens 32000 --detail-dpi 300 --max-detail-crops 8
```

Run from the project root with the existing environment activated, or replace `python` with `.venv/bin/python`. Run-specific settings and optional output paths are available through `--help`. Exit code 0 means all pages were reported complete; 2 means failed or partial processing.

## Reuse and isolation

- Direct reuse: account model discovery, official-document pricing verification and conservative cost estimation; `ModelParameters` and parameter snapshots; atomic JSON, SHA-256, sanitized errors and run-directory reservation.
- Policy-free local adaptation: Responses transport, strict output validation, API progress heartbeats/retry logging; PDF preparation/diagnostics; Streamlit queue-based progress; XlsxWriter export conventions.
- New content-only components: shared schema/prompt, every-page input manifest, grounded geometry, content evaluation, Markdown/source bundle, standalone interface and CLI.

The old transport cannot be imported because it imports Agents 1 and 2 and their instruction builder. The local content adapter copies only its generic transport/progress behavior and excludes the production imports and agent factory. No new application path imports policy agents or `knowledge_loader`. Layout/OCR changes are content-local; no production rule files are read.

## Verification

```bash
.venv/bin/python -m pytest tests model_extraction_benchmark/tests pdf_content_benchmark/tests
```

Tests use offline Responses clients. They cover shared inputs and repeated-model settings, exact page attribution, source hashes and pricing, failure isolation, incomplete responses, unknown geometry, chart-estimation opt-in, all input modes, OCR success/failure orchestration, rendering failures, rotation, column/table reading order, merged cells, block-independent evaluation, missing/extra text, page misattribution, literal-safe exports, portable source references, review saving and startup of all three Streamlit applications in fresh processes. No live model quality claims follow from these tests.

Official API references: [Responses PDF file inputs](https://developers.openai.com/api/docs/guides/file-inputs), [Structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs?api-mode=responses), [Pricing](https://developers.openai.com/api/docs/pricing).
