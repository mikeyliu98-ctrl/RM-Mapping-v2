from pathlib import Path
from io import BytesIO
import json

import pymupdf
from openpyxl import load_workbook

import orchestrator
from artifacts import create_export_artifacts
from audit_logging import validate_system_log_workbook
from excel_writer import build_policy_mapping_workbook
from knowledge_loader import roadmap_by_number
from schemas import (
    AccessibilityStatus,
    ActionMatchDecision,
    CandidateRejectionRecord,
    CandidateType,
    ChunkActionExtractionOutput,
    ChunkCompletion,
    ChunkTargetExtractionOutput,
    CompletionStatus,
    ConflictArbitrationPosition,
    Domain,
    DocumentState,
    ErrorCode,
    ExtractedPolicyActionDraft,
    ExtractedPolicyTargetDraft,
    FinalDisposition,
    InstrumentType,
    MappingValidationDecision,
    MappingConflictArbitrationDecision,
    MappingShortlistRevalidationOutput,
    MatchOutcome,
    OmissionAuditOutput,
    ReviewDecision,
    RoadmapOptionAssessment,
    SemanticRelation,
    TargetContext,
    TargetMatchDecision,
    ZeroRowChallengeOutput,
)


def completion(chunk):
    return ChunkCompletion(
        chunk_id=chunk.chunk_id,
        assigned_page_ids=chunk.primary_unit_ids,
        processed_page_ids=chunk.primary_unit_ids,
        completion_status=CompletionStatus.COMPLETE,
    )


class AuditedFakeAgent:
    agent_number = 0
    agent_name = "fake_agent"

    def __init__(self, *, audit_logger=None, model="test-model", **_):
        self.audit_logger = audit_logger
        self.model = model

    def log_call(
        self,
        *,
        operating_mode,
        pipeline_stage,
        structured_input,
        parsed_response,
        source_id="",
        page_ids=None,
        candidate_ids=None,
        status="SUCCEEDED",
        retry_of_event_id="",
        error=None,
        request_id=None,
        attempt_number=1,
    ):
        if self.audit_logger is None:
            return ""
        return self.audit_logger.log_agent_call(
            request_id=request_id or f"FAKE-{self.agent_number}-{len(self.audit_logger.agent_io) + 1:04d}",
            attempt_number=attempt_number,
            status=status,
            agent_number=self.agent_number,
            agent_name=self.agent_name,
            operating_mode=operating_mode,
            pipeline_stage=pipeline_stage,
            agent_rule_version="2.6",
            model_name=self.model,
            model_configuration={"model": self.model, "offline_fake": True},
            instructions=f"Offline deterministic test double for Agent {self.agent_number}.",
            structured_input=structured_input,
            raw_response=parsed_response if status == "SUCCEEDED" else None,
            parsed_response=parsed_response if status == "SUCCEEDED" else None,
            validation_result={
                "schema_validation": "PASSED" if status == "SUCCEEDED" else "FAILED"
            },
            state_before={"status": "CALL_STARTED"},
            state_after={"status": "CALL_COMPLETED"},
            source_id=source_id,
            page_ids=page_ids or [],
            candidate_ids=candidate_ids or [],
            retry_of_event_id=retry_of_event_id,
            error=error,
        )


class FakeActionAgent(AuditedFakeAgent):
    agent_number = 1
    agent_name = "action_extraction"

    def run(self, *, chunk, source_filename, **_):
        actions = []
        rejections = []
        title = "Plan One" if source_filename == "one.pdf" else "Plan Two"
        for page in chunk.primary_units:
            if "establish" in page.text:
                actions.append(
                    ExtractedPolicyActionDraft(
                        domain=Domain.DATA,
                        policy_action="Establish farm-level emissions measurement",
                        instrument_type=InstrumentType.DATA_SYSTEM,
                        evidence_quote="The Ministry shall establish farm-level emissions measurement.",
                        page_or_section=page.locator,
                        source_unit_ids=[page.unit_id],
                        atomic_measure="farm-level emissions measurement system",
                        year="2026",
                        policy_document=title,
                        publisher="Ministry",
                        extraction_explanation="The operative provision establishes a data system.",
                        terminology_check_required=True,
                        source_term="farm-level emissions measurement",
                        source_language="en",
                        document_context_page_ids=[page.unit_id],
                        terminology_reference="farm-level emissions measurement",
                        semantic_relation=SemanticRelation.EXACT,
                        terminology_note="Same-document usage confirms the operative measurement term.",
                    )
                )
            if "historical conditions" in page.text:
                rejections.append(
                    CandidateRejectionRecord(
                        candidate_type=CandidateType.ACTION,
                        evidence_quote="This document describes historical conditions only.",
                        page_or_section=page.locator,
                        source_unit_ids=[page.unit_id],
                        rejection_code=ErrorCode.BACKGROUND_ONLY,
                        explanation="Background narrative is not an operative policy action.",
                    )
                )
        output = ChunkActionExtractionOutput(
            completion=completion(chunk),
            actions=actions,
            rejected_candidates=rejections,
        )
        request_id = f"FAKE-1-RETRY-{chunk.chunk_id}"
        failed_event_id = self.log_call(
            operating_mode="SYSTEMATIC_CANDIDATE_SEARCH",
            pipeline_stage="agent_1_action_extraction",
            structured_input={"chunk": chunk, "source_filename": source_filename},
            parsed_response=None,
            source_id=chunk.source_id,
            page_ids=chunk.primary_unit_ids,
            status="FAILED",
            request_id=request_id,
            attempt_number=1,
            error={
                "type": "OfflineRetryFixture",
                "message": "Synthetic transient failure used to verify retry preservation.",
            },
        )
        self.log_call(
            operating_mode="SYSTEMATIC_CANDIDATE_SEARCH",
            pipeline_stage="agent_1_action_extraction",
            structured_input={"chunk": chunk, "source_filename": source_filename},
            parsed_response=output,
            source_id=chunk.source_id,
            page_ids=chunk.primary_unit_ids,
            retry_of_event_id=failed_event_id,
            request_id=request_id,
            attempt_number=2,
        )
        return output


