"""Persistent stage boundaries around the unchanged policy-mapping agents.

Only the action/target extraction barrier is separated here. Roadmap matching,
precision validation, omission recovery and reconciliation use the production
implementations, including their mandatory gates. No live clients are created
until a stage needs an analytical agent.
"""

from __future__ import annotations

from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import threading

from agents import PolicyActionExtractionAgent, PolicyTargetExtractionAgent, ResultValidationAgent
from artifacts import create_export_artifacts
from audit_logging import PipelineAuditLogger
from config import DEFAULT_AGENT_MODELS, METHODOLOGY_VERSION, RULES_VERSION
from deterministic_validator import (
    annotate_cross_document_reaffirmations,
    normalize_text,
    original_evidence_part,
    remove_exact_same_source_duplicates,
)
from document_processing.chunking import DocumentChunk, build_chunks
from document_processing.readers import DocumentSnapshot, DocumentUnit
from document_processing.workspace import DocumentSandbox
from orchestrator import (
    DocumentExtractionResult,
    DocumentMappingResult,
    DocumentRuntime,
    FiveAgentPolicyMappingPipeline,
    _draft_to_action_candidate,
    _draft_to_target_candidate,
    _rejection_record_from_decision,
    _run_chunk_stage_with_split,
)
from reconciliation import run_reconciliation
from schemas import (
    AccessibilityStatus,
    ActionMatchDecision,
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
    MappingValidationDecision,
    OmissionAuditRecord,
    PipelineAuditReport,
    PolicyActionCandidate,
    PolicyActionRow,
    PolicyMappingResult,
    PolicyTargetCandidate,
    PolicyTargetRow,
    ReconciliationAssertion,
    ReviewDecision,
    SourceManifestRecord,
    TargetMatchDecision,
)
from .table_routing import build_policy_chunks, table_mode, tables, verify_visual_sources, visual_proof, proof_context_matches
from .table_context import context_units
from .page_runner import run_pages
from .storage import digest as workflow_digest

VERSION = "policy-mapping-stage-bridge-v1"
STAGES = ("actions", "targets", "evidence", "mapping", "closure", "export")
_IMAGE_LOCK = threading.RLock()


