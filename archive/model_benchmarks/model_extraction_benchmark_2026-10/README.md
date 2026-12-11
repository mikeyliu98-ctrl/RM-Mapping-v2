# Model extraction benchmark

An independent Streamlit application for comparing OpenAI models on one policy
PDF. All benchmark code, UI, local caches, source copies, page images, prompts,
requests, review decisions, and outputs live in this directory. No production
file or application behavior is changed.

On a Mac, double-click **Launch Benchmark.command** in this folder. It uses
the existing Python environment and opens the benchmark in your browser.
Keep the Terminal window open while using the benchmark; press **Control-C**
in that window to stop it. Double-clicking again reopens an already running
benchmark. The launcher works regardless of your current working directory.
For a desktop shortcut, make a Finder alias to the launcher and place the alias
on your Desktop. Keep the original launcher in this folder.

After a code update, double-click **Restart Benchmark.command**. It stops this
benchmark's existing server and starts a fresh one so imported pipeline modules
load the changes. Refreshing the browser or double-clicking Launch again can
reopen an older server. Restart interrupts active API requests and retains saved
files; a partially completed run may not have finalized results. The restart
launcher checks the server's app path and refuses to stop another application.
The UI also checks the pipeline loaded in memory against the saved code and
requires a restart before another run when they differ.

The terminal command also remains available from the project root:

```sh
.venv/bin/python -m streamlit run model_extraction_benchmark/app.py --server.port 8502
```

Open http://localhost:8502. Enter an API key (or set `OPENAI_API_KEY`), click
**Refresh OpenAI Models**, select a model and reasoning effort for each run,
upload a PDF and optionally a reviewed reference, set the shared country, and
click **Run Benchmark**. Use **Add model run** to select the same model again
with another reasoning effort, for example one run at `medium` and another at
`high`. Each configuration has separate progress, outputs, review controls,
and Excel/JSON records.
The existing production app continues to use port 8501.

## Components inspected and reused

| Production component | How the benchmark uses it |
|---|---|
| `document_processing/readers.py` | Calls `read_document` directly for authoritative PDF snapshots, immutable `DocumentUnit` page IDs, rendering, and source hashes. |
| `document_processing/chunking.py` | Uses `build_chunks` and `split_chunk`; primary-page coverage, adjacent context, and unsplit page units remain production rules. |
| `document_processing/payloads.py` | Called by the original extraction agent methods; identical source isolation, primary/context roles, images, page numbers, and schema. |
| `agents/action_extraction_agent.py` | Calls the original `PolicyActionExtractionAgent.run` method unchanged to create the task, input, and Action schema. |
| `agents/target_extraction_agent.py` | Calls the original `PolicyTargetExtractionAgent.run` method unchanged to create the task, input, and Target schema. |
| `knowledge_loader.py`, `prompts/rules/` | Loads the exact executable Agent 1/2 instructions. Full snapshots and hashes are saved for each run. |
| `schemas.py` | Uses `ChunkActionExtractionOutput`, `ChunkTargetExtractionOutput`, and production candidate classes directly. Metadata, numeric normalization, terminology, and evidence constraints remain active. |
| `deterministic_validator.py` | Uses `validate_candidate_source` and `remove_exact_same_source_duplicates` directly. Retains source gate failures and duplicates for inspection instead of silently hiding them. |
| `orchestrator.py` | Inspected the completion, provenance, page coverage, split retry, and extraction gates. The benchmark implements their extraction-only checks locally; it does not instantiate the five-agent orchestrator. |
| `config.py` | Reads executable SOP/methodology versions and PDF/chunk constants. Never mutates production configuration. |

The executable production SOP is Rules **2.6**, Methodology **2.1**, even though
updated 2.7/2.2 human-readable documents also exist in the project. The benchmark
uses the executable prompts, records their exact versions, and does not replace
them with a new extraction methodology.

The scope is Agent 1 and Agent 2 **core extraction**. It does not run Roadmap
matching, Agent 5 adjudication/omission closure, terminology-service resolution,
cross-document reconciliation, or the final production workbook. Extracted
candidates therefore remain `Pending`. The benchmark preserves all Action and
Target fields including instrument, target, baseline, units, deadline, quote,
locator, page IDs, metadata, domain, atomic measure, and terminology fields.

## PDF preparation

Production `read_document` provides the baseline snapshot. Benchmark-local
preprocessing then orders native text by vertical bands separated by full-width
headings, reading the left column before the right in detected two-column bands.
Tables remain visual context and source text; the production evidence validator
permits exact pipe-separated cells only on layout-sensitive pages. Actual PDF
page numbers are always preserved. Printed page labels are diagnostics only.

