"""Persistent stage boundaries around the unchanged policy-mapping agents.

Only the action/target extraction barrier is separated here. Roadmap matching,
precision validation, omission recovery and reconciliation use the production
implementations, including their mandatory gates. No live clients are created
until a stage needs an analytical agent.
"""

from __future__ import annotations

from concurrent.futures import FIRST_COMPLETED, wait
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
from itertools import islice
import json
from pathlib import Path
import re
import threading

from policy_mapping_v2.core.agents import (
    PolicyActionExtractionAgent,
    PolicyTargetExtractionAgent,
    ResultValidationAgent,
)
from policy_mapping_v2.core.artifacts import create_export_artifacts
from policy_mapping_v2.core.audit_logging import PipelineAuditLogger
from policy_mapping_v2.core.config import DEFAULT_AGENT_MODELS, METHODOLOGY_VERSION, RULES_VERSION
from policy_mapping_v2.core.deterministic_validator import (
    annotate_cross_document_reaffirmations,
    normalize_text,
    original_evidence_part,
    remove_exact_same_source_duplicates,
)
from policy_mapping_v2.core.document_processing.chunking import DocumentChunk, build_chunks
from policy_mapping_v2.core.document_processing.readers import DocumentSnapshot, DocumentUnit
from policy_mapping_v2.core.document_processing.workspace import DocumentSandbox
from policy_mapping_v2.core.orchestrator import (
    DocumentExtractionResult,
    DocumentMappingResult,
    DocumentRuntime,
    FiveAgentPolicyMappingPipeline,
    _draft_to_action_candidate,
    _draft_to_target_candidate,
    _rejection_record_from_decision,
    _run_chunk_stage_with_split,
)
from policy_mapping_v2.core.reconciliation import run_reconciliation
from policy_mapping_v2.core.schemas import (
    AccessibilityStatus,
    ActionMatchDecision,
    action_decision_model,
    CandidateRejectionRecord,
    CandidateType,
    ChunkActionExtractionOutput,
    ChunkAuditRecord,
    ChunkTargetExtractionOutput,
    DocumentReviewRecord,
    DocumentState,
    ExtractionValidationDecision,
    ErrorCode,
    FinalDisposition,
    MatchOutcome,
    MappingValidationDecision,
    OmissionAuditRecord,
    PipelineAuditReport,
    PolicyActionCandidate,
    PolicyTargetCandidate,
    PolicyTargetRow,
    ReconciliationAssertion,
    ReviewDecision,
    SourceManifestRecord,
    TargetMatchDecision,
)
from policy_mapping_v2.evidence.table_routing import (
    build_policy_chunks,
    table_mode,
    tables,
    verify_visual_sources,
    visual_proof,
    proof_context_matches,
)
from policy_mapping_v2.extraction.table_context import context_units
from policy_mapping_v2.extraction.table_context import repair_table_fields, table_commitment_contexts
from policy_mapping_v2.workflow.page_runner import run_pages
from policy_mapping_v2.workflow.closure_results import OmissionLimitReached
from policy_mapping_v2.workflow.errors import ClosureTransportFailure
from policy_mapping_v2.export.export_schema import WorkflowPolicyActionRow, WorkflowPolicyMappingResult
from policy_mapping_v2.export.secondary_rows import workflow_action_row
from policy_mapping_v2.workflow.storage import digest as workflow_digest, saved_path

VERSION = "policy-mapping-stage-bridge-v1"
STAGES = ("actions", "targets", "evidence", "mapping", "closure", "export")
_IMAGE_LOCK = threading.RLock()


def _now():
    return datetime.now(timezone.utc).isoformat()


def _prepare_analytical_runtime(runtime, context):
    """Align optional image paths and hashes before matching or omission checks."""
    for unit in runtime.snapshot.units:
        metadata = unit.metadata
        required = any(metadata.get(key) == 'true' for key in (
            'table_image_primary', 'policy_image_required', 'verified_prose_image'))
        if context.get('include_images') is False and not required:
            unit.image_path = None
            metadata.pop('policy_image_sha256', None)
        expected = metadata.get('table_image_sha256') or metadata.get('policy_image_sha256')
        if expected and (not unit.image_path or not unit.image_path.is_file() or
                         workflow_digest(unit.image_path.read_bytes()) != expected):
            raise ValueError(f'Matching checkpoint source pixels changed or are unavailable on PDF page {unit.page_number} ({unit.unit_id})')
    factory = context.get('agent_factory')
    if hasattr(factory, 'register_runtime'):
        factory.register_runtime(runtime)


def _prepare_runtime_images(runtime, document, context):
    """Optionally render evidence pages into derived, unfrozen run storage."""
    if not context.get("include_images", False):
        for unit in runtime.snapshot.units:
            unit.image_path = None
        return runtime
    focused = set(context.get("focused_page_image_ids", []))
    required = [unit for unit in runtime.snapshot.units
                if (unit.layout_sensitive or not unit.text.strip() or unit.unit_id in focused or unit.metadata.get('policy_image_required') == 'true')
                and (not context.get("table_images_only") or tables(unit.metadata)
                     or not unit.text.strip() or unit.unit_id in focused or unit.metadata.get('policy_image_required') == 'true')
                and (not context.get('essential_images_only') or not unit.text.strip() or unit.unit_id in focused or unit.metadata.get('policy_image_required') == 'true')
                and (unit.image_path is None or not unit.image_path.is_file())]
    if not required:
        return runtime
    source_path = document.get("source_pdf_path")
    if not source_path or not Path(source_path).is_file():
        for unit in required:
            unit.metadata["source_image_unavailable"] = "Frozen original PDF unavailable; structured text remains the input."
        context["logger"].log_event(pipeline_stage="source_image_preparation", event_type="SOURCE_IMAGES_UNAVAILABLE",
            status="WARNING", source_id=document["source_id"], page_ids=[unit.unit_id for unit in required],
            summary="Optional page images unavailable because the frozen original PDF is absent.")
        return runtime
    import pymupdf as fitz
    from policy_mapping_v2.workflow.storage import atomic_record, read_json
    source_path = Path(source_path)
    source_hash = sha256(source_path.read_bytes()).hexdigest()
    if source_hash != document["pdf_sha256"]:
        raise ValueError("Frozen PDF hash differs from the imported document before image preparation")
    directory = Path(context["run_dir"]) / "prepared_images" / document["source_id"]
    directory.mkdir(parents=True, exist_ok=True)
    rendered, cached, failed = [], [], []
    with _IMAGE_LOCK, fitz.open(source_path) as pdf:
        if len(pdf) != runtime.snapshot.total_pdf_pages:
            raise ValueError("Frozen original PDF page count differs from the imported content")
        for unit in required:
            path = directory / f"page-{unit.page_number:05d}.png"
            receipt_path = saved_path(path.with_suffix(".json"))
            try:
                receipt = read_json(receipt_path) if receipt_path.is_file() else None
                expected = {"source_pdf_sha256": source_hash, "pdf_page_number": unit.page_number,
                            "max_dpi": 144, "max_dimension_pixels": 2400}
                if receipt and all(receipt.get(key) == value for key, value in expected.items()) and path.is_file() and \
                        sha256(path.read_bytes()).hexdigest() == receipt.get("image_sha256"):
                    cached.append(unit.unit_id)
                else:
                    page = pdf[unit.page_number - 1]
                    scale = min(2.0, 2400 / max(page.rect.width, page.rect.height))
                    temporary = directory / f".page-{unit.page_number:05d}.writing.png"
                    page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False).save(temporary)
                    temporary.replace(path)
                    atomic_record(receipt_path, {**expected, "actual_dpi": 72 * scale,
                        "image_sha256": sha256(path.read_bytes()).hexdigest()})
                    rendered.append(unit.unit_id)
                unit.image_path = path
                unit.metadata["source_image_preparation"] = "local_render_of_frozen_original_pdf; no OCR"
            except Exception as exc:
                unit.metadata["source_image_unavailable"] = str(exc)
                failed.append({"page_id": unit.unit_id, "error": str(exc)})
    context["logger"].log_event(pipeline_stage="source_image_preparation", event_type="SOURCE_IMAGES_PREPARED",
        status="WARNING" if failed else "COMPLETE", source_id=document["source_id"],
        page_ids=[unit.unit_id for unit in required], summary="Prepared optional source evidence page images locally.",
        payload={"source_pdf_sha256": source_hash, "rendered_page_ids": rendered,
                 "cached_page_ids": cached, "failures": failed, "maximum_dpi": 144, "maximum_dimension_pixels": 2400})
    return runtime


def _runtime_for_document(document, context):
    visual = table_mode(context.get("settings", {}))
    runtime = runtime_from_document(document, context["country"], include_images=context.get("include_images", False) or visual)
    from policy_mapping_v2.rules.profiles import PROPOSAL_PROFILES
    if context.get('settings', {}).get('profile') in PROPOSAL_PROFILES:
        from policy_mapping_v2.evidence.legislative_context import bind_legal_status
        bind_legal_status(runtime, context['logger'], include_drafts=True)
    if not visual and any(unit.metadata.get('table_structure_unverified') == 'true' for unit in runtime.snapshot.units):
        raise ValueError('Unverified table structure requires the original-image table reader; enable it for this workflow.')
    rendering = dict(context)
    essential = [unit for unit in runtime.snapshot.units if
        (not unit.text.strip() or unit.metadata.get('visual_evidence_required') == 'true') and not unit.unreadable]
    for unit in essential:
        unit.metadata['policy_image_required'] = 'true'
    if essential:
        rendering.update(include_images=True, table_images_only=not context.get('include_images', False),
            essential_images_only=not (visual or context.get('include_images', False)))
    if visual:
        rendering.update(include_images=True, table_images_only=not context.get("include_images", False))
        runtime.chunks = build_policy_chunks(runtime.record.source_id, runtime.snapshot.units)
        for unit in runtime.snapshot.units:
            if tables(unit.metadata):
                unit.metadata["table_image_primary"] = "true"
                if document.get("source_pdf_path") and Path(document["source_pdf_path"]).is_file():
                    # Always bind table pixels to the verified original PDF,
                    # rather than trusting an arbitrary imported image asset.
                    unit.image_path = None
    runtime = _prepare_runtime_images(runtime, document, rendering)
    from policy_mapping_v2.matching.plan_robustness import enabled as plan_robustness_enabled
    if plan_robustness_enabled(context):
        from policy_mapping_v2.evidence.plan_coverage import is_plan_document, split_plan_chunks
        if is_plan_document(runtime):
            split_plan_chunks(runtime)
    for unit in essential:
        if unit.image_path and unit.image_path.is_file():
            unit.metadata['policy_image_sha256'] = sha256(unit.image_path.read_bytes()).hexdigest()
    for unit in runtime.snapshot.units:
        if unit.metadata.get("table_image_primary") and unit.image_path and unit.image_path.is_file():
            unit.metadata["table_image_sha256"] = sha256(unit.image_path.read_bytes()).hexdigest()
            unit.metadata["table_image_source"] = "verified_frozen_pdf" if document.get("source_pdf_path") else "frozen_imported_page_image"
    factory = context.get("agent_factory")
    if hasattr(factory, "register_runtime"):
        factory.register_runtime(runtime)
    return runtime


def _unit_json(unit):
    return {
        name: (str(getattr(unit, name)) if name == "image_path" and unit.image_path else getattr(unit, name))
        for name in DocumentUnit.__dataclass_fields__
    }


def _unit_load(data):
    values = deepcopy(data)
    values["image_path"] = Path(values["image_path"]) if values.get("image_path") else None
    return DocumentUnit(**values)


def _chunk_json(chunk):
    return {
        "chunk_id": chunk.chunk_id, "source_id": chunk.source_id,
        "primary_unit_ids": chunk.primary_unit_ids,
        "context_before_ids": [unit.unit_id for unit in chunk.context_before],
        "context_after_ids": [unit.unit_id for unit in chunk.context_after],
        "split_depth": chunk.split_depth,
    }


def _chunk_load(data, lookup):
    return DocumentChunk(
        chunk_id=data["chunk_id"], source_id=data["source_id"],
        primary_units=[lookup[key] for key in data["primary_unit_ids"]],
        context_before=[lookup[key] for key in data.get("context_before_ids", [])],
        context_after=[lookup[key] for key in data.get("context_after_ids", [])],
        split_depth=data.get("split_depth", 0),
    )


