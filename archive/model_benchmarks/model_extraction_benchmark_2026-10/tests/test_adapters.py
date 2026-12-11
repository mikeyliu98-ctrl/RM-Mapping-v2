import json
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest

from document_processing.chunking import DocumentChunk
from document_processing.readers import DocumentUnit
from model_extraction_benchmark.adapters import BenchmarkCallError, ResponsesAdapter
from model_extraction_benchmark.config import ModelParameters
from model_extraction_benchmark.tests.conftest import FakeClient, QUOTE


def adapter(client, tmp_path, parameters=None):
    return ResponsesAdapter(client=client, model_id="account-model", parameters=parameters or ModelParameters(),
        run_directory=tmp_path, calls=[], errors=[], sleeper=lambda seconds: None)


def chunk():
    return DocumentChunk(chunk_id="B-C0001", source_id="B", primary_units=[DocumentUnit(
        unit_id="P0001", locator="PDF p. 1", page_number=1, text=QUOTE)], context_before=[], context_after=[])


def test_transient_rate_limit_retries_and_records_each_attempt(tmp_path):
    client = FakeClient()
    original = client.create
    count = 0
    def create(**kwargs):
        nonlocal count
        count += 1
        if count == 1:
            error = RuntimeError("Rate limit")
            error.status_code = 429
            raise error
        return original(**kwargs)
    client.responses.create = create
    call_adapter = adapter(client, tmp_path)
    result = call_adapter.agent("action").run(chunk=chunk(), country="Morocco", source_filename="policy.pdf")
    assert len(result.actions) == 1
    assert len(call_adapter.calls) == 2
    assert call_adapter.calls[0]["error_category"] == "rate_limit"
    assert call_adapter.calls[0]["usage"] is None
    assert call_adapter.calls[1]["usage"]["input_tokens"] == 1000
    assert len(list((tmp_path / "calls").glob("*/*.json"))) == 2


def test_authentication_error_is_not_retried_and_key_is_redacted(tmp_path):
    def create(**kwargs):
        error = RuntimeError("Incorrect key sk-test-secretvalue-12345")
        error.status_code = 401
        raise error
    client = SimpleNamespace(responses=SimpleNamespace(create=create))
    call_adapter = adapter(client, tmp_path)
    with pytest.raises(BenchmarkCallError) as exception:
        call_adapter.agent("action").run(chunk=chunk(), country="", source_filename="policy.pdf")
    assert exception.value.category == "authentication"
    assert len(call_adapter.calls) == 1
    assert "sk-test" not in json.dumps(call_adapter.calls)
    assert "sk-test" not in json.dumps(call_adapter.errors)


def test_parameters_are_never_silently_stripped(tmp_path):
    client = FakeClient()
    parameters = ModelParameters(reasoning_effort="medium", temperature=0.2)
    call_adapter = adapter(client, tmp_path, parameters)
    call_adapter.agent("target").run(chunk=chunk(), country="Morocco", source_filename="policy.pdf")
    assert client.requests[0]["reasoning"] == {"effort": "medium"}
    assert client.requests[0]["temperature"] == 0.2
    assert client.requests[0]["service_tier"] == "default"
    assert client.requests[0]["store"] is False


def test_waiting_request_is_saved_and_reports_elapsed_time(tmp_path):
    heartbeat_received = Event()
    events = []

    def progress(event):
        events.append(event)
        if event.get("phase") == "waiting":
            heartbeat_received.set()

    client = FakeClient()
    original = client.create

    def create(**kwargs):
        pending = list((tmp_path / "calls").glob("*/*.json"))
        assert len(pending) == 1
        call = json.loads(pending[0].read_text())
        assert call["status"] == "running" and call["stage"] == "agent_1_action_extraction"
        assert call["page_ids"] == ["P0001"]
        assert heartbeat_received.wait(2), "No progress while the request was waiting"
        return original(**kwargs)

    client.responses.create = create
    call_adapter = ResponsesAdapter(client=client, model_id="account-model", parameters=ModelParameters(),
        run_directory=tmp_path, calls=[], errors=[], progress=progress, heartbeat_interval=0.01)
    call_adapter.agent("action").run(chunk=chunk(), country="", source_filename="policy.pdf")
    waiting = next(event for event in events if event.get("phase") == "waiting")
    assert waiting["elapsed_seconds"] > 0 and waiting["timeout_seconds"] == 600
    assert "waiting for API" in waiting["message"]
    assert events[-1]["phase"] == "request_succeeded"
    saved = json.loads(next((tmp_path / "calls").glob("*/*.json")).read_text())
    assert saved["status"] == "succeeded"


def test_timeout_reports_failure_and_retry_without_changing_reasoning(tmp_path):
    events = []
    client = FakeClient()
    original = client.create
    count = 0

    def create(**kwargs):
        nonlocal count
        count += 1
        if count == 1:
            raise TimeoutError("Request timed out.")
        return original(**kwargs)

    client.responses.create = create
    call_adapter = adapter(client, tmp_path, ModelParameters(reasoning_effort="xhigh", timeout_seconds=600))
    call_adapter.progress = events.append
    call_adapter.agent("action").run(chunk=chunk(), country="", source_filename="policy.pdf")
    assert [event["phase"] for event in events] == ["request_started", "request_failed", "retry_scheduled", "request_started", "request_succeeded"]
    assert "timeout" in events[1]["message"] and "attempt 2/2" in events[2]["message"]
    assert [call["status"] for call in call_adapter.calls] == ["failed", "succeeded"]
    assert all(call["parameters"]["reasoning_effort"] == "xhigh" for call in call_adapter.calls)
    assert client.requests[0]["reasoning"] == {"effort": "xhigh"}
