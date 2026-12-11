"""Raw uploads through the real content engine; all model clients stay offline."""

from copy import deepcopy
import json
from pathlib import Path
import threading
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from policy_mapping_workflow import controller, pdf_stage
from policy_mapping_workflow.errors import WorkflowStopped, WorkflowBudgetReached
from policy_mapping_workflow.logbook import DurableAuditLogger
from policy_mapping_workflow.storage import atomic_json, digest, read_json
from policy_mapping_workflow.tests.test_controller import PRICING, OfflineBridge
from policy_mapping_workflow.tests.test_transport import FakeClient, FakeResponse
from policy_mapping_workflow.tests.test_workflow_integration import synthetic_sources


@pytest.fixture
def uploads(tmp_path):
    paths = synthetic_sources(tmp_path / "source")
    return [{"filename": p.parent.name + ".pdf", "pdf_bytes": (p.parent / "source.pdf").read_bytes()} for p in paths]


def new_run(tmp_path, uploads, **options):
    settings = {"pdf_extraction": {"backend": "cloud", "preparation": {"ocr": False, "visual_ocr": False,
        "send_detail_crops": False, "preparation_workers": 2}, "page_workers": 2, "audit_workers": 2}}
    settings.update(options)
    with patch.object(controller, "pricing_snapshot", lambda _: deepcopy(PRICING)):
        return controller.create_pdf_run(uploads, "Ethiopia", settings, output_root=tmp_path / "runs")


def test_uploaded_pdfs_freeze_without_running_and_defaults_are_content_only(tmp_path, uploads):
    directory = new_run(tmp_path, uploads)
    state = controller.load_run(directory)
    assert state["input_kind"] == "uploaded_pdfs"
    assert state["stages"]["pdf"]["status"] == state["stages"]["import"]["status"] == "pending"
    assert len(state["documents"]) == 2
    assert all(digest(Path(d["source_pdf_path"]).read_bytes()) == d["pdf_sha256"] for d in state["documents"])
    assert not list((directory / "calls").glob("*.json"))
    config = read_json(directory / "configuration.json")
    settings = config["settings"]["pdf_extraction"]
    assert settings["extractor"]["reasoning_effort"] == "low"
    assert settings["auditor"]["reasoning_effort"] == "high"
    assert "pdf_content_benchmark/efficient.py" in config["code"]["files"]


@pytest.mark.parametrize("page_limit", [100, 7])
def test_single_document_gets_actual_extraction_and_audit_capacity(tmp_path, monkeypatch, page_limit):
    from pdf_content_benchmark import efficient
    source = synthetic_sources(tmp_path / "source", pages=44)[0]
    content = read_json(source)
    upload = {"filename": content["filename"], "pdf_bytes": (source.parent / "source.pdf").read_bytes()}
    directory = new_run(tmp_path, [upload], pdf_extraction={"backend": "cloud", "document_workers": 200,
        "page_workers": page_limit, "audit_workers": page_limit,
        "preparation": {"ocr": False, "visual_ocr": False, "preparation_workers": 1}})
    peaks = {}
    def engine(**kwargs):
        resources = kwargs["execution_resources"]
        for name, pool, window in (("extraction", resources.extraction, resources.page_window),
                                   ("audit", resources.verification, resources.verification_window)):
            simultaneous = min(44, window)
            barrier, lock = threading.Barrier(simultaneous), threading.Lock()
            active = peak = 0
            def task():
                nonlocal active, peak
                with lock:
                    active += 1
                    peak = max(peak, active)
                barrier.wait(timeout=15)
                with lock:
                    active -= 1
            futures = [pool.submit(task) for _ in range(simultaneous)]
            for future in futures:
                future.result(timeout=20)
            peaks[name] = peak
        output = Path(kwargs["output_root"]) / "scripted"
        atomic_json(output / "assembled.json", content)
        (output / "source.pdf").write_bytes(upload["pdf_bytes"])
        return {"directory": str(output), "document": content,
                "models": [{"case_id": "C0001", "document": content}]}
    monkeypatch.setattr(efficient, "run_efficient", engine)
    result = controller.execute_run(directory, {}, stop_after="pdf",
        client_factory=lambda *a: pytest.fail("Scheduling tests must not call a real model"))
    assert result["stages"]["pdf"]["status"] == "completed"
    assert peaks == {"extraction": min(44, page_limit), "audit": min(44, page_limit)}
    event = next(e for e in controller.log_events(directory) if e["event_type"] == "PDF_EXECUTION_LIMITS")
    limits = json.loads(event["payload_json"])
    assert limits["actual_document_workers"] == 1 and limits["configured_document_workers"] == 200
    assert limits["per_document_extraction_window"] == limits["per_document_audit_window"] == page_limit
    assert result["api_calls"] == 0


