"""Overall progress, page colors, default settings and bounded high-effort audit."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from threading import Event, Lock
import time

import pytest

from pdf_content_benchmark.config import ModelParameters, PreparationConfiguration
from pdf_content_benchmark.progress_view import RunProgress
from pdf_content_benchmark.two_pass import run_two_pass, verify_pages
from .conftest import FakeClient
from .test_two_pass import paired, VerificationClient


def tracker():
    state = RunProgress(["C0001", "C0002"])
    state.update({"phase": "preparation_started", "total_pages": 2})
    return state


def test_total_bar_includes_audit_and_export_and_counts_completions_once():
    state = tracker()
    values = [state.fraction]
    for number in (2, 1):
        event = {"phase": "preparation", "pdf_page_number": number}
        state.update(event);state.update(event)
        for case in ("C0001", "C0002"):
            event = {"phase": "page_finished", "case_id": case, "pdf_page_number": number, "page_status": "complete"}
            state.update(event);state.update(event)
        values.append(state.fraction)
    assert state.fraction == pytest.approx(6/9)
    assert state.tile(1)[0] == "yellow"  # Extraction success is not audit acceptance.
    state.update({"phase": "comparison_finished", "accepted_pages": [2]})
    values.append(state.fraction)
    state.update({"phase": "verification_queued", "pdf_page_numbers": [1]})
    state.update({"phase": "request_started", "stage": "source_page_verification", "page_ids": ["P00001"]})
    assert state.tile(1) == ("yellow", "Auditing")
    state.update({"phase": "verification_finished", "pdf_page_number": 1, "status": "accepted"})
    values.append(state.fraction)
    assert state.fraction == pytest.approx(8/9) and state.tile(1)[0] == "green"
    assert values == sorted(values) and state.fraction < 1


def test_retries_stay_yellow_and_a_recovered_page_becomes_green():
    state = tracker()
    for phase in ("request_started", "request_failed", "retry_scheduled", "request_succeeded"):
        state.update({"phase": phase, "stage": "source_page_verification", "page_ids": ["P00001"]})
        assert state.tile(1) == ("yellow", "Auditing")
        assert not state.audited
    state.update({"phase": "verification_finished", "pdf_page_number": 1, "status": "failed"})
    assert state.tile(1)[0] == "red"
    before = state.fraction
    state.update({"phase": "verification_queued", "pdf_page_numbers": [1]})
    state.update({"phase": "request_started", "stage": "source_page_verification", "page_ids": ["P00001"]})
    assert state.tile(1)[0] == "yellow" and state.fraction >= before
    state.update({"phase": "verification_finished", "pdf_page_number": 1, "status": "accepted"})
    assert state.tile(1)[0] == "green"


def test_preparation_and_extraction_have_their_own_page_activity():
    state = tracker()
    assert state.tile(2)[0] == "gray"
    state.update({"phase": "page_preparation_started", "pdf_page_number": 1})
    assert state.tile(1) == ("yellow", "Preparing")
    state.update({"phase": "preparation", "pdf_page_number": 1, "page_status": "ready"})
    assert state.tile(1) == ("gray", "Prepared")
    state.update({"phase": "request_started", "stage": "pdf_content_transcription", "case_id": "C0001", "page_ids": ["P00001"]})
    assert state.tile(1) == ("yellow", "Extracting") and state.tile(2)[0] == "gray"


def test_saved_run_grid_uses_delivery_decisions_including_partial_picture_warnings(paired):
    paired["workflow"]["selections"]["1"]["accepted"] = True
    paired["workflow"]["selections"]["2"]["accepted"] = False
    state = RunProgress.from_run(paired)
    assert state.fraction == 1
    assert state.tile(1)[0] == "green" and state.tile(2)[0] == "red"
    assert state.html().count('data-pdf-page=') == 3


def test_tile_text_escapes_untrusted_error_messages():
    state = tracker()
    state.update({"phase": "verification_finished", "pdf_page_number": 1, "status": "failed",
        "message": '\"><script>alert("bad")</script>'})
    html = state.html()
    assert '<script>' not in html and '&lt;script&gt;' in html
    assert 'data-state="red"' in html


def test_high_reasoning_and_hundred_worker_defaults_are_frozen(tmp_path, pdf_bytes, entry):
    run = run_two_pass(pdf_bytes=pdf_bytes, filename="default.pdf", entry=entry, auto_verify=False,
        pdf_configuration=PreparationConfiguration(ocr=False, send_detail_crops=False),
        output_root=tmp_path, client_factory=lambda *_: FakeClient())
    assert all(m["configuration"]["parameters"]["reasoning_effort"] == "low" for m in run["models"])
    assert run["workflow"]["configuration"]["verification_parameters"]["reasoning_effort"] == "high"
    assert run["workflow"]["configuration"]["verification_workers"] == 100


def test_ui_defaults_luna_low_luna_high_and_efficient_delivery(monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"))
    app.session_state['pdf_content_catalog'] = {"models": [
        {"model_id": "another-model", "reasoning_efforts": ["low", "high"]},
        {"model_id": "gpt-6-luna", "reasoning_efforts": ["low", "medium", "high"]}]}
    app.run(timeout=20)
    assert not app.exception
    assert next(s for s in app.selectbox if s.label == "Extraction workflow").value == "Efficient extraction and Python assembly"
    assert next(s for s in app.selectbox if s.label == "Model · Run 1").value == "gpt-6-luna"
    assert next(s for s in app.selectbox if s.label == "Reasoning effort · Run 1").value == "low"
    assert next(s for s in app.selectbox if s.label == "Verification model").value == "gpt-6-luna"
    assert next(s for s in app.selectbox if s.label == "Verification reasoning effort").value == "high"
    assert next(n for n in app.number_input if n.label == "Concurrent page verifications").value == 100
    assert next(n for n in app.number_input if n.label == "Verification API timeout (seconds)").value == 180
    assert next(n for n in app.number_input if n.label == "Verification API attempts").value == 1


def test_high_audit_pool_reaches_hundred_and_queues_remaining_pages(paired, monkeypatch):
    from pdf_content_benchmark import two_pass
    run = deepcopy(paired)
    run["document"]["total_pdf_pages"] = 103
    run["input_manifest"] = [{"pdf_page_number": n, "input_sha256": "test"} for n in range(1, 104)]
    run["workflow"]["configuration"].update(verification_workers=100,
        verification_parameters=ModelParameters(reasoning_effort="high", attempts=1).snapshot())
    run["workflow"]["selections"] = {}
    monkeypatch.setattr(two_pass, "_validate_raw_snapshot", lambda *_: None)
    monkeypatch.setattr(two_pass, "save_workflow", lambda *_, **__: None)
    full, release, lock = Event(), Event(), Lock()
    active = peak = completed = 0

    def worker(**kwargs):
        nonlocal active, peak, completed
        assert kwargs["parameters"].reasoning_effort == "high"
        with lock:
            active += 1
            peak = max(peak, active)
            if active == 100:
                full.set()
        try:
            assert release.wait(15)
            record = kwargs["record"]
            record.update(status="accepted", duration_seconds=0)
            with lock:
                completed += 1
            return {"record": record, "candidate": None, "selection": None}
        finally:
            with lock:
                active -= 1

    monkeypatch.setattr(two_pass, "_verify_one_page", worker)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(verify_pages, run, list(range(1, 104)))
        try:
            assert full.wait(15)
            time.sleep(.03)
            assert peak == 100
        finally:
            release.set()
        future.result(timeout=15)
    assert peak == 100 and completed == 103


def test_real_event_stream_keeps_audit_yellow_until_delivery_and_export(tmp_path, pdf_bytes, entry):
    from .test_two_pass import VariantClient
    clients, events = [], []
    def factory(key, parameters):
        client = VerificationClient() if parameters.reasoning_effort == "high" else (FakeClient() if not clients else VariantClient())
        clients.append(client)
        return client
    state = RunProgress(["C0001", "C0002"])
    audit_colors = []
    def progress(event):
        events.append(event)
        state.update(event)
        if event.get("stage") == "source_page_verification":
            audit_colors.append(state.tile(2)[0])
    run = run_two_pass(pdf_bytes=pdf_bytes, filename="events.pdf", entry=entry,
        parameters=ModelParameters(reasoning_effort="low", attempts=1),
        pdf_configuration=PreparationConfiguration(ocr=False, send_detail_crops=False),
        output_root=tmp_path, client_factory=factory, progress=progress)
    assert audit_colors and set(audit_colors) == {"yellow"}
    assert state.fraction < 1
    state.finish(run)
    assert state.fraction == 1 and state.counts()["green"] == 3
    assert any(e.get("phase") == "comparison_finished" for e in events)
    assert any(e.get("phase") == "verification_queued" for e in events)


def test_cli_two_pass_defaults_are_luna_low_and_luna_high(tmp_path, pdf_bytes, entry, monkeypatch):
    from pdf_content_benchmark import __main__ as cli, two_pass
    target = tmp_path / "input.pdf";target.write_bytes(pdf_bytes)
    monkeypatch.setenv("OPENAI_API_KEY", "offline-test-key")
    monkeypatch.setattr("sys.argv", ["pdf_content_benchmark", str(target), "--two-pass", "--no-auto-verify"])
    monkeypatch.setattr(cli, "load_catalog", lambda: {"models": [{**entry, "model_id": "gpt-6-luna"}]})
    received = {}
    def run(**kwargs):
        received.update(kwargs)
        return {"status": "completed", "models": [], "workflow": {"status": "accepted"}}
    monkeypatch.setattr(two_pass, "run_two_pass", run)
    monkeypatch.setattr(two_pass, "save_workflow", lambda *_: {})
    assert cli.main() == 0
    assert received["entry"]["model_id"] == received["verification_entry"]["model_id"] == "gpt-6-luna"
    assert received["parameters"].reasoning_effort == "low"
    assert received["verification_parameters"].reasoning_effort == "high"
    assert received["page_workers"] == received["verification_workers"] == 100
    assert received["delivery_policy"] == "automatic_best_effort_v1"
    assert received["pdf_configuration"].preparation_workers == 10
    assert received["native_text_priority"] is True
