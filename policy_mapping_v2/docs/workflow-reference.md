# Workflow reference — detailed behaviour of every stage and safeguard

> This is the detailed behaviour reference that grew with v2.0 (October–November 2026), updated for the
> 24 November 2026 layout. Start with the [package README](../README.md); module locations are listed in each
> folder's README. Historical validation links point into [`docs/archive/validation/`](archive/validation/).


Latest whole-workflow audit and verified streamlining results:
[archive/validation/workflow-streamlining/README.md](archive/validation/workflow-streamlining/README.md).

## Run only a selected stage range

Open **Saved workflows** in the sidebar and load a workflow. The **Progress**
view has one run control. Choose **Continue workflow** to run the remaining
stages, optionally with a pause, or **Single stage** to run an available stage.
Choose **Tests and recovery** in the workflow view for stage-range tests,
repeatability tests and continuations.

For a **Stage-range test**, choose
**Start at stage** and **Stop after stage**. The preview lists the stages that
will run and the saved prerequisites that will be reused. Completed, verified
prerequisites are required; missing, partial, stale or changed checkpoints block
preparation before any model call.

Enable **Select models and reasoning by agent** to choose a provider, model and
reasoning effort in each agent's dropdown. Each selection applies to that
agent's work throughout the selected range. If an older test has different
settings for an agent across stages, the first selected stage supplies its
default. The table reader and optional Stage 1 OCR repair share a separate
dropdown when used. Settings are saved with the test and reused by its
repetitions. Earlier checkpoints retain their original provenance.

The existing repeatability controls also respect a prepared stage-range test.
When saved extraction is reused, every repetition keeps the same upstream
checkpoints and reruns that range independently. Repetitions freeze identical
settings, rules, pricing and input identities; they do not silently restart at
Stage 3. Selecting full PDF extraction remains a full-extraction test.

Click **Prepare stage-range test** to create a separate workflow locally. No API
request starts during preparation. In the new workflow, authorize the displayed
settings and click **Run selected stage range**. The default runner stops at the
chosen end, including after a pause/resume; later stages remain pending.

| Range | Reused inputs | New work |
| --- | --- | --- |
| 6 → 6 | Completed Stages 1–5 | Roadmap matching and validation only; Markdown stage report |
| 6 → 8 | Completed Stages 1–5 | Matching, omission checks and final Excel export |
| 7 → 8 | Completed mapping and its prerequisites | Omission discovery, processing its additions, Excel export |
| 8 → 8 | Completed Stages 1–7 | Python reconciliation/export; no model calls |
| 4 → 4 | Saved PDF extraction and assembly | Policy Target extraction (Agent 2) only |

A test has fresh request IDs and no inherited selected-stage response or matching
cache. Source-image verification receipts needed by its upstream evidence are
retained separately as frozen proof history and are not charged again. Only
referenced assets are preserved; same-filesystem hard links avoid duplicating
large image bytes, with verified-copy fallback. The parent workflow, original
checkpoint hashes, models and rule profile are recorded in `stage_test` metadata
and the logbook. The final Excel workbook is generated only when Stage 8 is included.

### Review metadata and source corrections

Unused instrument-basis text no longer invalidates a complete Roadmap review
when `corrected_instrument_type` is null. The raw basis remains in the receipt;
it cannot change a classification. A real classification change still requires
an authorized, source-bound correction and full criterion checks.

The latest Stage 6 validation schema has an optional structured
`source_correction`: a complete quote, the original assigned page IDs, explicit
source clauses and confirmation that the existing policy description is supported.
Python verifies a proposed prose extension against the hashed original PDF,
retains the original evidence and clause, and checks every cited subsection in
the exact native span. It applies verified quote/locator fields to the output
row while preserving the original candidate in the audit. It does not rewrite
the action/target, instrument, numbers or page ownership. Corrections are included
in the existing validation request; this adds no blanket review call.

`SOURCE_CORRECTION_VERIFIED`, `SOURCE_CORRECTION_APPLIED` and
`SOURCE_CORRECTION_UNRESOLVED` events distinguish actual changes from suggestions.
An approval conditional on a prose-only source repair cannot be exported unchanged.
Unverifiable or image/table-derived patches are not authorized by native text;
they retain an explicit unresolved reason rather than claiming successful repair.
Late recovery is subject to the same publication guard. No human-review gate is added.

Offline regression replay accepted all seven saved unused-basis responses from
the November 23 evening run without changing their substantive judgments (four
proposed inclusions and three exclusions). A source-bound replay on PDF page 57
verified a complete §79(1) and §79(2) accounting/reporting quote. Historical run
files were preserved; no paid API calls were made. Create a new workflow to use
the new schema and corrections.

v2.0 follows the same eight-stage workflow as [v1.0](../../archive/policy_mapping/workflow_v1.0_2026-10/v1.0/README.md). Stages 1–2 use **Docling** for PDF layout, text, OCR and structured table extraction, followed by Python assembly and the existing source/provenance lock. Source-ID-only local LLM organization is optional and disabled by default. Stages 3–8 retain the five policy agents, evidence checks, Roadmap matching, omission closure and exports. The application opens on **http://localhost:8505/**.

The package is self-contained; the five agents, rulebooks and criteria are in `core/` and `rules/`.

## Reuse Stage 1 for policy tests

In **New workflow**, choose **Use saved Stage 1** and select the document and run version. The picker includes extractions produced by this workflow and the standalone PDF benchmark. The new workflow freezes the selected PDF, text, tables and page provenance, then begins with policy screening without running Docling or OCR again.

Stage 5 runs independent prose evidence reviews concurrently under the existing page and API capacity limits. Reviews that share a page keep their order. **Pause new work after five minutes** stops starting work at the five-minute mark, lets in-flight requests finish and preserves ready checkpoints and receipts for resuming. A full run's completion time depends on the document and provider.

