"""Append-only, secret-safe audit logging and system-log workbook export.

The logger records immutable JSON snapshots while the analytical pipeline is
running.  Excel serialization is deliberately deferred until artifact export so
the same in-memory representation can later be written to JSON, SQLite, or a
database without changing the analytical workflow.
"""

from __future__ import annotations

from dataclasses import asdict, is_dataclass
from datetime import datetime, timezone
from enum import Enum
from hashlib import sha256
from io import BytesIO
import base64
import json
from pathlib import Path
import re
import threading
from typing import Any, Iterable

from openpyxl import load_workbook
from pydantic import BaseModel, ConfigDict, Field
import xlsxwriter


EXCEL_PAYLOAD_PART_CHARS = 30_000
EXCEL_VISIBLE_PREVIEW_CHARS = 1_800
SYSTEM_LOG_SHEETS = [
    "Run_Summary",
    "Event_Log",
    "Agent_IO",
    "Candidate_History",
    "Field_Changes",
    "Page_Coverage",
    "Agent5_Audit",
    "Terminology_Log",
    "Errors_Retries",
    "Reconciliation",
    "Payload_Parts",
]


class AuditLoggingError(RuntimeError):
    """The system-log layer could not serialize or validate its deliverable."""


class FrozenAuditModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class AuditEvent(FrozenAuditModel):
    event_sequence: int
    event_id: str
    run_id: str
    timestamp_utc: str
    pipeline_stage: str
    event_type: str
    status: str = "RECORDED"
    component: str = "Python"
    agent_number: int | None = None
    agent_name: str = ""
    operating_mode: str = ""
    source_id: str = ""
    document_name: str = ""
    page_ids_json: str = "[]"
    candidate_ids_json: str = "[]"
    parent_candidate_id: str = ""
    request_id: str = ""
    attempt_number: int | None = None
    retry_of_event_id: str = ""
    summary: str = ""
    payload_json: str = "{}"


class AgentIORecord(FrozenAuditModel):
    event_sequence: int
    event_id: str
    run_id: str
    timestamp_utc: str
    request_id: str
    attempt_number: int
    retry_of_event_id: str = ""
    status: str
    agent_number: int
    agent_name: str
    operating_mode: str = ""
    pipeline_stage: str
    agent_rule_version: str
    model_name: str
    model_configuration_json: str
    source_id: str = ""
    document_name: str = ""
    page_ids_json: str = "[]"
    assigned_page_ids_json: str = "[]"
    processed_page_ids_json: str = "[]"
    candidate_ids_json: str = "[]"
    parent_candidate_id: str = ""
    instructions_json: str = '""'
    structured_input_json: str = "[]"
    raw_response_json: str = "null"
    parsed_response_json: str = "null"
    validation_result_json: str = "{}"
    state_before_json: str = "null"
    state_after_json: str = "null"
    error_json: str = "null"


class CandidateHistoryRecord(FrozenAuditModel):
    event_sequence: int
    event_id: str
    run_id: str
    timestamp_utc: str
    candidate_id: str
    parent_candidate_id: str = ""
    candidate_type: str = ""
    source_id: str = ""
    page_ids_json: str = "[]"
    changed_by: str
    pipeline_stage: str
    change_type: str
    interaction_event_id: str = ""
    reason: str = ""
    supporting_evidence_json: str = "null"
    state_before_json: str = "null"
    state_after_json: str = "null"
    final_workbook_row_id: str = ""


class FieldChangeRecord(FrozenAuditModel):
    event_sequence: int
    event_id: str
    run_id: str
    timestamp_utc: str
    candidate_id: str
    changed_by: str
    pipeline_stage: str
    field_name: str
    value_before_json: str
    value_after_json: str
    change_type: str
    interaction_event_id: str = ""
    reason: str = ""
    supporting_evidence_json: str = "null"


class PageCoverageRecord(FrozenAuditModel):
    event_sequence: int
    event_id: str
    run_id: str
    timestamp_utc: str
    source_id: str
    document_name: str
    agent_number: int
    pipeline_stage: str
    chunk_id: str = ""
    attempt_number: int = 1
    expected_page_ids_json: str = "[]"
    assigned_page_ids_json: str = "[]"
    processed_page_ids_json: str = "[]"
    failed_page_ids_json: str = "[]"
    retried_page_ids_json: str = "[]"
    hard_gate_passed: bool
    explanation: str = ""


class Agent5AuditRecord(FrozenAuditModel):
    event_sequence: int
    event_id: str
    run_id: str
    timestamp_utc: str
    source_id: str
    document_name: str
    operating_mode: str
    pass_number: int | None = None
    challenge_complete: bool | None = None
    zero_row_closeable: bool | None = None
    potential_missed_candidate_ids_json: str = "[]"
    rerouted_candidate_ids_json: str = "[]"
    rejected_candidates_json: str = "[]"
    resulting_disposition: str = ""
    details_json: str = "{}"


class TerminologyLogRecord(FrozenAuditModel):
    event_sequence: int
    event_id: str
    run_id: str
    timestamp_utc: str
    source_id: str
    candidate_id: str
    source_term: str
    source_language: str
    context_page_ids_json: str
    terminology_sources_json: str
    document_context_results_json: str
    concepts_returned_json: str
    selected_interpretation: str
    semantic_relationship: str
    authority_note: str


class ErrorRetryRecord(FrozenAuditModel):
    event_sequence: int
    event_id: str
    run_id: str
    timestamp_utc: str
    pipeline_stage: str
    component: str
    source_id: str = ""
    candidate_ids_json: str = "[]"
    page_ids_json: str = "[]"
    request_id: str = ""
    attempt_number: int | None = None
    retry_of_event_id: str = ""
    error_type: str
    error_message: str
    resolution_status: str = "UNRESOLVED"
    details_json: str = "{}"


class ReconciliationRecord(FrozenAuditModel):
    event_sequence: int
    event_id: str
    run_id: str
    timestamp_utc: str
    assertion_name: str
    passed: bool
    source_id: str = ""
    candidate_id: str = ""
    page_ids_json: str = "[]"
    final_workbook_row_id: str = ""
    final_disposition: str = ""
    details_json: str = "{}"


_SENSITIVE_KEY_FRAGMENTS = (
    "api_key",
    "apikey",
    "authorization",
    "password",
    "passwd",
    "credential",
    "client_secret",
    "access_token",
    "refresh_token",
    "session_cookie",
    "private_key",
)
_OPENAI_KEY_RE = re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b")
_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+\-/]+=*")
_ENV_SECRET_RE = re.compile(
    r"(?i)(OPENAI_API_KEY|API_KEY|AUTHORIZATION|PASSWORD|CLIENT_SECRET)\s*=\s*([^\s;]+)"
)


def _is_sensitive_key(key: object) -> bool:
    folded = str(key).strip().casefold().replace("-", "_")
    return any(fragment in folded for fragment in _SENSITIVE_KEY_FRAGMENTS)


