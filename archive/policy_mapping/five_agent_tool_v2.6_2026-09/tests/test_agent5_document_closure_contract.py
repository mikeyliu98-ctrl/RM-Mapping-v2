from agents.result_validation_agent import ResultValidationAgent
from document_processing.chunking import DocumentChunk
from document_processing.readers import DocumentUnit
from schemas import ChunkCompletion, CompletionStatus, OmissionAuditOutput


def test_omission_audit_receives_authoritative_coverage_and_chunk_semantics():
    unit = DocumentUnit(
        unit_id="D001-P001",
        locator="PDF p. 1",
        text="The Ministry shall implement the programme.",
        page_number=1,
    )
    chunk = DocumentChunk(
        chunk_id="D001-C0001",
        source_id="D001",
        primary_units=[unit],
        context_before=[],
        context_after=[],
    )
    coverage_evidence = {
        "source_id": "D001",
        "expected_page_ids": ["D001-P001"],
        "agent_1_action_extraction": {
            "hard_gate_passed": True,
            "processed_page_ids": ["D001-P001"],
            "failed_or_unresolved_page_ids": [],
        },
        "agent_2_target_extraction": {
            "hard_gate_passed": True,
            "processed_page_ids": ["D001-P001"],
            "failed_or_unresolved_page_ids": [],
        },
    }
    captured = {}

    def fake_structured_call(**kwargs):
        captured.update(kwargs)
        return OmissionAuditOutput(
            completion=ChunkCompletion(
                chunk_id=chunk.chunk_id,
                assigned_page_ids=chunk.primary_unit_ids,
                processed_page_ids=chunk.primary_unit_ids,
                completion_status=CompletionStatus.COMPLETE,
            ),
            challenge_complete=True,
            audit_explanation="The assigned page was inspected.",
        )

    agent = object.__new__(ResultValidationAgent)
    agent.structured_call = fake_structured_call
    agent.omission_audit(
        chunk=chunk,
        country="Morocco",
        source_filename="policy.pdf",
        ledger_summary=[],
        pass_number=1,
        coverage_evidence=coverage_evidence,
    )

    task = captured["input_items"][0]["content"][0]["text"]
    assert "deterministic Agent 1/2 coverage evidence" in task
    assert '"hard_gate_passed": true' in task
    assert "challenge_complete describe this assigned chunk only" in task
    assert "even when missed candidates are reported" in task
    assert "proposed_target_description must be a qualitative label" in task
    assert (
        captured["audit_context"]["state_before"][
            "deterministic_coverage_evidence"
        ]
        == coverage_evidence
    )