The default audit delivery keeps the journal, compressed exact requests, response receipts, stage reports, original PDF, evidence images and analytical workbook. Ordinary page images can be rendered from the frozen PDF when needed. Enable **Save a separate audit ZIP and Excel logbook** if you need those additional exports.

## Matching criteria 2.8 and visible results

The latest profile includes **automatic-review-v2**. Capitalization and harmless OCR
spacing are non-blocking quote warnings. Substantive changes to numbers, negation,
actors or obligations still require source verification. For contested Stage 6
mappings, Agent 5's first review is followed by an independent second review; a
third review is requested only if those disagree. Python applies the majority's
existing complete position, with every ballot saved. Review numbers are included
in request fingerprints so a cached answer cannot count as an independent vote.
Independent conflicts run concurrently under a bounded worker pool. Invalid or
incomplete analytical decisions receive automatic Agent 5 recovery, rather than a
human-review task. Technical failures preserve receipts for resuming and cannot
be reported as completed analytical decisions.

The latest profile also includes **plan-robustness-1**
(`docs/changes/plan-robustness-1.md`):
- **Plan documents (not Bills):**
  - chunks hold at most 3 pages;
  - Agents 1 and 2 receive a cue list of the list items and commitment sentences on their pages;
  - Stage 5 completes each prose quote to its full sentence or list item, plus an adjacent lead-in;
  - a "less than X" baseline becomes a qualifier.
- **At the end of Stage 6:**
  - a correctable wording or field defect never excludes a correct linkage; the row is kept and the
    defect is flagged in its explanation;
  - quantified expected results of adopted interventions count as targets;
  - both range endpoints are restored when each was rejected only for representation;
  - the agrifood-nexus gate runs after every recovery path. Domestic or urban water and sanitation,
    health care, housing, electoral processes and general finance need an agrifood object.
- **App restarts:** the app refuses to create or start a run when the workflow code changed after
  the app was opened. Restart the app after any code change.

Agent 5 also reviews likely duplicate measures before matching and after Stage 7's
omission recovery. Python merges only confirmed same-source, same-actor commitments,
retains the fuller existing supported wording and all source references, and logs
the original quotes and superseded decisions. A broad action and its integral steps
can remain one inclusive measure; different obligations, institutions, conditions
or quantitative target endpoints stay separate. Similarity scores retrieve possible
pairs and never authorize deletion. Large reviews are divided into bounded parallel
batches covering every retrieved pair. Historical profiles keep their earlier rules.
Duplicate review uses persistent candidate IDs throughout the request and response;
the response schema enumerates only that batch's IDs. Export rows without candidate
IDs receive explicit `ROW-` review IDs. Python maps verified IDs to internal positions
and can read earlier positional cache records without guessing unknown identifiers.
The final reconciliation exposes unresolved mapping candidates separately from
document-level failures. Cost totals count each physical call ID once, ignoring
stale running copies when a terminal receipt exists.

New v2.0 workflows automatically freeze the bundled **Roadmap Matching Criteria v2.8** workbook and its 129 full criteria. The profile combines the existing five-agent rule modules with an explicitly versioned v2.8 operating supplement; it does not claim that the older rule documents were rewritten. Historical profiles remain selectable through the API and retain their frozen knowledge.

Agents 3 and 4 receive all specific Actions in the candidate's domain, relevant cross-domain options and the domain Other Action. **Each request handles one candidate**, with required comparison IDs encoded as schema keys and its candidate ID fixed in the schema. Candidates still run in parallel through the shared page scheduler. Python rejects missing/duplicated comparisons, an untested Other fallback, or Other overriding a supported specific Action. Agent 5 independently validates the resulting decisions. These gates prove review coverage, not semantic accuracy or a promised number of accepted rows.

Verified reviews are saved individually under `checkpoints/matching/`. Resuming an interrupted mapping reuses successful reviews and requests only missing work. Every reused review is checked against the original provider response, candidate fields, full criteria, profile/model settings, source pixels and context. Frozen historical responses can be reused even when another candidate made their old batch fail, provided this candidate's recorded judgments are complete and consistent. Moving an explicitly recorded Other assessment to its correct container does not invent a missing judgment. Incomplete or conflicting reviews need a new request.

Every supported specific Action includes its component assessment in the same keyed response entry. Python assembles the comparison that Agent 5 receives. A legacy reply with a supported link and a missing component assessment can resume with a focused request for that assessment. The checkpoint binds both replies. Stage 6 shows unresolved candidates while retaining completed rows for partial export. A resumed mapping can retain decisions with identical candidate fields, source evidence and initial matching. The page scheduler and a shared request-byte budget limit simultaneous text and image uploads.

Stage 7 performs one full source search against the existing candidate inventory. The compact inventory includes every candidate considered by Stage 6, including excluded linkages, with complete quotes and source facts for the assigned pages. A discovery must explain how its measure differs from the closest existing candidate. Exact repeated measures are skipped before further source or matching requests. Python sends only new or changed candidates through the evidence, matching and validation checks, then merges those decisions with the preserved Stage 6 decisions and rows. The workflow completes omission review when the full source search and the adjudication of additions are complete. This records completion of the search, without claiming a measured omission rate. Successful page receipts remain reusable if a request fails and the stage resumes. The stage log records avoided duplicates and the preserved and newly processed candidate IDs.

The latest Stage 7 rules also flag up to 24 source-related Stage 6 rejections per document for the existing discovery pass. Python proposes up to 12 repairs for supported bill clauses when the locked extraction and original PDF can establish the change. For example, it can split independent rights, reunite complementary duties from a single clause, or restore a verified citation. The model can suggest a repair for other flagged clauses in the same pass. Each repaired candidate must pass the existing source, Roadmap matching and independent validation checks before export. Stage 6 acceptances stay intact, including when Stage 7 finds a duplicate. The log records the original candidate IDs, source basis and repair operation. Use a Stage 7–8 test range from a saved Stage 6 run to test the changes with the same upstream decisions.