def test_real_native_pdf_engine_pause_import_and_downstream_handoff(tmp_path, uploads):
    directory = new_run(tmp_path, uploads)
    clients = []
    def no_client(*args):
        clients.append(args[0])
        raise AssertionError("Plain native documents should need no paid content extraction")
    result = controller.execute_run(directory, {}, stop_after="pdf", client_factory=no_client)
    assert result["status"] == "paused"
    assert result["stages"]["pdf"]["status"] == "completed", result["stages"]["pdf"]
    assert result["stages"]["import"]["status"] == "pending"
    output = read_json(result["stages"]["pdf"]["output_path"])
    assert len(output["source_paths"]) == 2
    assert not clients and result["api_calls"] == 0
    assert all(Path(path).with_suffix(".md").is_file() for path in output["source_paths"])
    result = controller.execute_run(directory, {}, stages=["import"], client_factory=no_client)
    assert all(d["units"][0]["page_number"] == 1 for d in result["documents"])
    assert [d["source_id"] for d in result["documents"]] == ["D001", "D002"]
    fake = OfflineBridge()
    result = controller.execute_run(directory, {}, stages=["actions", "targets"], bridge=fake, client_factory=no_client)
    assert len(fake.inputs[0]["documents"]) == 2
    assert "Ministry" in fake.inputs[0]["documents"][0]["units"][0]["text"]
    assert len(result["stages"]["pdf"]["attempts"]) == 1
    events = controller.log_events(directory)
    assert any(e["event_type"] == "PDF_PROGRESS" for e in events)
    assert any(e["event_type"] == "EXTRACTION_HANDOFF_FROZEN" for e in events)


def generate_pdf_demo(destination):
    """Reviewable raw-PDF-to-final-workbook proof, with an offline SDK."""
    from knowledge_loader import roadmap_by_number
    from policy_mapping_workflow.tests.test_workflow_integration import (
        _recorder, offline_factory, OFFLINE_KEY, _assert_delivery)
    destination = Path(destination)
    paths = synthetic_sources(destination / "synthetic-inputs")
    uploads = [{"filename": p.parent.name + ".pdf", "pdf_bytes": (p.parent / "source.pdf").read_bytes()} for p in paths]
    directory = new_run(destination, uploads)
    recorder = _recorder()
    with patch("orchestrator.retrieve_roadmap_options", lambda **kw: [roadmap_by_number()["0A"]]), \
            patch("agents.action_matching_agent.retrieve_roadmap_options", lambda **kw: [roadmap_by_number()["0A"]]), \
            patch("agents.target_matching_agent.retrieve_roadmap_options", lambda **kw: [roadmap_by_number()["0A"]]):
        controller.execute_run(directory, {"openai": OFFLINE_KEY}, client_factory=offline_factory(recorder))
    proof = _assert_delivery(directory)
    proof.update(input_kind="uploaded_pdfs", content_extraction_api_calls=0, real_api_calls=0,
                 original_pdf_count=2, content_engine="real native extraction, local preparation, checks and Python assembly")
    atomic_json(destination / "verification.json", proof)
    return proof


def test_raw_pdf_one_click_through_reconciliation_and_workbook(tmp_path):
    proof = generate_pdf_demo(tmp_path)
    assert proof["original_pdf_count"] == 2
    assert len(proof["policy_actions"]) == len(proof["policy_targets"]) == 1


def test_real_content_engine_model_call_logging_usage_and_source_priority(tmp_path, uploads):
    from pdf_content_benchmark.tests.conftest import FakeClient as ContentClient
    directory = new_run(tmp_path, uploads[:1], pdf_extraction={"backend": "cloud", "preparation": {
        "ocr": False, "visual_ocr": False, "preparation_workers": 1,
        "input_mode": "page_images", "send_detail_crops": False}})
    class Client(ContentClient):
        def create(self, **payload):
            # The production cache inserts developer instructions; the fixture
            # client expects the first source message. Provider calls stay exact.
            copied = deepcopy(payload)
            copied["input"] = [v for v in copied["input"] if v.get("role") != "developer"]
            return super().create(**copied)
    state = controller.execute_run(directory, {"openai": "offline-placeholder"}, stop_after="import",
        client_factory=lambda *args: Client())
    calls = [read_json(p) for p in (directory / "calls").glob("*.json")]
    assert calls and all(c["stage"] == "pdf" for c in calls)
    assert state["cost"]["input_tokens"] == sum(c["usage"]["input_tokens"] for c in calls)
    assert state["cost"]["api_calls"] == len(calls)
    assert "Ministry" in state["documents"][0]["units"][0]["text"]
    assert len(DurableAuditLogger.open(directory, run_id=state["run_id"]).snapshot()["agent_io"]) == len(calls)


