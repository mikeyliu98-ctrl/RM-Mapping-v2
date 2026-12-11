import pytest
from pydantic import ValidationError

from orchestrator import _human_review_match_decision
from schemas import (
    ActionMatchDecision,
    CandidateType,
    ChunkCompletion,
    CompletionStatus,
    ConflictArbitrationPosition,
    Domain,
    ErrorCode,
    ExtractedPolicyActionDraft,
    ExtractedPolicyTargetDraft,
    ExtractionValidationDecision,
    InstrumentType,
    MappingConflictArbitrationDecision,
    MappingValidationDecision,
    MatchOutcome,
    OmissionAuditOutput,
    RoadmapOptionAssessment,
    ReviewDecision,
    TargetMatchDecision,
)


def test_rejected_extraction_requires_specific_error_code():
    with pytest.raises(ValidationError):
        ExtractionValidationDecision(
            candidate_id="D001-A00001",
            candidate_type=CandidateType.ACTION,
            decision=ReviewDecision.REJECT,
            explanation="Rejected without an auditable reason.",
        )


def test_excluded_mapping_requires_specific_error_code():
    with pytest.raises(ValidationError):
        MappingValidationDecision(
            candidate_id="D001-A00001",
            candidate_type=CandidateType.ACTION,
            decision=ReviewDecision.APPROVE,
            validated_outcome=MatchOutcome.EXCLUDE,
            explanation="Excluded without an auditable reason.",
        )


def test_auditable_excluded_mapping_is_valid():
    decision = MappingValidationDecision(
        candidate_id="D001-A00001",
        candidate_type=CandidateType.ACTION,
        decision=ReviewDecision.REJECT,
        validated_outcome=MatchOutcome.EXCLUDE,
        error_codes=[ErrorCode.WRONG_OBJECT],
        explanation="The policy measure acts on a different object.",
    )
    assert decision.error_codes == [ErrorCode.WRONG_OBJECT]


def test_mapping_validation_candidate_type_cannot_be_exclude():
    with pytest.raises(ValidationError):
        MappingValidationDecision(
            candidate_id="D001-T00001",
            candidate_type=CandidateType.EXCLUDE,
            decision=ReviewDecision.REJECT,
            validated_outcome=MatchOutcome.EXCLUDE,
            error_codes=[ErrorCode.WRONG_OBJECT],
            explanation="The candidate is excluded, but its immutable type is policy_target.",
        )


def test_excluded_arbitration_position_cannot_set_a_roadmap_action():
    with pytest.raises(ValidationError, match="must not set Roadmap Action"):
        MappingConflictArbitrationDecision(
            candidate_id="D001-A00001",
            candidate_type=CandidateType.ACTION,
            selected_position=ConflictArbitrationPosition.NEITHER,
            validated_outcome=MatchOutcome.EXCLUDE,
            roadmap_action_number="5C",
            explanation="Invalid excluded arbitration linkage.",
        )


def test_action_arbitration_position_cannot_set_a_secondary_linkage():
    with pytest.raises(ValidationError, match="cannot set a secondary"):
        MappingConflictArbitrationDecision(
            candidate_id="D001-A00001",
            candidate_type=CandidateType.ACTION,
            selected_position=ConflictArbitrationPosition.AGENT_5,
            validated_outcome=MatchOutcome.MEDIUM,
            roadmap_action_number="5C",
            second_roadmap_action_number="5D",
            explanation="Invalid action arbitration linkages.",
        )


def action_draft(**metadata):
    return ExtractedPolicyActionDraft(
        domain=Domain.DATA,
        policy_action="Establish a national agricultural data platform",
        instrument_type=InstrumentType.DATA_SYSTEM,
        evidence_quote="The Ministry shall establish a national agricultural data platform.",
        page_or_section="PDF p. 4",
        source_unit_ids=["D001-P004"],
        atomic_measure="national agricultural data platform",
        **metadata,
    )


def target_draft(**metadata):
    values = dict(
        domain=Domain.DATA,
        target_description="Increase agricultural data coverage",
        target="Increase agricultural data coverage to 30 percent",
        target_numeric_value=30,
        units="percent",
        evidence_quote="Increase agricultural data coverage to 30 percent by 2030.",
        page_or_section="PDF p. 5",
        source_unit_ids=["D001-P005"],
        atomic_measure="agricultural data coverage endpoint",
    )
    values.update(metadata)
    return ExtractedPolicyTargetDraft(**values)


@pytest.mark.parametrize(
    "missing_marker",
    [
        "not stated",
        "Not Established.",
        "unknown",
        "N/A",
        "null",
        "\u200bnot establis\u200bhed",
    ],
)
def test_missing_action_metadata_markers_become_blank(missing_marker):
    candidate = action_draft(
        year=missing_marker,
        policy_document=missing_marker,
        publisher=missing_marker,
    )
    assert candidate.year == ""
    assert candidate.policy_document == ""
    assert candidate.publisher == ""


def test_missing_target_dates_become_null_and_metadata_becomes_blank():
    candidate = target_draft(
        year="undated",
        policy_document=None,
        publisher="not provided",
        by_when="not available",
        baseline_year="\ufeffN/A",
    )
    assert candidate.year == ""
    assert candidate.policy_document == ""
    assert candidate.publisher == ""
    assert candidate.by_when is None
    assert candidate.baseline_year is None