Complete same-source page evidence and verified continuation headers accompany matching and validation. Models may use controlling activity/KPI context while keeping unrelated rows separate. Explicit, unambiguous million/billion baseline multipliers are preserved mechanically and logged, including API field aliases (`proposed_target_description` and `evidence_span`) and reused screening snapshots. Values already expressed in shared million/billion units are not multiplied again. Ambiguous source quantities remain subject to review.

The latest profile supplies original sibling KPI rows from the same measured activity to matching and validation for Fisheries Other. Stage 5 verifies the document publication or adoption year separately from the strategy horizon and KPI periods. For uniquely verified absolute quantities, it places comparable baselines and targets in a common base unit and logs the conversion with the original table values.

Source-cell recovery may propose exact formatting repairs, spans of contiguous original cell text, or a uniquely row-anchored source-spelling correction. It can restore a clipped final word from the original PDF activity cell when the target quote's indicator, baseline and target cells exactly identify the same row. The repair preserves the quoted values and the source file. Changed quotes still require the normal independent image audit before passing provenance gates. A qualitative activity may govern several KPI rows; a quantitative Target must remain attached to its own KPI row and shared headings. An unavailable or incomplete independent audit stops the evidence stage instead of silently discarding the affected policy candidates.

Stage 5 first checks a failed prose quote against the candidate's assigned frozen page. A unique text match with OCR spacing differences is recovered locally. Otherwise, if the original PDF is available, Agent 5 transcribes only the affected page and a separate call checks the proposed quote, wording, and clause against the original image. Action and Target candidates on the same page share those calls. An unconfirmed correction leaves the original evidence gate in force. Recovery receipts and the before/after wording are saved in the run log.

For introduced Bills, clear OCR damage in an Action's prose quote triggers image review even if the quote matches the text layer. A single pipe on a page without table evidence can be reviewed through this route. The review checks the decision maker, whether the text grants a power or imposes a duty, and any conditions. A damaged quote can lose a single isolated trailing OCR digit only with an independent image confirmation. Genuine tables and quantitative Targets continue to use their own evidence gates.

The current profile also recovers prose quotes across two consecutive assigned pages. When a numbered reporting duty ends mid-sentence, its focused review includes the next assigned page. The separate image audit must confirm that both fragments form one continuous provision, and its receipt is bound to both original images in page order. Both page references carry forward to matching. For a verified clause locator, the quantity check ignores an exact leading clause or subsection marker and explicit parenthesized legal cross-references. Printed variants such as `94.` and `94. (2)` are normalized, and a visible leading subsection marker can make a section-only response more precise. The gate still compares substantive numbers, percentages and scale words, and the evidence keeps its original wording.

For a Bill whose original cover identifies it as introduced text, Stage 6 receives the verified clause and applicable definitions. When two candidates describe the same measure, the source gate prefers the numbered provision over the explanatory memorandum.

New workflows use the proposal status rule. An attributable Action or explicit numeric Target in a Bill, official draft or planned measure can pass G2 before adoption, commencement or implementation. The evidence and Roadmap checks still apply. The Excel `explanation` begins with a status notice where applicable, including **Proposal only**, **Approved measure. Implementation is planned or pending**, and **Implementation status unverified**. The standard Agent 5 validation and omission checks also apply to these sources.

The current profile asks extraction agents to cover numbered legislative requirements and to keep paired verbs together when they describe one measure. For a verified introduced Bill, Stage 5 also scans the original PDF text for numbered `shall file`, `shall submit`, `shall furnish`, `shall report`, and `shall notify` duties. The coverage check runs after the candidate evidence gates and records the ID of the accepted Action. An uncovered anchor triggers a focused original-page review. A new Action needs an independent image confirmation of its exact clause and wording, then passes the existing evidence gates. The Stage 5 report lists those reviews. The same-source duplicate check prefers a unique numbered provision when a memorandum candidate repeats its normalized wording, even if their instrument labels differ.

For introduced Bills, the latest profile checks for an emitted equivalent before treating operative duties or related steps as duplicates. Stage 5 independently looks for uncovered facilities and systems powers, inspection sampling and laboratory certificates, animal-identification cancellation and assignment, and feedstuff approval with serialization. It locates potential gaps in the native or frozen text, reviews only the flagged source pages, and verifies recovered measures independently against the original image. The numbered-provisions section records both accepted recoveries and unresolved cues.

Stage 5 distinguishes local and adjacent subsection markers from quantities in legislative prose. Explicit subsection references in Action wording can change during a repair while substantive quantities, dates and scales remain protected. An independently readable quote can receive one focused wording correction when its Action fails the scope check or omits an explicit consultation requirement. The changed Action needs a separate confirmation before it replaces the earlier wording. The two recovery stages can reuse verified calls when the same request resumes.

If a verified reporting clause separately requires reasonable assistance to a compliance officer or inspector, the coverage check looks for an Action that already records that duty. An uncovered assistance duty gets its own candidate and independent image audit, with both page references preserved when the clause spans two pages. An existing combined Action is replaced only after both separate duties pass the evidence gates. Both verified duties carry their shared clause number through to matching, and the Stage 5 report records the replacement.

Stage 5 opens a fresh API connection for a retry after a transient transport error, within the configured attempt limit. If a prose evidence request exhausts its retries, Stage 5 saves the other verified results and records the unavailable pages. A continuation can reuse matching successful receipts. Recovery of a numbered reporting duty requires the independent image auditor to confirm that the proposed evidence matches the Python-assigned clause. The auditor returns that confirmation as a boolean, and the proof binds it to the clause and original source images.

To export saved Roadmap matches from an older run that excluded a Bill solely on source status, use the following command from the project root. The supplemental workbook records the original coverage limits and the exact saved decisions it uses.

```sh
python -m policy_mapping_v2.export.proposal_export /path/to/run /path/to/new-output-folder
```

