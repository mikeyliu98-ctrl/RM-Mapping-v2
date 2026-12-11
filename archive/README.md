# Archive: earlier tools and versions

The current product is [`../policy_mapping_v2/`](../policy_mapping_v2/README.md). Everything here is kept for reference and traceability and is no longer developed. **Nothing here is needed to run v2.**

For each tool and version, only its latest output was kept (approved on 24 Nov 2026).

## Policy mapping workflows

| Folder | Version and period | What it was | Output kept |
|---|---|---|---|
| [`policy_mapping/five_agent_tool_v2.6_2026-09/`](policy_mapping/five_agent_tool_v2.6_2026-09/README.md) | Rules 2.6, methodology 2.1, Aug–Sep 2026 | The original five-agent tool: Streamlit on port 8501, CLI and FastAPI, run end to end in one pass. Its agents, schemas and orchestrator became `policy_mapping_v2/core/`. Also holds the source rulebooks and methodology Word files (`source_knowledge/`, `updated_documents/`, `prompts/`). | Morocco v004 run (workbook, audit, coverage, delivery ZIP, system log), the Morocco evaluation workbook, the tool introduction deck, corpus generation g005 |
| [`policy_mapping/workflow_v1.0_2026-10/`](policy_mapping/workflow_v1.0_2026-10/README.md) | Workflow v1.0, Oct–Nov 2026 | First checkpointed eight-stage workflow (port 8504) with cloud or local Qwen/RapidOCR extraction | `v1.0/outputs/2026-11-09_13-55-40_gpt-6-luna+local-auto`; `v1.0/validation/` reports |
| [`policy_mapping/workflow_v2.0_code_before_reorg_2026-11-24/`](policy_mapping/workflow_v2.0_code_before_reorg_2026-11-24/README.md) | Workflow v2.0, flat layout, frozen 24 Nov 2026 | The exact v2.0 source before it became `policy_mapping_v2`. Kept so historical runs can be compared with the code that produced them. | Code only; its outputs live on in `policy_mapping_v2/outputs/` |
| [`policy_mapping/local_llm_edition_2026-11/`](policy_mapping/local_llm_edition_2026-11/README.md) | Local edition, Nov 2026 | Fully offline variant (port 8507). All agents ran on Qwen3-VL 2B/4B through llama.cpp. | `dist/FAO-Local-Policy-Mapping-Clean.zip`; downloaded model weights in `models/` (3.3 GB, can be downloaded again) |

## PDF content extraction

| Folder | Version | What it was | Output kept |
|---|---|---|---|
| [`pdf_extraction/pdf_content_benchmark_v1.24/`](pdf_extraction/pdf_content_benchmark_v1.24/README.md) | 1.24.0 | Benchmark comparing PDF transcription models. Its data model became `policy_mapping_v2/pdf_content/`. | (no saved runs) |
| [`pdf_extraction/local_pdf_extraction_v2.0.0/`](pdf_extraction/local_pdf_extraction_v2.0.0/README.md) | 2.0.0 | Local RapidOCR plus Qwen extraction pipeline. Its OCR helpers became `policy_mapping_v2/extraction/local_ocr/`. | `validation/` |

## Model benchmarks

| Folder | Period | What it was | Output kept |
|---|---|---|---|
| [`model_benchmarks/model_extraction_benchmark_2026-10/`](model_benchmarks/model_extraction_benchmark_2026-10/README.md) | Oct 2026 | Compared OpenAI models on one policy PDF (port 8502). Its catalogue helpers became `policy_mapping_v2/model_catalog/`. | `outputs/2026-10-06_20-38-17_gpt-6.1-sol` |

## Notes

- These tools used to import one another from the project root. Now that each sits in its own folder, their launch buttons won't work as they are. To run one again, copy it back into a folder laid out the way its README describes.
- `../policy_mapping_workflow` is a compatibility link to `policy_mapping/workflow_v1.0_2026-10/`. Inside that folder, `v2.0` links to `policy_mapping_v2`. Absolute paths saved in older runs and logs keep resolving because of these two links. Don't delete them.
- Removed on 24 Nov 2026, with approval:
  - older runs of these tools (Morocco v001–v003, ten v1.0 runs, the v1.0 nutrition archive, two model-benchmark runs)
  - nine superseded local-edition packages
  - old Python environments, scratch folders and a duplicate ZIP

  In total about 10.8 GB.
