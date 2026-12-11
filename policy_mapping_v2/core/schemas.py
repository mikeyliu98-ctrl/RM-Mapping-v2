"""Strict data contracts for the modular Policy Mapping Rules v2.6 pipeline."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


YEAR_PATTERN = re.compile(r"^\d{4}(?:[-–/]\d{2,4})?$")
DATE_PATTERN = re.compile(r"^(?:\d{4}|\d{4}-\d{2}-\d{2}|\d{4}[-–/]\d{2,4})$")
NUMBER_PATTERN = re.compile(r"(?<![A-Za-z])[-+]?\d+(?:[.,]\d+)?(?![A-Za-z])")
# Numbers that belong to a proper name rather than to a quantity: "Tier 1 retail markets",
# "Phase 2", "Vision 2030", "SDG 2", "COVID-19". A target_description may keep these names
# (they identify the measured object); any other numeral is still a target value and rejected.
# Label words that are also common verbs (plan, target, act, table) are deliberately absent, so
# "Plan 5 markets" still fails. Kenya Vision 2030 run 2026-11-25_23-33-15: p. 18 failed eight
# times on "Build Tier 1 retail markets".
DESIGNATION_PATTERN = re.compile(
    r"\b(?:tier|phase|level|grade|class|category|stage|zone|window|component|pillar|"
    r"schedule|part|article|section|chapter|annex|appendix|goal|sdg|vision|agenda|"
    r"programme|program|strategy)\s+[\"'\u2018\u201c]?\d+(?:[.\-]\d+)*[\"'\u2019\u201d]?"
    r"|\b[A-Za-z]{2,}-\d+\b",
    re.IGNORECASE,
)


def numeric_values_outside_designations(text: str) -> list[str]:
    """Numerals in ``text`` that are not part of a named designation such as "Tier 1"."""
    return NUMBER_PATTERN.findall(DESIGNATION_PATTERN.sub(" ", text))
YEAR_IN_TEXT_PATTERN = re.compile(r"(?<!\d)((?:18|19|20|21)\d{2})(?!\d)")
DURATION_LABEL_PATTERN = re.compile(
    r"\b(?:p[eé]riode|dur[eé]e|period|duration|years?|ans?|ann[eé]es?)\b",
    flags=re.IGNORECASE,
)
INVISIBLE_METADATA_PATTERN = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff]")
MISSING_METADATA_MARKERS = frozenset(
    {
        "n/a",
        "n.a",
        "n.a.",
        "na",
        "none",
        "null",
        "unknown",
        "not known",
        "not available",
        "not provided",
        "not specified",
        "not stated",
        "not established",
        "not establis",
        "not set",
        "not applicable",
        "undated",
        "no date",
        "tbd",
        "to be determined",
        "unspecified",
    }
)


def normalize_missing_metadata(value, *, missing_value=""):
    """Clean model-supplied metadata while preserving strict validation of real values."""

    if value is None:
        return missing_value
    if not isinstance(value, str):
        return value
    text = INVISIBLE_METADATA_PATTERN.sub("", value)
    text = re.sub(r"\s+", " ", text).strip()
    marker = text.casefold().strip(" \t\r\n.:;,_-–—")
    if not marker or marker in MISSING_METADATA_MARKERS:
        return missing_value
    return text


class StrictModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        validate_assignment=True,
        use_enum_values=False,
        populate_by_name=True,
    )


class Domain(str, Enum):
    LIVESTOCK = "Livestock"
    FISHERIES = "Fisheries and Aquaculture"
    CROPS = "Crops"
    HEALTHY_DIETS = "Enabling Healthy Diets for All"
    FORESTS = "Forests and Wetlands"
    SOIL_WATER = "Soil and Water"
    FOOD_LOSS_WASTE = "Food Loss and Waste"
    CLEAN_ENERGY = "Clean Energy"
    INCLUSIVE_POLICIES = "Inclusive Policies"
    DATA = "Data"


class InstrumentType(str, Enum):
    VISION = "Vision"
    REGULATION = "Regulation"
    PUBLIC_INVESTMENT = "Public investment"
    SUBSIDY = "Subsidy"
    TAX_INCENTIVE = "Tax incentive"
    CREDIT_FINANCE = "Credit or finance"
    INSURANCE = "Insurance"
    CAPACITY_BUILDING = "Capacity building"
    RESEARCH_DEVELOPMENT = "Research and development"
    DATA_SYSTEM = "Data system"
    INSTITUTIONAL_COORDINATION = "Institutional coordination"
    AWARENESS_CAMPAIGN = "Awareness campaign"


class TargetContext(str, Enum):
    ABSOLUTE_DECREASE_TARGET = "Absolute decrease target value"
    ABSOLUTE_INCREASE_TARGET = "Absolute increase target value"
    ABSOLUTE_DECREASE_BASELINE = "Absolute decrease from the baseline"
    ABSOLUTE_INCREASE_BASELINE = "Absolute increase from the baseline"
    RELATIVE_DECREASE_BASELINE = "Relative decrease from the baseline"
    RELATIVE_INCREASE_BASELINE = "Relative increase from the baseline"


class SemanticRelation(str, Enum):
    EXACT = "EXACT"
    BROADER = "BROADER"
    NARROWER = "NARROWER"
    RELATED = "RELATED"
    DIFFERENT = "DIFFERENT"
    AMBIGUOUS = "AMBIGUOUS"
    NO_MATCH = "NO_MATCH"


class TerminologyCheck(str, Enum):
    NOT_REQUIRED = "NOT_REQUIRED"
    CONFIRMED = "CONFIRMED"
    MISMATCH = "MISMATCH"
    UNRESOLVED = "UNRESOLVED"


class Alignment(str, Enum):
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"


class MatchOutcome(str, Enum):
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"
    EXCLUDE = "EXCLUDE"


class CandidateType(str, Enum):
    ACTION = "policy_action"
    TARGET = "policy_target"
    BOTH = "both"
    EXCLUDE = "exclude"


class ReviewDecision(str, Enum):
    APPROVE = "APPROVE"
    REVISE = "REVISE"
    REJECT = "REJECT"
    CHALLENGE_INCOMPLETE = "CHALLENGE_INCOMPLETE"


class ConflictArbitrationPosition(str, Enum):
    AGENTS_3_4 = "AGENTS_3_4"
    AGENT_5 = "AGENT_5"
    NEITHER = "NEITHER"


class AccessibilityStatus(str, Enum):
    ACCESSIBLE = "Accessible"
    UNREADABLE = "Unreadable"
    CORRUPT = "Corrupt"
    UNSUPPORTED = "Unsupported"


class DocumentState(str, Enum):
    QUEUED = "Queued"
    EXTRACTION_COMPLETE = "Agent 1/2 extraction complete"
    MATCHING_COMPLETE = "Agent 3/4 matching complete"
    VALIDATION_COMPLETE = "Agent 5 precision validation complete"
    OMISSION_AUDIT_PENDING = "Agent 5 omission audit pending"
    ZERO_ROW_CHALLENGE_PENDING = "Agent 5 zero-row challenge pending"
    FINAL_DISPOSITION = "Final disposition"


class FinalDisposition(str, Enum):
    INCLUDED_ORIGINAL = "Included — original or distinct commitments"
    INCLUDED_REAFFIRMATION = "Included — cross-document reaffirmation or continuity"
    REVIEWED_ZERO = "Reviewed — no qualifying actions or targets"
    DUPLICATE = "Duplicate file or edition"
    SUPERSEDED = "Superseded or revoked"
    INELIGIBLE = "Ineligible official-source status"
    UNREADABLE = "Unreadable or unresolved"


class ErrorCode(str, Enum):
    NOT_POLICY_ACTION = "NOT_POLICY_ACTION"
    NOT_POLICY_TARGET = "NOT_POLICY_TARGET"
    BACKGROUND_ONLY = "BACKGROUND_ONLY"
    PROJECTION_NOT_TARGET = "PROJECTION_NOT_TARGET"
    WRONG_OBJECT = "WRONG_OBJECT"
    WRONG_OUTCOME = "WRONG_OUTCOME"
    WRONG_SCALE = "WRONG_SCALE"
    WRONG_ACTOR = "WRONG_ACTOR"
    WRONG_MECHANISM = "WRONG_MECHANISM"
    MISSING_QUALIFIER = "MISSING_QUALIFIER"
    DISQUALIFIER_TRIGGERED = "DISQUALIFIER_TRIGGERED"
    BETTER_ACTION_EXISTS = "BETTER_ACTION_EXISTS"
    COMPOSITE_ACTION = "COMPOSITE_ACTION"
    COMPOSITE_TARGET = "COMPOSITE_TARGET"
    INCOMPLETE_EVIDENCE = "INCOMPLETE_EVIDENCE"
    LOCATOR_MISMATCH = "LOCATOR_MISMATCH"
    NON_VERBATIM_QUOTE = "NON_VERBATIM_QUOTE"
    SUPERSEDED_TEXT = "SUPERSEDED_TEXT"
    OPERATIVE_STATUS_UNVERIFIED = "OPERATIVE_STATUS_UNVERIFIED"
    WRONG_INSTRUMENT = "WRONG_INSTRUMENT"
    DUPLICATE_SAME_SOURCE = "DUPLICATE_SAME_SOURCE"
    HUMAN_REVIEW_REQUIRED = "HUMAN_REVIEW_REQUIRED"
    CROSS_DOCUMENT_REAFFIRMATION = "CROSS_DOCUMENT_REAFFIRMATION"
    SOURCE_MANIFEST_INCOMPLETE = "SOURCE_MANIFEST_INCOMPLETE"
    DOCUMENT_DROPPED_FROM_QUEUE = "DOCUMENT_DROPPED_FROM_QUEUE"
    DOCUMENT_REVIEW_INCOMPLETE = "DOCUMENT_REVIEW_INCOMPLETE"
    OMISSION_CHALLENGE_MISSING = "OMISSION_CHALLENGE_MISSING"
    ZERO_ROW_CHALLENGE_MISSING = "ZERO_ROW_CHALLENGE_MISSING"
    SOURCE_WORKBOOK_RECONCILIATION_FAILURE = "SOURCE_WORKBOOK_RECONCILIATION_FAILURE"
    TERMINOLOGY_CONTEXT_MISSING = "TERMINOLOGY_CONTEXT_MISSING"
    TERMINOLOGY_MISMATCH = "TERMINOLOGY_MISMATCH"
    TERMINOLOGY_UNRESOLVED = "TERMINOLOGY_UNRESOLVED"


class CompletionStatus(str, Enum):
    COMPLETE = "COMPLETE"
    INCOMPLETE = "INCOMPLETE"


class StateTransition(StrictModel):
    from_state: str
    to_state: str
    reason: str
    at_utc: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class SourceManifestRecord(StrictModel):
    source_id: str
    exact_uploaded_filename: str
    file_identifier: str = ""
    country: str
    file_sha256: str
    authoritative_pdf_sha256: str = ""
    normalized_text_sha256: str = ""
    accessibility_status: AccessibilityStatus = AccessibilityStatus.ACCESSIBLE
    current_review_state: DocumentState = DocumentState.QUEUED
    final_disposition: FinalDisposition | None = None
    duplicate_of_source_id: str | None = None
    complete_official_title: str = ""
    year: str = ""
    publisher: str = ""
    official_status: str = ""
    legal_status: str = ""
    total_pdf_pages: int = 0
    expected_page_ids: list[str] = Field(default_factory=list)
    action_processed_page_ids: list[str] = Field(default_factory=list)
    target_processed_page_ids: list[str] = Field(default_factory=list)
    action_coverage_complete: bool = False
    target_coverage_complete: bool = False
    candidate_search_complete: bool = False
    candidate_adjudication_complete: bool = False
    omission_audit_complete: bool = False
    omission_audit_passes: int = 0
    zero_row_challenge_complete: bool = False
    actions_found: int = 0
    actions_accepted: int = 0
    actions_rejected: int = 0
    targets_found: int = 0
    targets_accepted: int = 0
    targets_rejected: int = 0
    failure_reason: str = ""
    state_history: list[StateTransition] = Field(default_factory=list)

    @field_validator("complete_official_title", "year", "publisher", mode="before")
    @classmethod
    def normalize_document_metadata(cls, value):
        return normalize_missing_metadata(value)


class CandidateRejectionRecord(StrictModel):
    candidate_type: CandidateType
    evidence_quote: str = ""
    page_or_section: str = ""
    source_unit_ids: list[str] = Field(default_factory=list)
    rejection_code: ErrorCode
    explanation: str


class DocumentReviewRecord(StrictModel):
    source_id: str
    exact_filename: str
    current_review_state: DocumentState = DocumentState.QUEUED
    accessibility_status: AccessibilityStatus = AccessibilityStatus.ACCESSIBLE
    complete_official_title: str = ""
    publication_or_adoption_year: str = ""
    publisher: str = ""
    total_pdf_pages: int = 0
    expected_page_ids: list[str] = Field(default_factory=list)
    action_processed_page_ids: list[str] = Field(default_factory=list)
    target_processed_page_ids: list[str] = Field(default_factory=list)
    action_candidates_found: int = 0
    action_candidates_accepted: int = 0
    action_candidates_rejected: int = 0
    target_candidates_found: int = 0
    target_candidates_accepted: int = 0
    target_candidates_rejected: int = 0
    rejection_records: list[CandidateRejectionRecord] = Field(default_factory=list)
    omission_audit_summary: str = ""
    zero_row_challenge_summary: str = ""
    final_document_disposition: FinalDisposition | None = None

    @field_validator(
        "complete_official_title",
        "publication_or_adoption_year",
        "publisher",
        mode="before",
    )
    @classmethod
    def normalize_document_metadata(cls, value):
        return normalize_missing_metadata(value)


class ChunkCompletion(StrictModel):
    chunk_id: str
    assigned_page_ids: list[str]
    processed_page_ids: list[str]
    failed_or_unresolved_page_ids: list[str] = Field(default_factory=list)
    completion_status: CompletionStatus


class TerminologyFields(StrictModel):
    terminology_check_required: bool = False
    source_term: str = ""
    source_language: str = ""
    document_context_page_ids: list[str] = Field(default_factory=list)
    terminology_reference: str = ""
    semantic_relation: SemanticRelation | None = None
    terminology_note: str = ""

    @model_validator(mode="after")
    def validate_terminology_record(self):
        if self.terminology_check_required:
            if not self.source_term or not self.source_language:
                raise ValueError("Terminology-sensitive candidates require source_term and source_language")
            if not self.document_context_page_ids:
                raise ValueError("Terminology-sensitive candidates require same-document context pages")
        return self


class ExtractedPolicyActionDraft(TerminologyFields):
    domain: Domain = Field(alias="proposed_domain")
    policy_action: str = Field(min_length=6, max_length=2500, alias="proposed_policy_action")
    instrument_type: InstrumentType = Field(alias="proposed_instrument_type")
    evidence_quote: str = Field(min_length=5, max_length=10000, alias="evidence_span")
    page_or_section: str = Field(min_length=1, max_length=500, alias="locator")
    source_unit_ids: list[str] = Field(min_length=1, alias="page_ids")
    atomic_measure: str = Field(min_length=3, max_length=1000)
    numeric_target_present: bool = False
    audit_notes: str = Field(default="", max_length=2500)
    candidate_status: Literal["Pending"] = "Pending"
    year: str = Field(default="", max_length=12)
    policy_document: str = Field(default="", max_length=800)
    publisher: str = Field(default="", max_length=800)
    extraction_explanation: str = Field(default="", max_length=2500)

    @field_validator("year", "policy_document", "publisher", mode="before")
    @classmethod
    def normalize_document_metadata(cls, value):
        return normalize_missing_metadata(value)

    @field_validator("year")
    @classmethod
    def validate_year(cls, value: str) -> str:
        if value and not YEAR_PATTERN.fullmatch(value):
            raise ValueError("year must be YYYY, a year span, or blank")
        return value

    @field_validator("evidence_quote")
    @classmethod
    def exact_evidence_required(cls, value: str) -> str:
        if value.casefold() in {"n/a", "none", "not stated", "not available"}:
            raise ValueError("evidence_span must contain source text")
        return value


class ExtractedPolicyTargetDraft(TerminologyFields):
    domain: Domain = Field(alias="proposed_domain")
    target_description: str = Field(
        min_length=4,
        max_length=800,
        alias="proposed_target_description",
        description="Qualitative target label only; do not include numerals or numeric values.",
    )
    target: str = Field(min_length=3, max_length=500)
    target_numeric_value: float = Field(allow_inf_nan=False)
    units: str = Field(min_length=1, max_length=250)
    evidence_quote: str = Field(min_length=5, max_length=10000, alias="evidence_span")
    page_or_section: str = Field(min_length=1, max_length=500, alias="locator")
    source_unit_ids: list[str] = Field(min_length=1, alias="page_ids")
    atomic_measure: str = Field(min_length=3, max_length=1000)
    by_when: str | None = Field(
        default=None,
        max_length=20,
        description="Calendar year, date, or year span only; use null for a duration.",
    )
    baseline_value: float | None = Field(default=None, allow_inf_nan=False)
    baseline_year: str | None = Field(default=None, max_length=12)
    target_context: TargetContext | None = Field(default=None, alias="proposed_target_context")
    beneficiary_or_coverage: str = Field(default="", max_length=1000)
    audit_notes: str = Field(default="", max_length=2500)
    candidate_status: Literal["Pending"] = "Pending"
    year: str = Field(default="", max_length=12)
    policy_document: str = Field(default="", max_length=800)
    publisher: str = Field(default="", max_length=800)
    extraction_explanation: str = Field(default="", max_length=3000)

    @field_validator("year", "policy_document", "publisher", mode="before")
    @classmethod
    def normalize_document_metadata(cls, value):
        return normalize_missing_metadata(value)

    @field_validator("target_description")
    @classmethod
    def no_numbers_in_description(cls, value: str) -> str:
        if numeric_values_outside_designations(value):
            raise ValueError("target_description must not contain numeric values")
        return value

    @field_validator("target")
    @classmethod
    def numeric_target_required(cls, value: str) -> str:
        if not NUMBER_PATTERN.search(value):
            raise ValueError("target must contain a normalized numeric value")
        return value

    @field_validator("by_when", "baseline_year", mode="before")
    @classmethod
    def normalize_optional_date(cls, value):
        normalized = normalize_missing_metadata(value, missing_value=None)
        if normalized is None:
            return None
        text = str(normalized).strip()
        if DATE_PATTERN.fullmatch(text):
            return text
        years = list(dict.fromkeys(YEAR_IN_TEXT_PATTERN.findall(text)))
        if len(years) == 1:
            return years[0]
        if not years and DURATION_LABEL_PATTERN.search(text) and NUMBER_PATTERN.search(text):
            # A duration is useful target context, but it is not a calendar deadline.
            return None
        return text or None

    @field_validator("by_when", "baseline_year")
    @classmethod
    def validate_optional_date(cls, value: str | None) -> str | None:
        if value and not DATE_PATTERN.fullmatch(value):
            raise ValueError("deadline/baseline year must be a year, date, year span, or null")
        return value

    @field_validator("year")
    @classmethod
    def validate_year(cls, value: str) -> str:
        if value and not YEAR_PATTERN.fullmatch(value):
            raise ValueError("year must be YYYY, a year span, or blank")
        return value


class ChunkActionExtractionOutput(StrictModel):
    completion: ChunkCompletion
    actions: list[ExtractedPolicyActionDraft] = Field(default_factory=list)
    rejected_candidates: list[CandidateRejectionRecord] = Field(default_factory=list)


class ChunkTargetExtractionOutput(StrictModel):
    completion: ChunkCompletion
    targets: list[ExtractedPolicyTargetDraft] = Field(default_factory=list)
    rejected_candidates: list[CandidateRejectionRecord] = Field(default_factory=list)


class PolicyActionCandidate(ExtractedPolicyActionDraft):
    candidate_id: str
    source_id: str
    origin_chunk_id: str


class PolicyTargetCandidate(ExtractedPolicyTargetDraft):
    candidate_id: str
    source_id: str
    origin_chunk_id: str


class ExtractionValidationDecision(StrictModel):
    candidate_id: str
    candidate_type: CandidateType
    decision: ReviewDecision
    validation_gates_passed: list[str] = Field(default_factory=list)
    error_codes: list[ErrorCode] = Field(default_factory=list)
    corrected_action: ExtractedPolicyActionDraft | None = None
    corrected_target: ExtractedPolicyTargetDraft | None = None
    duplicate_of_candidate_id: str | None = None
    explanation: str

    @model_validator(mode="after")
    def check_correction_type(self):
        if self.decision == ReviewDecision.REVISE:
            if self.candidate_type == CandidateType.ACTION and self.corrected_action is None:
                raise ValueError("Revised action requires corrected_action")
            if self.candidate_type == CandidateType.TARGET and self.corrected_target is None:
                raise ValueError("Revised target requires corrected_target")
        if self.decision == ReviewDecision.REJECT and not self.error_codes:
            raise ValueError("Rejected extraction candidates require a specific error code")
        return self


class ExtractionValidationOutput(StrictModel):
    decisions: list[ExtractionValidationDecision]


class RoadmapOptionAssessment(StrictModel):
    roadmap_action_number: str
    intervention_match: bool | Literal["not_applicable"]
    object_match: bool
    outcome_match: bool
    actor_or_beneficiary_match: bool | Literal["not_applicable"]
    scale_match: bool | Literal["not_applicable"]
    mechanism_match: bool | Literal["not_applicable"]
    mandatory_qualifiers_match: bool
    disqualifier_triggered: bool
    stronger_candidate_exists: bool
    failure_codes: list[ErrorCode] = Field(default_factory=list)
    assessment: str


class ActionMatchDecision(StrictModel):
    candidate_id: str
    outcome: MatchOutcome
    roadmap_action_number: str | None = Field(default=None, alias="selected_Roadmap_Action_number")
    evaluated_options: list[RoadmapOptionAssessment] = Field(min_length=1, max_length=3, alias="candidate_comparison")
    stronger_alternative_test: str = ""
    instrument_check: str = ""
    terminology_check: TerminologyCheck = TerminologyCheck.NOT_REQUIRED
    terminology_note: str = ""
    explanation: str

    @model_validator(mode="after")
    def validate_match(self):
        if self.outcome != MatchOutcome.EXCLUDE and not self.roadmap_action_number:
            raise ValueError("Included match requires selected_Roadmap_Action_number")
        if self.outcome == MatchOutcome.EXCLUDE and self.roadmap_action_number:
            raise ValueError("Excluded match must not set selected_Roadmap_Action_number")
        return self


class TargetMatchDecision(StrictModel):
    candidate_id: str
    outcome: MatchOutcome
    roadmap_action_number: str | None = Field(default=None, alias="selected_Roadmap_Action_number")
    second_roadmap_action_number: str | None = Field(default=None, alias="second_Roadmap_Action_linkage")
    evaluated_options: list[RoadmapOptionAssessment] = Field(min_length=1, max_length=3, alias="candidate_comparison")
    stronger_alternative_test: str = ""
    target_semantics_check: str = ""
    terminology_check: TerminologyCheck = TerminologyCheck.NOT_REQUIRED
    terminology_note: str = ""
    explanation: str

    @field_validator("roadmap_action_number", "second_roadmap_action_number", mode="before")
    @classmethod
    def normalize_optional_roadmap_number(cls, value):
        if value is None:
            return None
        text = str(value).strip()
        return text or None

    @model_validator(mode="after")
    def validate_match(self):
        if self.outcome != MatchOutcome.EXCLUDE and not self.roadmap_action_number:
            raise ValueError("Included match requires selected_Roadmap_Action_number")
        if self.outcome == MatchOutcome.EXCLUDE and (
            self.roadmap_action_number or self.second_roadmap_action_number
        ):
            raise ValueError("Excluded match must not set a primary or secondary Roadmap Action")
        if (
            self.second_roadmap_action_number
            and self.second_roadmap_action_number == self.roadmap_action_number
        ):
            raise ValueError("secondary Roadmap Action must differ from primary")
        return self


class SecondaryActionMatchDecision(ActionMatchDecision):
    """Action decision with an optional co-equal second Roadmap linkage.

    Used only by profiles that enable action secondary linkage (general-v1 and
    later). Older profiles keep ``ActionMatchDecision`` and its exact schema.
    """

    second_roadmap_action_number: str | None = Field(default=None, alias="second_Roadmap_Action_linkage")

    @field_validator("roadmap_action_number", "second_roadmap_action_number", mode="before")
    @classmethod
    def normalize_optional_roadmap_number(cls, value):
        if value is None:
            return None
        text = str(value).strip()
        return text or None

    @model_validator(mode="after")
    def validate_secondary(self):
        if self.outcome == MatchOutcome.EXCLUDE and self.second_roadmap_action_number:
            raise ValueError("Excluded match must not set a secondary Roadmap Action")
        if (
            self.second_roadmap_action_number
            and self.second_roadmap_action_number == self.roadmap_action_number
        ):
            raise ValueError("secondary Roadmap Action must differ from primary")
        return self


def action_decision_model(data) -> type:
    """Pick the action decision class that matches saved or returned data."""
    if isinstance(data, dict) and (
        "second_roadmap_action_number" in data or "second_Roadmap_Action_linkage" in data
    ):
        return SecondaryActionMatchDecision
    return ActionMatchDecision


class ActionMatchingOutput(StrictModel):
    decisions: list[ActionMatchDecision]


class TargetMatchingOutput(StrictModel):
    decisions: list[TargetMatchDecision]


class MappingValidationDecision(StrictModel):
    candidate_id: str
    candidate_type: Literal[CandidateType.ACTION, CandidateType.TARGET]
    decision: ReviewDecision
    validated_outcome: MatchOutcome
    roadmap_action_number: str | None = None
    second_roadmap_action_number: str | None = None
    failed_gates: list[str] = Field(default_factory=list)
    error_codes: list[ErrorCode] = Field(default_factory=list)
    terminology_check: TerminologyCheck = TerminologyCheck.NOT_REQUIRED
    terminology_note: str = ""
    explanation: str

    @model_validator(mode="after")
    def require_auditable_exclusion_reason(self):
        if (
            self.decision == ReviewDecision.REJECT
            or self.validated_outcome == MatchOutcome.EXCLUDE
        ) and not self.error_codes:
            raise ValueError("Rejected or excluded decisions require a specific error code")
        if self.validated_outcome != MatchOutcome.EXCLUDE and not self.roadmap_action_number:
            raise ValueError("Included decisions require a Roadmap Action number")
        if self.validated_outcome == MatchOutcome.EXCLUDE and self.roadmap_action_number:
            raise ValueError("Excluded decisions must not set a Roadmap Action number")
        return self


class MappingValidationOutput(StrictModel):
    decisions: list[MappingValidationDecision]


class MappingShortlistRevalidationOutput(StrictModel):
    evaluated_roadmap_action_numbers: list[str] = Field(min_length=1)
    decision: MappingValidationDecision

    @field_validator("evaluated_roadmap_action_numbers")
    @classmethod
    def normalize_evaluated_numbers(cls, values):
        normalized = [str(value).strip() for value in values if str(value).strip()]
        if len(normalized) != len(set(normalized)):
            raise ValueError("evaluated Roadmap Action numbers must be unique")
        return normalized


class MappingConflictArbitrationDecision(StrictModel):
    candidate_id: str
    candidate_type: Literal[CandidateType.ACTION, CandidateType.TARGET]
    selected_position: ConflictArbitrationPosition
    validated_outcome: MatchOutcome
    roadmap_action_number: str | None = None
    second_roadmap_action_number: str | None = None
    explanation: str

    @model_validator(mode="after")
    def validate_controlled_position(self):
        if self.validated_outcome == MatchOutcome.EXCLUDE:
            if self.roadmap_action_number or self.second_roadmap_action_number:
                raise ValueError(
                    "Excluded arbitration positions must not set Roadmap Action linkages"
                )
        elif not self.roadmap_action_number:
            raise ValueError(
                "Included arbitration positions require a primary Roadmap Action"
            )
        if (
            self.candidate_type == CandidateType.ACTION
            and self.second_roadmap_action_number
        ):
            raise ValueError(
                "Action arbitration positions cannot set a secondary Roadmap Action"
            )
        if (
            self.second_roadmap_action_number
            and self.second_roadmap_action_number == self.roadmap_action_number
        ):
            raise ValueError(
                "Arbitration secondary Roadmap Action must differ from primary"
            )
        return self


class MappingConflictArbitrationOutput(StrictModel):
    decision: MappingConflictArbitrationDecision


class OmissionAuditOutput(StrictModel):
    completion: ChunkCompletion
    missed_actions: list[ExtractedPolicyActionDraft] = Field(default_factory=list)
    missed_targets: list[ExtractedPolicyTargetDraft] = Field(default_factory=list)
    rejected_candidates: list[CandidateRejectionRecord] = Field(default_factory=list)
    challenge_complete: bool
    audit_explanation: str

    @model_validator(mode="after")
    def challenge_matches_completion_metadata(self):
        assigned = self.completion.assigned_page_ids
        completion_is_exact = (
            self.completion.completion_status == CompletionStatus.COMPLETE
            and self.completion.processed_page_ids == assigned
            and not self.completion.failed_or_unresolved_page_ids
        )
        if self.challenge_complete != completion_is_exact:
            raise ValueError(
                "challenge_complete must be true exactly when all assigned pages "
                "were processed with completion_status COMPLETE and no unresolved pages"
            )
        return self


class ZeroRowChallengeOutput(OmissionAuditOutput):
    zero_row_closeable: bool


class OmissionAuditRecord(StrictModel):
    source_id: str
    pass_number: int
    processed_page_ids: list[str]
    challenge_complete: bool
    new_actions_found: int
    new_targets_found: int
    audit_explanation: str


class PolicyActionRow(StrictModel):
    country: str = Field(min_length=2)
    domain: Domain
    links_to_which_Roadmap_Action: str = Field(min_length=2)
    links_to_which_Roadmap_Action_number: str = Field(min_length=1)
    policy_action: str = Field(min_length=6)
    year: str = ""
    policy_document: str = Field(min_length=1)
    page_or_section: str = Field(min_length=1)
    publisher: str = ""
    instrument_type: InstrumentType
    evidence_quote: str = Field(min_length=5)
    alignment_with_roadmap: Alignment
    explanation: str = Field(min_length=5)


class PolicyActionRowWithSecondary(PolicyActionRow):
    """Policy Action export row with the optional second linkage column (general-v1+)."""

    second_Roadmap_Action_linkage: str | None = None


class PolicyTargetRow(StrictModel):
    country: str = Field(min_length=2)
    domain: Domain
    links_to_which_Roadmap_Action: str = Field(min_length=2)
    links_to_which_Roadmap_Action_number: str = Field(min_length=1)
    second_Roadmap_Action_linkage: str | None = None
    target_description: str = Field(min_length=4)
    target: str = Field(min_length=3)
    by_when: str | None = None
    baseline_value: float | None = None
    baseline_year: str | None = None
    target_numeric_value: float
    units: str = Field(min_length=1)
    target_context: TargetContext | None = None
    year: str = ""
    policy_document: str = Field(min_length=1)
    page_or_section: str = Field(min_length=1)
    publisher: str = ""
    evidence_quote: str = Field(min_length=5)
    alignment_with_roadmap: Alignment
    explanation: str = Field(min_length=5)


class ChunkAuditRecord(StrictModel):
    source_id: str
    chunk_id: str
    stage: str
    primary_unit_ids: list[str]
    context_unit_ids: list[str]
    status: str
    attempts: int
    split_depth: int
    error: str = ""


class ReconciliationAssertion(StrictModel):
    name: str
    passed: bool
    detail: str


class CoverageRow(StrictModel):
    source_id: str
    policy_document: str
    review_status: str
    expected_pages: int
    action_pages_processed: int
    target_pages_processed: int
    omission_audit_complete: bool
    actions_accepted: int
    targets_accepted: int
    cross_document_relationship: str = ""
    reason_when_zero: str = ""


class PipelineAuditReport(StrictModel):
    run_id: str
    country: str
    rules_version: str
    methodology_version: str
    model_configuration: dict[str, str]
    terminology_service_mode: str
    started_at_utc: str
    completed_at_utc: str = ""
    authoritative_in_scope_file_count: int
    n_corpus: int
    manifest_locked: bool
    complete_export: bool = False
    partial_reason: str = ""
    manifest: list[SourceManifestRecord]
    document_reviews: list[DocumentReviewRecord]
    candidate_ledger: list[dict] = Field(default_factory=list)
    chunk_audit: list[ChunkAuditRecord] = Field(default_factory=list)
    extraction_validation_decisions: list[ExtractionValidationDecision] = Field(default_factory=list)
    action_match_decisions: list[ActionMatchDecision] = Field(default_factory=list)
    target_match_decisions: list[TargetMatchDecision] = Field(default_factory=list)
    mapping_validation_decisions: list[MappingValidationDecision] = Field(default_factory=list)
    omission_audits: list[OmissionAuditRecord] = Field(default_factory=list)
    reconciliation_assertions: list[ReconciliationAssertion] = Field(default_factory=list)
    coverage: list[CoverageRow] = Field(default_factory=list)
    counts: dict[str, int] = Field(default_factory=dict)


class PolicyMappingResult(StrictModel):
    policy_actions: list[PolicyActionRow]
    policy_targets: list[PolicyTargetRow]
    audit_report: PipelineAuditReport
    # Stored separately from the legacy JSON audit report and excluded from
    # ordinary Pydantic serialization because it can contain complete, chunked
    # Agent I/O payloads. Artifact creation writes it to its own XLSX workbook.
    system_audit_log: dict = Field(default_factory=dict, exclude=True)