def runtime_from_document(document, country, *, include_images=True):
    """Use extracted page content without rereading/re-OCRing the source PDF."""
    document = deepcopy(document)
    source_id = document["source_id"]
    units = [_unit_load(item) for item in document["units"]]
    if not include_images:
        for unit in units:
            unit.image_path = None
    expected_numbers = list(range(1, int(document["total_pdf_pages"]) + 1))
    if not units or [unit.page_number for unit in units] != expected_numbers:
        raise ValueError("Imported page inventory is incomplete, duplicated or out of order")
    if len({unit.unit_id for unit in units}) != len(units):
        raise ValueError("Imported page IDs are duplicated")
    if any(not unit.unit_id.startswith(source_id + "-") for unit in units):
        raise ValueError("Imported page IDs do not belong to this source document")
    content_path = Path(document.get("content_path") or document["filename"])
    original_path = Path(document.get("source_pdf_path") or content_path)
    normalized = "\n\f\n".join(unit.text for unit in units)
    snapshot = DocumentSnapshot(
        source_path=content_path, authoritative_pdf_path=original_path,
        units=units, total_pdf_pages=len(units),
        normalized_text_sha256=sha256(normalized.encode("utf-8")).hexdigest(),
        authoritative_pdf_sha256=document["pdf_sha256"],
        reader_notes=["Imported frozen PDF content; no PDF re-extraction was performed."],
    )
    record = SourceManifestRecord(
        source_id=source_id, exact_uploaded_filename=document["filename"],
        file_identifier=str(content_path), country=country,
        file_sha256=document["pdf_sha256"], authoritative_pdf_sha256=document["pdf_sha256"],
        normalized_text_sha256=snapshot.normalized_text_sha256,
        total_pdf_pages=len(units), expected_page_ids=[unit.unit_id for unit in units],
        complete_official_title=document.get("official_title") or document["filename"],
        year=document.get("year", ""), publisher=document.get("publisher", ""),
    )
    review = DocumentReviewRecord(
        source_id=source_id, exact_filename=document["filename"], total_pdf_pages=len(units),
        expected_page_ids=record.expected_page_ids,
        complete_official_title=record.complete_official_title,
        publication_or_adoption_year=record.year, publisher=record.publisher,
    )
    return DocumentRuntime(
        record=record, review=review,
        sandbox=DocumentSandbox(source_id=source_id, original_path=original_path),
        snapshot=snapshot, chunks=build_chunks(source_id, units),
        unit_lookup={unit.unit_id: unit for unit in units},
    )


def dump_runtime(runtime):
    return {
        "record": runtime.record.model_dump(mode="json"),
        "review": runtime.review.model_dump(mode="json"),
        "source_path": str(runtime.snapshot.source_path),
        "authoritative_pdf_path": str(runtime.snapshot.authoritative_pdf_path),
        "reader_notes": runtime.snapshot.reader_notes,
        "units": [_unit_json(unit) for unit in runtime.snapshot.units],
        "chunks": [_chunk_json(chunk) for chunk in runtime.chunks],
    }


def load_runtime(data):
    record = SourceManifestRecord.model_validate(data["record"])
    units = [_unit_load(item) for item in data["units"]]
    lookup = {unit.unit_id: unit for unit in units}
    source = Path(data["source_path"])
    return DocumentRuntime(
        record=record, review=DocumentReviewRecord.model_validate(data["review"]),
        sandbox=DocumentSandbox(source_id=record.source_id, original_path=source),
        snapshot=DocumentSnapshot(
            source_path=source, authoritative_pdf_path=Path(data["authoritative_pdf_path"]),
            units=units, total_pdf_pages=record.total_pdf_pages,
            normalized_text_sha256=record.normalized_text_sha256,
            authoritative_pdf_sha256=record.authoritative_pdf_sha256,
            reader_notes=list(data.get("reader_notes", [])),
        ), chunks=[_chunk_load(item, lookup) for item in data["chunks"]], unit_lookup=lookup,
    )


def dump_extraction(extraction):
    return {
        "runtime": dump_runtime(extraction.runtime),
        **{name: [item.model_dump(mode="json") for item in getattr(extraction, name)]
           for name in ("actions", "targets", "extraction_decisions", "chunk_audit")},
        "action_origin_pages": {key: sorted(value) for key, value in extraction.action_origin_pages.items()},
        "target_origin_pages": {key: sorted(value) for key, value in extraction.target_origin_pages.items()},
        "next_action_sequence": extraction.next_action_sequence,
        "next_target_sequence": extraction.next_target_sequence,
    }


def load_extraction(data):
    return DocumentExtractionResult(
        runtime=load_runtime(data["runtime"]),
        actions=[PolicyActionCandidate.model_validate(item) for item in data["actions"]],
        targets=[PolicyTargetCandidate.model_validate(item) for item in data["targets"]],
        extraction_decisions=[ExtractionValidationDecision.model_validate(item) for item in data["extraction_decisions"]],
        chunk_audit=[ChunkAuditRecord.model_validate(item) for item in data["chunk_audit"]],
        action_origin_pages={key: set(value) for key, value in data["action_origin_pages"].items()},
        target_origin_pages={key: set(value) for key, value in data["target_origin_pages"].items()},
        next_action_sequence=data["next_action_sequence"], next_target_sequence=data["next_target_sequence"],
    )


def dump_mapping(mapping):
    return {
        "extraction": dump_extraction(mapping.extraction),
        **{name: [item.model_dump(mode="json") for item in getattr(mapping, name)]
           for name in ("action_matches", "target_matches", "mapping_validations", "action_rows", "target_rows")},
    }


def load_mapping(data):
    models = {
        "action_matches": lambda item: action_decision_model(item).model_validate(item),
        "target_matches": TargetMatchDecision.model_validate,
        "mapping_validations": MappingValidationDecision.model_validate,
        "action_rows": workflow_action_row, "target_rows": PolicyTargetRow.model_validate,
    }
    return DocumentMappingResult(
        extraction=load_extraction(data["extraction"]),
        **{key: [load(item) for item in data[key]] for key, load in models.items()},
    )