def _redact_text(value: str) -> str:
    value = _OPENAI_KEY_RE.sub("[REDACTED_OPENAI_API_KEY]", value)
    value = _BEARER_RE.sub("Bearer [REDACTED]", value)
    return _ENV_SECRET_RE.sub(lambda match: f"{match.group(1)}=[REDACTED]", value)


def sanitize_for_audit(value: Any) -> Any:
    """Return a deep, JSON-safe, deterministic copy with credentials removed."""

    if isinstance(value, BaseModel):
        value = value.model_dump(mode="json")
    elif is_dataclass(value):
        value = asdict(value)
    elif isinstance(value, Enum):
        return value.value
    elif isinstance(value, Path):
        return str(value)
    elif isinstance(value, datetime):
        return value.isoformat()
    elif isinstance(value, bytes):
        return {
            "encoding": "base64",
            "sha256": sha256(value).hexdigest(),
            "content": base64.b64encode(value).decode("ascii"),
        }

    if isinstance(value, dict):
        clean: dict[str, Any] = {}
        for key in sorted(value, key=lambda item: str(item)):
            name = str(key)
            clean[name] = "[REDACTED]" if _is_sensitive_key(name) else sanitize_for_audit(value[key])
        return clean
    if isinstance(value, (list, tuple)):
        return [sanitize_for_audit(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return [sanitize_for_audit(item) for item in sorted(value, key=lambda item: str(item))]
    if isinstance(value, str):
        return _redact_text(value)
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if hasattr(value, "model_dump"):
        return sanitize_for_audit(value.model_dump(mode="json"))
    if hasattr(value, "to_dict"):
        return sanitize_for_audit(value.to_dict())
    return _redact_text(repr(value))


def canonical_json(value: Any) -> str:
    return json.dumps(
        sanitize_for_audit(value),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _json_list(values: Iterable[Any] | None) -> str:
    return canonical_json(list(values or []))


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json_preview(payload_json: str, limit: int = EXCEL_VISIBLE_PREVIEW_CHARS) -> str:
    if len(payload_json) <= limit:
        return payload_json
    omitted = len(payload_json) - limit
    return payload_json[:limit] + f" … [preview shortened by {omitted} characters; full JSON in Payload_Parts]"


def _payload_hash(payload_json: str) -> str:
    return sha256(payload_json.encode("utf-8")).hexdigest()


def _payload_part_count(payload_json: str) -> int:
    return max(1, (len(payload_json) + EXCEL_PAYLOAD_PART_CHARS - 1) // EXCEL_PAYLOAD_PART_CHARS)


def _flatten_json(value: Any, prefix: str = "") -> dict[str, Any]:
    if isinstance(value, dict):
        flattened: dict[str, Any] = {}
        for key in sorted(value):
            child = f"{prefix}.{key}" if prefix else str(key)
            flattened.update(_flatten_json(value[key], child))
        return flattened or {prefix or "__state__": {}}
    # Lists remain atomic: a list edit is one auditable field change and the
    # complete list is preserved in the linked payload.
    return {prefix or "__state__": value}


class PipelineAuditLogger:
    """Thread-safe append-only event store for one policy-mapping run."""

    def __init__(self, *, run_id: str, started_at_utc: str | None = None) -> None:
        self.run_id = run_id
        self.started_at_utc = started_at_utc or _utc_now()
        self._lock = threading.RLock()
        self._sequence = 0
        self._events: list[AuditEvent] = []
        self._agent_io: list[AgentIORecord] = []
        self._candidate_history: list[CandidateHistoryRecord] = []
        self._field_changes: list[FieldChangeRecord] = []
        self._page_coverage: list[PageCoverageRecord] = []
        self._agent5_audit: list[Agent5AuditRecord] = []
        self._terminology_log: list[TerminologyLogRecord] = []
        self._errors_retries: list[ErrorRetryRecord] = []
        self._reconciliation: list[ReconciliationRecord] = []
        self._candidate_latest_json: dict[str, str] = {}
        self._run_summary: dict[str, Any] = {
            "run_id": run_id,
            "started_at_utc": self.started_at_utc,
        }
        self._logging_errors: list[str] = []

    @property
    def events(self) -> tuple[AuditEvent, ...]:
        return self._chronological(self._events)

    @property
    def agent_io(self) -> tuple[AgentIORecord, ...]:
        return self._chronological(self._agent_io)

    @property
    def candidate_history(self) -> tuple[CandidateHistoryRecord, ...]:
        return self._chronological(self._candidate_history)

    @property
    def field_changes(self) -> tuple[FieldChangeRecord, ...]:
        return self._chronological(self._field_changes)

    @property
    def page_coverage(self) -> tuple[PageCoverageRecord, ...]:
        return self._chronological(self._page_coverage)

    @property
    def agent5_audit(self) -> tuple[Agent5AuditRecord, ...]:
        return self._chronological(self._agent5_audit)

    @property
    def terminology_log(self) -> tuple[TerminologyLogRecord, ...]:
        return self._chronological(self._terminology_log)

    @property
    def errors_retries(self) -> tuple[ErrorRetryRecord, ...]:
        return self._chronological(self._errors_retries)

    @property
    def reconciliation(self) -> tuple[ReconciliationRecord, ...]:
        return self._chronological(self._reconciliation)

    @staticmethod
    def _chronological(records):
        return tuple(
            sorted(
                records,
                key=lambda item: (
                    item.event_sequence,
                    getattr(item, "candidate_id", ""),
                    getattr(item, "field_name", ""),
                ),
            )
        )

    def record_internal_logging_failure(self, error: Exception | str) -> None:
        with self._lock:
            self._logging_errors.append(_redact_text(str(error)))

    def _append_event(
        self,
        *,
        pipeline_stage: str,
        event_type: str,
        status: str = "RECORDED",
        component: str = "Python",
        agent_number: int | None = None,
        agent_name: str = "",
        operating_mode: str = "",
        source_id: str = "",
        document_name: str = "",
        page_ids: Iterable[str] | None = None,
        candidate_ids: Iterable[str] | None = None,
        parent_candidate_id: str = "",
        request_id: str = "",
        attempt_number: int | None = None,
        retry_of_event_id: str = "",
        summary: str = "",
        payload: Any = None,
    ) -> AuditEvent:
        with self._lock:
            self._sequence += 1
            event = AuditEvent(
                event_sequence=self._sequence,
                event_id=f"{self.run_id}-E{self._sequence:08d}",
                run_id=self.run_id,
                timestamp_utc=_utc_now(),
                pipeline_stage=pipeline_stage,
                event_type=event_type,
                status=status,
                component=component,
                agent_number=agent_number,
                agent_name=agent_name,
                operating_mode=operating_mode,
                source_id=source_id,
                document_name=document_name,
                page_ids_json=_json_list(page_ids),
                candidate_ids_json=_json_list(candidate_ids),
                parent_candidate_id=parent_candidate_id,
                request_id=request_id,
                attempt_number=attempt_number,
                retry_of_event_id=retry_of_event_id,
                summary=_redact_text(summary),
                payload_json=canonical_json(payload if payload is not None else {}),
            )
            self._events.append(event)
            return event

    def log_event(self, **kwargs) -> str:
        return self._append_event(**kwargs).event_id

    def log_agent_call(
        self,
        *,
        request_id: str,
        attempt_number: int,
        status: str,
        agent_number: int,
        agent_name: str,
        operating_mode: str,
        pipeline_stage: str,
        agent_rule_version: str,
        model_name: str,
        model_configuration: Any,
        instructions: str,
        structured_input: Any,
        raw_response: Any,
        parsed_response: Any,
        validation_result: Any,
        state_before: Any,
        state_after: Any,
        source_id: str = "",
        document_name: str = "",
        page_ids: Iterable[str] | None = None,
        assigned_page_ids: Iterable[str] | None = None,
        processed_page_ids: Iterable[str] | None = None,
        candidate_ids: Iterable[str] | None = None,
        parent_candidate_id: str = "",
        error: Any = None,
        retry_of_event_id: str = "",
    ) -> str:
        relevant_pages = list(page_ids or [])
        assigned_pages = list(
            assigned_page_ids if assigned_page_ids is not None else relevant_pages
        )
        processed_pages = list(
            processed_page_ids
            if processed_page_ids is not None
            else (relevant_pages if status.upper() == "SUCCEEDED" else [])
        )
        event = self._append_event(
            pipeline_stage=pipeline_stage,
            event_type=f"AGENT_CALL_{status.upper()}",
            status=status.upper(),
            component=f"Agent {agent_number}",
            agent_number=agent_number,
            agent_name=agent_name,
            operating_mode=operating_mode,
            source_id=source_id,
            document_name=document_name,
            page_ids=relevant_pages,
            candidate_ids=candidate_ids,
            parent_candidate_id=parent_candidate_id,
            request_id=request_id,
            attempt_number=attempt_number,
            retry_of_event_id=retry_of_event_id,
            summary=f"Agent {agent_number} {status.lower()} attempt {attempt_number}.",
            payload={
                "model_configuration": model_configuration,
                "instructions": instructions,
                "structured_input": structured_input,
                "raw_response": raw_response,
                "parsed_response": parsed_response,
                "validation_result": validation_result,
                "state_before": state_before,
                "state_after": state_after,
                "error": error,
            },
        )
        record = AgentIORecord(
            event_sequence=event.event_sequence,
            event_id=event.event_id,
            run_id=self.run_id,
            timestamp_utc=event.timestamp_utc,
            request_id=request_id,
            attempt_number=attempt_number,
            retry_of_event_id=retry_of_event_id,
            status=status.upper(),
            agent_number=agent_number,
            agent_name=agent_name,
            operating_mode=operating_mode,
            pipeline_stage=pipeline_stage,
            agent_rule_version=agent_rule_version,
            model_name=model_name,
            model_configuration_json=canonical_json(model_configuration),
            source_id=source_id,
            document_name=document_name,
            page_ids_json=canonical_json(relevant_pages),
            assigned_page_ids_json=canonical_json(assigned_pages),
            processed_page_ids_json=canonical_json(processed_pages),
            candidate_ids_json=_json_list(candidate_ids),
            parent_candidate_id=parent_candidate_id,
            instructions_json=canonical_json(instructions),
            structured_input_json=canonical_json(structured_input),
            raw_response_json=canonical_json(raw_response),
            parsed_response_json=canonical_json(parsed_response),
            validation_result_json=canonical_json(validation_result),
            state_before_json=canonical_json(state_before),
            state_after_json=canonical_json(state_after),
            error_json=canonical_json(error),
        )
        with self._lock:
            self._agent_io.append(record)
        if status.upper() == "FAILED":
            with self._lock:
                self._append_error_record(
                    event=event,
                    error=error,
                    resolution_status="RETRY_PENDING",
                    details={"request_id": request_id, "attempt_number": attempt_number},
                )
        elif retry_of_event_id:
            with self._lock:
                self._append_error_record(
                    event=event,
                    error={
                        "type": "RetryResolution",
                        "message": (
                            f"Successful attempt {attempt_number} resolved prior failed event "
                            f"{retry_of_event_id}."
                        ),
                    },
                    resolution_status="RESOLVED_BY_RETRY",
                    details={
                        "request_id": request_id,
                        "successful_attempt_number": attempt_number,
                        "resolved_event_id": retry_of_event_id,
                    },
                )
        return event.event_id

    def log_candidate_transition(
        self,
        *,
        candidate_id: str,
        changed_by: str,
        pipeline_stage: str,
        change_type: str,
        state_after: Any,
        state_before: Any = None,
        candidate_type: str = "",
        source_id: str = "",
        page_ids: Iterable[str] | None = None,
        parent_candidate_id: str = "",
        reason: str = "",
        supporting_evidence: Any = None,
        final_workbook_row_id: str = "",
        interaction_event_id: str = "",
    ) -> str:
        with self._lock:
            relevant_pages = list(page_ids or [])
            if state_before is None and candidate_id in self._candidate_latest_json:
                before_json = self._candidate_latest_json[candidate_id]
            else:
                before_json = canonical_json(state_before)
            after_json = canonical_json(state_after)
            if not interaction_event_id:
                interaction_event_id = self._infer_interaction_event_id(
                    candidate_id=candidate_id,
                    source_id=source_id,
                    page_ids=relevant_pages,
                    changed_by=changed_by,
                )
            event = self._append_event(
                pipeline_stage=pipeline_stage,
                event_type=f"CANDIDATE_{change_type.upper()}",
                status="RECORDED",
                component=changed_by,
                source_id=source_id,
                page_ids=relevant_pages,
                candidate_ids=[candidate_id],
                parent_candidate_id=parent_candidate_id,
                summary=reason or f"Candidate {candidate_id} {change_type.lower()}.",
                payload={
                    "candidate_id": candidate_id,
                    "state_before": json.loads(before_json),
                    "state_after": json.loads(after_json),
                    "supporting_evidence": supporting_evidence,
                    "final_workbook_row_id": final_workbook_row_id,
                    "interaction_event_id": interaction_event_id,
                },
            )
            history = CandidateHistoryRecord(
                event_sequence=event.event_sequence,
                event_id=event.event_id,
                run_id=self.run_id,
                timestamp_utc=event.timestamp_utc,
                candidate_id=candidate_id,
                parent_candidate_id=parent_candidate_id,
                candidate_type=candidate_type,
                source_id=source_id,
                page_ids_json=canonical_json(relevant_pages),
                changed_by=changed_by,
                pipeline_stage=pipeline_stage,
                change_type=change_type.upper(),
                interaction_event_id=interaction_event_id,
                reason=_redact_text(reason),
                supporting_evidence_json=canonical_json(supporting_evidence),
                state_before_json=before_json,
                state_after_json=after_json,
                final_workbook_row_id=final_workbook_row_id,
            )
            self._candidate_history.append(history)
            self._candidate_latest_json[candidate_id] = after_json

            before_flat = _flatten_json(json.loads(before_json))
            after_flat = _flatten_json(json.loads(after_json))
            changed_fields = [
                name
                for name in sorted(set(before_flat) | set(after_flat))
                if before_flat.get(name) != after_flat.get(name)
            ]
            if not changed_fields:
                changed_fields = ["__state__"]
                before_flat["__state__"] = json.loads(before_json)
                after_flat["__state__"] = json.loads(after_json)
            for field_name in changed_fields:
                self._field_changes.append(
                    FieldChangeRecord(
                        event_sequence=event.event_sequence,
                        event_id=event.event_id,
                        run_id=self.run_id,
                        timestamp_utc=event.timestamp_utc,
                        candidate_id=candidate_id,
                        changed_by=changed_by,
                        pipeline_stage=pipeline_stage,
                        field_name=field_name,
                        value_before_json=canonical_json(before_flat.get(field_name)),
                        value_after_json=canonical_json(after_flat.get(field_name)),
                        change_type=change_type.upper(),
                        interaction_event_id=interaction_event_id,
                        reason=_redact_text(reason),
                        supporting_evidence_json=canonical_json(supporting_evidence),
                    )
                )
            return event.event_id

    def _infer_interaction_event_id(
        self,
        *,
        candidate_id: str,
        source_id: str,
        page_ids: list[str],
        changed_by: str,
    ) -> str:
        match = re.search(r"\bAgent\s+([1-5])\b", changed_by, flags=re.IGNORECASE)
        if not match:
            return ""
        agent_number = int(match.group(1))
        pages = set(page_ids)
        for record in reversed(self._agent_io):
            if record.agent_number != agent_number or record.status != "SUCCEEDED":
                continue
            if source_id and record.source_id and record.source_id != source_id:
                continue
            candidates = set(json.loads(record.candidate_ids_json))
            if candidate_id in candidates:
                return record.event_id
            record_pages = set(json.loads(record.page_ids_json))
            if not candidates and pages and pages.intersection(record_pages):
                return record.event_id
        return ""

    def log_page_coverage(
        self,
        *,
        source_id: str,
        document_name: str,
        agent_number: int,
        pipeline_stage: str,
        expected_page_ids: Iterable[str],
        assigned_page_ids: Iterable[str],
        processed_page_ids: Iterable[str],
        failed_page_ids: Iterable[str] = (),
        retried_page_ids: Iterable[str] = (),
        hard_gate_passed: bool,
        chunk_id: str = "",
        attempt_number: int = 1,
        explanation: str = "",
    ) -> str:
        assigned = list(assigned_page_ids)
        processed = list(processed_page_ids)
        failed = list(failed_page_ids)
        retried = list(retried_page_ids)
        expected = list(expected_page_ids)
        event = self._append_event(
            pipeline_stage=pipeline_stage,
            event_type="PAGE_COVERAGE_GATE",
            status="PASSED" if hard_gate_passed else "FAILED",
            component=f"Agent {agent_number} coverage controller",
            agent_number=agent_number,
            source_id=source_id,
            document_name=document_name,
            page_ids=assigned,
            attempt_number=attempt_number,
            summary=explanation,
            payload={
                "expected_page_ids": expected,
                "assigned_page_ids": assigned,
                "processed_page_ids": processed,
                "failed_page_ids": failed,
                "retried_page_ids": retried,
                "hard_gate_passed": hard_gate_passed,
            },
        )
        with self._lock:
            self._page_coverage.append(
                PageCoverageRecord(
                    event_sequence=event.event_sequence,
                    event_id=event.event_id,
                    run_id=self.run_id,
                    timestamp_utc=event.timestamp_utc,
                    source_id=source_id,
                    document_name=document_name,
                    agent_number=agent_number,
                    pipeline_stage=pipeline_stage,
                    chunk_id=chunk_id,
                    attempt_number=attempt_number,
                    expected_page_ids_json=canonical_json(expected),
                    assigned_page_ids_json=canonical_json(assigned),
                    processed_page_ids_json=canonical_json(processed),
                    failed_page_ids_json=canonical_json(failed),
                    retried_page_ids_json=canonical_json(retried),
                    hard_gate_passed=hard_gate_passed,
                    explanation=_redact_text(explanation),
                )
            )
        return event.event_id

    def log_agent5_audit(
        self,
        *,
        source_id: str,
        document_name: str,
        operating_mode: str,
        pass_number: int | None,
        challenge_complete: bool | None,
        zero_row_closeable: bool | None = None,
        potential_missed_candidate_ids: Iterable[str] = (),
        rerouted_candidate_ids: Iterable[str] = (),
        rejected_candidates: Any = None,
        resulting_disposition: str = "",
        details: Any = None,
    ) -> str:
        missed = list(potential_missed_candidate_ids)
        rerouted = list(rerouted_candidate_ids)
        event = self._append_event(
            pipeline_stage=f"agent_5_{operating_mode.casefold()}",
            event_type="AGENT5_AUDIT_RESULT",
            status="COMPLETE" if challenge_complete else "INCOMPLETE",
            component="Agent 5 / Python routing controller",
            agent_number=5,
            agent_name="adversarial_validation",
            operating_mode=operating_mode,
            source_id=source_id,
            document_name=document_name,
            candidate_ids=[*missed, *rerouted],
            summary=f"Agent 5 {operating_mode} pass {pass_number or 0} recorded.",
            payload={
                "potential_missed_candidate_ids": missed,
                "rerouted_candidate_ids": rerouted,
                "rejected_candidates": rejected_candidates,
                "challenge_complete": challenge_complete,
                "zero_row_closeable": zero_row_closeable,
                "resulting_disposition": resulting_disposition,
                "details": details,
            },
        )
        with self._lock:
            self._agent5_audit.append(
                Agent5AuditRecord(
                    event_sequence=event.event_sequence,
                    event_id=event.event_id,
                    run_id=self.run_id,
                    timestamp_utc=event.timestamp_utc,
                    source_id=source_id,
                    document_name=document_name,
                    operating_mode=operating_mode,
                    pass_number=pass_number,
                    challenge_complete=challenge_complete,
                    zero_row_closeable=zero_row_closeable,
                    potential_missed_candidate_ids_json=canonical_json(missed),
                    rerouted_candidate_ids_json=canonical_json(rerouted),
                    rejected_candidates_json=canonical_json(rejected_candidates),
                    resulting_disposition=resulting_disposition,
                    details_json=canonical_json(details),
                )
            )
        return event.event_id

    def log_terminology_call(
        self,
        *,
        source_id: str,
        candidate_id: str,
        source_term: str,
        source_language: str,
        context_page_ids: Iterable[str],
        terminology_sources: Any,
        document_context_results: Any,
        concepts_returned: Any,
        selected_interpretation: str,
        semantic_relationship: str,
        authority_note: str,
    ) -> str:
        event = self._append_event(
            pipeline_stage="controlled_terminology",
            event_type="TERMINOLOGY_LOOKUP",
            component="TerminologyService",
            source_id=source_id,
            page_ids=context_page_ids,
            candidate_ids=[candidate_id],
            summary=f"Terminology lookup for {source_term!r}; policy evidence authority unchanged.",
            payload={
                "source_term": source_term,
                "source_language": source_language,
                "terminology_sources": terminology_sources,
                "document_context_results": document_context_results,
                "concepts_returned": concepts_returned,
                "selected_interpretation": selected_interpretation,
                "semantic_relationship": semantic_relationship,
                "authority_note": authority_note,
            },
        )
        with self._lock:
            self._terminology_log.append(
                TerminologyLogRecord(
                    event_sequence=event.event_sequence,
                    event_id=event.event_id,
                    run_id=self.run_id,
                    timestamp_utc=event.timestamp_utc,
                    source_id=source_id,
                    candidate_id=candidate_id,
                    source_term=source_term,
                    source_language=source_language,
                    context_page_ids_json=_json_list(context_page_ids),
                    terminology_sources_json=canonical_json(terminology_sources),
                    document_context_results_json=canonical_json(document_context_results),
                    concepts_returned_json=canonical_json(concepts_returned),
                    selected_interpretation=selected_interpretation,
                    semantic_relationship=semantic_relationship,
                    authority_note=authority_note,
                )
            )
        return event.event_id

    def _append_error_record(
        self,
        *,
        event: AuditEvent,
        error: Any,
        resolution_status: str,
        details: Any,
    ) -> None:
        if isinstance(error, BaseException):
            error_type = type(error).__name__
            error_message = str(error)
        elif isinstance(error, dict):
            error_type = str(error.get("type", "Error"))
            error_message = str(error.get("message", error))
        else:
            error_type = type(error).__name__ if error is not None else "Error"
            error_message = str(error or "")
        self._errors_retries.append(
            ErrorRetryRecord(
                event_sequence=event.event_sequence,
                event_id=event.event_id,
                run_id=self.run_id,
                timestamp_utc=event.timestamp_utc,
                pipeline_stage=event.pipeline_stage,
                component=event.component,
                source_id=event.source_id,
                candidate_ids_json=event.candidate_ids_json,
                page_ids_json=event.page_ids_json,
                request_id=event.request_id,
                attempt_number=event.attempt_number,
                retry_of_event_id=event.retry_of_event_id,
                error_type=error_type,
                error_message=_redact_text(error_message),
                resolution_status=resolution_status,
                details_json=canonical_json(details),
            )
        )

    def log_error(
        self,
        *,
        pipeline_stage: str,
        component: str,
        error: Exception | str | dict,
        source_id: str = "",
        candidate_ids: Iterable[str] = (),
        page_ids: Iterable[str] = (),
        request_id: str = "",
        attempt_number: int | None = None,
        retry_of_event_id: str = "",
        resolution_status: str = "UNRESOLVED",
        details: Any = None,
    ) -> str:
        event = self._append_event(
            pipeline_stage=pipeline_stage,
            event_type="ERROR_OR_RETRY",
            status="FAILED" if resolution_status == "UNRESOLVED" else resolution_status,
            component=component,
            source_id=source_id,
            candidate_ids=candidate_ids,
            page_ids=page_ids,
            request_id=request_id,
            attempt_number=attempt_number,
            retry_of_event_id=retry_of_event_id,
            summary=str(error),
            payload={"error": error, "details": details, "resolution_status": resolution_status},
        )
        with self._lock:
            self._append_error_record(
                event=event,
                error=error,
                resolution_status=resolution_status,
                details=details,
            )
        return event.event_id

    def log_reconciliation(
        self,
        *,
        assertion_name: str,
        passed: bool,
        details: Any,
        source_id: str = "",
        candidate_id: str = "",
        page_ids: Iterable[str] = (),
        final_workbook_row_id: str = "",
        final_disposition: str = "",
    ) -> str:
        event = self._append_event(
            pipeline_stage="reconciliation",
            event_type="RECONCILIATION_ASSERTION",
            status="PASSED" if passed else "FAILED",
            component="Python reconciliation controller",
            source_id=source_id,
            page_ids=page_ids,
            candidate_ids=[candidate_id] if candidate_id else [],
            summary=assertion_name,
            payload={
                "details": details,
                "final_workbook_row_id": final_workbook_row_id,
                "final_disposition": final_disposition,
            },
        )
        with self._lock:
            self._reconciliation.append(
                ReconciliationRecord(
                    event_sequence=event.event_sequence,
                    event_id=event.event_id,
                    run_id=self.run_id,
                    timestamp_utc=event.timestamp_utc,
                    assertion_name=assertion_name,
                    passed=passed,
                    source_id=source_id,
                    candidate_id=candidate_id,
                    page_ids_json=_json_list(page_ids),
                    final_workbook_row_id=final_workbook_row_id,
                    final_disposition=final_disposition,
                    details_json=canonical_json(details),
                )
            )
        return event.event_id

    def update_run_summary(self, *, emit_event: bool = True, **values: Any) -> None:
        clean = sanitize_for_audit(values)
        with self._lock:
            self._run_summary.update(clean)
        if emit_event:
            self._append_event(
                pipeline_stage="run_control",
                event_type="RUN_SUMMARY_UPDATED",
                component="PipelineAuditLogger",
                summary="Run summary metadata updated.",
                payload=clean,
            )

    def candidate_lifecycle(self, candidate_id: str) -> list[dict[str, Any]]:
        return [
            item.model_dump(mode="json")
            for item in self.candidate_history
            if item.candidate_id == candidate_id
        ]

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "schema_version": "1.0",
                "run_id": self.run_id,
                "started_at_utc": self.started_at_utc,
                "run_summary": sanitize_for_audit(self._run_summary),
                "logging_errors": list(self._logging_errors),
                "events": [item.model_dump(mode="json") for item in self.events],
                "agent_io": [item.model_dump(mode="json") for item in self.agent_io],
                "candidate_history": [item.model_dump(mode="json") for item in self.candidate_history],
                "field_changes": [item.model_dump(mode="json") for item in self.field_changes],
                "page_coverage": [item.model_dump(mode="json") for item in self.page_coverage],
                "agent5_audit": [item.model_dump(mode="json") for item in self.agent5_audit],
                "terminology_log": [item.model_dump(mode="json") for item in self.terminology_log],
                "errors_retries": [item.model_dump(mode="json") for item in self.errors_retries],
                "reconciliation": [item.model_dump(mode="json") for item in self.reconciliation],
            }

    @classmethod
    def from_snapshot(cls, snapshot: dict[str, Any]) -> "PipelineAuditLogger":
        logger = cls(
            run_id=str(snapshot["run_id"]),
            started_at_utc=str(snapshot.get("started_at_utc") or _utc_now()),
        )
        mappings = (
            ("_events", "events", AuditEvent),
            ("_agent_io", "agent_io", AgentIORecord),
            ("_candidate_history", "candidate_history", CandidateHistoryRecord),
            ("_field_changes", "field_changes", FieldChangeRecord),
            ("_page_coverage", "page_coverage", PageCoverageRecord),
            ("_agent5_audit", "agent5_audit", Agent5AuditRecord),
            ("_terminology_log", "terminology_log", TerminologyLogRecord),
            ("_errors_retries", "errors_retries", ErrorRetryRecord),
            ("_reconciliation", "reconciliation", ReconciliationRecord),
        )
        for attribute, key, model in mappings:
            setattr(logger, attribute, [model.model_validate(item) for item in snapshot.get(key, [])])
        logger._sequence = max((item.event_sequence for item in logger._events), default=0)
        logger._run_summary = sanitize_for_audit(snapshot.get("run_summary", {}))
        logger._logging_errors = [_redact_text(str(item)) for item in snapshot.get("logging_errors", [])]
        for item in logger._candidate_history:
            logger._candidate_latest_json[item.candidate_id] = item.state_after_json
        return logger

    def export_excel(self) -> bytes:
        return build_system_log_workbook(self.snapshot())


def _append_payload_rows(
    rows: list[dict[str, Any]],
    *,
    owner_type: str,
    owner_id: str,
    event_id: str,
    payload_name: str,
    payload_json: str,
) -> tuple[str, int]:
    digest = _payload_hash(payload_json)
    count = _payload_part_count(payload_json)
    for index in range(count):
        start = index * EXCEL_PAYLOAD_PART_CHARS
        rows.append(
            {
                "owner_type": owner_type,
                "owner_id": owner_id,
                "event_id": event_id,
                "payload_name": payload_name,
                "payload_part_number": index + 1,
                "payload_part_count": count,
                "payload_sha256": digest,
                "encoding": "UTF-8 JSON",
                "payload_content": payload_json[start:start + EXCEL_PAYLOAD_PART_CHARS],
            }
        )
    return digest, count


def _payload_columns(
    payload_rows: list[dict[str, Any]],
    *,
    owner_type: str,
    owner_id: str,
    event_id: str,
    payload_name: str,
    payload_json: str,
) -> dict[str, Any]:
    digest, count = _append_payload_rows(
        payload_rows,
        owner_type=owner_type,
        owner_id=owner_id,
        event_id=event_id,
        payload_name=payload_name,
        payload_json=payload_json,
    )
    return {
        f"{payload_name}_preview": _json_preview(payload_json),
        f"{payload_name}_sha256": digest,
        f"{payload_name}_part_count": count,
    }


def _record_rows(
    records: list[dict[str, Any]],
    *,
    payload_fields: list[str],
    owner_type: str,
    owner_id_field: str,
    payload_rows: list[dict[str, Any]],
    owner_id_suffix_field: str | None = None,
) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    for item in records:
        row = {key: value for key, value in item.items() if key not in payload_fields}
        event_id = str(item.get("event_id", ""))
        owner_id = str(item.get(owner_id_field, event_id))
        if owner_id_suffix_field:
            owner_id = f"{owner_id}::{item.get(owner_id_suffix_field, '')}"
        for field in payload_fields:
            payload_json = str(item.get(field, "null"))
            payload_name = field.removesuffix("_json")
            row.update(
                _payload_columns(
                    payload_rows,
                    owner_type=owner_type,
                    owner_id=owner_id,
                    event_id=event_id,
                    payload_name=payload_name,
                    payload_json=payload_json,
                )
            )
        output.append(row)
    return output


def _export_columns(model: type[BaseModel], payload_fields: list[str]) -> list[str]:
    """Return the stable visible-sheet schema used for empty and populated logs."""

    columns = [name for name in model.model_fields if name not in payload_fields]
    for field in payload_fields:
        payload_name = field.removesuffix("_json")
        columns.extend(
            [
                f"{payload_name}_preview",
                f"{payload_name}_sha256",
                f"{payload_name}_part_count",
            ]
        )
    return columns


def _visible_cell(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (bool, int, float)):
        return value
    text = str(value)
    if len(text) <= EXCEL_PAYLOAD_PART_CHARS:
        return text
    omitted = len(text) - EXCEL_VISIBLE_PREVIEW_CHARS
    return text[:EXCEL_VISIBLE_PREVIEW_CHARS] + (
        f" … [visible value shortened by {omitted} characters; full record is linked in Payload_Parts]"
    )


def _column_width(header: str) -> int:
    folded = header.casefold()
    if any(token in folded for token in ("preview", "message", "summary", "reason", "explanation")):
        return 46
    if any(token in folded for token in ("timestamp", "sha256", "event_id", "request_id", "candidate_id")):
        return 25
    if "payload_content" in folded:
        return 90
    if any(token in folded for token in ("page_ids", "candidate_ids", "sources")):
        return 30
    return min(max(len(header) + 2, 12), 24)


def _write_tabular_sheet(workbook, name: str, rows: list[dict[str, Any]], columns: list[str]) -> None:
    if len(rows) >= 1_048_575:
        raise AuditLoggingError(f"{name} exceeds the Excel row limit.")
    worksheet = workbook.add_worksheet(name)
    worksheet.hide_gridlines(2)
    worksheet.freeze_panes(1, 0)
    worksheet.set_row(0, 34)
    header_format = workbook.add_format(
        {
            "bold": True,
            "font_color": "#FFFFFF",
            "bg_color": "#1F4E78",
            "align": "center",
            "valign": "vcenter",
            "text_wrap": True,
            "bottom": 2,
            "bottom_color": "#15324B",
        }
    )
    text_format = workbook.add_format(
        {"font_color": "#102033", "valign": "top", "text_wrap": True}
    )
    number_format = workbook.add_format({"font_color": "#102033", "valign": "top", "num_format": "0"})
    boolean_format = workbook.add_format({"font_color": "#102033", "valign": "top", "align": "center"})
    for column_index, column in enumerate(columns):
        worksheet.write_string(0, column_index, column, header_format)
        worksheet.set_column(column_index, column_index, _column_width(column))
    for row_index, row in enumerate(rows, start=1):
        worksheet.set_row(row_index, 34 if name != "Payload_Parts" else 58)
        for column_index, column in enumerate(columns):
            value = _visible_cell(row.get(column))
            if isinstance(value, bool):
                worksheet.write_boolean(row_index, column_index, value, boolean_format)
            elif isinstance(value, (int, float)) and not isinstance(value, bool):
                worksheet.write_number(row_index, column_index, value, number_format)
            elif value == "":
                worksheet.write_blank(row_index, column_index, None, text_format)
            else:
                worksheet.write_string(row_index, column_index, str(value), text_format)
    last_row = max(0, len(rows))
    if rows:
        safe_table_name = re.sub(r"[^A-Za-z0-9_]", "", name) + "Table"
        worksheet.add_table(
            0,
            0,
            last_row,
            len(columns) - 1,
            {
                "name": safe_table_name,
                "style": "Table Style Medium 2",
                "columns": [{"header": column, "header_format": header_format} for column in columns],
                "autofilter": True,
            },
        )
    else:
        worksheet.autofilter(0, 0, 0, len(columns) - 1)


def build_system_log_workbook(snapshot: dict[str, Any]) -> bytes:
    """Create the separate human- and machine-readable system-log workbook."""

    snapshot = sanitize_for_audit(snapshot)
    payload_rows: list[dict[str, Any]] = []
    run_id = str(snapshot["run_id"])
    summary_payload = canonical_json(snapshot.get("run_summary", {}))
    summary_hash, summary_parts = _append_payload_rows(
        payload_rows,
        owner_type="Run_Summary",
        owner_id=run_id,
        event_id="",
        payload_name="run_summary",
        payload_json=summary_payload,
    )
    summary = dict(snapshot.get("run_summary", {}))
    summary.update(
        {
            "schema_version": snapshot.get("schema_version", "1.0"),
            "run_id": run_id,
            "event_count": len(snapshot.get("events", [])),
            "agent_call_attempt_count": len(snapshot.get("agent_io", [])),
            "candidate_transition_count": len(snapshot.get("candidate_history", [])),
            "field_change_count": len(snapshot.get("field_changes", [])),
            "page_coverage_record_count": len(snapshot.get("page_coverage", [])),
            "agent5_audit_record_count": len(snapshot.get("agent5_audit", [])),
            "terminology_call_count": len(snapshot.get("terminology_log", [])),
            "error_retry_count": len(snapshot.get("errors_retries", [])),
            "reconciliation_record_count": len(snapshot.get("reconciliation", [])),
            "internal_logging_errors": snapshot.get("logging_errors", []),
            "run_summary_sha256": summary_hash,
            "run_summary_part_count": summary_parts,
        }
    )
    summary_rows = [
        {"field": key, "value": _json_preview(canonical_json(value))}
        for key, value in sorted(summary.items())
    ]

    event_rows = _record_rows(
        snapshot.get("events", []),
        payload_fields=["page_ids_json", "candidate_ids_json", "payload_json"],
        owner_type="Event_Log",
        owner_id_field="event_id",
        payload_rows=payload_rows,
    )
    agent_rows = _record_rows(
        snapshot.get("agent_io", []),
        payload_fields=[
            "page_ids_json",
            "assigned_page_ids_json",
            "processed_page_ids_json",
            "candidate_ids_json",
            "model_configuration_json",
            "instructions_json",
            "structured_input_json",
            "raw_response_json",
            "parsed_response_json",
            "validation_result_json",
            "state_before_json",
            "state_after_json",
            "error_json",
        ],
        owner_type="Agent_IO",
        owner_id_field="request_id",
        payload_rows=payload_rows,
    )
    candidate_rows = _record_rows(
        snapshot.get("candidate_history", []),
        payload_fields=["page_ids_json", "supporting_evidence_json", "state_before_json", "state_after_json"],
        owner_type="Candidate_History",
        owner_id_field="candidate_id",
        payload_rows=payload_rows,
    )
    field_rows = _record_rows(
        snapshot.get("field_changes", []),
        payload_fields=["value_before_json", "value_after_json", "supporting_evidence_json"],
        owner_type="Field_Changes",
        owner_id_field="candidate_id",
        payload_rows=payload_rows,
        owner_id_suffix_field="field_name",
    )
    page_rows = _record_rows(
        snapshot.get("page_coverage", []),
        payload_fields=[
            "expected_page_ids_json",
            "assigned_page_ids_json",
            "processed_page_ids_json",
            "failed_page_ids_json",
            "retried_page_ids_json",
        ],
        owner_type="Page_Coverage",
        owner_id_field="event_id",
        payload_rows=payload_rows,
    )
    agent5_rows = _record_rows(
        snapshot.get("agent5_audit", []),
        payload_fields=[
            "potential_missed_candidate_ids_json",
            "rerouted_candidate_ids_json",
            "rejected_candidates_json",
            "details_json",
        ],
        owner_type="Agent5_Audit",
        owner_id_field="event_id",
        payload_rows=payload_rows,
    )
    terminology_rows = _record_rows(
        snapshot.get("terminology_log", []),
        payload_fields=[
            "context_page_ids_json",
            "terminology_sources_json",
            "document_context_results_json",
            "concepts_returned_json",
        ],
        owner_type="Terminology_Log",
        owner_id_field="candidate_id",
        payload_rows=payload_rows,
    )
    error_rows = _record_rows(
        snapshot.get("errors_retries", []),
        payload_fields=["candidate_ids_json", "page_ids_json", "details_json"],
        owner_type="Errors_Retries",
        owner_id_field="event_id",
        payload_rows=payload_rows,
    )
    reconciliation_rows = _record_rows(
        snapshot.get("reconciliation", []),
        payload_fields=["page_ids_json", "details_json"],
        owner_type="Reconciliation",
        owner_id_field="event_id",
        payload_rows=payload_rows,
    )

    sheet_rows = {
        "Run_Summary": summary_rows,
        "Event_Log": event_rows,
        "Agent_IO": agent_rows,
        "Candidate_History": candidate_rows,
        "Field_Changes": field_rows,
        "Page_Coverage": page_rows,
        "Agent5_Audit": agent5_rows,
        "Terminology_Log": terminology_rows,
        "Errors_Retries": error_rows,
        "Reconciliation": reconciliation_rows,
        "Payload_Parts": payload_rows,
    }
    fallback_columns = {
        "Run_Summary": ["field", "value"],
        "Event_Log": _export_columns(
            AuditEvent,
            ["page_ids_json", "candidate_ids_json", "payload_json"],
        ),
        "Agent_IO": _export_columns(
            AgentIORecord,
            [
                "page_ids_json",
                "assigned_page_ids_json",
                "processed_page_ids_json",
                "candidate_ids_json",
                "model_configuration_json",
                "instructions_json",
                "structured_input_json",
                "raw_response_json",
                "parsed_response_json",
                "validation_result_json",
                "state_before_json",
                "state_after_json",
                "error_json",
            ],
        ),
        "Candidate_History": _export_columns(
            CandidateHistoryRecord,
            ["page_ids_json", "supporting_evidence_json", "state_before_json", "state_after_json"],
        ),
        "Field_Changes": _export_columns(
            FieldChangeRecord,
            ["value_before_json", "value_after_json", "supporting_evidence_json"],
        ),
        "Page_Coverage": _export_columns(
            PageCoverageRecord,
            [
                "expected_page_ids_json",
                "assigned_page_ids_json",
                "processed_page_ids_json",
                "failed_page_ids_json",
                "retried_page_ids_json",
            ],
        ),
        "Agent5_Audit": _export_columns(
            Agent5AuditRecord,
            [
                "potential_missed_candidate_ids_json",
                "rerouted_candidate_ids_json",
                "rejected_candidates_json",
                "details_json",
            ],
        ),
        "Terminology_Log": _export_columns(
            TerminologyLogRecord,
            [
                "context_page_ids_json",
                "terminology_sources_json",
                "document_context_results_json",
                "concepts_returned_json",
            ],
        ),
        "Errors_Retries": _export_columns(
            ErrorRetryRecord,
            ["candidate_ids_json", "page_ids_json", "details_json"],
        ),
        "Reconciliation": _export_columns(
            ReconciliationRecord,
            ["page_ids_json", "details_json"],
        ),
        "Payload_Parts": [
            "owner_type",
            "owner_id",
            "event_id",
            "payload_name",
            "payload_part_number",
            "payload_part_count",
            "payload_sha256",
            "encoding",
            "payload_content",
        ],
    }

    output = BytesIO()
    workbook = xlsxwriter.Workbook(
        output,
        {
            "in_memory": True,
            "constant_memory": False,
            "strings_to_formulas": False,
            "strings_to_urls": False,
        },
    )
    workbook.set_properties(
        {
            "title": f"Policy Mapping System Log {run_id}",
            "subject": "Append-only audit trail for the five-agent policy mapping pipeline",
            "author": "FAO Global Roadmap Policy Mapping Tool",
            "comments": "Payload_Parts preserves complete UTF-8 JSON without Excel cell truncation.",
        }
    )
    for sheet_name in SYSTEM_LOG_SHEETS:
        rows = sheet_rows[sheet_name]
        columns = list(rows[0]) if rows else fallback_columns[sheet_name]
        _write_tabular_sheet(workbook, sheet_name, rows, columns)
    workbook.close()
    output.seek(0)
    return output.getvalue()


def validate_system_log_workbook(path: Path) -> dict[str, int]:
    """Reopen the physical workbook and prove sequence and payload integrity."""

    if not path.exists() or path.stat().st_size == 0:
        raise AuditLoggingError("System-log workbook is missing or empty.")
    workbook = load_workbook(path, read_only=True, data_only=False)
    try:
        if workbook.sheetnames != SYSTEM_LOG_SHEETS:
            raise AuditLoggingError(f"Unexpected system-log sheets: {workbook.sheetnames}")
        event_sheet = workbook["Event_Log"]
        event_headers = [cell.value for cell in next(event_sheet.iter_rows(min_row=1, max_row=1))]
        sequence_index = event_headers.index("event_sequence")
        event_id_index = event_headers.index("event_id")
        sequences: list[int] = []
        event_ids: list[str] = []
        for row in event_sheet.iter_rows(min_row=2, values_only=True):
            if row[event_id_index] in (None, ""):
                continue
            sequences.append(int(row[sequence_index]))
            event_ids.append(str(row[event_id_index]))
        if sequences != sorted(sequences) or len(sequences) != len(set(sequences)):
            raise AuditLoggingError("Event_Log sequence is not strictly monotonic and unique.")
        if len(event_ids) != len(set(event_ids)):
            raise AuditLoggingError("Event_Log event_id values are not unique.")

        payload_sheet = workbook["Payload_Parts"]
        payload_headers = [cell.value for cell in next(payload_sheet.iter_rows(min_row=1, max_row=1))]
        payload_groups: dict[tuple[str, str, str, str, str], list[tuple[int, int, str]]] = {}
        for row in payload_sheet.iter_rows(min_row=2, values_only=True):
            values = dict(zip(payload_headers, row))
            if not values.get("payload_name"):
                continue
            key = (
                str(values.get("owner_type") or ""),
                str(values.get("owner_id") or ""),
                str(values.get("event_id") or ""),
                str(values.get("payload_name") or ""),
                str(values.get("payload_sha256") or ""),
            )
            payload_groups.setdefault(key, []).append(
                (
                    int(values["payload_part_number"]),
                    int(values["payload_part_count"]),
                    str(values.get("payload_content") or ""),
                )
            )
        for key, parts in payload_groups.items():
            ordered = sorted(parts)
            expected_count = ordered[0][1]
            if [item[0] for item in ordered] != list(range(1, expected_count + 1)):
                raise AuditLoggingError(f"Payload parts are incomplete for {key}.")
            reconstructed = "".join(item[2] for item in ordered)
            if _payload_hash(reconstructed) != key[-1]:
                raise AuditLoggingError(f"Payload hash mismatch for {key}.")

        for sheet in workbook.worksheets:
            for row in sheet.iter_rows(values_only=True):
                for value in row:
                    if isinstance(value, str) and len(value) > 32_767:
                        raise AuditLoggingError(
                            f"Excel cell limit exceeded in {sheet.title}."
                        )
        return {
            "events": len(event_ids),
            "agent_calls": max(workbook["Agent_IO"].max_row - 1, 0),
            "candidate_transitions": max(workbook["Candidate_History"].max_row - 1, 0),
            "field_changes": max(workbook["Field_Changes"].max_row - 1, 0),
            "payload_parts": max(workbook["Payload_Parts"].max_row - 1, 0),
        }
    finally:
        workbook.close()


def reconstruct_payload_parts(
    path: Path,
    *,
    owner_type: str,
    owner_id: str,
    payload_name: str,
    event_id: str | None = None,
) -> str:
    """Reconstruct one complete serialized payload from the exported workbook."""

    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        sheet = workbook["Payload_Parts"]
        headers = [cell.value for cell in next(sheet.iter_rows(min_row=1, max_row=1))]
        matching: list[tuple[int, str, str]] = []
        for row in sheet.iter_rows(min_row=2, values_only=True):
            values = dict(zip(headers, row))
            if (
                values.get("owner_type") == owner_type
                and values.get("owner_id") == owner_id
                and values.get("payload_name") == payload_name
                and (event_id is None or values.get("event_id") == event_id)
            ):
                matching.append(
                    (
                        int(values["payload_part_number"]),
                        str(values.get("payload_content") or ""),
                        str(values.get("payload_sha256") or ""),
                    )
                )
        if not matching:
            raise KeyError((owner_type, owner_id, payload_name, event_id))
        hashes = {item[2] for item in matching}
        if len(hashes) != 1:
            raise AuditLoggingError(
                "Payload selection is ambiguous; supply event_id to choose one record."
            )
        matching.sort()
        reconstructed = "".join(item[1] for item in matching)
        expected_hash = matching[0][2]
        if _payload_hash(reconstructed) != expected_hash:
            raise AuditLoggingError("Reconstructed payload hash mismatch.")
        return reconstructed
    finally:
        workbook.close()


def reconstruct_candidate_lifecycle_from_workbook(
    path: Path,
    *,
    candidate_id: str,
) -> list[dict[str, Any]]:
    """Rehydrate every immutable state transition for one exported candidate."""

    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        sheet = workbook["Candidate_History"]
        headers = [cell.value for cell in next(sheet.iter_rows(min_row=1, max_row=1))]
        rows = [
            dict(zip(headers, row))
            for row in sheet.iter_rows(min_row=2, values_only=True)
            if dict(zip(headers, row)).get("candidate_id") == candidate_id
        ]
    finally:
        workbook.close()

    lifecycle: list[dict[str, Any]] = []
    payload_names = ("page_ids", "supporting_evidence", "state_before", "state_after")
    for row in rows:
        event_id = str(row["event_id"])
        hydrated = {
            key: value
            for key, value in row.items()
            if not any(
                key == f"{name}_{suffix}"
                for name in payload_names
                for suffix in ("preview", "sha256", "part_count")
            )
        }
        for payload_name in payload_names:
            serialized = reconstruct_payload_parts(
                path,
                owner_type="Candidate_History",
                owner_id=candidate_id,
                event_id=event_id,
                payload_name=payload_name,
            )
            hydrated[payload_name] = json.loads(serialized)
        lifecycle.append(hydrated)
    return sorted(lifecycle, key=lambda item: int(item["event_sequence"]))