@pytest.mark.parametrize("kind", ["duplicate", "invalid", "empty", "too_many"])
def test_upload_preflight_rejects_invalid_inputs_before_creation(tmp_path, uploads, kind):
    bad = {"duplicate": [uploads[0], uploads[0]], "invalid": [{"filename": "bad.pdf", "pdf_bytes": b"bad"}],
           "empty": [], "too_many": uploads * 101}[kind]
    with pytest.raises(Exception):
        controller.create_pdf_run(bad, "Ethiopia", output_root=tmp_path / "bad")
    assert not list((tmp_path / "bad").glob("*/manifest.json"))


def test_frozen_upload_changes_are_rejected(tmp_path, uploads):
    directory = new_run(tmp_path, uploads)
    document = controller.load_run(directory)["documents"][0]
    Path(document["source_pdf_path"]).write_bytes(b"changed")
    with pytest.raises(ValueError, match="Frozen workflow input changed"):
        controller.execute_run(directory, stages=["pdf"])


def test_failed_sibling_resume_reuses_completed_pdf_and_explicit_rerun_repeats(tmp_path, uploads, monkeypatch):
    from pdf_content_benchmark import efficient
    real_engine, names, fail = efficient.run_efficient, [], [True]
    def engine(**kwargs):
        names.append(kwargs["filename"])
        if "background" in kwargs["filename"] and fail[0]:
            raise RuntimeError("Synthetic one-time preparation failure")
        return real_engine(**kwargs)
    monkeypatch.setattr(efficient, "run_efficient", engine)
    directory = new_run(tmp_path, uploads)
    state = controller.execute_run(directory, {}, stop_after="pdf")
    assert state["stages"]["pdf"]["status"] == "partial"
    fail[0] = False
    state = controller.execute_run(directory, {}, stop_after="import")
    assert state["stages"]["pdf"]["status"] == "completed"
    assert names.count("synthetic-policy.pdf") == 1
    assert names.count("synthetic-background.pdf") == 2
    output = read_json(state["stages"]["pdf"]["output_path"])
    assert output["documents"][0]["resumed_from"]
    state = controller.execute_run(directory, {}, stages=["pdf"])
    assert names.count("synthetic-policy.pdf") == 2
    assert names.count("synthetic-background.pdf") == 3
    assert state["stages"]["import"]["status"] == "stale"


def test_changed_extraction_cannot_enter_policy_import(tmp_path, uploads):
    directory = new_run(tmp_path, uploads)
    state = controller.execute_run(directory, {}, stop_after="pdf")
    output = read_json(state["stages"]["pdf"]["output_path"])
    path = Path(output["source_paths"][0])
    value = read_json(path)
    value["pages"][0]["blocks"][0]["text"] += " fabricated wording"
    atomic_json(path, value)
    with pytest.raises(ValueError, match="artifact changed"):
        controller.execute_run(directory, {}, stages=["import"])
    assert controller.load_run(directory)["stages"]["import"]["status"] == "pending"


def test_physical_content_calls_are_logged_and_guards_apply(tmp_path):
    logger = DurableAuditLogger.open(tmp_path, run_id="offline")
    context = {"run_dir": tmp_path, "logger": logger, "before_call": lambda **kw: claims.append(kw)}
    claims, local = [], threading.local()
    local.event = {"stage": "pdf_content_transcription", "attempt": 1, "page_ids": ["P00001"]}
    underlying = FakeClient([FakeResponse()])
    client = pdf_stage.LoggedContentClient(underlying, parameters=pdf_stage.parameters(pdf_stage.normalize_extraction()["extractor"]),
        context=context, document={"source_id": "D001", "filename": "synthetic.pdf"}, call_context=local, clean=lambda v: v)
    client.responses.create(model="gpt-6-luna", input=[{"text": "SYNTHETIC SOURCE"}], instructions="Content only")
    calls = [read_json(p) for p in (tmp_path / "calls").glob("*.json")]
    assert len(calls) == 1 and calls[0]["usage"]["input_tokens"] == 20
    assert calls[0]["stage"] == "pdf" and calls[0]["source_id"] == "D001"
    assert claims == [{"provider": "openai", "model": "gpt-6-luna"}]
    assert logger.snapshot()["agent_io"][0]["operating_mode"] == "pdf_content_only"
    def budget(**kw):
        raise WorkflowBudgetReached("budget")
    context["before_call"] = budget
    with pytest.raises(WorkflowStopped):
        client.responses.create(model="gpt-6-luna", input=[])
    assert len(underlying.requests) == 1
    client.close()