class WorkflowPipeline(FiveAgentPolicyMappingPipeline):
    """Production gates with workflow transport, evidence context and checkpoints."""

    def __init__(self, context):
        from policy_mapping_v2.matching.matching_v28 import enabled, bind_profile_methods, ROUTING_VERSION
        from policy_mapping_v2.rules.profiles import (
            AUTOMATIC_REVIEW_PROFILES,
            GENERAL_PROFILES,
            RECALL_PROFILE,
            RECALL_PROFILES,
        )
        from policy_mapping_v2.evidence.legislative_repairs import VERSION as LEGISLATIVE_REPAIR_VERSION
        from policy_mapping_v2.evidence.plan_commitments import VERSION as PLAN_COMMITMENTS_VERSION
        from policy_mapping_v2.evidence.plan_commitments import REPAIR_VERSION as PLAN_REPAIR_VERSION
        from policy_mapping_v2.evidence.target_ranges import VERSION as TARGET_RANGE_VERSION
        from policy_mapping_v2.evidence.programme_evidence import VERSION as PROGRAMME_EVIDENCE_VERSION
        from policy_mapping_v2.matching.recall_balance import VERSION as RECALL_VERSION
        from policy_mapping_v2.matching.general_rules import VERSION as GENERAL_VERSION
        profile_id = context.get('settings', {}).get('profile')
        self._automatic_review = profile_id in AUTOMATIC_REVIEW_PROFILES
        frozen_profile = getattr(context.get('agent_factory'), 'profile', None)
        self._general_workflow = profile_id in GENERAL_PROFILES and (frozen_profile is None or
            frozen_profile.get('general_workflow_version') == GENERAL_VERSION)
        # Recall-balance fixes (matching/recall_balance.py) follow the frozen profile.
        self._recall_balance = profile_id in RECALL_PROFILES and (frozen_profile is None or
            frozen_profile.get('recall_balance_version') == RECALL_VERSION)
        # Narrow Kenya-specific prose regexes stay frozen on RECALL_PROFILE and are retired on the general profiles.
        self._plan_commitments = profile_id == RECALL_PROFILE and self._recall_balance and (frozen_profile is None or
            frozen_profile.get('plan_commitments_version') == PLAN_COMMITMENTS_VERSION)
        self._plan_followups = self._plan_commitments and (frozen_profile is None or
            frozen_profile.get('plan_commitment_repairs_version') == PLAN_REPAIR_VERSION)
        self._target_ranges = self._recall_balance and (frozen_profile is None or
            frozen_profile.get('target_range_version') == TARGET_RANGE_VERSION)
        # The paper-baseline profile keeps programme evidence tied to plan commitments, as before general-v1.
        self._programme_evidence = (self._plan_commitments if profile_id == RECALL_PROFILE
                                    else self._recall_balance) and (frozen_profile is None or
            frozen_profile.get('programme_evidence_version') == PROGRAMME_EVIDENCE_VERSION)
        self._mechanism_review = self._automatic_review and (frozen_profile is None or
            frozen_profile.get('matching_routing_version', 2) >= ROUTING_VERSION)
        self._legislative_repair = self._automatic_review and (frozen_profile is None or
            frozen_profile.get('legislative_repair_version') == LEGISLATIVE_REPAIR_VERSION)
        from policy_mapping_v2.matching.plan_robustness import VERSION as PLAN_ROBUSTNESS_VERSION
        self._plan_robustness = self._recall_balance and (frozen_profile is None or
            frozen_profile.get('plan_robustness_version') == PLAN_ROBUSTNESS_VERSION)
        contextual = enabled(context.get('roadmap_snapshot'))
        if context.get("roadmap_snapshot") is not None and not contextual:
            from policy_mapping_v2.core.knowledge_loader import load_roadmap_actions
            if load_roadmap_actions() != context["roadmap_snapshot"]:
                raise ValueError("Loaded Roadmap criteria differ from the frozen workflow profile; restart with the intended knowledge version.")
        super().__init__(api_key=context.get("api_key") or "injected-workflow-transport",
                         model_configuration=context.get("models") or DEFAULT_AGENT_MODELS)
        self.audit_logger = context["logger"]
        self.agent_factory = context.get("agent_factory")
        self._workflow_context = context
        if contextual:
            bind_profile_methods(self,context['roadmap_snapshot'])
            self._map_all_candidates = self.__dict__.pop('_map_document')
            # The shared method binder must not shadow workflow-local arbitration.
            if self._automatic_review:
                self.__dict__.pop('_arbitrate_agent5_conflicts', None)
        else:
            self._map_all_candidates = super()._map_document

    def _new_agent(self, agent_class, **kwargs):
        if self.agent_factory:
            agent = self.agent_factory(agent_class, kwargs)
            if self._workflow_context.get('workflow_stage') and hasattr(agent, 'structured_call'):
                original = agent.structured_call
                def structured(**values):
                    values['audit_context'] = {**(values.get('audit_context') or {}),
                        'workflow_stage': self._workflow_context['workflow_stage']}
                    return original(**values)
                agent.structured_call = structured
            from policy_mapping_v2.workflow.candidate_batches import attach
            agent = attach(agent, lambda: self._new_agent(agent_class, **kwargs), self._workflow_context)
            return agent
        return super()._new_agent(agent_class, **kwargs)

    def _arbitrate_agent5_conflicts(self, **kwargs):
        if not self._automatic_review:
            return super()._arbitrate_agent5_conflicts(**kwargs)
        from policy_mapping_v2.matching.automatic_review import resolve_conflicts
        return resolve_conflicts(self, **kwargs)

    def _update_metadata_from_candidates(self, runtime, actions, targets):
        prior = getattr(self, '_prior_mapping', None)
        if prior is not None and self._workflow_context.get('workflow_stage') == 'closure':
            known = {item.candidate_id for item in [*prior.extraction.actions, *prior.extraction.targets]}
            for item in [*actions, *targets]:
                if item.candidate_id not in known:
                    item.policy_document = item.policy_document or runtime.record.complete_official_title
                    item.year = item.year or runtime.record.year
                    item.publisher = item.publisher or runtime.record.publisher
            return
        from policy_mapping_v2.evidence.source_metadata import update_source_metadata
        update_source_metadata(self, runtime, actions, targets, super()._update_metadata_from_candidates)

    def _run_omission_page_batches(self, *, runtime, validator, pass_number, ledger, coverage_evidence):
        from policy_mapping_v2.closure.omission_additions import DiscoveryInventory
        from policy_mapping_v2.evidence.plan_coverage import is_plan_document
        inventory = DiscoveryInventory(ledger, legislative_checklist=self._legislative_discovery_enabled(runtime),
                                       source_repair_plan=getattr(self, '_omission_repair_plan', None),
                                       plan_checklist=getattr(self, '_plan_robustness', False)
                                       and is_plan_document(runtime),
                                       include_coordinated=getattr(self, '_general_workflow', False))
        stage = f'agent_5_omission_audit_pass_{pass_number}'
        if self._workflow_context.get('page_scheduler') is None:
            return _run_chunk_stage_with_split(initial_chunks=runtime.chunks, stage=stage,
                audit_logger=self._audit(), runner=lambda chunk: validator.omission_audit(
                    chunk=chunk, country=runtime.record.country,
                    source_filename=runtime.record.exact_uploaded_filename,
                    ledger_summary=inventory.for_chunk(chunk), pass_number=pass_number,
                    coverage_evidence=coverage_evidence))
        return self._run_concurrent_validation_batches(runtime=runtime, prompt_name='omission_audit',
            stage=stage, values={'pass_number': pass_number, 'coverage_evidence': coverage_evidence}, inventory=inventory)

    def _legislative_discovery_enabled(self, runtime):
        from policy_mapping_v2.evidence.legislative_context import PROPOSED_BILL
        from policy_mapping_v2.evidence.legislative_discovery import VERSION
        frozen = getattr(self.agent_factory, 'profile', None)
        return (self._automatic_review and runtime.record.legal_status == PROPOSED_BILL
                and (frozen is None or frozen.get('legislative_discovery_version') == VERSION))

    def _run_zero_row_page_batches(self, *, runtime, validator, pass_number, coverage_evidence):
        confirmed = getattr(self, '_zero_row_confirmed_pages', None)
        if confirmed:
            from dataclasses import replace
            chunks = [chunk for chunk in runtime.chunks if not confirmed.issuperset(chunk.primary_unit_ids)]
            retained = [page for chunk in runtime.chunks if confirmed.issuperset(chunk.primary_unit_ids)
                        for page in chunk.primary_unit_ids]
            if retained:
                self._audit().log_event(pipeline_stage='closure', event_type='ZERO_ROW_COVERAGE_RETAINED',
                    status='COMPLETE', source_id=runtime.record.source_id, page_ids=retained,
                    summary='Retained completed zero-row evidence for pages with no further candidates.',
                    payload={'pass_number': pass_number, 'retained_page_ids': retained,
                             'assigned_page_ids': [page for chunk in chunks for page in chunk.primary_unit_ids]})
                runtime = replace(runtime, chunks=chunks)
        if self._workflow_context.get('page_scheduler') is None:
            outputs, audits = super()._run_zero_row_page_batches(runtime=runtime, validator=validator,
                pass_number=pass_number, coverage_evidence=coverage_evidence)
        else:
            outputs, audits = self._run_concurrent_validation_batches(runtime=runtime, prompt_name='zero_row_challenge',
                stage=f'agent_5_zero_row_challenge_pass_{pass_number}', values={'coverage_evidence': coverage_evidence})
        if confirmed is not None:
            for chunk, output in outputs:
                if output.challenge_complete and output.zero_row_closeable and not (output.missed_actions or output.missed_targets):
                    confirmed.update(chunk.primary_unit_ids)
        return outputs, audits

    def _complete_zero_row_challenge(self, mapping):
        # The first enhanced review still covers the entire source. Subsequent
        # passes reuse only pages that reported full coverage and no candidates.
        self._zero_row_confirmed_pages = set()
        try:
            return super()._complete_zero_row_challenge(mapping)
        finally:
            del self._zero_row_confirmed_pages

    def _run_concurrent_validation_batches(self, *, runtime, prompt_name, stage, values, inventory=None):
        if inventory is not None:
            from policy_mapping_v2.workflow.storage import atomic_record
            ledger_path = Path(self._workflow_context['stage_dir']) / f"full-omission-ledger-pass-{values['pass_number']:02d}.md"
            atomic_record(ledger_path, inventory.rows)

        def scoped(part):
            return {**values, 'ledger_summary': inventory.for_chunk(part)} if inventory is not None else values

        def run_chunk(chunk, initial_values):
            # Each task has its own agent; mutable request/audit context cannot
            # leak between concurrent source pages.
            agent = self._new_agent(ResultValidationAgent, api_key=self.api_key,
                prompt_name=prompt_name, model=self.models.agent_5_model,
                reasoning_effort=self.models.agent_5_reasoning, audit_logger=self._audit())
            return _run_chunk_stage_with_split(initial_chunks=[chunk],
                stage=stage, audit_logger=self._audit(),
                runner=lambda part: getattr(agent, prompt_name)(chunk=part, country=runtime.record.country,
                    source_filename=runtime.record.exact_uploaded_filename,
                    **(initial_values if part is chunk else scoped(part))))

        scheduler = self._workflow_context['page_scheduler']
        # A page limit alone does not bound repeated document-ledger tokens.
        # Keep complete source facts, but reduce simultaneous large contexts.
        from policy_mapping_v2.workflow.network import validation_context_capacity
        chunk_values = [scoped(chunk) for chunk in runtime.chunks]
        settings = self._workflow_context.get('settings', {})
        estimates = [validation_context_capacity(item, settings) for item in chunk_values]
        workers=min((item[0] for item in estimates),default=1)
        estimated=max((item[1] for item in estimates),default=32768)
        self._audit().log_event(pipeline_stage=self._workflow_context.get('workflow_stage','closure'),
            event_type='VALIDATION_CONTEXT_CAPACITY',status='RUNNING',source_id=runtime.record.source_id,
            summary='Large validation contexts use fewer simultaneous requests within the shared page limit.',
            payload={'prompt_name':prompt_name,'effective_workers':workers,'estimated_tokens_per_request':estimated,
                'estimation':'UTF-8 bytes/2 plus configured output reserve (at least 32768); not provider token usage',
                'target_concurrent_tokens':2_000_000,'source_content_truncated':False,
                'ledger_view':'compact_source_inventory_and_page_evidence' if inventory is not None else 'full_context',
                'full_ledger_artifact':str(ledger_path) if inventory is not None else None,
                'full_factual_ledger_sha256':inventory.header['full_factual_ledger_sha256'] if inventory is not None else None})
        jobs = iter(enumerate(zip(runtime.chunks, chunk_values)))
        in_flight, finished = {}, []

        def submit(index, job):
            chunk, chunk_input = job
            future = scheduler.submit(chunk, lambda current: run_chunk(current, chunk_input))
            in_flight[future] = index

        for index, job in islice(jobs, workers):
            submit(index, job)
        while in_flight:
            completed, _ = wait(in_flight, return_when=FIRST_COMPLETED)
            finished.extend((in_flight.pop(future), future) for future in completed)
            for index, job in islice(jobs, len(completed)):
                submit(index, job)
        outputs, audits, failures = [], [], []
        # Collect every sibling before surfacing a failure. Successful provider
        # receipts stay reusable, while unproven coverage never closes a source.
        for _, future in sorted(finished):
            try:
                chunk_outputs, chunk_audits = future.result()
                outputs.extend(chunk_outputs)
                audits.extend(chunk_audits)
            except BaseException as exc:
                failures.append(exc)
        if failures:
            raise failures[0]
        covered = [page for chunk, _ in outputs for page in chunk.primary_unit_ids]
        expected = [page for chunk in runtime.chunks for page in chunk.primary_unit_ids]
        if covered != expected or len(covered) != len(set(covered)):
            raise ValueError('Concurrent validation batches did not prove exact page coverage')
        return outputs, audits

    @staticmethod
    def _ledger_summary(mapping):
        # The omission inventory compares source facts. Stage 6 owns the
        # decisions, so do not serialize its reviews merely to discard them.
        ledger = []
        common = {'policy_document', 'publisher', 'year'}
        target_fields = {'target_description', 'target', 'target_numeric_value', 'units',
                         'by_when', 'baseline_value', 'baseline_year', 'target_context'}
        for item in [*mapping.extraction.actions, *mapping.extraction.targets]:
            action = isinstance(item, PolicyActionCandidate)
            fields = common | ({'instrument_type'} if action else target_fields)
            details = item.model_dump(mode='json', include=fields)
            ledger.append({'candidate_id': item.candidate_id,
                'candidate_type': CandidateType.ACTION.value if action else CandidateType.TARGET.value,
                'page_ids': item.source_unit_ids, 'atomic_measure': item.atomic_measure,
                'wording': item.policy_action if action else f'{item.target_description}: {item.target}',
                'evidence_quote': item.evidence_quote,
                'source_details': {key: value for key, value in details.items() if value not in (None, '', [])}})
        return ledger

    def _complete_omission_audit(self, mapping):
        """Inspect the source once and adjudicate only genuinely new candidates."""
        from policy_mapping_v2.workflow.storage import atomic_record
        from policy_mapping_v2.closure.omission_repairs import VERSION as REPAIR_VERSION, plan_source_repairs
        profile = getattr(self.agent_factory, 'profile', None)
        repair_enabled = self._automatic_review and (profile is None or profile.get('omission_repair_version') == REPAIR_VERSION)
        resume = self._workflow_context.get('omission_resume', {})
        seed = resume.get(mapping.extraction.runtime.record.source_id, {}) if resume else {}
        audits = [OmissionAuditRecord.model_validate(item) for item in seed.get('omission_audits', [])]
        chunks = [ChunkAuditRecord.model_validate(item) for item in seed.get('chunk_audit', [])]
        if seed.get('complete') and mapping.extraction.runtime.record.omission_audit_complete:
            self._audit().log_event(pipeline_stage='closure', event_type='OMISSION_DISCOVERY_REUSED', status='COMPLETE',
                source_id=mapping.extraction.runtime.record.source_id,
                summary='Reused completed source discovery and adjudicated additions.',
                payload={'closure_mode': seed.get('closure_mode'),
                    'restored_stage6_candidate_ids': seed.get('restored_stage6_candidate_ids', []),
                    'passes_reused': seed.get('pass_number')})
            from policy_mapping_v2.matching.measure_reconciliation import reconcile_measures
            return (reconcile_measures(self, mapping) if self._automatic_review and not repair_enabled else mapping), audits, chunks
        source = mapping.extraction.runtime.record
        if not source.candidate_adjudication_complete and source.failure_reason.startswith("Incomplete Roadmap reviews:"):
            raise OmissionLimitReached(source.failure_reason, mapping, audits, chunks)
        number = seed.get('pass_number', 0) + 1
        self._prior_mapping = mapping
        preserved = set()
        try:
            if repair_enabled:
                from policy_mapping_v2.closure.omission_additions import candidate_ids_by_row
                preserved.update(candidate_ids_by_row(mapping, 'action_rows'))
                preserved.update(candidate_ids_by_row(mapping, 'target_rows'))
                self._omission_repair_plan = plan_source_repairs(mapping,
                    plan_followups=getattr(self, '_plan_followups', False))
            mapping, record, stage_chunks, _ = self._run_omission_audit_pass(deepcopy(mapping), pass_number=number)
        except ClosureTransportFailure as exc:
            pages = ', '.join(str(mapping.extraction.runtime.unit_lookup[page].page_number)
                              for page in exc.page_ids if page in mapping.extraction.runtime.unit_lookup)
            scope = f" on PDF pages {pages}" if pages else ''
            raise OmissionLimitReached(
                f"Stage 7 connection failure during {exc.stage.replace('_', ' ')}{scope}: {exc}",
                mapping, audits, chunks) from exc
        finally:
            self._prior_mapping = None
            self._omission_repair_plan = None
        runtime = mapping.extraction.runtime
        if record.processed_page_ids != runtime.record.expected_page_ids:
            raise ValueError("Omission discovery did not inspect every assigned page")
        audits.append(record)
        chunks.extend(stage_chunks)
        if not runtime.record.candidate_adjudication_complete:
            raise OmissionLimitReached(runtime.record.failure_reason or
                'New omission candidates still require completed Roadmap reviews.', mapping, audits, chunks)
        runtime.record.omission_audit_complete = True
        runtime.review.omission_audit_summary = record.audit_explanation
        from policy_mapping_v2.matching.measure_reconciliation import reconcile_measures
        if self._automatic_review:
            mapping = reconcile_measures(self, mapping, preserve_ids=preserved)
        closure_mode = (REPAIR_VERSION if repair_enabled else 'source-discovery-and-validated-additions-v1')
        directory = self._workflow_context.get('stage_dir')
        if directory:
            checkpoint = Path(directory) / 'omission-checkpoints' / source.source_id / f'pass-{number:02d}.md'
            atomic_record(checkpoint, {
                'mapping': dump_mapping(mapping), 'complete': True, 'pass_number': number,
                'omission_audits': [item.model_dump(mode='json') for item in audits],
                'page_scopes': [*seed.get('page_scopes', []), record.processed_page_ids],
                'chunk_audit': [item.model_dump(mode='json') for item in chunks],
                'closure_mode': closure_mode})
            self._audit().log_event(pipeline_stage='closure', event_type='OMISSION_PASS_CHECKPOINT_SAVED',
                status='SAVED', source_id=source.source_id,
                summary='Completed source discovery and validation of new candidates.',
                payload={'checkpoint': str(checkpoint.relative_to(self._workflow_context['run_dir'])),
                         'sha256': workflow_digest(checkpoint.read_bytes()), 'pass_number': number,
                         'complete': True, 'assigned_page_ids': record.processed_page_ids,
                         'omission_context_version': 'source-inventory-v1',
                         'closure_mode': closure_mode})
        return mapping, audits, chunks

    def _route_missed_candidates(self, *, extraction, outputs, mode_label):
        from policy_mapping_v2.closure.omission_additions import filter_additions
        repairs = []
        if self._workflow_context.get('workflow_stage') == 'closure':
            plan = getattr(self, '_omission_repair_plan', None)
            if plan:
                from policy_mapping_v2.closure.omission_repairs import include_local_repairs
                outputs, repairs = include_local_repairs(outputs, plan, extraction.runtime, self._audit())
            outputs = filter_additions(extraction, outputs, self._audit(), near_duplicates=self._recall_balance,
                                      extend_seats=self._recall_balance, source_repairs=repairs)
        result = super()._route_missed_candidates(extraction=extraction, outputs=outputs, mode_label=mode_label)
        if repairs:
            from policy_mapping_v2.closure.omission_repairs import record_repair_routes
            record_repair_routes(self, extraction, result[2], repairs)
        return result

    def _prepare_missed_targets(self, extraction, targets, origins):
        if not targets or not getattr(self, '_target_ranges', False):
            return
        from policy_mapping_v2.evidence.target_ranges import complete_target_ranges
        count = len(targets)
        complete_target_ranges(extraction.runtime, targets, {**extraction.target_origin_pages, **origins},
                               self._audit(), prior_targets=extraction.targets)
        extraction.next_target_sequence += len(targets) - count

    def _map_document(self, extraction):
        full_mapping = getattr(self, '_map_all_candidates', super()._map_document)
        prior = getattr(self, '_prior_mapping', None)
        if prior is None or self._workflow_context.get('workflow_stage') != 'closure':
            return self._run_full_mapping(full_mapping, extraction)
        from dataclasses import replace
        previous = {item.candidate_id: item for item in [*prior.extraction.actions, *prior.extraction.targets]}
        current = [*extraction.actions, *extraction.targets]
        changed = {item.candidate_id for item in current if item.candidate_id not in previous
                   or item.model_dump(mode='json') != previous[item.candidate_id].model_dump(mode='json')}
        missing = previous.keys() - {item.candidate_id for item in current}
        if missing:
            raise ValueError('Omission discovery removed an existing candidate: ' + ', '.join(sorted(missing)))
        subset = replace(extraction, actions=[item for item in extraction.actions if item.candidate_id in changed],
                         targets=[item for item in extraction.targets if item.candidate_id in changed])
        if changed:
            new_mapping = self._run_full_mapping(full_mapping, subset)
        else:
            new_mapping = DocumentMappingResult(extraction=subset)
        from policy_mapping_v2.closure.omission_additions import merge_mapping_decisions
        result = merge_mapping_decisions(prior, new_mapping, extraction, changed)
        if getattr(self, '_target_ranges', False):
            from policy_mapping_v2.evidence.target_ranges import reconcile_range_rows
            result = reconcile_range_rows(self, result)
        self._audit().log_event(pipeline_stage='closure', event_type='OMISSION_ADDITIONS_MAPPED', status='COMPLETE',
            source_id=extraction.runtime.record.source_id,
            summary='Preserved completed decisions and matched only new or changed candidates.',
            payload={'preserved_candidate_ids': sorted(set(previous) - changed),
                     'new_or_changed_candidate_ids': sorted(changed)})
        return result

    def _run_full_mapping(self, full_mapping, extraction):
        # Retain the immutable Stage 5 candidates for source verification during
        # the focused review. A corrected classification never rewrites them.
        previous = getattr(self, '_active_mapping_extraction', None)
        self._active_mapping_extraction = extraction
        try:
            result = full_mapping(extraction)
            if self._automatic_review:
                from policy_mapping_v2.matching.automatic_review import settle_mapping
                from policy_mapping_v2.matching.mapping_recovery import apply_instrument_overrides
                from policy_mapping_v2.matching.source_corrections import (
                    apply_source_overrides,
                    settle_source_corrections,
                )
                result = settle_source_corrections(self, settle_mapping(self, result))
                if getattr(self, '_target_ranges', False):
                    from policy_mapping_v2.evidence.target_ranges import reconcile_range_rows
                    result = reconcile_range_rows(self, result)
                if getattr(self, '_plan_robustness', False):
                    # Last decision step: no recovery path can run after these rules and gates.
                    from policy_mapping_v2.matching.plan_robustness import finalize_mapping
                    result = finalize_mapping(self, result)
                result = apply_instrument_overrides(self, result)
                result = apply_source_overrides(self, result)
            return result
        finally:
            self._active_mapping_extraction = previous

    def _roadmap_source_context(self, extraction):
        from policy_mapping_v2.rules.profiles import VERIFIED_SOURCE_PROFILES
        from policy_mapping_v2.evidence.legislative_context import bind_clause_context, clause_contexts
        candidates = [*extraction.actions, *extraction.targets]
        if self._automatic_review:
            # A saved Stage 5 extraction may carry an older context package.
            def refresh():
                bind_clause_context(extraction.runtime, candidates, self._audit(),
                                    mechanism_review=self._mechanism_review,
                                    governing_mandate=self._recall_balance)
            if self._legislative_repair:
                from policy_mapping_v2.evidence.legislative_repairs import retain_verified_locator_repairs
                retain_verified_locator_repairs(extraction.runtime, candidates, refresh)
            else:
                refresh()
        provisions = clause_contexts(extraction.runtime, candidates)
        if self._mechanism_review:
            from policy_mapping_v2.evidence.linked_provisions import VERSION, linked_provisions
            frozen_profile = getattr(self.agent_factory, 'profile', None)
            if frozen_profile is None or frozen_profile.get('linked_provisions_version') == VERSION:
                provisions = linked_provisions(extraction.runtime, candidates, provisions)
        from policy_mapping_v2.closure.omission_repairs import add_repair_context
        provisions = add_repair_context(self, extraction.runtime, candidates, provisions)
        programme = {}
        if getattr(self, '_plan_commitments', False):
            from policy_mapping_v2.evidence.plan_commitments import source_contexts
            structural = getattr(self, '_programme_evidence', False)
            programme = source_contexts(extraction.runtime, candidates,
                followups=getattr(self, '_plan_followups', False), structural=structural,
                origins={'actions': extraction.action_origin_pages, 'targets': extraction.target_origin_pages}
                if structural else None)
        return {**programme, **provisions,
                **table_commitment_contexts(extraction.runtime, candidates,
                    include_fisheries_siblings=self._workflow_context.get('settings', {}).get('profile') in VERIFIED_SOURCE_PROFILES)}

    def _source_context_payload(self, evidence):
        if evidence and evidence.get('kind') in {'legislative_clause', 'prose_programme'}:
            return {'source_clause_context': evidence}
        return super()._source_context_payload(evidence)

    def _deduplicate_candidates(self, runtime, actions, targets):
        from policy_mapping_v2.evidence.legislative_context import PROPOSED_BILL, duplicate_rank
        from policy_mapping_v2.matching.measure_reconciliation import collapse_capacity_duplicates, deduplicate_before_matching
        from policy_mapping_v2.rules.profiles import AUTOMATIC_REVIEW_PROFILES
        prior = getattr(self, '_prior_mapping', None)
        if prior is not None and self._workflow_context.get('workflow_stage') == 'closure':
            from policy_mapping_v2.closure.omission_additions import deduplicate_additions
            known = {item.candidate_id for item in [*prior.extraction.actions, *prior.extraction.targets]}
            actions, targets, decisions = deduplicate_additions(actions, targets, known)
            if getattr(self, '_plan_followups', False):
                targets, repeated = collapse_capacity_duplicates(runtime, targets, self._audit(), protected_ids=known)
                decisions.extend(repeated)
            return actions, targets, decisions
        if getattr(runtime.record, 'legal_status', '') == PROPOSED_BILL:
            actions, targets, decisions = remove_exact_same_source_duplicates(
                actions, targets, rank=lambda item: duplicate_rank(runtime, item))
            if self._workflow_context.get('settings', {}).get('profile') in AUTOMATIC_REVIEW_PROFILES:
                from policy_mapping_v2.evidence.legislative_coverage import memorandum_duplicates
                for summary, provision in memorandum_duplicates(runtime, actions):
                    actions.remove(summary)
                    decisions.append(ExtractionValidationDecision(candidate_id=summary.candidate_id,
                        candidate_type=CandidateType.ACTION, decision=ReviewDecision.REJECT,
                        error_codes=[ErrorCode.DUPLICATE_SAME_SOURCE], duplicate_of_candidate_id=provision.candidate_id,
                        explanation='A numbered provision from the same Bill supports this memorandum summary.'))
        else:
            actions, targets, decisions = super()._deduplicate_candidates(runtime, actions, targets)
        if getattr(self, '_plan_followups', False):
            targets, repeated = collapse_capacity_duplicates(runtime, targets, self._audit())
            decisions.extend(repeated)
        actions, targets, semantic = (deduplicate_before_matching(self, runtime, actions, targets)
                                     if self._automatic_review else (actions, targets, []))
        return actions, targets, [*decisions, *semantic]

    def _validate_policy_mappings(self, runtime, payload):
        from policy_mapping_v2.evidence.legislative_context import PROPOSED_BILL, SOURCE_NOTE, is_proposal
        from policy_mapping_v2.rules.profiles import PROPOSAL_PROFILES
        from policy_mapping_v2.rules.proposal_status import label_mapping_decisions
        proposal_aware = self._workflow_context.get('settings', {}).get('profile') in PROPOSAL_PROFILES
        if not proposal_aware and getattr(runtime.record, 'legal_status', '') == PROPOSED_BILL:
            decisions = [MappingValidationDecision(candidate_id=item['candidate_id'],
                candidate_type=CandidateType(item['candidate_type']), decision=ReviewDecision.REJECT,
                validated_outcome=MatchOutcome.EXCLUDE, failed_gates=['G2'],
                error_codes=[ErrorCode.OPERATIVE_STATUS_UNVERIFIED],
                explanation=SOURCE_NOTE + ' The Roadmap review records the proposed provision for reference.')
                for item in payload]
            self._audit().log_event(pipeline_stage='mapping', event_type='PROPOSED_BILL_EXPORT_GATE', status='RECORDED',
                source_id=runtime.record.source_id, candidate_ids=[item.candidate_id for item in decisions],
                summary='Applied the same operative-source gate to all proposals in this Bill.',
                payload={'legal_status': PROPOSED_BILL})
            return decisions
        extraction = getattr(self, '_active_mapping_extraction', None)
        range_pairs = []
        if getattr(self, '_target_ranges', False) and extraction is not None and extraction.targets:
            from policy_mapping_v2.evidence.target_ranges import range_review_payload, verified_range_pairs
            range_pairs = verified_range_pairs(runtime, extraction.targets, extraction.target_origin_pages)
            if range_pairs:
                payload = range_review_payload(range_pairs, payload)
        decisions = self._review_policy_mappings(runtime, payload)
        if self._automatic_review and extraction is not None:
            from policy_mapping_v2.matching.mapping_recovery import review_exclusions
            decisions = review_exclusions(self, runtime, payload, decisions, extraction)
            from policy_mapping_v2.matching.source_corrections import resolve_corrections
            decisions = resolve_corrections(self, runtime, payload, decisions, extraction)
        if getattr(self, '_plan_followups', False):
            from policy_mapping_v2.matching.recall_balance import plan_water_scope_gate
            items = {item['candidate_id']: item for item in payload}
            decisions = [plan_water_scope_gate(self, decision, items[decision.candidate_id],
                source_id=runtime.record.source_id) for decision in decisions]
        if range_pairs:
            from policy_mapping_v2.evidence.target_ranges import protect_range_endpoints
            decisions = protect_range_endpoints(range_pairs, payload, decisions, self._audit())
        if proposal_aware:
            return label_mapping_decisions(decisions, proposal=is_proposal(runtime.record))
        return decisions

    def _review_policy_mappings(self, runtime, payload):
        prior = getattr(self, "_prior_mapping", None)
        if prior is None:
            return super()._validate_policy_mappings(runtime, payload)
        from policy_mapping_v2.matching.validation_reuse import unchanged_validations
        stage = self._workflow_context.get("workflow_stage", "closure")
        retained = unchanged_validations(prior, runtime, payload, self._roadmap_source_context(prior.extraction),
                                         include_rejections=stage == "mapping")
        pending = [item for item in payload if item["candidate_id"] not in retained]
        reviewed = super()._validate_policy_mappings(runtime, pending)
        if not retained:
            return reviewed
        from policy_mapping_v2.matching.mapping_recovery import (
            independent_instrument_enabled,
            retain_instrument_overrides,
        )
        if independent_instrument_enabled(self):
            from policy_mapping_v2.matching.source_corrections import retain_source_overrides
            retain_instrument_overrides(self, prior, retained)
            retain_source_overrides(self, prior, retained)
        self._audit().log_event(pipeline_stage=stage, event_type="UNCHANGED_VALIDATION_RETAINED",
            status="PASSED", source_id=runtime.record.source_id, candidate_ids=list(retained),
            summary="Retained Agent 5 decisions whose candidate, source evidence and initial match were unchanged.",
            payload={"retained": len(retained), "new_or_changed": len(pending)})
        by_id = {**retained, **{item.candidate_id: item for item in reviewed}}
        return [by_id[item["candidate_id"]] for item in payload if item["candidate_id"] in by_id]

    def _run_zero_row_pass(self, mapping, *, pass_number):
        # The base pass mutates its extraction as it adds recovered candidates.
        # Keep an independent baseline so another closure path can't silently
        # rematch Stage 6 exclusions on a zero-row document.
        prior = getattr(self, '_prior_mapping', None)
        self._prior_mapping = mapping
        previous_summary = mapping.extraction.runtime.review.zero_row_challenge_summary
        try:
            mapping, audit, complete = super()._run_zero_row_pass(deepcopy(mapping), pass_number=pass_number)
        finally:
            self._prior_mapping = prior
        source = mapping.extraction.runtime.record
        if not source.candidate_adjudication_complete and source.failure_reason.startswith("Incomplete Roadmap reviews:"):
            raise OmissionLimitReached(source.failure_reason, mapping, [], audit)
        if previous_summary:
            review = mapping.extraction.runtime.review
            review.zero_row_challenge_summary = previous_summary + '\n\n' + review.zero_row_challenge_summary
        return mapping, audit, complete

    def _source_gate_candidates(self, **kwargs):
        runtime = kwargs["runtime"]
        coverage_reviews = kwargs.pop('coverage_reviews', None)
        prose_failures = kwargs.pop('prose_failures', None)
        from policy_mapping_v2.workflow.visual_progress import VisualProgress
        from policy_mapping_v2.evidence.visual_reuse import restore_visual_sources
        from policy_mapping_v2.extraction.table_context import fill_linked_target_periods
        from policy_mapping_v2.matching.matching_v28 import enabled
        from policy_mapping_v2.rules.profiles import AUTOMATIC_REVIEW_PROFILES, VERIFIED_SOURCE_PROFILES
        contextual = enabled(self._workflow_context.get('roadmap_snapshot'))
        profile = self._workflow_context.get('settings', {}).get('profile')
        verified_fields = profile in VERIFIED_SOURCE_PROFILES
        prose_enabled = contextual and self._workflow_context.get('prose_recovery', True)
        candidates = [*kwargs['actions'], *kwargs['targets']]
        from policy_mapping_v2.evidence.legislative_context import (
            append_clause_locators,
            bind_clause_context,
            bind_legal_status,
            PROPOSED_BILL,
        )
        if contextual:
            bind_legal_status(runtime, self._audit())
        bill = getattr(runtime.record, 'legal_status', '') == PROPOSED_BILL
        if verified_fields:
            from policy_mapping_v2.evidence.source_fields import bind_publication_year
            bind_publication_year(runtime, candidates, self._audit())
        if contextual:
            from policy_mapping_v2.evidence.source_locators import bind_page_locators, bind_candidate_locators
            bind_page_locators(runtime)
            for kind in ("action", "target"):
                bind_candidate_locators(runtime, kwargs[kind + "s"], kwargs[kind + "_origin_pages"], self._audit())
        if bill and self._legislative_repair:
            from policy_mapping_v2.evidence.legislative_repairs import repair_legislative_quote_groups
            repair_legislative_quote_groups(runtime, (
                (kwargs['actions'], kwargs['action_origin_pages']),
                (kwargs['targets'], kwargs['target_origin_pages']),
            ), self._audit())
        if prose_enabled:
            from policy_mapping_v2.evidence.prose_evidence import repair_prose_quotes
            def prepare_images(page_ids):
                for page_id in page_ids:
                    runtime.unit_lookup[page_id].image_path = None
                source = {'source_id': runtime.record.source_id, 'pdf_sha256': runtime.record.authoritative_pdf_sha256,
                          'source_pdf_path': runtime.snapshot.authoritative_pdf_path}
                _prepare_runtime_images(runtime, source, {**self._workflow_context, 'include_images': True,
                    'focused_page_image_ids': page_ids, 'table_images_only': True, 'essential_images_only': True})
                for page_id in page_ids:
                    unit = runtime.unit_lookup[page_id]
                    if unit.image_path and unit.image_path.is_file():
                        unit.metadata['policy_image_sha256'] = sha256(unit.image_path.read_bytes()).hexdigest()
                if hasattr(self.agent_factory, 'register_runtime'):
                    self.agent_factory.register_runtime(runtime)
            repair_prose_quotes(runtime, (
                (kwargs['actions'], kwargs['action_origin_pages']),
                (kwargs['targets'], kwargs['target_origin_pages']),
            ), self._audit(), self.agent_factory, prepare_images=prepare_images, failures=prose_failures,
               allow_continuations=profile in AUTOMATIC_REVIEW_PROFILES,
               review_damaged_actions=bill and profile in AUTOMATIC_REVIEW_PROFILES,
               scheduler=self._workflow_context.get('page_scheduler'))
        contexts = repair_table_fields(runtime, kwargs["actions"], kwargs["targets"], self._audit())
        fill_linked_target_periods(runtime, [target for target in kwargs["targets"]
                                             if target.candidate_id not in contexts], self._audit())
        if not verified_fields:
            restore_visual_sources(self.agent_factory, runtime, candidates, self._audit())
        if contextual:
            from policy_mapping_v2.evidence.evidence_repair import repair_candidate_quotes
            repaired = repair_candidate_quotes(runtime,candidates,self._audit(),table_contexts=contexts)
            if verified_fields:
                from policy_mapping_v2.evidence.source_fields import SCALE, normalize_table_units
                targets = [target for target in kwargs["targets"] if SCALE.fullmatch(target.units.strip())]
                contexts.update(table_commitment_contexts(runtime, [target for target in targets
                    if target.candidate_id in repaired and target.candidate_id not in contexts]))
                normalize_table_units(targets, contexts, self._audit())
                restore_visual_sources(self.agent_factory, runtime, candidates, self._audit())
        if getattr(self, '_plan_robustness', False) and not bill:
            from policy_mapping_v2.matching.plan_robustness import complete_quotes, normalize_baseline_qualifiers
            complete_quotes(runtime, candidates, self._audit())
            normalize_baseline_qualifiers(runtime, kwargs['targets'], self._audit())
        units = [unit for unit in runtime.snapshot.units if unit.metadata.get('table_image_primary')
                 and any(unit.unit_id in candidate.source_unit_ids for candidate in candidates)]
        progress = VisualProgress(self._workflow_context, runtime.record.source_id,
            runtime.record.exact_uploaded_filename, units)
        tasks = []
        # Recovered/revised table candidates pass the same visual source gate.
        for unit in units:
            known = json.loads(unit.metadata.get("visual_evidence_proofs", "[]"))
            ids = {(proof["candidate_id"], proof["candidate_sha256"]) for proof in known if proof_context_matches(runtime,unit,proof)}
            selected = [candidate for candidate in [*kwargs["actions"], *kwargs["targets"]]
                        if unit.unit_id in candidate.source_unit_ids and
                        (candidate.candidate_id, workflow_digest(candidate.model_dump(mode="json"))) not in ids]
            if not selected:
                progress.update(unit.unit_id, 'reused')
                continue
            tasks.append((unit, selected))
        def audit(task):
            unit, selected = task
            progress.update(unit.unit_id, 'running')
            try:
                verify_visual_sources(self.agent_factory, runtime, selected, self._audit(), page_ids={unit.unit_id})
                progress.update(unit.unit_id, 'complete')
            except (Exception, ClosureTransportFailure) as exc:
                progress.update(unit.unit_id, 'failed', str(exc))
                failures.append(exc)
                self._audit().log_error(pipeline_stage="table_visual_source_audit", component="Visual evidence gate",
                    source_id=runtime.record.source_id, page_ids=[unit.unit_id], error=exc,
                    resolution_status="UNRESOLVED")
            except BaseException:
                progress.update(unit.unit_id, 'interrupted')
                raise
        scheduler = self._workflow_context.get('page_scheduler')
        failures = []
        if scheduler:
            futures = [(unit, scheduler.submit(DocumentChunk(chunk_id=f'{runtime.record.source_id}-EVIDENCE-{unit.page_number}',
                source_id=runtime.record.source_id, primary_units=[unit], context_before=context_units(runtime,unit), context_after=[]),
                lambda chunk, task=(unit, selected): audit(task))) for unit, selected in tasks]
            for unit, future in futures:
                try:
                    future.result()
                except BaseException as exc:
                    progress.update(unit.unit_id, 'interrupted', str(exc))
                    failures.append(exc)
            if failures:
                raise failures[0]
        else:
            for task in tasks:
                audit(task)
        if failures:
            raise failures[0]
        if hasattr(self.agent_factory, "register_runtime"):
            self.agent_factory.register_runtime(runtime)
        actions, targets, decisions = self._filter_source_evidence(**kwargs)
        if bill and prose_enabled and profile in AUTOMATIC_REVIEW_PROFILES and coverage_reviews is not None:
            from policy_mapping_v2.evidence.legislative_coverage import recover_reporting_duties
            recovered = recover_reporting_duties(runtime, actions, kwargs['action_origin_pages'],
                self._audit(), self.agent_factory, first_sequence=len(kwargs['actions']) + 1,
                prepare_images=prepare_images, reviews=coverage_reviews, failures=prose_failures,
                lettered_items=self._recall_balance,
                include_legacy_rules=not getattr(self, '_general_workflow', False),
                general_lists=getattr(self, '_general_workflow', False),
                scheduler=self._workflow_context.get('page_scheduler'))
            if recovered:
                kwargs['actions'].extend(recovered)
                checked, _, rejected = self._filter_source_evidence(**{**kwargs, 'actions': recovered, 'targets': []})
                retained_ids = {action.candidate_id for action in [*actions, *checked]}
                recovered_ids = {action.candidate_id for action in checked}
                for review in coverage_reviews:
                    combined_id = review.get('combined_candidate_id')
                    if not combined_id:
                        continue
                    report_id, assistance_id = review.get('candidate_id'), review.get('assistance_candidate_id')
                    if {report_id, assistance_id} <= retained_ids:
                        actions = [item for item in actions if item.candidate_id != combined_id]
                        decisions.append(ExtractionValidationDecision(candidate_id=combined_id, candidate_type=CandidateType.ACTION,
                            decision=ReviewDecision.REJECT, error_codes=[ErrorCode.DUPLICATE_SAME_SOURCE],
                            duplicate_of_candidate_id=report_id,
                            explanation='Superseded by separately verified reporting and inspection-assistance duties.'))
                        review['combined_action_status'] = 'superseded_by_verified_duties'
                    else:
                        incomplete_ids = {report_id, assistance_id} & recovered_ids
                        checked = [item for item in checked if item.candidate_id not in incomplete_ids]
                        decisions.extend(ExtractionValidationDecision(candidate_id=identity, candidate_type=CandidateType.ACTION,
                            decision=ReviewDecision.REJECT, error_codes=[ErrorCode.DUPLICATE_SAME_SOURCE],
                            duplicate_of_candidate_id=combined_id,
                            explanation='Retained the existing combined action because the split was only partly verified.')
                            for identity in sorted(incomplete_ids))
                        review['combined_action_status'] = 'retained_pending_complete_verification'
                actions.extend(checked)
                decisions.extend(rejected)
                rejection_codes = {item.candidate_id: [code.value for code in item.error_codes] for item in rejected}
                for review in coverage_reviews:
                    if codes := rejection_codes.get(review.get('candidate_id')):
                        review.update(status='recovered_but_source_rejected', error_codes=codes)
                    if codes := rejection_codes.get(review.get('assistance_candidate_id')):
                        review.update(assistance_duty_status='recovered_but_source_rejected', assistance_error_codes=codes)
            if coverage_reviews:
                pages = {review[key] for review in coverage_reviews
                         for key in ('page_id', 'continuation_page_id') if review.get(key)}
                self._audit().log_event(pipeline_stage='workflow_evidence', event_type='LEGISLATIVE_REPORTING_COVERAGE',
                    status='RECORDED', source_id=runtime.record.source_id, page_ids=sorted(pages),
                    summary='Reviewed uncovered legislative provisions after candidate evidence checks.', payload={'reviews': coverage_reviews})
        if bill:
            bind_clause_context(runtime, [*actions, *targets], self._audit(),
                                mechanism_review=self._mechanism_review,
                                governing_mandate=self._recall_balance)
            append_clause_locators(runtime, [*actions, *targets])
        return actions, targets, decisions

    def _filter_source_evidence(self, **kwargs):
        runtime = kwargs['runtime']
        _, _, decisions = super()._source_gate_candidates(**kwargs)
        rejections = {row.candidate_id: row for row in decisions}
        for candidate in [*kwargs['actions'], *kwargs['targets']]:
            rejection = rejections.get(candidate.candidate_id)
            if (rejection and rejection.error_codes == [ErrorCode.NON_VERBATIM_QUOTE]
                    and visual_proof(candidate, runtime.unit_lookup, prose_only=True) is True):
                del rejections[candidate.candidate_id]
        actions = [candidate for candidate in kwargs['actions'] if candidate.candidate_id not in rejections]
        targets = [candidate for candidate in kwargs['targets'] if candidate.candidate_id not in rejections]
        decisions = list(rejections.values())
        for candidates, kind in ((actions, CandidateType.ACTION), (targets, CandidateType.TARGET)):
            for candidate in candidates[:]:
                if not table_evidence_has_one_row(candidate, runtime.unit_lookup):
                    candidates.remove(candidate)
                    decisions.append(ExtractionValidationDecision(
                        candidate_id=candidate.candidate_id, candidate_type=kind,
                        decision=ReviewDecision.REJECT, error_codes=[ErrorCode.INCOMPLETE_EVIDENCE],
                        explanation="Pipe-delimited table evidence cannot be grounded in one explicit table row "
                            "with its own spanning cells and column headings; cross-row or cross-table combinations are rejected."))
        return actions, targets, decisions