class FakeTargetAgent(AuditedFakeAgent):
    agent_number = 2
    agent_name = "target_extraction"

    def run(self, *, chunk, source_filename, **_):
        targets = []
        title = "Plan One" if source_filename == "one.pdf" else "Plan Two"
        for page in chunk.primary_units:
            if "320000 m3" in page.text:
                targets.append(
                    ExtractedPolicyTargetDraft(
                        domain=Domain.SOIL_WATER,
                        target_description="Construct gully-correction structures",
                        target="Construct 320000 m3",
                        target_numeric_value=320000,
                        units="m3",
                        evidence_quote=(
                            "Construct 320000 m3 of gully-correction structures by 2012."
                        ),
                        page_or_section=page.locator,
                        source_unit_ids=[page.unit_id],
                        atomic_measure="gully-correction structure volume",
                        by_when="2012",
                        target_context=TargetContext.ABSOLUTE_INCREASE_TARGET,
                        year="2007",
                        policy_document=title,
                        publisher="HCEFLCD",
                    )
                )
            elif "30 percent" in page.text:
                targets.append(
                    ExtractedPolicyTargetDraft(
                        domain=Domain.DATA,
                        target_description="Increase measurement coverage",
                        target="Increase to 30 percent",
                        target_numeric_value=30,
                        units="percent",
                        evidence_quote="Increase measurement coverage to 30 percent by 2030.",
                        page_or_section=page.locator,
                        source_unit_ids=[page.unit_id],
                        atomic_measure="measurement coverage endpoint",
                        by_when="2030",
                        target_context=TargetContext.ABSOLUTE_INCREASE_TARGET,
                        year="2026",
                        policy_document=title,
                        publisher="Ministry",
                    )
                )
        output = ChunkTargetExtractionOutput(completion=completion(chunk), targets=targets)
        self.log_call(
            operating_mode="SYSTEMATIC_CANDIDATE_SEARCH",
            pipeline_stage="agent_2_target_extraction",
            structured_input={"chunk": chunk, "source_filename": source_filename},
            parsed_response=output,
            source_id=chunk.source_id,
            page_ids=chunk.primary_unit_ids,
        )
        return output


class FailingActionAgent(AuditedFakeAgent):
    agent_number = 1
    agent_name = "action_extraction"

    def run(self, **_):
        raise RuntimeError("Synthetic model-output validation failure")


def option(number="0A"):
    return RoadmapOptionAssessment(
        roadmap_action_number=number,
        intervention_match=True,
        object_match=True,
        outcome_match=True,
        actor_or_beneficiary_match=True,
        scale_match=True,
        mechanism_match=True,
        mandatory_qualifiers_match=True,
        disqualifier_triggered=False,
        stronger_candidate_exists=False,
        assessment="All required criteria match.",
    )


class FakeActionMatcher(AuditedFakeAgent):
    agent_number = 3
    agent_name = "action_matching"

    def run(self, *, candidates, **_):
        output = [
            ActionMatchDecision(
                candidate_id=item.candidate_id,
                outcome=MatchOutcome.HIGH,
                roadmap_action_number="0A",
                evaluated_options=[option()],
                explanation="Full action criteria match.",
            )
            for item in candidates
        ]
        self.log_call(
            operating_mode="ACTION_MATCHING",
            pipeline_stage="agent_3_action_matching",
            structured_input={"candidates": candidates},
            parsed_response=output,
            source_id=candidates[0].source_id if candidates else "",
            candidate_ids=[item.candidate_id for item in candidates],
        )
        return output


class UnsuppliedActionMatcher(AuditedFakeAgent):
    agent_number = 3
    agent_name = "action_matching"

    def run(self, *, candidates, **_):
        return [
            ActionMatchDecision(
                candidate_id=item.candidate_id,
                outcome=MatchOutcome.LOW,
                roadmap_action_number="5C",
                evaluated_options=[option("5C")],
                explanation="Canonical 5C is stronger than the advisory shortlist.",
            )
            for item in candidates
        ]

    def rematch_with_expanded_options(
        self,
        *,
        candidate,
        expanded_roadmap_options,
        required_evaluation_numbers,
        **_,
    ):
        assert required_evaluation_numbers == ["5C"]
        assert {item["roadmap_action_number"] for item in expanded_roadmap_options} == {
            "0A",
            "5C",
        }
        return ActionMatchDecision(
            candidate_id=candidate.candidate_id,
            outcome=MatchOutcome.LOW,
            roadmap_action_number="5C",
            evaluated_options=[option("5C"), option("0A")],
            explanation="The criteria-supplied rerun confirms canonical Action 5C.",
        )


class InvalidActionMatcher(UnsuppliedActionMatcher):
    def run(self, *, candidates, **_):
        return [
            ActionMatchDecision(
                candidate_id=item.candidate_id,
                outcome=MatchOutcome.LOW,
                roadmap_action_number="99Z",
                evaluated_options=[option("99Z")],
                explanation="Synthetic invalid Roadmap Action.",
            )
            for item in candidates
        ]

    def rematch_with_expanded_options(self, **_):
        raise AssertionError("A noncanonical Action must not trigger a rerun")


class ExcludingActionMatcher(AuditedFakeAgent):
    agent_number = 3
    agent_name = "action_matching"

    def run(self, *, candidates, **_):
        excluded_option = option().model_copy(
            update={
                "object_match": False,
                "failure_codes": [ErrorCode.WRONG_OBJECT],
                "assessment": "The supplied Roadmap option has the wrong object.",
            }
        )
        output = [
            ActionMatchDecision(
                candidate_id=item.candidate_id,
                outcome=MatchOutcome.EXCLUDE,
                evaluated_options=[excluded_option],
                explanation="No supplied Roadmap Action meets the complete criteria.",
            )
            for item in candidates
        ]
        self.log_call(
            operating_mode="ACTION_MATCHING",
            pipeline_stage="agent_3_action_matching",
            structured_input={"candidates": candidates},
            parsed_response=output,
            source_id=candidates[0].source_id if candidates else "",
            candidate_ids=[item.candidate_id for item in candidates],
        )
        return output


class FakeTargetMatcher(AuditedFakeAgent):
    agent_number = 4
    agent_name = "target_matching"

    def run(self, *, candidates, **_):
        output = [
            TargetMatchDecision(
                candidate_id=item.candidate_id,
                outcome=MatchOutcome.HIGH,
                roadmap_action_number="0A",
                evaluated_options=[option()],
                explanation="Full target criteria match.",
            )
            for item in candidates
        ]
        self.log_call(
            operating_mode="TARGET_MATCHING",
            pipeline_stage="agent_4_target_matching",
            structured_input={"candidates": candidates},
            parsed_response=output,
            source_id=candidates[0].source_id if candidates else "",
            candidate_ids=[item.candidate_id for item in candidates],
        )
        return output


class UnsuppliedTargetMatcher(AuditedFakeAgent):
    """Return a plausible canonical Action that was absent from the shortlist."""

    agent_number = 4
    agent_name = "target_matching"

    def run(self, *, candidates, **_):
        output = [
            TargetMatchDecision(
                candidate_id=item.candidate_id,
                outcome=MatchOutcome.LOW,
                roadmap_action_number="6E",
                evaluated_options=[option("6E")],
                explanation=(
                    "Synthetic non-compliant match used to verify the shortlist "
                    "controller."
                ),
            )
            for item in candidates
        ]
        self.log_call(
            operating_mode="TARGET_MATCHING",
            pipeline_stage="agent_4_target_matching",
            structured_input={"candidates": candidates},
            parsed_response=output,
            source_id=candidates[0].source_id if candidates else "",
            candidate_ids=[item.candidate_id for item in candidates],
        )
        return output

    def rematch_with_expanded_options(
        self,
        *,
        candidate,
        original_roadmap_options,
        expanded_roadmap_options,
        required_evaluation_numbers,
        **_,
    ):
        assert [
            item["roadmap_action_number"] for item in original_roadmap_options
        ] == ["6D", "9H", "6I"]
        assert required_evaluation_numbers == ["6E"]
        assert [
            item["roadmap_action_number"] for item in expanded_roadmap_options
        ] == ["6D", "9H", "6I", "6E"]
        return TargetMatchDecision(
            candidate_id=candidate.candidate_id,
            outcome=MatchOutcome.LOW,
            roadmap_action_number="6E",
            evaluated_options=[option("6E"), option("6D"), option("6I")],
            explanation="The criteria-supplied rerun confirms canonical Action 6E.",
        )