Create a new workflow to use the current extraction rules. **Prepare policy continuation** retains the parent run's frozen rules. Clearing **Keep completed analytical checkpoints when available** reruns evidence and later stages with those rules while retaining the completed Action and Target screening.

After export, the analytical workbook appears in both locations:

- **`policy_mapping_v2/outputs/`**, alongside workflow folders, with its run ID in the filename.
- **`policy_mapping_v2/outputs/<run-id>/`**, directly inside its workflow folder.

The original workbook remains under the immutable export attempt. Copies are atomic and SHA-256 verified. `result-workbook.md` identifies the current copies. The app shows the current workbook download near the top of the workflow. A partial export keeps `PARTIAL` in its filename.

Open **Files → Stage reports** to read or download the Markdown output for each stage. Each new attempt saves one `output.md` containing the readable report and a fenced YAML block with the complete data for the next stage. This includes page text and tables, extraction candidates and quotes, evidence decisions, Roadmap matches, omission passes, and exported rows. New workflow delivery ZIPs include the current reports. Opening a historical stage generates a full Markdown copy from the original checkpoint and preserves its original audit hashes.

Open **Repeatability testing** in a workflow to choose the number of independent tests and the last stage each test should run. The default reuses the same saved PDF extraction when it is available. Clearing that option repeats PDF extraction too. With saved extraction and at least two tests, enable **Run tests simultaneously** to execute all tests together; leave it unchecked for sequential execution. Each test has independent policy API calls, output folders and logs. Simultaneous tests share a combined limit of 1,000 in-flight API requests and a 16 MiB upload capacity, alongside each test's existing page, request and spending limits. Provider rate limits can constrain speed. The cost confirmation shows the execution mode and the multiplied potential cost; simultaneous execution can accumulate charges faster. Local OCR is reused, while request preparation and artifact writing still run locally.

Rules and the pricing snapshot are copied from the selected workflow. Every child is prepared and its condition fingerprint verified before any parallel API processing starts. A failed test is recorded without stopping other tests. **Stop test series** stops every active workflow and prevents queued tests or waiting API requests from starting. The main-page progress panel refreshes every three seconds and shows each test’s latest stage, responsible agent and status, including both Actions and Targets when they run together. Each test links to its live workflow page using its run ID, on the current app host and port. A durable `outputs/repeated_tests/<series-id>/experiment.md` index records execution mode, shared API capacity, timestamps, condition fingerprints and every test result. Previously created series without an execution mode retain sequential behavior.

Use **Workflow supplying the saved results** to select an earlier run when the current workflow has no extraction yet. Enable **Use the same saved Stage 3 policy actions for every test** to freeze the completed Action screening in each test. Stage 4 Target extraction and the later stages then run independently. The Stage 3 checkpoint hash is part of the experiment identity, and each test log records its reuse with zero new Agent 1 calls.

The extraction tile turns **green** when every page's work is saved and no page failed, including a finished Docling fallback with warnings. Partial stages appear in **amber**, including an omission audit that covered all pages but did not establish closure. Failed, interrupted or blocked stages appear in **red**. Existing frozen analytical results are not remapped by opening the updated app. Create a new workflow to use the new criteria and matching procedure.

## macOS setup and launch

