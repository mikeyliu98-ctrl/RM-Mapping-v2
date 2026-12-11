# Module map: old import path → new import path

Use this to translate any pre-24 Nov 2026 note, receipt or command. Old v2.0 modules were imported as
`policy_mapping_workflow.<name>`; parent-project modules were imported by their bare names.

| Old | New |
|---|---|
| `policy_mapping_workflow` | `policy_mapping_v2` |
| `policy_mapping_workflow.app` | `policy_mapping_v2.app.console` |
| `policy_mapping_workflow.archive_runs` | `policy_mapping_v2.tools.archive_runs` |
| `policy_mapping_workflow.audit_inputs` | `policy_mapping_v2.workflow.audit_inputs` |
| `policy_mapping_workflow.automatic_review` | `policy_mapping_v2.matching.automatic_review` |
| `policy_mapping_workflow.bridge` | `policy_mapping_v2.workflow.bridge` |
| `policy_mapping_workflow.candidate_batches` | `policy_mapping_v2.workflow.candidate_batches` |
| `policy_mapping_workflow.catalog` | `policy_mapping_v2.workflow.catalog` |
| `policy_mapping_workflow.closure_results` | `policy_mapping_v2.workflow.closure_results` |
| `policy_mapping_workflow.controller` | `policy_mapping_v2.workflow.controller` |
| `policy_mapping_workflow.deliverables` | `policy_mapping_v2.export.deliverables` |
| `policy_mapping_workflow.docling_client` | `policy_mapping_v2.extraction.docling_client` |
| `policy_mapping_workflow.docling_stage` | `policy_mapping_v2.extraction.docling_stage` |
| `policy_mapping_workflow.errors` | `policy_mapping_v2.workflow.errors` |
| `policy_mapping_workflow.evidence_repair` | `policy_mapping_v2.evidence.evidence_repair` |
| `policy_mapping_workflow.exclusion_recovery` | `policy_mapping_v2.matching.exclusion_recovery` |
| `policy_mapping_workflow.export_schema` | `policy_mapping_v2.export.export_schema` |
| `policy_mapping_workflow.file_lock` | `policy_mapping_v2.workflow.file_lock` |
| `policy_mapping_workflow.importer` | `policy_mapping_v2.extraction.importer` |
| `policy_mapping_workflow.launch` | `policy_mapping_v2.app.launch` |
| `policy_mapping_workflow.legislative_context` | `policy_mapping_v2.evidence.legislative_context` |
| `policy_mapping_workflow.legislative_coverage` | `policy_mapping_v2.evidence.legislative_coverage` |
| `policy_mapping_workflow.legislative_discovery` | `policy_mapping_v2.evidence.legislative_discovery` |
| `policy_mapping_workflow.legislative_gaps` | `policy_mapping_v2.evidence.legislative_gaps` |
| `policy_mapping_workflow.legislative_repairs` | `policy_mapping_v2.evidence.legislative_repairs` |
| `policy_mapping_workflow.linked_provisions` | `policy_mapping_v2.evidence.linked_provisions` |
| `policy_mapping_workflow.local_reference` | `policy_mapping_v2.local_llm.local_reference` |
| `policy_mapping_workflow.local_reference.client` | `policy_mapping_v2.local_llm.local_reference.client` |
| `policy_mapping_workflow.local_reference.exports` | `policy_mapping_v2.local_llm.local_reference.exports` |
| `policy_mapping_workflow.local_reference.storage` | `policy_mapping_v2.local_llm.local_reference.storage` |
| `policy_mapping_workflow.local_setup` | `policy_mapping_v2.local_llm.local_setup` |
| `policy_mapping_workflow.logbook` | `policy_mapping_v2.workflow.logbook` |
| `policy_mapping_workflow.mapping_recovery` | `policy_mapping_v2.matching.mapping_recovery` |
| `policy_mapping_workflow.matching_checkpoints` | `policy_mapping_v2.matching.matching_checkpoints` |
| `policy_mapping_workflow.matching_v28` | `policy_mapping_v2.matching.matching_v28` |
| `policy_mapping_workflow.measure_reconciliation` | `policy_mapping_v2.matching.measure_reconciliation` |
| `policy_mapping_workflow.network` | `policy_mapping_v2.workflow.network` |
| `policy_mapping_workflow.omission_additions` | `policy_mapping_v2.closure.omission_additions` |
| `policy_mapping_workflow.omission_checkpoints` | `policy_mapping_v2.closure.omission_checkpoints` |
| `policy_mapping_workflow.omission_context` | `policy_mapping_v2.closure.omission_context` |
| `policy_mapping_workflow.omission_repairs` | `policy_mapping_v2.closure.omission_repairs` |
| `policy_mapping_workflow.page_runner` | `policy_mapping_v2.workflow.page_runner` |
| `policy_mapping_workflow.pdf_stage` | `policy_mapping_v2.extraction.pdf_stage` |
| `policy_mapping_workflow.policy_cache` | `policy_mapping_v2.workflow.policy_cache` |
| `policy_mapping_workflow.policy_resume` | `policy_mapping_v2.workflow.policy_resume` |
| `policy_mapping_workflow.profiles` | `policy_mapping_v2.rules.profiles` |
| `policy_mapping_workflow.progress_ui` | `policy_mapping_v2.app.progress_ui` |
| `policy_mapping_workflow.proposal_export` | `policy_mapping_v2.export.proposal_export` |
| `policy_mapping_workflow.proposal_status` | `policy_mapping_v2.rules.proposal_status` |
| `policy_mapping_workflow.prose_evidence` | `policy_mapping_v2.evidence.prose_evidence` |
| `policy_mapping_workflow.repeatability` | `policy_mapping_v2.tools.repeatability` |
| `policy_mapping_workflow.repeated_tests` | `policy_mapping_v2.workflow.repeated_tests` |
| `policy_mapping_workflow.response_normalization` | `policy_mapping_v2.workflow.response_normalization` |
| `policy_mapping_workflow.retention` | `policy_mapping_v2.workflow.retention` |
| `policy_mapping_workflow.reviewed_matching` | `policy_mapping_v2.matching.reviewed_matching` |
| `policy_mapping_workflow.roadmap_markdown` | `policy_mapping_v2.matching.roadmap_markdown` |
| `policy_mapping_workflow.scheduling` | `policy_mapping_v2.workflow.scheduling` |
| `policy_mapping_workflow.screening_recovery` | `policy_mapping_v2.workflow.screening_recovery` |
| `policy_mapping_workflow.source_corrections` | `policy_mapping_v2.matching.source_corrections` |
| `policy_mapping_workflow.source_fields` | `policy_mapping_v2.evidence.source_fields` |
| `policy_mapping_workflow.source_locators` | `policy_mapping_v2.evidence.source_locators` |
| `policy_mapping_workflow.source_metadata` | `policy_mapping_v2.evidence.source_metadata` |
| `policy_mapping_workflow.stage_models` | `policy_mapping_v2.workflow.stage_models` |
| `policy_mapping_workflow.stage_progress` | `policy_mapping_v2.workflow.stage_progress` |
| `policy_mapping_workflow.stage_ranges` | `policy_mapping_v2.workflow.stage_ranges` |
| `policy_mapping_workflow.stage_reports` | `policy_mapping_v2.workflow.stage_reports` |
| `policy_mapping_workflow.storage` | `policy_mapping_v2.workflow.storage` |
| `policy_mapping_workflow.table_context` | `policy_mapping_v2.extraction.table_context` |
| `policy_mapping_workflow.table_geometry` | `policy_mapping_v2.extraction.table_geometry` |
| `policy_mapping_workflow.table_routing` | `policy_mapping_v2.evidence.table_routing` |
| `policy_mapping_workflow.tests` | `policy_mapping_v2.tests` |
| `policy_mapping_workflow.text_quality` | `policy_mapping_v2.extraction.text_quality` |
| `policy_mapping_workflow.text_recovery` | `policy_mapping_v2.extraction.text_recovery` |
| `policy_mapping_workflow.transport` | `policy_mapping_v2.workflow.transport` |
| `policy_mapping_workflow.validate_text_repair` | `policy_mapping_v2.tools.validate_text_repair` |
| `policy_mapping_workflow.validation_payload` | `policy_mapping_v2.matching.validation_payload` |
| `policy_mapping_workflow.validation_reuse` | `policy_mapping_v2.matching.validation_reuse` |
| `policy_mapping_workflow.visual_progress` | `policy_mapping_v2.workflow.visual_progress` |
| `policy_mapping_workflow.visual_reuse` | `policy_mapping_v2.evidence.visual_reuse` |
| `agents` | `policy_mapping_v2.core.agents` |
| `artifacts` | `policy_mapping_v2.core.artifacts` |
| `audit_logging` | `policy_mapping_v2.core.audit_logging` |
| `config` | `policy_mapping_v2.core.config` |
| `deterministic_validator` | `policy_mapping_v2.core.deterministic_validator` |
| `document_processing` | `policy_mapping_v2.core.document_processing` |
| `excel_writer` | `policy_mapping_v2.core.excel_writer` |
| `export_validator` | `policy_mapping_v2.core.export_validator` |
| `knowledge_loader` | `policy_mapping_v2.core.knowledge_loader` |
| `local_LLM_policy_mapping` | `policy_mapping_v2.local_llm` |
| `local_pdf_extraction` | `policy_mapping_v2.extraction.local_ocr` |
| `model_extraction_benchmark` | `policy_mapping_v2.model_catalog` |
| `openai_utils` | `policy_mapping_v2.core.openai_utils` |
| `orchestrator` | `policy_mapping_v2.core.orchestrator` |
| `pdf_content_benchmark` | `policy_mapping_v2.pdf_content` |
| `reconciliation` | `policy_mapping_v2.core.reconciliation` |
| `roadmap_retriever` | `policy_mapping_v2.core.roadmap_retriever` |
| `schemas` | `policy_mapping_v2.core.schemas` |
| `scripts.extract_docx_text` | `policy_mapping_v2.core.extract_docx_text` |
| `terminology` | `policy_mapping_v2.core.terminology` |

Removed as unreachable in v2.0 (Docling is the only extraction backend):
`policy_mapping_workflow.content_resume`, `policy_mapping_workflow.local_pdf_stage`, `policy_mapping_workflow.windows_launch`,
`pdf_stage._legacy_cloud_stage`, `controller.create_recovery_run`. Their originals are in
`archive/policy_mapping/workflow_v2.0_code_before_reorg_2026-11-24/`.
