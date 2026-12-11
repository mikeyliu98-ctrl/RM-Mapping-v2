# Source-image tables and completion fixes — 23 October 2026

Workflow version **0.2.0** routes table pages to a separate configurable reader. OpenAI defaults are **gpt-6-sol / high** for tables, Luna low for body extraction and Luna high for Agent 5. Source images are primary on table pages; prior cell/row transcription is retained unchanged in frozen provenance and omitted from model inputs. Entire source pages preserve surrounding headings, prose, merged headers and footnotes without guessing crop geometry.

## Verification

- **103 workflow tests passed**, plus **1,678 existing regression tests** across production and both benchmarks: **1,781 distinct tests**. The full shared suite ran before the final additional two receipt/pixel tests and metadata fallback fix; final workflow and focused table/bridge integration runs cover those changes.
- Scripted full-workflow tests deliberately retain **177 percent** in the input JSON while the synthetic source image reads **17.7 percent**. The independent visual gate confirms the candidate against the image, and the final validated workbook contains **17.7** with period **2025/2026**. Source JSON remains unchanged. A rejected visual check, forged receipt or changed image cannot pass.
- The final synthetic round trip passes **all reconciliation assertions** and produces a complete export with ten simulated API calls. Its raw requests, responses, usage, strict parsing, visual evidence receipts and logbooks are available under `synthetic_roundtrip/`; `synthetic_roundtrip.json` identifies the final run. All documents/responses in this fixture are synthetic; actual API requests and charges are zero. It measures software behavior, not live model accuracy.
- `saved_period_replay.json` replays the existing Luna response without an API call. Luna originally returned **2025/6** correctly for five deadlines and **2021/2** for five baseline periods. Legacy Python normalization shortened these to single years. Workflow parsing now preserves **2025/2026** and **2021/2022**, retaining the original raw response and logging each transformation.
- Local preparation verified all **44 actual PDF pages** remain assigned once, with **nine table/chart pages** routed to source images: **16, 23, 24, 30, 38, 39, 40, 41 and 42**. Printed page labels remain separate. `source_table_images.json` records source/image hashes; page images are under `prepared_images/`. The dense target table and workshop schedule were visually inspected for legibility and complete headings.
- Partial screening retains every typed response and independently completed page. Focused retries cover only unresolved pages, continue other siblings, and preserve previous completed scope on resume. No code silently turns an incomplete model claim into full coverage. Available partial candidates can proceed to evidence and matching with truthful coverage flags.
- All-failed stages are now failed; unavailable downstream stages are blocked. A diagnostic export is still produced. Historical all-failed status is corrected for presentation without rewriting its original manifest or attempt artifacts. Existing original results and document content remain unchanged.
- Blank table-page document titles now inherit an already resolved same-document title instead of retaining a filename fallback that would break workbook reconciliation. Explicitly extracted titles remain unchanged.

## Ready document run

`ready_run.json` identifies the final local revision for **Yelemat Tirufat 2022**, including a direct console link. Its table images are prepared and its settings/source/code/pricing snapshots are frozen. Its state is **ready**, with **zero model API calls**. Original results are preserved; intermediate unrun development drafts are labelled superseded.

The updated live policy benchmark has **not** been executed. Open the linked run, check the model settings/API credentials, and use the console's explicit API authorization and run controls when ready.

## API documentation checked

The implementation reuses inline PNG image inputs with high detail as documented in [OpenAI Images and Vision](https://developers.openai.com/api/docs/guides/images-vision?api-mode=responses). The [GPT-6 Sol model page](https://developers.openai.com/api/docs/models/gpt-6-sol) confirms image input, structured outputs and high reasoning support. Model availability and pricing snapshots remain separate from these scripted tests.