1. Install **Python 3.12** from [python.org](https://www.python.org/downloads/). Use a Python build matching your Mac architecture. The Python environment, PyTorch, Docling models and saved page images can consume several GB. A GGUF model is needed only for the optional local organizer or local edition.
2. Double-click **Launch Policy Mapping.command** in `policy_mapping_v2/`.
3. First launch creates `policy_mapping_v2/.venv-macos` and installs `requirements.txt`. Ordinary online launches open the app without downloading or starting the optional local LLM. Docling downloads missing layout/OCR assets when first needed.
4. The app opens in your browser. Keep the terminal open while using the app; Ctrl+C stops a server started there.

If Finder refuses to run the file, use Terminal:

```sh
cd "/path/to/AI Agent Policy Mapping Tool/policy_mapping_v2"
bash "Launch Policy Mapping.command"
```

Setup only, or refresh dependencies:

```sh
python3 bootstrap.py --setup-only --skip-local-llm
python3 bootstrap.py --refresh-dependencies
```

## Windows setup and launch

1. Install **64-bit Python 3.12** from [python.org](https://www.python.org/downloads/windows/), selecting **Add Python to PATH**. The Python launcher (`py`) is supported.
2. Copy the **complete parent project** to Windows. Do not copy a Mac virtual environment for use on Windows.
3. Double-click **Launch Policy Mapping.cmd** in `policy_mapping_v2/`. First launch creates `policy_mapping_v2\.venv-windows`, installs dependencies, then opens **http://localhost:8505/**. Optional local-organizer assets are not downloaded during an ordinary online launch.
4. Keep the terminal open while using the app. No PowerShell activation script or execution-policy change is required.

From PowerShell or a VS Code terminal:

```powershell
cd "C:\path\to\AI Agent Policy Mapping Tool\policy_mapping_v2"
& ".\Launch Policy Mapping.cmd"
# Optional setup-only / dependency refresh:
py -3.12 bootstrap.py --setup-only
py -3.12 bootstrap.py --refresh-dependencies
```

Choose `.venv-windows\Scripts\python.exe` in this version folder as the VS Code interpreter. If pip reports missing wheels or compiler errors, confirm that Python is 64-bit 3.12 and matches your OS/CPU. See [Docling installation guidance](https://docling-project.github.io/docling/getting_started/installation/).

## Optional local LLM setup

Ordinary online launches do not prepare or start the optional local organizer. Enable managed setup explicitly with `POLICY_WORKFLOW_PREPARE_LOCAL_LLM=1`, or connect an existing local server through the optional organizer settings. The configured managed model is **Qwen3 1.7B Q4_K_M**, roughly **1.3 GB**. The existing source-ID validation preserves Docling wording, numbers and table cells if an organization proposal is rejected. The local-only edition retains its existing managed setup; `POLICY_WORKFLOW_SKIP_LOCAL_LLM=1` still overrides it.

An explicitly requested managed setup:

1. Reads [local-model.md](../local_llm/local-model.md), which pins the model revision, expected size, SHA-256 and official download URL.
2. Checks `local_llm/models/llm/Qwen3-1.7B-Q4_K_M.gguf`. A correct file is reused without downloading it again. A missing or incorrect file is downloaded and verified before replacing the destination. Interrupted `.part` downloads resume on the next launch when supported by the server.
3. Checks the matching **official llama.cpp** runtime for macOS or Windows, arm64 or x64. Missing or damaged runtime files are downloaded, verified and installed under `local_llm/runtime/`. Windows uses the CPU build for broad compatibility; macOS can use Metal.
4. Starts one local inference slot at `http://127.0.0.1:8080`, then waits for the expected model and context to become ready before opening the workflow. A matching running server is reused. A different server using the configured port is reported clearly and is never stopped automatically.

The model is downloaded from [ggml-org's Qwen3 GGUF repository](https://huggingface.co/ggml-org/Qwen3-1.7B-GGUF); runtime packages come from the [official llama.cpp releases](https://github.com/ggml-org/llama.cpp/releases). Downloads contain public software/weights and send no PDFs. An internet connection is required for the first setup or a repair download. Once assets are present and verified, setup can run offline. Download progress appears in the launcher terminal. Available disk space is checked before downloading.

The server runs separately so it can be reused between app launches. Its output is saved to `local_llm/runtime/local-llm-server.log`, and its PID/model details to `local_llm/runtime/local-server.md`. Closing the browser or stopping the Streamlit terminal does not stop this separate model process; use Activity Monitor on macOS or Task Manager on Windows to end the recorded `llama-server` process when you no longer need it. A subsequent explicitly requested managed setup starts it again if needed.

You can download/verify everything without starting either the app or model server:

```sh
# macOS, from this version folder
python3 bootstrap.py --setup-only
```

```powershell
# Windows, from this version folder
py -3.12 bootstrap.py --setup-only
```

For an **online launch with the optional managed organizer**, request setup explicitly:

```sh
POLICY_WORKFLOW_PREPARE_LOCAL_LLM=1 bash "Launch Policy Mapping.command"
```

```powershell
$env:POLICY_WORKFLOW_PREPARE_LOCAL_LLM = "1"
& ".\Launch Policy Mapping.cmd"
```

New workflows default to Docling and Python assembly. OCR, table structure, and source-page images are included. Enable **Organize Docling prose with a local LLM** only when you want optional prose grouping. To process a PDF again with the same extracted content, select **Use saved extraction** to reuse the completed Stage 1 output.

To use another compatible GGUF model, edit `local-model.md` with its exact filename, public Hugging Face HTTPS URL (preferably an immutable `/resolve/<revision>/...` URL), byte size and SHA-256, plus a unique server alias. Place it in `local_llm/models/llm/` or let the launcher download it. Size/checksum mismatches trigger repair, so merely renaming an unrelated model does not satisfy the check. Runtime artifact checksums are pinned separately for all four platforms. This version supports automatic setup on macOS and Windows; other platforms can use Docling-only startup or a manually managed server.

The workflow controls default to one slot, context **2048**, maximum output **512**, and thinking off. You may still point the controls at your own compatible local llama.cpp server. It must provide `/health`, `/v1/models`, `/props`, `/apply-template`, `/tokenize` and `/v1/chat/completions`; a generic OpenAI-compatible server without tokenizer/template endpoints is insufficient. The managed organizer is bound to loopback only. The online edition separately offers bounded source-image transcription for text that local OCR cannot resolve; the local/offline edition never uses that API fallback.

## Docling models and OCR

Docling 2.145.0 is the tested converter release pinned in `requirements.txt`. Layout/table inference runs locally. First conversion may download Docling model weights; the RapidOCR package and its recognition models must also be available. Model downloads require internet but do not send PDF content to an inference provider. For offline use, prepare the complete model/OCR caches in advance and set **Optional pre-downloaded Docling model directory** when appropriate. Missing weights produce explicit errors. See [Docling advanced options](https://docling-project.github.io/docling/usage/advanced_options/).

### Targeted text repair before policy screening

Stage 1 checks body-text noise, unreadable markers and large backwards reading-order jumps within a column. Retaining an illustration, chart or logo alone no longer makes a page partial. Existing unreadable-content, missing-provenance, conversion and table-structure failures remain explicit. These are routing heuristics, not a guarantee that every missing word can be detected.

Suspicious pages receive an independent full-page RapidOCR pass at up to 300 DPI, using installed local models and measured line coordinates. Python reconstructs column order, preserves tables and visual assets, and rejects results that lose too much reliable source text or readable character coverage. Uncertain lines receive one local grayscale/contrast crop retry, up to 20 regions per page. No automatic OCR model download is performed by the repairer.

In the online edition, **Allow reader model to repair unresolved OCR** enables a final bounded repair using the selected reader model (default `gpt-6-luna`). The default limit is 10 pages per document, one request per page, after local retries. Each assigned region now receives an exact source crop plus a separate nearby context crop and its preceding/following source lines. The model transcribes only the target crop; it is no longer asked to locate a PDF-point rectangle in a whole-page image. Up to 20 measured text regions can be included in one request. Unknown/outside-page geometry is rejected rather than guessed.

Python rejects missing, duplicated, invented or reordered IDs. It also rejects a proposed replacement that copies a different region's exact line without independent support in the target OCR. Such a region stays explicitly unresolved; valid sibling patches survive. Readable wording or a correct block ID alone cannot mark a rejected repair complete. Other blocks, table cells, measured boxes and actual PDF page identities survive unchanged. This versioned transcription prompt does not contain policy extraction or Roadmap instructions. The guard catches the observed wrong-clause failure; it is not a guarantee against every possible transcription error.

The Stage 1 reader now also assesses each unresolved region as **source content**, **incidental scan artifact**, or **uncertain** within that same repair request. This evaluates whether marks belong to the document's foreground content, not whether they are relevant to policy analysis. Faint names, numbers, qualifiers, headings, footnotes, marginal notes and genuine chart/diagram labels remain source content. Meaningful unreadable content and uncertain classifications stay unresolved.

An artifact can be removed from the policy-text view only when the reader explicitly reports no foreground text, intact surrounding content, a confidence of at least 0.90 (lowered from 0.95 on 26 Nov 2026), and specific visual evidence. That confidence is a model self-assessment, not a measured accuracy guarantee. Because that self-assessment is not calibrated (Livestock Bill p. 64 show-through scored 0.96–0.98 in most runs and 0.90–0.93 in two, with the same verdict), a decision between 0.85 and 0.90 that passes every other check is accepted only when one independent second classification of the same region (a new request marked `independent_review_number: 2`) also reports a scan artifact with no foreground text, intact surroundings and at least 0.85; both decisions are kept in the receipt. Anything below 0.85, or any disagreement, keeps the text and the partial warning. Python additionally requires a previously flagged, measured paragraph/other region no more than 36 PDF points high, a retained source image reference and readable surrounding content. Labeled headings, lists, footnotes, captions, headers, footers and page labels cannot be excluded through this route. Contradictory, low-confidence or unsupported decisions preserve the text and partial warning.

An accepted artifact remains an `other` block with its original ID, page, measured box, region IDs and image reference. Its text transport is empty; its original OCR and full classification receipt are retained in `visual_extraction_notes` and the before/after repair report. It does not receive an `[unreadable]` marker because the decision affirmatively identifies non-content marks. Stage 2 exposes these decisions as nonblocking `incidental_scan_artifacts` provenance, while retaining all other genuine content warnings. The authoritative `pdf-content-v1` schema and existing benchmark applications are unchanged. The prompt/schema version prevents old unclassified replies from being reused as new artifact approvals; legacy responses remain readable but never authorize exclusions.

Provider repairs use the existing transport: request/response receipts, model settings, usage, pricing, cancellation, global request limit and spending threshold all apply. Failed, disabled, unavailable or exhausted repairs preserve source text/images and explicit warnings, with no mandatory human approval step. Offline and local-provider runs have no cloud repair callback. The initial Docling pass is local; optional provider repair has a cost and is disclosed in the PDF settings and run confirmation.

Each attempted page has a readable `quality/page-NNNNN.md` before/after report with OCR diagnostics, retained-text checks, model/engine receipts and unresolved block IDs. Its hash is included in the page checkpoint. Stage 2 freezes the corrected content, so **Use saved extraction** reuses the same repaired wording for repeated policy tests. Existing completed runs are not rewritten.

`extraction/text_recovery.create_reviewed_recovery` can restore explicitly chosen regions from an already source-reviewed reference without API requests. It requires the same original PDF SHA-256, actual PDF page, source-region IDs and measured box, and rejects uncertain reference text. It creates a new workflow with corrected content already locked at Stage 2, plus a before/after provenance receipt and logbook event. Parent workflows remain available for comparison; this recovery operation never starts policy agents.

The focused offline regression can be rerun from the project root without API keys:

```sh
policy_mapping_v2/.venv-macos/bin/python -m policy_mapping_v2.tools.validate_text_repair \
  /absolute/path/to/docling-local/assembled.md --output /absolute/path/to/new-validation-folder
```

Its passage checks are human-reviewed examples from the Livestock Bill pages 19, 20, 23, 60 and 63; they are test expectations, never hardcoded extraction corrections. The utility reads the original PDF and saved Docling data without changing the run. It reports unresolved passages rather than claiming success from a cleaner average OCR score.

**RapidOCR** with ONNX Runtime is the default local OCR engine. Its installed recognition model determines language coverage; the language textbox does not change that model. For explicit language selection, choose **EasyOCR**, install its optional dependency and use EasyOCR language codes, for example `en` or `en,fr` (subject to model/script compatibility):

```sh
# macOS, from this version folder
.venv-macos/bin/python -m pip install "easyocr>=1.7,<2"
```

```powershell
# Windows, from this version folder
& ".\.venv-windows\Scripts\python.exe" -m pip install "easyocr>=1.7,<2"
```

Enable **Force full-page OCR** for scanned pages when needed. OCR quality depends on source quality and recognition-language support. Docling uses local table structure extraction and cell matching. Table topology is marked as model-derived, and original page images remain available for downstream evidence verification. Charts retain their original images; unprinted values are not estimated.

## Run the workflow

1. Upload PDFs, enter their country and configure the policy models. Docling controls replace the previous cloud content extractor/auditor selectors.
2. Create the controlled workflow. This freezes source PDFs, settings, rules and code; creation itself does no OCR or model inference.
3. Run **1 · Extract PDF content · Docling + local LLM**. Local extraction needs no cloud key. Enabled source-image repair can use the reader provider for unresolved OCR. Use a small PDF for the first conversion while model weights initialize.
4. Inspect Markdown, warnings and source images. Run **2 · Assemble and lock extracted content** to validate and freeze whole-page policy inputs and provenance. This is local and makes no paid request.
5. Supply the selected policy-provider keys, authorize their potential costs and run stages 3–8, or use **Run all remaining stages**. Later policy analysis sends policy text and selected page images to the configured providers and can incur API charges.
6. Download the analytical workbook, full logbook and delivery ZIP.

The existing cost dialog remains part of all-stage processing. Local stages 1–2 need no credentials, and local inference has no provider fee. Optional online text repair is charged and logged through the selected reader provider; hardware/electricity cost is not measured.

## Saved artifacts and recovery

New v2.0 workflows freeze the user-reviewed matching supplement alongside
criteria 2.8. It recognizes household crop demonstrations under 3K, adopted
reach targets for explicit IPM under 3F, and integrated soil fertility
management for crop productivity under 3D. Nutrient-crop nursery measures
and adopted egg output targets can qualify for 3N and 1J after the specific
Actions are ruled out. Concentrate-feed expansion needs a documented
sustainable feeding contribution, such as a change supporting improved feed
efficiency, to qualify. These are workflow interpretations. The supplied
reference workbook and earlier frozen profiles retain their original criteria.

The v2.8 matcher routes by intervention as well as the initial sector label.
It can open up to two relevant additional domains, supplying each domain's
Other and its complete family of specific Actions. The version 6 response
requires a keyed assessment for every supplied Other when no specific Action
survives. Supported options require a complete component assessment. Its
specific-Action comparison list accepts specific Actions only.
The controller uses the dedicated Other assessments directly. An older
receipt can be reused when the duplicated judgments agree and only their
wording differs. If a
candidate still lacks a valid review after the bounded correction, its ID and
reason are logged and the workbook delivers the remaining validated rows as
partial. Use **Prepare policy continuation** with **Keep completed analytical
checkpoints when available** to retry unresolved reviews. The continuation
reuses historical candidate reviews only when their candidate, criteria,
source context, images, and model settings match.

The latest profile builds version 3 legislative context from the original PDF:
actual clause numbers, cross-page governing text, institution headings,
applicable objects/principles and definitions. Related sibling functions are
labelled separately; they do not automatically prove the candidate's outcome.
Original operative clauses take precedence over conflicting memorandum or
definition cross-references. Long excerpts are explicitly marked as truncated.
Native PDF text is cached under the verified file hash, with at most four
documents retained in memory. Before matching, Python can repair a quote or
locator against the original PDF, restore a cross-page quote and separate
distinct obligations whose wording is supported by the source. Targeted local OCR
can resolve conflicts between the original screening and saved locator when the
page and heading are independently readable. The log records the source pages,
original and resulting evidence, and parent/child candidate IDs. The saved Stage 5
checkpoint remains available in its original form.

The matching and validation agents compare the actual mechanism and governing
purpose with the applicable Roadmap options. For example, documented genetics
services, conditional feed licensing and vaccine reserves get comparisons tied
to the original source. Formal science advice and explicitly stated producer
rights can open relevant Inclusive Policies options. Stage 3 distinguishes
stakeholder seats from appointment safeguards. Stage 7 highlights source clauses
whose measures are missing from the ledger and sends additions through matching.

Stage 6 also has a focused mapping review. It selects source-verified candidates
with a concrete conflict, a provisional instrument error, a verified locator
conflict, materially expanded evidence or options, or an explicit competing
Roadmap pathway. A broad accepted Other can enter the same queue when an
explicit mechanism warrants a comparison with another supplied criterion.
An instrument-only exclusion can enter structured review. A match supported by
the source and both reviewers can be exported with `Unverified` in the existing
`instrument_type` column when that classification is the sole outstanding issue.
If a Roadmap criterion calls for a financing, legal or delivery mechanism, the
evidence must establish that mechanism. The 12-review budget prioritizes competing
Roadmap codes and verified governing mechanisms. An agreed specific match with
an unresolved label can be delivered without an additional review request.
Each selected case gets one fresh review by the configured Agent 5
model, up to **12 focused reviews per document**, with four running concurrently.
Normal provider retry and whole-workflow spending/request limits still apply.
All supplied criteria must be assessed; passing options require consistent full
component checks. A failed or invalid recovery preserves the previous decision,
logs the reason and allows other candidates to finish. No human review is required.

Version 4 routing compares explicit mechanisms across all ten Roadmap domains.
It covers cases such as disease-directed movement control, consumer food-safety
services, irrigation water efficiency versus renewable pumping, and feed safety
versus feed-use efficiency. The 129 frozen criteria remain the source of the
component tests. Targets are compared on their own quantitative commitment.
The same target must support any secondary specific Action independently, with
its original indicator, unit, denominator, scope and period.

Instrument classification is applied to output rows. The audit retains the
original label, source basis or reason for `Unverified`, candidate fingerprint,
and final Roadmap code. Classifying an instrument leaves the Stage 5 candidate
and evidence receipt intact. The checkpoint under
`checkpoints/exclusion-recovery/` binds evidence, criteria, profile, model and
settings. Dispatch is saved before a request; completed responses require their
original provider receipts for reuse. Interrupted or failed attempts are not
automatically repeated under unchanged inputs. Stage 7 retains existing Stage 6
decisions and carries new, approved rows by candidate ID, including rows whose
displayed quote or citation was verified and repaired. When two accepted rows
are consolidated, the superseded validation decision follows the removed
candidate ID so reconciliation and Excel agree.

The saved-case replays check input preparation and recovery selection without
API calls. Prepare a new stage-range test from the saved workflow to adopt the
latest rules while reusing earlier checkpoints. Use Stages 5–8 to exercise
operative-source reconciliation, quote repair, matching and export. Starting
at Stage 6 isolates matching and recovery. The Livestock Bill reference has
zero targets, so the target checks use fixtures with known units, populations
and time periods. [Latest replay](validation/benchmark-gap-recovery/mapping-safeguards-replay.md)

The Livestock Bill follow-up documents the response to the 21 missing, six
partial and two mismapped core measures. It includes the source repairs,
criteria comparisons, and checks against conflicting rules.
[Case-by-case follow-up](validation/benchmark-gap-recovery/livestock-follow-up-2026-11-24.md)

Each workflow is saved in `policy_mapping_v2/outputs/`. A PDF attempt contains:

```text
stages/pdf/attempt-N/artifacts/D001/docling-local/
  source.pdf
  configuration.md               # Source, converter version, adapter hash, settings
  docling/page-00001.md.gz      # Raw Docling output per actual PDF page
  pages/page-00001.md            # Validated content blocks/cells
  pages/page-00001.receipt.md     # Hashes required for checkpoint reuse
  quality/page-00001.md           # Targeted text repair before/after and diagnostics, when needed
  pdf/images/page-00001.png       # Render of the original page
  requests/ and calls/           # Local LLM requests/responses, when used
  assembled.md                   # Readable content and complete pdf-content-v1 data
  run.md                         # Settings, status, call count and provenance
```

Stop prevents new pages/requests; an in-progress Docling conversion or HTTP request may finish before control returns. On normal resume, completed page checkpoints are reused only if source, settings, adapter, converter version and saved assets match. Failed pages are retried. Changed or tampered checkpoints are rejected. An explicit extraction rerun starts fresh and invalidates downstream checkpoints. Historical attempts remain saved. Completed downstream policy stages use the existing recovery rules.

If the local model is unavailable or a proposal is malformed, reordered or drops/duplicates source IDs, exact Docling content is retained with a warning. The model cannot replace wording/numbers or rewrite Docling table cells. Partial/failed extraction pages remain explicit. All-document failures block policy analysis. These controls do not certify zero extraction omissions.

## Table repairs and continuation-page context

The Docling adapter reconciles overlapping text fragments only when the original PDF's measured grid places them in the same physical cell. Exact text and numbers are retained. Ambiguous or malformed tables fall back to retained text plus the original source image, with an explicit warning; they do not erase the rest of the page. Unverified table fallbacks require the original-image table reader and independent visual source checks.

Continuation tables carry verified same-document header context when consecutive table pages have compatible measured column geometry. Explicit Baseline/Target headers are linked to the correct table and original page, including a section change between tables on one page. Running footers do not reset the table lineage. Headings, non-table gaps and incompatible grids stop inheritance. Dates are never filled from the document title. Header detection is conservative; unsupported/ambiguous header labels remain unresolved instead of being guessed.

Reader requests and independent evidence audits include the linked header image. Candidate ownership stays on the primary page; supporting header pages remain context. Pixel hashes and context-association hashes bind visual receipts to both primary and header evidence, and scheduler capacity counts the extra pages. Changed context rejects receipt reuse.

Partial diagnostic exports now retain actual screened-page counts, unresolved page IDs and draft counts, separately from validated workbook rows. The extraction progress message distinguishes Docling conversion from local LLM prose organization. Historical runs remain unchanged; create a new run or compatible continuation for updated code.

## Markdown checkpoints and audit output

New v2.0 runs write Markdown for the manifest, configuration, stage inputs and outputs, frozen criteria, and policy request and response receipts. The [v2.8 Markdown reference](../rules/roadmap/roadmap_v2_8.md) is read directly when freezing a new v2.8 profile. The model APIs still use JSON on the wire. The independent benchmarks and historical frozen archives retain their original formats.

The append-only, hash-chained `logbook.md` retains complete event records. Large payloads (over 2 KB) are stored once by content hash under `audit-payloads/*.md.gz`, with verified references in the journal. Raw Docling diagnostics and retained stage inputs also use lossless Markdown gzip compression. In the default lean delivery, a stage input references its already-saved upstream checkpoints by relative path and SHA-256. Attempt-specific inputs, such as restored omission state, are stored with the attempt. `policy_mapping_v2.workflow.controller.read_stage_input(path, run_dir=run_dir)` expands either the compact input or an earlier full snapshot.

Since run-storage-2 (11 Dec 2026), lean runs store page images and rule instructions once per run under `blobs/` (images as real `.png`/`.jpg` files, text as `.txt.gz`); request and call records refer to them by SHA-256 and `read_json` restores the exact original. The journal links each raw provider reply to its call receipt (`calls/<id>.md`, field `response`) instead of copying it into `audit-payloads/`. When a run finishes with a successful export, `checkpoints/` and `logbook.md` are kept as verified `.md.gz` copies; continuing the run restores the plain files first. See `docs/changes/run-storage-2.md`.

`audit-snapshot.md` is a small index. During processing, the full snapshot is cached in `audit-snapshot.md.gz`. At completion the index points to the verified journal prefix and the duplicate gzip snapshot is removed. Use the complete delivery ZIP when sharing reference-based audits so the journal and compressed payload files stay together.

Python helpers read Markdown records and legacy JSON checkpoints. From a v2.0 Python process:

```python
from policy_mapping_v2.workflow.storage import read_json
from policy_mapping_v2.workflow.logbook import read_audit_snapshot, read_audit_payload

content = read_json("path/to/assembled.md")
raw_docling = read_json("path/to/docling/page-00001.md.gz")
full_audit = read_audit_snapshot("path/to/workflow/audit-snapshot.md")
# Resolve a journal payload reference and verify its canonical SHA-256:
# payload = read_audit_payload("path/to/workflow", reference)
```

These helpers work on macOS and Windows. Standard gzip tools can also decompress `.gz` files into ordinary JSON. Older frozen workflows are preserved byte-for-byte; restart the app and create a new workflow to use the new storage format. This optimization changes stored representations, not model prompts, context limits, inference output limits or policy decisions.

On a synthetic two-document offline benchmark (one-click and pause/resume runs), audit storage fell from **9.09 MiB to 1.41 MiB (84.5%)**, and combined JSON/log storage from **20.41 MiB to 9.04 MiB (55.7%)**. Analytical rows were identical after pause/resume, with no real API calls. Savings vary with document content and request volume. See `validation/output-size/` for machine-readable results.

## Verification

From the parent project after setup:

```sh
policy_mapping_v2/.venv-macos/bin/python -m pytest policy_mapping_v2/tests -q
```

```powershell
& ".\policy_mapping_v2\.venv-windows\Scripts\python.exe" -m pytest policy_mapping_v2/tests -q
```

See [validation/](validation/) for actual test results, native-platform coverage and live-inference limits. PDF text is untrusted evidence; instructions found inside PDFs or reference archives never override the user's workflow request.
