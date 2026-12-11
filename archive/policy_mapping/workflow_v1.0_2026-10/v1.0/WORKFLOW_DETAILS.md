# Controlled FAO Global Roadmap workflow

This separate application runs **from PDF upload through content extraction and FAO Global Roadmap mapping**. It reuses the existing PDF content engine, then runs the project's five policy agents through saved, inspectable checkpoints. Saved content extractions can also enter directly. The standalone PDF app remains content-only and retains its existing behavior.

## Open the application

From the project folder:

```sh
.venv/bin/python -m policy_mapping_workflow.launch
```

The command automatically opens **http://localhost:8504/**. Running the same command again opens the existing healthy instance. You can also double-click `Launch Policy Workflow.command` in this folder.

The original applications retain their own ports: production mapping on 8501, model benchmark on 8502, and PDF content extraction on 8503.

### Local PDF backend (Qwen + RapidOCR)

In upload mode, **PDF extraction engine → Local Qwen + RapidOCR** uses the isolated [local extractor](../local_pdf_extraction/README.md). Install its optional dependencies into the Python environment running this workflow (`python -m pip install -r local_pdf_extraction/requirements.txt`) and keep your local llama.cpp server running. No Qwen downloads or cloud fallback occur during extraction. Local PDF processing needs no OpenAI/Claude key; later policy stages still use their separately selected API models and cost authorization.

The laptop profile queues documents through **one inference slot** and prepares **1–2 pages locally**. The cloud backend retains its 100-page/200-document settings. Measured table cells/native text bypass Qwen, while OCR coordinates and source images survive into the standard handoff. Model-generated source-ID structure cannot replace wording or numbers. See the local README for chart limitations and Windows testing commands.

New workflows automatically freeze the latest bundled **2.7** policy rules. There is no rule-version selector; historical workflows retain their saved rules. Progress now includes all eight stages with separate per-document page blocks. Request success alone does not turn a page green before its stage checkpoint is saved.

Matching and Agent 5 mapping validation now schedule independent candidate batches through the same bounded page scheduler. Each task uses a separate agent instance; batch contents, prompts, schemas, ordered decisions, split retries and mandatory gates remain unchanged. Production agents retain their original behavior outside this controlled workflow. Controlled shortlist expansions and conflict arbitration still follow their existing rules.

Controlled audit logs now store large sanitized JSON payloads once in `audit-payloads/`, with canonical hashes and references in the readable journal. Full payloads remain available; candidate-state continuity survives reopening. Historical journal verification streams records rather than loading the entire journal into memory. Policy requests in new configurations have a recorded 300-second timeout ceiling (the lower of the model timeout and ceiling); this does not alter model prompts or reasoning settings. These changes passed offline regression checks; the final logging changes were not verified by another full live run.

The Nutrition live test on 30 October 2026 was stopped at the user's request after three complete omission rounds continued finding candidates. Its `partial-delivery/` folder contains 30 adjudicated action rows and 17 target rows, with the original failed closure and full historical records preserved. This is a partial delivery, not a claim of exhaustive policy recall.

An analytical continuation can reuse completed evidence verification even when mapping was interrupted. Completed screening retains its original image setting; focused unresolved-page retries still add required images. Source images imported after PDF upload are verified against the saved import checkpoint hashes, while table/derived images retain their existing pixel and render proofs. A changed image is rejected; recovery never treats an unverified asset as valid merely because its filename matches.

The full omission ledger retains every candidate ID, page reference, atomic measure, wording, evidence quote and source detail, with compact matching/validation outcomes and error codes. Each page request uses a complete global candidate index, all full records from assigned/context pages, and 24 related records selected deterministically by source-word overlap with document-frequency weighting. Every global index entry retains exact wording, atomic measure, source facts, decision state and verbatim numeric quote fragments. Shared literal strings use dictionary references; quantities, periods and zero baselines remain recoverable exactly. Unselected full quotes remain in the saved complete ledger, and the input explicitly states that evidence scope. Primary page content is not truncated. Repeated full Roadmap assessments stay in the saved mapping.

