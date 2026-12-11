# `core/`

Five-agent analytical core (Agents 1-5, schemas, reconciliation, Excel export).

The five-agent engine that every stage builds on: agent classes, strict Pydantic schemas, deterministic validators, reconciliation and the two-sheet Excel writer. Rule texts and criteria are loaded from `../rules/`.

| File | Lines | Purpose |
|---|---:|---|
| [`artifacts.py`](artifacts.py) | 236 | Versioned workbook, audit-log, coverage-report, and ZIP artifact creation. |
| [`audit_logging.py`](audit_logging.py) | 1726 | Append-only, secret-safe audit logging and system-log workbook export. |
| [`config.py`](config.py) | 170 | Central configuration for the Policy Mapping Rules v2.6 package. |
| [`deterministic_validator.py`](deterministic_validator.py) | 359 | Deterministic evidence, duplicate, and final-row quality gates. |
| [`excel_writer.py`](excel_writer.py) | 115 | Create the exact two-sheet v2.6 workbook with no audit worksheet. |
| [`export_validator.py`](export_validator.py) | 164 | Post-export validation of the exact physical XLSX file. |
| [`extract_docx_text.py`](extract_docx_text.py) | 74 | Extract DOCX body content in source order for auditable prompt generation. |
| [`knowledge_loader.py`](knowledge_loader.py) | 32 | Load agent-specific prompts and Roadmap criteria. |
| [`openai_utils.py`](openai_utils.py) | 102 | OpenAI Responses API helpers with incomplete-output detection and retries. |
| [`orchestrator.py`](orchestrator.py) | 3710 | Five-agent, page-complete Policy Mapping Rules v2.6 orchestration. |
| [`reconciliation.py`](reconciliation.py) | 277 | Document-level D-gates and source-to-workbook hard assertions. |
| [`roadmap_retriever.py`](roadmap_retriever.py) | 92 | Deterministic lexical retrieval of full Roadmap criteria. |
| [`schemas.py`](schemas.py) | 887 | Strict data contracts for the modular Policy Mapping Rules v2.6 pipeline. |
| [`terminology.py`](terminology.py) | 89 | Orchestrator-controlled same-document and versioned terminology support. |

Subfolders: [`agents/`](agents/README.md) — Specialized policy-mapping agents., [`document_processing/`](document_processing/README.md) — Document-isolation, parsing, chunking, and audit helpers.
