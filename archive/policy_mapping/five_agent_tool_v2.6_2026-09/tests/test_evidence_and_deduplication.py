from deterministic_validator import (
    evidence_is_verbatim,
    remove_exact_same_source_duplicates,
    validate_candidate_source,
)
from document_processing.readers import DocumentUnit
from schemas import Domain, InstrumentType, PolicyActionCandidate, ErrorCode


def action(candidate_id: str, quote: str, locator: str = "PDF p. 1"):
    return PolicyActionCandidate(
        candidate_id=candidate_id,
        source_id="D001",
        origin_chunk_id="D001-C0001",
        domain=Domain.DATA,
        policy_action="Test Plan 2026 establishes a national monitoring system",
        year="2026",
        policy_document="Test Plan",
        page_or_section=locator,
        publisher="Ministry",
        instrument_type=InstrumentType.DATA_SYSTEM,
        evidence_quote=quote,
        atomic_measure="national monitoring system",
        extraction_explanation="The provision creates an official monitoring system.",
        source_unit_ids=["D001-P001"],
    )


def test_original_language_evidence_is_checked_before_translation():
    source = "El Gobierno establecerá un sistema nacional de monitoreo."
    evidence = source + "\nEnglish translation: The Government will establish a national monitoring system."
    assert evidence_is_verbatim(evidence, source)


def test_source_validation_rejects_non_verbatim_quote():
    candidate = action("D001-A00001", "A generated paraphrase not in the source.")
    errors = validate_candidate_source(
        candidate,
        {"D001-P001": DocumentUnit(unit_id="D001-P001", locator="PDF p. 1", text="Different source text.", page_number=1)},
    )
    assert ErrorCode.NON_VERBATIM_QUOTE in errors


def test_layout_sensitive_table_evidence_accepts_exact_pipe_delimited_cells():
    evidence = "Reboisement | ha | 12 000 | 20 000 | +67%"
    source = "Reboisement\nha\n12 000\n20 000\n+67%"
    assert evidence_is_verbatim(evidence, source, layout_sensitive=True)
    assert not evidence_is_verbatim(evidence, source, layout_sensitive=False)
    assert not evidence_is_verbatim(
        "Reboisement | ha | 12 000 | 25 000 | +67%",
        source,
        layout_sensitive=True,
    )


def test_unresolved_semantic_relation_is_deferred_beyond_source_gate():
    candidate = PolicyActionCandidate(
        candidate_id="D001-A00004",
        source_id="D001",
        origin_chunk_id="D001-C0001",
        domain=Domain.DATA,
        policy_action="Establish a national agricultural observatory",
        instrument_type=InstrumentType.DATA_SYSTEM,
        evidence_quote="The Ministry shall establish a national agricultural observatory.",
        page_or_section="PDF p. 1",
        source_unit_ids=["D001-P001"],
        atomic_measure="national agricultural observatory",
        terminology_check_required=True,
        source_term="observatory",
        source_language="en",
        document_context_page_ids=["D001-P001"],
        semantic_relation=None,
    )
    errors = validate_candidate_source(
        candidate,
        {
            "D001-P001": DocumentUnit(
                unit_id="D001-P001",
                locator="PDF p. 1",
                text="The Ministry shall establish a national agricultural observatory.",
                page_number=1,
            )
        },
    )
    assert ErrorCode.TERMINOLOGY_UNRESOLVED not in errors
    assert errors == []


def test_repeated_same_source_action_keeps_stronger_evidence():
    weak = action("D001-A00001", "The Ministry establishes a system.")
    strong = action(
        "D001-A00002",
        "The Ministry establishes a system and shall publish annual monitoring reports.",
    )
    kept, _, rejected = remove_exact_same_source_duplicates([weak, strong], [])
    assert [item.candidate_id for item in kept] == ["D001-A00002"]
    assert rejected[0].error_codes == [ErrorCode.DUPLICATE_SAME_SOURCE]


def test_blank_document_metadata_is_not_invented_or_rejected():
    candidate = action("D001-A00003", "The Ministry establishes a system.")
    candidate.year = ""
    errors = validate_candidate_source(
        candidate,
        {
            "D001-P001": DocumentUnit(
                unit_id="D001-P001",
                locator="PDF p. 1",
                text="The Ministry establishes a system.",
                page_number=1,
            )
        },
    )
    assert ErrorCode.INCOMPLETE_EVIDENCE not in errors