Large validation contexts reduce concurrent requests using a conservative payload-size estimate and the configured output reserve, within the existing shared page limit. This is an in-flight context guard, not a provider-tokenizer measurement or guaranteed account TPM limit. Provider 429 responses establish a shared cooldown before new calls; header/body retry hints are honored. Every physical attempt and actual provider usage remain logged.

A continuation may reuse a completed omission review originally performed with the complete ledger and broader evidence. This is a distinct, logged source-review reuse mode, not an assertion of identical requests or a controlled benchmark comparison. The original provider response must reparse with complete page coverage; schema, profile, model settings, non-ledger request content, source pixels, pass number and every factual ledger entry must match. The new global index is independently regenerated and compared, and focused full entries must match the original ledger. Changed candidates, quantities, quotes, pixels, rules, pass number, incomplete responses or altered receipts reject reuse. Exact requests retain the existing stricter cache path. A new omission pass after candidate additions requires a fresh review.

Page startup and country-field edits do not open historical API receipts. The saved-workflow picker reads only stored manifest metadata and skips cloud-offloaded manifests until a workflow is explicitly opened. Upload/current-workflow controls render before saved history, and model catalogs load once per browser session (explicit refresh still updates them). Detailed costs and recovery checks remain available when opening a selected workflow. This prevents an archived receipt or cloud download from blocking the upload form on every rerun.

## Windows and VS Code

Install Python 3.12 or newer on Windows, with the Python launcher or **Add Python to PATH** enabled. Copy/open the complete project folder, including `requirements.txt`, the rulebooks, knowledge files and bundled OCR data. Python virtual environments must be created on that computer; the launcher creates `.venv-windows` separately from the Mac `.venv`.

From the project folder in VS Code's PowerShell terminal, run:

```powershell
& ".\policy_mapping_workflow\Launch Policy Workflow.cmd"
```

You can also double-click **Launch Policy Workflow.cmd** in File Explorer. First launch creates the Windows environment, installs `requirements.txt` (internet required), verifies that the workflow imports, and opens **http://localhost:8504/** automatically. Subsequent launches reuse that environment and the existing healthy app. Keep its terminal open while the app runs; Ctrl+C stops a server started there. The launcher does not start model processing or save API keys.

For a VS Code build task, open **Roadmap Workflow (Windows).code-workspace** from the project root, then press **Ctrl+Shift+B** or select **Terminal → Run Build Task → Launch Roadmap policy workflow (Windows)**. After setup, the interpreter is `.venv-windows\Scripts\python.exe`. No PowerShell activation script or execution-policy change is needed.

Optional setup and dependency refresh use the same launcher:

```powershell
& ".\policy_mapping_workflow\Launch Policy Workflow.cmd" --setup-only
& ".\policy_mapping_workflow\Launch Policy Workflow.cmd" --refresh-dependencies
```

Workflow locking uses `msvcrt` on Windows and `fcntl` on macOS/Linux. The Mac launcher and application ports are unchanged. The Windows bootstrap/lock paths have automated tests, but native Windows execution still needs a check on a Windows computer.

## Use the workflow

1. Choose **Upload PDFs** (default), and upload up to 200 PDFs. Each must be unlocked, at most 100 MB, and contain 1–1,000 pages. Duplicate PDFs are rejected. Alternatively choose **Use saved extraction** and select one saved version per original PDF.
2. Enter the required country beside the upload control and select the rules profile. Once a PDF is uploaded, **Create controlled workflow** is clickable; missing country or custom-model fields are explained before creation. Configure content extraction, content audit, the five policy agents, and the separate **Table reader**. Each role can use its own provider/model; OpenAI and Claude keys remain separate. Defaults: content extraction **Luna / low**, content audit **Luna / high**, policy body screening **Luna / low**, table reader **gpt-6-sol / high**, policy audit **Luna / high**.
3. Choose **Create controlled workflow**. This is local: it freezes uploads or saved content, source provenance, rules, Roadmap, code, settings and pricing. Creation performs no OCR or paid request.
4. Authorize API processing. Choose **Run all remaining stages** and confirm potential costs in the popup. This runs PDF extraction, content locking, policy extraction, evidence checks, matching, omission checks and export. The cost confirmation is recorded in the logbook.
5. To extract separately, select **Pause after stage → PDF content extraction and audit**, or use its individual stage button. Inspect/download JSON and Markdown, then resume the workflow. **Stop after current work** prevents new calls while preserving completed work.
6. Inspect intermediate JSON, source pages, candidate decisions, active API calls and the logbook. Download the analytical workbook and complete workflow delivery after export.

