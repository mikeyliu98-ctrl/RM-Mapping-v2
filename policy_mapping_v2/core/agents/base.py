"""Shared foundation for specialized policy-mapping agents."""

from __future__ import annotations

import uuid

from policy_mapping_v2.core.audit_logging import PipelineAuditLogger
from policy_mapping_v2.core.config import REQUEST_TIMEOUT_SECONDS, RULES_VERSION
from policy_mapping_v2.core.knowledge_loader import build_instructions
from policy_mapping_v2.core.openai_utils import parse_structured


AGENT_NUMBERS = {
    "action_extraction": 1,
    "target_extraction": 2,
    "action_matching": 3,
    "target_matching": 4,
    "adversarial_validation": 5,
    "mapping_validation": 5,
    "omission_audit": 5,
    "zero_row_challenge": 5,
}


class BaseAgent:
    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        reasoning_effort: str,
        agent_name: str,
        audit_logger: PipelineAuditLogger | None = None,
    ) -> None:
        if not api_key.strip():
            raise ValueError("An OpenAI API key is required.")
        try:
            from openai import OpenAI
        except (ImportError, AttributeError) as exc:
            raise RuntimeError(
                "The OpenAI Python package is required. Run: pip install -r requirements.txt"
            ) from exc
        self.client = OpenAI(api_key=api_key.strip(), timeout=REQUEST_TIMEOUT_SECONDS)
        self.model = model
        self.reasoning_effort = reasoning_effort
        self.agent_name = agent_name
        self.agent_number = AGENT_NUMBERS[agent_name]
        self.audit_logger = audit_logger
        self.instructions = build_instructions(agent_name)

    def structured_call(
        self,
        *,
        input_items: list[dict],
        output_model,
        audit_context: dict | None = None,
    ):
        context = dict(audit_context or {})
        request_id = f"{self.audit_logger.run_id if self.audit_logger else 'unlogged'}-REQ-{uuid.uuid4().hex[:12]}"
        previous_attempt_event_id = ""

        def observe(attempt: dict) -> None:
            nonlocal previous_attempt_event_id
            if self.audit_logger is None:
                return
            parsed = attempt.get("parsed_response")
            status = str(attempt["status"])
            completion = getattr(parsed, "completion", None)
            processed_page_ids = (
                list(getattr(completion, "processed_page_ids", []) or [])
                if status == "SUCCEEDED"
                else []
            )
            if status == "SUCCEEDED" and not processed_page_ids:
                processed_page_ids = list(context.get("page_ids", []))
            event_id = self.audit_logger.log_agent_call(
                request_id=request_id,
                attempt_number=int(attempt["attempt_number"]),
                retry_of_event_id=previous_attempt_event_id,
                status=status,
                agent_number=self.agent_number,
                agent_name=self.agent_name,
                operating_mode=str(context.get("operating_mode", self.agent_name)),
                pipeline_stage=str(context.get("pipeline_stage", self.agent_name)),
                agent_rule_version=RULES_VERSION,
                model_name=self.model,
                model_configuration={
                    "model": self.model,
                    "reasoning_effort": self.reasoning_effort,
                    "output_schema": output_model.__name__,
                },
                instructions=self.instructions,
                structured_input=input_items,
                raw_response=attempt.get("response"),
                parsed_response=parsed,
                validation_result={
                    "status": status,
                    "output_schema": output_model.__name__,
                    "started_at_utc": attempt.get("started_at_utc"),
                    "completed_at_utc": attempt.get("completed_at_utc"),
                },
                state_before=context.get("state_before"),
                state_after=(
                    parsed.model_dump(mode="json")
                    if hasattr(parsed, "model_dump")
                    else parsed
                ) if status == "SUCCEEDED" else context.get("state_before"),
                source_id=str(context.get("source_id", "")),
                document_name=str(context.get("document_name", "")),
                page_ids=context.get("page_ids", []),
                assigned_page_ids=context.get(
                    "assigned_page_ids", context.get("page_ids", [])
                ),
                processed_page_ids=processed_page_ids,
                candidate_ids=context.get("candidate_ids", []),
                parent_candidate_id=str(context.get("parent_candidate_id", "")),
                error=attempt.get("error"),
            )
            if status == "FAILED":
                previous_attempt_event_id = event_id

        return parse_structured(
            client=self.client,
            model=self.model,
            instructions=self.instructions,
            input_items=input_items,
            output_model=output_model,
            reasoning_effort=self.reasoning_effort,
            attempt_observer=observe,
            observer_error_handler=(
                self.audit_logger.record_internal_logging_failure
                if self.audit_logger is not None
                else None
            ),
        )
