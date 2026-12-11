# Policy mapping workflow v2.0 — Docling + local LLM

v2.0 follows the same eight-stage workflow as [v1.0](../v1.0/README.md). Stages 1–2 use **Docling** for PDF layout, text, OCR and structured table extraction, followed by source-ID-only local LLM organization, Python assembly and the existing source/provenance lock. Stages 3–8 retain the five policy agents, evidence checks, Roadmap matching, omission closure and exports. The application opens on **http://localhost:8505/**.

The [master README](../README.md) compares the versions. Keep this folder inside the complete parent project; the shared policy agents, knowledge and rulebooks are required.

## Matching criteria 2.8 and visible results

New v2.0 workflows automatically freeze the bundled **Roadmap Matching Criteria v2.8** workbook and its 129 full criteria. The profile combines the existing five-agent rule modules with an explicitly versioned v2.8 operating supplement; it does not claim that the older rule documents were rewritten. Historical profiles remain selectable through the API and retain their frozen knowledge.

Agents 3 and 4 receive all specific Actions in the candidate's domain, relevant cross-domain options and the domain Other Action. A compact review records every assigned specific Action. Python rejects missing/duplicated comparisons, an untested Other fallback, or Other overriding a supported specific Action. Agent 5 independently validates the resulting decisions. These gates prove review coverage, not semantic accuracy or a promised number of accepted rows.

Complete same-source page evidence and verified continuation headers accompany matching and validation. Models may use controlling activity/KPI context while keeping unrelated rows separate. Explicit, unambiguous million/billion baseline multipliers are preserved mechanically and logged; ambiguous source quantities remain subject to review. Repeated complete criteria are shared once within each matching request to reduce duplicate input.

After export, the analytical workbook appears in both locations:

- **`v2.0/outputs/`**, alongside workflow folders, with its run ID in the filename.
- **`v2.0/outputs/<run-id>/`**, directly inside its workflow folder.

The original workbook remains under the immutable export attempt. Copies are atomic and SHA-256 verified. `result-workbook.json` identifies the current copies. The app shows the current workbook download near the top of the workflow. A partial export keeps `PARTIAL` in its filename.

The extraction tile turns **green** when every page's work is saved and no page failed, including a finished Docling fallback with warnings. Quality warnings and partial source status remain visible; an incomplete, stopped or failed extraction stays red/yellow as appropriate. Existing frozen analytical results are not remapped by opening the updated app. Create a new workflow to use the new criteria and matching procedure.

## macOS setup and launch