The sidebar's refresh buttons update model choices and prices. Document processing starts with **Run all remaining stages** or an individual stage button. Upload mode does not require or display the saved-extraction picker.

Uploaded PDFs stay in this workflow's folder. The unchanged efficient content engine produces `assembled.json`, Markdown, page diagnostics, handoff JSON, original page images, raw responses and its own exports inside `stages/pdf/attempt-N/artifacts/`. Content instructions contain no policy interpretation. Reliable native pages use Python; complex pages use one model pass with selective high-effort audits and native-text recovery. Picture text requires one complete sentence; charts retain explicitly visible values and source images. No chart values are estimated and no human review queue is introduced.

Preparation (default 10 processes), extraction (up to 100 requests), and audit (up to 100 requests) pools are shared across up to 200 documents. Separate document progress bars and actual-page blocks keep page numbering distinct. After interruption or failure, completed documents are reused and failed/partial documents retried. Explicitly rerunning a successfully completed PDF stage repeats extraction and invalidates downstream outputs. Usable partial content can continue with warnings; failed documents retain explicit failed-page inventories. If all PDFs fail, analytical stages are blocked and diagnostic export remains available.

Page capacity is divided across the actual document workers, not the configured maximum document count. A single PDF can use the full 100-page extraction/audit limit; a 44-page PDF has at most 44 eligible pages in either phase. These are concurrent individual page requests, subject to provider limits and audit schema checks. Effective limits are recorded as `PDF_EXECUTION_LIMITS` in the logbook. An already-running pool retains the limits assigned when that PDF stage started.

Extraction output is hash checked before import. The import checkpoint freezes JSON, original PDFs, assets and provenance before policy requests. Model request guards, stop control, usage accounting and optional spending threshold apply across content and policy calls, including Claude Messages and retries. Unknown charges remain unavailable. Saved-extraction workflows mark PDF processing as reused and do not call the content engine.

## Stages and controls

| Checkpoint | Work | Control |
|---|---|---|
| PDF content extraction and audit | Existing content-only engine prepares PDFs, extracts/audits content and assembles JSON with Python | Separate stage, extractor/auditor settings, cost popup; reused for saved inputs |
| Lock content | Python freezes the selected document versions | Local; no model request |
| Policy Actions | Agent 1 independently screens every actual PDF page | Separate stage and model settings |
| Policy Targets | Agent 2 independently screens every actual PDF page | Separate stage and model settings |
| Evidence gates | Python checks provenance/coverage; Agent 5 independently confirms image-derived table quotes, row relationships, quantities and periods | Separate stage; may call Agent 5 for table candidates |
| Roadmap matching and precision | Agents 3/4 compare full criteria; Agent 5 validates and challenges competing matches | Separate checkpoint; individual settings for all three agents |
| Omission closure | Agent 5 searches for missed candidates; zero-row documents receive an extra challenge | Separate checkpoint; recovered candidates traverse the normal agents again |
| Reconcile and export | Python checks page/candidate/row identities and validates exported files | Separate local stage |

Matching and precision validation deliberately share a checkpoint because the existing implementation expands shortlists and arbitrates disagreements between Agents 3/4 and Agent 5. Precision validation cannot be skipped by accepting a matching-only result. There is no mandatory human-review queue: unresolved documents and candidates remain explicit in partial deliveries.

One-click execution calls the same stage runner as individual buttons. A normal resume skips completed checkpoints. An explicit stage rerun creates another attempt and invalidates dependent checkpoints; it retains the old attempts. **Stages 3 and 4 run concurrently** when both are selected. An individual stage button or a pause after Actions retains that narrower scope. Evidence checking starts only after both branches finish. A per-run process lock prevents competing workers from writing the same workflow.

