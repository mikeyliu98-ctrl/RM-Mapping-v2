"""Offline physical-request, provider, cost and durable-logbook contracts."""

from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import BaseModel, ConfigDict

from policy_mapping_workflow.errors import WorkflowStopped
from policy_mapping_workflow.logbook import DurableAuditLogger, TABLES, read_journal
from policy_mapping_workflow.storage import read_json
from policy_mapping_workflow.transport import AgentFactory


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    text: str


class FakeResponse:
    def __init__(self, text='{"text":"source wording"}', *, status="completed"):
        self.id = "response-offline"
        self.model = "gpt-6-luna"
        self.status = status
        self.incomplete_details = None if status == "completed" else {"reason": "max_output_tokens"}
        self.output_text = text
        self.usage = {"input_tokens": 20, "output_tokens": 6, "total_tokens": 26,
            "input_tokens_details": {"cached_tokens": 4}, "output_tokens_details": {"reasoning_tokens": 2}}
        self.service_tier = "default"

    def model_dump(self, **kwargs):
        return deepcopy(vars(self))


class FakeClient:
    def __init__(self, outcomes):
        self.outcomes, self.requests, self.closed = list(outcomes), [], False
        self.responses = SimpleNamespace(create=self.create)
        self.messages = SimpleNamespace(create=self.create)

    def create(self, **request):
        self.requests.append(deepcopy(request))
        result = self.outcomes.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    def close(self):
        self.closed = True


class ServerError(RuntimeError):
    status_code = 503


def parameters(provider="openai", *, attempts=1, **overrides):
    return {"provider": provider, "model": "claude-haiku-5-5" if provider == "claude" else "gpt-6-luna",
        "reasoning_effort": "high", "max_output_tokens": 2000, "timeout_seconds": 30,
        "attempts": attempts, **overrides}


def make_factory(tmp_path, outcomes=(), *, provider="openai", attempts=1,
        before_call=None, secret="offline-opaque-provider-secret", client_factory=None):
    logger = DurableAuditLogger(run_id="offline-test", directory=tmp_path)
    client = FakeClient(outcomes)
    settings = {"agents": {"agent1": parameters(provider, attempts=attempts)}, "include_images": False}
    profile = {"sha256": "profile-hash", "rules_version": "2.6", "instructions": {"action_extraction": "Source-grounded policy extraction"}}
    factory = AgentFactory(settings=settings, profile=profile, run_dir=tmp_path, logger=logger,
        api_keys={provider: secret}, documents=[{"warnings": ["Table uncertainty"], "units": [
            {"unit_id": "D001-P00001", "page_number": 1, "metadata": {"printed_page_label": "i"}}]}],
        client_factory=client_factory or (lambda *_: client), before_call=before_call, sleeper=lambda _: None)
    return factory, client, logger, settings["agents"]["agent1"]


def call(factory, params, **overrides):
    values = {"agent_name": "action_extraction", "agent_number": 1, "parameters": params,
        "instructions": "Extract policy actions from source data", "output_model": Answer,
        "input_items": [{"role": "user", "content": [{"type": "input_text", "text": "Policy source wording"},
            {"type": "input_image", "image_url": "data:image/png;base64,AA=="}]}],
        "audit_context": {"source_id": "D001", "pipeline_stage": "actions", "page_ids": ["D001-P00001"],
            "assigned_page_ids": ["D001-P00001"], "state_before": {"source_unit_ids": ["D001-P00001"]}}}
    return factory.call(**{**values, **overrides})


def saved_calls(tmp_path):
    return sorted((read_json(path) for path in (tmp_path / "calls").glob("*.json")), key=lambda item: item["attempt"])


def test_rate_limit_sets_shared_cooldown_for_retry_and_following_calls(tmp_path):
    class Limited(RuntimeError):
        status_code=429
    factory,client,logger,params=make_factory(tmp_path,
        [Limited('Please try again in 3.312s.'),FakeResponse(),FakeResponse()],attempts=2)
    waits=[]
    factory.sleeper=waits.append
    assert call(factory,params).text=='source wording'
    assert call(factory,params,instructions='A separate source-bound request').text=='source wording'
    assert len(client.requests)==3
    assert sum(delay>3 for delay in waits)>=2
    assert any(row['family']=='events' and row['payload'].get('event_type')=='PROVIDER_RATE_COOLDOWN'
        for row in read_journal(tmp_path/'logbook.jsonl'))


