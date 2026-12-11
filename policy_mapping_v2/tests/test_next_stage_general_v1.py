"""Tests for Working Paper Section 8 next-stage upgrades (profile: contextual_v2_8_general_v1)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from openpyxl import load_workbook
import pytest

from policy_mapping_v2.core.config import ACTION_COLUMNS, ACTION_COLUMNS_WITH_SECONDARY
from policy_mapping_v2.core.deterministic_validator import finalize_rows
from policy_mapping_v2.core.document_processing.chunking import DocumentChunk
from policy_mapping_v2.core.document_processing.readers import DocumentSnapshot, DocumentUnit
from policy_mapping_v2.core.excel_writer import build_policy_mapping_rows_workbook
from policy_mapping_v2.core.export_validator import validate_exported_workbook
from policy_mapping_v2.core.schemas import (
    ActionMatchDecision,
    CandidateType,
    ChunkCompletion,
    ChunkTargetExtractionOutput,
    CompletionStatus,
    Domain,
    ExtractedPolicyTargetDraft,
    InstrumentType,
    MappingValidationDecision,
    MatchOutcome,
    PolicyActionCandidate,
    PolicyTargetCandidate,
    ReviewDecision,
    RoadmapOptionAssessment,
    SecondaryActionMatchDecision,
    SourceManifestRecord,
    TargetContext,
    TargetMatchDecision,
)
from policy_mapping_v2.evidence.legislative_context import PROPOSED_BILL
from policy_mapping_v2.evidence.legislative_gaps import gaps_by_page
from policy_mapping_v2.evidence.plan_coverage import (
    page_has_substantive_numbers,
    source_cues,
)
from policy_mapping_v2.export.description_cleanup import clean_description, clean_row_descriptions
from policy_mapping_v2.matching.matching_checkpoints import request_candidates
from policy_mapping_v2.matching.matching_v28 import (
    ActionReview,
    SpecificTest,
    TargetReview,
    as_review,
    check_review,
    single_review_model,
)
from policy_mapping_v2.matching.validation_payload import compact_validation_input
from policy_mapping_v2.pdf_content.providers import claude_request
from policy_mapping_v2.rules.profiles import (
    GENERAL_PROFILE,
    LATEST_PROFILE,
    RECALL_PROFILE,
    load_profile,
)
from policy_mapping_v2.rules.proposal_status import PROPOSAL_NOTICE
from policy_mapping_v2.workflow.page_runner import run_pages


class _DummyLogger:
    def __init__(self):
        self.events = []

    def log_event(self, **kwargs):
        self.events.append(kwargs)


def _assessment(number: str) -> RoadmapOptionAssessment:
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
        assessment="Directly supported by quoted evidence.",
    )


# ------------------------------------------------------------------ 1A. Description cleanup


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (
            "Proposal only. Adoption or commencement is unverified. Provide affordable livestock inputs.",
            "Provide affordable livestock inputs.",
        ),
        (
            "Proposed: Permit the Cabinet Secretary to issue feed standards.",
            "Permit the Cabinet Secretary to issue feed standards.",
        ),
        (
            "Proposed: establish a national seed reserve.",
            "Establish a national seed reserve.",
        ),
        (
            "Approved measure. Implementation is planned or pending. Expand rural irrigation.",
            "Expand rural irrigation.",
        ),
        (
            "Implementation status unverified. Create producer business groups.",
            "Create producer business groups.",
        ),
        (
            "Proposal only. Adoption or commencement is unverified. Proposed: Register feed producers.",
            "Register feed producers.",
        ),
        (
            "[Proposal only] Strengthen veterinary surveillance systems.",
            "Strengthen veterinary surveillance systems.",
        ),
        (
            "Propose a national soil fertility framework.",
            "Propose a national soil fertility framework.",
        ),
        (
            "Proposal only.",
            "Proposal only.",
        ),
    ],
)
def test_clean_description_strips_leaked_status_prefixes_safely(raw, expected):
    assert clean_description(raw) == expected


def test_clean_row_descriptions_cleans_action_and_target_fields_and_preserves_explanation():
    logger = _DummyLogger()
    catalogue = {row["roadmap_action_number"]: row for row in load_profile(GENERAL_PROFILE)["roadmap"]}
    action = PolicyActionCandidate(
        candidate_id="D001-A00001",
        source_id="D001",
        origin_chunk_id="D001-C0001",
        domain=Domain.LIVESTOCK,
        policy_action=f"{PROPOSAL_NOTICE} Establish strategic livestock feed reserves.",
        year="2024",
        policy_document="The Livestock Bill, 2024",
        page_or_section="PDF p. 12",
        publisher="Parliament",
        instrument_type=InstrumentType.VISION,
        evidence_quote="The Authority shall establish strategic livestock feed reserves.",
        source_unit_ids=["D001-P00012"],
        atomic_measure="Establish strategic livestock feed reserves",
        extraction_explanation="Concrete statutory function.",
    )
    match = ActionMatchDecision(
        candidate_id="D001-A00001",
        outcome=MatchOutcome.HIGH,
        roadmap_action_number="1J",
        evaluated_options=[_assessment("1J")],
        explanation="Matches Livestock Other.",
    )
    val = MappingValidationDecision(
        candidate_id="D001-A00001",
        candidate_type=CandidateType.ACTION,
        decision=ReviewDecision.APPROVE,
        validated_outcome=MatchOutcome.HIGH,
        roadmap_action_number="1J",
        explanation=f"{PROPOSAL_NOTICE} Verified livestock feed reserve duty.",
    )
    action_rows, _ = finalize_rows(
        country="Kenya",
        actions=[action],
        targets=[],
        action_matches=[match],
        target_matches=[],
        mapping_validations=[val],
        roadmap=catalogue,
    )
    count = clean_row_descriptions(action_rows, fields=("policy_action",), logger=logger, source_id="D001")
    assert count == 1
    assert action_rows[0].policy_action == "Establish strategic livestock feed reserves."
    assert action_rows[0].explanation.startswith(PROPOSAL_NOTICE)
    assert any(ev["event_type"] == "DESCRIPTION_ARTIFACT_CLEANED" for ev in logger.events)


# ------------------------------------------------------------------ 1B. Numeric zero-target retry


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("The plan will increase irrigated land by 1.2 million hectares by 2030.", True),
        ("Build at least 10 Tier 1 retail markets and 1,000-1,500 producer groups.", True),
        ("These interventions are expected to generate KSh 80 billion in GDP.", True),
        ("Achieve 35% reduction in post-harvest losses.", True),
        ("13. (1) The Authority shall advise the Cabinet Secretary on breeding policy.", False),
        (
            "42. (1) Any person who contravenes this section commits an offence and is liable on "
            "conviction to a fine not exceeding 50,000 shillings or imprisonment for a term not exceeding 2 years.",
            False,
        ),
        ("National Agricultural Strategy 2024-2030\n14", False),
    ],
)
def test_page_has_substantive_numbers_distinguishes_quantities_from_legal_noise(text, expected):
    unit = DocumentUnit("D001-P00001", "PDF p. 1", text, 1)
    assert page_has_substantive_numbers(unit) is expected


def test_run_pages_retries_numeric_zero_target_page_once_and_recovers_targets():
    u1 = DocumentUnit("D001-P00001", "PDF p. 1", "Construct 2 multipurpose dams with 2.4 billion m3 capacity.", 1)
    u2 = DocumentUnit("D001-P00002", "PDF p. 2", "The ministry will coordinate extension services.", 2)
    chunk = DocumentChunk("D001-C0001", "D001", [u1, u2], [], [])
    record = SourceManifestRecord(
        source_id="D001",
        country="Testland",
        exact_uploaded_filename="plan.pdf",
        file_sha256="a" * 64,
        total_pdf_pages=2,
        expected_page_ids=["D001-P00001", "D001-P00002"],
    )
    snapshot = DocumentSnapshot("D001", "plan.pdf", "a" * 64, 2, [u1, u2], "b" * 64)
    runtime = SimpleNamespace(
        record=record,
        snapshot=snapshot,
        chunks=[chunk],
        unit_lookup={"D001-P00001": u1, "D001-P00002": u2},
    )
    calls = []

    def runner(ch):
        calls.append(ch.chunk_id)
        comp = ChunkCompletion(
            chunk_id=ch.chunk_id,
            assigned_page_ids=ch.primary_unit_ids,
            processed_page_ids=ch.primary_unit_ids,
            completion_status=CompletionStatus.COMPLETE,
        )
        if "-NUMRETRY-" in ch.chunk_id:
            return ChunkTargetExtractionOutput(
                completion=comp,
                targets=[
                    ExtractedPolicyTargetDraft(
                        domain=Domain.SOIL_WATER,
                        target_description="Construct multipurpose dams",
                        target="Construct 2 multipurpose dams",
                        target_numeric_value=2,
                        units="dams",
                        evidence_quote="Construct 2 multipurpose dams with 2.4 billion m3 capacity.",
                        page_or_section="PDF p. 1",
                        source_unit_ids=["D001-P00001"],
                        atomic_measure="Construct 2 multipurpose dams",
                        target_context=TargetContext.ABSOLUTE_INCREASE_TARGET,
                        year="2026",
                        policy_document="Plan",
                        publisher="Ministry",
                    )
                ],
            )
        return ChunkTargetExtractionOutput(completion=comp, targets=[])

    logger = _DummyLogger()

    def retry_pred(unit, output):
        return page_has_substantive_numbers(unit) and not any(
            unit.unit_id in (t.get("source_unit_ids") or []) for t in (output.get("targets") or [])
        )

    outputs, processed, errors, _ = run_pages(
        runtime,
        runner,
        stage="agent_2_target_extraction",
        logger=logger,
        serialize_chunk=lambda c: {"chunk_id": c.chunk_id, "primary_unit_ids": c.primary_unit_ids},
        retry_empty_numeric_pages=retry_pred,
    )
    assert not errors
    assert processed == ["D001-P00001", "D001-P00002"]
    assert calls == ["D001-C0001", "D001-C0001-NUMRETRY-1"]
    assert any(ev["event_type"] == "NUMERIC_ZERO_TARGET_RETRY_SCHEDULED" for ev in logger.events)
    recovered = [t for item in outputs for t in item["output"]["targets"]]
    assert len(recovered) == 1 and recovered[0]["target_numeric_value"] == 2


def test_run_pages_numeric_retry_is_bounded_to_one_retry_when_page_truly_has_no_targets():
    u1 = DocumentUnit("D001-P00001", "PDF p. 1", "Historical output was 500,000 tonnes in 2019.", 1)
    chunk = DocumentChunk("D001-C0001", "D001", [u1], [], [])
    record = SourceManifestRecord(
        source_id="D001",
        country="Testland",
        exact_uploaded_filename="plan.pdf",
        file_sha256="a" * 64,
        total_pdf_pages=1,
        expected_page_ids=["D001-P00001"],
    )
    runtime = SimpleNamespace(
        record=record,
        snapshot=DocumentSnapshot("D001", "plan.pdf", "a" * 64, 1, [u1], "b" * 64),
        chunks=[chunk],
        unit_lookup={"D001-P00001": u1},
    )
    calls = []

    def runner(ch):
        calls.append(ch.chunk_id)
        return ChunkTargetExtractionOutput(
            completion=ChunkCompletion(
                chunk_id=ch.chunk_id,
                assigned_page_ids=ch.primary_unit_ids,
                processed_page_ids=ch.primary_unit_ids,
                completion_status=CompletionStatus.COMPLETE,
            ),
            targets=[],
        )

    _, processed, errors, _ = run_pages(
        runtime,
        runner,
        stage="agent_2_target_extraction",
        logger=_DummyLogger(),
        serialize_chunk=lambda c: {"chunk_id": c.chunk_id, "primary_unit_ids": c.primary_unit_ids},
        retry_empty_numeric_pages=lambda unit, out: page_has_substantive_numbers(unit) and not out.get("targets"),
    )
    assert not errors
    assert processed == ["D001-P00001"]
    assert calls == ["D001-C0001", "D001-C0001-NUMRETRY-1"]


# ------------------------------------------------------------------ 2. General coverage replaces narrow regexes


def test_general_profile_retires_kenya_plan_commitments_and_loads_general_rules():
    general = load_profile(GENERAL_PROFILE)
    recall = load_profile(RECALL_PROFILE)
    assert LATEST_PROFILE == GENERAL_PROFILE
    assert general["general_workflow_version"] == "general-v1"
    assert general["action_secondary_linkage"] is True
    assert general["prompt_cache_optimized"] is True
    assert "plan_commitments_version" not in general
    assert "evidence/plan_commitments.py" not in general["files"]
    assert "matching/general_rules.py" in general["files"]
    assert "export/description_cleanup.py" in general["files"]
    assert "plan_commitments_version" in recall
    assert "Ongoing commitments in past or present tense" in general["instructions"]["action_extraction"]
    assert "Multi-sector policy targets" in general["instructions"]["target_matching"]
    assert "second_Roadmap_Action_linkage" in general["instructions"]["action_matching"]
    assert "Status-notice placement" in general["instructions"]["mapping_validation"]


def test_legislative_gaps_general_mode_disables_legacy_rules_and_covers_general_statutory_lists():
    page_text = (
        "AN ACT of Parliament\n"
        "12. The inspector may submit a sample to a designated laboratory for analysis.\n"
        "15. The Cabinet Secretary may make regulations providing for:\n"
        "(a) licensing and certification of seed producers;\n"
        "(b) cold-chain storage standards for horticultural crops;\n"
        "(i) traceability records for exported produce;\n"
    )
    u1 = DocumentUnit("P1", "PDF p. 1", page_text, 1)
    rt = SimpleNamespace(
        record=SimpleNamespace(legal_status=PROPOSED_BILL),
        snapshot=SimpleNamespace(units=[u1], authoritative_pdf_path=None, total_pdf_pages=1),
    )
    # Monkeypatch _native_pages behavior via metadata fallback isn't needed when calling _lettered_items,
    # so pass native text via a real temporary PDF using PyMuPDF.
    import pymupdf as fitz
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        pdf_path = Path(td) / "bill.pdf"
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((50, 50), page_text, fontsize=10)
        doc.save(pdf_path)
        doc.close()
        from policy_mapping_v2.workflow.storage import file_digest
        rt.snapshot.authoritative_pdf_path = pdf_path
        rt.record.authoritative_pdf_sha256 = file_digest(pdf_path)
        legacy_gaps = gaps_by_page(rt, [], {"P1": "C1"}, lettered=False, include_legacy_rules=True, general_lists=False)
        assert "inspection_samples_for_analysis" in legacy_gaps.get("P1", {})
        general_gaps = gaps_by_page(rt, [], {"P1": "C1"}, lettered=True, include_legacy_rules=False, general_lists=True)
        assert "inspection_samples_for_analysis" not in general_gaps.get("P1", {})
        keys = set(general_gaps.get("P1", {}).keys())
        assert "lettered:15(a)" in keys
        assert "lettered:15(b)" in keys
        assert "lettered:15(i)" in keys


def test_plan_coverage_coordinated_cues_splits_general_policy_sentences():
    text = (
        "The national strategy will establish regional seed banks, modern cold-chain storage hubs, "
        "and targeted input vouchers for smallholder farmers."
    )
    u1 = DocumentUnit("D001-P00001", "PDF p. 1", text, 1)
    chunk = DocumentChunk("D001-C0001", "D001", [u1], [], [])
    cues = source_cues(chunk, kind="action", include_coordinated=True)
    coord = [c for c in cues if c["kind"] == "coordinated_item"]
    assert len(coord) == 3
    assert any("regional seed banks" in c["source_cue"] for c in coord)
    assert any("cold-chain storage hubs" in c["source_cue"] for c in coord)
    assert any("input vouchers" in c["source_cue"] for c in coord)


# ------------------------------------------------------------------ 3. Secondary Action linkage & Excel export


def test_action_secondary_linkage_schema_validation_and_excel_export(tmp_path):
    # The paper-baseline layout keeps 13 columns; general-v1 adds the second linkage.
    assert "second_Roadmap_Action_linkage" not in ACTION_COLUMNS
    assert "second_Roadmap_Action_linkage" in ACTION_COLUMNS_WITH_SECONDARY
    assert ACTION_COLUMNS_WITH_SECONDARY.index("second_Roadmap_Action_linkage") == (
        ACTION_COLUMNS_WITH_SECONDARY.index("links_to_which_Roadmap_Action_number") + 1
    )
    assert "second_roadmap_action_number" not in ActionMatchDecision.model_fields

    with pytest.raises(ValueError, match="differ from primary"):
        SecondaryActionMatchDecision(
            candidate_id="A1",
            outcome=MatchOutcome.HIGH,
            roadmap_action_number="3L",
            second_roadmap_action_number="3L",
            evaluated_options=[_assessment("3L")],
            explanation="Duplicate secondary must fail.",
        )

    with pytest.raises(ValueError, match="Excluded match"):
        SecondaryActionMatchDecision(
            candidate_id="A1",
            outcome=MatchOutcome.EXCLUDE,
            second_roadmap_action_number="3L",
            evaluated_options=[_assessment("3L")],
            explanation="Excluded secondary must fail.",
        )

    catalogue = {row["roadmap_action_number"]: row for row in load_profile(GENERAL_PROFILE)["roadmap"]}
    action = PolicyActionCandidate(
        candidate_id="D001-A00001",
        source_id="D001",
        origin_chunk_id="D001-C0001",
        domain=Domain.CROPS,
        policy_action="Establish climate-resilient smallholder market hubs and cold storage.",
        year="2026",
        policy_document="National Agrifood Plan",
        page_or_section="PDF p. 4",
        publisher="Ministry of Agriculture",
        instrument_type=InstrumentType.VISION,
        evidence_quote="Establish climate-resilient smallholder market hubs and cold storage.",
        source_unit_ids=["D001-P00004"],
        atomic_measure="Smallholder market hubs and cold storage",
        extraction_explanation="Dual co-equal intervention.",
    )
    match = SecondaryActionMatchDecision(
        candidate_id="D001-A00001",
        outcome=MatchOutcome.HIGH,
        roadmap_action_number="3L",
        second_roadmap_action_number="7A",
        evaluated_options=[_assessment("3L"), _assessment("7A")],
        explanation="Co-equal fit for 3L and 7A.",
    )
    val = MappingValidationDecision(
        candidate_id="D001-A00001",
        candidate_type=CandidateType.ACTION,
        decision=ReviewDecision.APPROVE,
        validated_outcome=MatchOutcome.HIGH,
        roadmap_action_number="3L",
        second_roadmap_action_number="7A",
        explanation="Both 3L and 7A independently satisfied with co-equal relevance.",
    )
    action_rows, target_rows = finalize_rows(
        country="Testland",
        actions=[action],
        targets=[],
        action_matches=[match],
        target_matches=[],
        mapping_validations=[val],
        roadmap=catalogue,
    )
    assert action_rows[0].second_Roadmap_Action_linkage == "7A"

    xlsx_path = tmp_path / "out.xlsx"
    xlsx_path.write_bytes(build_policy_mapping_rows_workbook(action_rows, target_rows))
    counts = validate_exported_workbook(xlsx_path)
    assert counts == {"policy_actions_rows": 1, "policy_targets_rows": 0}
    wb = load_workbook(xlsx_path, read_only=True)
    headers, row1 = list(wb["Policy Actions"].values)
    assert headers == tuple(ACTION_COLUMNS_WITH_SECONDARY)
    assert row1[headers.index("second_Roadmap_Action_linkage")] == "7A"
    wb.close()


def test_check_review_allows_coequal_other_secondary_under_general_v1_only():
    options = [
        {"roadmap_action_number": "3A", "domain": "Crops", "domain_other_action": False},
        {"roadmap_action_number": "3N", "domain": "Crops", "domain_other_action": True},
        {"roadmap_action_number": "1J", "domain": "Livestock", "domain_other_action": True},
    ]
    review = TargetReview(
        decision=TargetMatchDecision(
            candidate_id="T1",
            outcome=MatchOutcome.MEDIUM,
            roadmap_action_number="3N",
            second_roadmap_action_number="1J",
            evaluated_options=[_assessment("3N"), _assessment("1J")],
            explanation="Multi-sector agrifood GDP target spanning crops and livestock.",
        ),
        specific_tests=[SpecificTest(roadmap_action_number="3A", survives=False, reason="Not crop breeding.")],
        other_tests=[
            SpecificTest(roadmap_action_number="3N", survives=True, reason="Primary crops interventions."),
            SpecificTest(roadmap_action_number="1J", survives=True, reason="Co-equal livestock interventions."),
        ],
    )
    with pytest.raises(ValueError, match="No secondary specific match survived"):
        check_review(review, options, allow_other_secondary=False)
    assert check_review(review, options, allow_other_secondary=True, expected_candidate_id="T1") == []
    with pytest.raises(ValueError, match="candidate_id"):
        check_review(review, options, allow_other_secondary=True, expected_candidate_id="T2")


# ------------------------------------------------------------------ 4. Prompt-cache reuse optimization


def test_prompt_cache_shared_schema_and_prefix_ordering():
    options = [
        {"roadmap_action_number": "3B", "domain": "Crops", "domain_other_action": False},
        {"roadmap_action_number": "3A", "domain": "Crops", "domain_other_action": False},
        {"roadmap_action_number": "3N", "domain": "Crops", "domain_other_action": True},
    ]
    # Revision 7 schemas must be identical across different candidate IDs sharing the same option set.
    m1 = single_review_model("D001-A00001", options, target=False, revision=7)
    m2 = single_review_model("D001-A00002", options, target=False, revision=7)
    assert m1 is m2
    assert m1.__name__ == m2.__name__

    # request_candidates must decode split [shared_message, candidate_message] cleanly.
    shared = {r["roadmap_action_number"]: r for r in sorted(options, key=lambda x: x["roadmap_action_number"])}
    req = {
        "logical": {
            "input": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "input_text",
                            "text": "Static task.\nShared complete Roadmap criteria:\n"
                            + json.dumps(shared, separators=(",", ":")),
                        }
                    ],
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "input_text",
                            "text": "Source isolation key: D001. Review ONLY candidate D001-A00001.\n"
                            + json.dumps(
                                {
                                    "candidate": {"candidate_id": "D001-A00001"},
                                    "roadmap_option_numbers": ["3B", "3A", "3N"],
                                },
                                separators=(",", ":"),
                            ),
                        }
                    ],
                },
            ]
        }
    }
    decoded = request_candidates(req)
    assert len(decoded) == 1
    assert decoded[0][0]["candidate_id"] == "D001-A00001"
    assert [r["roadmap_action_number"] for r in decoded[0][1]] == ["3B", "3A", "3N"]

    # Claude cache breakpoints mark system prompt and shared Roadmap criteria message.
    claude_wire = claude_request(
        {
            "model": "claude-sonnet-4-5",
            "instructions": "Rulebook text.",
            "max_output_tokens": 1000,
            "input": req["logical"]["input"],
            "text": {"format": {"schema": {"type": "object", "properties": {}, "required": []}}},
        },
        compact_audits=False,
        cache_breakpoints=True,
    )
    assert claude_wire["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert claude_wire["messages"][0]["content"][0]["cache_control"] == {"type": "ephemeral"}
    assert "cache_control" not in claude_wire["messages"][1]["content"][0]


def test_validation_payload_places_sorted_shared_roadmap_criteria_before_candidates():
    c0b = {"roadmap_action_number": "0B", "roadmap_action_in_brief": "Action B"}
    c0a = {"roadmap_action_number": "0A", "roadmap_action_in_brief": "Action A"}
    payload = {
        "document_isolation": {"source_id": "D001"},
        "candidates": [
            {
                "candidate_id": "D001-A00001",
                "roadmap_options": [c0b, c0a],
                "roadmap_shortlist_control": {
                    "original_python_shortlist": [c0b, c0a],
                    "agents_3_4_supplied_roadmap_options": [c0b, c0a],
                },
            }
        ],
        "evidence_pages": [],
    }
    items = [{"role": "user", "content": [{"type": "input_text", "text": json.dumps(payload)}]}]
    legacy = compact_validation_input(items)[0]["content"][0]["text"]
    assert list(json.loads(legacy))[-1] == "shared_roadmap_criteria"  # paper-baseline order unchanged
    compacted = compact_validation_input(items, shared_first=True)
    raw = compacted[0]["content"][0]["text"]
    assert raw.startswith('{"shared_roadmap_criteria":{"0A":')
    assert raw.index('"shared_roadmap_criteria"') < raw.index('"candidates"')
    parsed = json.loads(raw)
    assert list(parsed["shared_roadmap_criteria"].keys()) == ["0A", "0B"]
