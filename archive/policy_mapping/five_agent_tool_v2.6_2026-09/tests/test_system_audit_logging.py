import json
from pathlib import Path
from types import SimpleNamespace

from openpyxl import load_workbook
from pydantic import BaseModel, ValidationError
import pytest

from agents.base import BaseAgent
from audit_logging import (
    PipelineAuditLogger,
    reconstruct_candidate_lifecycle_from_workbook,
    reconstruct_payload_parts,
    validate_system_log_workbook,
)


def test_event_ordering_immutable_history_and_field_level_changes():
    logger = PipelineAuditLogger(run_id="audit-ordering")
    logger.log_event(
        pipeline_stage="run_control",
        event_type="RUN_STARTED",
        summary="started",
    )
    created_event = logger.log_candidate_transition(
        candidate_id="D001-A00001",
        candidate_type="policy_action",
        source_id="D001",
        page_ids=["D001-P001"],
        changed_by="Agent 1",
        pipeline_stage="agent_1_action_extraction",
        change_type="CREATED",
        state_after={
            "candidate": {"domain": "Data", "instrument_type": "Data, information and monitoring system"},
            "status": "PENDING",
        },
        reason="Candidate created.",
    )
    revised_event = logger.log_candidate_transition(
        candidate_id="D001-A00001",
        candidate_type="policy_action",
        source_id="D001",
        page_ids=["D001-P001"],
        changed_by="Agent 3",
        pipeline_stage="agent_3_action_matching",
        change_type="REVISED",
        state_after={
            "candidate": {"domain": "Policy", "instrument_type": "Policy and programme"},
            "status": "MATCHED",
        },
        reason="Full Roadmap criteria changed the proposed classification.",
    )
    logger.log_candidate_transition(
        candidate_id="D001-A00001-S1",
        parent_candidate_id="D001-A00001",
        candidate_type="policy_action",
        source_id="D001",
        page_ids=["D001-P001"],
        changed_by="Python candidate controller",
        pipeline_stage="candidate_atomicity",
        change_type="SPLIT",
        state_after={"status": "SPLIT_CHILD"},
        reason="Synthetic split-history control test.",
    )
    logger.log_candidate_transition(
        candidate_id="D001-A00001",
        candidate_type="policy_action",
        source_id="D001",
        page_ids=["D001-P001"],
        changed_by="Python candidate controller",
        pipeline_stage="candidate_closure",
        change_type="SUPERSEDED",
        state_after={"status": "SUPERSEDED", "superseded_by": "D001-A00001-S1"},
        reason="Synthetic supersession-history control test.",
    )

    sequences = [item.event_sequence for item in logger.events]
    assert sequences == list(range(1, len(sequences) + 1))
    assert len({item.event_id for item in logger.events}) == len(logger.events)
    assert created_event != revised_event

    revised_fields = {
        item.field_name
        for item in logger.field_changes
        if item.event_id == revised_event
    }
    assert "candidate.domain" in revised_fields
    assert "candidate.instrument_type" in revised_fields
    assert "status" in revised_fields
    assert [item.change_type for item in logger.candidate_history][-2:] == ["SPLIT", "SUPERSEDED"]

    with pytest.raises(ValidationError):
        logger.events[0].summary = "mutated"
    snapshot = logger.snapshot()
    snapshot["events"][0]["summary"] = "external mutation"
    assert logger.events[0].summary == "started"