def test_every_physical_retry_has_request_receipt_and_usage(tmp_path):
    factory, client, logger, params = make_factory(tmp_path, [ServerError("retry"), FakeResponse()], attempts=2)
    result = call(factory, params)
    assert result.text == "source wording"
    calls = saved_calls(tmp_path)
    assert [item["status"] for item in calls] == ["failed", "succeeded"]
    assert len(client.requests) == 2
    assert calls[0]["request_id"] == calls[1]["request_id"]
    assert calls[0]["usage"] is None
    assert calls[1]["usage"]["input_tokens"] == 20
    assert calls[1]["usage"]["cached_input_tokens"] == 4
    assert (tmp_path / calls[0]["input_file"]).is_file()
    assert len(logger.snapshot()["agent_io"]) == 2
    assert logger.snapshot()["agent_io"][1]["retry_of_event_id"]
    factory.close()
    assert client.closed and not factory.api_keys


def test_invalid_schema_attempt_keeps_billable_usage_then_retries(tmp_path):
    factory, client, logger, params = make_factory(tmp_path, [FakeResponse('{"unrecognized": true}'), FakeResponse()], attempts=2)
    assert call(factory, params).text == "source wording"
    calls = saved_calls(tmp_path)
    assert [item["status"] for item in calls] == ["failed", "succeeded"]
    assert all(item["usage"]["output_tokens"] == 6 for item in calls)
    assert calls[0]["parsed_response"] is None
    assert len(logger.snapshot()["errors_retries"]) == 2


def test_wrong_schema_is_failed_not_accepted(tmp_path):
    factory, client, logger, params = make_factory(tmp_path, [FakeResponse('{"text":42}')])
    with pytest.raises(RuntimeError, match="action_extraction failed"):
        call(factory, params)
    assert saved_calls(tmp_path)[0]["status"] == "failed"
    assert saved_calls(tmp_path)[0]["usage"]["output_tokens"] == 6
    assert logger.snapshot()["agent_io"][0]["status"] == "FAILED"


def test_claude_flat_wire_decodes_and_locally_validates_canonical_schema(tmp_path):
    wrapped = json.dumps({"response_json": json.dumps({"text": "Canonical policy wording"})})
    native = {"id": "claude-message", "model": "claude-haiku-5-5", "content": [{"type": "text", "text": wrapped}],
        "stop_reason": "end_turn", "usage": {"input_tokens": 10, "cache_read_input_tokens": 3,
            "cache_creation_input_tokens": 2, "output_tokens": 8}}
    factory, client, logger, params = make_factory(tmp_path, [native], provider="claude")
    assert call(factory, params).text == "Canonical policy wording"
    wire = client.requests[0]
    assert set(wire["output_config"]["format"]["schema"]["properties"]) == {"response_json"}
    assert '"text"' in wire["system"]
    assert wire["output_config"]["effort"] == "high"
    assert "store" not in wire and "reasoning" not in wire
    saved = saved_calls(tmp_path)[0]
    assert saved["parsed_response"] == {"text": "Canonical policy wording"}
    assert saved["usage"]["input_tokens"] == 15
    assert saved["usage"]["cached_input_tokens"] == 3
    assert saved["usage"]["cache_write_tokens"] == 2
    request = read_json(tmp_path / saved["input_file"])
    assert request["logical"]["text"]["format"]["schema"]["properties"]["text"]["type"] == "string"


def test_claude_wrapper_does_not_bypass_canonical_type_validation(tmp_path):
    native = {"content": [{"type": "text", "text": '{"response_json":"{\\"text\\":42}"}'}],
        "stop_reason": "end_turn", "usage": {"input_tokens": 10, "output_tokens": 8}}
    factory, client, logger, params = make_factory(tmp_path, [native], provider="claude")
    with pytest.raises(RuntimeError, match="action_extraction failed"):
        call(factory, params)
    assert saved_calls(tmp_path)[0]["status"] == "failed"