def table_evidence_has_one_row(candidate, unit_lookup):
    """Do not combine a target's label and value from unrelated source rows."""
    evidence = original_evidence_part(candidate.evidence_quote)
    if '|' not in evidence and not any(unit_lookup[page].metadata.get('table_image_primary')
                                       for page in candidate.source_unit_ids):
        return True
    proof = visual_proof(candidate, unit_lookup)
    if proof is not None:
        return proof
    if "|" not in evidence:
        return True
    pieces = [normalize_text(piece) for piece in re.split(r"[|\n]+", evidence) if normalize_text(piece)]
    if len(pieces) < 2:
        return False
    def occurs(piece, value):
        # A 30-percent value cannot be proved merely by a 2030 header or 30.5.
        boundary = r"[\w.,]" if re.fullmatch(r"[-+\d.,%]+", piece) else r"\w"
        return re.search(r"(?<!" + boundary + ")" + re.escape(piece) + r"(?!" + boundary + ")", value) is not None
    for identity in candidate.source_unit_ids:
        unit = unit_lookup[identity]
        raw = unit.metadata.get("tables", "[]")
        try:
            tables = json.loads(raw) if isinstance(raw, str) else raw
        except (TypeError, ValueError):
            continue
        for table in tables:
            headers = [normalize_text(cell["text"]) for cell in table["cells"] if cell.get("is_header")]
            for row in range(table["row_count"]):
                values = [normalize_text(cell["text"]) for cell in table["cells"]
                          if not cell.get("is_header") and cell["row"] <= row < cell["row"] + cell.get("row_span", 1)]
                if values and any(any(occurs(piece, value) for value in values) for piece in pieces) and all(
                    any(occurs(piece, value) for value in [*values, *headers]) for piece in pieces
                ):
                    return True
    return False


