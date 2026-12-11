"""Five-agent, page-complete Policy Mapping Rules v2.6 orchestration.

The Python control plane owns corpus conservation, authoritative PDF creation,
page IDs, independent Agent 1/2 coverage gates, candidate identity, handoff
completeness, omission-loop closure, reconciliation, and export readiness.
No model request contains content from more than one source document.
"""

from __future__ import annotations

from collections import Counter
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from contextlib import ExitStack
from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import threading
import uuid

from policy_mapping_v2.core.audit_logging import PipelineAuditLogger
from policy_mapping_v2.core.agents import (
    PolicyActionExtractionAgent,
    PolicyActionMatchingAgent,
    PolicyTargetExtractionAgent,
    PolicyTargetMatchingAgent,
    ResultValidationAgent,
)
from policy_mapping_v2.core.config import (
    AgentModelConfiguration,
    DEFAULT_AGENT_MODELS,
    DOCUMENT_EXTRACTION_WORKERS,
    DOCUMENT_MATCHING_WORKERS,
    MAX_CHUNK_SPLIT_DEPTH,
    METHODOLOGY_VERSION,
    OMISSION_AUDIT_MAX_PASSES,
    ROADMAP_ACTIONS_PATH,
    RULES_VERSION,
    TERMINOLOGY_SERVICE_MODE,
)
from policy_mapping_v2.core.deterministic_validator import (
    annotate_cross_document_reaffirmations,
    finalize_rows,
    remove_exact_same_source_duplicates,
    validate_candidate_source,
)
from policy_mapping_v2.core.document_processing.chunking import DocumentChunk, build_chunks, split_chunk
from policy_mapping_v2.core.document_processing.manifest import (
    assert_manifest_conservation,
    detect_exact_duplicate_files,
    lock_source_manifest,
    set_final_disposition,
    transition_state,
)
from policy_mapping_v2.core.document_processing.readers import DocumentSnapshot, DocumentUnit, read_document
from policy_mapping_v2.core.document_processing.workspace import DocumentSandbox
from policy_mapping_v2.core.knowledge_loader import roadmap_by_number
from policy_mapping_v2.core.reconciliation import run_reconciliation
from policy_mapping_v2.core.roadmap_retriever import retrieve_roadmap_options
from policy_mapping_v2.core.schemas import (
    AccessibilityStatus,
    ActionMatchDecision,
    CandidateRejectionRecord,
    CandidateType,
    ChunkActionExtractionOutput,
    ChunkAuditRecord,
    ChunkTargetExtractionOutput,
    CompletionStatus,
    ConflictArbitrationPosition,
    DocumentReviewRecord,
    DocumentState,
    ErrorCode,
    ExtractedPolicyActionDraft,
    ExtractedPolicyTargetDraft,
    ExtractionValidationDecision,
    FinalDisposition,
    MappingValidationDecision,
    MappingConflictArbitrationDecision,
    MatchOutcome,
    OmissionAuditRecord,
    OmissionAuditOutput,
    PipelineAuditReport,
    PolicyActionCandidate,
    PolicyMappingResult,
    PolicyTargetCandidate,
    ReviewDecision,
    RoadmapOptionAssessment,
    SourceManifestRecord,
    TargetMatchDecision,
    ZeroRowChallengeOutput,
)
from policy_mapping_v2.core.terminology import TerminologyService


class DocumentProcessingFailure(RuntimeError):
    """A document could not satisfy a mandatory deterministic or agent gate."""


_UNRESOLVED_ROW_ERROR_CODES = frozenset(
    {
        ErrorCode.NOT_POLICY_ACTION,
        ErrorCode.NOT_POLICY_TARGET,
        ErrorCode.BACKGROUND_ONLY,
        ErrorCode.PROJECTION_NOT_TARGET,
        ErrorCode.COMPOSITE_ACTION,
        ErrorCode.COMPOSITE_TARGET,
        ErrorCode.INCOMPLETE_EVIDENCE,
        ErrorCode.LOCATOR_MISMATCH,
        ErrorCode.NON_VERBATIM_QUOTE,
        ErrorCode.SUPERSEDED_TEXT,
        ErrorCode.OPERATIVE_STATUS_UNVERIFIED,
        ErrorCode.WRONG_INSTRUMENT,
        ErrorCode.DUPLICATE_SAME_SOURCE,
        ErrorCode.HUMAN_REVIEW_REQUIRED,
        ErrorCode.SOURCE_MANIFEST_INCOMPLETE,
        ErrorCode.DOCUMENT_DROPPED_FROM_QUEUE,
        ErrorCode.DOCUMENT_REVIEW_INCOMPLETE,
        ErrorCode.OMISSION_CHALLENGE_MISSING,
        ErrorCode.ZERO_ROW_CHALLENGE_MISSING,
        ErrorCode.SOURCE_WORKBOOK_RECONCILIATION_FAILURE,
        ErrorCode.TERMINOLOGY_CONTEXT_MISSING,
        ErrorCode.TERMINOLOGY_MISMATCH,
        ErrorCode.TERMINOLOGY_UNRESOLVED,
    }
)


@dataclass(slots=True)
class DocumentRuntime:
    record: SourceManifestRecord
    review: DocumentReviewRecord
    sandbox: DocumentSandbox
    snapshot: DocumentSnapshot
    chunks: list[DocumentChunk]
    unit_lookup: dict[str, DocumentUnit]


@dataclass(slots=True)
class DocumentExtractionResult:
    runtime: DocumentRuntime
    actions: list[PolicyActionCandidate] = field(default_factory=list)
    targets: list[PolicyTargetCandidate] = field(default_factory=list)
    extraction_decisions: list[ExtractionValidationDecision] = field(default_factory=list)
    chunk_audit: list[ChunkAuditRecord] = field(default_factory=list)
    action_origin_pages: dict[str, set[str]] = field(default_factory=dict)
    target_origin_pages: dict[str, set[str]] = field(default_factory=dict)
    next_action_sequence: int = 1
    next_target_sequence: int = 1


@dataclass(slots=True)
class DocumentMappingResult:
    extraction: DocumentExtractionResult
    action_matches: list[ActionMatchDecision] = field(default_factory=list)
    target_matches: list[TargetMatchDecision] = field(default_factory=list)
    mapping_validations: list[MappingValidationDecision] = field(default_factory=list)
    action_rows: list = field(default_factory=list)
    target_rows: list = field(default_factory=list)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _most_common_nonblank(values: list[str], fallback: str = "") -> str:
    clean = [value.strip() for value in values if value and value.strip()]
    if not clean:
        return fallback
    counts = Counter(clean)
    return sorted(counts, key=lambda item: (-counts[item], clean.index(item)))[0]


def _completion_is_exact(chunk: DocumentChunk, completion) -> bool:
    expected = chunk.primary_unit_ids
    return (
        completion.chunk_id == chunk.chunk_id
        and completion.assigned_page_ids == expected
        and completion.processed_page_ids == expected
        and not completion.failed_or_unresolved_page_ids
        and completion.completion_status == CompletionStatus.COMPLETE
    )


def _document_coverage_evidence(record: SourceManifestRecord) -> dict:
    """Return the deterministic Agent 1/2 coverage proof required by Agent 5."""

    expected = list(record.expected_page_ids)
    action_processed = list(record.action_processed_page_ids)
    target_processed = list(record.target_processed_page_ids)
    return {
        "source_id": record.source_id,
        "expected_page_ids": expected,
        "agent_1_action_extraction": {
            "hard_gate_passed": (
                record.action_coverage_complete and action_processed == expected
            ),
            "processed_page_ids": action_processed,
            "failed_or_unresolved_page_ids": [
                page_id for page_id in expected if page_id not in action_processed
            ],
        },
        "agent_2_target_extraction": {
            "hard_gate_passed": (
                record.target_coverage_complete and target_processed == expected
            ),
            "processed_page_ids": target_processed,
            "failed_or_unresolved_page_ids": [
                page_id for page_id in expected if page_id not in target_processed
            ],
        },
    }


def _chunk_audit(
    *,
    chunk: DocumentChunk,
    stage: str,
    status: str,
    attempts: int = 1,
    error: str = "",
) -> ChunkAuditRecord:
    return ChunkAuditRecord(
        source_id=chunk.source_id,
        chunk_id=chunk.chunk_id,
        stage=stage,
        primary_unit_ids=chunk.primary_unit_ids,
        context_unit_ids=chunk.context_unit_ids,
        status=status,
        attempts=attempts,
        split_depth=chunk.split_depth,
        error=error,
    )


def _run_chunk_stage_with_split(
    *,
    initial_chunks: list[DocumentChunk],
    stage: str,
    runner,
    audit_logger: PipelineAuditLogger | None = None,
) -> tuple[list[tuple[DocumentChunk, object]], list[ChunkAuditRecord]]:
    """Retry only failed page batches and prove exact primary-page coverage."""

    queue = list(initial_chunks)
    successful: list[tuple[DocumentChunk, object]] = []
    audit: list[ChunkAuditRecord] = []
    while queue:
        chunk = queue.pop(0)
        try:
            output = runner(chunk)
            if not _completion_is_exact(chunk, output.completion):
                raise DocumentProcessingFailure(
                    "Completion metadata did not prove exact assigned-page coverage."
                )
            successful.append((chunk, output))
            audit.append(_chunk_audit(chunk=chunk, stage=stage, status="complete"))
        except Exception as exc:
            failed_event_id = ""
            if audit_logger is not None:
                failed_event_id = audit_logger.log_error(
                    pipeline_stage=stage,
                    component="Python chunk retry controller",
                    error=exc,
                    source_id=chunk.source_id,
                    page_ids=chunk.primary_unit_ids,
                    attempt_number=chunk.split_depth + 1,
                    resolution_status=(
                        "RETRY_PENDING"
                        if chunk.split_depth < MAX_CHUNK_SPLIT_DEPTH and len(chunk.primary_units) > 1
                        else "UNRESOLVED"
                    ),
                    details={
                        "chunk_id": chunk.chunk_id,
                        "split_depth": chunk.split_depth,
                        "context_page_ids": chunk.context_unit_ids,
                    },
                )
            if chunk.split_depth < MAX_CHUNK_SPLIT_DEPTH and len(chunk.primary_units) > 1:
                audit.append(
                    _chunk_audit(
                        chunk=chunk,
                        stage=stage,
                        status="split-and-retry",
                        error=str(exc),
                    )
                )
                children = split_chunk(chunk)
                if audit_logger is not None:
                    audit_logger.log_event(
                        pipeline_stage=stage,
                        event_type="PAGE_BATCH_SPLIT",
                        status="RETRYING",
                        component="Python chunk retry controller",
                        source_id=chunk.source_id,
                        page_ids=chunk.primary_unit_ids,
                        retry_of_event_id=failed_event_id,
                        summary=f"Split failed batch {chunk.chunk_id} into deterministic child batches.",
                        payload={
                            "parent_chunk_id": chunk.chunk_id,
                            "child_chunks": [
                                {
                                    "chunk_id": child.chunk_id,
                                    "primary_page_ids": child.primary_unit_ids,
                                    "context_page_ids": child.context_unit_ids,
                                    "split_depth": child.split_depth,
                                }
                                for child in children
                            ],
                            "error": exc,
                        },
                    )
                queue = children + queue
                continue
            audit.append(
                _chunk_audit(chunk=chunk, stage=stage, status="failed", error=str(exc))
            )
            raise DocumentProcessingFailure(
                f"{stage} failed for {chunk.chunk_id}: {exc}"
            ) from exc

    expected = [
        page_id
        for chunk in initial_chunks
        for page_id in chunk.primary_unit_ids
    ]
    covered = [page_id for chunk, _ in successful for page_id in chunk.primary_unit_ids]
    if covered != expected or len(covered) != len(set(covered)):
        raise DocumentProcessingFailure(
            f"{stage} page reconciliation failed: expected {expected}, got {covered}."
        )
    return successful, audit


def _new_rejection_decision(
    *,
    candidate_id: str,
    candidate_type: CandidateType,
    errors: list[ErrorCode],
    explanation: str,
) -> ExtractionValidationDecision:
    return ExtractionValidationDecision(
        candidate_id=candidate_id,
        candidate_type=candidate_type,
        decision=ReviewDecision.REJECT,
        validation_gates_passed=[],
        error_codes=list(dict.fromkeys(errors)),
        explanation=explanation,
    )


def _missing_mapping_decision(candidate_id: str, candidate_type: CandidateType):
    return MappingValidationDecision(
        candidate_id=candidate_id,
        candidate_type=candidate_type,
        decision=ReviewDecision.REJECT,
        validated_outcome=MatchOutcome.EXCLUDE,
        error_codes=[ErrorCode.HUMAN_REVIEW_REQUIRED],
        explanation="Agent 5 returned no auditable precision-validation decision.",
    )


def _draft_to_action_candidate(
    draft: ExtractedPolicyActionDraft,
    *,
    record: SourceManifestRecord,
    chunk_id: str,
    sequence: int,
) -> PolicyActionCandidate:
    data = draft.model_dump()
    data["policy_document"] = (
        draft.policy_document
        or record.complete_official_title
        or record.exact_uploaded_filename
    )
    data["year"] = draft.year or record.year
    data["publisher"] = draft.publisher or record.publisher
    return PolicyActionCandidate(
        candidate_id=f"{record.source_id}-A{sequence:05d}",
        source_id=record.source_id,
        origin_chunk_id=chunk_id,
        **data,
    )


def _draft_to_target_candidate(
    draft: ExtractedPolicyTargetDraft,
    *,
    record: SourceManifestRecord,
    chunk_id: str,
    sequence: int,
) -> PolicyTargetCandidate:
    data = draft.model_dump()
    data["policy_document"] = (
        draft.policy_document
        or record.complete_official_title
        or record.exact_uploaded_filename
    )
    data["year"] = draft.year or record.year
    data["publisher"] = draft.publisher or record.publisher
    return PolicyTargetCandidate(
        candidate_id=f"{record.source_id}-T{sequence:05d}",
        source_id=record.source_id,
        origin_chunk_id=chunk_id,
        **data,
    )


def _rejection_record_from_decision(
    decision: ExtractionValidationDecision,
    candidate: PolicyActionCandidate | PolicyTargetCandidate | None,
) -> CandidateRejectionRecord:
    return CandidateRejectionRecord(
        candidate_type=decision.candidate_type,
        evidence_quote=candidate.evidence_quote if candidate else "",
        page_or_section=candidate.page_or_section if candidate else "",
        source_unit_ids=candidate.source_unit_ids if candidate else [],
        rejection_code=(
            decision.error_codes[0]
            if decision.error_codes
            else ErrorCode.HUMAN_REVIEW_REQUIRED
        ),
        explanation=decision.explanation,
    )


def _match_linkages(
    decision: ActionMatchDecision | TargetMatchDecision,
) -> list[str]:
    numbers = [decision.roadmap_action_number]
    if isinstance(decision, TargetMatchDecision):
        numbers.append(decision.second_roadmap_action_number)
    return [str(number).strip() for number in numbers if number]


def _validation_linkages(decision: MappingValidationDecision) -> list[str]:
    return [
        str(number).strip()
        for number in (
            decision.roadmap_action_number,
            decision.second_roadmap_action_number,
        )
        if number
    ]


