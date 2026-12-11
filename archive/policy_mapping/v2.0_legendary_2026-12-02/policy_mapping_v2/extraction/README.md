# `extraction/`

Stages 1-2: Docling PDF extraction, text repair and the locked policy input.

Stage 1 converts each PDF page with Docling, repairs unreadable text where it can, and keeps the original page images. Stage 2 (`importer.py`) freezes whole-page inputs and their hashes for the policy agents.

| File | Lines | Purpose |
|---|---:|---|
| [`docling_client.py`](docling_client.py) | 23 | Explicit prose-block inputs for the managed small local language model. |
| [`docling_stage.py`](docling_stage.py) | 574 | Docling transcription and lossless assembly into the existing policy handoff. |
| [`importer.py`](importer.py) | 415 | Freeze extracted content as whole, source-bound policy-analysis pages. |
| [`pdf_stage.py`](pdf_stage.py) | 174 | Upstream content extraction using the unchanged PDF benchmark engine. |
| [`table_context.py`](table_context.py) | 461 | Source-bound header context for consecutive tables with matching PDF columns. |
| [`table_geometry.py`](table_geometry.py) | 87 | Conservative repairs backed by the original PDF's measured table grid. |
| [`text_quality.py`](text_quality.py) | 632 | Selective, source-bound text repair before the policy handoff. |
| [`text_recovery.py`](text_recovery.py) | 96 | Restore explicit, previously source-reviewed regions without paid requests. |

Subfolders: [`local_ocr/`](local_ocr/README.md) — RapidOCR engine and layout helpers used by Docling text repair (from the archived local PDF extraction tool).
