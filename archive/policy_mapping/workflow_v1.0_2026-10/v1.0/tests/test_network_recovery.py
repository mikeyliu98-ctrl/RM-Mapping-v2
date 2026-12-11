"""Connection reuse and source-bound recovery, without real model requests."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import pytest

from policy_mapping_workflow import controller
from policy_mapping_workflow.content_resume import recover_pages
from policy_mapping_workflow.network import ClientPool, failure_details, create_provider_client
from policy_mapping_workflow.storage import read_json
from policy_mapping_workflow.tests.test_controller import PRICING
from pdf_content_benchmark.config import ModelParameters, PreparationConfiguration
from pdf_content_benchmark.tests.conftest import FakeClient
from pdf_content_benchmark.tests.test_cost_optimization import plain_pdf


def test_large_validation_contexts_reduce_concurrency_without_truncation():
    from policy_mapping_workflow.network import validation_context_capacity
    small={'ledger':[{'candidate_id':'A1','evidence_quote':'All source words.'}]}
    large={'ledger':[{'candidate_id':'A1','evidence_quote':'x'*1_000_000}]}
    small_workers,_=validation_context_capacity(small,{'policy_page_workers':100})
    large_workers,_=validation_context_capacity(large,{'policy_page_workers':100})
    assert large_workers < small_workers and 1 <= large_workers <= 4
    assert len(large['ledger'][0]['evidence_quote'])==1_000_000


@pytest.mark.parametrize('hint,seconds',[('3.312s',3.312),('616ms',.616),('1m',60)])
def test_rate_limit_delay_honors_provider_message_hint(hint,seconds):
    from policy_mapping_workflow.network import rate_limit_delay
    exc=RuntimeError('Rate limit. Please try again in '+hint)
    assert rate_limit_delay(exc,1)>=seconds


def test_many_page_workers_share_one_client_and_only_coordinator_closes():
    created, closed = [], []
    def factory(provider, key, values):
        assert key == "offline-key"
        client = SimpleNamespace(responses=object(), messages=None, close=lambda: closed.append(True))
        created.append(client)
        return client
    pool = ClientPool({"openai": "offline-key"}, factory)
    with ThreadPoolExecutor(max_workers=44) as workers:
        borrowed = list(workers.map(lambda _: pool.borrow(ModelParameters(reasoning_effort="low")), range(100)))
    for client in borrowed:
        client.close()
    assert len(created) == 1 and not closed
    assert all(client.responses is created[0].responses for client in borrowed)
    pool.close()
    assert closed == [True] and not pool.keys


def test_extractor_and_auditor_keep_separate_client_settings():
    made = []
    def factory(provider, key, values):
        made.append(values)
        return SimpleNamespace(responses=None, close=lambda: None)
    pool = ClientPool({"openai": "offline"}, factory)
    pool.borrow(ModelParameters(reasoning_effort="low", timeout_seconds=600))
    pool.borrow(ModelParameters(reasoning_effort="high", timeout_seconds=180))
    assert len(made) == 2
    pool.close()


def test_openai_connection_timeout_and_retries_remain_explicit():
    client = create_provider_client("openai", "offline-not-a-real-key", {"timeout_seconds": 600})
    try:
        assert client.timeout.connect == 30 and client.timeout.read == 600
        assert client.max_retries == 0
    finally:
        client.close()


def test_transport_diagnostics_keep_actual_underlying_timeout():
    cause = httpx.ConnectTimeout("Connection timed out")
    outer = RuntimeError("Connection error.")
    outer.__cause__ = cause
    details = failure_details(outer)
    assert details["category"] == "connect_timeout"
    assert [row["type"] for row in details["causes"]] == ["RuntimeError", "ConnectTimeout"]


class ContentClient(FakeClient):
    def __init__(self, *, fail_page=None):
        super().__init__()
        self.fail_page = fail_page

    def create(self, **payload):
        copied = deepcopy(payload)
        copied["input"] = [item for item in copied["input"] if item.get("role") != "developer"]
        metadata = json.loads(copied["input"][0]["content"][0]["text"])
        if metadata.get("assigned_pdf_page_number") == self.fail_page:
            raise httpx.ConnectError("Synthetic transient failure")
        return super().create(**copied)


def test_recovery_reuses_preparation_and_successful_pages_only_missing_page_is_sent(tmp_path):
    from policy_mapping_workflow import pdf_stage

    settings = {"pdf_extraction": {"backend": "cloud", "extractor": {"attempts": 1}, "page_workers": 100, "audit_workers": 100,
        "preparation": {"input_mode": "page_images", "ocr": False, "visual_ocr": False,
                        "send_detail_crops": False, "preparation_workers": 1}}}
    normalize = pdf_stage.normalize_extraction

    def legacy_cloud_settings(value):
        result = normalize(value)
        result.pop("backend")
        return result

    with patch.object(controller, "pricing_snapshot", lambda _: deepcopy(PRICING)), \
            patch.object(pdf_stage, "normalize_extraction", legacy_cloud_settings):
        parent = controller.create_pdf_run([{"filename": "synthetic.pdf", "pdf_bytes": plain_pdf()}],
                    "Ethiopia", settings, output_root=tmp_path / "parent")
    controller.execute_run(parent, {"openai": "offline"}, stop_after="pdf", client_factory=lambda *args: ContentClient(fail_page=2))
    raw_path = next((parent / "stages/pdf").glob("attempt-*/artifacts/D001/*/models/C0001.json"))
    before = raw_path.read_bytes()
    with patch.object(controller, "pricing_snapshot", lambda _: deepcopy(PRICING)):
        recovered = controller.create_recovery_run(parent, output_root=tmp_path / "recovered")
    recovered_state = controller.load_run(recovered)
    assert recovered_state["settings"]["pdf_extraction"]["backend"] == "cloud"
    assert recovered_state["api_calls"] == 0
    result = controller.execute_run(recovered, {"openai": "offline"}, stop_after="pdf", client_factory=lambda *args: ContentClient())
    assert result["stages"]["pdf"]["status"] in controller.SUCCESS
    calls = [read_json(p) for p in (recovered / "calls").glob("*.json")]
    extraction = [c for c in calls if c["agent"] == "pdf_content_transcription"]
    assert [c["page_ids"] for c in extraction] == [["P00002"]]
    assert raw_path.read_bytes() == before
    raw = read_json(next((recovered / "stages/pdf").glob("attempt-*/artifacts/D001/*/run.json")))
    assert raw["recovery"]["reused_pages"] == [1]
    assert raw["recovery"]["new_extraction_pages"] == [2]
    workflow = read_json(next((recovered / "stages/pdf").glob("attempt-*/artifacts/D001/*/workflow.json")))
    assert workflow["optimization_summary"]["new_api_calls"] < len(raw["models"][0]["calls"]) + len(workflow["verifications"])


def test_claude_connection_policy_supports_absent_optional_workspace():
    client = create_provider_client("claude", "offline-not-a-key", {"timeout_seconds": 180})
    try:
        assert client._http.timeout.connect == 30
    finally:
        client.close()


def test_recovery_rejects_changed_request_payload(tmp_path):
    from pdf_content_benchmark.runner import run_benchmark
    run = run_benchmark(pdf_bytes=plain_pdf(), filename="synthetic.pdf", entries=[{
        **PRICING["models"]["gpt-6-luna"], "case_id": "C0001"}],
        pdf_configuration=PreparationConfiguration(ocr=False, visual_ocr=False, send_detail_crops=False),
        output_root=tmp_path, client_factory=lambda *args: ContentClient())
    directory = Path(run["directory"])
    call = run["models"][0]["calls"][0]
    request = directory / call["input_file"]
    payload = read_json(request)
    payload["input"] = []
    request.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match="request/instructions changed"):
        recover_pages(directory, run["requested_models"][0]["catalog"], PreparationConfiguration.from_snapshot(run["preparation_configuration"]))