def test_claude_native_messages_capture_usage_and_raw_dictionary(tmp_path):
    logger = DurableAuditLogger.open(tmp_path, run_id="offline-claude")
    raw = {"id": "offline-claude", "model": "claude-haiku-5-5", "stop_reason": "end_turn",
        "content": [{"type": "text", "text": '{"synthetic":true}'}],
        "usage": {"input_tokens": 20, "output_tokens": 6, "cache_read_input_tokens": 4}}
    underlying = SimpleNamespace(messages=SimpleNamespace(create=lambda **body: raw), close=lambda: None)
    model = pdf_stage.normalize_extraction({"extractor": {"provider": "claude"}})["extractor"]
    client = pdf_stage.LoggedContentClient(underlying, parameters=pdf_stage.parameters(model),
        context={"run_dir": tmp_path, "logger": logger, "before_call": lambda **kw: None},
        document={"source_id": "D001", "filename": "fixture.pdf"}, call_context=threading.local(), clean=lambda v: v)
    assert client.messages.create(model=model["model"], system=[{"type": "text", "text": "Content only"}]) == raw
    call = read_json(next((tmp_path / "calls").glob("*.json")))
    assert call["provider"] == "claude" and call["usage"]["input_tokens"] == 24
    assert call["usage"]["cached_input_tokens"] == 4 and call["response"] == raw


def test_all_extractions_failed_block_analysis_and_export_diagnostics(tmp_path, uploads, monkeypatch):
    directory = new_run(tmp_path, uploads)
    def failed(documents, context, **kwargs):
        return {"documents": [{"source_id": d["source_id"], "status": "failed", "error": "Synthetic failure"} for d in documents],
                "source_paths": [], "partial": True, "summary": {"documents": len(documents), "failed": len(documents)}}
    monkeypatch.setattr(pdf_stage, "run_pdf_stage", failed)
    state = controller.execute_run(directory, {})
    assert state["status"] == "failed"
    assert state["stages"]["pdf"]["status"] == "failed"
    assert state["stages"]["actions"]["status"] == "blocked"
    assert state["stages"]["export"]["status"] in controller.SUCCESS
    output = read_json(state["stages"]["export"]["output_path"])
    assert not output["result"]["audit_report"]["complete_export"]
    assert all(row["total_pdf_pages"] == 1 for row in output["result"]["audit_report"]["manifest"])


def test_pdf_confirmation_is_journaled_against_frozen_configuration(tmp_path, uploads):
    directory = new_run(tmp_path, uploads)
    controller.record_cost_confirmation(directory, stop_after="pdf")
    event = next(e for e in controller.log_events(directory) if e["event_type"] == "API_COSTS_CONFIRMED")
    payload = json.loads(event["payload_json"])
    assert payload["document_count"] == 2
    assert payload["stop_after"] == "pdf"
    assert payload["configuration_sha256"] == controller.load_run(directory)["configuration_sha256"]


def test_partial_document_batch_keeps_failed_page_inventory_and_ids(tmp_path, uploads, monkeypatch):
    directory = new_run(tmp_path, uploads)
    def extract(documents, context, **kwargs):
        # First PDF fails, second has an authoritative saved extraction.
        paths = synthetic_sources(context["stage_dir"] / "synthetic")
        failed, passed = documents
        source = read_json(paths[1]); source["pdf_sha256"] = passed["pdf_sha256"]
        atomic_json(paths[1], source)
        (paths[1].parent / "source.pdf").write_bytes(Path(passed["source_pdf_path"]).read_bytes())
        return {"documents": [{"source_id": failed["source_id"], "status": "failed", "error": "Offline simulated error"},
                    {"source_id": passed["source_id"], "status": "completed", "assembled_path": str(paths[1])}],
                "source_paths": [str(paths[1])], "partial": True,
                "summary": {"documents": 2, "failed": 1, "partial": 1}}
    monkeypatch.setattr(pdf_stage, "run_pdf_stage", extract)
    state = controller.execute_run(directory, {}, stop_after="import")
    assert state["stages"]["pdf"]["status"] == "partial"
    assert [d["source_id"] for d in state["documents"]] == ["D001", "D002"]
    assert state["documents"][0]["units"][0]["unreadable"]
    assert state["documents"][0]["units"][0]["text"] == ""
    assert state["documents"][1]["units"][0]["unit_id"] == "D002-P00001"
    assert state["documents"][0]["status"] == "partial"


@pytest.mark.parametrize("value", [{"api_key": "bad"}, {"page_workers": 101}, {"preparation": {"estimate_chart_values": True}},
                                  {"extractor": {"provider": "claude", "model": "gpt-6-luna"}}])
def test_invalid_extraction_settings_cannot_enter_frozen_config(value):
    with pytest.raises(ValueError):
        controller.normalize_settings({"pdf_extraction": value})