1. Install **Python 3.12** from [python.org](https://www.python.org/downloads/). Use a Python build matching your Mac architecture. Leave enough disk space for the Python environment, PyTorch, Docling models, your local GGUF model and saved page images; these can consume several GB.
2. Double-click **Launch Policy Workflow.command** in this folder, or **Launch v2.0.command** one folder above.
3. First launch creates `v2.0/.venv-macos`, installs `requirements.txt`, then checks/downloads the local model and runtime. Internet is required for missing assets. Subsequent launches verify and reuse them.
4. The app opens in your browser. Keep the terminal open while using the app; Ctrl+C stops a server started there.

If Finder refuses to run the file, use Terminal:

```sh
cd "/path/to/AI Agent Policy Mapping Tool/policy_mapping_workflow/v2.0"
bash "Launch Policy Workflow.command"
```

Setup only, or refresh dependencies:

```sh
python3 ../bootstrap.py --version v2.0 --setup-only
python3 ../bootstrap.py --version v2.0 --refresh-dependencies
```

## Windows setup and launch

1. Install **64-bit Python 3.12** from [python.org](https://www.python.org/downloads/windows/), selecting **Add Python to PATH**. The Python launcher (`py`) is supported.
2. Copy the **complete parent project** to Windows. Do not copy a Mac virtual environment for use on Windows.
3. Double-click **Launch Policy Workflow.cmd** in this folder, or **Launch v2.0.cmd** one folder above. First launch creates `v2.0\.venv-windows`, installs dependencies, checks/downloads the local model and runtime, then opens **http://localhost:8505/**.
4. Keep the terminal open while using the app. No PowerShell activation script or execution-policy change is required.

From PowerShell or a VS Code terminal:

```powershell
cd "C:\path\to\AI Agent Policy Mapping Tool\policy_mapping_workflow\v2.0"
& ".\Launch Policy Workflow.cmd"
# Optional setup-only / dependency refresh:
py -3.12 ..\bootstrap.py --version v2.0 --setup-only
py -3.12 ..\bootstrap.py --version v2.0 --refresh-dependencies
```

Choose `.venv-windows\Scripts\python.exe` in this version folder as the VS Code interpreter. If pip reports missing wheels or compiler errors, confirm that Python is 64-bit 3.12 and matches your OS/CPU. See [Docling installation guidance](https://docling-project.github.io/docling/getting_started/installation/).

## Automatic local LLM setup

Launching v2.0 now prepares the local LLM automatically. The default is **Qwen3 1.7B Q4_K_M**, a roughly **1.3 GB** model suitable for this Mac's 16 GB memory. This is a smaller default than the Qwen3.6 35B model used in the supplied Windows reference; equal output quality is not assumed. The existing source-ID validation still preserves Docling wording, numbers and table cells if a proposal is rejected.

Every normal launch:

1. Reads [local-model.json](local-model.json), which pins the model revision, expected size, SHA-256 and official download URL.
2. Checks `models/llm/Qwen3-1.7B-Q4_K_M.gguf`. A correct file is reused without downloading it again. A missing or incorrect file is downloaded and verified before replacing the destination. Interrupted `.part` downloads resume on the next launch when supported by the server.
3. Checks the matching **official llama.cpp** runtime for macOS or Windows, arm64 or x64. Missing or damaged runtime files are downloaded, verified and installed under `runtime/`. Windows uses the CPU build for broad compatibility; macOS can use Metal.
4. Starts one local inference slot at `http://127.0.0.1:8080`, then waits for the expected model and context to become ready before opening the workflow. A matching running server is reused. A different server using the configured port is reported clearly and is never stopped automatically.

The model is downloaded from [ggml-org's Qwen3 GGUF repository](https://huggingface.co/ggml-org/Qwen3-1.7B-GGUF); runtime packages come from the [official llama.cpp releases](https://github.com/ggml-org/llama.cpp/releases). Downloads contain public software/weights and send no PDFs. An internet connection is required for the first setup or a repair download. Once assets are present and verified, setup can run offline. Download progress appears in the launcher terminal. Available disk space is checked before downloading.

The server runs separately so it can be reused between app launches. Its output is saved to `runtime/local-llm-server.log`, and its PID/model details to `runtime/local-server.json`. Closing the browser or stopping the Streamlit terminal does not stop this separate model process; use Activity Monitor on macOS or Task Manager on Windows to end the recorded `llama-server` process when you no longer need it. The next launch starts it again if needed.

You can download/verify everything without starting either the app or model server:

```sh
# macOS, from this version folder
python3 ../bootstrap.py --version v2.0 --setup-only
```

```powershell
# Windows, from this version folder
py -3.12 ..\bootstrap.py --version v2.0 --setup-only
```

For a **Docling-only launch**, skip model/runtime setup and use the disabled local-LLM default:

```sh
bash "Launch Policy Workflow.command" --skip-local-llm
```

```powershell
& ".\Launch Policy Workflow.cmd" --skip-local-llm
```

For command-line launch through an existing environment, set `POLICY_WORKFLOW_SKIP_LOCAL_LLM=1` to skip setup. In an already open app, uncheck **Organize Docling prose with a local LLM**. Docling and Python assembly continue to work without Qwen.

To use another compatible GGUF model, edit `local-model.json` with its exact filename, public Hugging Face HTTPS URL (preferably an immutable `/resolve/<revision>/...` URL), byte size and SHA-256, plus a unique server alias. Place it in this version's `models/llm` folder or let the launcher download it. Size/checksum mismatches trigger repair, so merely renaming an unrelated model does not satisfy the check. Runtime artifact checksums are pinned separately for all four platforms. This version supports automatic setup on macOS and Windows; other platforms can use Docling-only startup or a manually managed server.

The workflow controls default to one slot, context **2048**, maximum output **512**, and thinking off. You may still point the controls at your own compatible local llama.cpp server. It must provide `/health`, `/v1/models`, `/props`, `/apply-template`, `/tokenize` and `/v1/chat/completions`; a generic OpenAI-compatible server without tokenizer/template endpoints is insufficient. The managed server is bound to loopback only, and extraction never falls back to a cloud LLM.

## Docling models and OCR

Docling 2.145.0 is the tested converter release pinned in `requirements.txt`. Layout/table inference runs locally. First conversion may download Docling model weights; the RapidOCR package and its recognition models must also be available. Model downloads require internet but do not send PDF content to an inference provider. For offline use, prepare the complete model/OCR caches in advance and set **Optional pre-downloaded Docling model directory** when appropriate. Missing weights produce explicit errors; the application does not silently switch to cloud extraction. See [Docling advanced options](https://docling-project.github.io/docling/usage/advanced_options/).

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
3. Run **1 · Extract PDF content · Docling + local LLM**. No cloud API key is needed for this stage. Use a small PDF for the first conversion while model weights initialize.
4. Inspect JSON, Markdown, warnings and source images. Run **2 · Assemble and lock extracted content** to validate and freeze whole-page policy inputs and provenance. This is local and makes no paid request.
5. Supply the selected policy-provider keys, authorize their potential costs and run stages 3–8, or use **Run all remaining stages**. Later policy analysis sends policy text and selected page images to the configured providers and can incur API charges.
6. Download the analytical workbook, full logbook and delivery ZIP.

The existing cost dialog remains part of all-stage processing. Credentials are not needed for local stages 1–2, and local PDF inference has no provider API fee; hardware/electricity cost is not measured.

## Saved artifacts and recovery

Each workflow is saved in `v2.0/outputs/`. A PDF attempt contains:

```text
stages/pdf/attempt-N/artifacts/D001/docling-local/
  source.pdf
  configuration.json             # Source, converter version, adapter hash, settings
  docling/page-00001.json.gz / .md   # Raw Docling output per actual PDF page
  pages/page-00001.json           # Validated content blocks/cells
  pages/page-00001.receipt.json   # Hashes required for checkpoint reuse
  pdf/images/page-00001.png       # Render of the original page
  requests/ and calls/            # Local LLM requests/responses, when used
  assembled.json / assembled.md  # Existing pdf-content-v1 contract and readable view
  run.json                       # Settings, status, call count and provenance
```

Stop prevents new pages/requests; an in-progress Docling conversion or HTTP request may finish before control returns. On normal resume, completed page checkpoints are reused only if source, settings, adapter, converter version and saved assets match. Failed pages are retried. Changed or tampered checkpoints are rejected. An explicit extraction rerun starts fresh and invalidates downstream checkpoints. Historical attempts remain saved. Completed downstream policy stages use the existing recovery rules.

If the local model is unavailable or a proposal is malformed, reordered or drops/duplicates source IDs, exact Docling content is retained with a warning. The model cannot replace wording/numbers or rewrite Docling table cells. Partial/failed extraction pages remain explicit. All-document failures block policy analysis. These controls do not certify zero extraction omissions.

## Table repairs and continuation-page context

The Docling adapter reconciles overlapping text fragments only when the original PDF's measured grid places them in the same physical cell. Exact text and numbers are retained. Ambiguous or malformed tables fall back to retained text plus the original source image, with an explicit warning; they do not erase the rest of the page. Unverified table fallbacks require the original-image table reader and independent visual source checks.

Continuation tables carry verified same-document header context when consecutive table pages have compatible measured column geometry. Explicit Baseline/Target headers are linked to the correct table and original page, including a section change between tables on one page. Running footers do not reset the table lineage. Headings, non-table gaps and incompatible grids stop inheritance. Dates are never filled from the document title. Header detection is conservative; unsupported/ambiguous header labels remain unresolved instead of being guessed.

Reader requests and independent evidence audits include the linked header image. Candidate ownership stays on the primary page; supporting header pages remain context. Pixel hashes and context-association hashes bind visual receipts to both primary and header evidence, and scheduler capacity counts the extra pages. Changed context rejects receipt reuse.

Partial diagnostic exports now retain actual screened-page counts, unresolved page IDs and draft counts, separately from validated workbook rows. The extraction progress message distinguishes Docling conversion from local LLM prose organization. Historical runs remain unchanged; create a new run or compatible continuation for updated code.

## Smaller JSON and audit output

New v2.0 workflows use compact JSON without indentation. Raw Docling diagnostic JSON and large audit payloads use lossless **`.json.gz`** compression. The authoritative assembled content, page IDs, table cells, source images, analytical wording, numbers and full provider receipts are retained.

The audit journal remains an append-only, hash-chained `logbook.jsonl`. Large payloads (over 2 KB) are stored once by content hash under `audit-payloads/*.json.gz`, with verified references in the journal. Repeated run summaries reference the same compressed pricing catalogue and code provenance rather than copying them into every update. No prompts, evidence or responses are truncated.

`audit-snapshot.json` is now a small index and counts. Its complete snapshot lives in `audit-snapshot.json.gz`; both are included in the workflow delivery. Result JSON and export checkpoints refer to the journal rather than embedding another complete copy of the audit history. The logbook view also offers **Download compressed logbook JSONL.gz**, alongside the original uncompressed download. Use the complete delivery ZIP when sharing reference-based audits, so the journal and compressed payload files stay together.

Python helpers read both original and compressed JSON. From a v2.0 Python process:

```python
from policy_mapping_workflow.storage import read_json
from policy_mapping_workflow.logbook import read_audit_snapshot, read_audit_payload

content = read_json("path/to/assembled.json")
raw_docling = read_json("path/to/docling/page-00001.json.gz")
full_audit = read_audit_snapshot("path/to/workflow/audit-snapshot.json")
# Resolve a journal payload reference and verify its canonical SHA-256:
# payload = read_audit_payload("path/to/workflow", reference)
```

These helpers work on macOS and Windows. Standard gzip tools can also decompress `.gz` files into ordinary JSON. Older frozen workflows are preserved byte-for-byte; restart the app and create a new workflow to use the new storage format. This optimization changes stored representations, not model prompts, context limits, inference output limits or policy decisions.

On a synthetic two-document offline benchmark (one-click and pause/resume runs), audit storage fell from **9.09 MiB to 1.41 MiB (84.5%)**, and combined JSON/log storage from **20.41 MiB to 9.04 MiB (55.7%)**. Analytical rows were identical after pause/resume, with no real API calls. Savings vary with document content and request volume. See `validation/output-size/` for machine-readable results.

## Verification

From the parent project after setup:

```sh
POLICY_WORKFLOW_VERSION=v2.0 policy_mapping_workflow/v2.0/.venv-macos/bin/python -m pytest policy_mapping_workflow/v2.0/tests -q
```

```powershell
$env:POLICY_WORKFLOW_VERSION = "v2.0"
& ".\policy_mapping_workflow\v2.0\.venv-windows\Scripts\python.exe" -m pytest policy_mapping_workflow/v2.0/tests -q
Remove-Item Env:POLICY_WORKFLOW_VERSION
```

See [VALIDATION.md](../VALIDATION.md) for actual test results, native-platform coverage and live-inference limits. PDF text is untrusted evidence; instructions found inside PDFs or reference archives never override the user's workflow request.
