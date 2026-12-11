"""Agent 5: adversarial extraction, mapping, and zero-row validation."""

from __future__ import annotations

import json

from policy_mapping_v2.core.agents.base import BaseAgent
from policy_mapping_v2.core.audit_logging import PipelineAuditLogger
from policy_mapping_v2.core.config import VALIDATION_BATCH_SIZE, VALIDATION_MODEL, VALIDATION_REASONING_EFFORT
from policy_mapping_v2.core.document_processing.chunking import DocumentChunk
from policy_mapping_v2.core.document_processing.payloads import build_candidate_context, build_chunk_input
from policy_mapping_v2.core.document_processing.readers import DocumentUnit
from policy_mapping_v2.core.schemas import (
    ExtractionValidationOutput,
    MappingConflictArbitrationDecision,
    MappingConflictArbitrationOutput,
    MappingShortlistRevalidationOutput,
    MappingValidationOutput,
    OmissionAuditOutput,
    PolicyActionCandidate,
    PolicyTargetCandidate,
    ZeroRowChallengeOutput,
)


def _chunks(items, size):
    for start in range(0, len(items), size):
        yield items[start:start + size]


class ResultValidationAgent(BaseAgent):
    def __init__(
        self,
        *,
        api_key: str,
        prompt_name: str = "adversarial_validation",
        model: str = VALIDATION_MODEL,
        reasoning_effort: str = VALIDATION_REASONING_EFFORT,
        audit_logger: PipelineAuditLogger | None = None,
    ) -> None:
        super().__init__(
            api_key=api_key,
            model=model,
            reasoning_effort=reasoning_effort,
            agent_name=prompt_name,
            audit_logger=audit_logger,
        )

    def _validate_extraction_batch(
        self,
        *,
        source_id: str,
        batch: list[dict],
        unit_lookup: dict[str, DocumentUnit],
    ):
        task = (
            "Run the adversarial extraction audit and all applicable G1-G8, G17-G20 gates. "
            "Reject unresolved human-review rows. Return exactly one decision per candidate in input order."
        )
        try:
            output = self.structured_call(
                input_items=build_candidate_context(
                    source_id=source_id,
                    candidates=batch,
                    unit_lookup=unit_lookup,
                    task_text=task,
                ),
                output_model=ExtractionValidationOutput,
                audit_context={
                    "pipeline_stage": "agent_5_extraction_validation",
                    "operating_mode": "EXTRACTION_VALIDATION",
                    "source_id": source_id,
                    "candidate_ids": [item["candidate_id"] for item in batch],
                    "page_ids": sorted({page for item in batch for page in item.get("source_unit_ids", [])}),
                    "state_before": batch,
                },
            )
            expected = [item["candidate_id"] for item in batch]
            actual = [item.candidate_id for item in output.decisions]
            if actual != expected:
                raise RuntimeError(
                    f"Extraction validation completion mismatch: expected {expected}, got {actual}"
                )
            return output.decisions
        except Exception as exc:
            if len(batch) <= 1:
                raise
            midpoint = len(batch) // 2
            if self.audit_logger is not None:
                self.audit_logger.log_event(
                    pipeline_stage="agent_5_extraction_validation",
                    event_type="CANDIDATE_BATCH_SPLIT",
                    status="RETRYING",
                    component="Agent 5 retry controller",
                    agent_number=5,
                    agent_name=self.agent_name,
                    source_id=source_id,
                    candidate_ids=[item["candidate_id"] for item in batch],
                    summary="Failed Agent 5 extraction-validation batch split into smaller retry batches.",
                    payload={"error": exc, "split_at": midpoint},
                )
            return self._validate_extraction_batch(
                source_id=source_id,
                batch=batch[:midpoint],
                unit_lookup=unit_lookup,
            ) + self._validate_extraction_batch(
                source_id=source_id,
                batch=batch[midpoint:],
                unit_lookup=unit_lookup,
            )

    def validate_extractions(
        self,
        *,
        source_id: str,
        actions: list[PolicyActionCandidate],
        targets: list[PolicyTargetCandidate],
        unit_lookup: dict[str, DocumentUnit],
    ):
        decisions = []
        combined = [
            {"candidate_type": "policy_action", **item.model_dump(mode="json")}
            for item in actions
        ] + [
            {"candidate_type": "policy_target", **item.model_dump(mode="json")}
            for item in targets
        ]
        for batch in _chunks(combined, VALIDATION_BATCH_SIZE):
            decisions.extend(
                self._validate_extraction_batch(
                    source_id=source_id,
                    batch=batch,
                    unit_lookup=unit_lookup,
                )
            )
        return decisions

    def _validate_mapping_batch(
        self,
        *,
        source_id: str,
        batch: list[dict],
        unit_lookup: dict[str, DocumentUnit],
    ):
        task = (
            "Adversarially test each Roadmap decision against intervention, object, outcome, actor, scale, "
            "mechanism, mandatory qualifiers, disqualifiers, and stronger alternatives. Review included and "
            "excluded decisions to control both over-identification and under-identification. Return exactly "
            "one decision per candidate in input order. Echo each input candidate_type exactly: it must be "
            "policy_action or policy_target. Never use exclude as candidate_type; use EXCLUDE only as the "
            "validated_outcome. REVISE may correct the Roadmap linkage, alignment, or terminology judgment "
            "only. If the final row would still need a corrected evidence quote, locator, action/target text, "
            "instrument type, numeric field, split, or other source field, return REJECT with validated_outcome "
            "EXCLUDE and the applicable error code so the controlled omission/recovery loop can reroute it."
        )
        try:
            output = self.structured_call(
                input_items=build_candidate_context(
                    source_id=source_id,
                    candidates=batch,
                    unit_lookup=unit_lookup,
                    task_text=task,
                ),
                output_model=MappingValidationOutput,
                audit_context={
                    "pipeline_stage": "agent_5_mapping_validation",
                    "operating_mode": "MAPPING_VALIDATION",
                    "source_id": source_id,
                    "candidate_ids": [item["candidate_id"] for item in batch],
                    "page_ids": sorted({page for item in batch for page in item.get("source_unit_ids", [])}),
                    "state_before": batch,
                },
            )
            expected = [item["candidate_id"] for item in batch]
            actual = [item.candidate_id for item in output.decisions]
            if actual != expected:
                raise RuntimeError(
                    f"Mapping validation completion mismatch: expected {expected}, got {actual}"
                )
            return output.decisions
        except Exception as exc:
            if len(batch) <= 1:
                raise
            midpoint = len(batch) // 2
            if self.audit_logger is not None:
                self.audit_logger.log_event(
                    pipeline_stage="agent_5_mapping_validation",
                    event_type="CANDIDATE_BATCH_SPLIT",
                    status="RETRYING",
                    component="Agent 5 retry controller",
                    agent_number=5,
                    agent_name=self.agent_name,
                    source_id=source_id,
                    candidate_ids=[item["candidate_id"] for item in batch],
                    summary="Failed Agent 5 mapping-validation batch split into smaller retry batches.",
                    payload={"error": exc, "split_at": midpoint},
                )
            return self._validate_mapping_batch(
                source_id=source_id,
                batch=batch[:midpoint],
                unit_lookup=unit_lookup,
            ) + self._validate_mapping_batch(
                source_id=source_id,
                batch=batch[midpoint:],
                unit_lookup=unit_lookup,
            )

    def validate_mappings(
        self,
        *,
        source_id: str,
        candidates: list[dict],
        unit_lookup: dict[str, DocumentUnit],
    ):
        decisions = []
        for batch in _chunks(candidates, VALIDATION_BATCH_SIZE):
            decisions.extend(
                self._validate_mapping_batch(
                    source_id=source_id,
                    batch=batch,
                    unit_lookup=unit_lookup,
                )
            )
        return decisions

    def revalidate_mapping_with_expanded_options(
        self,
        *,
        source_id: str,
        candidate: dict,
        original_roadmap_options: list[dict],
        expanded_roadmap_options: list[dict],
        first_validation_decision: dict,
        required_evaluation_numbers: list[str],
        unit_lookup: dict[str, DocumentUnit],
    ) -> MappingShortlistRevalidationOutput:
        revalidation_input = {
            **candidate,
            "roadmap_options": expanded_roadmap_options,
            "shortlist_revalidation": {
                "original_roadmap_options": original_roadmap_options,
                "required_evaluation_numbers": required_evaluation_numbers,
                "first_validation_decision": first_validation_decision,
                "controlled_rerun_attempt": 2,
            },
        }
        task = (
            "Perform the single controlled Agent 5 Roadmap-shortlist revalidation. "
            "The expanded roadmap_options include the original supplied criteria and complete "
            "authoritative criteria for every canonical outside-shortlist Action in "
            "required_evaluation_numbers. Re-evaluate the complete candidate and source context. "
            "Return every required number in evaluated_roadmap_action_numbers and return one "
            "MappingValidationDecision. The decision may use only the expanded roadmap_options. "
            "Do not introduce another Roadmap Action. If the evidence does not support an included "
            "position, return a candidate-level REJECT/EXCLUDE with a specific error code."
        )
        output = self.structured_call(
            input_items=build_candidate_context(
                source_id=source_id,
                candidates=[revalidation_input],
                unit_lookup=unit_lookup,
                task_text=task,
            ),
            output_model=MappingShortlistRevalidationOutput,
            audit_context={
                "pipeline_stage": "agent_5_shortlist_revalidation",
                "operating_mode": "CONTROLLED_SHORTLIST_REVALIDATION",
                "source_id": source_id,
                "candidate_ids": [candidate["candidate_id"]],
                "page_ids": candidate.get("source_unit_ids", []),
                "state_before": revalidation_input,
            },
        )
        decision = output.decision
        if decision.candidate_id != candidate["candidate_id"]:
            raise RuntimeError(
                "Agent 5 controlled shortlist rerun candidate mismatch: expected "
                f"{candidate['candidate_id']}, got {decision.candidate_id}"
            )
        if decision.candidate_type.value != candidate["candidate_type"]:
            raise RuntimeError(
                "Agent 5 controlled shortlist rerun type mismatch for "
                f"{candidate['candidate_id']}."
            )
        return output

    def arbitrate_mapping_conflict(
        self,
        *,
        source_id: str,
        candidate: dict,
        original_match_decision: dict,
        first_validation_decision: dict,
        original_roadmap_criteria: list[dict],
        agent5_roadmap_criteria: list[dict],
        unit_lookup: dict[str, DocumentUnit],
    ) -> MappingConflictArbitrationDecision:
        arbitration_input = {
            **candidate,
            "conflict_arbitration": {
                "original_agents_3_4_decision": original_match_decision,
                "agent_5_first_validation_decision": first_validation_decision,
                "authoritative_roadmap_criteria": {
                    "agents_3_4_position": original_roadmap_criteria,
                    "agent_5_position": agent5_roadmap_criteria,
                },
            },
        }
        task = (
            "Perform one final conflict arbitration for this candidate. Review the complete candidate, "
            "the supplied source evidence pages, the complete original Agents 3/4 decision, Agent 5's "
            "first conflicting validation decision, and the authoritative Roadmap criteria supplied for "
            "both controlled positions. Select exactly AGENTS_3_4, AGENT_5, or NEITHER. If selecting "
            "AGENTS_3_4, return exactly its primary and, for a target, secondary Roadmap linkages, or "
            "EXCLUDE if that is its controlled position. If selecting AGENT_5, return exactly its primary "
            "and, for a target, secondary Roadmap linkages, or EXCLUDE if that is its controlled position. "
            "If neither position is fully supported, select NEITHER and return EXCLUDE with null linkages. "
            "Do not introduce a third Roadmap Action, alter either controlled position, or silently assign "
            "a linkage. Alignment is not the arbitration key; the deterministic controller will restore "
            "the complete decision associated with the selected controlled position."
        )
        output = self.structured_call(
            input_items=build_candidate_context(
                source_id=source_id,
                candidates=[arbitration_input],
                unit_lookup=unit_lookup,
                task_text=task,
            ),
            output_model=MappingConflictArbitrationOutput,
            audit_context={
                "pipeline_stage": "agent_5_final_conflict_arbitration",
                "operating_mode": "FINAL_CONFLICT_ARBITRATION",
                "source_id": source_id,
                "candidate_ids": [candidate["candidate_id"]],
                "page_ids": candidate.get("source_unit_ids", []),
                "state_before": arbitration_input,
            },
        )
        decision = output.decision
        if decision.candidate_id != candidate["candidate_id"]:
            raise RuntimeError(
                "Final arbitration candidate mismatch: expected "
                f"{candidate['candidate_id']}, got {decision.candidate_id}"
            )
        if decision.candidate_type.value != candidate["candidate_type"]:
            raise RuntimeError(
                "Final arbitration type mismatch for "
                f"{candidate['candidate_id']}."
            )
        return decision

    def zero_row_challenge(
        self,
        *,
        chunk: DocumentChunk,
        country: str,
        source_filename: str,
        coverage_evidence: dict,
    ):
        task = (
            f"Country: {country}; source: {source_filename}. This document currently has zero accepted rows. "
            "Perform the enhanced zero-row challenge on every assigned primary PDF page. Identify potential missed "
            "Actions or Targets for routing through the normal pipeline, or give candidate-specific rejection records "
            "and a complete exclusion summary. Return exact page-coverage metadata, challenge_complete, and "
            "zero_row_closeable. The deterministic Agent 1/2 coverage evidence below is authoritative; do not mark "
            "this challenge incomplete because separate coverage records were not supplied. completion_status and "
            "challenge_complete describe this assigned chunk only. If every assigned page was inspected and no page "
            "failed, return completion_status COMPLETE and challenge_complete true even when missed candidates are "
            "reported; Python will route them and decide whether another document-level pass is required. For a "
            "missed Target, proposed_target_description must be a qualitative label with no numeric value, target "
            "must contain the normalized quantity, and by_when must be only a calendar year/date/year span or null. "
            "Deterministic coverage evidence:\n"
            + json.dumps(coverage_evidence, ensure_ascii=False)
        )
        return self.structured_call(
            input_items=build_chunk_input(chunk=chunk, task_text=task),
            output_model=ZeroRowChallengeOutput,
            audit_context={
                "pipeline_stage": "agent_5_zero_row_challenge",
                "operating_mode": "ZERO_ROW_CHALLENGE",
                "source_id": chunk.source_id,
                "document_name": source_filename,
                "page_ids": chunk.primary_unit_ids,
                "state_before": {
                    "chunk_id": chunk.chunk_id,
                    "assigned_page_ids": chunk.primary_unit_ids,
                    "accepted_rows_before": 0,
                    "deterministic_coverage_evidence": coverage_evidence,
                },
            },
        )

    def omission_audit(
        self,
        *,
        chunk: DocumentChunk,
        country: str,
        source_filename: str,
        ledger_summary: list[dict],
        pass_number: int,
        coverage_evidence: dict,
    ) -> OmissionAuditOutput:
        task = (
            f"Mode: OMISSION_AUDIT; pass: {pass_number}; country: {country}; source: {source_filename}. "
            "Independently inspect every assigned primary PDF page and compare it with the current candidate ledger. "
            "Return only plausible source-grounded Actions or Targets that are absent from the ledger; these are "
            "potential missed candidates and will be routed through Agents 3, 4 and 5 before export. Return exact "
            "page-coverage metadata and challenge_complete. The deterministic Agent 1/2 coverage evidence below is "
            "authoritative; do not mark this audit incomplete because separate coverage records were not supplied. "
            "completion_status and challenge_complete describe this assigned chunk only. If every assigned page was "
            "inspected and no page failed, return completion_status COMPLETE and challenge_complete true even when "
            "missed candidates are reported; Python will route them and decide whether another document-level pass "
            "is required. For a missed Target, proposed_target_description must be a qualitative label with no "
            "numeric value, target must contain the normalized quantity, and by_when must be only a calendar "
            "year/date/year span or null. Deterministic coverage evidence:\n"
            + json.dumps(coverage_evidence, ensure_ascii=False)
            + "\nCurrent ledger summary:\n"
            + json.dumps(ledger_summary, ensure_ascii=False)
        )
        return self.structured_call(
            input_items=build_chunk_input(chunk=chunk, task_text=task),
            output_model=OmissionAuditOutput,
            audit_context={
                "pipeline_stage": "agent_5_omission_audit",
                "operating_mode": "OMISSION_AUDIT",
                "source_id": chunk.source_id,
                "document_name": source_filename,
                "page_ids": chunk.primary_unit_ids,
                "candidate_ids": [
                    str(item.get("candidate_id"))
                    for item in ledger_summary
                    if item.get("candidate_id")
                ],
                "state_before": {
                    "pass_number": pass_number,
                    "chunk_id": chunk.chunk_id,
                    "assigned_page_ids": chunk.primary_unit_ids,
                    "deterministic_coverage_evidence": coverage_evidence,
                    "candidate_ledger": ledger_summary,
                },
            },
        )