def test_stop_guard_prevents_a_physical_request(tmp_path):
    def stop(**kwargs):
        raise WorkflowStopped("Requested stop")
    factory, client, logger, params = make_factory(tmp_path, [FakeResponse()], before_call=stop)
    with pytest.raises(WorkflowStopped):
        call(factory, params)
    assert not client.requests
    assert not saved_calls(tmp_path)
    assert not logger.snapshot()["agent_io"]


@pytest.mark.parametrize("provider,model", [("claude", "gpt-6-luna"), ("openai", "claude-haiku-5-5"), ("unknown", "anything")])
def test_wrong_provider_or_model_is_rejected_before_any_paid_call(tmp_path, provider, model):
    factory, client, logger, params = make_factory(tmp_path, [FakeResponse()])
    with pytest.raises(ValueError, match="provider"):
        call(factory, {**params, "provider": provider, "model": model})
    assert not client.requests
    assert not saved_calls(tmp_path)


def test_exact_credential_strings_never_enter_requests_calls_or_logbook(tmp_path):
    key = "anthropic-opaque-offline-secret-42"
    factory, client, logger, params = make_factory(tmp_path, [FakeResponse(json.dumps({"text": "echo " + key}))], secret=key)
    call(factory, params, instructions="Instructions include " + key,
        input_items=[{"role": "user", "content": [{"type": "input_text", "text": "Source contains " + key}]}],
        audit_context={"state_before": {"text": key}, "page_ids": ["D001-P00001"]})
    logger.checkpoint()
    for path in tmp_path.rglob("*"):
        if path.is_file():
            assert key not in path.read_text(), path.name
    assert key not in json.dumps(logger.snapshot())


def test_error_echoing_credential_is_redacted_everywhere(tmp_path):
    key = "opaque-auth-secret-unique-123"
    factory, client, logger, params = make_factory(tmp_path, [ServerError("upstream echo " + key)], secret=key)
    with pytest.raises(RuntimeError) as caught:
        call(factory, params)
    assert key not in str(caught.value)
    assert key not in (tmp_path / "logbook.jsonl").read_text()
    assert key not in json.dumps(saved_calls(tmp_path))


def test_workspace_identity_is_preserved_in_native_claude_client_cache(tmp_path, monkeypatch):
    from pdf_content_benchmark import providers
    made = []
    class NativeClient:
        def __init__(self, key, params):
            made.append((key, params.claude_workspace_id, params.timeout_seconds))
    monkeypatch.setattr(providers, "ClaudeClient", NativeClient)
    logger = DurableAuditLogger(run_id="offline-workspaces", directory=tmp_path)
    factory = AgentFactory(settings={}, profile={}, run_dir=tmp_path, logger=logger,
        api_keys={"claude": "offline-key"}, documents=[])
    first = factory._client("claude", parameters("claude", claude_workspace_id="wrkspc_one"))
    assert factory._client("claude", parameters("claude", claude_workspace_id="wrkspc_one")) is first
    assert factory._client("claude", parameters("claude", claude_workspace_id="wrkspc_two")) is not first
    assert [value[1] for value in made] == ["wrkspc_one", "wrkspc_two"]