class Bridge:
    """Run one separately resumable analytical stage on JSON checkpoints."""

    def run(self, stage: str, inputs: dict, context: dict) -> dict:
        if stage not in STAGES:
            raise ValueError(f"Unknown policy-mapping stage: {stage}")
        pipeline = WorkflowPipeline(context)
        previous = inputs.get("previous", inputs.get("outputs", {}))
        documents = deepcopy(inputs.get("documents", []))
        if isinstance(documents, dict):
            documents = documents["documents"]
        if not documents:
            raise ValueError("At least one imported document is required")
        if len({item["source_id"] for item in documents}) != len(documents):
            raise ValueError("Imported source IDs are duplicated")
        if stage == "export":
            return self._export(documents, previous, context, pipeline)
        result = {"schema_version": VERSION, "stage": stage, "documents": [], "partial": False}
        source_stage = {"mapping": "evidence", "closure": "mapping"}.get(stage)
        prior_by_id = {item["source_id"]: item for item in previous.get(source_stage, {}).get("documents", [])}
        partial_mappings = {row["source_id"]: row["mapping"]
                            for row in previous.get("mapping", {}).get("documents", [])
                            if stage == "mapping" and row["status"] == "partial" and "mapping" in row}
        for document in documents:
            check = context.get("check_cancel")
            if check:
                check()
            source_id = document["source_id"]
            row = {"source_id": source_id, "filename": document["filename"],
                   "upstream_content_partial": document.get("status") != "complete"}
            current_mapping = current_extraction = None
            try:
                if stage in ("actions", "targets"):
                    row.update(self._branch(stage, document, context, pipeline, previous))
                elif stage == "evidence":
                    row.update(self._evidence(document, previous, context, pipeline))
                else:
                    parent = prior_by_id.get(source_id)
                    if not parent or parent["status"] not in {"complete", "partial"}:
                        raise ValueError(f"{source_stage} has no successful result for {source_id}")
                    if stage == "mapping":
                        current_extraction = load_extraction(parent["extraction"])
                        _prepare_analytical_runtime(current_extraction.runtime, context)
                        if pipeline._legislative_repair:
                            from policy_mapping_v2.evidence.legislative_repairs import (
                                prepare_mapping_evidence,
                            )
                            screening = next((branch for branch in previous.get("actions", {}).get("documents", [])
                                              if branch["source_id"] == source_id), None)
                            prepare_mapping_evidence(current_extraction, screening, context["logger"],
                                                     split_lettered=pipeline._recall_balance)
                            if pipeline._recall_balance:
                                from policy_mapping_v2.evidence.measure_wording import revise_measures
                                revise_measures(pipeline, current_extraction, context["logger"])
                            if hasattr(pipeline.agent_factory, "register_runtime"):
                                pipeline.agent_factory.register_runtime(current_extraction.runtime)
                        try:
                            if source_id in partial_mappings:
                                pipeline._prior_mapping = load_mapping(partial_mappings[source_id])
                            mapping = pipeline._map_document(current_extraction)
                        finally:
                            pipeline._prior_mapping = None
                        record = mapping.extraction.runtime.record
                        row.update(status="partial" if parent["status"] == "partial" or
                                   not record.candidate_adjudication_complete else "complete",
                                   mapping=dump_mapping(mapping))
                        from policy_mapping_v2.evidence.legislative_context import (
                            PROPOSED_BILL,
                            proposed_matches,
                            SOURCE_NOTE,
                        )
                        if record.legal_status == PROPOSED_BILL:
                            row.update(source_status_note=SOURCE_NOTE, proposed_roadmap_matches=proposed_matches(mapping))
                        if not record.candidate_adjudication_complete:
                            row["error"] = record.failure_reason
                            prefix = "Incomplete Roadmap reviews: "
                            if record.failure_reason.startswith(prefix):
                                pending = set(record.failure_reason.removeprefix(prefix).split(", "))
                                reasons = {item.candidate_id: item.explanation for item in mapping.mapping_validations}
                                row["pending_reviews"] = [
                                    {"candidate_id": item.candidate_id, "source": document["filename"],
                                     "page": item.page_or_section, "commitment": (item.policy_action
                                         if isinstance(item, PolicyActionCandidate) else item.target_description),
                                     "reason": reasons.get(item.candidate_id, "")}
                                    for item in [*mapping.extraction.actions, *mapping.extraction.targets]
                                    if item.candidate_id in pending
                                ]
                    else:
                        mapping = load_mapping(parent["mapping"])
                        current_mapping = mapping
                        from policy_mapping_v2.evidence.legislative_context import PROPOSED_BILL, SOURCE_NOTE
                        from policy_mapping_v2.rules.profiles import PROPOSAL_PROFILES
                        record = mapping.extraction.runtime.record
                        if (context.get('settings', {}).get('profile') not in PROPOSAL_PROFILES
                                and record.legal_status == PROPOSED_BILL and record.candidate_adjudication_complete):
                            pipeline._finalize_record_counts(mapping)
                            pipeline._set_source_disposition(record, FinalDisposition.INELIGIBLE, SOURCE_NOTE)
                            review = mapping.extraction.runtime.review
                            review.final_document_disposition = record.final_disposition
                            review.current_review_state = record.current_review_state
                            row.update(status='complete', mapping=dump_mapping(mapping), omission_audits=[],
                                       chunk_audit=[], source_status_note=SOURCE_NOTE)
                            result['documents'].append(row)
                            if context.get('stage_progress'):
                                context['stage_progress'].document_finished(stage, row)
                            continue
                        _prepare_analytical_runtime(mapping.extraction.runtime, context)
                        mapping, audits, chunks = pipeline._complete_omission_audit(mapping)
                        current_mapping = mapping
                        if not mapping.action_rows and not mapping.target_rows:
                            try:
                                mapping, zero_chunks = pipeline._complete_zero_row_challenge(mapping)
                            except OmissionLimitReached as exc:
                                raise OmissionLimitReached(str(exc), exc.mapping, audits, chunks + exc.chunks) from exc
                            chunks.extend(zero_chunks)
                        pipeline._finalize_record_counts(mapping)
                        record = mapping.extraction.runtime.record
                        disposition = (FinalDisposition.INCLUDED_ORIGINAL if mapping.action_rows or mapping.target_rows
                                       else FinalDisposition.REVIEWED_ZERO)
                        if not record.omission_audit_complete or (disposition == FinalDisposition.REVIEWED_ZERO
                                                                  and not record.zero_row_challenge_complete):
                            raise ValueError("Document omission or zero-row closure is incomplete")
                        pipeline._set_source_disposition(record, disposition, "Controlled workflow document closure completed.")
                        review = mapping.extraction.runtime.review
                        review.final_document_disposition = disposition
                        review.current_review_state = record.current_review_state
                        row.update(status="partial" if parent["status"] == "partial" else "complete", mapping=dump_mapping(mapping),
                                   omission_audits=[item.model_dump(mode="json") for item in audits],
                                   chunk_audit=[item.model_dump(mode="json") for item in chunks])
            except OmissionLimitReached as exc:
                row.update(exc.partial_row(pipeline, dump_mapping))
                failure = exc.__cause__
                if isinstance(failure, ClosureTransportFailure):
                    lookup = exc.mapping.extraction.runtime.unit_lookup
                    row['failed_pages'] = sorted({lookup[page].page_number for page in failure.page_ids
                                                  if page in lookup})
                    row['closure_transport_failure'] = True
                context["logger"].log_event(
                    pipeline_stage="closure", event_type=("OMISSION_TRANSPORT_PARTIAL_EXPORT"
                        if isinstance(failure, ClosureTransportFailure) else "OMISSION_LIMIT_PARTIAL_EXPORT"
                        if exc.mapping.extraction.runtime.record.candidate_adjudication_complete
                        else "ROADMAP_REVIEW_PARTIAL_EXPORT"),
                    status="PARTIAL", source_id=source_id, summary=str(exc))
            except Exception as exc:
                if current_mapping is not None:
                    row["partial_mapping"] = dump_mapping(current_mapping)
                elif current_extraction is not None:
                    row["partial_extraction"] = dump_extraction(current_extraction)
                context["logger"].log_error(
                    pipeline_stage=f"workflow_{stage}", component="Policy workflow stage bridge",
                    error=exc, source_id=source_id, resolution_status="UNRESOLVED")
                row.update(status="failed", error=str(exc), error_type=type(exc).__name__)
            result["documents"].append(row)
            if context.get('stage_progress'):
                context['stage_progress'].document_finished(stage, row)
        result["partial"] = any(row["status"] != "complete" or row["upstream_content_partial"] for row in result["documents"])
        result["summary"] = {"documents": len(documents),
            "completed": sum(row["status"] == "complete" for row in result["documents"]),
            "partial": sum(row["status"] == "partial" for row in result["documents"]),
            "failed": sum(row["status"] == "failed" for row in result["documents"])}
        return result

    def _branch(self, stage, document, context, pipeline, previous=None):
        runtime = _runtime_for_document(document, context)
        is_action = stage == "actions"
        legislative = is_action and pipeline._legislative_discovery_enabled(runtime)
        from policy_mapping_v2.evidence.plan_coverage import is_plan_document, page_has_substantive_numbers
        general_v1 = getattr(pipeline, '_general_workflow', False)
        plan_cues = getattr(pipeline, '_plan_robustness', False) and is_plan_document(runtime)
        number = 1 if is_action else 2
        def runner(chunk):
            if context.get("check_cancel"):
                context["check_cancel"]()
            agent = pipeline._new_agent(
                PolicyActionExtractionAgent if is_action else PolicyTargetExtractionAgent,
                api_key=pipeline.api_key, model=getattr(pipeline.models, f"agent_{number}_model"),
                reasoning_effort=getattr(pipeline.models, f"agent_{number}_reasoning"), audit_logger=context["logger"],
            )
            if legislative:
                from policy_mapping_v2.evidence.legislative_discovery import with_extraction_checklist
                agent.structured_call = with_extraction_checklist(agent.structured_call, chunk)
            elif plan_cues:
                from policy_mapping_v2.evidence.plan_coverage import with_plan_checklist
                agent.structured_call = with_plan_checklist(agent.structured_call, chunk,
                                                            kind='action' if is_action else 'target',
                                                            include_coordinated=general_v1)
            if not is_action and general_v1 and '-NUMRETRY-' in chunk.chunk_id:
                from policy_mapping_v2.matching.general_rules import NUMERIC_RETRY_NOTE
                base_call = agent.structured_call
                note_msg = {'role': 'user', 'content': [{'type': 'input_text', 'text': NUMERIC_RETRY_NOTE}]}
                def retried_call(**request):
                    return base_call(**{**request, 'input_items': [*request['input_items'], note_msg]})
                agent.structured_call = retried_call
            return agent.run(chunk=chunk, country=context["country"], source_filename=document["filename"],
                             official_title=runtime.record.complete_official_title, year=runtime.record.year,
                             publisher=runtime.record.publisher)
        prior = next((row for row in (previous or {}).get(stage, {}).get("documents", [])
                      if row["source_id"] == document["source_id"] and row["status"] == "partial"), None)
        if prior and prior["runtime"]["record"]["normalized_text_sha256"] != runtime.record.normalized_text_sha256:
            raise ValueError("Previous partial screening belongs to a different content version")
        numeric_retry_check = None
        if not is_action and general_v1:
            def numeric_retry_check(unit, output):
                if not page_has_substantive_numbers(unit):
                    return False
                emitted = output.get("targets") or []
                return not any(unit.unit_id in (item.get("source_unit_ids") or []) for item in emitted)
        outputs, processed, errors, audits = run_pages(runtime, runner,
            stage=f"agent_{number}_{'action' if is_action else 'target'}_extraction", logger=context["logger"],
            serialize_chunk=_chunk_json, previous=prior, scheduler=context.get('page_scheduler'),
            progress=context.get('stage_progress'), progress_stage=stage,
            retry_empty_numeric_pages=numeric_retry_check)
        expected = runtime.record.expected_page_ids
        complete = not errors and processed == expected
        context["logger"].log_page_coverage(
            source_id=document["source_id"], document_name=document["filename"], agent_number=number,
            pipeline_stage=f"workflow_{stage}", expected_page_ids=expected, assigned_page_ids=expected,
            processed_page_ids=processed, failed_page_ids=[page for page in expected if page not in processed],
            hard_gate_passed=complete, explanation="Independent extraction branch coverage barrier.")
        return {"status": "complete" if complete else ("partial" if outputs else "failed"), "outputs": outputs,
                "chunk_audit": audits, "errors": errors, "processed_page_ids": processed,
                "expected_page_ids": expected, "runtime": dump_runtime(runtime)}

    def _evidence(self, document, previous, context, pipeline):
        runtime = _runtime_for_document(document, context)
        branches = {}
        for stage in ("actions", "targets"):
            branch = next((item for item in previous.get(stage, {}).get("documents", [])
                           if item["source_id"] == document["source_id"]), None)
            if not branch:
                raise ValueError(f"Independent {stage} branch has no extraction checkpoint")
            if not set(branch.get("processed_page_ids", [])).issubset(runtime.record.expected_page_ids):
                raise ValueError(f"Independent {stage} branch contains foreign coverage")
            prior_record = branch["runtime"]["record"]
            if prior_record["authoritative_pdf_sha256"] != runtime.record.authoritative_pdf_sha256 or prior_record["normalized_text_sha256"] != runtime.record.normalized_text_sha256:
                raise ValueError("Extraction branch belongs to a different frozen document version")
            branches[stage] = branch
        gaps = {stage: [page for page in runtime.record.expected_page_ids
                        if page not in set(branch['processed_page_ids'])]
                for stage, branch in branches.items()}
        if any(gaps.values()):
            raise ValueError('Evidence checks deferred: policy screening is incomplete. '
                + '; '.join(f"{stage}: {len(pages)} unresolved pages ({', '.join(pages)})"
                            for stage, pages in gaps.items() if pages)
                + '. Recover or retry these pages before making visual-audit requests.')
        if not any(branch.get("outputs") for branch in branches.values()):
            raise ValueError("Neither independent branch has any usable extraction response")
        actions, targets, origins, audits = [], [], {}, []
        review = runtime.review
        for stage, model, converter, destination in (
            ("actions", ChunkActionExtractionOutput, _draft_to_action_candidate, actions),
            ("targets", ChunkTargetExtractionOutput, _draft_to_target_candidate, targets),
        ):
            stage_origins = {}
            for item in branches[stage]["outputs"]:
                from policy_mapping_v2.matching.matching_v28 import enabled
                from policy_mapping_v2.workflow.response_normalization import normalize_policy_response
                values,changes=normalize_policy_response(item['output'],model,
                    scale_baselines=enabled(context.get('roadmap_snapshot')))
                output = model.model_validate(values)
                if changes:
                    context['logger'].log_event(pipeline_stage='workflow_evidence',
                        event_type='FROZEN_SCREENING_FIELDS_NORMALIZED',status='NORMALIZED',source_id=document['source_id'],
                        summary='Applied explicit mechanical field repairs to derived candidates; original screening preserved.',
                        payload={'changes':changes,'chunk_id':item['chunk']['chunk_id']})
                chunk = _chunk_load(item["chunk"], runtime.unit_lookup)
                stage_origins[chunk.chunk_id] = set(chunk.primary_unit_ids)
                review.rejection_records.extend(output.rejected_candidates)
                for draft in getattr(output, stage):
                    candidate = converter(draft, record=runtime.record, chunk_id=chunk.chunk_id,
                                          sequence=len(destination) + 1)
                    destination.append(candidate)
            origins[stage] = stage_origins
            audits.extend(ChunkAuditRecord.model_validate(item) for item in branches[stage]["chunk_audit"])
        pipeline._update_metadata_from_candidates(runtime, actions, targets)
        range_ids = set()
        if getattr(pipeline, '_target_ranges', False):
            from policy_mapping_v2.evidence.target_ranges import complete_target_ranges
            range_ids = complete_target_ranges(runtime, targets, origins['targets'], context['logger'])
        repaired_ids = set()
        if getattr(pipeline, '_plan_commitments', False):
            from policy_mapping_v2.evidence.legislative_context import bind_legal_status
            from policy_mapping_v2.evidence.plan_commitments import recover_commitments
            bind_legal_status(runtime, pipeline._audit())
            repaired_ids = recover_commitments(runtime, actions, targets, origins, context['logger'],
                followups=getattr(pipeline, '_plan_followups', False),
                structural=getattr(pipeline, '_programme_evidence', False))
        for candidates, kind, agent_number in ((actions, CandidateType.ACTION, 1), (targets, CandidateType.TARGET, 2)):
            for candidate in candidates:
                repaired = candidate.candidate_id in repaired_ids
                ranged = candidate.candidate_id in range_ids
                context["logger"].log_candidate_transition(
                    candidate_id=candidate.candidate_id, candidate_type=kind.value,
                    source_id=runtime.record.source_id, page_ids=candidate.source_unit_ids,
                    changed_by=("Python target range verification" if ranged else
                                "Python plan commitment recovery" if repaired else f"Agent {agent_number}"),
                    pipeline_stage="workflow_evidence", change_type="CREATED",
                    state_after={"candidate_type": kind.value, "candidate": candidate.model_dump(mode="json"),
                                 "lifecycle_status": "EXTRACTED_PENDING_SOURCE_GATES"},
                    reason=("Verified plan commitment prepared for source gates." if repaired
                            else "Verified source range endpoint prepared for source gates." if ranged
                            else "Frozen extraction draft received a Python-owned candidate ID."))
        coverage_reviews = []
        from policy_mapping_v2.rules.profiles import AUTOMATIC_REVIEW_PROFILES
        prose_failures = [] if context.get('settings', {}).get('profile') in AUTOMATIC_REVIEW_PROFILES else None
        clean_actions, clean_targets, source_decisions = pipeline._source_gate_candidates(
            runtime=runtime, actions=actions, targets=targets,
            action_origin_pages=origins["actions"], target_origin_pages=origins["targets"],
            explanation_prefix="Frozen extraction", coverage_reviews=coverage_reviews, prose_failures=prose_failures)
        by_id = {candidate.candidate_id: candidate for candidate in [*actions, *targets]}
        clean_actions, clean_targets, duplicate_decisions = pipeline._deduplicate_candidates(runtime, clean_actions, clean_targets)
        if getattr(pipeline, '_programme_evidence', False):
            from policy_mapping_v2.evidence.plan_commitments import source_contexts
            from policy_mapping_v2.evidence.programme_evidence import record_stage5_bundles
            contexts = source_contexts(runtime, clean_actions, followups=pipeline._plan_followups,
                                       structural=True, origins=origins)
            record_stage5_bundles(runtime, contexts, context['logger'])
        decisions = source_decisions + duplicate_decisions
        for decision in decisions:
            candidate = by_id[decision.candidate_id]
            review.rejection_records.append(_rejection_record_from_decision(decision, candidate))
            context["logger"].log_candidate_transition(
                candidate_id=candidate.candidate_id, candidate_type=decision.candidate_type.value,
                source_id=runtime.record.source_id, page_ids=candidate.source_unit_ids,
                changed_by="Python source/deduplication gates", pipeline_stage="workflow_evidence", change_type="REJECTED",
                state_after={"candidate": candidate.model_dump(mode="json"), "decision": decision.model_dump(mode="json"),
                             "lifecycle_status": "REJECTED"}, reason=decision.explanation)
        for candidates, kind in ((clean_actions, CandidateType.ACTION), (clean_targets, CandidateType.TARGET)):
            for candidate in candidates:
                context["logger"].log_candidate_transition(
                    candidate_id=candidate.candidate_id, candidate_type=kind.value,
                    source_id=runtime.record.source_id, page_ids=candidate.source_unit_ids,
                    changed_by="Python source/deduplication gates", pipeline_stage="workflow_evidence", change_type="VALIDATED",
                    state_after={"candidate_type": kind.value, "candidate": candidate.model_dump(mode="json"),
                                 "lifecycle_status": "READY_FOR_ROADMAP_MATCHING"},
                    reason="Verbatim evidence, page ownership and same-source deduplication gates passed.")
        record = runtime.record
        record.action_processed_page_ids = branches["actions"]["processed_page_ids"][:]
        record.target_processed_page_ids = branches["targets"]["processed_page_ids"][:]
        review.action_processed_page_ids = record.action_processed_page_ids[:]
        review.target_processed_page_ids = record.target_processed_page_ids[:]
        record.action_coverage_complete = record.action_processed_page_ids == record.expected_page_ids
        record.target_coverage_complete = record.target_processed_page_ids == record.expected_page_ids
        record.candidate_search_complete = record.action_coverage_complete and record.target_coverage_complete
        # Model rejections and deterministic rejections remain distinct accounting inputs.
        model_rejections = [CandidateRejectionRecord.model_validate(rejection)
                            for branch in branches.values() for item in branch["outputs"]
                            for rejection in item["output"].get("rejected_candidates", [])]
        for index, rejection in enumerate(model_rejections, start=1):
            context["logger"].log_candidate_transition(
                candidate_id=f"{record.source_id}-MODEL-REJ-{index:05d}",
                candidate_type=rejection.candidate_type.value, source_id=record.source_id,
                page_ids=rejection.source_unit_ids, changed_by="Agent 1/2", pipeline_stage="workflow_evidence",
                change_type="REJECTED", state_after={"rejection": rejection.model_dump(mode="json"),
                    "lifecycle_status": "REJECTED_DURING_EXTRACTION"}, reason=rejection.explanation,
                supporting_evidence={"evidence_quote": rejection.evidence_quote,
                                     "error_code": rejection.rejection_code.value})
        record.actions_found = len(actions) + sum(item.candidate_type in {CandidateType.ACTION, CandidateType.BOTH} for item in model_rejections)
        record.targets_found = len(targets) + sum(item.candidate_type in {CandidateType.TARGET, CandidateType.BOTH} for item in model_rejections)
        review.action_candidates_found, review.target_candidates_found = record.actions_found, record.targets_found
        pipeline._transition_source(record, DocumentState.EXTRACTION_COMPLETE, "Independent frozen Agent 1/2 branches passed all-page coverage.")
        review.current_review_state = record.current_review_state
        extraction = DocumentExtractionResult(
            runtime=runtime, actions=clean_actions, targets=clean_targets, extraction_decisions=decisions,
            chunk_audit=audits, action_origin_pages=origins["actions"], target_origin_pages=origins["targets"],
            next_action_sequence=max((int(item.candidate_id.rsplit('-A', 1)[1]) for item in actions), default=0) + 1,
            next_target_sequence=len(targets) + 1)
        partial = bool(prose_failures or not record.candidate_search_complete)
        pending_pages = sorted({failure['pdf_page_number'] for failure in prose_failures or ()})
        return {"status": "partial" if partial else "complete", "extraction": dump_extraction(extraction),
                **({'unresolved_prose_reviews': prose_failures, 'failed_pages': pending_pages,
                    'error': 'Original-page evidence review unavailable on PDF pages '
                             + ', '.join(map(str, pending_pages))}
                   if pending_pages else {}),
                "reporting_clause_reviews": coverage_reviews,
                "summary": {"actions": len(clean_actions), "targets": len(clean_targets), "rejected": len(decisions)}}

    def _export(self, documents, previous, context, pipeline):
        closed = {item["source_id"]: item for item in previous.get("closure", {}).get("documents", [])}
        extraction_by_id = {item["source_id"]: load_extraction(item["extraction"])
                            for item in previous.get("evidence", {}).get("documents", []) if item.get("extraction")}
        audit_mappings = {item["source_id"]: load_mapping(item["mapping"])
                         for item in previous.get("mapping", {}).get("documents", []) if item.get("mapping")}
        for item in closed.values():
            checkpoint = item.get("mapping") or item.get("partial_mapping")
            if checkpoint:
                audit_mappings[item["source_id"]] = load_mapping(checkpoint)
        for source_id, mapping in audit_mappings.items():
            extraction_by_id[source_id] = mapping.extraction
        mappings, failures, manifest, reviews = [], [], [], []
        for document in documents:
            row = closed.get(document["source_id"])
            if row and row["status"] in {"complete", "partial"}:
                mapping = load_mapping(row["mapping"])
                from policy_mapping_v2.evidence.source_metadata import normalize_export_titles
                normalize_export_titles(context["logger"], mapping)
                if getattr(pipeline, '_general_workflow', False):
                    from policy_mapping_v2.export.description_cleanup import clean_export_descriptions
                    clean_export_descriptions(context["logger"], [mapping])
                mappings.append(mapping)
                record, review = mapping.extraction.runtime.record, mapping.extraction.runtime.review
            else:
                try:
                    runtime = (extraction_by_id[document["source_id"]].runtime if document["source_id"] in extraction_by_id
                               else runtime_from_document(document, context["country"]))
                    record, review = runtime.record, runtime.review
                except Exception:
                    total = int(document.get("total_pdf_pages", 0))
                    expected = [f"{document['source_id']}-P{number:05d}" for number in range(1, total + 1)]
                    record = SourceManifestRecord(source_id=document["source_id"], country=context["country"],
                        exact_uploaded_filename=document["filename"], file_sha256=document["pdf_sha256"],
                        total_pdf_pages=total, expected_page_ids=expected)
                    review = DocumentReviewRecord(source_id=record.source_id, exact_filename=record.exact_uploaded_filename,
                                                  total_pdf_pages=total, expected_page_ids=expected)
                for name, field in (("actions", "action"), ("targets", "target")):
                    branch = next((item for item in previous.get(name, {}).get("documents", [])
                        if item["source_id"] == document["source_id"]), None)
                    if branch:
                        processed = branch.get("processed_page_ids", [])[:]
                        setattr(record, field + "_processed_page_ids", processed)
                        setattr(review, field + "_processed_page_ids", processed)
                        setattr(record, field + "_coverage_complete", processed == record.expected_page_ids)
                        drafts = sum(len(item.get("output", {}).get(name, [])) for item in branch.get("outputs", []))
                        setattr(record, name + "_found", max(getattr(record, name + "_found"), drafts))
                        setattr(review, field + "_candidates_found", max(getattr(review, field + "_candidates_found"), drafts))
                reason = (row or {}).get("error", "Document did not complete every required analytical stage")
                evidence_failure = next((item.get("error") for item in previous.get("evidence", {}).get("documents", [])
                    if item["source_id"] == document["source_id"] and item.get("error")), None)
                reason = evidence_failure or reason
                record.failure_reason = reason
                record.accessibility_status = review.accessibility_status = AccessibilityStatus.UNREADABLE
                pipeline._set_source_disposition(record, FinalDisposition.UNREADABLE, reason)
                review.final_document_disposition = FinalDisposition.UNREADABLE
                review.current_review_state = record.current_review_state
                failures.append({"source_id": record.source_id, "status": "failed", "error": reason})
            manifest.append(record)
            reviews.append(review)
        if any(r.get('matching_criteria_version')=='2.8' for r in context.get('roadmap_snapshot',[])):
            for mapping in mappings:
                record=mapping.extraction.runtime.record
                for item in [*mapping.action_rows,*mapping.target_rows]:
                    before=item.policy_document
                    if record.complete_official_title:
                        item.policy_document=record.complete_official_title
                    if record.publisher:
                        item.publisher=record.publisher
                    if before!=item.policy_document:
                        context['logger'].log_event(pipeline_stage='export',event_type='CANONICAL_SOURCE_TITLE',
                            status='NORMALIZED',source_id=record.source_id,
                            summary='Output title reconciled with its locked source manifest.',
                            payload={'before':before,'after':item.policy_document})
        actions = [item for mapping in mappings for item in mapping.action_rows]
        targets = [item for mapping in mappings for item in mapping.target_rows]
        relationships = annotate_cross_document_reaffirmations(actions, targets)
        # Apply the production reaffirmation classification independently per source.
        for mapping in mappings:
            rows = [*mapping.action_rows, *mapping.target_rows]
            if rows and all("materially similar commitment appears" in row.explanation.casefold() for row in rows):
                record = mapping.extraction.runtime.record
                record.final_disposition = FinalDisposition.INCLUDED_REAFFIRMATION
                mapping.extraction.runtime.review.final_document_disposition = FinalDisposition.INCLUDED_REAFFIRMATION
        extraction_decisions = [item for extraction in extraction_by_id.values() for item in extraction.extraction_decisions]
        action_matches = [item for mapping in audit_mappings.values() for item in mapping.action_matches]
        target_matches = [item for mapping in audit_mappings.values() for item in mapping.target_matches]
        validations = [item for mapping in audit_mappings.values() for item in mapping.mapping_validations]
        assertions, coverage, complete = run_reconciliation(
            manifest=manifest, authoritative_count=len(documents), action_rows=actions, target_rows=targets,
            document_reviews=reviews, relationships=relationships, extraction_validation_decisions=extraction_decisions,
            action_match_decisions=action_matches, target_match_decisions=target_matches, mapping_validation_decisions=validations)
        unresolved_evidence = [row for row in previous.get("evidence", {}).get("documents", [])
                               if row.get("unresolved_prose_reviews")]
        for row in unresolved_evidence:
            assertions.append(ReconciliationAssertion(
                name=f"original-page evidence reviews complete for {row['source_id']}",
                passed=False, detail=row["error"]))
            complete = False
        unclosed = [row for row in closed.values() if row.get("omission_closure_unproven")]
        if unclosed:
            for row in unclosed:
                assertions.append(ReconciliationAssertion(
                    name=f"stable omission closure proven for {row['source_id']}",
                    passed=False, detail=row["error"]))
            complete = False
        upstream_partial = [document["source_id"] for document in documents if document.get("status") != "complete"]
        assertions.append(ReconciliationAssertion(name="all imported content snapshots have complete delivery",
            passed=not upstream_partial, detail=f"upstream_partial_sources={upstream_partial}"))
        complete = complete and not upstream_partial
        unresolved_candidates = [item.candidate_id for item in validations
                                 if ErrorCode.HUMAN_REVIEW_REQUIRED in item.error_codes]
        assertions.append(ReconciliationAssertion(name='all mapping candidates resolved automatically',
            passed=not unresolved_candidates, detail=f'unresolved_candidate_ids={unresolved_candidates}'))
        complete = complete and not unresolved_candidates
        for assertion in assertions:
            context["logger"].log_reconciliation(assertion_name=assertion.name, passed=assertion.passed,
                                                 details={"detail": assertion.detail})
        pipeline._log_candidate_closure(mappings)
        counts = {
            "total_policy_documents": len(documents), "policy_actions_rows": len(actions), "policy_targets_rows": len(targets),
            "included_original_or_distinct": sum(item.final_disposition == FinalDisposition.INCLUDED_ORIGINAL for item in manifest),
            "included_reaffirmation_or_continuity": sum(item.final_disposition == FinalDisposition.INCLUDED_REAFFIRMATION for item in manifest),
            "reviewed_zero_rows": sum(item.final_disposition == FinalDisposition.REVIEWED_ZERO for item in manifest),
            "unreadable_or_unresolved": len(failures),
            "unresolved_mapping_candidates": len(unresolved_candidates),
        }
        report = PipelineAuditReport(
            run_id=context["run_id"], country=context["country"], rules_version=context.get("rules_version", RULES_VERSION),
            methodology_version=context.get("methodology_version", METHODOLOGY_VERSION),
            model_configuration=deepcopy(context.get("model_configuration") or pipeline.models.audit_dict()),
            terminology_service_mode="same_document_and_versioned_cache",
            started_at_utc=context["logger"].started_at_utc, completed_at_utc=_now(),
            authoritative_in_scope_file_count=len(documents), n_corpus=len(documents), manifest_locked=True,
            complete_export=complete, partial_reason="" if complete else "Partial workflow: " + "; ".join(item.name for item in assertions if not item.passed),
            manifest=manifest, document_reviews=reviews,
            candidate_ledger=pipeline._candidate_ledger(list(extraction_by_id.values()), list(audit_mappings.values())),
            chunk_audit=[item for extraction in extraction_by_id.values() for item in extraction.chunk_audit] +
                [ChunkAuditRecord.model_validate(item) for row in closed.values() for item in row.get("chunk_audit", [])],
            extraction_validation_decisions=extraction_decisions, action_match_decisions=action_matches,
            target_match_decisions=target_matches, mapping_validation_decisions=validations,
            omission_audits=[OmissionAuditRecord.model_validate(item) for row in closed.values() for item in row.get("omission_audits", [])],
            reconciliation_assertions=assertions, coverage=coverage, counts=counts,
        )
        context["logger"].update_run_summary(country=context["country"], complete_export=complete, counts=counts,
                                             rules_version=report.rules_version, methodology_version=report.methodology_version)
        lean = context.get('settings', {}).get('lean_artifacts', False)
        result = WorkflowPolicyMappingResult(
            policy_actions=[workflow_action_row(row.model_dump()) for row in actions],
            policy_targets=targets, audit_report=report)
        directory = Path(context.get("stage_dir") or (Path(context["run_dir"]) / "exports"))
        directory.mkdir(parents=True, exist_ok=True)
        result_path = directory / 'policy-mapping-result.md'
        if result_path.exists():
            raise FileExistsError("Refusing to overwrite a prior workflow result")
        from policy_mapping_v2.workflow.storage import atomic_record, markdown_record
        from policy_mapping_v2.workflow.logbook import compact_audit_result
        if lean:
            from policy_mapping_v2.export.deliverables import write_lean_export
            names = write_lean_export(result, directory, context['logger'])
        else:
            result.system_audit_log = context['logger'].snapshot()
            artifacts = create_export_artifacts(result, output_directory=directory,
                audit_markdown=lambda report: markdown_record(report.model_dump(mode='json'), '# Policy mapping audit').encode())
            context['logger'].adopt_export_snapshot(result.system_audit_log)
            names = {'workbook': artifacts.workbook_filename, 'audit': artifacts.audit_filename,
                     'coverage': artifacts.coverage_filename, 'system_log': artifacts.system_log_filename,
                     'package': artifacts.package_filename}
        stored_result = compact_audit_result(result.model_dump(mode="json"), context["logger"].audit_reference())
        draft_counts = {name:{item['source_id']:sum(len(part.get('output',{}).get(name,[]))
            for part in item.get('outputs',[])) for item in previous.get(name,{}).get('documents',[])}
            for name in ('actions','targets')}
        diagnostics = [{"source_id":record.source_id,"expected_pages":len(record.expected_page_ids),
            "action_pages_screened":len(record.action_processed_page_ids),
            "target_pages_screened":len(record.target_processed_page_ids),
            "unresolved_action_page_ids":[page for page in record.expected_page_ids if page not in record.action_processed_page_ids],
            "unresolved_target_page_ids":[page for page in record.expected_page_ids if page not in record.target_processed_page_ids],
            "action_drafts_found":draft_counts['actions'].get(record.source_id,0),
            "target_drafts_found":draft_counts['targets'].get(record.source_id,0),
            "draft_counts_are_not_validated_rows":True} for record in manifest]
        stored_result["screening_diagnostics"] = diagnostics
        atomic_record(result_path, stored_result)
        names['result'] = result_path.name
        return {"schema_version": VERSION, "stage": "export", "documents": failures,
                "screening_diagnostics":diagnostics,
                "partial": not complete, "complete_export": complete, "summary": counts,
                "artifacts": {key: str(directory / name) for key, name in names.items()},
                "result": stored_result, "system_audit_log_ref": context["logger"].audit_reference()}