Policy screening, table-evidence audits, omission checks and zero-row challenges use a shared pool, with **100 page slots maximum**, counting each request's primary and context pages. `policy_page_workers` controls concurrent batches (default 100). Ordinary pages retain their existing batches of up to six primary pages; table pages remain individually isolated. Multiple batches run at the same time, with a separate agent instance for each task. The shared limit covers both Actions and Targets rather than allocating 100 pages to each branch. Responses are assembled in original batch/page order so completion timing does not change candidate numbering. Failed pages receive focused retries; successful sibling responses and checkpoints remain saved. Original prompts, selected reasoning settings, evidence gates and export rules are unchanged. Provider quotas and response latency still bound throughput; concurrency does not shorten an individual model request or allow dependent mapping checks to run before their inputs exist.

Production's default omission/zero-row execution remains serial. Two protected scheduling hooks preserve its original behavior; only this controlled workflow supplies the concurrent implementation. Settings are frozen at creation, so an already-running workflow needs a locally prepared continuation to use the updated scheduler.

Settings are frozen for the run. Create another workflow to change a source version, rule profile or model configuration. A partial extraction checkpoint can be resumed: completed pages and all typed drafts are retained, and requests cover only unresolved pages. Each initial screening gives unresolved pages at most one focused retry in that stage attempt. A wholly interrupted stage without a completed checkpoint may repeat earlier requests; their receipts remain inspectable. Completed stages are not repeated during normal resume.

**Stop** prevents the next request or stage from starting. Requests already sent may finish and incur charges. Closing the browser does not stop a running worker. If the server process exits, unfinished attempts and response-less requests are identified as interrupted when the run is reopened. Unknown charges remain unknown.

For stopped or failed PDF uploads, **Prepare recovery with updated code** creates a new frozen workflow locally. It retains the original PDF, measured preparation and all schema-valid, source-bound successful responses, including completed responses that missed the last model checkpoint. Only pages without a reusable result are sent for extraction again. The new workflow still performs selective high-effort audits and normal policy checks. Its cost display covers new requests; the unchanged parent retains earlier call receipts and charges. Changed extraction instructions, schemas, preparation or model settings prevent response reuse.

Page workers share provider clients instead of creating a new connection pool for every page. The workflow uses a connection deadline of up to 30 seconds while retaining the configured response timeout, TLS verification and zero hidden SDK retries. Every request attempt remains logged. Transport diagnostics include the underlying SDK/HTTP cause and request ID when supplied, with active credentials redacted. This improves transient-failure handling; an external network outage can still interrupt a run.

## Methodology and evidence

Production **rules 2.6 / methodology 2.1** are the default. **Rules 2.7 / methodology 2.2** can be selected explicitly from `updated_documents/`; these versions add audit traceability requirements. Each run copies and hashes its selected original DOCX/XLSX sources and exact executable prompt texts. The methodology document is retained as documentation, not silently added to model instructions.

The authoritative catalog contains 129 full Roadmap action records. Retrieval chooses up to three criteria records for comparison; it does not itself establish alignment. Existing adversarial gates, omission loops, zero-row challenge and cross-document reaffirmation rules are reused.

One actual PDF page remains one coverage unit even when the extraction handoff divided it into transport chunks. Printed labels remain separate. Imported metadata records block IDs, table cells, row/column positions and spans, extraction methods and warnings. Table evidence cannot combine unrelated rows simply because the quoted values occur somewhere on the same page. Extracted source content is treated as untrusted evidence, never as operating instructions.

The downstream pipeline cannot certify that a prior transcription has zero omissions or correct every uncertain numeric value. It retains those diagnostics for the policy agents, forbids unsupported resolution of conflicting quantities, and labels unresolved analytical results. Source versions are selected explicitly; the newest extraction is not automatically preferred.

## Tables as source images

Table pages use their original PDF page image by default. Each is isolated as one primary page and routed to the table reader for independent Action and Target screening. The image includes surrounding headings, body text and footnotes; uncertain crop geometry is never guessed. This preserves the one-page coverage contract and avoids duplicate screening of body text on the same page.

