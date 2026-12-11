# System audit-log architecture

## Purpose and non-invasive boundary

`PipelineAuditLogger` is a reusable Python event store that observes the existing
five-agent pipeline. It does not select candidates, retrieve different Roadmap
options, alter prompts, or participate in validation decisions. The normal
analytical workbook is still created only by `excel_writer.py` with exactly the
`Policy Actions` and `Policy Targets` sheets.

Agent calls are observed at the shared `BaseAgent.structured_call()` boundary.
The observer receives each physical API attempt, including failed attempts that
are followed by a successful retry. An observer exception is isolated from the
OpenAI call and recorded as an internal logging failure, so it cannot replace a
valid analytical response. System-log serialization and physical validation
occur later in `artifacts.py`; export failures are raised explicitly rather than
silently producing an incomplete log.

## Append-only event model

Every event receives:

- the run-scoped `run_id`;
- a unique `event_id` of the form `<run_id>-E00000001`;
- a lock-protected, monotonically increasing `event_sequence`;
- a UTC timestamp, stage, event type and status;
- relevant source, document, page, candidate, parent-candidate, request and
  retry identifiers; and
- a complete sanitized JSON payload.

Audit records are frozen Pydantic models. Later revisions append new
`Candidate_History` and `Field_Changes` records; they never overwrite earlier
states. Concurrent records are sorted by `event_sequence` when snapshotted or
exported so every sheet remains chronological.

Candidate and field-change rows include `interaction_event_id`. For an
agent-created or agent-revised state, this points to the successful `Agent_IO`
event that supplied the complete interaction. Deterministic Python transitions
have their own event and leave `interaction_event_id` empty unless a triggering
agent interaction exists.

## Excel workbook

The separate workbook is named
`policy_mapping_system_log_<run_id>.xlsx` and contains these stable sheets:

| Sheet | Contents |
|---|---|
| `Run_Summary` | Versions, hashes, model configuration, corpus counts, completion and reconciliation status, filenames and validation results. |
| `Event_Log` | One master chronological row for every agent or Python event. |
| `Agent_IO` | Every Agent 1–5 attempt, rules/model configuration, assigned and processed pages, complete input, raw response, parsed response, validation result, before/after state, error and retry link. |
| `Candidate_History` | One immutable row per candidate state transition, including splits, supersession, rejection, deduplication, routing and final workbook row ID. |
| `Field_Changes` | One row per changed field with before/after values, component, reason, evidence and interaction link. |
| `Page_Coverage` | Independent Agent 1 and Agent 2 expected, assigned, processed, failed and retried page sets plus the hard-gate result. |
| `Agent5_Audit` | Validation, omission passes, missed candidates, rerouting, zero-row challenges, rejections and closure results. |
| `Terminology_Log` | Original term/language, same-document context, controlled sources and concepts, selected semantic relationship and candidate link. Terminology is explicitly identified as semantic support, not policy evidence. |
| `Errors_Retries` | API, schema, batch and pipeline failures with request/attempt/retry IDs and append-only resolution records. |
| `Reconciliation` | Assertions and bidirectional source/page/candidate/final-workbook-row links. |
| `Payload_Parts` | Complete canonical payloads split into deterministic 30,000-character parts with owner/event IDs, part order/count and SHA-256. |

Human-facing sheets contain readable previews and payload hashes. No complete
request, response or candidate state relies on an Excel cell exceeding the
32,767-character limit. `reconstruct_payload_parts()` joins numbered parts and
verifies the SHA-256; `validate_system_log_workbook()` reopens the physical file
and verifies sheets, event order, uniqueness, part completeness, hashes and cell
limits. `reconstruct_candidate_lifecycle_from_workbook()` rehydrates every
ordered state, page set and evidence payload for one candidate directly from the
exported workbook.

## Secret filtering

Nested payloads pass recursively through `sanitize_for_audit()` when logged,
and the complete snapshot is sanitized again before workbook serialization.
Sensitive mapping keys (API keys, authorization,
passwords, credentials, client secrets, access/refresh tokens, session cookies
and private keys), OpenAI-style `sk-...` values, bearer tokens and common secret
environment assignments are replaced with explicit redaction markers. The API
key held by the pipeline is never supplied to the logger. Failed-attempt records
remain immutable as `RETRY_PENDING`; a later successful attempt appends a linked
`RESOLVED_BY_RETRY` record rather than editing the failure.

## Schema changes

- `PolicyMappingResult.system_audit_log` stores the reusable structured snapshot.
  It is excluded from ordinary Pydantic serialization so the existing audit JSON
  and analytical behavior remain unchanged.
- `ExportArtifacts` adds `system_log_filename` and `system_log_bytes`.
- New frozen audit models define events, Agent I/O, candidate history, field
  changes, page coverage, Agent 5 records, terminology, errors/retries and
  reconciliation.
- `AgentIORecord` distinguishes relevant, assigned and processed page IDs.
- Candidate/field records add `interaction_event_id` for exact cross-sheet links.

## Example candidate lifecycle

For candidate `D001-A00001`, a reviewer sees a sequence like:

| Sequence | Component | Change | State/result link |
|---:|---|---|---|
| 21 | Agent 1 | `CREATED` | Extracted candidate, verbatim evidence, locator and page `D001-P001`; linked to the Agent 1 `Agent_IO` event. |
| 25 | Python source gate | `VALIDATED` | Evidence/locator/page-ownership and same-source deduplication gates passed. |
| 31 | Agent 3 | `MATCHED` | Full supplied Roadmap alternatives and initial match decision; linked to the Agent 3 `Agent_IO` event. |
| 36 | Agent 5 | `VALIDATED` | Adversarial mapping decision, corrections or error codes; linked to the Agent 5 `Agent_IO` event. |
| 52 | Python closure | `FINALIZED` | Final disposition `EXPORTED` and `final_workbook_row_id = Policy Actions!2`. |

Every transition also expands into field-level records. A domain or instrument
revision therefore shows its exact old and new values without erasing the Agent
1 state.

Backward tracing starts from `Reconciliation.final_workbook_row_id`, follows the
candidate ID through `Candidate_History`, then follows `interaction_event_id` to
`Agent_IO` and its complete payload, and finally follows the page IDs to the
authoritative source inventory. Inverse tracing starts with a source/page or
candidate ID in `Event_Log`/`Candidate_History` and follows every later event to
its final disposition and workbook row, if any.