def test_structured_call_preserves_failed_attempt_and_successful_retry(monkeypatch):
    class Output(BaseModel):
        value: str

    class RawResponse:
        status = "completed"

        def __init__(self):
            self.output_parsed = Output(value="accepted")

        def model_dump(self, **_):
            return {"status": self.status, "output": {"value": "accepted"}}

    class Responses:
        def __init__(self):
            self.calls = 0

        def parse(self, **_):
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("temporary schema transport failure")
            return RawResponse()

    logger = PipelineAuditLogger(run_id="retry-run")
    agent = BaseAgent.__new__(BaseAgent)
    agent.client = SimpleNamespace(responses=Responses())
    agent.model = "test-model"
    agent.reasoning_effort = "medium"
    agent.agent_name = "action_extraction"
    agent.agent_number = 1
    agent.audit_logger = logger
    agent.instructions = "Agent 1 rule text"
    monkeypatch.setattr("openai_utils.time.sleep", lambda _: None)
    monkeypatch.setattr("openai_utils.random.uniform", lambda *_: 0)

    output = agent.structured_call(
        input_items=[{"role": "user", "content": [{"type": "input_text", "text": "payload"}]}],
        output_model=Output,
        audit_context={
            "pipeline_stage": "agent_1_action_extraction",
            "operating_mode": "SYSTEMATIC_CANDIDATE_SEARCH",
            "source_id": "D001",
            "document_name": "plan.pdf",
            "page_ids": ["D001-P001"],
            "state_before": {"candidate_count": 0},
        },
    )

    assert output.value == "accepted"
    assert [item.status for item in logger.agent_io] == ["FAILED", "SUCCEEDED"]
    assert logger.agent_io[1].retry_of_event_id == logger.agent_io[0].event_id
    assert logger.agent_io[0].structured_input_json == logger.agent_io[1].structured_input_json
    assert any(item.error_type == "RuntimeError" for item in logger.errors_retries)
    assert any(
        item.resolution_status == "RESOLVED_BY_RETRY"
        and item.retry_of_event_id == logger.agent_io[0].event_id
        for item in logger.errors_retries
    )


def test_page_agent5_terminology_reconciliation_and_rejected_candidate_are_visible():
    logger = PipelineAuditLogger(run_id="linked-run")
    logger.log_page_coverage(
        source_id="D001",
        document_name="plan.pdf",
        agent_number=1,
        pipeline_stage="agent_1_action_extraction",
        expected_page_ids=["D001-P001", "D001-P002"],
        assigned_page_ids=["D001-P001", "D001-P002"],
        processed_page_ids=["D001-P001", "D001-P002"],
        retried_page_ids=["D001-P002"],
        hard_gate_passed=True,
    )
    logger.log_agent5_audit(
        source_id="D001",
        document_name="plan.pdf",
        operating_mode="OMISSION_AUDIT",
        pass_number=1,
        challenge_complete=True,
        potential_missed_candidate_ids=["D001-A00002"],
        rerouted_candidate_ids=["D001-A00002"],
        resulting_disposition="REROUTED_TO_NORMAL_PIPELINE",
    )
    logger.log_terminology_call(
        source_id="D001",
        candidate_id="D001-A00002",
        source_term="agroecology",
        source_language="en",
        context_page_ids=["D001-P002"],
        terminology_sources=["same-document context", "agrovoc-2026.json"],
        document_context_results=[{"page_id": "D001-P002", "context": "..."}],
        concepts_returned=[{"preferred_label": "agroecology"}],
        selected_interpretation="agroecology",
        semantic_relationship="EXACT",
        authority_note="Terminology is semantic support, not policy evidence.",
    )
    logger.log_candidate_transition(
        candidate_id="D001-A00003",
        candidate_type="policy_action",
        source_id="D001",
        page_ids=["D001-P002"],
        changed_by="Python deterministic gate",
        pipeline_stage="candidate_source_gate",
        change_type="REJECTED",
        state_after={"status": "REJECTED", "error_code": "NON_VERBATIM_QUOTE"},
        reason="Evidence was not verbatim.",
    )
    logger.log_reconciliation(
        assertion_name="candidate_to_final_workbook_trace",
        passed=True,
        source_id="D001",
        candidate_id="D001-A00002",
        page_ids=["D001-P002"],
        final_workbook_row_id="Policy Actions!2",
        final_disposition="EXPORTED",
        details={"inverse_trace_key": ["D001-P002"]},
    )

    assert logger.page_coverage[0].hard_gate_passed
    assert "D001-A00002" in logger.agent5_audit[0].rerouted_candidate_ids_json
    assert logger.terminology_log[0].semantic_relationship == "EXACT"
    assert logger.candidate_lifecycle("D001-A00003")[0]["change_type"] == "REJECTED"
    assert logger.reconciliation[0].final_workbook_row_id == "Policy Actions!2"