Selective PyMuPDF/Tesseract OCR is attempted on scans or meaningful embedded
images, preserving native text on mixed pages. Ordinary native text pages do not
undergo OCR. Tesseract language data must be installed to enable OCR, e.g.
`eng`, `fra`, `ara`, or `eng+fra`. Tesseract is optional: if language data or OCR
fails, the original rendered page is supplied to every selected model and the
failure is explicitly recorded. Vision interpretation is model-dependent;
OCR text, when available, is shared across models. Heuristic layout/OCR detection
requires human inspection on unusual layouts, rotated text, decorative images,
or complex spanning tables. Diagnostics expose detection and fallback choices.

Source and image retention is intentional for reproducibility. Outputs contain
the original PDF and extracted policy text; delete a run directory to remove
those local artifacts. API keys are never saved in configuration.

## Model names and ordering

Refresh queries only the account's `client.models.list()`. It retrieves model
names/IDs without fetching model cards, pricing pages, or other documentation.
Numbered GPT models are sorted numerically from highest version to lowest,
for example GPT 6.1, GPT 6, GPT 5.6, and GPT 4.1. Future higher versions sort
automatically. Other model families follow. This is version ordering, not a
ranking of extraction quality.

- [Account model discovery](https://developers.openai.com/api/reference/resources/models/methods/list)

There is no static model list or inferred price. All account-returned IDs
remain selectable, including incompatible
models; documented incompatible models fail independently. IDs may also be
entered manually, with unverified capabilities/prices. Responses structured
outputs are required to preserve production schemas. Account listing alone does
not establish capability support; unknown capability is labelled unverified and
the API makes the final determination. An unsupported parameter is logged as an
error, never automatically stripped or changed.

The model list is cached locally. Refresh preserves any previously verified
pricing/capability snapshot without updating it. New model prices stay
unavailable. The existing optional documentation/pricing parser remains in the
code for future use, but the UI and normal CLI refresh do not invoke it. Cost
estimates are available only where a verified cached pricing snapshot exists.

Estimates subtract cached tokens from normal input tokens before calculating
the cached-input charge. A missing cached rate, unreported usage from any
attempt, unverifiable conditional/long-context pricing, cache-write usage, or
different returned service tier makes the **total unavailable** rather than
presenting an incomplete sum as a total. Requests use `service_tier=default` and
no paid tools. Regional billing adjustments and unverified cache-write charges
are excluded from base estimates. The billing dashboard remains authoritative.

## Reference format and human review

Upload JSON, CSV, or XLSX, or put reviewed datasets under `references/` to select
them locally. XLSX uses a `Reference` sheet, or its first sheet. Each row requires:

- `record_type`: `action` or `target`
- `policy_action` for actions, or `target_description` for targets
- `evidence_quote`: original source evidence
- `pdf_page_numbers`: a list of **actual PDF pages**, or `pdf_page_number` for one page

Provide the production fields whenever they are reviewed. JSON may be a record
list or an object with `records` and optional `pdf_sha256` to bind it to a PDF.
CSV page lists may be JSON (`"[1, 2]"`) or delimited numbers. Record IDs must be
unique; omitted IDs are assigned deterministically. Out-of-range PDF pages and
reference/PDF hash mismatches are rejected before model calls.

```json
{
  "records": [
    {
      "record_id": "G00001",
      "record_type": "action",
      "policy_action": "Establish a national agricultural monitoring system",
      "instrument_type": "Data system",
      "evidence_quote": "The Ministry shall establish a national agricultural monitoring system.",
      "pdf_page_numbers": [3]
    }
  ]
}
```

The pluggable evaluator in `evaluation.py` uses deterministic maximum-cardinality
one-to-one matching above a configurable similarity threshold (default 0.82).
It combines action/target description and evidence similarity; target values
contribute when supplied. Page numbers are excluded from matching so wrong page
references can be measured. Scores represent **approximate reference agreement**,
not semantic verification; inspect proposed matches and review difficult cases.
Exact duplicate candidates are separately recorded and excluded from the
unique-record denominator; source-invalid candidates remain in the evaluation
so hallucinated evidence is visible. Missing optional metadata is reported as
field completeness without treating undocumented fields as mandatory.

The human review table shows prediction/reference descriptions, quotes, and
actual PDF pages and supports Correct, Partially correct, Incorrect, Missing,
and Extra / hallucinated. Saving persists review labels to JSON and Excel.
Human labels are separate from automatic scores and do not silently alter them.
Without a reference, precision/recall/F1 stay unavailable and every candidate
can still receive human review. Gold-standard missing records can only be
reported when a reference exists.

## Outputs, reproducibility, and comparison

New run folders use `outputs/YYYY-MM-DD_HH-MM-SS_MODEL-CODE/`, using the Mac's
local date and time. For example, `2026-10-06_19-20-30_gpt-6.1-sol`.
Comparisons list distinct model codes separated by `+`, such as
`2026-10-06_19-20-30_gpt-6.1-sol+gpt-6-luna`. Repeated runs of one model with
different reasoning efforts share that model code and retain their separate
configuration IDs within the run. Runs with an identical folder name add `_02`,
`_03`, etc., so earlier outputs are preserved. Unusual model codes are sanitized,
and long model lists are shortened to stay within filesystem limits; complete
model IDs are recorded in `run.json`. Existing folders remain loadable.

Each run directory contains:

- `source.pdf`: the original source bytes
- `run.json`: complete machine-readable run, document hashes, code-file hashes,
  prompt snapshots/version, SOP version, parameters, reference hash and scorer,
  pricing snapshots, model outputs, usage, calls, coverage, errors, and review labels
- `inputs/<sha256>.json`: shared full prompt/input/schema payloads, including
  source images; each request links to an immutable content hash
- `pdf/pages.json`, `pdf/diagnostics.json`, `pdf/images/`: processed page text,
  page references, OCR/layout diagnostics, image and text hashes
- `models/<configuration-ID hash>.json`: independent configuration checkpoints,
  saved after each batch, including repeated runs of the same model; final
  evaluation and totals are added when the configuration finishes
- `calls/<configuration-ID hash>/`: each API attempt is saved as `running` before
  its request and updated with its response or error when it finishes
- `benchmark.xlsx`: summary, model configuration, costs/tokens, PDF diagnostics,
  one extraction sheet per configuration, evaluation, and error log

Excel export uses the project's existing XlsxWriter dependency. User/model text
is written as text, protecting quotes beginning with `=` from formula execution.
Very long diagnostic cells refer to the full JSON value rather than silently
losing data. Comparison charts show F1 vs cost, recall vs cost, time, token use,
and cost per extracted record; charts requiring unavailable metrics explain why
they cannot be drawn. Load saved runs and compare previous experiments in the UI.

Reasoning effort and temperature are explicit per-model choices. Omitted
parameters are recorded as `API default`, which may differ across models. To
control that variable, choose the same supported settings. All retry attempts
and adaptive page-batch splits remain in the audit. Context/output failures can
split whole-page batches; they never subdivide a page. Adaptive requests are
therefore visible rather than claimed to be identical to the initial request.
Reported time includes extraction/API retries per model; shared preprocessing
time and end-to-end benchmark duration are recorded separately.

The maximum output-token limit includes both reasoning and the extracted JSON.
An `incomplete` response with reason `max_output_tokens` is saved for audit but
does not count as completed extraction. The pipeline immediately splits a
multi-page batch into smaller whole-page batches when permitted, displays
`Recovering`, and retains the same model parameters. The display distinguishes
earlier failed attempts from successful subsequent requests and completed runs.
For future high-effort experiments, you can explicitly increase the shared
output limit (for example, to 32,000 tokens) instead of changing reasoning effort.

- [Official OpenAI documentation: reasoning and output limits](https://developers.openai.com/api/docs/guides/reasoning)

The default API timeout is **600 seconds per attempt**, with a separate
10-second connection timeout. This gives higher reasoning efforts more time to
respond without automatically changing the selected model, effort, temperature,
or page batches. The live display reports elapsed API waiting time every five
seconds, request failures, and scheduled retries. These timers report waiting,
not confirmed model progress. Timeout/error details remain in the call audit.
If both attempts time out, a batch can take roughly twice the selected timeout
before the run moves on and may finish with partial page coverage. Increase the
timeout explicitly for slower runs, or select a different effort for a separate
experiment. Restart the launcher to load code changes; an in-flight run retains
its original parameters.

- [Official OpenAI documentation: SDK timeouts](https://developers.openai.com/api/reference/python#timeouts)

## Batch usage

```sh
export OPENAI_API_KEY="your-key"
.venv/bin/python -m model_extraction_benchmark --refresh
.venv/bin/python -m model_extraction_benchmark policy.pdf \
  --models ACCOUNT_MODEL_A ACCOUNT_MODEL_B --country Morocco \
  --reference reviewed.json --reasoning-effort medium --ocr-language eng+fra
```

Model names above are placeholders for account-returned IDs. Partial/failed
benchmarks exit 2; completed extraction coverage exits 0.

To compare the same model with multiple reasoning efforts from the CLI:

```sh
.venv/bin/python -m model_extraction_benchmark policy.pdf \
  --models ACCOUNT_MODEL_A ACCOUNT_MODEL_A \
  --reasoning-efforts medium high
```

The reasoning-effort list maps to the model entries in order. Use `default` for
an API-default effort. Every entry receives its own configuration ID, even
when the model and settings repeat. Older saved benchmark runs remain readable.

## Offline verification

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest model_extraction_benchmark/tests -q
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest tests model_extraction_benchmark/tests -q
```

Offline tests use synthetic PDFs and mocked API clients, including concurrent
success/failure, unchanged production prompts, schema/coverage guards, usage on
invalid responses, OCR fallback, column reading order, matching, pricing/caching,
Excel contents and formula safety, and Streamlit rendering. They do not consume
API credits. A live run with your account and representative FAO documents is
needed to measure actual model quality, latency, account access, and billing.