class SecondOutsideTargetMatcher(UnsuppliedTargetMatcher):
    def rematch_with_expanded_options(self, *, candidate, **_):
        return TargetMatchDecision(
            candidate_id=candidate.candidate_id,
            outcome=MatchOutcome.LOW,
            roadmap_action_number="5C",
            evaluated_options=[option("5C"), option("6E")],
            explanation="The controlled rerun improperly introduced another Action.",
        )


class UnsuppliedSecondaryTargetMatcher(AuditedFakeAgent):
    agent_number = 4
    agent_name = "target_matching"

    def run(self, *, candidates, **_):
        return [
            TargetMatchDecision(
                candidate_id=item.candidate_id,
                outcome=MatchOutcome.MEDIUM,
                roadmap_action_number="0A",
                second_roadmap_action_number="5C",
                evaluated_options=[option("0A"), option("5C")],
                explanation="The target supports primary 0A and secondary 5C.",
            )
            for item in candidates
        ]

    def rematch_with_expanded_options(
        self,
        *,
        candidate,
        required_evaluation_numbers,
        **_,
    ):
        assert required_evaluation_numbers == ["5C"]
        return TargetMatchDecision(
            candidate_id=candidate.candidate_id,
            outcome=MatchOutcome.MEDIUM,
            roadmap_action_number="0A",
            second_roadmap_action_number="5C",
            evaluated_options=[option("0A"), option("5C")],
            explanation="The expanded rerun confirms both controlled linkages.",
        )


class FailingTargetMatcher(AuditedFakeAgent):
    agent_number = 4
    agent_name = "target_matching"

    def run(self, **_):
        raise RuntimeError("Synthetic Agent 4 matching failure")


class FakeValidator(AuditedFakeAgent):
    agent_number = 5
    agent_name = "adversarial_validation"

    def validate_mappings(self, *, candidates, **_):
        decisions = []
        for item in candidates:
            initial = item["initial_match_decision"]
            excluded = initial["outcome"] == MatchOutcome.EXCLUDE.value
            decisions.append(
                MappingValidationDecision(
                    candidate_id=item["candidate_id"],
                    candidate_type=CandidateType(item["candidate_type"]),
                    decision=(
                        ReviewDecision.REJECT if excluded else ReviewDecision.APPROVE
                    ),
                    validated_outcome=MatchOutcome(initial["outcome"]),
                    roadmap_action_number=initial["roadmap_action_number"],
                    second_roadmap_action_number=initial.get(
                        "second_roadmap_action_number"
                    ),
                    error_codes=(
                        [ErrorCode.HUMAN_REVIEW_REQUIRED] if excluded else []
                    ),
                    explanation="Adversarial mapping gates pass.",
                )
            )
        self.log_call(
            operating_mode="MAPPING_VALIDATION",
            pipeline_stage="agent_5_mapping_validation",
            structured_input={"candidates": candidates},
            parsed_response=decisions,
            source_id=candidates[0]["source_id"] if candidates else "",
            candidate_ids=[item["candidate_id"] for item in candidates],
        )
        return decisions

    def omission_audit(self, *, chunk, coverage_evidence, **_):
        assert coverage_evidence["expected_page_ids"]
        assert coverage_evidence["agent_1_action_extraction"]["hard_gate_passed"]
        assert coverage_evidence["agent_2_target_extraction"]["hard_gate_passed"]
        output = OmissionAuditOutput(
            completion=completion(chunk),
            challenge_complete=True,
            audit_explanation="All assigned pages were compared with the ledger.",
        )
        self.log_call(
            operating_mode="OMISSION_AUDIT",
            pipeline_stage="agent_5_omission_audit",
            structured_input={"chunk": chunk},
            parsed_response=output,
            source_id=chunk.source_id,
            page_ids=chunk.primary_unit_ids,
        )
        return output

    def zero_row_challenge(self, *, chunk, coverage_evidence, **_):
        assert coverage_evidence["expected_page_ids"]
        assert coverage_evidence["agent_1_action_extraction"]["hard_gate_passed"]
        assert coverage_evidence["agent_2_target_extraction"]["hard_gate_passed"]
        output = ZeroRowChallengeOutput(
            completion=completion(chunk),
            challenge_complete=True,
            zero_row_closeable=True,
            audit_explanation="All pages were rechecked; no qualifying provision exists.",
        )
        self.log_call(
            operating_mode="ZERO_ROW_CHALLENGE",
            pipeline_stage="agent_5_zero_row_challenge",
            structured_input={"chunk": chunk},
            parsed_response=output,
            source_id=chunk.source_id,
            page_ids=chunk.primary_unit_ids,
        )
        return output