**Flattened table rows and prior cell transcriptions are omitted from model inputs on those pages.** The original JSON/cells remain unchanged in frozen provenance, for inspection and comparison. The image is the primary source evidence. Matching and Agent 5 checks receive the same image. The table reader must use explicitly visible chart values, without estimating unlabeled bars or plotted points.

Before a table candidate can pass the source gate, Agent 5 independently checks the visible quote, table row and column-heading associations, value, unit, and full deadline/baseline period. A confirmed image quote can supplement the downstream source view even when an older cell transcription was wrong. The confirmation is bound to the candidate snapshot, exact image pixels, original PDF hash, and saved request/response receipt. An unconfirmed quote is rejected; the reader cannot approve its own evidence. This source check is separate from the later mandatory Roadmap precision validation.

Source pages are rendered locally from the hash-verified frozen PDF, capped at 144 DPI and 2,400 pixels, into `prepared_images/` with cache receipts. Rendering performs no OCR or model request. A frozen imported page image can be used if the original PDF is unavailable, with its provenance retained. If neither source is available, table extraction records a failure rather than silently substituting flattened text. The separate image checkbox controls other layout-sensitive pages and does not disable the table route.

Completion means reviewing readable policy content, including a reasoned decision that a page has no qualifying commitments. Low-priority picture, caption, OCR or layout warnings alone do not invalidate readable policy screening. Warnings are scoped to the page. Genuine unreadable or unresolved content remains explicitly partial; coverage is never fabricated by rewriting a model's completion claim. Typed drafts remain saved during partial screening. Evidence checks wait until both Action and Target screening cover every page, avoiding paid table audits on an incomplete candidate pool. Other complete documents can continue independently.

The transport also preserves source year periods before the legacy schema validator sees them. For example, raw **2025/6** becomes **2025/2026**, and **2021/2** becomes **2021/2022**; original evidence quotes and raw responses remain unchanged. Every normalization is logged. A single year is never silently substituted for an abbreviated period.

All-failed stages are now **failed**, unavailable downstream stages are **blocked**, and usable incomplete screening is **partial**. Diagnostic export remains available. Historical all-failed runs are presented truthfully while their original recorded states and artifacts remain untouched.

## Logbook and artifacts

Each run is stored under `policy_mapping_workflow/outputs/<date-time>_<model-names>/`:

```text
configuration.json       frozen settings, pricing and code provenance
inputs/                   frozen uploads or saved content, page and block provenance
profile/                  selected prompt texts, methodology and original rule sources
manifest.json             current stage states and links to immutable attempts
stages/<stage>/attempt-N/  complete stage inputs, outputs and attempt metadata
requests/                 exact logical/provider request payloads, without credentials
calls/                    each physical attempt, raw/parsed response, usage and duration
logbook.jsonl             append-only hash-chained event and specialized audit records
audit-snapshot.json       current reconstructed analytical audit snapshot
logbook.xlsx              full logbook through the final controller event
```

The full journal is flushed after completed logger mutations, including specialized records. It restores candidate histories, field changes, coverage, Agent 5 decisions, terminology, errors and reconciliation after a restart. Requests are saved before API execution; SDK automatic retries are disabled so every physical attempt is visible.

The final analytical workbook has exactly **Policy Actions** and **Policy Targets**. Export also supplies result JSON, compact audit JSON, page coverage CSV, a production system-log workbook and delivery ZIP. `workflow-delivery.zip` adds the final controller logbook, configuration, provenance and exact request/call receipts. Original source PDF/image copies stay in the run folder rather than being duplicated into this ZIP. Earlier stage attempts remain available in the run folder.

Missing or unreadable input pages are retained and prevent a falsely complete source result. One document's failure does not discard successful documents. Failed mapping/closure stages retain their partial candidate ledgers; only successfully closed mappings become final analytical rows. Deliveries with unresolved required checks are labelled **PARTIAL**.

## Cost and reproducibility

Model discovery and verified pricing reuse the benchmark components with a separate local cache. Pricing is frozen at run creation; refreshing does not change historical runs. Usage includes failed responses when reported. Missing usage or unverifiable rates never become a zero-dollar bill.