@pytest.mark.parametrize("value", ["fin 2008", "à l’horizon 2012", "by 2030"])
def test_deadline_phrases_normalize_to_their_single_year(value):
    candidate = target_draft(by_when=value)
    assert candidate.by_when in {"2008", "2012", "2030"}


@pytest.mark.parametrize(
    "value",
    [
        "sur une période de 2 ans",
        "Over a 20-year PNABV",
        "Over a 20-year route",
        "Over a 20-year time",
    ],
)
def test_duration_phrase_does_not_become_a_calendar_deadline(value):
    assert target_draft(by_when=value).by_when is None


def test_omission_challenge_cannot_contradict_exact_completion_metadata():
    with pytest.raises(ValidationError, match="challenge_complete"):
        OmissionAuditOutput(
            completion=ChunkCompletion(
                chunk_id="D001-C0001",
                assigned_page_ids=["D001-P001"],
                processed_page_ids=["D001-P001"],
                completion_status=CompletionStatus.COMPLETE,
            ),
            challenge_complete=False,
            audit_explanation="The assigned page was fully inspected.",
        )


def test_written_number_in_exact_evidence_is_accepted_when_target_is_normalized():
    candidate = target_draft(
        target="Promulgate 2 draft laws",
        target_numeric_value=2,
        units="draft laws",
        evidence_quote="Le programme prévoit de promulguer deux projets de loi.",
    )
    assert candidate.target_numeric_value == 2


def test_real_year_values_remain_strict_after_missing_metadata_normalization():
    assert action_draft(year="2020–2025").year == "2020–2025"
    with pytest.raises(ValidationError):
        action_draft(year="circa 2020")


def roadmap_option(number="5A"):
    return RoadmapOptionAssessment(
        roadmap_action_number=number,
        intervention_match="not_applicable",
        object_match=False,
        outcome_match=False,
        actor_or_beneficiary_match="not_applicable",
        scale_match="not_applicable",
        mechanism_match="not_applicable",
        mandatory_qualifiers_match=False,
        disqualifier_triggered=False,
        stronger_candidate_exists=False,
        assessment="The candidate does not meet the Roadmap criteria.",
    )


@pytest.mark.parametrize(
    ("primary", "secondary"),
    [(None, None), ("", ""), (None, ""), ("", None)],
)
def test_excluded_target_match_accepts_absent_primary_and_secondary_links(
    primary,
    secondary,
):
    decision = TargetMatchDecision(
        candidate_id="D001-T00001",
        outcome=MatchOutcome.EXCLUDE,
        roadmap_action_number=primary,
        second_roadmap_action_number=secondary,
        evaluated_options=[roadmap_option()],
        explanation="The target does not meet any supplied Roadmap Action criteria.",
    )
    assert decision.roadmap_action_number is None
    assert decision.second_roadmap_action_number is None


def test_target_match_rejects_duplicate_primary_and_secondary_links():
    with pytest.raises(ValidationError, match="secondary Roadmap Action must differ"):
        TargetMatchDecision(
            candidate_id="D001-T00001",
            outcome=MatchOutcome.HIGH,
            roadmap_action_number="5A",
            second_roadmap_action_number="5A",
            evaluated_options=[roadmap_option()],
            explanation="Invalid duplicated linkage.",
        )


def test_excluded_target_match_rejects_a_secondary_link():
    with pytest.raises(ValidationError, match="primary or secondary"):
        TargetMatchDecision(
            candidate_id="D001-T00001",
            outcome=MatchOutcome.EXCLUDE,
            second_roadmap_action_number="5A",
            evaluated_options=[roadmap_option()],
            explanation="Excluded candidates cannot retain a secondary linkage.",
        )


def test_unsupplied_agent3_primary_is_controlled_as_exclude():
    decision = ActionMatchDecision(
        candidate_id="D001-A00001",
        outcome=MatchOutcome.LOW,
        roadmap_action_number="5C",
        evaluated_options=[roadmap_option("5C")],
        explanation="The model selected an option outside the supplied shortlist.",
    )

    controlled = _human_review_match_decision(
        decision,
        [{"roadmap_action_number": "5A"}],
        reason="The canonical shortlist rerun was invalid.",
    )

    assert controlled.outcome == MatchOutcome.EXCLUDE
    assert controlled.roadmap_action_number is None
    assert [item.roadmap_action_number for item in controlled.evaluated_options] == [
        "5A"
    ]
    assert ErrorCode.HUMAN_REVIEW_REQUIRED in controlled.evaluated_options[0].failure_codes


def test_unsupplied_agent4_secondary_is_not_silently_retained():
    decision = TargetMatchDecision(
        candidate_id="D001-T00001",
        outcome=MatchOutcome.MEDIUM,
        roadmap_action_number="5A",
        second_roadmap_action_number="5C",
        evaluated_options=[roadmap_option("5A")],
        explanation="The primary is supplied but the secondary is not.",
    )

    controlled = _human_review_match_decision(
        decision,
        [{"roadmap_action_number": "5A"}],
        reason="The secondary-linkage shortlist rerun was invalid.",
    )

    assert controlled.outcome == MatchOutcome.EXCLUDE
    assert controlled.roadmap_action_number is None
    assert controlled.second_roadmap_action_number is None
    assert ErrorCode.HUMAN_REVIEW_REQUIRED in controlled.evaluated_options[0].failure_codes
