# `pdf_content/`

pdf-content-v1 data model and provider adapters shared by extraction and transport.

The `pdf-content-v1` page/table data model and the OpenAI/Claude adapter helpers used by extraction and transport.

| File | Lines | Purpose |
|---|---:|---|
| [`adapters.py`](adapters.py) | 77 | Policy-free copy of the shared Responses transport and progress machinery. |
| [`catalog.py`](catalog.py) | 184 | Reuse verified discovery/pricing, but keep content caches separate. |
| [`claude_catalog.py`](claude_catalog.py) | 116 | Claude account discovery and provider-local, conservatively verified pricing. |
| [`config.py`](config.py) | 140 | Run-local content settings; never modify production configuration. |
| [`execution.py`](execution.py) | 9 | Batch-owned pools: document concurrency never multiplies page/OCR limits. |
| [`layout.py`](layout.py) | 208 | Source geometry partitions columns into bands; inference remains review evidence. |
| [`providers.py`](providers.py) | 176 | Native Claude Messages transport, isolated from the OpenAI benchmark. |
| [`schema_gate.py`](schema_gate.py) | 25 | One real compatibility request before parallel Claude audits, per run/batch. |
| [`schemas.py`](schemas.py) | 124 | Shared strict response schema and authoritative document envelope. |
| [`storage.py`](storage.py) | 6 | Reuse atomic persistence; hash only content code and its shared utilities. |

Data files: [`claude_models.json`](claude_models.json), [`observed_capabilities.json`](observed_capabilities.json)