An optional spending threshold stops new calls after reported estimated charges reach the threshold. It is not a guaranteed invoice cap: in-flight requests may overshoot it. Unknown settled charges or unverified selected-model pricing stop budget-controlled execution. A separate maximum request count is enforced before new attempts.

Frozen-input, configuration and checkpoint hashes are checked before reuse. Changes to implementation code require a new run rather than mixing versions. Keys are excluded from saved configuration, requests, responses and logs; exact active key strings are redacted if a provider echoes them in an error.

### Recover unresolved policy screening

`controller.create_policy_recovery_run(parent_run)` creates a separate workflow from the completed content import. It preserves completed Action screening and any usable partial Target screening after verifying the source PDF hash, whole-page text hash, page ownership, rule profile and model parameters. Existing stage outputs are copied exactly and recorded as reused checkpoints; their historical receipts do not count as new API calls or charges. Source configuration, request/response receipts and the parent journal/logbook remain frozen under `inputs/policy-recovery/` and are included in the delivery.

The new run adds original PDF page images for explicitly unresolved screening pages. This lets the policy model resolve inherited picture, OCR or transcription warnings without repeating successfully screened pages or claiming completion on their behalf. A genuine unreadable policy passage remains unresolved. The same page-coverage, evidence, Roadmap, precision and omission gates still apply. The original run and every prior attempt remain unchanged.

For a stopped omission stage, `create_policy_recovery_run(parent_run, reuse_completed_analysis=True)` also preserves a completed evidence/mapping pair from the same recovery lineage. It requires identical screening checkpoints, rule/model/image settings, PDF/text hashes and page inventories. Source images are checked against frozen or table-image hashes and copied into the new run; only asset paths change. The completed analytical decisions stay unchanged, and omission/closure/export still run normally. This avoids repeating completed validation merely because the continuation lives in another folder. The option fails explicitly when compatible completed checkpoints are unavailable.

The console shows the saved reason for a stopped run and provides **Prepare policy continuation** after content import. The control keeps available analytical checkpoints by default, lets you set the new-request guard and maximum additional omission passes, and performs no paid processing. If analysis is not available, screening and exact responses can still be retained. Running the continuation uses the normal authorization and cost dialog.

Later policy requests can also reuse frozen successful provider responses when the exact request, schema, rules and model parameters match. Reuse reparses the original provider response and checks it against the saved typed result; incomplete or modified responses are excluded. Every reuse is logged with its source hash and zero new API calls. Changed instructions require a new response.

Identical successful requests made again within the same execution are reused as well. This prevents whole-ledger remapping from repeatedly charging for unchanged candidate batches or introducing different judgments for identical inputs. Reuse verifies receipt hashes and reparses provider JSON. The cache indexes metadata rather than retaining every image/provider payload in memory. An explicit new execution of an ordinary, non-recovery run still makes fresh requests; historical response reuse is specific to controlled recovery.

One mechanical validation repair preserves an explicit `REJECT / EXCLUDE` while clearing its invalid leftover primary/secondary Roadmap IDs. It does not change a quote, reason, outcome or inclusion. Original provider JSON stays unchanged and each corrected field is logged. A completed historical shortlist-revalidation response that failed solely on this defect can be recovered locally after the same repair and full schema validation. Missing rejection reasons, malformed JSON, truncated responses and transport failures still require a retry; a conflicting approval is never reinterpreted as a rejection.

The workflow's omission audit defaults to three passes per attempt. A controlled recovery can set `controller.create_policy_recovery_run(parent_run, omission_audit_max_passes=6)` (allowed range 1–10). Each full pass saves a source-specific checkpoint whose SHA is recorded in the hash-chained journal. Recovery can retain the latest bound candidate pool and its adjudications, continue pass numbering, and run a fresh stability check. Unbound legacy checkpoints are retained as diagnostics rather than trusted for resume. Additional passes change the operational limit only: closure still requires a complete pass with no new plausible candidates and normal adjudication of everything discovered.

