# Local PDF content extraction · 2.0.0

This is an isolated, local PDF testing pipeline and an optional PDF backend for the controlled Roadmap workflow. It extracts content only. It performs no policy-action extraction, target identification, Roadmap matching or policy interpretation.

## What changed after reviewing the shared conversation

The existing Windows setup already has llama.cpp, Qwen3.6-35B-A3B Q4_K_M, and working RapidOCR. Reinstalling Torch or downloading another model is unnecessary for this pipeline. The important gaps were duplicated full-page OCR, discarded OCR coordinates, lost table/chart relationships, unbounded copy-through generation, mismatched reference PDFs, and ambiguous package versions/commands.

The new sequence is:

1. Python reads native text, measures layout and renders source images locally. Actual PDF page numbers and printed labels stay separate.
2. RapidOCR recognizes scans once, and qualifies embedded pictures by a complete sentence or table/chart data. Text, polygons, confidence, scale and crop offsets are retained. OCR model files must already exist; missing files produce a recorded failure without a download.
3. Measured native/raster lines define table cells and rectangular merged spans. Header semantics are retained when supplied by native table evidence; raster geometry alone does not invent headings.
4. Reliable native content and measured table cells bypass Qwen. Other OCR text can be sent to the local model in small, tokenizer-measured batches. Qwen proposes source IDs and structure; it cannot replace wording or numbers. The model's thinking is off by default and can be enabled explicitly.
5. Python assembles every retained source atom, restoring anything the model did not mention. Unknown IDs, duplicate use and cross-column prose grouping are rejected. Source preservation proves preservation of recognized evidence; it does **not** prove OCR saw every word.
6. Every page is checkpointed. JSON is authoritative; Markdown, plain text, Excel, original images and raw OCR/model receipts remain inspectable. Unreadable pages and uncertain associations remain explicit, with no human-review gate and no cloud fallback.

## Laptop settings

The shared setup has 32 GB RAM, an RTX A1000 with 6 GB VRAM, and a working server at `http://127.0.0.1:8080` using `-ngl 4 -c 2048 -np 1`. Start with **one inference slot**, **two preparation workers**, 2048 context tokens and 512 output tokens. OCR runs on CPU to avoid competing with Qwen for VRAM. Documents queue locally; cloud settings for 100 pages or 200 documents do not become 100 simultaneous requests to this laptop.

This pipeline does not change or launch llama.cpp. Keep the existing working server command. The saved 6–9 tokens/second observations are not a controlled GPU benchmark; measure a fixed PDF, prompt, model and settings on the laptop before changing GPU offload or models.

This configuration uses a **text-only** Qwen endpoint. It receives recognized text and coordinates, not PDF bytes or page images. RapidOCR and Python handle image recognition and measured table topology. No vision projector was established in the shared setup. Adding a vision model later would be a different preparation/model experiment.

## Windows: open the webpage

Extract the portable ZIP to a **new folder**, then open that folder in VS Code. Avoid overlaying an older offline-extraction package. From that folder in PowerShell:

```powershell
& ".\local_pdf_extraction\Launch Local PDF.cmd"
```

The launcher prefers `%USERPROFILE%\offline-llm\.venv\Scripts\python.exe`, then a project Windows environment, then `python`. It prints **local-pdf-extraction 2.0.0** and automatically opens **http://localhost:8505/**. Repeating it opens the existing healthy webpage. It does not start the model server.

If dependencies are missing, explicitly install into that environment:

```powershell
& ".\local_pdf_extraction\Launch Local PDF.cmd" --setup
```

This setup step uses pip/network access. It does not download Qwen or start document processing. You may set `LOCAL_PDF_PYTHON` to a different Python executable before launch. Python 3.12+ is required; use wheels available for your interpreter/Windows combination. Mac validation used Python 3.12; Windows Python 3.14 and GPU performance need a laptop smoke test.

## CLI: test each part separately

Use the same Python environment as RapidOCR:

```powershell
$pdfPython = "$HOME\offline-llm\.venv\Scripts\python.exe"
& $pdfPython -m local_pdf_extraction --version
& $pdfPython -m local_pdf_extraction preflight
& $pdfPython -m local_pdf_extraction samples --out ".\samples"
& $pdfPython -m local_pdf_extraction ocr --pdf ".\samples\scanned_ocr_benchmark.pdf" --out ".\results\ocr-only"
& $pdfPython -m local_pdf_extraction extract --pdf ".\samples\scanned_ocr_benchmark.pdf" --out ".\results\qwen-local"
& $pdfPython -m local_pdf_extraction compare --first ".\results\ocr-only\assembled.json" --second ".\results\qwen-local\assembled.json" --out ".\results\comparison"
```

`preflight` reports the loaded package path, loaded model ID, server properties, context and installed ONNX model hashes. It tests `/health`, `/v1/models`, `/props`, `/apply-template` and `/tokenize`. It does not infer from a document. If ONNX files are elsewhere, pass `--det-model`, `--cls-model`, `--rec-model` with their paths. The same settings are available in the webpage. The configured models must match RapidOCR's recognition language/dictionary; language coverage is not inferred from an English sample.

Extraction flags include `--start-page`, `--max-pages`, `--preparation-workers 1`, `--context-tokens`, `--max-output-tokens`, `--timeout`, `--thinking`, `--no-ocr` and `--structure-all`. The default native shortcut measures local extraction, not Qwen quality. Use `--structure-all` on both comparison runs when deliberately testing model structure decisions on native pages.