def _human_review_match_decision(
    decision: ActionMatchDecision | TargetMatchDecision,
    roadmap_options: list[dict],
    *,
    reason: str,
) -> ActionMatchDecision | TargetMatchDecision:
    supplied = {
        str(option.get("roadmap_action_number") or "").strip()
        for option in roadmap_options
        if str(option.get("roadmap_action_number") or "").strip()
    }
    controlled_assessments: list[RoadmapOptionAssessment] = []
    for assessment in decision.evaluated_options:
        if assessment.roadmap_action_number not in supplied:
            continue
        error_codes = list(assessment.failure_codes)
        if ErrorCode.HUMAN_REVIEW_REQUIRED not in error_codes:
            error_codes.append(ErrorCode.HUMAN_REVIEW_REQUIRED)
        controlled_assessments.append(
            assessment.model_copy(
                update={
                    "failure_codes": error_codes,
                    "assessment": (
                        "Controller safeguard: the controlled shortlist review "
                        "could not be adopted. Original supplied-option assessment: "
                        + assessment.assessment
                    ),
                }
            )
        )

    if not controlled_assessments:
        fallback_number = (
            str(roadmap_options[0].get("roadmap_action_number") or "").strip()
            if roadmap_options
            else "UNAVAILABLE"
        )
        controlled_assessments.append(
            RoadmapOptionAssessment(
                roadmap_action_number=fallback_number,
                intervention_match=False,
                object_match=False,
                outcome_match=False,
                actor_or_beneficiary_match="not_applicable",
                scale_match="not_applicable",
                mechanism_match="not_applicable",
                mandatory_qualifiers_match=False,
                disqualifier_triggered=False,
                stronger_candidate_exists=False,
                failure_codes=[ErrorCode.HUMAN_REVIEW_REQUIRED],
                assessment=(
                    "Controller safeguard: no shortlist-compliant assessment "
                    "was returned, so no Roadmap Action was adopted."
                ),
            )
        )

    controlled_data = decision.model_dump(mode="json")
    controlled_data.update(
        {
            "outcome": MatchOutcome.EXCLUDE.value,
            "roadmap_action_number": None,
            "evaluated_options": [
                item.model_dump(mode="json") for item in controlled_assessments
            ],
            "stronger_alternative_test": (
                "No Roadmap Action was adopted because the bounded shortlist "
                "control ended in HUMAN_REVIEW_REQUIRED."
            ),
            "explanation": (
                "Controller safeguard: this candidate is EXCLUDE with "
                "HUMAN_REVIEW_REQUIRED. "
                + reason
            ),
        }
    )
    if isinstance(decision, TargetMatchDecision):
        controlled_data["second_roadmap_action_number"] = None
        controlled = TargetMatchDecision.model_validate(controlled_data)
    else:
        # A general-v1 action decision may carry a second linkage; an excluded
        # safeguard decision keeps neither link, in the legacy action shape.
        controlled_data.pop("second_roadmap_action_number", None)
        controlled = ActionMatchDecision.model_validate(controlled_data)
    return controlled


def _human_review_mapping_decision(
    decision: MappingValidationDecision,
    *,
    reason: str,
) -> MappingValidationDecision:
    error_codes = list(decision.error_codes)
    if ErrorCode.HUMAN_REVIEW_REQUIRED not in error_codes:
        error_codes.append(ErrorCode.HUMAN_REVIEW_REQUIRED)
    return decision.model_copy(
        update={
            "decision": ReviewDecision.REJECT,
            "validated_outcome": MatchOutcome.EXCLUDE,
            "roadmap_action_number": None,
            "second_roadmap_action_number": None,
            "error_codes": error_codes,
            "explanation": (
                "Controller safeguard: this candidate is EXCLUDE with "
                "HUMAN_REVIEW_REQUIRED. "
                + reason
            ),
        }
    )


def _has_authoritative_criteria(
    roadmap_options: list[dict],
    action_number: str,
    catalog: dict[str, dict],
) -> bool:
    authoritative = catalog.get(action_number)
    return authoritative is not None and any(
        option == authoritative for option in roadmap_options
    )