def test_specialized_logbook_families_survive_restart_and_append(tmp_path):
    factory, client, logger, params = make_factory(tmp_path, [FakeResponse()])
    call(factory, params)
    logger.log_candidate_transition(candidate_id="A001", changed_by="Agent 1", pipeline_stage="actions",
        change_type="CREATED", state_after={"text": "Increase access"}, source_id="D001", page_ids=["D001-P00001"])
    logger.log_page_coverage(source_id="D001", document_name="Policy", agent_number=1, pipeline_stage="actions",
        expected_page_ids=["D001-P00001"], assigned_page_ids=["D001-P00001"], processed_page_ids=["D001-P00001"], hard_gate_passed=True)
    logger.log_agent5_audit(source_id="D001", document_name="Policy", operating_mode="omission_audit", pass_number=1, challenge_complete=True)
    logger.log_terminology_call(source_id="D001", candidate_id="A001", source_term="access", source_language="en",
        context_page_ids=["D001-P00001"], terminology_sources=[], document_context_results=[], concepts_returned=[],
        selected_interpretation="source wording", semantic_relationship="literal", authority_note="source retained")
    logger.log_error(pipeline_stage="actions", component="test", error="Recorded diagnostic")
    logger.log_reconciliation(assertion_name="Candidate conservation", passed=True, details={"count": 1})
    logger.update_run_summary(actions=1)
    before = logger.snapshot()
    for family in TABLES:
        assert before[family], family
    restored = DurableAuditLogger.open(tmp_path, run_id=logger.run_id, started_at_utc=logger.started_at_utc)
    assert restored.snapshot() == before
    previous = read_journal(tmp_path / "logbook.jsonl")
    restored.log_candidate_transition(candidate_id="A001", changed_by="Agent 5", pipeline_stage="evidence",
        change_type="VALIDATED", state_after={"text": "Increase access", "validated": True})
    rows = read_journal(tmp_path / "logbook.jsonl")
    assert rows[:len(previous)] == previous
    assert len(rows) > len(previous)
    assert restored.snapshot()["candidate_history"][-1]["state_before_json"] == before["candidate_history"][-1]["state_after_json"]


def test_hash_chain_detects_changed_history(tmp_path):
    logger = DurableAuditLogger(run_id="tamper-test", directory=tmp_path)
    logger.log_event(pipeline_stage="import", event_type="SOURCE_FROZEN", summary="Original")
    path = tmp_path / "logbook.jsonl"
    rows = path.read_text().splitlines()
    item = json.loads(rows[0])
    item["payload"]["summary"] = "Changed"
    rows[0] = json.dumps(item)
    path.write_text("\n".join(rows) + "\n")
    with pytest.raises(ValueError, match="Logbook integrity failure"):
        DurableAuditLogger.open(tmp_path, run_id="tamper-test")


def test_cost_summary_counts_invalid_responses_and_keeps_unknown_usage_explicit():
    from policy_mapping_workflow.catalog import cost_summary
    pricing = {"status": "verified", "input": 1, "cached_input": 0.1, "output": 5}
    snapshot = {"models": {"gpt-6-luna": {"pricing": pricing}}}
    calls = [{"model": "gpt-6-luna", "status": "failed", "usage": {"input_tokens": 100, "output_tokens": 20}},
        {"model": "gpt-6-luna", "status": "succeeded", "usage": {"input_tokens": 200, "output_tokens": 10}}]
    total = cost_summary(calls, snapshot)
    assert total["api_calls"] == 2
    assert total["total_estimated_cost"] == pytest.approx(0.00045)
    mixed = cost_summary([*calls, {"model": "gpt-6-luna", "usage": None}], snapshot)
    assert mixed["total_estimated_cost"] is None
    assert mixed["known_estimated_cost"] == pytest.approx(0.00045)
    assert mixed["usage_complete"] is False


def test_catalog_refresh_uses_only_workflow_cache(tmp_path, monkeypatch):
    import openai
    from pdf_content_benchmark import catalog as source_catalog
    from policy_mapping_workflow import catalog
    calls = []
    class DiscoveryClient:
        def __init__(self, **kwargs):
            assert kwargs["max_retries"] == 0
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
    monkeypatch.setattr(openai, "OpenAI", DiscoveryClient)
    monkeypatch.setattr(catalog, "CACHE", tmp_path / "workflow-cache")
    monkeypatch.setattr(source_catalog, "refresh_catalog", lambda client, **kwargs: calls.append(kwargs) or {"models": []})
    assert catalog.refresh_catalog("openai", "offline-key", verify_pricing=True) == {"models": []}
    assert calls[0]["path"] == tmp_path / "workflow-cache/catalog.json"
    assert calls[0]["verify_pricing"] is True