The actual tokenizer measures each request after chat-template rendering. Output and safety tokens are reserved before dispatch. Oversize work is split, never silently truncated. A single oversize source atom remains in Python output with a diagnostic. A truncated model response is rejected while recognized text is preserved. Small output limits or thinking can increase incomplete structure responses; the receipts expose this.

Run the same command/output folder again to reuse matching pages. Source, settings, code, dependencies, OCR model files and saved image/page hashes must match. For an explicit retry of partial pages, add `--retry-incomplete`; older page versions and model receipts remain saved. Use a new folder after changing code/settings. Pages outside a selected range are explicitly listed as not extracted.

## Tables and charts

Ruled tables use detected cell boundaries; rectangular missing internal borders can indicate merged cells. Borderless or ambiguous tables may receive source-ID proposals from Qwen, clearly labelled unverified; keep the original image for downstream visual reading. The model cannot turn an uncertain association into a verified fact.

For simple filled bar charts, Python can create a table when each measured bar has **one explicitly printed value above it and one unique label below it**. The synthetic chart verifies 2023/42%, 2024/51%, 2025/62%. Bar heights never become estimated values. Grouped bars, ambiguous labels, unlabeled plots and other chart types retain source images and recognized labels; arbitrary charts are **not** claimed to be solved by this text-only model. Unresolved chart evidence is marked mandatory for the later policy-stage visual reader.

Full-page scans are OCRed once; their embedded scan is not OCRed again. Graphic bars recognized as oversized underscore boxes are removed only with measured bar-overlap evidence. Their raw OCR records and filtering reasons remain saved. Same text in different rows/columns is retained; deduplication requires matching text and physical overlap.

## Outputs and logbook

Each output folder contains:

- `assembled.json` and `document.json`: the shared **pdf-content-v1** schema, document/page/block hierarchy and structured table cells.
- `assembled.md`, `extracted_text.txt`, `content_comparison.xlsx`, `ocr_lines.csv`.
- `source.pdf`, `pdf/images/`: exact PDF plus normalized source renders/crops.
- `configuration.json`, `run.json`: hashes, versions, settings, dependencies, actual model identity/server properties, OCR weights, durations and inference count. The endpoint-reported GGUF filename is recorded; the GGUF file itself is not cryptographically verified by the HTTP client.
- `prepared/`, `pages/`, `diagnostics/`, `history/`: measured evidence, page checkpoints, conservation proofs and prior partial pages.
- `requests/`, `calls/`, `local-http.jsonl`: exact inference requests, raw responses, token usage/timing/failures, and metadata for auxiliary local HTTP calls.

API-provider cost is zero in this backend; electricity/hardware cost is not measured. The client accepts loopback HTTP only, does not inherit HTTP proxies or follow redirects, and never falls back to OpenAI/Claude. OCR weights are checked before engine construction and ONNX Runtime telemetry is disabled after import. For an enforced air-gapped environment, also use operating-system network controls.

## Comparison and references

Comparison requires the **same original PDF SHA-256 and page count**. A native PDF and a scan of its visible page have different hashes and cannot be directly scored as the same source. Paired synthetic `.expected.json` files document each source's known values; they are not human-reviewed production references.

Text differences use token/numeric inventories, reading-order agreement, actual-page references and structured cell position/text/span agreement. Block counts are not completeness scores. Comparisons are labelled pipeline comparisons: differing prompts, OCR or preparation cannot establish a model-only winner.

For an optional reviewed canonical reference, use `compare ... --reference`, with the reference as `--second`. A sibling `<reference-stem>.review.json` may contain `{"pdf_sha256":"<same source hash>","human_reviewed":true}`. This records the supplied human-review claim; reference quality still requires checking the PDF.

## Roadmap workflow integration

In the full project, open the controlled workflow on **8504**, choose **Upload PDFs → PDF extraction engine → Local Qwen + RapidOCR**, then create the workflow. Run the PDF stage separately without cloud credentials, or run the full chain with the separately configured policy API credentials and cost confirmation. Native source images, table cells, actual page references and diagnostics use the existing frozen handoff.

Local documents and inference queue through one slot, with 1–2 local preparation processes. Later policy actions/targets can still use the workflow's existing concurrency and stronger visual models. Local receipts link into the full workflow journal; they do not consume the paid API budget. Completed local documents and source-bound page checkpoints can be reused after interruption. Explicitly rerunning a completed stage creates a new attempt and invalidates downstream work.

New workflows automatically use the latest bundled **2.7** rules; saved workflows retain their frozen rules. All eight stages now have progress blocks and per-document page views. A successful API response stays yellow until its stage work/checkpoint is saved. Green indicates saved stage work, not proof of extraction accuracy.

The portable local ZIP contains the content extractor and required shared schema/layout code, **not** the full policy application, model weights, environments, keys or private PDFs. Full Roadmap integration remains in this project.

## Verification

```powershell
& $pdfPython -m local_pdf_extraction.verify_samples --out ".\results\synthetic-verification"
```

This uses real installed RapidOCR on the scanned fixture and Python on the native fixture, with no LLM inference. It checks exact printed chart pairs, table values, page references, one-pass scan OCR and source conservation. `validation/2026_10_28/verification.json` records the development check. Unit/integration tests also exercise a simulated llama.cpp server, context splitting, truncation, failure recovery, source-bound resume, workflow handoff and all-stage progress. Synthetic success is not a claim of perfect general OCR or a live Windows/Qwen test.

API/configuration references: [llama.cpp server](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md), [RapidOCR](https://github.com/RapidAI/RapidOCR).