class ConflictArbitrationValidator(FakeValidator):
    """Deterministic Agent 5 conflict and final-arbitration test double."""

    conflict_candidate_type = CandidateType.ACTION
    first_outcome = MatchOutcome.MEDIUM
    first_primary = "5C"
    first_secondary = None
    arbitration_selected_position = ConflictArbitrationPosition.AGENT_5
    arbitration_outcome = MatchOutcome.MEDIUM
    arbitration_primary = "5C"
    arbitration_secondary = None

    def validate_mappings(self, *, candidates, **_):
        decisions = []
        for item in candidates:
            candidate_type = CandidateType(item["candidate_type"])
            initial = item["initial_match_decision"]
            if candidate_type == self.conflict_candidate_type:
                decisions.append(
                    MappingValidationDecision(
                        candidate_id=item["candidate_id"],
                        candidate_type=candidate_type,
                        decision=(
                            ReviewDecision.REJECT
                            if self.first_outcome == MatchOutcome.EXCLUDE
                            else ReviewDecision.REVISE
                        ),
                        validated_outcome=self.first_outcome,
                        roadmap_action_number=self.first_primary,
                        second_roadmap_action_number=self.first_secondary,
                        error_codes=(
                            [ErrorCode.WRONG_OBJECT]
                            if self.first_outcome == MatchOutcome.EXCLUDE
                            else [ErrorCode.BETTER_ACTION_EXISTS]
                        ),
                        explanation="Agent 5's first decision selected its controlled position.",
                    )
                )
            else:
                excluded = initial["outcome"] == MatchOutcome.EXCLUDE.value
                decisions.append(
                    MappingValidationDecision(
                        candidate_id=item["candidate_id"],
                        candidate_type=candidate_type,
                        decision=(
                            ReviewDecision.REJECT
                            if excluded
                            else ReviewDecision.APPROVE
                        ),
                        validated_outcome=MatchOutcome(initial["outcome"]),
                        roadmap_action_number=initial["roadmap_action_number"],
                        second_roadmap_action_number=initial.get(
                            "second_roadmap_action_number"
                        ),
                        error_codes=(
                            [ErrorCode.HUMAN_REVIEW_REQUIRED] if excluded else []
                        ),
                        explanation="Adversarial mapping gates pass.",
                    )
                )
        self.log_call(
            operating_mode="MAPPING_VALIDATION",
            pipeline_stage="agent_5_mapping_validation",
            structured_input={"candidates": candidates},
            parsed_response=decisions,
            source_id=candidates[0]["source_id"] if candidates else "",
            candidate_ids=[item["candidate_id"] for item in candidates],
        )
        return decisions

    def revalidate_mapping_with_expanded_options(
        self,
        *,
        source_id,
        candidate,
        first_validation_decision,
        required_evaluation_numbers,
        expanded_roadmap_options,
        **_,
    ):
        decision = MappingValidationDecision.model_validate(
            first_validation_decision
        )
        output = MappingShortlistRevalidationOutput(
            evaluated_roadmap_action_numbers=required_evaluation_numbers,
            decision=decision,
        )
        self.log_call(
            operating_mode="CONTROLLED_SHORTLIST_REVALIDATION",
            pipeline_stage="agent_5_shortlist_revalidation",
            structured_input={
                "candidate": candidate,
                "required_evaluation_numbers": required_evaluation_numbers,
                "expanded_roadmap_options": expanded_roadmap_options,
            },
            parsed_response=output,
            source_id=source_id,
            page_ids=candidate.get("source_unit_ids", []),
            candidate_ids=[candidate["candidate_id"]],
        )
        return output

    def arbitrate_mapping_conflict(
        self,
        *,
        source_id,
        candidate,
        original_match_decision,
        first_validation_decision,
        original_roadmap_criteria,
        agent5_roadmap_criteria,
        **_,
    ):
        decision = MappingConflictArbitrationDecision(
            candidate_id=candidate["candidate_id"],
            candidate_type=CandidateType(candidate["candidate_type"]),
            selected_position=self.arbitration_selected_position,
            validated_outcome=self.arbitration_outcome,
            roadmap_action_number=self.arbitration_primary,
            second_roadmap_action_number=self.arbitration_secondary,
            explanation="Deterministic final arbitration fixture.",
        )
        self.log_call(
            operating_mode="FINAL_CONFLICT_ARBITRATION",
            pipeline_stage="agent_5_final_conflict_arbitration",
            structured_input={
                "candidate": candidate,
                "original_agents_3_4_decision": original_match_decision,
                "agent_5_first_validation_decision": first_validation_decision,
                "authoritative_roadmap_criteria": {
                    "agents_3_4": original_roadmap_criteria,
                    "agent_5": agent5_roadmap_criteria,
                },
            },
            parsed_response=decision,
            source_id=source_id,
            page_ids=candidate.get("source_unit_ids", []),
            candidate_ids=[candidate["candidate_id"]],
        )
        return decision


class Agents34PositionValidator(ConflictArbitrationValidator):
    arbitration_selected_position = ConflictArbitrationPosition.AGENTS_3_4
    arbitration_outcome = MatchOutcome.HIGH
    arbitration_primary = "0A"


class Agent5PositionValidator(ConflictArbitrationValidator):
    pass


class NeitherPositionValidator(ConflictArbitrationValidator):
    arbitration_selected_position = ConflictArbitrationPosition.NEITHER
    arbitration_outcome = MatchOutcome.EXCLUDE
    arbitration_primary = None


class ThirdActionArbitrationValidator(ConflictArbitrationValidator):
    arbitration_primary = "5D"


class OriginalExcludePositionValidator(ConflictArbitrationValidator):
    arbitration_selected_position = ConflictArbitrationPosition.AGENTS_3_4
    arbitration_outcome = MatchOutcome.EXCLUDE
    arbitration_primary = None


class Agent5ExcludePositionValidator(ConflictArbitrationValidator):
    first_outcome = MatchOutcome.EXCLUDE
    first_primary = None
    arbitration_selected_position = ConflictArbitrationPosition.AGENT_5
    arbitration_outcome = MatchOutcome.EXCLUDE
    arbitration_primary = None


class TargetSecondaryMismatchValidator(ConflictArbitrationValidator):
    conflict_candidate_type = CandidateType.TARGET
    first_primary = "5C"
    first_secondary = "5D"
    arbitration_primary = "5C"
    arbitration_secondary = None


class TargetAgent5PositionValidator(ConflictArbitrationValidator):
    conflict_candidate_type = CandidateType.TARGET


class InvalidAgent5Validator(ConflictArbitrationValidator):
    first_primary = "99Z"


class SecondOutsideAgent5Validator(ConflictArbitrationValidator):
    def revalidate_mapping_with_expanded_options(
        self,
        *,
        candidate,
        required_evaluation_numbers,
        **_,
    ):
        return MappingShortlistRevalidationOutput(
            evaluated_roadmap_action_numbers=required_evaluation_numbers,
            decision=MappingValidationDecision(
                candidate_id=candidate["candidate_id"],
                candidate_type=CandidateType(candidate["candidate_type"]),
                decision=ReviewDecision.REVISE,
                validated_outcome=MatchOutcome.LOW,
                roadmap_action_number="5D",
                error_codes=[ErrorCode.BETTER_ACTION_EXISTS],
                explanation="The rerun improperly introduced a second outside Action.",
            ),
        )


class AlignmentOnlyValidator(FakeValidator):
    def validate_mappings(self, *, candidates, **_):
        decisions = []
        for item in candidates:
            initial = item["initial_match_decision"]
            outcome = (
                MatchOutcome.MEDIUM
                if item["candidate_type"] == CandidateType.ACTION.value
                else MatchOutcome(initial["outcome"])
            )
            decisions.append(
                MappingValidationDecision(
                    candidate_id=item["candidate_id"],
                    candidate_type=CandidateType(item["candidate_type"]),
                    decision=ReviewDecision.REVISE,
                    validated_outcome=outcome,
                    roadmap_action_number=initial["roadmap_action_number"],
                    second_roadmap_action_number=initial.get(
                        "second_roadmap_action_number"
                    ),
                    explanation="Agent 5 revised alignment without changing linkages.",
                )
            )
        self.log_call(
            operating_mode="MAPPING_VALIDATION",
            pipeline_stage="agent_5_mapping_validation",
            structured_input={"candidates": candidates},
            parsed_response=decisions,
            source_id=candidates[0]["source_id"] if candidates else "",
            candidate_ids=[item["candidate_id"] for item in candidates],
        )
        return decisions


class UnresolvedRevisionValidator(FakeValidator):
    """Try to include an action while acknowledging uncorrected row defects."""

    def validate_mappings(self, *, candidates, **_):
        decisions = []
        for item in candidates:
            initial = item["initial_match_decision"]
            is_action = item["candidate_type"] == CandidateType.ACTION.value
            decisions.append(
                MappingValidationDecision(
                    candidate_id=item["candidate_id"],
                    candidate_type=CandidateType(item["candidate_type"]),
                    decision=(
                        ReviewDecision.REVISE if is_action else ReviewDecision.APPROVE
                    ),
                    validated_outcome=MatchOutcome(initial["outcome"]),
                    roadmap_action_number=initial["roadmap_action_number"],
                    second_roadmap_action_number=initial.get(
                        "second_roadmap_action_number"
                    ),
                    error_codes=(
                        [ErrorCode.INCOMPLETE_EVIDENCE, ErrorCode.WRONG_INSTRUMENT]
                        if is_action
                        else []
                    ),
                    explanation=(
                        "The action could match only after its evidence and instrument "
                        "fields are corrected."
                        if is_action
                        else "Adversarial mapping gates pass."
                    ),
                )
            )
        self.log_call(
            operating_mode="MAPPING_VALIDATION",
            pipeline_stage="agent_5_mapping_validation",
            structured_input={"candidates": candidates},
            parsed_response=decisions,
            source_id=candidates[0]["source_id"] if candidates else "",
            candidate_ids=[item["candidate_id"] for item in candidates],
        )
        return decisions