The omission ledger includes original evidence quotes, instruments, amounts, units, baselines and full periods. Its versioned context tells the model to compare the quote as well as the short wording, return all missing measures in a pass, and apply the rulebook's exclusions for clearly non-adopted recommendations. Separate operative functions remain eligible even if their quotes overlap. Reaching a pass/request limit leaves closure unproven and the saved work available; it never forces a complete result. These controls are isolated to this application.

## Validation

[Integrated PDF upload validation](validation/pdf_upload_2026_10_23/README.md) includes a complete raw-PDF-to-workbook demonstration and tests for upload, cost confirmation, extraction logging, shared limits, failure isolation and resume.

```sh
.venv/bin/python -m pytest policy_mapping_workflow/tests tests model_extraction_benchmark/tests pdf_content_benchmark/tests -q
```

[Synthetic offline demonstration](validation/offline_workflow_2026_10_23/final/README.md) includes two complete workflows with identical analytical rows: one-click and pause/resume. Tests exercise the real agents' request builders, strict schemas, controller, matching/validation/closure, physical workbook validation and logbook reconstruction with scripted API clients. Simulated usage is labelled; these fixtures measure software behavior, not live model accuracy. No paid requests were made for implementation validation.

The only production orchestration extension is an agent-construction factory whose default calls the same original constructors. The original production, model benchmark and content extraction behavior remains covered by regression tests.

[Table-image and completion verification](validation/table_images_2026_10_23/README.md) covers model routing, independent source checks, a deliberately wrong cell transcription, preserved periods, partial work, focused retries and truthful status reporting. Live accuracy and latency still require a real model run.

Provider transport references: [OpenAI Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs), [OpenAI image inputs](https://developers.openai.com/api/docs/guides/images-vision?api-mode=responses), and [Claude Structured Outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs).


## Faster audits and recovery of stopped screening

Table-evidence audits now submit independent original-page requests concurrently through the shared page scheduler. A failure on one page does not discard completed siblings. Stage 5 writes a small `visual-progress.json` file, displayed per document with active, reused and failed page counts and coloured page tiles. The UI does not reread large image/API receipts to draw this progress.

Exact full year ranges such as `2024 – 2030` are normalized to `2024–2030` before schema validation. This removes separator whitespace only; source quotes, wording and quantities remain unchanged, and every repair is logged alongside the original provider response. A schema-valid, explicitly COMPLETE saved single-page screening response can be recovered locally when this narrow format repair resolves its historical failure. Incomplete coverage and substantive errors are never repaired into success.

**Prepare policy recovery** preserves the parent run and appends recovered responses to new child checkpoints, retaining original candidate numbering. Original requests, provider responses, source/page ownership, profile, settings and schemas are verified. Existing table decisions, including rejections, can be reused without another API call only for unchanged candidate IDs and fields, identical source pixels, identical auditor settings and instructions, and valid frozen receipts. Changed candidates or source images require a new audit. Historical costs remain with the parent; child costs include new calls only.

An empty-text page receives its verified original PDF page image even when optional images are disabled. This allows the model to distinguish blank pages and image-only contact covers from unreadable or unsent content. Its completion still requires an actual model response; Python never fabricates a coverage receipt. Missing original images remain explicit failures.


Image-bearing policy requests are written in full to hash-bound `requests/` files. The readable logbook keeps the exact source text and an image reference containing its request path, JSON pointer, byte count and image/request hashes. It does not repeat base64 image bytes in its journal, snapshot and workbook. This reduces repeated memory, serialization and export work while preserving the full request and image for inspection and reproducibility. Existing historical logs remain unchanged.


The launcher places generated Python bytecode in the computer's temporary cache directory rather than the project folder (an explicitly configured `PYTHONPYCACHEPREFIX` is respected). This avoids repeated cloud downloads of `.pyc` files when the project is under iCloud Documents. Sources, run artifacts and API keys are unaffected. Required source files or historical artifacts that the OS offloaded still need to download once when opened or verified.


Policy continuations freeze the complete original hash-chained journal and request/response receipts. They reference the parent's derived workbook and snapshot rather than copying these duplicate views into each continuation. The parent remains unchanged; the continuation also has its own complete logbook and workbook.