def test_excel_payload_chunking_secret_redaction_and_lifecycle_reconstruction(tmp_path: Path):
    logger = PipelineAuditLogger(run_id="workbook-run")
    long_payload = "PAGE-CONTENT-" + ("x" * 70_000)
    event_id = logger.log_agent_call(
        request_id="REQ-LONG",
        attempt_number=1,
        status="SUCCEEDED",
        agent_number=5,
        agent_name="mapping_validation",
        operating_mode="VALIDATION",
        pipeline_stage="agent_5_mapping_validation",
        agent_rule_version="2.6",
        model_name="test-model",
        model_configuration={"model": "test-model", "api_key": "sk-secret123456789"},
        instructions="Do not expose Authorization: Bearer secret-token-value",
        structured_input={
            "api_key": "sk-secret123456789",
            "authorization": "Bearer secret-token-value",
            "full_page_payload": long_payload,
        },
        raw_response={"output": "ok"},
        parsed_response={"decision": "APPROVE"},
        validation_result={"schema": "passed"},
        state_before={"status": "MATCHED"},
        state_after={"status": "VALIDATED"},
        source_id="D001",
        page_ids=["D001-P001"],
        candidate_ids=["D001-A00001"],
    )
    logger.log_candidate_transition(
        candidate_id="D001-A00001",
        candidate_type="policy_action",
        source_id="D001",
        page_ids=["D001-P001"],
        changed_by="Agent 1",
        pipeline_stage="agent_1_action_extraction",
        change_type="CREATED",
        state_after={"status": "CREATED", "full_payload": "initial"},
        reason="Created.",
    )
    candidate_event = logger.log_candidate_transition(
        candidate_id="D001-A00001",
        candidate_type="policy_action",
        source_id="D001",
        page_ids=["D001-P001"],
        changed_by="Agent 5",
        pipeline_stage="agent_5_mapping_validation",
        change_type="VALIDATED",
        state_after={"status": "VALIDATED", "full_payload": long_payload},
        reason="Validated.",
    )
    path = tmp_path / "policy_mapping_system_log_workbook-run.xlsx"
    path.write_bytes(logger.export_excel())

    counts = validate_system_log_workbook(path)
    assert counts["events"] == 3
    assert counts["payload_parts"] > 10
    reconstructed = json.loads(
        reconstruct_payload_parts(
            path,
            owner_type="Agent_IO",
            owner_id="REQ-LONG",
            event_id=event_id,
            payload_name="structured_input",
        )
    )
    assert reconstructed["full_page_payload"] == long_payload
    assert reconstructed["api_key"] == "[REDACTED]"
    assert reconstructed["authorization"] == "[REDACTED]"
    candidate_state = json.loads(
        reconstruct_payload_parts(
            path,
            owner_type="Candidate_History",
            owner_id="D001-A00001",
            event_id=candidate_event,
            payload_name="state_after",
        )
    )
    assert candidate_state["full_payload"] == long_payload
    lifecycle = reconstruct_candidate_lifecycle_from_workbook(
        path,
        candidate_id="D001-A00001",
    )
    assert [item["change_type"] for item in lifecycle] == ["CREATED", "VALIDATED"]
    assert lifecycle[0]["state_after"]["status"] == "CREATED"
    assert lifecycle[1]["state_after"]["full_payload"] == long_payload

    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        all_text = "\n".join(
            str(value)
            for sheet in workbook.worksheets
            for row in sheet.iter_rows(values_only=True)
            for value in row
            if value is not None
        )
    finally:
        workbook.close()
    assert "sk-secret123456789" not in all_text
    assert "secret-token-value" not in all_text


def test_agent_io_accepts_every_agent_number():
    logger = PipelineAuditLogger(run_id="five-agent-run")
    for number, name in (
        (1, "action_extraction"),
        (2, "target_extraction"),
        (3, "action_matching"),
        (4, "target_matching"),
        (5, "mapping_validation"),
    ):
        logger.log_agent_call(
            request_id=f"REQ-{number}",
            attempt_number=1,
            status="SUCCEEDED",
            agent_number=number,
            agent_name=name,
            operating_mode=name.upper(),
            pipeline_stage=name,
            agent_rule_version="2.6",
            model_name="test-model",
            model_configuration={"reasoning_effort": "medium"},
            instructions=f"Agent {number} instructions",
            structured_input={"agent": number},
            raw_response={"agent": number},
            parsed_response={"agent": number},
            validation_result={"passed": True},
            state_before={"step": number - 1},
            state_after={"step": number},
        )
    assert {item.agent_number for item in logger.agent_io} == {1, 2, 3, 4, 5}