class FiveAgentPolicyMappingPipeline:
    """Run the Methodology v2.1 / Rules v2.6 five-agent workflow."""

    def __init__(
        self,
        *,
        api_key: str,
        model_configuration: AgentModelConfiguration | None = None,
    ) -> None:
        if not api_key or not api_key.strip():
            raise ValueError("An OpenAI API key is required.")
        self.api_key = api_key.strip()
        self.models = model_configuration or DEFAULT_AGENT_MODELS
        self.terminology = TerminologyService()
        self.audit_logger: PipelineAuditLogger | None = None
        self._progress_lock = threading.Lock()

    def _new_agent(self, agent_class, **kwargs):
        """Construct an agent; staged integrations may inject a transport factory."""
        return agent_class(**kwargs)

    def _audit(self) -> PipelineAuditLogger:
        if self.audit_logger is None:
            raise RuntimeError("System audit logger is not initialized for this run.")
        return self.audit_logger

    def _revalidate_agent5_shortlists(
        self,
        *,
        validator: ResultValidationAgent,
        source_id: str,
        mapping_payload: list[dict],
        mapping_validations: list[MappingValidationDecision],
        unit_lookup: dict[str, DocumentUnit],
    ) -> list[MappingValidationDecision]:
        """Supply canonical outside-shortlist criteria to Agent 5 exactly once."""

        payload_by_id = {item["candidate_id"]: item for item in mapping_payload}
        catalog = roadmap_by_number()
        controlled_decisions: list[MappingValidationDecision] = []
        for first_decision in mapping_validations:
            item = payload_by_id[first_decision.candidate_id]
            control = item["roadmap_shortlist_control"]
            if control.get("human_review_required"):
                controlled_decisions.append(
                    _human_review_mapping_decision(
                        first_decision,
                        reason=(
                            "The bounded Agent 3/4 shortlist rerun was invalid or "
                            "inconclusive; Agent 5 cannot silently revive it."
                        ),
                    )
                )
                continue

            original_options = list(item["roadmap_options"])
            supplied = {
                str(option["roadmap_action_number"])
                for option in original_options
            }
            proposed_linkages = list(
                dict.fromkeys(_validation_linkages(first_decision))
            )
            outside = [
                number for number in proposed_linkages if number not in supplied
            ]
            if not outside:
                control["criteria_evaluated_numbers"] = sorted(
                    set(control.get("criteria_evaluated_numbers", [])).union(
                        proposed_linkages
                    )
                )
                controlled_decisions.append(first_decision)
                continue

            invalid = [number for number in outside if number not in catalog]
            if invalid:
                controlled = _human_review_mapping_decision(
                    first_decision,
                    reason=(
                        "Agent 5 proposed noncanonical Roadmap Action number(s): "
                        + ", ".join(invalid)
                        + "."
                    ),
                )
                control.update(
                    {
                        "agent5_outside_shortlist_actions_proposed": outside,
                        "agent5_shortlist_expansion_attempts": 0,
                        "invalid_roadmap_action_numbers": invalid,
                        "human_review_required": True,
                        "final_candidate_disposition": "HUMAN_REVIEW_REQUIRED",
                    }
                )
                self._audit().log_event(
                    pipeline_stage="agent_5_shortlist_control",
                    event_type="INVALID_ROADMAP_ACTION_REJECTED",
                    component="Python Agent 5 shortlist controller",
                    agent_number=5,
                    agent_name="mapping_validation",
                    source_id=source_id,
                    page_ids=item.get("source_unit_ids", []),
                    candidate_ids=[first_decision.candidate_id],
                    summary=(
                        "A noncanonical Agent 5 Roadmap Action was rejected "
                        "without stopping the document."
                    ),
                    payload={
                        "candidate_id": first_decision.candidate_id,
                        "original_python_shortlist": control[
                            "original_python_shortlist"
                        ],
                        "agent5_supplied_options_before": original_options,
                        "outside_shortlist_action_proposed": outside,
                        "canonical": False,
                        "complete_criteria_added": [],
                        "rerun_attempt_number": None,
                        "rerun_result": None,
                        "agent5_first_validation_decision": first_decision.model_dump(
                            mode="json"
                        ),
                        "final_candidate_disposition": "HUMAN_REVIEW_REQUIRED",
                        "controlled_validation_decision": controlled.model_dump(
                            mode="json"
                        ),
                    },
                )
                controlled_decisions.append(controlled)
                continue

            added_criteria = [catalog[number] for number in outside]
            expanded_options = original_options + added_criteria
            item["roadmap_options"] = expanded_options
            control.update(
                {
                    "agent5_outside_shortlist_actions_proposed": outside,
                    "agent5_shortlist_expansion_attempts": 1,
                    "agent5_complete_criteria_added": added_criteria,
                }
            )
            rerun_output = None
            rerun_error = None
            try:
                rerun_output = validator.revalidate_mapping_with_expanded_options(
                    source_id=source_id,
                    candidate=item,
                    original_roadmap_options=original_options,
                    expanded_roadmap_options=expanded_options,
                    first_validation_decision=first_decision.model_dump(mode="json"),
                    required_evaluation_numbers=outside,
                    unit_lookup=unit_lookup,
                )
            except Exception as exc:
                rerun_error = {
                    "error_type": type(exc).__name__,
                    "error_message": str(exc),
                }

            rerun = rerun_output.decision if rerun_output is not None else None
            explicitly_evaluated = set(
                rerun_output.evaluated_roadmap_action_numbers
                if rerun_output is not None
                else []
            )
            rerun_linkages = _validation_linkages(rerun) if rerun else []
            expanded_numbers = {
                str(option["roadmap_action_number"])
                for option in expanded_options
            }
            valid_rerun = (
                rerun is not None
                and set(outside).issubset(explicitly_evaluated)
                and set(rerun_linkages).issubset(expanded_numbers)
                and all(number in catalog for number in rerun_linkages)
            )
            if valid_rerun:
                controlled = rerun
                control["criteria_evaluated_numbers"] = sorted(
                    set(control.get("criteria_evaluated_numbers", [])).union(
                        explicitly_evaluated,
                        rerun_linkages,
                    )
                )
                disposition = "AGENT5_REVALIDATION_ACCEPTED"
            else:
                second_outside = [
                    number
                    for number in rerun_linkages
                    if number not in expanded_numbers
                ]
                reason = (
                    "The single controlled Agent 5 shortlist revalidation was "
                    "invalid or did not explicitly evaluate all added criteria"
                )
                if second_outside:
                    reason += (
                        "; it proposed another unsupplied Action: "
                        + ", ".join(second_outside)
                    )
                if rerun_error:
                    reason += "; rerun error: " + rerun_error["error_message"]
                reason += "."
                controlled = _human_review_mapping_decision(
                    rerun or first_decision,
                    reason=reason,
                )
                control.update(
                    {
                        "agent5_second_outside_shortlist_actions": second_outside,
                        "human_review_required": True,
                        "final_candidate_disposition": "HUMAN_REVIEW_REQUIRED",
                    }
                )
                disposition = "HUMAN_REVIEW_REQUIRED"

            self._audit().log_event(
                pipeline_stage="agent_5_shortlist_revalidation",
                event_type="ROADMAP_SHORTLIST_EXPANDED",
                component="Python Agent 5 shortlist controller",
                agent_number=5,
                agent_name="mapping_validation",
                source_id=source_id,
                page_ids=item.get("source_unit_ids", []),
                candidate_ids=[first_decision.candidate_id],
                summary=(
                    "A canonical Agent 5 outside-shortlist Action received "
                    "complete criteria and one controlled revalidation."
                ),
                payload={
                    "candidate_id": first_decision.candidate_id,
                    "original_python_shortlist": control[
                        "original_python_shortlist"
                    ],
                    "agent5_supplied_options_before": original_options,
                    "outside_shortlist_action_proposed": outside,
                    "canonical": True,
                    "complete_criteria_added": added_criteria,
                    "rerun_attempt_number": 2,
                    "rerun_result": (
                        rerun_output.model_dump(mode="json")
                        if rerun_output is not None
                        else None
                    ),
                    "rerun_error": rerun_error,
                    "agent5_first_validation_decision": first_decision.model_dump(
                        mode="json"
                    ),
                    "final_candidate_disposition": disposition,
                    "controlled_validation_decision": controlled.model_dump(
                        mode="json"
                    ),
                },
            )
            controlled_decisions.append(controlled)

        return controlled_decisions

    def _arbitrate_agent5_conflicts(
        self,
        *,
        validator: ResultValidationAgent,
        source_id: str,
        mapping_payload: list[dict],
        mapping_validations: list[MappingValidationDecision],
        unit_lookup: dict[str, DocumentUnit],
    ) -> list[MappingValidationDecision]:
        """Resolve one controlled Agents 3/4 versus Agent 5 mapping conflict."""

        payload_by_id = {item["candidate_id"]: item for item in mapping_payload}
        catalog = roadmap_by_number()
        safeguarded_ids: set[str] = set()

        def controlled_position(
            decision: dict,
            *,
            outcome_key: str,
            candidate_type: CandidateType,
        ) -> dict:
            outcome = str(decision.get(outcome_key) or MatchOutcome.EXCLUDE.value)
            if outcome == MatchOutcome.EXCLUDE.value:
                return {
                    "outcome": MatchOutcome.EXCLUDE.value,
                    "roadmap_action_number": None,
                    "second_roadmap_action_number": None,
                }
            return {
                "outcome": "INCLUDE",
                "roadmap_action_number": decision.get("roadmap_action_number"),
                "second_roadmap_action_number": (
                    decision.get("second_roadmap_action_number")
                    if candidate_type == CandidateType.TARGET
                    else None
                ),
            }

        def position_key(position: dict) -> tuple[str, str | None, str | None]:
            return (
                str(position["outcome"]),
                position.get("roadmap_action_number"),
                position.get("second_roadmap_action_number"),
            )

        def criteria_for(position: dict) -> list[dict]:
            criteria: list[dict] = []
            for number in (
                position.get("roadmap_action_number"),
                position.get("second_roadmap_action_number"),
            ):
                if number and number in catalog and catalog[number] not in criteria:
                    criteria.append(catalog[number])
            return criteria

        def route_to_human_review(
            first_decision: MappingValidationDecision,
            detail: str,
        ) -> MappingValidationDecision:
            error_codes = list(first_decision.error_codes)
            if ErrorCode.HUMAN_REVIEW_REQUIRED not in error_codes:
                error_codes.append(ErrorCode.HUMAN_REVIEW_REQUIRED)
            return first_decision.model_copy(
                update={
                    "decision": ReviewDecision.REJECT,
                    "validated_outcome": MatchOutcome.EXCLUDE,
                    "roadmap_action_number": None,
                    "second_roadmap_action_number": None,
                    "error_codes": error_codes,
                    "explanation": (
                        "Final arbitration matched neither controlled position; "
                        "the candidate was routed to HUMAN_REVIEW_REQUIRED. "
                        + detail
                    ),
                }
            )

        def original_as_validation(
            *,
            candidate_type: CandidateType,
            original_decision: dict,
        ) -> MappingValidationDecision:
            outcome = MatchOutcome(original_decision["outcome"])
            error_codes: list[ErrorCode] = []
            if outcome == MatchOutcome.EXCLUDE:
                for assessment in original_decision.get("evaluated_options", []):
                    for code in assessment.get("failure_codes", []):
                        parsed = ErrorCode(code)
                        if parsed not in error_codes:
                            error_codes.append(parsed)
                if not error_codes:
                    error_codes.append(ErrorCode.HUMAN_REVIEW_REQUIRED)
            return MappingValidationDecision(
                candidate_id=original_decision["candidate_id"],
                candidate_type=candidate_type,
                decision=ReviewDecision.APPROVE,
                validated_outcome=outcome,
                roadmap_action_number=original_decision.get(
                    "roadmap_action_number"
                ),
                second_roadmap_action_number=original_decision.get(
                    "second_roadmap_action_number"
                ),
                error_codes=error_codes,
                terminology_check=original_decision.get(
                    "terminology_check", "NOT_REQUIRED"
                ),
                terminology_note=original_decision.get("terminology_note", ""),
                explanation=original_decision["explanation"],
            )

        def control_unresolved_revision(
            decision: MappingValidationDecision,
        ) -> MappingValidationDecision:
            blocking_codes = sorted(
                _UNRESOLVED_ROW_ERROR_CODES.intersection(decision.error_codes),
                key=lambda item: item.value,
            )
            if (
                decision.validated_outcome != MatchOutcome.EXCLUDE
                and blocking_codes
            ):
                original = decision
                decision = decision.model_copy(
                    update={
                        "decision": ReviewDecision.REJECT,
                        "validated_outcome": MatchOutcome.EXCLUDE,
                        "roadmap_action_number": None,
                        "second_roadmap_action_number": None,
                        "explanation": (
                            "Excluded by the deterministic Agent 5 controller because "
                            "the proposed inclusion still had unresolved final-row "
                            "defects: "
                            + ", ".join(code.value for code in blocking_codes)
                            + ". Original review: "
                            + original.explanation
                        ),
                    }
                )
                item = payload_by_id.get(decision.candidate_id, {})
                self._audit().log_event(
                    pipeline_stage="agent_5_mapping_validation",
                    event_type="UNRESOLVED_AGENT5_REVISION_DOWNGRADED",
                    component="Python Agent 5 validation controller",
                    agent_number=5,
                    agent_name="mapping_validation",
                    source_id=source_id,
                    page_ids=item.get("source_unit_ids", []),
                    candidate_ids=[decision.candidate_id],
                    summary=(
                        "An inclusion with unresolved evidence or final-row field "
                        "defects was deterministically downgraded to EXCLUDE."
                    ),
                    payload={
                        "blocking_error_codes": [
                            code.value for code in blocking_codes
                        ],
                        "original_validation": original.model_dump(mode="json"),
                        "controlled_validation": decision.model_dump(mode="json"),
                    },
                )
                safeguarded_ids.add(decision.candidate_id)
            return decision

        first_decisions = list(mapping_validations)
        controlled_decisions = [
            control_unresolved_revision(decision)
            for decision in first_decisions
        ]
        resolved_decisions: list[MappingValidationDecision] = []
        for first_decision, controlled_decision in zip(
            first_decisions,
            controlled_decisions,
        ):
            candidate_id = first_decision.candidate_id
            item = payload_by_id.get(candidate_id)
            if item is None or candidate_id in safeguarded_ids:
                resolved_decisions.append(controlled_decision)
                continue
            shortlist_control = item.get("roadmap_shortlist_control", {})
            if shortlist_control.get("human_review_required"):
                resolved_decisions.append(controlled_decision)
                continue
            candidate_type = CandidateType(item["candidate_type"])
            original_decision = item["initial_match_decision"]
            original_position = controlled_position(
                original_decision,
                outcome_key="outcome",
                candidate_type=candidate_type,
            )
            agent5_decision_json = first_decision.model_dump(mode="json")
            agent5_position = controlled_position(
                agent5_decision_json,
                outcome_key="validated_outcome",
                candidate_type=candidate_type,
            )
            allowed = {
                str(option["roadmap_action_number"])
                for option in shortlist_control.get(
                    "agents_3_4_supplied_roadmap_options",
                    item["roadmap_options"],
                )
            }
            agent5_numbers = [
                number
                for number in (
                    agent5_position.get("roadmap_action_number"),
                    agent5_position.get("second_roadmap_action_number"),
                )
                if number
            ]
            unsupplied = [number for number in agent5_numbers if number not in allowed]
            positions_differ = position_key(original_position) != position_key(
                agent5_position
            )
            agent5_exclusion_conflict = (
                agent5_position["outcome"] == MatchOutcome.EXCLUDE.value
                and original_position["outcome"] != MatchOutcome.EXCLUDE.value
            )
            if not positions_differ or not (unsupplied or agent5_exclusion_conflict):
                resolved_decisions.append(controlled_decision)
                continue

            original_criteria = criteria_for(original_position)
            agent5_criteria = criteria_for(agent5_position)
            base_audit_payload = {
                "candidate_id": candidate_id,
                "candidate": {
                    key: value
                    for key, value in item.items()
                    if key not in {
                        "initial_match_decision",
                        "roadmap_options",
                        "terminology_support",
                    }
                },
                "controlled_positions": {
                    "agents_3_4": original_position,
                    "agent_5": agent5_position,
                },
                "original_agents_3_4_decision": original_decision,
                "agent_5_first_validation_decision": agent5_decision_json,
                "supplied_roadmap_criteria": {
                    "agents_3_4": original_criteria,
                    "agent_5": agent5_criteria,
                },
            }
            self._audit().log_event(
                pipeline_stage="agent_5_final_conflict_arbitration",
                event_type="AGENT5_CONFLICT_DETECTED",
                component="Python Agent 5 arbitration controller",
                agent_number=5,
                agent_name="mapping_validation",
                source_id=source_id,
                page_ids=item.get("source_unit_ids", []),
                candidate_ids=[candidate_id],
                summary=(
                    "Agent 5 proposed a controlled position conflicting with the "
                    "original Agents 3/4 position."
                ),
                payload={
                    **base_audit_payload,
                    "final_arbitration_response": None,
                    "deterministic_disposition": "CONFLICT_DETECTED",
                },
            )

            unknown_first_numbers = [
                number for number in agent5_numbers if number not in catalog
            ]
            arbitration_response: MappingConflictArbitrationDecision | None = None
            arbitration_error: dict | None = None
            if unknown_first_numbers:
                resolved = route_to_human_review(
                    first_decision,
                    "Agent 5's first conflicting position contained unknown "
                    "Roadmap Action number(s): "
                    + ", ".join(unknown_first_numbers)
                    + ".",
                )
            else:
                self._audit().log_event(
                    pipeline_stage="agent_5_final_conflict_arbitration",
                    event_type="AGENT5_FINAL_ARBITRATION_REQUESTED",
                    component="Python Agent 5 arbitration controller",
                    agent_number=5,
                    agent_name="mapping_validation",
                    source_id=source_id,
                    page_ids=item.get("source_unit_ids", []),
                    candidate_ids=[candidate_id],
                    summary="One final Agent 5 conflict arbitration was requested.",
                    payload={
                        **base_audit_payload,
                        "final_arbitration_response": None,
                        "deterministic_disposition": "ARBITRATION_REQUESTED",
                    },
                )
                try:
                    arbitration_response = validator.arbitrate_mapping_conflict(
                        source_id=source_id,
                        candidate=item,
                        original_match_decision=original_decision,
                        first_validation_decision=agent5_decision_json,
                        original_roadmap_criteria=original_criteria,
                        agent5_roadmap_criteria=agent5_criteria,
                        unit_lookup=unit_lookup,
                    )
                except Exception as exc:
                    arbitration_error = {
                        "error_type": type(exc).__name__,
                        "error_message": str(exc),
                    }

                if arbitration_response is None:
                    resolved = route_to_human_review(
                        first_decision,
                        "The single final arbitration call did not return a valid "
                        "controlled decision.",
                    )
                else:
                    arbitration_json = arbitration_response.model_dump(mode="json")
                    final_position = controlled_position(
                        arbitration_json,
                        outcome_key="validated_outcome",
                        candidate_type=candidate_type,
                    )
                    selected_original = (
                        arbitration_response.selected_position
                        == ConflictArbitrationPosition.AGENTS_3_4
                        and position_key(final_position)
                        == position_key(original_position)
                    )
                    selected_agent5 = (
                        arbitration_response.selected_position
                        == ConflictArbitrationPosition.AGENT_5
                        and position_key(final_position)
                        == position_key(agent5_position)
                    )
                    if selected_original:
                        resolved = original_as_validation(
                            candidate_type=candidate_type,
                            original_decision=original_decision,
                        )
                    elif selected_agent5:
                        resolved = first_decision
                        currently_supplied = {
                            str(option["roadmap_action_number"])
                            for option in item["roadmap_options"]
                        }
                        for criteria in agent5_criteria:
                            number = str(criteria["roadmap_action_number"])
                            if number not in currently_supplied:
                                item["roadmap_options"].append(criteria)
                                currently_supplied.add(number)
                    else:
                        resolved = route_to_human_review(
                            first_decision,
                            "The arbitration response selected neither exact "
                            "controlled position or attempted a third/unknown "
                            "Roadmap Action.",
                        )

            if resolved.validated_outcome != MatchOutcome.EXCLUDE:
                shortlist_control["criteria_evaluated_numbers"] = sorted(
                    set(
                        shortlist_control.get(
                            "criteria_evaluated_numbers",
                            [],
                        )
                    ).union(_validation_linkages(resolved))
                )

            final_response_payload = (
                arbitration_response.model_dump(mode="json")
                if arbitration_response is not None
                else {"arbitration_error": arbitration_error}
            )
            if (
                arbitration_response is not None
                and arbitration_response.selected_position
                == ConflictArbitrationPosition.AGENTS_3_4
                and resolved.validated_outcome
                == MatchOutcome(original_decision["outcome"])
                and resolved.roadmap_action_number
                == original_decision.get("roadmap_action_number")
                and resolved.second_roadmap_action_number
                == original_decision.get("second_roadmap_action_number")
            ):
                resolution_event = "AGENT5_ARBITRATION_AGENTS_3_4_SELECTED"
                disposition = "AGENTS_3_4_POSITION_SELECTED"
            elif resolved is first_decision:
                resolution_event = "AGENT5_ARBITRATION_AGENT5_SELECTED"
                disposition = "AGENT_5_POSITION_SELECTED"
            else:
                resolution_event = "AGENT5_ARBITRATION_NEITHER_SELECTED"
                disposition = "HUMAN_REVIEW_REQUIRED"
            self._audit().log_event(
                pipeline_stage="agent_5_final_conflict_arbitration",
                event_type=resolution_event,
                component="Python Agent 5 arbitration controller",
                agent_number=5,
                agent_name="mapping_validation",
                source_id=source_id,
                page_ids=item.get("source_unit_ids", []),
                candidate_ids=[candidate_id],
                summary=(
                    "Final arbitration was resolved deterministically without "
                    "stopping the document."
                ),
                payload={
                    **base_audit_payload,
                    "final_arbitration_response": final_response_payload,
                    "deterministic_disposition": disposition,
                    "resolved_validation_decision": resolved.model_dump(mode="json"),
                },
            )
            resolved_decisions.append(resolved)

        return resolved_decisions

    def _transition_source(
        self,
        record: SourceManifestRecord,
        to_state: DocumentState,
        reason: str,
    ) -> None:
        before = record.model_dump(mode="json")
        transition_state(record, to_state, reason)
        self._audit().log_event(
            pipeline_stage="source_state_control",
            event_type="SOURCE_STATE_TRANSITION",
            component="Python document state machine",
            source_id=record.source_id,
            document_name=record.exact_uploaded_filename,
            page_ids=record.expected_page_ids,
            summary=reason,
            payload={"state_before": before, "state_after": record.model_dump(mode="json")},
        )

    def _set_source_disposition(
        self,
        record: SourceManifestRecord,
        disposition: FinalDisposition,
        reason: str,
    ) -> None:
        before = record.model_dump(mode="json")
        set_final_disposition(record, disposition, reason)
        self._audit().log_event(
            pipeline_stage="source_state_control",
            event_type="SOURCE_FINAL_DISPOSITION",
            component="Python document state machine",
            source_id=record.source_id,
            document_name=record.exact_uploaded_filename,
            page_ids=record.expected_page_ids,
            summary=reason,
            payload={
                "disposition": disposition.value,
                "state_before": before,
                "state_after": record.model_dump(mode="json"),
            },
        )

    def _progress(self, callback, message: str, fraction: float) -> None:
        if callback is None:
            return
        with self._progress_lock:
            callback(message, min(max(float(fraction), 0.0), 1.0))

    def _prepare_runtime(
        self,
        *,
        record: SourceManifestRecord,
        review: DocumentReviewRecord,
        sandbox: DocumentSandbox,
    ) -> DocumentRuntime:
        if sandbox.source_path is None or sandbox.images_dir is None or sandbox.units_dir is None:
            raise RuntimeError("Document sandbox was not initialized.")
        snapshot = read_document(
            sandbox.source_path,
            images_dir=sandbox.images_dir,
            working_dir=sandbox.units_dir,
        )
        for unit in snapshot.units:
            unit.unit_id = f"{record.source_id}-P{unit.page_number:03d}"
        if any(unit.unreadable for unit in snapshot.units):
            bad = [unit.unit_id for unit in snapshot.units if unit.unreadable]
            raise DocumentProcessingFailure(
                "Rendered PDF pages are unreadable: " + ", ".join(bad)
            )

        expected_page_ids = [unit.unit_id for unit in snapshot.units]
        record.authoritative_pdf_sha256 = snapshot.authoritative_pdf_sha256
        record.normalized_text_sha256 = snapshot.normalized_text_sha256
        record.total_pdf_pages = snapshot.total_pdf_pages
        record.expected_page_ids = expected_page_ids
        record.complete_official_title = record.exact_uploaded_filename
        review.total_pdf_pages = snapshot.total_pdf_pages
        review.expected_page_ids = expected_page_ids
        review.complete_official_title = record.complete_official_title
        chunks = build_chunks(record.source_id, snapshot.units)
        if not chunks:
            raise DocumentProcessingFailure("Document produced no controlled page batches.")
        self._audit().log_event(
            pipeline_stage="authoritative_pdf_preparation",
            event_type="AUTHORITATIVE_PAGE_INVENTORY_CREATED",
            component="Python document reader",
            source_id=record.source_id,
            document_name=record.exact_uploaded_filename,
            page_ids=expected_page_ids,
            summary=f"Created immutable inventory for {snapshot.total_pdf_pages} authoritative PDF pages.",
            payload={
                "source_record": record.model_dump(mode="json"),
                "authoritative_pdf_sha256": snapshot.authoritative_pdf_sha256,
                "normalized_text_sha256": snapshot.normalized_text_sha256,
                "pages": [
                    {
                        "page_id": unit.unit_id,
                        "page_number": unit.page_number,
                        "locator": unit.locator,
                        "text_sha256": sha256(
                            unit.text.encode("utf-8")
                        ).hexdigest(),
                        "text_character_count": len(unit.text),
                        "image_path": str(unit.image_path) if unit.image_path else "",
                        "unreadable": unit.unreadable,
                    }
                    for unit in snapshot.units
                ],
                "chunks": [
                    {
                        "chunk_id": chunk.chunk_id,
                        "primary_page_ids": chunk.primary_unit_ids,
                        "context_page_ids": chunk.context_unit_ids,
                        "split_depth": chunk.split_depth,
                    }
                    for chunk in chunks
                ],
            },
        )
        return DocumentRuntime(
            record=record,
            review=review,
            sandbox=sandbox,
            snapshot=snapshot,
            chunks=chunks,
            unit_lookup={unit.unit_id: unit for unit in snapshot.units},
        )

    def _update_metadata_from_candidates(
        self,
        runtime: DocumentRuntime,
        actions: list[PolicyActionCandidate],
        targets: list[PolicyTargetCandidate],
    ) -> None:
        candidates = [*actions, *targets]
        record = runtime.record
        review = runtime.review
        fallback_title = record.complete_official_title or record.exact_uploaded_filename
        explicit_titles = [
            item.policy_document
            for item in candidates
            if item.policy_document
            and item.policy_document.strip().casefold()
            != record.exact_uploaded_filename.strip().casefold()
        ]
        record.complete_official_title = _most_common_nonblank(
            explicit_titles,
            fallback_title,
        )
        record.year = _most_common_nonblank([item.year for item in candidates], record.year)
        record.publisher = _most_common_nonblank(
            [item.publisher for item in candidates],
            record.publisher,
        )
        review.complete_official_title = record.complete_official_title
        review.publication_or_adoption_year = record.year
        review.publisher = record.publisher
        for item in candidates:
            if not item.policy_document:
                item.policy_document = record.complete_official_title
            if not item.year:
                item.year = record.year
            if not item.publisher:
                item.publisher = record.publisher

    def _source_gate_candidates(
        self,
        *,
        runtime: DocumentRuntime,
        actions: list[PolicyActionCandidate],
        targets: list[PolicyTargetCandidate],
        action_origin_pages: dict[str, set[str]],
        target_origin_pages: dict[str, set[str]],
        explanation_prefix: str,
    ) -> tuple[
        list[PolicyActionCandidate],
        list[PolicyTargetCandidate],
        list[ExtractionValidationDecision],
    ]:
        clean_actions: list[PolicyActionCandidate] = []
        clean_targets: list[PolicyTargetCandidate] = []
        decisions: list[ExtractionValidationDecision] = []
        for candidate, candidate_type, origins, destination in (
            *[
                (item, CandidateType.ACTION, action_origin_pages, clean_actions)
                for item in actions
            ],
            *[
                (item, CandidateType.TARGET, target_origin_pages, clean_targets)
                for item in targets
            ],
        ):
            errors = validate_candidate_source(candidate, runtime.unit_lookup)
            allowed = origins.get(candidate.origin_chunk_id, set())
            if not allowed or not set(candidate.source_unit_ids).issubset(allowed):
                errors.append(ErrorCode.LOCATOR_MISMATCH)
            if errors:
                decisions.append(
                    _new_rejection_decision(
                        candidate_id=candidate.candidate_id,
                        candidate_type=candidate_type,
                        errors=errors,
                        explanation=f"{explanation_prefix} deterministic source/provenance gate failed.",
                    )
                )
            else:
                destination.append(candidate)
        return clean_actions, clean_targets, decisions

    def _extract_document(self, runtime: DocumentRuntime) -> DocumentExtractionResult:
        record = runtime.record
        review = runtime.review
        action_agent = self._new_agent(PolicyActionExtractionAgent,
            api_key=self.api_key,
            model=self.models.agent_1_model,
            reasoning_effort=self.models.agent_1_reasoning,
            audit_logger=self._audit(),
        )
        target_agent = self._new_agent(PolicyTargetExtractionAgent,
            api_key=self.api_key,
            model=self.models.agent_2_model,
            reasoning_effort=self.models.agent_2_reasoning,
            audit_logger=self._audit(),
        )
        with ThreadPoolExecutor(max_workers=2) as executor:
            action_future = executor.submit(
                _run_chunk_stage_with_split,
                initial_chunks=runtime.chunks,
                stage="agent_1_action_extraction",
                runner=lambda chunk: action_agent.run(
                    chunk=chunk,
                    country=record.country,
                    source_filename=record.exact_uploaded_filename,
                    official_title=record.complete_official_title,
                    year=record.year,
                    publisher=record.publisher,
                ),
                audit_logger=self._audit(),
            )
            target_future = executor.submit(
                _run_chunk_stage_with_split,
                initial_chunks=runtime.chunks,
                stage="agent_2_target_extraction",
                runner=lambda chunk: target_agent.run(
                    chunk=chunk,
                    country=record.country,
                    source_filename=record.exact_uploaded_filename,
                    official_title=record.complete_official_title,
                    year=record.year,
                    publisher=record.publisher,
                ),
                audit_logger=self._audit(),
            )
            action_outputs, action_audit = action_future.result()
            target_outputs, target_audit = target_future.result()

        action_pages = [
            page_id for chunk, _ in action_outputs for page_id in chunk.primary_unit_ids
        ]
        target_pages = [
            page_id for chunk, _ in target_outputs for page_id in chunk.primary_unit_ids
        ]
        action_gate_passed = action_pages == record.expected_page_ids
        target_gate_passed = target_pages == record.expected_page_ids
        action_retried = [
            page_id
            for item in action_audit
            if item.status == "split-and-retry"
            for page_id in item.primary_unit_ids
        ]
        target_retried = [
            page_id
            for item in target_audit
            if item.status == "split-and-retry"
            for page_id in item.primary_unit_ids
        ]
        self._audit().log_page_coverage(
            source_id=record.source_id,
            document_name=record.exact_uploaded_filename,
            agent_number=1,
            pipeline_stage="agent_1_action_extraction",
            expected_page_ids=record.expected_page_ids,
            assigned_page_ids=record.expected_page_ids,
            processed_page_ids=action_pages,
            failed_page_ids=[page for page in record.expected_page_ids if page not in action_pages],
            retried_page_ids=action_retried,
            hard_gate_passed=action_gate_passed,
            explanation="Independent Agent 1 page-coverage hard gate.",
        )
        self._audit().log_page_coverage(
            source_id=record.source_id,
            document_name=record.exact_uploaded_filename,
            agent_number=2,
            pipeline_stage="agent_2_target_extraction",
            expected_page_ids=record.expected_page_ids,
            assigned_page_ids=record.expected_page_ids,
            processed_page_ids=target_pages,
            failed_page_ids=[page for page in record.expected_page_ids if page not in target_pages],
            retried_page_ids=target_retried,
            hard_gate_passed=target_gate_passed,
            explanation="Independent Agent 2 page-coverage hard gate.",
        )
        if not action_gate_passed or not target_gate_passed:
            raise DocumentProcessingFailure("Independent Agent 1/2 document page gates failed.")
        record.action_processed_page_ids = action_pages
        record.target_processed_page_ids = target_pages
        record.action_coverage_complete = True
        record.target_coverage_complete = True
        review.action_processed_page_ids = action_pages
        review.target_processed_page_ids = target_pages

        action_origin_pages = {
            chunk.chunk_id: set(chunk.primary_unit_ids) for chunk, _ in action_outputs
        }
        target_origin_pages = {
            chunk.chunk_id: set(chunk.primary_unit_ids) for chunk, _ in target_outputs
        }
        action_drafts: list[tuple[str, ExtractedPolicyActionDraft]] = []
        target_drafts: list[tuple[str, ExtractedPolicyTargetDraft]] = []
        for chunk, output in action_outputs:
            action_drafts.extend((chunk.chunk_id, draft) for draft in output.actions)
            review.rejection_records.extend(output.rejected_candidates)
        for chunk, output in target_outputs:
            target_drafts.extend((chunk.chunk_id, draft) for draft in output.targets)
            review.rejection_records.extend(output.rejected_candidates)
        model_action_rejections = sum(
            item.candidate_type in {CandidateType.ACTION, CandidateType.BOTH}
            for item in review.rejection_records
        )
        model_target_rejections = sum(
            item.candidate_type in {CandidateType.TARGET, CandidateType.BOTH}
            for item in review.rejection_records
        )
        model_rejections = list(review.rejection_records)

        actions = [
            _draft_to_action_candidate(
                draft,
                record=record,
                chunk_id=chunk_id,
                sequence=index,
            )
            for index, (chunk_id, draft) in enumerate(action_drafts, start=1)
        ]
        targets = [
            _draft_to_target_candidate(
                draft,
                record=record,
                chunk_id=chunk_id,
                sequence=index,
            )
            for index, (chunk_id, draft) in enumerate(target_drafts, start=1)
        ]
        self._update_metadata_from_candidates(runtime, actions, targets)

        for candidate, candidate_type in (
            *[(item, CandidateType.ACTION) for item in actions],
            *[(item, CandidateType.TARGET) for item in targets],
        ):
            self._audit().log_candidate_transition(
                candidate_id=candidate.candidate_id,
                candidate_type=candidate_type.value,
                source_id=record.source_id,
                page_ids=candidate.source_unit_ids,
                changed_by=f"Agent {1 if candidate_type == CandidateType.ACTION else 2}",
                pipeline_stage=(
                    "agent_1_action_extraction"
                    if candidate_type == CandidateType.ACTION
                    else "agent_2_target_extraction"
                ),
                change_type="CREATED",
                state_before=None,
                state_after={
                    "candidate_type": candidate_type.value,
                    "candidate": candidate.model_dump(mode="json"),
                    "lifecycle_status": "EXTRACTED_PENDING_SOURCE_GATES",
                },
                reason="Agent extraction draft received an immutable Python candidate ID.",
                supporting_evidence={
                    "evidence_quote": candidate.evidence_quote,
                    "locator": candidate.page_or_section,
                    "page_ids": candidate.source_unit_ids,
                },
            )
        for rejection_index, rejection in enumerate(model_rejections, start=1):
            synthetic_id = f"{record.source_id}-MODEL-REJ-{rejection_index:05d}"
            self._audit().log_candidate_transition(
                candidate_id=synthetic_id,
                candidate_type=rejection.candidate_type.value,
                source_id=record.source_id,
                page_ids=rejection.source_unit_ids,
                changed_by=(
                    "Agent 1/2"
                    if rejection.candidate_type == CandidateType.BOTH
                    else ("Agent 1" if rejection.candidate_type == CandidateType.ACTION else "Agent 2")
                ),
                pipeline_stage="initial_extraction",
                change_type="REJECTED",
                state_before=None,
                state_after={
                    "audit_candidate_id": synthetic_id,
                    "rejection": rejection.model_dump(mode="json"),
                    "lifecycle_status": "REJECTED_DURING_EXTRACTION",
                },
                reason=rejection.explanation,
                supporting_evidence={
                    "evidence_quote": rejection.evidence_quote,
                    "error_code": rejection.rejection_code.value,
                },
            )

        candidate_by_id = {
            **{item.candidate_id: item for item in actions},
            **{item.candidate_id: item for item in targets},
        }
        deduped_actions, deduped_targets, duplicate_decisions = (
            remove_exact_same_source_duplicates(actions, targets)
        )
        clean_actions, clean_targets, source_decisions = self._source_gate_candidates(
            runtime=runtime,
            actions=deduped_actions,
            targets=deduped_targets,
            action_origin_pages=action_origin_pages,
            target_origin_pages=target_origin_pages,
            explanation_prefix="Initial extraction",
        )
        extraction_decisions = duplicate_decisions + source_decisions
        for decision in extraction_decisions:
            review.rejection_records.append(
                _rejection_record_from_decision(
                    decision,
                    candidate_by_id.get(decision.candidate_id),
                )
            )
            candidate = candidate_by_id.get(decision.candidate_id)
            self._audit().log_candidate_transition(
                candidate_id=decision.candidate_id,
                candidate_type=decision.candidate_type.value,
                source_id=record.source_id,
                page_ids=candidate.source_unit_ids if candidate else [],
                parent_candidate_id=decision.duplicate_of_candidate_id or "",
                changed_by="Python deterministic candidate gates",
                pipeline_stage="candidate_source_and_deduplication_gates",
                change_type=(
                    "DEDUPLICATED"
                    if ErrorCode.DUPLICATE_SAME_SOURCE in decision.error_codes
                    else "REJECTED"
                ),
                state_after={
                    "candidate": candidate.model_dump(mode="json") if candidate else None,
                    "decision": decision.model_dump(mode="json"),
                    "lifecycle_status": "REJECTED",
                },
                reason=decision.explanation,
                supporting_evidence={"error_codes": [code.value for code in decision.error_codes]},
            )

        for candidate, candidate_type in (
            *[(item, CandidateType.ACTION) for item in clean_actions],
            *[(item, CandidateType.TARGET) for item in clean_targets],
        ):
            self._audit().log_candidate_transition(
                candidate_id=candidate.candidate_id,
                candidate_type=candidate_type.value,
                source_id=record.source_id,
                page_ids=candidate.source_unit_ids,
                changed_by="Python deterministic candidate gates",
                pipeline_stage="candidate_source_and_deduplication_gates",
                change_type="VALIDATED",
                state_after={
                    "candidate_type": candidate_type.value,
                    "candidate": candidate.model_dump(mode="json"),
                    "deterministic_source_gate": "PASSED",
                    "lifecycle_status": "READY_FOR_ROADMAP_MATCHING",
                },
                reason="Verbatim evidence, locator, page ownership, and same-source deduplication gates passed.",
                supporting_evidence={
                    "evidence_quote": candidate.evidence_quote,
                    "locator": candidate.page_or_section,
                },
            )

        record.actions_found = len(actions) + model_action_rejections
        record.targets_found = len(targets) + model_target_rejections
        record.candidate_search_complete = True
        review.action_candidates_found = record.actions_found
        review.target_candidates_found = record.targets_found
        self._transition_source(
            record,
            DocumentState.EXTRACTION_COMPLETE,
            "Agents 1 and 2 independently processed every authoritative PDF page.",
        )
        review.current_review_state = record.current_review_state
        return DocumentExtractionResult(
            runtime=runtime,
            actions=clean_actions,
            targets=clean_targets,
            extraction_decisions=extraction_decisions,
            chunk_audit=action_audit + target_audit,
            action_origin_pages=action_origin_pages,
            target_origin_pages=target_origin_pages,
            next_action_sequence=len(actions) + 1,
            next_target_sequence=len(targets) + 1,
        )

    def _terminology_support(self, extraction: DocumentExtractionResult) -> dict[str, dict]:
        support: dict[str, dict] = {}
        for candidate in [*extraction.actions, *extraction.targets]:
            if not candidate.terminology_check_required:
                continue
            resolved = self.terminology.resolve(
                source_term=candidate.source_term,
                page_ids=candidate.document_context_page_ids,
                unit_lookup=extraction.runtime.unit_lookup,
            )
            support[candidate.candidate_id] = resolved
            controlled_records = resolved.get("controlled_records", [])
            terminology_sources = ["same-document context"] + sorted(
                {
                    str(item.get("snapshot_file") or item.get("source") or "versioned cache")
                    for item in controlled_records
                }
            )
            self._audit().log_terminology_call(
                source_id=extraction.runtime.record.source_id,
                candidate_id=candidate.candidate_id,
                source_term=candidate.source_term,
                source_language=candidate.source_language,
                context_page_ids=candidate.document_context_page_ids,
                terminology_sources=terminology_sources,
                document_context_results=resolved.get("same_document_occurrences", []),
                concepts_returned=controlled_records,
                selected_interpretation=(
                    candidate.terminology_reference or candidate.terminology_note
                ),
                semantic_relationship=(
                    candidate.semantic_relation.value
                    if candidate.semantic_relation is not None
                    else "AMBIGUOUS"
                ),
                authority_note=resolved.get("authority_note", ""),
            )
        return support

    def _roadmap_source_context(self, extraction: DocumentExtractionResult) -> dict:
        """Staged workflows may supply verified, candidate-specific source context."""
        return {}

    def _source_context_payload(self, evidence):
        return {"source_table_commitment": evidence} if evidence else {}

    def _deduplicate_candidates(self, runtime, actions, targets):
        return remove_exact_same_source_duplicates(actions, targets)

    def _validate_policy_mappings(self, runtime, payload):
        if not payload:
            return []
        source_id = runtime.record.source_id
        validator = self._new_agent(ResultValidationAgent,
            api_key=self.api_key,
            prompt_name="mapping_validation",
            model=self.models.agent_5_model,
            reasoning_effort=self.models.agent_5_reasoning,
            audit_logger=self._audit(),
        )
        decisions = validator.validate_mappings(
            source_id=source_id, candidates=payload, unit_lookup=runtime.unit_lookup)
        decisions = self._revalidate_agent5_shortlists(
            validator=validator, source_id=source_id, mapping_payload=payload,
            mapping_validations=decisions, unit_lookup=runtime.unit_lookup)
        return self._arbitrate_agent5_conflicts(
            validator=validator, source_id=source_id, mapping_payload=payload,
            mapping_validations=decisions, unit_lookup=runtime.unit_lookup)

    def _map_document(self, extraction: DocumentExtractionResult) -> DocumentMappingResult:
        record = extraction.runtime.record
        review = extraction.runtime.review
        if record.current_review_state not in {
            DocumentState.EXTRACTION_COMPLETE,
            DocumentState.MATCHING_COMPLETE,
            DocumentState.OMISSION_AUDIT_PENDING,
            DocumentState.ZERO_ROW_CHALLENGE_PENDING,
        }:
            raise DocumentProcessingFailure(
                f"Cannot start matching from {record.current_review_state.value}."
            )

        terminology_support = self._terminology_support(extraction)
        action_agent = self._new_agent(PolicyActionMatchingAgent,
            api_key=self.api_key,
            model=self.models.agent_3_model,
            reasoning_effort=self.models.agent_3_reasoning,
            audit_logger=self._audit(),
        )
        target_agent = self._new_agent(PolicyTargetMatchingAgent,
            api_key=self.api_key,
            model=self.models.agent_4_model,
            reasoning_effort=self.models.agent_4_reasoning,
            audit_logger=self._audit(),
        )
        source_context = self._roadmap_source_context(extraction)
        roadmap_inputs = {}
        for candidate in [*extraction.actions, *extraction.targets]:
            evidence = source_context.get(candidate.candidate_id)
            if evidence:
                query = " ".join([evidence["activity"], evidence.get("indicator", "")])
                if getattr(self, "_recall_balance", False):
                    # Recall balance v4: the page text can carry OCR splits ("l ivestock");
                    # the candidate's own wording keeps the sector words for routing.
                    query = " ".join([getattr(candidate, "policy_action", None)
                                      or getattr(candidate, "target_description", ""), query])
                roadmap_inputs[candidate.candidate_id] = {
                    **self._source_context_payload(evidence),
                    "roadmap_options": retrieve_roadmap_options(
                        candidate_text=query, candidate_domain=candidate.domain.value,
                        preferred_action_numbers=evidence.get("comparison_action_numbers", ())),
                }
        if roadmap_inputs:
            action_agent.workflow_roadmap_inputs = roadmap_inputs
            target_agent.workflow_roadmap_inputs = roadmap_inputs
        with ThreadPoolExecutor(max_workers=2) as executor:
            action_future = (
                executor.submit(
                    action_agent.run,
                    source_id=record.source_id,
                    candidates=extraction.actions,
                    terminology_support=terminology_support,
                )
                if extraction.actions
                else None
            )
            target_future = (
                executor.submit(
                    target_agent.run,
                    source_id=record.source_id,
                    candidates=extraction.targets,
                    terminology_support=terminology_support,
                )
                if extraction.targets
                else None
            )
            action_matches = action_future.result() if action_future else []
            target_matches = target_future.result() if target_future else []

        action_ids = [item.candidate_id for item in extraction.actions]
        target_ids = [item.candidate_id for item in extraction.targets]
        if [item.candidate_id for item in action_matches] != action_ids:
            raise DocumentProcessingFailure(
                "Agent 3 did not return exactly one ordered decision per Action candidate."
            )
        if [item.candidate_id for item in target_matches] != target_ids:
            raise DocumentProcessingFailure(
                "Agent 4 did not return exactly one ordered decision per Target candidate."
            )
        if record.current_review_state != DocumentState.MATCHING_COMPLETE:
            self._transition_source(
                record,
                DocumentState.MATCHING_COMPLETE,
                "Agents 3 and 4 adjudicated all current candidates.",
            )

        action_match_map = {item.candidate_id: item for item in action_matches}
        target_match_map = {item.candidate_id: item for item in target_matches}
        action_roadmap_options: dict[str, list[dict]] = {}
        target_roadmap_options: dict[str, list[dict]] = {}
        shortlist_controls: dict[str, dict] = {}
        unresolved_reviews: dict[str, MappingValidationDecision] = {}
        catalog = roadmap_by_number()

        def resolve_match_shortlist(
            *,
            candidate: PolicyActionCandidate | PolicyTargetCandidate,
            decision: ActionMatchDecision | TargetMatchDecision,
            roadmap_options: list[dict],
            agent: PolicyActionMatchingAgent | PolicyTargetMatchingAgent,
            agent_number: int,
        ) -> tuple[ActionMatchDecision | TargetMatchDecision, list[dict]]:
            original_options = list(roadmap_options)
            supplied = {
                str(option["roadmap_action_number"]) for option in original_options
            }
            proposed_linkages = list(dict.fromkeys(_match_linkages(decision)))
            outside = [number for number in proposed_linkages if number not in supplied]
            evaluated = {
                item.roadmap_action_number for item in decision.evaluated_options
            }
            control = {
                "original_python_shortlist": original_options,
                "agents_3_4_supplied_roadmap_options": original_options,
                "outside_shortlist_actions_proposed": outside,
                "shortlist_expansion_attempts": 0,
                "criteria_evaluated_numbers": sorted(
                    evaluated.union(proposed_linkages)
                ),
                "human_review_required": False,
                "final_candidate_disposition": "MATCH_DECISION_ACCEPTED",
            }
            shortlist_controls[candidate.candidate_id] = control
            if getattr(decision, "match_review_unresolved", False):
                control.update(human_review_required=True, final_candidate_disposition="HUMAN_REVIEW_REQUIRED")
                unresolved_reviews[candidate.candidate_id] = MappingValidationDecision(
                    candidate_id=candidate.candidate_id,
                    candidate_type=CandidateType.ACTION if agent_number == 3 else CandidateType.TARGET,
                    decision=ReviewDecision.REJECT, validated_outcome=MatchOutcome.EXCLUDE,
                    error_codes=[ErrorCode.HUMAN_REVIEW_REQUIRED], explanation=decision.explanation,
                )
                return decision, original_options
            if not outside:
                return decision, original_options

            invalid = [number for number in outside if number not in catalog]
            if invalid:
                reason = (
                    f"Agent {agent_number} proposed noncanonical Roadmap Action "
                    "number(s): "
                    + ", ".join(invalid)
                    + "."
                )
                controlled = _human_review_match_decision(
                    decision,
                    original_options,
                    reason=reason,
                )
                control.update(
                    {
                        "canonical": False,
                        "invalid_roadmap_action_numbers": invalid,
                        "criteria_evaluated_numbers": sorted(evaluated),
                        "human_review_required": True,
                        "final_candidate_disposition": "HUMAN_REVIEW_REQUIRED",
                    }
                )
                self._audit().log_event(
                    pipeline_stage=f"agent_{agent_number}_shortlist_control",
                    event_type="INVALID_ROADMAP_ACTION_REJECTED",
                    component=f"Python Agent {agent_number} shortlist controller",
                    agent_number=agent_number,
                    agent_name=(
                        "action_matching" if agent_number == 3 else "target_matching"
                    ),
                    source_id=record.source_id,
                    page_ids=candidate.source_unit_ids,
                    candidate_ids=[candidate.candidate_id],
                    summary=(
                        "A noncanonical outside-shortlist Roadmap Action was "
                        "rejected without stopping the document."
                    ),
                    payload={
                        "candidate_id": candidate.candidate_id,
                        "original_python_shortlist": original_options,
                        "outside_shortlist_action_proposed": outside,
                        "canonical": False,
                        "complete_criteria_added": [],
                        "rerun_attempt_number": None,
                        "rerun_result": None,
                        "original_agent_decision": decision.model_dump(mode="json"),
                        "final_candidate_disposition": "HUMAN_REVIEW_REQUIRED",
                        "controlled_agent_decision": controlled.model_dump(mode="json"),
                    },
                )
                return controlled, original_options

            added_criteria = [catalog[number] for number in outside]
            expanded_options = original_options + added_criteria
            control.update(
                {
                    "canonical": True,
                    "shortlist_expansion_attempts": 1,
                    "complete_criteria_added": added_criteria,
                    "agents_3_4_supplied_roadmap_options": expanded_options,
                }
            )
            rerun = None
            rerun_error = None
            try:
                rerun = agent.rematch_with_expanded_options(
                    source_id=record.source_id,
                    candidate=candidate,
                    original_roadmap_options=original_options,
                    expanded_roadmap_options=expanded_options,
                    required_evaluation_numbers=outside,
                    terminology_support=terminology_support.get(
                        candidate.candidate_id
                    ),
                )
            except Exception as exc:
                rerun_error = {
                    "error_type": type(exc).__name__,
                    "error_message": str(exc),
                }

            rerun_evaluated = {
                item.roadmap_action_number for item in rerun.evaluated_options
            } if rerun is not None else set()
            expanded_numbers = {
                str(option["roadmap_action_number"]) for option in expanded_options
            }
            rerun_linkages = _match_linkages(rerun) if rerun is not None else []
            confirms_position = (
                rerun is not None
                and rerun_linkages == proposed_linkages
                and set(outside).issubset(rerun_evaluated)
                and set(rerun_linkages).issubset(expanded_numbers)
                and all(number in catalog for number in rerun_linkages)
            )
            if confirms_position:
                controlled = rerun
                control.update(
                    {
                        "criteria_evaluated_numbers": sorted(
                            rerun_evaluated.union(rerun_linkages)
                        ),
                        "final_candidate_disposition": (
                            "CANONICAL_ALTERNATIVE_CONFIRMED"
                        ),
                    }
                )
            else:
                second_outside = [
                    number
                    for number in rerun_linkages
                    if number not in expanded_numbers
                ]
                reason = (
                    "The single controlled shortlist rerun did not confirm the "
                    "original outside-shortlist position"
                )
                if second_outside:
                    reason += (
                        " and proposed another unsupplied Action: "
                        + ", ".join(second_outside)
                    )
                if rerun_error:
                    reason += "; rerun error: " + rerun_error["error_message"]
                reason += "."
                controlled = _human_review_match_decision(
                    rerun or decision,
                    expanded_options,
                    reason=reason,
                )
                control.update(
                    {
                        "criteria_evaluated_numbers": sorted(rerun_evaluated),
                        "second_outside_shortlist_actions": second_outside,
                        "human_review_required": True,
                        "final_candidate_disposition": "HUMAN_REVIEW_REQUIRED",
                    }
                )

            self._audit().log_event(
                pipeline_stage=f"agent_{agent_number}_shortlist_revalidation",
                event_type="ROADMAP_SHORTLIST_EXPANDED",
                component=f"Python Agent {agent_number} shortlist controller",
                agent_number=agent_number,
                agent_name=(
                    "action_matching" if agent_number == 3 else "target_matching"
                ),
                source_id=record.source_id,
                page_ids=candidate.source_unit_ids,
                candidate_ids=[candidate.candidate_id],
                summary=(
                    "A canonical outside-shortlist Action received complete "
                    "criteria and one controlled matching rerun."
                ),
                payload={
                    "candidate_id": candidate.candidate_id,
                    "original_python_shortlist": original_options,
                    "outside_shortlist_action_proposed": outside,
                    "canonical": True,
                    "complete_criteria_added": added_criteria,
                    "rerun_attempt_number": 2,
                    "rerun_result": (
                        rerun.model_dump(mode="json") if rerun is not None else None
                    ),
                    "rerun_error": rerun_error,
                    "original_agent_decision": decision.model_dump(mode="json"),
                    "final_candidate_disposition": control[
                        "final_candidate_disposition"
                    ],
                    "controlled_agent_decision": controlled.model_dump(mode="json"),
                },
            )
            return controlled, expanded_options

        for candidate in extraction.actions:
            options = roadmap_inputs.get(candidate.candidate_id, {}).get("roadmap_options") or retrieve_roadmap_options(
                candidate_text=" ".join(
                    [
                        candidate.policy_action,
                        candidate.evidence_quote,
                        candidate.extraction_explanation,
                    ]
                ),
                candidate_domain=candidate.domain.value,
            )
            controlled, supplied_options = resolve_match_shortlist(
                candidate=candidate,
                decision=action_match_map[candidate.candidate_id],
                roadmap_options=options,
                agent=action_agent,
                agent_number=3,
            )
            action_match_map[candidate.candidate_id] = controlled
            action_roadmap_options[candidate.candidate_id] = supplied_options
        for candidate in extraction.targets:
            options = roadmap_inputs.get(candidate.candidate_id, {}).get("roadmap_options") or retrieve_roadmap_options(
                candidate_text=" ".join(
                    [
                        candidate.target_description,
                        candidate.target,
                        candidate.evidence_quote,
                        candidate.extraction_explanation,
                    ]
                ),
                candidate_domain=candidate.domain.value,
            )
            controlled, supplied_options = resolve_match_shortlist(
                candidate=candidate,
                decision=target_match_map[candidate.candidate_id],
                roadmap_options=options,
                agent=target_agent,
                agent_number=4,
            )
            target_match_map[candidate.candidate_id] = controlled
            target_roadmap_options[candidate.candidate_id] = supplied_options

        action_matches = [action_match_map[item] for item in action_ids]
        target_matches = [target_match_map[item] for item in target_ids]
        mapping_payload: list[dict] = []
        for candidate in extraction.actions:
            mapping_payload.append(
                {
                    "candidate_type": CandidateType.ACTION.value,
                    **candidate.model_dump(mode="json"),
                    "initial_match_decision": action_match_map[
                        candidate.candidate_id
                    ].model_dump(mode="json"),
                    "roadmap_options": action_roadmap_options[candidate.candidate_id],
                    **self._source_context_payload(source_context.get(candidate.candidate_id)),
                    "roadmap_shortlist_control": shortlist_controls[
                        candidate.candidate_id
                    ],
                    "terminology_support": terminology_support.get(candidate.candidate_id),
                }
            )
        for candidate in extraction.targets:
            mapping_payload.append(
                {
                    "candidate_type": CandidateType.TARGET.value,
                    **candidate.model_dump(mode="json"),
                    "initial_match_decision": target_match_map[
                        candidate.candidate_id
                    ].model_dump(mode="json"),
                    "roadmap_options": target_roadmap_options[candidate.candidate_id],
                    **self._source_context_payload(source_context.get(candidate.candidate_id)),
                    "roadmap_shortlist_control": shortlist_controls[
                        candidate.candidate_id
                    ],
                    "terminology_support": terminology_support.get(candidate.candidate_id),
                }
            )

        for item in mapping_payload:
            candidate_id = item["candidate_id"]
            candidate_type = CandidateType(item["candidate_type"])
            initial_decision = item["initial_match_decision"]
            self._audit().log_candidate_transition(
                candidate_id=candidate_id,
                candidate_type=candidate_type.value,
                source_id=record.source_id,
                page_ids=item.get("source_unit_ids", []),
                changed_by=(
                    "Agent 3" if candidate_type == CandidateType.ACTION else "Agent 4"
                ),
                pipeline_stage=(
                    "agent_3_action_matching"
                    if candidate_type == CandidateType.ACTION
                    else "agent_4_target_matching"
                ),
                change_type="MATCHED",
                state_after={
                    "candidate_type": candidate_type.value,
                    "candidate": {
                        key: value
                        for key, value in item.items()
                        if key not in {"candidate_type", "initial_match_decision", "roadmap_options",
                                       "source_table_commitment", "source_clause_context", "terminology_support"}
                    },
                    "matching_decision": initial_decision,
                    "roadmap_options_supplied": item["roadmap_options"],
                    "terminology_support": item.get("terminology_support"),
                    "lifecycle_status": "ROADMAP_MATCHED_PENDING_AGENT5_VALIDATION",
                },
                reason=str(initial_decision.get("explanation", "Roadmap matching completed.")),
                supporting_evidence={
                    "roadmap_options": item["roadmap_options"],
                    "evidence_quote": item.get("evidence_quote", ""),
                    "locator": item.get("page_or_section", ""),
                    **{key: item[key] for key in ("source_table_commitment", "source_clause_context") if key in item},
                },
            )

        reviewable_payload = [item for item in mapping_payload if item["candidate_id"] not in unresolved_reviews]
        mapping_validations = self._validate_policy_mappings(extraction.runtime, reviewable_payload)
        if unresolved_reviews:
            completed = {item.candidate_id: item for item in mapping_validations}
            completed.update(unresolved_reviews)
            mapping_validations = [completed[item["candidate_id"]] for item in mapping_payload
                                   if item["candidate_id"] in completed]

        expected_types = {
            **{item.candidate_id: CandidateType.ACTION for item in extraction.actions},
            **{item.candidate_id: CandidateType.TARGET for item in extraction.targets},
        }
        validation_map = {item.candidate_id: item for item in mapping_validations}
        for candidate_id, candidate_type in expected_types.items():
            if candidate_id not in validation_map:
                mapping_validations.append(
                    _missing_mapping_decision(candidate_id, candidate_type)
                )
        if [item.candidate_id for item in mapping_validations] != list(expected_types):
            raise DocumentProcessingFailure(
                "Agent 5 did not return exactly one ordered validation per candidate."
            )
        payload_by_id = {item["candidate_id"]: item for item in mapping_payload}
        final_controlled_validations: list[MappingValidationDecision] = []
        for decision in mapping_validations:
            expected_type = expected_types[decision.candidate_id]
            if decision.candidate_type != expected_type:
                raise DocumentProcessingFailure(
                    f"Agent 5 type mismatch for {decision.candidate_id}."
                )
            item = payload_by_id[decision.candidate_id]
            control = item["roadmap_shortlist_control"]
            evaluated = set(control.get("criteria_evaluated_numbers", []))
            linkages = _validation_linkages(decision)
            invalid = [number for number in linkages if number not in catalog]
            missing_criteria = [
                number
                for number in linkages
                if number in catalog
                and not _has_authoritative_criteria(
                    item["roadmap_options"],
                    number,
                    catalog,
                )
            ]
            not_evaluated = [
                number for number in linkages if number not in evaluated
            ]
            if invalid or missing_criteria or not_evaluated:
                reason_parts = []
                if invalid:
                    reason_parts.append(
                        "noncanonical Action(s): " + ", ".join(invalid)
                    )
                if missing_criteria:
                    reason_parts.append(
                        "complete authoritative criteria were not supplied for: "
                        + ", ".join(missing_criteria)
                    )
                if not_evaluated:
                    reason_parts.append(
                        "the deciding agent did not establish evaluation of: "
                        + ", ".join(not_evaluated)
                    )
                controlled = _human_review_mapping_decision(
                    decision,
                    reason="Final Roadmap criteria control failed; "
                    + "; ".join(reason_parts)
                    + ".",
                )
                control.update(
                    {
                        "human_review_required": True,
                        "final_candidate_disposition": "HUMAN_REVIEW_REQUIRED",
                    }
                )
                self._audit().log_event(
                    pipeline_stage="final_roadmap_criteria_control",
                    event_type=(
                        "INVALID_ROADMAP_ACTION_REJECTED"
                        if invalid
                        else "ROADMAP_CRITERIA_CONTROL_FAILED"
                    ),
                    component="Python final Roadmap criteria controller",
                    source_id=record.source_id,
                    page_ids=item.get("source_unit_ids", []),
                    candidate_ids=[decision.candidate_id],
                    summary=(
                        "A final Roadmap linkage failed canonical, supplied-criteria, "
                        "or evaluated-criteria control and was routed to human review."
                    ),
                    payload={
                        "candidate_id": decision.candidate_id,
                        "invalid_roadmap_action_numbers": invalid,
                        "missing_authoritative_criteria": missing_criteria,
                        "not_evaluated_by_deciding_agent": not_evaluated,
                        "roadmap_options_received": item["roadmap_options"],
                        "criteria_evaluated_numbers": sorted(evaluated),
                        "decision_before_control": decision.model_dump(mode="json"),
                        "final_candidate_disposition": "HUMAN_REVIEW_REQUIRED",
                        "decision_after_control": controlled.model_dump(mode="json"),
                    },
                )
                decision = controlled
            final_controlled_validations.append(decision)
        mapping_validations = final_controlled_validations

        for decision in mapping_validations:
            item = payload_by_id[decision.candidate_id]
            accepted = (
                decision.decision != ReviewDecision.REJECT
                and decision.validated_outcome != MatchOutcome.EXCLUDE
            )
            source_status_gate = ErrorCode.OPERATIVE_STATUS_UNVERIFIED in decision.error_codes
            self._audit().log_candidate_transition(
                candidate_id=decision.candidate_id,
                candidate_type=decision.candidate_type.value,
                source_id=record.source_id,
                page_ids=item.get("source_unit_ids", []),
                changed_by="Python operative-source gate" if source_status_gate else "Agent 5",
                pipeline_stage="mapping" if source_status_gate else "agent_5_mapping_validation",
                change_type="VALIDATED" if accepted else "REJECTED",
                state_after={
                    "candidate_type": decision.candidate_type.value,
                    "candidate": {
                        key: value
                        for key, value in item.items()
                        if key not in {"candidate_type", "initial_match_decision", "roadmap_options", "terminology_support"}
                    },
                    "matching_decision": item["initial_match_decision"],
                    ("source_status_validation" if source_status_gate else "agent_5_validation"):
                        decision.model_dump(mode="json"),
                    "lifecycle_status": (
                        "ACCEPTED_PENDING_RECONCILIATION"
                        if accepted
                        else "REJECTED_BY_SOURCE_STATUS" if source_status_gate else "REJECTED_BY_AGENT5"
                    ),
                },
                reason=decision.explanation,
                supporting_evidence={
                    "failed_gates": decision.failed_gates,
                    "error_codes": [code.value for code in decision.error_codes],
                    "evidence_quote": item.get("evidence_quote", ""),
                    "locator": item.get("page_or_section", ""),
                },
            )

        source_status_only = bool(reviewable_payload) and all(
            ErrorCode.OPERATIVE_STATUS_UNVERIFIED in validation_map[item["candidate_id"]].error_codes
            for item in reviewable_payload
        )
        if not source_status_only:
            self._audit().log_agent5_audit(
                source_id=record.source_id,
                document_name=record.exact_uploaded_filename,
                operating_mode="VALIDATION",
                pass_number=None,
                challenge_complete=not unresolved_reviews,
                potential_missed_candidate_ids=[],
                rerouted_candidate_ids=[],
                rejected_candidates=[
                    item.model_dump(mode="json") for item in mapping_validations
                    if item.decision == ReviewDecision.REJECT or item.validated_outcome == MatchOutcome.EXCLUDE
                ],
                details={
                    "candidate_ids": [item.candidate_id for item in mapping_validations],
                    "validation_results": [item.model_dump(mode="json") for item in mapping_validations],
                },
            )

        self._transition_source(
            record,
            DocumentState.VALIDATION_COMPLETE,
            "Python applied the operative-source gate." if source_status_only
            else "Agent 5 completed adversarial precision validation.",
        )
        record.candidate_adjudication_complete = not unresolved_reviews
        if unresolved_reviews:
            record.failure_reason = "Incomplete Roadmap reviews: " + ", ".join(unresolved_reviews)
        review.current_review_state = record.current_review_state
        action_rows, target_rows = finalize_rows(
            country=record.country,
            actions=extraction.actions,
            targets=extraction.targets,
            action_matches=action_matches,
            target_matches=target_matches,
            mapping_validations=mapping_validations,
        )
        return DocumentMappingResult(
            extraction=extraction,
            action_matches=action_matches,
            target_matches=target_matches,
            mapping_validations=mapping_validations,
            action_rows=action_rows,
            target_rows=target_rows,
        )

    @staticmethod
    def _ledger_summary(mapping: DocumentMappingResult) -> list[dict]:
        action_matches = {
            item.candidate_id: item for item in mapping.action_matches
        }
        target_matches = {
            item.candidate_id: item for item in mapping.target_matches
        }
        validations = {
            item.candidate_id: item for item in mapping.mapping_validations
        }
        summary: list[dict] = []
        for item in mapping.extraction.actions:
            summary.append(
                {
                    "candidate_id": item.candidate_id,
                    "candidate_type": CandidateType.ACTION.value,
                    "page_ids": item.source_unit_ids,
                    "atomic_measure": item.atomic_measure,
                    "wording": item.policy_action,
                    "match": (
                        action_matches[item.candidate_id].model_dump(mode="json")
                        if item.candidate_id in action_matches
                        else None
                    ),
                    "validation": (
                        validations[item.candidate_id].model_dump(mode="json")
                        if item.candidate_id in validations
                        else None
                    ),
                }
            )
        for item in mapping.extraction.targets:
            summary.append(
                {
                    "candidate_id": item.candidate_id,
                    "candidate_type": CandidateType.TARGET.value,
                    "page_ids": item.source_unit_ids,
                    "atomic_measure": item.atomic_measure,
                    "wording": f"{item.target_description}: {item.target}",
                    "match": (
                        target_matches[item.candidate_id].model_dump(mode="json")
                        if item.candidate_id in target_matches
                        else None
                    ),
                    "validation": (
                        validations[item.candidate_id].model_dump(mode="json")
                        if item.candidate_id in validations
                        else None
                    ),
                }
            )
        return summary

    def _prepare_missed_targets(self, extraction, targets, origins):
        """Allow the staged workflow to prepare source-verified recovered targets."""

    def _route_missed_candidates(
        self,
        *,
        extraction: DocumentExtractionResult,
        outputs: list[tuple[DocumentChunk, OmissionAuditOutput | ZeroRowChallengeOutput]],
        mode_label: str,
    ) -> tuple[int, int, list[str]]:
        runtime = extraction.runtime
        review = runtime.review
        action_drafts: list[tuple[str, ExtractedPolicyActionDraft]] = []
        target_drafts: list[tuple[str, ExtractedPolicyTargetDraft]] = []
        action_origin: dict[str, set[str]] = {}
        target_origin: dict[str, set[str]] = {}
        for chunk, output in outputs:
            action_origin[chunk.chunk_id] = set(chunk.primary_unit_ids)
            target_origin[chunk.chunk_id] = set(chunk.primary_unit_ids)
            action_drafts.extend((chunk.chunk_id, item) for item in output.missed_actions)
            target_drafts.extend((chunk.chunk_id, item) for item in output.missed_targets)
            review.rejection_records.extend(output.rejected_candidates)

        recovered_actions = []
        for chunk_id, draft in action_drafts:
            recovered_actions.append(
                _draft_to_action_candidate(
                    draft,
                    record=runtime.record,
                    chunk_id=chunk_id,
                    sequence=extraction.next_action_sequence,
                )
            )
            extraction.next_action_sequence += 1
        recovered_targets = []
        for chunk_id, draft in target_drafts:
            recovered_targets.append(
                _draft_to_target_candidate(
                    draft,
                    record=runtime.record,
                    chunk_id=chunk_id,
                    sequence=extraction.next_target_sequence,
                )
            )
            extraction.next_target_sequence += 1
        self._prepare_missed_targets(extraction, recovered_targets, target_origin)

        for candidate, candidate_type in (
            *[(item, CandidateType.ACTION) for item in recovered_actions],
            *[(item, CandidateType.TARGET) for item in recovered_targets],
        ):
            self._audit().log_candidate_transition(
                candidate_id=candidate.candidate_id,
                candidate_type=candidate_type.value,
                source_id=runtime.record.source_id,
                page_ids=candidate.source_unit_ids,
                changed_by="Agent 5 / Python missed-candidate router",
                pipeline_stage=mode_label.casefold().replace(" ", "_"),
                change_type="CREATED",
                state_before=None,
                state_after={
                    "candidate_type": candidate_type.value,
                    "candidate": candidate.model_dump(mode="json"),
                    "lifecycle_status": "RECOVERED_BY_AGENT5_PENDING_NORMAL_PIPELINE",
                },
                reason=f"{mode_label} identified a potential missed candidate for normal rerouting.",
                supporting_evidence={
                    "evidence_quote": candidate.evidence_quote,
                    "locator": candidate.page_or_section,
                    "page_ids": candidate.source_unit_ids,
                },
            )

        candidate_by_id = {
            **{item.candidate_id: item for item in recovered_actions},
            **{item.candidate_id: item for item in recovered_targets},
        }
        clean_actions, clean_targets, source_decisions = self._source_gate_candidates(
            runtime=runtime,
            actions=recovered_actions,
            targets=recovered_targets,
            action_origin_pages=action_origin,
            target_origin_pages=target_origin,
            explanation_prefix=mode_label,
        )
        merged_actions, merged_targets, duplicate_decisions = (
            self._deduplicate_candidates(
                runtime,
                extraction.actions + clean_actions,
                extraction.targets + clean_targets,
            )
        )
        decisions = source_decisions + duplicate_decisions
        extraction.extraction_decisions.extend(decisions)
        for decision in decisions:
            candidate = candidate_by_id.get(decision.candidate_id)
            if candidate is None:
                candidate = next(
                    (
                        item
                        for item in [*extraction.actions, *extraction.targets]
                        if item.candidate_id == decision.candidate_id
                    ),
                    None,
                )
            review.rejection_records.append(
                _rejection_record_from_decision(decision, candidate)
            )
            self._audit().log_candidate_transition(
                candidate_id=decision.candidate_id,
                candidate_type=decision.candidate_type.value,
                source_id=runtime.record.source_id,
                page_ids=candidate.source_unit_ids if candidate else [],
                parent_candidate_id=decision.duplicate_of_candidate_id or "",
                changed_by="Python missed-candidate source/deduplication gates",
                pipeline_stage=mode_label.casefold().replace(" ", "_"),
                change_type=(
                    "DEDUPLICATED"
                    if ErrorCode.DUPLICATE_SAME_SOURCE in decision.error_codes
                    else "REJECTED"
                ),
                state_after={
                    "candidate": candidate.model_dump(mode="json") if candidate else None,
                    "decision": decision.model_dump(mode="json"),
                    "lifecycle_status": "REJECTED_DURING_RECOVERY_ROUTING",
                },
                reason=decision.explanation,
                supporting_evidence={"error_codes": [code.value for code in decision.error_codes]},
            )

        previous_action_ids = {item.candidate_id for item in extraction.actions}
        previous_target_ids = {item.candidate_id for item in extraction.targets}
        extraction.actions = merged_actions
        extraction.targets = merged_targets
        extraction.action_origin_pages.update(action_origin)
        extraction.target_origin_pages.update(target_origin)
        new_actions = sum(
            item.candidate_id not in previous_action_ids for item in merged_actions
        )
        new_targets = sum(
            item.candidate_id not in previous_target_ids for item in merged_targets
        )
        new_candidate_ids = [
            item.candidate_id
            for item in [*merged_actions, *merged_targets]
            if item.candidate_id not in previous_action_ids
            and item.candidate_id not in previous_target_ids
        ]
        for item in [*merged_actions, *merged_targets]:
            if item.candidate_id not in new_candidate_ids:
                continue
            candidate_type = (
                CandidateType.ACTION
                if isinstance(item, PolicyActionCandidate)
                else CandidateType.TARGET
            )
            self._audit().log_candidate_transition(
                candidate_id=item.candidate_id,
                candidate_type=candidate_type.value,
                source_id=runtime.record.source_id,
                page_ids=item.source_unit_ids,
                changed_by="Python missed-candidate router",
                pipeline_stage=mode_label.casefold().replace(" ", "_"),
                change_type="ROUTED",
                state_after={
                    "candidate_type": candidate_type.value,
                    "candidate": item.model_dump(mode="json"),
                    "lifecycle_status": "ROUTED_TO_AGENTS_3_4_5",
                },
                reason="Recovered candidate passed the same source and deduplication gates and re-entered the normal pipeline.",
            )
        runtime.record.actions_found += len(action_drafts)
        runtime.record.targets_found += len(target_drafts)
        review.action_candidates_found = runtime.record.actions_found
        review.target_candidates_found = runtime.record.targets_found
        self._update_metadata_from_candidates(runtime, extraction.actions, extraction.targets)
        return new_actions, new_targets, new_candidate_ids

    def _run_omission_page_batches(self, *, runtime, validator, pass_number, ledger, coverage_evidence):
        """Default serial execution; controlled workflows may schedule batches."""
        return _run_chunk_stage_with_split(
            initial_chunks=runtime.chunks,
            stage=f"agent_5_omission_audit_pass_{pass_number}",
            runner=lambda chunk: validator.omission_audit(
                chunk=chunk,
                country=runtime.record.country,
                source_filename=runtime.record.exact_uploaded_filename,
                ledger_summary=ledger,
                pass_number=pass_number,
                coverage_evidence=coverage_evidence,
            ),
            audit_logger=self._audit(),
        )

    def _run_omission_audit_pass(
        self,
        mapping: DocumentMappingResult,
        *,
        pass_number: int,
    ) -> tuple[DocumentMappingResult, OmissionAuditRecord, list[ChunkAuditRecord], bool]:
        extraction = mapping.extraction
        runtime = extraction.runtime
        record = runtime.record
        review = runtime.review
        self._transition_source(
            record,
            DocumentState.OMISSION_AUDIT_PENDING,
            f"Agent 5 mandatory omission audit pass {pass_number} started.",
        )
        review.current_review_state = record.current_review_state
        validator = self._new_agent(ResultValidationAgent,
            api_key=self.api_key,
            prompt_name="omission_audit",
            model=self.models.agent_5_model,
            reasoning_effort=self.models.agent_5_reasoning,
            audit_logger=self._audit(),
        )
        ledger = self._ledger_summary(mapping)
        coverage_evidence = _document_coverage_evidence(record)
        if not all(
            coverage_evidence[agent]["hard_gate_passed"]
            for agent in (
                "agent_1_action_extraction",
                "agent_2_target_extraction",
            )
        ):
            raise DocumentProcessingFailure(
                "Agent 5 omission audit cannot start until the deterministic "
                "Agent 1 and Agent 2 page-coverage gates have passed."
            )
        outputs, chunk_audit = self._run_omission_page_batches(runtime=runtime, validator=validator,
            pass_number=pass_number, ledger=ledger, coverage_evidence=coverage_evidence)
        if any(not output.challenge_complete for _, output in outputs):
            raise DocumentProcessingFailure("Agent 5 returned an incomplete omission audit.")
        new_actions, new_targets, rerouted_candidate_ids = self._route_missed_candidates(
            extraction=extraction,
            outputs=outputs,
            mode_label="Omission-audit recovery",
        )
        summary = " ".join(
            output.audit_explanation.strip()
            for _, output in outputs
            if output.audit_explanation.strip()
        )
        record.omission_audit_passes = pass_number
        audit_record = OmissionAuditRecord(
            source_id=record.source_id,
            pass_number=pass_number,
            processed_page_ids=[
                page_id for chunk, _ in outputs for page_id in chunk.primary_unit_ids
            ],
            challenge_complete=True,
            new_actions_found=new_actions,
            new_targets_found=new_targets,
            audit_explanation=summary or "Every authoritative PDF page was challenged.",
        )
        full_page_pass = audit_record.processed_page_ids == record.expected_page_ids
        self._audit().log_agent5_audit(
            source_id=record.source_id,
            document_name=record.exact_uploaded_filename,
            operating_mode="OMISSION_AUDIT",
            pass_number=pass_number,
            challenge_complete=True,
            potential_missed_candidate_ids=rerouted_candidate_ids,
            rerouted_candidate_ids=rerouted_candidate_ids,
            rejected_candidates=[
                rejection.model_dump(mode="json")
                for _, output in outputs
                for rejection in output.rejected_candidates
            ],
            resulting_disposition=(
                "REROUTED_TO_NORMAL_PIPELINE"
                if rerouted_candidate_ids
                else ("OMISSION_CLOSED" if full_page_pass else "FOCUSED_FOLLOW_UP_COMPLETE")
            ),
            details={
                "processed_page_ids": audit_record.processed_page_ids,
                "new_actions_found": new_actions,
                "new_targets_found": new_targets,
                "audit_explanation": audit_record.audit_explanation,
            },
        )
        if new_actions or new_targets:
            remapped = self._map_document(extraction)
            return remapped, audit_record, chunk_audit, False
        record.omission_audit_complete = full_page_pass
        review.omission_audit_summary = audit_record.audit_explanation
        return mapping, audit_record, chunk_audit, True

    def _complete_omission_audit(
        self,
        mapping: DocumentMappingResult,
    ) -> tuple[DocumentMappingResult, list[OmissionAuditRecord], list[ChunkAuditRecord]]:
        audits: list[OmissionAuditRecord] = []
        chunk_audit: list[ChunkAuditRecord] = []
        for pass_number in range(1, OMISSION_AUDIT_MAX_PASSES + 1):
            mapping, record, stage_audit, complete = self._run_omission_audit_pass(
                mapping,
                pass_number=pass_number,
            )
            audits.append(record)
            chunk_audit.extend(stage_audit)
            if complete:
                return mapping, audits, chunk_audit
        raise DocumentProcessingFailure(
            "Agent 5 omission audit reached the configured pass limit while still "
            "finding new plausible candidates; candidate-set closure is unproven."
        )

    def _run_zero_row_page_batches(self, *, runtime, validator, pass_number, coverage_evidence):
        """Default serial execution; controlled workflows may schedule batches."""
        return _run_chunk_stage_with_split(
            initial_chunks=runtime.chunks,
            stage=f"agent_5_zero_row_challenge_pass_{pass_number}",
            runner=lambda chunk: validator.zero_row_challenge(
                chunk=chunk,
                country=runtime.record.country,
                source_filename=runtime.record.exact_uploaded_filename,
                coverage_evidence=coverage_evidence,
            ),
            audit_logger=self._audit(),
        )

    def _run_zero_row_pass(
        self,
        mapping: DocumentMappingResult,
        *,
        pass_number: int,
    ) -> tuple[DocumentMappingResult, list[ChunkAuditRecord], bool]:
        extraction = mapping.extraction
        runtime = extraction.runtime
        record = runtime.record
        review = runtime.review
        if record.current_review_state == DocumentState.VALIDATION_COMPLETE:
            self._transition_source(
                record,
                DocumentState.OMISSION_AUDIT_PENDING,
                "Returned to document-level closure after zero-row recovery adjudication.",
            )
        self._transition_source(
            record,
            DocumentState.ZERO_ROW_CHALLENGE_PENDING,
            f"Enhanced zero-row challenge pass {pass_number} started.",
        )
        review.current_review_state = record.current_review_state
        validator = self._new_agent(ResultValidationAgent,
            api_key=self.api_key,
            prompt_name="zero_row_challenge",
            model=self.models.agent_5_model,
            reasoning_effort=self.models.agent_5_reasoning,
            audit_logger=self._audit(),
        )
        coverage_evidence = _document_coverage_evidence(record)
        if not all(
            coverage_evidence[agent]["hard_gate_passed"]
            for agent in (
                "agent_1_action_extraction",
                "agent_2_target_extraction",
            )
        ):
            raise DocumentProcessingFailure(
                "Agent 5 zero-row challenge cannot start until the deterministic "
                "Agent 1 and Agent 2 page-coverage gates have passed."
            )
        outputs, chunk_audit = self._run_zero_row_page_batches(runtime=runtime, validator=validator,
            pass_number=pass_number, coverage_evidence=coverage_evidence)
        if any(not output.challenge_complete for _, output in outputs):
            raise DocumentProcessingFailure("Agent 5 returned an incomplete zero-row challenge.")
        new_actions, new_targets, rerouted_candidate_ids = self._route_missed_candidates(
            extraction=extraction,
            outputs=outputs,
            mode_label="Zero-row recovery",
        )
        summary = " ".join(
            output.audit_explanation.strip()
            for _, output in outputs
            if output.audit_explanation.strip()
        )
        review.zero_row_challenge_summary = summary or (
            "Every authoritative PDF page was rechecked and no qualifying row survived."
        )
        self._audit().log_agent5_audit(
            source_id=record.source_id,
            document_name=record.exact_uploaded_filename,
            operating_mode="ZERO_ROW_CHALLENGE",
            pass_number=pass_number,
            challenge_complete=True,
            zero_row_closeable=all(output.zero_row_closeable for _, output in outputs),
            potential_missed_candidate_ids=rerouted_candidate_ids,
            rerouted_candidate_ids=rerouted_candidate_ids,
            rejected_candidates=[
                rejection.model_dump(mode="json")
                for _, output in outputs
                for rejection in output.rejected_candidates
            ],
            resulting_disposition=(
                "REROUTED_TO_NORMAL_PIPELINE"
                if rerouted_candidate_ids
                else "ZERO_ROW_CLOSEABLE"
            ),
            details={
                "processed_page_ids": [
                    page_id for chunk, _ in outputs for page_id in chunk.primary_unit_ids
                ],
                "new_actions_found": new_actions,
                "new_targets_found": new_targets,
                "audit_explanation": review.zero_row_challenge_summary,
            },
        )
        if new_actions or new_targets:
            remapped = self._map_document(extraction)
            if remapped.action_rows or remapped.target_rows:
                record.zero_row_challenge_complete = True
                return remapped, chunk_audit, True
            return remapped, chunk_audit, False
        if not all(output.zero_row_closeable for _, output in outputs):
            raise DocumentProcessingFailure(
                "The enhanced zero-row challenge did not establish a closeable disposition."
            )
        record.zero_row_challenge_complete = True
        return mapping, chunk_audit, True

    def _complete_zero_row_challenge(
        self,
        mapping: DocumentMappingResult,
    ) -> tuple[DocumentMappingResult, list[ChunkAuditRecord]]:
        chunk_audit: list[ChunkAuditRecord] = []
        for pass_number in range(1, 4):
            mapping, stage_audit, complete = self._run_zero_row_pass(
                mapping,
                pass_number=pass_number,
            )
            chunk_audit.extend(stage_audit)
            if complete:
                return mapping, chunk_audit
        raise DocumentProcessingFailure(
            "Enhanced zero-row challenge did not reach a final closeable disposition."
        )

    @staticmethod
    def _finalize_record_counts(mapping: DocumentMappingResult) -> None:
        record = mapping.extraction.runtime.record
        review = mapping.extraction.runtime.review
        record.actions_accepted = len(mapping.action_rows)
        record.targets_accepted = len(mapping.target_rows)
        record.actions_rejected = max(record.actions_found - record.actions_accepted, 0)
        record.targets_rejected = max(record.targets_found - record.targets_accepted, 0)
        review.action_candidates_accepted = record.actions_accepted
        review.target_candidates_accepted = record.targets_accepted
        review.action_candidates_rejected = record.actions_rejected
        review.target_candidates_rejected = record.targets_rejected

        candidates = {
            **{
                item.candidate_id: item
                for item in mapping.extraction.actions
            },
            **{
                item.candidate_id: item
                for item in mapping.extraction.targets
            },
        }
        existing_rejections = {
            (
                item.candidate_type,
                tuple(item.source_unit_ids),
                item.rejection_code,
                item.explanation,
            )
            for item in review.rejection_records
        }
        for decision in mapping.mapping_validations:
            if (
                decision.decision != ReviewDecision.REJECT
                and decision.validated_outcome != MatchOutcome.EXCLUDE
            ):
                continue
            candidate = candidates.get(decision.candidate_id)
            rejection = CandidateRejectionRecord(
                candidate_type=decision.candidate_type,
                evidence_quote=candidate.evidence_quote if candidate else "",
                page_or_section=candidate.page_or_section if candidate else "",
                source_unit_ids=candidate.source_unit_ids if candidate else [],
                rejection_code=(
                    decision.error_codes[0]
                    if decision.error_codes
                    else ErrorCode.HUMAN_REVIEW_REQUIRED
                ),
                explanation=decision.explanation,
            )
            key = (
                rejection.candidate_type,
                tuple(rejection.source_unit_ids),
                rejection.rejection_code,
                rejection.explanation,
            )
            if key not in existing_rejections:
                review.rejection_records.append(rejection)
                existing_rejections.add(key)

    @staticmethod
    def _candidate_ledger(
        extraction_results: list[DocumentExtractionResult],
        mapping_results: list[DocumentMappingResult],
    ) -> list[dict]:
        ledger: list[dict] = []
        mappings_by_source = {
            mapping.extraction.runtime.record.source_id: mapping
            for mapping in mapping_results
        }
        for extraction in extraction_results:
            mapping = mappings_by_source.get(extraction.runtime.record.source_id)
            action_matches = mapping.action_matches if mapping is not None else []
            target_matches = mapping.target_matches if mapping is not None else []
            validations = mapping.mapping_validations if mapping is not None else []
            action_match = {item.candidate_id: item for item in action_matches}
            target_match = {item.candidate_id: item for item in target_matches}
            validation = {item.candidate_id: item for item in validations}
            for item in extraction.actions:
                ledger.append(
                    {
                        "candidate_type": CandidateType.ACTION.value,
                        **item.model_dump(mode="json"),
                        "matching_decision": (
                            action_match[item.candidate_id].model_dump(mode="json")
                            if item.candidate_id in action_match
                            else None
                        ),
                        "validation_decision": (
                            validation[item.candidate_id].model_dump(mode="json")
                            if item.candidate_id in validation
                            else None
                        ),
                    }
                )
            for item in extraction.targets:
                ledger.append(
                    {
                        "candidate_type": CandidateType.TARGET.value,
                        **item.model_dump(mode="json"),
                        "matching_decision": (
                            target_match[item.candidate_id].model_dump(mode="json")
                            if item.candidate_id in target_match
                            else None
                        ),
                        "validation_decision": (
                            validation[item.candidate_id].model_dump(mode="json")
                            if item.candidate_id in validation
                            else None
                        ),
                    }
                )
        return ledger

    def _log_candidate_closure(
        self,
        mapping_results: list[DocumentMappingResult],
    ) -> None:
        """Create bidirectional candidate-to-final-row reconciliation links."""

        action_excel_row = 2
        target_excel_row = 2
        for mapping in mapping_results:
            record = mapping.extraction.runtime.record
            validations = {
                item.candidate_id: item for item in mapping.mapping_validations
            }
            action_rows = iter(mapping.action_rows)
            target_rows = iter(mapping.target_rows)
            for candidate in mapping.extraction.actions:
                decision = validations.get(candidate.candidate_id)
                accepted = bool(
                    decision
                    and decision.decision != ReviewDecision.REJECT
                    and decision.validated_outcome != MatchOutcome.EXCLUDE
                    and decision.roadmap_action_number
                )
                if accepted:
                    row = next(action_rows)
                    row_id = f"Policy Actions!{action_excel_row}"
                    action_excel_row += 1
                    disposition = "EXPORTED"
                    final_row = row.model_dump(mode="json")
                else:
                    row_id = ""
                    disposition = "REJECTED_OR_EXCLUDED"
                    final_row = None
                self._audit().log_candidate_transition(
                    candidate_id=candidate.candidate_id,
                    candidate_type=CandidateType.ACTION.value,
                    source_id=record.source_id,
                    page_ids=candidate.source_unit_ids,
                    changed_by="Python candidate closure and reconciliation",
                    pipeline_stage="candidate_closure",
                    change_type="FINALIZED" if accepted else "REJECTED",
                    state_after={
                        "candidate_type": CandidateType.ACTION.value,
                        "candidate": candidate.model_dump(mode="json"),
                        "validation": decision.model_dump(mode="json") if decision else None,
                        "final_disposition": disposition,
                        "final_workbook_row_id": row_id,
                        "final_workbook_row": final_row,
                    },
                    reason=(
                        "Candidate produced a validated Policy Actions workbook row."
                        if accepted
                        else "Candidate closed without a workbook row after validation."
                    ),
                    supporting_evidence={
                        "evidence_quote": candidate.evidence_quote,
                        "locator": candidate.page_or_section,
                        "validation_error_codes": (
                            [item.value for item in decision.error_codes]
                            if decision
                            else [ErrorCode.HUMAN_REVIEW_REQUIRED.value]
                        ),
                    },
                    final_workbook_row_id=row_id,
                )
                self._audit().log_reconciliation(
                    assertion_name="candidate_to_final_workbook_trace",
                    passed=True,
                    source_id=record.source_id,
                    candidate_id=candidate.candidate_id,
                    page_ids=candidate.source_unit_ids,
                    final_workbook_row_id=row_id,
                    final_disposition=disposition,
                    details={
                        "candidate_type": CandidateType.ACTION.value,
                        "final_row": final_row,
                        "inverse_trace_key": candidate.source_unit_ids,
                    },
                )
            for candidate in mapping.extraction.targets:
                decision = validations.get(candidate.candidate_id)
                accepted = bool(
                    decision
                    and decision.decision != ReviewDecision.REJECT
                    and decision.validated_outcome != MatchOutcome.EXCLUDE
                    and decision.roadmap_action_number
                )
                if accepted:
                    row = next(target_rows)
                    row_id = f"Policy Targets!{target_excel_row}"
                    target_excel_row += 1
                    disposition = "EXPORTED"
                    final_row = row.model_dump(mode="json")
                else:
                    row_id = ""
                    disposition = "REJECTED_OR_EXCLUDED"
                    final_row = None
                self._audit().log_candidate_transition(
                    candidate_id=candidate.candidate_id,
                    candidate_type=CandidateType.TARGET.value,
                    source_id=record.source_id,
                    page_ids=candidate.source_unit_ids,
                    changed_by="Python candidate closure and reconciliation",
                    pipeline_stage="candidate_closure",
                    change_type="FINALIZED" if accepted else "REJECTED",
                    state_after={
                        "candidate_type": CandidateType.TARGET.value,
                        "candidate": candidate.model_dump(mode="json"),
                        "validation": decision.model_dump(mode="json") if decision else None,
                        "final_disposition": disposition,
                        "final_workbook_row_id": row_id,
                        "final_workbook_row": final_row,
                    },
                    reason=(
                        "Candidate produced a validated Policy Targets workbook row."
                        if accepted
                        else "Candidate closed without a workbook row after validation."
                    ),
                    supporting_evidence={
                        "evidence_quote": candidate.evidence_quote,
                        "locator": candidate.page_or_section,
                        "validation_error_codes": (
                            [item.value for item in decision.error_codes]
                            if decision
                            else [ErrorCode.HUMAN_REVIEW_REQUIRED.value]
                        ),
                    },
                    final_workbook_row_id=row_id,
                )
                self._audit().log_reconciliation(
                    assertion_name="candidate_to_final_workbook_trace",
                    passed=True,
                    source_id=record.source_id,
                    candidate_id=candidate.candidate_id,
                    page_ids=candidate.source_unit_ids,
                    final_workbook_row_id=row_id,
                    final_disposition=disposition,
                    details={
                        "candidate_type": CandidateType.TARGET.value,
                        "final_row": final_row,
                        "inverse_trace_key": candidate.source_unit_ids,
                    },
                )

    def process_documents(
        self,
        *,
        policy_files: list[Path],
        country: str,
        progress=None,
    ) -> PolicyMappingResult:
        started = _utc_now()
        run_id = f"PM-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{uuid.uuid4().hex[:8]}"
        self.audit_logger = PipelineAuditLogger(run_id=run_id, started_at_utc=started)
        self._audit().update_run_summary(
            country=country.strip(),
            rules_version=RULES_VERSION,
            methodology_version=METHODOLOGY_VERSION,
            model_configuration=self.models.audit_dict(),
            terminology_service_mode=TERMINOLOGY_SERVICE_MODE,
            roadmap_criteria_file=ROADMAP_ACTIONS_PATH.name,
            roadmap_criteria_sha256=sha256(
                ROADMAP_ACTIONS_PATH.read_bytes()
            ).hexdigest(),
        )
        self._audit().log_event(
            pipeline_stage="run_control",
            event_type="RUN_STARTED",
            component="FiveAgentPolicyMappingPipeline",
            summary="Five-agent policy-mapping run started.",
            payload={
                "country": country.strip(),
                "rules_version": RULES_VERSION,
                "methodology_version": METHODOLOGY_VERSION,
                "model_configuration": self.models.audit_dict(),
                "terminology_service_mode": TERMINOLOGY_SERVICE_MODE,
            },
        )
        paths = [Path(path).resolve() for path in policy_files]
        manifest = lock_source_manifest(paths, country=country)
        authoritative_count = len(paths)
        n_corpus = len(manifest)
        detect_exact_duplicate_files(manifest)
        assert_manifest_conservation(manifest, n_corpus)
        self._audit().log_event(
            pipeline_stage="corpus_registration",
            event_type="CORPUS_MANIFEST_LOCKED",
            component="Python corpus controller",
            summary=f"Locked {n_corpus} source documents before analysis.",
            payload={"manifest": [item.model_dump(mode="json") for item in manifest]},
        )
        for item in manifest:
            self._audit().log_event(
                pipeline_stage="corpus_registration",
                event_type=(
                    "SOURCE_EXACT_DUPLICATE_REGISTERED"
                    if item.final_disposition == FinalDisposition.DUPLICATE
                    else "SOURCE_REGISTERED"
                ),
                component="Python corpus controller",
                source_id=item.source_id,
                document_name=item.exact_uploaded_filename,
                summary="Source entered the immutable corpus manifest.",
                payload=item.model_dump(mode="json"),
            )
        reviews = [
            DocumentReviewRecord(
                source_id=record.source_id,
                exact_filename=record.exact_uploaded_filename,
                current_review_state=record.current_review_state,
                accessibility_status=record.accessibility_status,
                final_document_disposition=record.final_disposition,
            )
            for record in manifest
        ]
        review_by_source = {item.source_id: item for item in reviews}
        audit_report = PipelineAuditReport(
            run_id=run_id,
            country=country.strip(),
            rules_version=RULES_VERSION,
            methodology_version=METHODOLOGY_VERSION,
            model_configuration=self.models.audit_dict(),
            terminology_service_mode=TERMINOLOGY_SERVICE_MODE,
            started_at_utc=started,
            authoritative_in_scope_file_count=authoritative_count,
            n_corpus=n_corpus,
            manifest_locked=True,
            manifest=manifest,
            document_reviews=reviews,
        )
        self._progress(progress, "Locked the complete source manifest", 0.03)

        extraction_results: list[DocumentExtractionResult] = []
        final_mappings: list[DocumentMappingResult] = []
        runtime_by_source: dict[str, DocumentRuntime] = {}

        with ExitStack() as stack:
            sandboxes: dict[str, DocumentSandbox] = {}
            for record, path in zip(manifest, paths):
                if record.final_disposition == FinalDisposition.DUPLICATE:
                    review = review_by_source[record.source_id]
                    review.final_document_disposition = FinalDisposition.DUPLICATE
                    review.current_review_state = DocumentState.FINAL_DISPOSITION
                    continue
                sandboxes[record.source_id] = stack.enter_context(
                    DocumentSandbox(source_id=record.source_id, original_path=path)
                )
                self._audit().log_event(
                    pipeline_stage="document_sandboxing",
                    event_type="DOCUMENT_SANDBOX_CREATED",
                    component="Python isolation controller",
                    source_id=record.source_id,
                    document_name=record.exact_uploaded_filename,
                    summary="Created a document-specific temporary sandbox.",
                    payload={
                        "source_id": record.source_id,
                        "original_filename": path.name,
                        "isolation_policy": "one source document per sandbox and model context",
                    },
                )

            preparation_futures: dict[Future, str] = {}
            with ThreadPoolExecutor(max_workers=DOCUMENT_EXTRACTION_WORKERS) as executor:
                for record in manifest:
                    if record.source_id not in sandboxes:
                        continue
                    preparation_futures[
                        executor.submit(
                            self._prepare_runtime,
                            record=record,
                            review=review_by_source[record.source_id],
                            sandbox=sandboxes[record.source_id],
                        )
                    ] = record.source_id
                for completed, future in enumerate(
                    as_completed(preparation_futures),
                    start=1,
                ):
                    source_id = preparation_futures[future]
                    record = next(item for item in manifest if item.source_id == source_id)
                    review = review_by_source[source_id]
                    try:
                        runtime_by_source[source_id] = future.result()
                    except Exception as exc:
                        self._audit().log_error(
                            pipeline_stage="authoritative_pdf_preparation",
                            component="Python document reader",
                            error=exc,
                            source_id=source_id,
                            resolution_status="UNRESOLVED",
                        )
                        record.accessibility_status = AccessibilityStatus.UNREADABLE
                        record.failure_reason = str(exc)
                        self._set_source_disposition(
                            record,
                            FinalDisposition.UNREADABLE,
                            f"Authoritative PDF preparation failed: {exc}",
                        )
                        review.accessibility_status = AccessibilityStatus.UNREADABLE
                        review.final_document_disposition = FinalDisposition.UNREADABLE
                        review.current_review_state = DocumentState.FINAL_DISPOSITION
                    self._progress(
                        progress,
                        f"Prepared {completed}/{len(preparation_futures)} authoritative paginated sources",
                        0.03 + 0.09 * completed / max(len(preparation_futures), 1),
                    )

            # Normalized duplicates are removed only when meaningful extracted text
            # exists; image-only PDFs are never deduplicated from an empty text hash.
            first_by_normalized_hash: dict[str, str] = {}
            for record in manifest:
                runtime = runtime_by_source.get(record.source_id)
                if runtime is None or record.final_disposition is not None:
                    continue
                if sum(len(unit.text) for unit in runtime.snapshot.units) < 40:
                    continue
                previous = first_by_normalized_hash.get(record.normalized_text_sha256)
                if previous is None:
                    first_by_normalized_hash[record.normalized_text_sha256] = record.source_id
                    continue
                record.duplicate_of_source_id = previous
                self._set_source_disposition(
                    record,
                    FinalDisposition.DUPLICATE,
                    f"Normalized-text duplicate manifestation of {previous}.",
                )
                review = review_by_source[record.source_id]
                review.final_document_disposition = FinalDisposition.DUPLICATE
                review.current_review_state = DocumentState.FINAL_DISPOSITION
                runtime_by_source.pop(record.source_id, None)

            extraction_futures: dict[Future, str] = {}
            with ThreadPoolExecutor(max_workers=DOCUMENT_EXTRACTION_WORKERS) as executor:
                for source_id, runtime in runtime_by_source.items():
                    extraction_futures[
                        executor.submit(self._extract_document, runtime)
                    ] = source_id
                for completed, future in enumerate(as_completed(extraction_futures), start=1):
                    source_id = extraction_futures[future]
                    record = next(item for item in manifest if item.source_id == source_id)
                    review = review_by_source[source_id]
                    try:
                        result = future.result()
                        extraction_results.append(result)
                        audit_report.chunk_audit.extend(result.chunk_audit)
                        audit_report.extraction_validation_decisions.extend(
                            result.extraction_decisions
                        )
                    except Exception as exc:
                        self._audit().log_error(
                            pipeline_stage="agent_1_2_extraction",
                            component="Agents 1/2 and Python coverage controller",
                            error=exc,
                            source_id=source_id,
                            page_ids=record.expected_page_ids,
                            resolution_status="UNRESOLVED",
                        )
                        record.failure_reason = str(exc)
                        self._set_source_disposition(
                            record,
                            FinalDisposition.UNREADABLE,
                            f"Agent 1/2 extraction failed: {exc}",
                        )
                        review.final_document_disposition = FinalDisposition.UNREADABLE
                        review.current_review_state = DocumentState.FINAL_DISPOSITION
                    self._progress(
                        progress,
                        f"Agents 1 and 2 completed {completed}/{len(extraction_futures)} documents",
                        0.12 + 0.36 * completed / max(len(extraction_futures), 1),
                    )

            initial_mapping_futures: dict[Future, str] = {}
            with ThreadPoolExecutor(max_workers=DOCUMENT_MATCHING_WORKERS) as executor:
                for extraction in extraction_results:
                    initial_mapping_futures[
                        executor.submit(self._map_document, extraction)
                    ] = extraction.runtime.record.source_id
                initial_mappings: dict[str, DocumentMappingResult] = {}
                for completed, future in enumerate(
                    as_completed(initial_mapping_futures),
                    start=1,
                ):
                    source_id = initial_mapping_futures[future]
                    extraction = next(
                        item
                        for item in extraction_results
                        if item.runtime.record.source_id == source_id
                    )
                    record = extraction.runtime.record
                    review = extraction.runtime.review
                    try:
                        initial_mappings[source_id] = future.result()
                    except Exception as exc:
                        self._audit().log_error(
                            pipeline_stage="agent_3_4_5_initial_adjudication",
                            component="Agents 3/4/5 and Python validation controller",
                            error=exc,
                            source_id=source_id,
                            page_ids=record.expected_page_ids,
                            resolution_status="UNRESOLVED",
                        )
                        record.failure_reason = str(exc)
                        self._set_source_disposition(
                            record,
                            FinalDisposition.UNREADABLE,
                            f"Agents 3/4/5 precision adjudication failed: {exc}",
                        )
                        review.final_document_disposition = FinalDisposition.UNREADABLE
                        review.current_review_state = DocumentState.FINAL_DISPOSITION
                    self._progress(
                        progress,
                        f"Agents 3, 4 and 5 completed initial adjudication for {completed}/{len(initial_mapping_futures)} documents",
                        0.48 + 0.22 * completed / max(len(initial_mapping_futures), 1),
                    )

            for index, record in enumerate(manifest, start=1):
                mapping = initial_mappings.get(record.source_id)
                if mapping is None:
                    continue
                review = mapping.extraction.runtime.review
                try:
                    mapping, omission_audits, omission_chunk_audit = (
                        self._complete_omission_audit(mapping)
                    )
                    audit_report.omission_audits.extend(omission_audits)
                    audit_report.chunk_audit.extend(omission_chunk_audit)
                    if not mapping.action_rows and not mapping.target_rows:
                        mapping, zero_chunk_audit = self._complete_zero_row_challenge(
                            mapping
                        )
                        audit_report.chunk_audit.extend(zero_chunk_audit)
                    self._finalize_record_counts(mapping)
                    if mapping.action_rows or mapping.target_rows:
                        self._set_source_disposition(
                            record,
                            FinalDisposition.INCLUDED_ORIGINAL,
                            "One or more fully validated policy rows survived omission closure.",
                        )
                        review.final_document_disposition = FinalDisposition.INCLUDED_ORIGINAL
                    else:
                        if not record.omission_audit_complete:
                            raise DocumentProcessingFailure("OMISSION_CHALLENGE_MISSING")
                        if not record.zero_row_challenge_complete:
                            raise DocumentProcessingFailure("ZERO_ROW_CHALLENGE_MISSING")
                        self._set_source_disposition(
                            record,
                            FinalDisposition.REVIEWED_ZERO,
                            "Mandatory omission and enhanced zero-row challenges found no qualifying provision.",
                        )
                        review.final_document_disposition = FinalDisposition.REVIEWED_ZERO
                    review.current_review_state = DocumentState.FINAL_DISPOSITION
                    final_mappings.append(mapping)
                except Exception as exc:
                    self._audit().log_error(
                        pipeline_stage="agent_5_document_closure",
                        component="Agent 5 and Python closure controller",
                        error=exc,
                        source_id=record.source_id,
                        page_ids=record.expected_page_ids,
                        resolution_status="UNRESOLVED",
                    )
                    record.failure_reason = str(exc)
                    self._set_source_disposition(
                        record,
                        FinalDisposition.UNREADABLE,
                        f"Agent 5 document-closure audit failed: {exc}",
                    )
                    review.final_document_disposition = FinalDisposition.UNREADABLE
                    review.current_review_state = DocumentState.FINAL_DISPOSITION
                self._progress(
                    progress,
                    f"Agent 5 completed document-level challenge {index}/{len(manifest)}",
                    0.70 + 0.20 * index / max(len(manifest), 1),
                )

            assert_manifest_conservation(manifest, n_corpus)

        all_action_rows = [
            row for mapping in final_mappings for row in mapping.action_rows
        ]
        all_target_rows = [
            row for mapping in final_mappings for row in mapping.target_rows
        ]
        relationships = annotate_cross_document_reaffirmations(
            all_action_rows,
            all_target_rows,
        )
        rows_by_title: dict[str, list] = {}
        for row in [*all_action_rows, *all_target_rows]:
            rows_by_title.setdefault(row.policy_document, []).append(row)
        for record in manifest:
            if record.final_disposition != FinalDisposition.INCLUDED_ORIGINAL:
                continue
            rows = rows_by_title.get(record.complete_official_title, [])
            if rows and all(
                "materially similar commitment appears" in row.explanation.casefold()
                for row in rows
            ):
                before = record.model_dump(mode="json")
                record.final_disposition = FinalDisposition.INCLUDED_REAFFIRMATION
                review_by_source[
                    record.source_id
                ].final_document_disposition = FinalDisposition.INCLUDED_REAFFIRMATION
                self._audit().log_event(
                    pipeline_stage="cross_document_reaffirmation",
                    event_type="SOURCE_DISPOSITION_RECLASSIFIED",
                    component="Python cross-document relationship controller",
                    source_id=record.source_id,
                    document_name=record.exact_uploaded_filename,
                    page_ids=record.expected_page_ids,
                    summary="Included source reclassified as a reaffirmation/continuity relationship.",
                    payload={
                        "state_before": before,
                        "state_after": record.model_dump(mode="json"),
                        "relationship_evidence": [
                            row.model_dump(mode="json") for row in rows
                        ],
                    },
                )

        audit_report.candidate_ledger = self._candidate_ledger(
            extraction_results,
            [*initial_mappings.values(), *final_mappings],
        )
        self._audit().log_event(
            pipeline_stage="candidate_ledger",
            event_type="CANDIDATE_LEDGER_MATERIALIZED",
            component="Python candidate ledger controller",
            candidate_ids=[
                str(item.get("candidate_id"))
                for item in audit_report.candidate_ledger
                if item.get("candidate_id")
            ],
            summary=f"Materialized {len(audit_report.candidate_ledger)} active candidate-ledger records.",
            payload={"candidate_ledger": audit_report.candidate_ledger},
        )
        audit_report.action_match_decisions = [
            item for mapping in final_mappings for item in mapping.action_matches
        ]
        audit_report.target_match_decisions = [
            item for mapping in final_mappings for item in mapping.target_matches
        ]
        audit_report.mapping_validation_decisions = [
            item for mapping in final_mappings for item in mapping.mapping_validations
        ]
        self._log_candidate_closure(final_mappings)
        # Include recovery-stage deterministic decisions created after extraction.
        existing_extraction_decision_ids = {
            item.candidate_id for item in audit_report.extraction_validation_decisions
        }
        for mapping in final_mappings:
            for decision in mapping.extraction.extraction_decisions:
                if decision.candidate_id not in existing_extraction_decision_ids:
                    audit_report.extraction_validation_decisions.append(decision)
                    existing_extraction_decision_ids.add(decision.candidate_id)

        assertions, coverage, complete = run_reconciliation(
            manifest=manifest,
            authoritative_count=authoritative_count,
            action_rows=all_action_rows,
            target_rows=all_target_rows,
            document_reviews=reviews,
            relationships=relationships,
            extraction_validation_decisions=audit_report.extraction_validation_decisions,
            action_match_decisions=audit_report.action_match_decisions,
            target_match_decisions=audit_report.target_match_decisions,
            mapping_validation_decisions=audit_report.mapping_validation_decisions,
        )
        audit_report.reconciliation_assertions = assertions
        audit_report.coverage = coverage
        audit_report.complete_export = complete
        for assertion in assertions:
            self._audit().log_reconciliation(
                assertion_name=assertion.name,
                passed=assertion.passed,
                details={"detail": assertion.detail},
            )
        failed_assertions = [item.name for item in assertions if not item.passed]
        unresolved = [
            record.source_id
            for record in manifest
            if record.final_disposition == FinalDisposition.UNREADABLE
        ]
        if not complete:
            audit_report.partial_reason = (
                "Partial mapping. Failed assertions: "
                + (", ".join(failed_assertions) if failed_assertions else "none")
                + "; unresolved documents: "
                + (", ".join(unresolved) if unresolved else "none")
            )
        audit_report.completed_at_utc = _utc_now()
        audit_report.counts = {
            "total_policy_documents": authoritative_count,
            "included_original_or_distinct": sum(
                record.final_disposition == FinalDisposition.INCLUDED_ORIGINAL
                for record in manifest
            ),
            "included_reaffirmation_or_continuity": sum(
                record.final_disposition == FinalDisposition.INCLUDED_REAFFIRMATION
                for record in manifest
            ),
            "reviewed_zero_rows": sum(
                record.final_disposition == FinalDisposition.REVIEWED_ZERO
                for record in manifest
            ),
            "duplicate_file_or_edition": sum(
                record.final_disposition == FinalDisposition.DUPLICATE
                for record in manifest
            ),
            "superseded_or_revoked": sum(
                record.final_disposition == FinalDisposition.SUPERSEDED
                for record in manifest
            ),
            "ineligible_official_source": sum(
                record.final_disposition == FinalDisposition.INELIGIBLE
                for record in manifest
            ),
            "unreadable_or_unresolved": len(unresolved),
            "policy_actions_rows": len(all_action_rows),
            "policy_targets_rows": len(all_target_rows),
        }
        self._audit().update_run_summary(
            completed_at_utc=audit_report.completed_at_utc,
            authoritative_in_scope_file_count=authoritative_count,
            corpus_size=n_corpus,
            counts=audit_report.counts,
            complete_export=complete,
            partial_reason=audit_report.partial_reason,
            final_reconciliation={
                "passed": complete,
                "assertions": [item.model_dump(mode="json") for item in assertions],
            },
        )
        self._audit().log_event(
            pipeline_stage="run_control",
            event_type="RUN_COMPLETED" if complete else "RUN_COMPLETED_PARTIAL",
            status="COMPLETE" if complete else "PARTIAL",
            component="FiveAgentPolicyMappingPipeline",
            summary=(
                "Five-agent policy-mapping run completed and reconciled."
                if complete
                else audit_report.partial_reason
            ),
            payload={
                "counts": audit_report.counts,
                "complete_export": complete,
                "reconciliation_assertions": [
                    item.model_dump(mode="json") for item in assertions
                ],
                "manifest": [item.model_dump(mode="json") for item in manifest],
            },
        )
        self._progress(progress, "Completed reconciliation and export gates", 1.0)
        return PolicyMappingResult(
            policy_actions=all_action_rows,
            policy_targets=all_target_rows,
            audit_report=audit_report,
            system_audit_log=self._audit().snapshot(),
        )