def _now():
    return datetime.now(timezone.utc).isoformat()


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
    from .storage import atomic_json, read_json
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
            receipt_path = path.with_suffix(".json")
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
                    atomic_json(receipt_path, {**expected, "actual_dpi": 72 * scale,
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
        "action_matches": ActionMatchDecision, "target_matches": TargetMatchDecision,
        "mapping_validations": MappingValidationDecision,
        "action_rows": PolicyActionRow, "target_rows": PolicyTargetRow,
    }
    return DocumentMappingResult(
        extraction=load_extraction(data["extraction"]),
        **{key: [model.model_validate(item) for item in data[key]] for key, model in models.items()},
    )


class WorkflowPipeline(FiveAgentPolicyMappingPipeline):
    """Production gates with workflow transport, evidence context and checkpoints."""

    def __init__(self, context):
        from .matching_v28 import enabled, bind_profile_methods
        contextual = enabled(context.get('roadmap_snapshot'))
        if context.get("roadmap_snapshot") is not None and not contextual:
            from knowledge_loader import load_roadmap_actions
            if load_roadmap_actions() != context["roadmap_snapshot"]:
                raise ValueError("Loaded Roadmap criteria differ from the frozen workflow profile; restart with the intended knowledge version.")
        super().__init__(api_key=context.get("api_key") or "injected-workflow-transport",
                         model_configuration=context.get("models") or DEFAULT_AGENT_MODELS)
        self.audit_logger = context["logger"]
        self.agent_factory = context.get("agent_factory")
        self._workflow_context = context
        if contextual:
            bind_profile_methods(self,context['roadmap_snapshot'])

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
            from .candidate_batches import attach
            agent = attach(agent, lambda: self._new_agent(agent_class, **kwargs), self._workflow_context)
            return agent
        return super()._new_agent(agent_class, **kwargs)

    def _run_omission_page_batches(self, *, runtime, validator, pass_number, ledger, coverage_evidence):
        scheduler = self._workflow_context.get('page_scheduler')
        if scheduler is None:
            return super()._run_omission_page_batches(runtime=runtime, validator=validator,
                pass_number=pass_number, ledger=ledger, coverage_evidence=coverage_evidence)
        return self._run_concurrent_validation_batches(runtime=runtime, prompt_name='omission_audit',
            stage=f'agent_5_omission_audit_pass_{pass_number}',
            values={'ledger_summary': ledger, 'pass_number': pass_number, 'coverage_evidence': coverage_evidence})

    def _run_zero_row_page_batches(self, *, runtime, validator, pass_number, coverage_evidence):
        if self._workflow_context.get('page_scheduler') is None:
            return super()._run_zero_row_page_batches(runtime=runtime, validator=validator,
                pass_number=pass_number, coverage_evidence=coverage_evidence)
        return self._run_concurrent_validation_batches(runtime=runtime, prompt_name='zero_row_challenge',
            stage=f'agent_5_zero_row_challenge_pass_{pass_number}', values={'coverage_evidence': coverage_evidence})

    def _run_concurrent_validation_batches(self, *, runtime, prompt_name, stage, values):
        from .omission_context import FocusedLedger
        focused=FocusedLedger(values['ledger_summary']) if prompt_name=='omission_audit' and values.get('ledger_summary') else None
        if focused:
            from .storage import atomic_json
            ledger_path=Path(self._workflow_context['stage_dir'])/f"full-omission-ledger-pass-{values['pass_number']:02d}.json"
            atomic_json(ledger_path,focused.rows)
        def scoped(part):
            return {**values,'ledger_summary':focused.for_chunk(part)} if focused else values
        def run_chunk(chunk):
            # Each task has its own agent; mutable request/audit context cannot
            # leak between concurrent source pages.
            agent = self._new_agent(ResultValidationAgent, api_key=self.api_key,
                prompt_name=prompt_name, model=self.models.agent_5_model,
                reasoning_effort=self.models.agent_5_reasoning, audit_logger=self._audit())
            return _run_chunk_stage_with_split(initial_chunks=[chunk],
                stage=stage, audit_logger=self._audit(),
                runner=lambda part: getattr(agent, prompt_name)(chunk=part, country=runtime.record.country,
                    source_filename=runtime.record.exact_uploaded_filename, **scoped(part)))
        scheduler = self._workflow_context['page_scheduler']
        # A page limit alone does not bound repeated document-ledger tokens.
        # Keep complete source facts, but reduce simultaneous large contexts.
        from .network import validation_context_capacity
        estimates=[validation_context_capacity(scoped(chunk),self._workflow_context.get('settings',{}))
            for chunk in runtime.chunks]
        workers=min((item[0] for item in estimates),default=1)
        estimated=max((item[1] for item in estimates),default=32768)
        self._audit().log_event(pipeline_stage=self._workflow_context.get('workflow_stage','closure'),
            event_type='VALIDATION_CONTEXT_CAPACITY',status='RUNNING',source_id=runtime.record.source_id,
            summary='Large validation contexts use fewer simultaneous requests within the shared page limit.',
            payload={'prompt_name':prompt_name,'effective_workers':workers,'estimated_tokens_per_request':estimated,
                'estimation':'UTF-8 bytes/2 plus configured output reserve (at least 32768); not provider token usage',
                'target_concurrent_tokens':2_000_000,'source_content_truncated':False,
                'ledger_view':'complete_global_index_and_focused_full_evidence' if focused else 'full_context',
                'full_ledger_artifact':str(ledger_path) if focused else None,
                'full_factual_ledger_sha256':focused.header['full_factual_ledger_sha256'] if focused else None})
        pool = ThreadPoolExecutor(max_workers=workers,thread_name_prefix='validation-context')
        futures = [pool.submit(lambda chunk: scheduler.submit(chunk,run_chunk).result(),chunk)
            for chunk in runtime.chunks]
        outputs, audits, failures = [], [], []
        # Collect every sibling before surfacing a failure. Successful provider
        # receipts stay reusable, while unproven coverage never closes a source.
        for future in futures:
            try:
                chunk_outputs, chunk_audits = future.result()
                outputs.extend(chunk_outputs)
                audits.extend(chunk_audits)
            except BaseException as exc:
                failures.append(exc)
        pool.shutdown(wait=True,cancel_futures=True)
        if failures:
            raise failures[0]
        covered = [page for chunk, _ in outputs for page in chunk.primary_unit_ids]
        expected = [page for chunk in runtime.chunks for page in chunk.primary_unit_ids]
        if covered != expected or len(covered) != len(set(covered)):
            raise ValueError('Concurrent validation batches did not prove exact page coverage')
        return outputs, audits

    @staticmethod
    def _ledger_summary(mapping):
        ledger = FiveAgentPolicyMappingPipeline._ledger_summary(mapping)
        candidates = {item.candidate_id: item for item in
            [*mapping.extraction.actions, *mapping.extraction.targets]}
        for row in ledger:
            # Omission discovery needs source measures and their current state,
            # not repeated full Roadmap option assessments/rationale. Full
            # matching and validation records remain in the saved mapping.
            for name in ('match','validation'):
                if row.get(name):
                    row[name] = {key:value for key,value in row[name].items() if key in {
                        'outcome','decision','validated_outcome','roadmap_action_number',
                        'second_roadmap_action_number','error_codes','failed_gates'}}
            candidate = candidates[row['candidate_id']].model_dump(mode='json')
            row['evidence_quote'] = candidate['evidence_quote']
            row['source_details'] = {key: candidate[key] for key in (
                'policy_document', 'publisher', 'year', 'instrument_type',
                'target_description', 'target', 'target_numeric_value', 'units',
                'by_when', 'baseline_value', 'baseline_year', 'target_context')
                if candidate.get(key) not in (None, '', [])}
        return ledger

    def _complete_omission_audit(self, mapping):
        """Operational retry bound only; the inherited analytical pass is unchanged."""
        from .storage import atomic_json
        maximum = self._workflow_context.get('settings', {}).get('omission_audit_max_passes', 3)
        audits, chunks = [], []
        resume = self._workflow_context.get('omission_resume', {})
        seed = resume.get(mapping.extraction.runtime.record.source_id, {}) if resume else {}
        if seed:
            audits = [OmissionAuditRecord.model_validate(item) for item in seed['omission_audits']]
            chunks = [ChunkAuditRecord.model_validate(item) for item in seed['chunk_audit']]
        first = seed.get('pass_number', 0) + 1
        for number in range(first, first + maximum):
            mapping, record, stage_chunks, complete = self._run_omission_audit_pass(mapping, pass_number=number)
            audits.append(record)
            chunks.extend(stage_chunks)
            directory = self._workflow_context.get('stage_dir')
            if directory:
                source = mapping.extraction.runtime.record
                checkpoint = Path(directory) / 'omission-checkpoints' / source.source_id / f'pass-{number:02d}.json'
                atomic_json(checkpoint, {
                    'mapping': dump_mapping(mapping), 'complete': complete, 'pass_number': number,
                    'omission_audits': [item.model_dump(mode='json') for item in audits],
                    'chunk_audit': [item.model_dump(mode='json') for item in chunks]})
                self._audit().log_event(pipeline_stage='closure', event_type='OMISSION_PASS_CHECKPOINT_SAVED',
                    status='SAVED', source_id=source.source_id,
                    summary=f'Saved complete omission round {number}; stable candidate set: {complete}.',
                    payload={'checkpoint': str(checkpoint.relative_to(self._workflow_context['run_dir'])),
                        'sha256': workflow_digest(checkpoint.read_bytes()), 'pass_number': number,
                        'complete': complete, 'omission_context_version': 'evidence-ledger-v2'})
            if complete:
                return mapping, audits, chunks
        raise RuntimeError(f'Omission audit reached {maximum} passes while still finding new candidates; closure is unproven.')

    def _source_gate_candidates(self, **kwargs):
        runtime = kwargs["runtime"]
        from .visual_progress import VisualProgress
        from .visual_reuse import restore_visual_sources
        candidates = [*kwargs['actions'], *kwargs['targets']]
        restore_visual_sources(self.agent_factory, runtime, candidates, self._audit())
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
            except Exception as exc:
                progress.update(unit.unit_id, 'failed', str(exc))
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
        if hasattr(self.agent_factory, "register_runtime"):
            self.agent_factory.register_runtime(runtime)
        actions, targets, decisions = super()._source_gate_candidates(**kwargs)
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
    proof = visual_proof(candidate, unit_lookup)
    if proof is not None:
        return proof
    evidence = original_evidence_part(candidate.evidence_quote)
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
                        if context.get("include_images") is False:
                            for unit in current_extraction.runtime.snapshot.units:
                                if not unit.metadata.get("table_image_primary") and not unit.metadata.get('policy_image_required'):
                                    unit.image_path = None
                        if hasattr(pipeline.agent_factory, "register_runtime"):
                            pipeline.agent_factory.register_runtime(current_extraction.runtime)
                        mapping = pipeline._map_document(current_extraction)
                        row.update(status="partial" if parent["status"] == "partial" else "complete", mapping=dump_mapping(mapping))
                    else:
                        mapping = load_mapping(parent["mapping"])
                        current_mapping = mapping
                        if context.get("include_images") is False:
                            for unit in mapping.extraction.runtime.snapshot.units:
                                if not unit.metadata.get("table_image_primary") and not unit.metadata.get('policy_image_required'):
                                    unit.image_path = None
                        if hasattr(pipeline.agent_factory, "register_runtime"):
                            pipeline.agent_factory.register_runtime(mapping.extraction.runtime)
                        mapping, audits, chunks = pipeline._complete_omission_audit(mapping)
                        current_mapping = mapping
                        if not mapping.action_rows and not mapping.target_rows:
                            mapping, zero_chunks = pipeline._complete_zero_row_challenge(mapping)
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
        number = 1 if is_action else 2
        def runner(chunk):
            if context.get("check_cancel"):
                context["check_cancel"]()
            agent = pipeline._new_agent(
                PolicyActionExtractionAgent if is_action else PolicyTargetExtractionAgent,
                api_key=pipeline.api_key, model=getattr(pipeline.models, f"agent_{number}_model"),
                reasoning_effort=getattr(pipeline.models, f"agent_{number}_reasoning"), audit_logger=context["logger"],
            )
            return agent.run(chunk=chunk, country=context["country"], source_filename=document["filename"],
                             official_title=runtime.record.complete_official_title, year=runtime.record.year,
                             publisher=runtime.record.publisher)
        prior = next((row for row in (previous or {}).get(stage, {}).get("documents", [])
                      if row["source_id"] == document["source_id"] and row["status"] == "partial"), None)
        if prior and prior["runtime"]["record"]["normalized_text_sha256"] != runtime.record.normalized_text_sha256:
            raise ValueError("Previous partial screening belongs to a different content version")
        outputs, processed, errors, audits = run_pages(runtime, runner,
            stage=f"agent_{number}_{'action' if is_action else 'target'}_extraction", logger=context["logger"],
            serialize_chunk=_chunk_json, previous=prior, scheduler=context.get('page_scheduler'),
            progress=context.get('stage_progress'), progress_stage=stage)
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
        fallback_titles = set()
        review = runtime.review
        for stage, model, converter, destination in (
            ("actions", ChunkActionExtractionOutput, _draft_to_action_candidate, actions),
            ("targets", ChunkTargetExtractionOutput, _draft_to_target_candidate, targets),
        ):
            stage_origins = {}
            for item in branches[stage]["outputs"]:
                output = model.model_validate(item["output"])
                chunk = _chunk_load(item["chunk"], runtime.unit_lookup)
                stage_origins[chunk.chunk_id] = set(chunk.primary_unit_ids)
                review.rejection_records.extend(output.rejected_candidates)
                for draft in getattr(output, stage):
                    candidate = converter(draft, record=runtime.record, chunk_id=chunk.chunk_id,
                                          sequence=len(destination) + 1)
                    if not draft.policy_document:
                        fallback_titles.add(candidate.candidate_id)
                    destination.append(candidate)
            origins[stage] = stage_origins
            audits.extend(ChunkAuditRecord.model_validate(item) for item in branches[stage]["chunk_audit"])
        pipeline._update_metadata_from_candidates(runtime, actions, targets)
        resolved = []
        for candidate in [*actions, *targets]:
            if (candidate.candidate_id in fallback_titles and candidate.policy_document == runtime.record.exact_uploaded_filename
                    and runtime.record.complete_official_title != runtime.record.exact_uploaded_filename):
                candidate.policy_document = runtime.record.complete_official_title
                resolved.append(candidate.candidate_id)
        if resolved:
            context["logger"].log_event(pipeline_stage="workflow_evidence", event_type="SOURCE_TITLE_FALLBACK_RESOLVED",
                source_id=runtime.record.source_id, candidate_ids=resolved,
                summary="Replaced a filename fallback with the document title already supplied by source candidates.",
                payload={"filename": runtime.record.exact_uploaded_filename,
                         "resolved_title": runtime.record.complete_official_title})
        for candidates, kind, agent_number in ((actions, CandidateType.ACTION, 1), (targets, CandidateType.TARGET, 2)):
            for candidate in candidates:
                context["logger"].log_candidate_transition(
                    candidate_id=candidate.candidate_id, candidate_type=kind.value,
                    source_id=runtime.record.source_id, page_ids=candidate.source_unit_ids,
                    changed_by=f"Agent {agent_number}", pipeline_stage="workflow_evidence", change_type="CREATED",
                    state_after={"candidate_type": kind.value, "candidate": candidate.model_dump(mode="json"),
                                 "lifecycle_status": "EXTRACTED_PENDING_SOURCE_GATES"},
                    reason="Frozen extraction draft received a Python-owned candidate ID.")
        by_id = {candidate.candidate_id: candidate for candidate in [*actions, *targets]}
        clean_actions, clean_targets, duplicate_decisions = remove_exact_same_source_duplicates(actions, targets)
        clean_actions, clean_targets, source_decisions = pipeline._source_gate_candidates(
            runtime=runtime, actions=clean_actions, targets=clean_targets,
            action_origin_pages=origins["actions"], target_origin_pages=origins["targets"],
            explanation_prefix="Frozen extraction")
        decisions = duplicate_decisions + source_decisions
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
            next_action_sequence=len(actions) + 1, next_target_sequence=len(targets) + 1)
        return {"status": "complete" if record.candidate_search_complete else "partial", "extraction": dump_extraction(extraction),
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
        upstream_partial = [document["source_id"] for document in documents if document.get("status") != "complete"]
        assertions.append(ReconciliationAssertion(name="all imported content snapshots have complete delivery",
            passed=not upstream_partial, detail=f"upstream_partial_sources={upstream_partial}"))
        complete = complete and not upstream_partial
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
        result = PolicyMappingResult(policy_actions=actions, policy_targets=targets,
                                     audit_report=report, system_audit_log=context["logger"].snapshot())
        directory = Path(context.get("stage_dir") or (Path(context["run_dir"]) / "exports"))
        directory.mkdir(parents=True, exist_ok=True)
        result_path = directory / "policy-mapping-result.json"
        if result_path.exists():
            raise FileExistsError("Refusing to overwrite a prior workflow result")
        artifacts = create_export_artifacts(result, output_directory=directory)
        from .storage import atomic_json
        from .logbook import compact_audit_result
        # Adopt exporter-added records before referencing their journal prefix.
        context["logger"].adopt_export_snapshot(result.system_audit_log)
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
        atomic_json(result_path, stored_result)
        names = {"workbook": artifacts.workbook_filename, "audit": artifacts.audit_filename,
                 "coverage": artifacts.coverage_filename, "system_log": artifacts.system_log_filename,
                 "package": artifacts.package_filename, "result": result_path.name}
        return {"schema_version": VERSION, "stage": "export", "documents": failures,
                "screening_diagnostics":diagnostics,
                "partial": not complete, "complete_export": complete, "summary": counts,
                "artifacts": {key: str(directory / name) for key, name in names.items()},
                "result": stored_result, "system_audit_log_ref": context["logger"].audit_reference()}