def write_pdf(path: Path, pages: list[str]) -> None:
    document = pymupdf.open()
    for text in pages:
        page = document.new_page()
        page.insert_text((72, 72), text, fontsize=11)
    document.save(path)
    document.close()


def test_pipeline_keeps_every_document_and_closes_zero_rows(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(orchestrator, "PolicyActionExtractionAgent", FakeActionAgent)
    monkeypatch.setattr(orchestrator, "PolicyTargetExtractionAgent", FakeTargetAgent)
    monkeypatch.setattr(orchestrator, "PolicyActionMatchingAgent", FakeActionMatcher)
    monkeypatch.setattr(orchestrator, "PolicyTargetMatchingAgent", FakeTargetMatcher)
    monkeypatch.setattr(orchestrator, "ResultValidationAgent", FakeValidator)
    monkeypatch.setattr(
        orchestrator,
        "retrieve_roadmap_options",
        lambda **_: [roadmap_by_number()["0A"]],
    )

    first = tmp_path / "one.pdf"
    second = tmp_path / "two.pdf"
    write_pdf(
        first,
        [
            "The Ministry shall establish farm-level emissions measurement.",
            "Increase measurement coverage to 30 percent by 2030.",
        ],
    )
    write_pdf(second, ["This document describes historical conditions only."])

    result = orchestrator.FiveAgentPolicyMappingPipeline(
        api_key="test-key"
    ).process_documents(policy_files=[first, second], country="Brazil")

    assert result.audit_report.complete_export, [
        (item.source_id, item.failure_reason) for item in result.audit_report.manifest
    ]
    assert len(result.audit_report.manifest) == 2
    by_id = {item.source_id: item for item in result.audit_report.manifest}
    assert by_id["D001"].final_disposition == FinalDisposition.INCLUDED_ORIGINAL
    assert by_id["D002"].final_disposition == FinalDisposition.REVIEWED_ZERO
    assert by_id["D001"].omission_audit_complete
    assert by_id["D002"].omission_audit_complete
    assert by_id["D002"].zero_row_challenge_complete
    assert by_id["D001"].action_processed_page_ids == ["D001-P001", "D001-P002"]
    assert by_id["D001"].target_processed_page_ids == ["D001-P001", "D001-P002"]
    assert len(result.policy_actions) == 1
    assert len(result.policy_targets) == 1

    agent_numbers = {
        item["agent_number"] for item in result.system_audit_log["agent_io"]
    }
    assert agent_numbers == {1, 2, 3, 4, 5}
    assert any(
        item["operating_mode"] == "ZERO_ROW_CHALLENGE"
        for item in result.system_audit_log["agent_io"]
    )
    failed_attempts = [
        item for item in result.system_audit_log["agent_io"] if item["status"] == "FAILED"
    ]
    assert failed_attempts
    assert any(
        item["retry_of_event_id"] == failed_attempts[0]["event_id"]
        for item in result.system_audit_log["agent_io"]
        if item["status"] == "SUCCEEDED"
    )
    assert result.system_audit_log["terminology_log"]
    assert any(
        item["change_type"] == "REJECTED"
        for item in result.system_audit_log["candidate_history"]
    )
    assert any(
        item["final_workbook_row_id"] == "Policy Actions!2"
        for item in result.system_audit_log["reconciliation"]
    )
    agent_candidate_transitions = [
        item
        for item in result.system_audit_log["candidate_history"]
        if item["changed_by"].startswith("Agent ")
    ]
    assert agent_candidate_transitions
    assert all(item["interaction_event_id"] for item in agent_candidate_transitions)

    analytical_before = build_policy_mapping_workbook(
        result.model_copy(update={"system_audit_log": {}})
    )
    artifacts = create_export_artifacts(
        result,
        output_directory=tmp_path / "exports",
        version=1,
    )
    analytical_after = artifacts.workbook_bytes

    def workbook_values(content):
        workbook = load_workbook(BytesIO(content), read_only=True, data_only=False)
        try:
            return {
                sheet.title: list(sheet.iter_rows(values_only=True))
                for sheet in workbook.worksheets
            }
        finally:
            workbook.close()

    assert workbook_values(analytical_before) == workbook_values(analytical_after)
    counts = validate_system_log_workbook(
        tmp_path / "exports" / artifacts.system_log_filename
    )
    assert counts["agent_calls"] == len(result.system_audit_log["agent_io"])


def run_conflict_fixture(
    monkeypatch,
    tmp_path: Path,
    *,
    validator_class,
    action_matcher_class=FakeActionMatcher,
    target_matcher_class=FakeTargetMatcher,
    retrieved_numbers=("0A",),
    pages=None,
):
    monkeypatch.setattr(orchestrator, "PolicyActionExtractionAgent", FakeActionAgent)
    monkeypatch.setattr(orchestrator, "PolicyTargetExtractionAgent", FakeTargetAgent)
    monkeypatch.setattr(
        orchestrator,
        "PolicyActionMatchingAgent",
        action_matcher_class,
    )
    monkeypatch.setattr(
        orchestrator,
        "PolicyTargetMatchingAgent",
        target_matcher_class,
    )
    monkeypatch.setattr(
        orchestrator,
        "ResultValidationAgent",
        validator_class,
    )
    monkeypatch.setattr(
        orchestrator,
        "retrieve_roadmap_options",
        lambda **_: [
            roadmap_by_number()[number] for number in retrieved_numbers
        ],
    )

    source = tmp_path / "one.pdf"
    write_pdf(
        source,
        pages or [
            "The Ministry shall establish farm-level emissions measurement.",
            "Increase measurement coverage to 30 percent by 2030.",
        ],
    )

    result = orchestrator.FiveAgentPolicyMappingPipeline(
        api_key="test-key"
    ).process_documents(policy_files=[source], country="Morocco")
    return result


def event_rows(result, event_type):
    return [
        item
        for item in result.system_audit_log["events"]
        if item["event_type"] == event_type
    ]


def test_final_arbitration_selects_complete_agents_3_4_position(
    monkeypatch,
    tmp_path: Path,
):
    result = run_conflict_fixture(
        monkeypatch,
        tmp_path,
        validator_class=Agents34PositionValidator,
    )

    assert result.audit_report.complete_export
    assert result.policy_actions[0].links_to_which_Roadmap_Action_number == "0A"
    assert len(event_rows(result, "AGENT5_ARBITRATION_AGENTS_3_4_SELECTED")) == 1
    arbitration_calls = [
        item
        for item in result.system_audit_log["agent_io"]
        if item["operating_mode"] == "FINAL_CONFLICT_ARBITRATION"
    ]
    assert len(arbitration_calls) == 1


def test_final_arbitration_selects_complete_agent5_first_position(
    monkeypatch,
    tmp_path: Path,
):
    result = run_conflict_fixture(
        monkeypatch,
        tmp_path,
        validator_class=Agent5PositionValidator,
    )

    assert result.audit_report.complete_export
    assert result.policy_actions[0].links_to_which_Roadmap_Action_number == "5C"
    expansions = event_rows(result, "ROADMAP_SHORTLIST_EXPANDED")
    assert len(expansions) == 1
    expansion_payload = json.loads(expansions[0]["payload_json"])
    assert expansion_payload["outside_shortlist_action_proposed"] == ["5C"]
    assert expansion_payload["complete_criteria_added"][0][
        "roadmap_action_number"
    ] == "5C"
    assert expansion_payload["rerun_attempt_number"] == 2
    assert expansion_payload["final_candidate_disposition"] == (
        "AGENT5_REVALIDATION_ACCEPTED"
    )
    revalidation_calls = [
        item
        for item in result.system_audit_log["agent_io"]
        if item["pipeline_stage"] == "agent_5_shortlist_revalidation"
    ]
    assert len(revalidation_calls) == 1
    assert len(event_rows(result, "AGENT5_ARBITRATION_AGENT5_SELECTED")) == 1
    arbitration_calls = [
        item
        for item in result.system_audit_log["agent_io"]
        if item["operating_mode"] == "FINAL_CONFLICT_ARBITRATION"
    ]
    assert len(arbitration_calls) == 1


def test_invalid_agent5_action_routes_only_candidate_to_human_review(
    monkeypatch,
    tmp_path: Path,
):
    result = run_conflict_fixture(
        monkeypatch,
        tmp_path,
        validator_class=InvalidAgent5Validator,
    )

    assert result.audit_report.complete_export
    assert result.policy_actions == []
    assert len(result.policy_targets) == 1
    invalid_events = event_rows(result, "INVALID_ROADMAP_ACTION_REJECTED")
    assert len(invalid_events) == 1
    payload = json.loads(invalid_events[0]["payload_json"])
    assert payload["outside_shortlist_action_proposed"] == ["99Z"]
    assert payload["canonical"] is False
    assert payload["final_candidate_disposition"] == "HUMAN_REVIEW_REQUIRED"
    assert event_rows(result, "AGENT5_CONFLICT_DETECTED") == []


def test_agent5_second_outside_action_on_revalidation_does_not_loop(
    monkeypatch,
    tmp_path: Path,
):
    result = run_conflict_fixture(
        monkeypatch,
        tmp_path,
        validator_class=SecondOutsideAgent5Validator,
    )

    assert result.audit_report.complete_export
    assert result.policy_actions == []
    assert len(result.policy_targets) == 1
    expansions = event_rows(result, "ROADMAP_SHORTLIST_EXPANDED")
    assert len(expansions) == 1
    payload = json.loads(expansions[0]["payload_json"])
    assert payload["outside_shortlist_action_proposed"] == ["5C"]
    assert payload["rerun_result"]["decision"]["roadmap_action_number"] == "5D"
    assert payload["final_candidate_disposition"] == "HUMAN_REVIEW_REQUIRED"
    assert event_rows(result, "AGENT5_CONFLICT_DETECTED") == []


def test_agent4_canonical_outside_shortlist_is_expanded_and_confirmed(
    monkeypatch,
    tmp_path: Path,
):
    result = run_conflict_fixture(
        monkeypatch,
        tmp_path,
        validator_class=FakeValidator,
        target_matcher_class=UnsuppliedTargetMatcher,
        retrieved_numbers=("6D", "9H", "6I"),
        pages=["Construct 320000 m3 of gully-correction structures by 2012."],
    )

    assert result.audit_report.complete_export
    assert len(result.policy_targets) == 1
    assert result.policy_targets[0].links_to_which_Roadmap_Action_number == "6E"
    assert result.audit_report.target_match_decisions[0].outcome == MatchOutcome.LOW
    expansions = event_rows(result, "ROADMAP_SHORTLIST_EXPANDED")
    assert len(expansions) == 1
    payload = json.loads(expansions[0]["payload_json"])
    assert [
        item["roadmap_action_number"]
        for item in payload["original_python_shortlist"]
    ] == ["6D", "9H", "6I"]
    assert payload["outside_shortlist_action_proposed"] == ["6E"]
    assert payload["canonical"] is True
    assert payload["complete_criteria_added"][0]["roadmap_action_number"] == "6E"
    assert payload["rerun_attempt_number"] == 2
    assert payload["rerun_result"]["roadmap_action_number"] == "6E"
    assert payload["final_candidate_disposition"] == "CANONICAL_ALTERNATIVE_CONFIRMED"
    assert payload["original_agent_decision"]["roadmap_action_number"] == "6E"
    assert payload["controlled_agent_decision"]["roadmap_action_number"] == "6E"
    assert event_rows(result, "AGENT5_CONFLICT_DETECTED") == []


def test_agent3_canonical_outside_shortlist_is_expanded_and_confirmed(
    monkeypatch,
    tmp_path: Path,
):
    result = run_conflict_fixture(
        monkeypatch,
        tmp_path,
        validator_class=FakeValidator,
        action_matcher_class=UnsuppliedActionMatcher,
        pages=["The Ministry shall establish farm-level emissions measurement."],
    )

    assert result.audit_report.complete_export
    assert result.policy_actions[0].links_to_which_Roadmap_Action_number == "5C"
    expansion = event_rows(result, "ROADMAP_SHORTLIST_EXPANDED")
    assert len(expansion) == 1
    payload = json.loads(expansion[0]["payload_json"])
    assert payload["outside_shortlist_action_proposed"] == ["5C"]
    assert payload["complete_criteria_added"][0]["roadmap_action_number"] == "5C"
    assert payload["rerun_attempt_number"] == 2
    assert payload["final_candidate_disposition"] == "CANONICAL_ALTERNATIVE_CONFIRMED"


def test_noncanonical_agent3_action_routes_only_candidate_to_human_review(
    monkeypatch,
    tmp_path: Path,
):
    result = run_conflict_fixture(
        monkeypatch,
        tmp_path,
        validator_class=FakeValidator,
        action_matcher_class=InvalidActionMatcher,
    )

    assert result.audit_report.complete_export
    assert result.policy_actions == []
    assert len(result.policy_targets) == 1
    invalid_events = event_rows(result, "INVALID_ROADMAP_ACTION_REJECTED")
    assert len(invalid_events) == 1
    payload = json.loads(invalid_events[0]["payload_json"])
    assert payload["outside_shortlist_action_proposed"] == ["99Z"]
    assert payload["canonical"] is False
    assert payload["rerun_attempt_number"] is None
    action = next(
        item
        for item in result.audit_report.candidate_ledger
        if item["candidate_id"].endswith("A00001")
    )
    assert action["validation_decision"]["validated_outcome"] == "EXCLUDE"
    assert "HUMAN_REVIEW_REQUIRED" in action["validation_decision"]["error_codes"]


def test_second_outside_action_on_controlled_rerun_does_not_loop(
    monkeypatch,
    tmp_path: Path,
):
    result = run_conflict_fixture(
        monkeypatch,
        tmp_path,
        validator_class=FakeValidator,
        target_matcher_class=SecondOutsideTargetMatcher,
        retrieved_numbers=("6D", "9H", "6I"),
        pages=["Construct 320000 m3 of gully-correction structures by 2012."],
    )

    assert result.audit_report.complete_export
    assert result.policy_targets == []
    expansions = event_rows(result, "ROADMAP_SHORTLIST_EXPANDED")
    assert len(expansions) == 1
    payload = json.loads(expansions[0]["payload_json"])
    assert payload["outside_shortlist_action_proposed"] == ["6E"]
    assert payload["rerun_result"]["roadmap_action_number"] == "5C"
    assert payload["final_candidate_disposition"] == "HUMAN_REVIEW_REQUIRED"
    target = result.audit_report.target_match_decisions[0]
    assert target.outcome == MatchOutcome.EXCLUDE
    assert ErrorCode.HUMAN_REVIEW_REQUIRED in target.evaluated_options[0].failure_codes


def test_agent4_expansion_controls_primary_and_secondary_linkages(
    monkeypatch,
    tmp_path: Path,
):
    result = run_conflict_fixture(
        monkeypatch,
        tmp_path,
        validator_class=FakeValidator,
        target_matcher_class=UnsuppliedSecondaryTargetMatcher,
        pages=["Increase measurement coverage to 30 percent by 2030."],
    )

    assert result.audit_report.complete_export
    assert len(result.policy_targets) == 1
    assert result.policy_targets[0].links_to_which_Roadmap_Action_number == "0A"
    assert result.policy_targets[0].second_Roadmap_Action_linkage == "5C"
    assert result.audit_report.target_match_decisions[0].roadmap_action_number == "0A"
    assert (
        result.audit_report.target_match_decisions[0].second_roadmap_action_number
        == "5C"
    )
    expansion = event_rows(result, "ROADMAP_SHORTLIST_EXPANDED")
    assert len(expansion) == 1
    payload = json.loads(expansion[0]["payload_json"])
    assert payload["outside_shortlist_action_proposed"] == ["5C"]


def test_normal_in_shortlist_decision_is_unchanged_and_not_expanded(
    monkeypatch,
    tmp_path: Path,
):
    result = run_conflict_fixture(
        monkeypatch,
        tmp_path,
        validator_class=FakeValidator,
    )

    assert result.audit_report.complete_export
    assert result.policy_actions[0].links_to_which_Roadmap_Action_number == "0A"
    assert result.policy_targets[0].links_to_which_Roadmap_Action_number == "0A"
    assert event_rows(result, "ROADMAP_SHORTLIST_EXPANDED") == []
    assert event_rows(result, "INVALID_ROADMAP_ACTION_REJECTED") == []


def test_final_arbitration_neither_routes_only_candidate_to_human_review(
    monkeypatch,
    tmp_path: Path,
):
    result = run_conflict_fixture(
        monkeypatch,
        tmp_path,
        validator_class=NeitherPositionValidator,
    )

    assert result.audit_report.complete_export
    assert result.policy_actions == []
    assert len(result.policy_targets) == 1
    action = next(
        item
        for item in result.audit_report.candidate_ledger
        if item["candidate_id"].endswith("A00001")
    )
    assert action["validation_decision"]["validated_outcome"] == "EXCLUDE"
    assert "HUMAN_REVIEW_REQUIRED" in action["validation_decision"]["error_codes"]
    assert len(event_rows(result, "AGENT5_ARBITRATION_NEITHER_SELECTED")) == 1


def test_final_arbitration_can_confirm_original_agents_3_4_exclude_position(
    monkeypatch,
    tmp_path: Path,
):
    result = run_conflict_fixture(
        monkeypatch,
        tmp_path,
        validator_class=OriginalExcludePositionValidator,
        action_matcher_class=ExcludingActionMatcher,
    )

    assert result.audit_report.complete_export
    assert result.policy_actions == []
    assert len(result.policy_targets) == 1
    resolution = event_rows(
        result,
        "AGENT5_ARBITRATION_AGENTS_3_4_SELECTED",
    )
    assert len(resolution) == 1
    payload = json.loads(resolution[0]["payload_json"])
    assert payload["controlled_positions"]["agents_3_4"]["outcome"] == "EXCLUDE"
    assert payload["resolved_validation_decision"]["validated_outcome"] == "EXCLUDE"


def test_final_arbitration_can_confirm_agent5_exclude_position(
    monkeypatch,
    tmp_path: Path,
):
    result = run_conflict_fixture(
        monkeypatch,
        tmp_path,
        validator_class=Agent5ExcludePositionValidator,
    )

    assert result.audit_report.complete_export
    assert result.policy_actions == []
    assert len(result.policy_targets) == 1
    resolution = event_rows(result, "AGENT5_ARBITRATION_AGENT5_SELECTED")
    assert len(resolution) == 1
    payload = json.loads(resolution[0]["payload_json"])
    assert payload["controlled_positions"]["agent_5"]["outcome"] == "EXCLUDE"
    assert payload["resolved_validation_decision"]["validated_outcome"] == "EXCLUDE"


def test_target_arbitration_compares_primary_and_secondary_linkages(
    monkeypatch,
    tmp_path: Path,
):
    result = run_conflict_fixture(
        monkeypatch,
        tmp_path,
        validator_class=TargetSecondaryMismatchValidator,
        pages=["Increase measurement coverage to 30 percent by 2030."],
    )

    assert result.audit_report.complete_export
    assert result.policy_targets == []
    target = next(
        item
        for item in result.audit_report.candidate_ledger
        if item["candidate_id"].endswith("T00001")
    )
    assert "HUMAN_REVIEW_REQUIRED" in target["validation_decision"]["error_codes"]
    assert len(event_rows(result, "AGENT5_ARBITRATION_NEITHER_SELECTED")) == 1


def test_final_arbitration_third_roadmap_action_routes_to_human_review(
    monkeypatch,
    tmp_path: Path,
):
    result = run_conflict_fixture(
        monkeypatch,
        tmp_path,
        validator_class=ThirdActionArbitrationValidator,
    )

    assert result.audit_report.complete_export
    assert result.policy_actions == []
    assert len(result.policy_targets) == 1
    action = next(
        item
        for item in result.audit_report.candidate_ledger
        if item["candidate_id"].endswith("A00001")
    )
    assert "HUMAN_REVIEW_REQUIRED" in action["validation_decision"]["error_codes"]
    resolution = event_rows(result, "AGENT5_ARBITRATION_NEITHER_SELECTED")
    assert len(resolution) == 1
    assert "third/unknown Roadmap Action" in json.loads(
        resolution[0]["payload_json"]
    )["resolved_validation_decision"]["explanation"]


def test_other_candidates_continue_after_one_arbitration_human_review_route(
    monkeypatch,
    tmp_path: Path,
):
    result = run_conflict_fixture(
        monkeypatch,
        tmp_path,
        validator_class=NeitherPositionValidator,
    )

    record = result.audit_report.manifest[0]
    assert result.audit_report.complete_export
    assert record.candidate_adjudication_complete
    assert record.omission_audit_complete
    assert len(result.policy_targets) == 1
    assert result.policy_targets[0].links_to_which_Roadmap_Action_number == "0A"


def test_conflict_arbitration_audit_preserves_all_decisions_and_criteria(
    monkeypatch,
    tmp_path: Path,
):
    result = run_conflict_fixture(
        monkeypatch,
        tmp_path,
        validator_class=Agent5PositionValidator,
    )

    assert len(event_rows(result, "AGENT5_CONFLICT_DETECTED")) == 1
    assert len(event_rows(result, "AGENT5_FINAL_ARBITRATION_REQUESTED")) == 1
    resolutions = event_rows(result, "AGENT5_ARBITRATION_AGENT5_SELECTED")
    assert len(resolutions) == 1
    payload = json.loads(resolutions[0]["payload_json"])
    assert payload["candidate_id"].endswith("A00001")
    assert payload["original_agents_3_4_decision"]["roadmap_action_number"] == "0A"
    assert payload["agent_5_first_validation_decision"]["roadmap_action_number"] == "5C"
    assert payload["final_arbitration_response"]["roadmap_action_number"] == "5C"
    assert {
        item["roadmap_action_number"]
        for item in payload["supplied_roadmap_criteria"]["agents_3_4"]
    } == {"0A"}
    assert {
        item["roadmap_action_number"]
        for item in payload["supplied_roadmap_criteria"]["agent_5"]
    } == {"5C"}
    assert payload["deterministic_disposition"] == "AGENT_5_POSITION_SELECTED"
    arbitration_calls = [
        item
        for item in result.system_audit_log["agent_io"]
        if item["operating_mode"] == "FINAL_CONFLICT_ARBITRATION"
    ]
    assert len(arbitration_calls) == 1


def test_alignment_only_revision_does_not_trigger_conflict_arbitration(
    monkeypatch,
    tmp_path: Path,
):
    result = run_conflict_fixture(
        monkeypatch,
        tmp_path,
        validator_class=AlignmentOnlyValidator,
    )

    assert result.audit_report.complete_export
    assert result.policy_actions[0].alignment_with_roadmap.value == "Medium"
    assert event_rows(result, "AGENT5_CONFLICT_DETECTED") == []
    assert not any(
        item["operating_mode"] == "FINAL_CONFLICT_ARBITRATION"
        for item in result.system_audit_log["agent_io"]
    )


def test_agent5_unresolved_row_revision_is_excluded_not_exported(
    monkeypatch,
    tmp_path: Path,
):
    monkeypatch.setattr(orchestrator, "PolicyActionExtractionAgent", FakeActionAgent)
    monkeypatch.setattr(orchestrator, "PolicyTargetExtractionAgent", FakeTargetAgent)
    monkeypatch.setattr(orchestrator, "PolicyActionMatchingAgent", FakeActionMatcher)
    monkeypatch.setattr(orchestrator, "PolicyTargetMatchingAgent", FakeTargetMatcher)
    monkeypatch.setattr(
        orchestrator,
        "ResultValidationAgent",
        UnresolvedRevisionValidator,
    )
    monkeypatch.setattr(
        orchestrator,
        "retrieve_roadmap_options",
        lambda **_: [roadmap_by_number()["0A"]],
    )

    source = tmp_path / "one.pdf"
    write_pdf(
        source,
        [
            "The Ministry shall establish farm-level emissions measurement.",
            "Increase measurement coverage to 30 percent by 2030.",
        ],
    )

    result = orchestrator.FiveAgentPolicyMappingPipeline(
        api_key="test-key"
    ).process_documents(policy_files=[source], country="Morocco")

    assert result.audit_report.complete_export
    assert result.policy_actions == []
    assert len(result.policy_targets) == 1
    downgrades = [
        item
        for item in result.system_audit_log["events"]
        if item["event_type"] == "UNRESOLVED_AGENT5_REVISION_DOWNGRADED"
    ]
    assert len(downgrades) == 1
    assert "INCOMPLETE_EVIDENCE" in downgrades[0]["payload_json"]
    assert "WRONG_INSTRUMENT" in downgrades[0]["payload_json"]


def test_model_output_failure_does_not_relabel_readable_pdf_as_unreadable(
    monkeypatch,
    tmp_path: Path,
):
    monkeypatch.setattr(orchestrator, "PolicyActionExtractionAgent", FailingActionAgent)
    monkeypatch.setattr(orchestrator, "PolicyTargetExtractionAgent", FakeTargetAgent)

    source = tmp_path / "readable.pdf"
    write_pdf(source, ["The Ministry shall establish an agricultural data system."])

    result = orchestrator.FiveAgentPolicyMappingPipeline(
        api_key="test-key"
    ).process_documents(policy_files=[source], country="Morocco")

    record = result.audit_report.manifest[0]
    review = result.audit_report.document_reviews[0]
    assert record.final_disposition == FinalDisposition.UNREADABLE
    assert record.accessibility_status == AccessibilityStatus.ACCESSIBLE
    assert review.accessibility_status == AccessibilityStatus.ACCESSIBLE
    assert "Synthetic model-output validation failure" in record.failure_reason


def test_matching_failure_preserves_candidates_and_does_not_claim_completion(
    monkeypatch,
    tmp_path: Path,
):
    monkeypatch.setattr(orchestrator, "PolicyActionExtractionAgent", FakeActionAgent)
    monkeypatch.setattr(orchestrator, "PolicyTargetExtractionAgent", FakeTargetAgent)
    monkeypatch.setattr(orchestrator, "PolicyActionMatchingAgent", FakeActionMatcher)
    monkeypatch.setattr(orchestrator, "PolicyTargetMatchingAgent", FailingTargetMatcher)

    source = tmp_path / "one.pdf"
    write_pdf(
        source,
        [
            "The Ministry shall establish farm-level emissions measurement.\n"
            "Increase measurement coverage to 30 percent by 2030."
        ],
    )

    result = orchestrator.FiveAgentPolicyMappingPipeline(
        api_key="test-key"
    ).process_documents(policy_files=[source], country="Morocco")

    record = result.audit_report.manifest[0]
    assert record.final_disposition == FinalDisposition.UNREADABLE
    assert record.accessibility_status == AccessibilityStatus.ACCESSIBLE
    assert DocumentState.MATCHING_COMPLETE not in {
        transition.to_state for transition in record.state_history
    }
    assert len(result.audit_report.candidate_ledger) == 2
    assert all(
        item["matching_decision"] is None
        and item["validation_decision"] is None
        for item in result.audit_report.candidate_ledger
    )
    assertions = {
        item.name: item.passed for item in result.audit_report.reconciliation_assertions
    }
    assert not assertions[
        "every substantively reviewable document completed candidate adjudication"
    ]
    assert not assertions[
        "every substantively reviewable document completed the mandatory omission audit"
    ]
    assert not assertions[
        "every Roadmap match decision has exactly one Agent 5 validation decision"
    ]
