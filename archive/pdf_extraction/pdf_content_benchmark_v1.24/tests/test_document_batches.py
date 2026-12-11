"""Batch orchestration, cost consent and real offline document workflows."""

from concurrent.futures import Future
import json
from pathlib import Path
from threading import Barrier, Lock
import time
from types import SimpleNamespace
import zipfile

import pytest
from streamlit.testing.v1 import AppTest

from pdf_content_benchmark import batch, runner, storage
from pdf_content_benchmark.batch_ui import BatchProgress
from pdf_content_benchmark.config import ModelParameters, PreparationConfiguration
from .conftest import FakeClient, FakeResponse
from .test_two_pass import VerificationClient

APP = Path(__file__).resolve().parents[1] / "app.py"


def settings(entry, **overrides):
    return {"two_pass": True, "entries": [{**entry, "case_id": "C0001"}],
        "parameters": {"C0001": ModelParameters(reasoning_effort="low", attempts=1).snapshot()},
        "verification_entry": entry,
        "verification_parameters": ModelParameters(reasoning_effort="high", attempts=1).snapshot(),
        "verification_rounds": 1, "auto_verify": True, "native_text_priority": True,
        "document_workers": 200, "page_workers": 3, "verification_workers": 2,
        "pdf_configuration": PreparationConfiguration(ocr=False, visual_ocr=False,
            send_detail_crops=False, preparation_workers=2).snapshot(),
        "pricing_snapshot": {"models": [entry]}, **overrides}


def uploads(data, count=2):
    return [{"filename": f"fixture-{i}.pdf", "pdf_bytes": data} for i in range(count)]


def test_plan_counts_pages_pricing_and_requests_locally(pdf_bytes, entry):
    plan = batch.make_plan(uploads(pdf_bytes), settings(entry))
    preview = plan["cost_preview"]
    assert preview["total_pdf_pages"] == 6
    assert preview["maximum_request_attempts"] == 18  # 12 extraction + 6 potential audit.
    assert preview["scenarios"][0]["output_only_scenario_usd"] == 12 * 32000 * 8 / 1e6
    assert "not a forecast" in preview["basis"]
    assert plan["configuration"]["document_workers"] == 200
    assert len({row["document_id"] for row in plan["documents"]}) == 2


@pytest.mark.parametrize("count", [0, 201])
def test_document_upload_limits_before_any_work(pdf_bytes, entry, count):
    with pytest.raises(ValueError, match="1 and 200"):
        batch.make_plan(uploads(pdf_bytes, count), settings(entry))


@pytest.mark.parametrize("workers", [0, 201, True, 2.5])
def test_document_concurrency_limits(pdf_bytes, entry, workers):
    with pytest.raises(ValueError, match="1 and 200"):
        batch.make_plan(uploads(pdf_bytes), settings(entry, document_workers=workers))


@pytest.mark.parametrize("mutation", ["missing_confirmation", "wrong_confirmation", "plan", "bytes", "name", "code"])
def test_changed_or_unconfirmed_batch_cannot_call_api(pdf_bytes, entry, tmp_path, monkeypatch, mutation):
    documents = uploads(pdf_bytes)
    plan = batch.make_plan(documents, settings(entry))
    confirmation = batch.confirm_plan(plan)
    if mutation == "missing_confirmation": confirmation = None
    if mutation == "wrong_confirmation": confirmation["plan_sha256"] = "different"
    if mutation == "plan": plan["configuration"]["page_workers"] = 100
    if mutation == "bytes": documents[0]["pdf_bytes"] += b"changed"
    if mutation == "name": documents[0]["filename"] = "different.pdf"
    if mutation == "code": monkeypatch.setattr(batch, "code_snapshot", lambda: {"sha256": "changed"})
    with pytest.raises(ValueError):
        batch.run_batch(documents=documents, plan=plan, confirmation=confirmation, output_root=tmp_path,
            client_factory=lambda *_: pytest.fail("Unconfirmed payload reached the API"))
    assert not list(tmp_path.glob("*/batch.json"))


def test_two_hundred_document_workflows_are_simultaneously_active(pdf_bytes, entry, tmp_path, monkeypatch):
    documents = uploads(pdf_bytes, 200)
    plan = batch.make_plan(documents, settings(entry, page_workers=100, verification_workers=100))
    barrier, lock = Barrier(200, timeout=20), Lock()
    active, peak = 0, 0
    seen_resources = set()

    def worker(document, record, **kwargs):
        nonlocal active, peak
        kwargs["progress"]({"phase": "document_started"})
        with lock:
            active += 1
            peak = max(peak, active)
            seen_resources.add(id(kwargs["resources"]))
        barrier.wait()
        with lock:
            active -= 1
        return {"status": "completed", "estimated_cost_usd": 0.0, "delivered_pages": [1, 2, 3]}

    monkeypatch.setattr(batch, "_run_document", worker)
    result = batch.run_batch(documents=documents, plan=plan, confirmation=batch.confirm_plan(plan), output_root=tmp_path)
    assert peak == 200 and len(seen_resources) == 1
    assert result["status"] == "completed"
    assert len(result["documents"]) == 200
    assert all(r["status"] == "completed" for r in result["documents"])
    assert (Path(result["directory"]) / "batch-summary.xlsx").is_file()


def test_failed_document_and_invalid_pdf_do_not_stop_others(pdf_bytes, entry, tmp_path, monkeypatch):
    documents = [*uploads(pdf_bytes, 3), {"filename": "broken.pdf", "pdf_bytes": b"not a PDF"}]
    plan = batch.make_plan(documents, settings(entry))
    calls = []

    def worker(document, record, **kwargs):
        calls.append(record["document_id"])
        if record["document_id"] == "D0002":
            raise RuntimeError("transport error sk-secret-fixture")
        return {"status": "completed", "estimated_cost_usd": .01}

    monkeypatch.setattr(batch, "_run_document", worker)
    result = batch.run_batch(documents=documents, plan=plan, confirmation=batch.confirm_plan(plan), output_root=tmp_path)
    assert [r["status"] for r in result["documents"]] == ["completed", "failed", "completed", "failed"]
    assert set(calls) == {"D0001", "D0002", "D0003"}
    assert result["status"] == "completed_with_failures"
    assert "sk-secret-fixture" not in json.dumps(result)
    assert result["cost"]["total_estimated_cost_usd"] is None
    assert result["cost"]["known_estimated_cost_usd"] == .02
    assert batch.load_batch(result["directory"])["documents"] == result["documents"]


def test_real_two_pass_batch_shared_api_limits_and_portable_outputs(pdf_bytes, entry, tmp_path):
    lock = Lock()
    active = {"low": 0, "high": 0}
    peak = {"low": 0, "high": 0}
    requests = []

    class TrackedClient(FakeClient):
        def __init__(self, effort):
            super().__init__()
            self.effort = effort

        def create(self, **payload):
            with lock:
                active[self.effort] += 1
                peak[self.effort] = max(peak[self.effort], active[self.effort])
                requests.append((self.effort, payload))
            try:
                time.sleep(.02)
                if self.effort == "high":
                    return VerificationClient("accept_a").create(**payload)
                response = super().create(**payload)
                # Force the high-effort verifier to run on every page.
                value = json.loads(response.output_text)
                value["status"] = "partial"
                value["uncertainty_notes"] = ["Source text should be checked"]
                return FakeResponse(value, payload["model"])
            finally:
                with lock:
                    active[self.effort] -= 1

    documents = uploads(pdf_bytes, 3)
    documents[1]["filename"] = documents[0]["filename"]  # Duplicate filenames remain separate.
    plan = batch.make_plan(documents, settings(entry))
    events = []
    result = batch.run_batch(documents=documents, plan=plan, confirmation=batch.confirm_plan(plan),
        output_root=tmp_path, progress=events.append, api_key="sk-must-never-persist",
        client_factory=lambda _, params: TrackedClient(params.reasoning_effort))
    assert result["status"] != "failed", result
    assert 1 < peak["low"] <= 3 and 1 < peak["high"] <= 2
    assert len(requests) == 27
    assert all(r.get("tokens", {}).get("api_calls") == 9 for r in result["documents"])
    directories = [Path(r["run_directory"]) for r in result["documents"]]
    assert len(set(directories)) == 3
    assert all((d / "assembled.json").is_file() for d in directories)
    for directory in directories:
        run = json.loads((directory / "run.json").read_text())
        assert run["pdf_processing"]["preparation_execution"]["backend"] == "batch_shared_spawn_process_pool"
        assert run["models"][0]["input_manifest"] == run["models"][1]["input_manifest"]
        content = json.loads((directory / "assembled.json").read_text())
        assert [p["pdf_page_number"] for p in content["pages"]] == [1, 2, 3]
        assert all("Original source wording" in str(p) for p in content["pages"])
    pids = {p["process_id"] for directory in directories
        for p in json.loads((directory / "run.json").read_text())["pdf_processing"]["preparation_execution"]["pages"]}
    assert 1 <= len(pids) <= 2  # Shared across documents, not two new processes per PDF.
    assert "sk-must-never-persist" not in (Path(result["directory"]) / "batch.json").read_text()
    assert {e["document_id"] for e in events if e.get("phase") == "document_run_created"} == {"D0001", "D0002", "D0003"}
    archive = batch.build_bundle(result)
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
        assert "D0001/assembled.json" in z.namelist() and "D0003/assembled.md" in z.namelist()
        assert len([n for n in z.namelist() if n.endswith("/workflow.xlsx")]) == 3


def test_progress_keeps_document_pages_isolated_and_escapes_names(pdf_bytes, entry):
    documents = uploads(pdf_bytes)
    documents[0]["filename"] = "<script>bad</script>.pdf"
    plan = batch.make_plan(documents, settings(entry))
    state = BatchProgress(plan)
    state.update({"document_id": "D0001", "phase": "document_started"})
    state.update({"document_id": "D0001", "phase": "page_preparation_started", "pdf_page_number": 1})
    assert state.states["D0001"].tile(1)[0] == "yellow"
    assert state.states["D0002"].tile(1)[0] == "gray"
    assert "<script>" not in state.html()
    state.update({"phase": "document_finished", "document_id": "D0001", "result": {
        **state.rows["D0001"], "status": "completed_with_warnings", "page_results": {
            str(n): {"final": "delivered_with_warnings", "message": "Source warning retained"} for n in range(1, 4)}}})
    assert state.fraction == .5
    assert state.states["D0001"].tile(1) == ("green", "Finished · warnings")


def test_ui_cost_dialog_cancel_and_confirmation_do_not_autorun(pdf_bytes, entry, monkeypatch):
    import streamlit as st
    from pdf_content_benchmark import batch_ui
    entry = {**entry, "pricing": {**entry["pricing"], "cache_write": .125,
        "conditional_pricing": True, "refreshed_at": "2026-10-09T07:13:58.777070+00:00"}}
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(storage, "code_snapshot", lambda: {"sha256": runner.LOADED_CODE_SHA256})
    files = [SimpleNamespace(name=r["filename"], getvalue=lambda: pdf_bytes) for r in uploads(pdf_bytes)]
    monkeypatch.setattr(st, "file_uploader", lambda label, **kw: files if label.startswith("Upload PDFs") else None)
    started = []

    def start():
        payload = st.session_state.pop("pdf_content_approved_batch", None)
        if payload:
            started.append(payload)

    monkeypatch.setattr(batch_ui, "start_approved_batch", start)
    app = AppTest.from_file(str(APP))
    app.session_state["pdf_content_catalog"] = {"models": [entry]}
    app.run(timeout=20)
    assert not app.exception
    assert next(n for n in app.number_input if n.label == "Concurrent documents").value == 200
    next(t for t in app.text_input if t.label == "OpenAI API key").input("offline-key").run()
    next(b for b in app.button if b.label == "Run Content Extraction Benchmark").click().run(timeout=20)
    assert not app.exception, [e.message for e in app.exception]
    assert not started
    assert any("substantial API charges" in w.value for w in app.warning)
    price_table = next(frame.value for frame in app.dataframe if "Cache writes" in frame.value.columns)
    assert list(price_table.columns) == ["Model", "Input", "Cached input", "Cache writes", "Output"]
    assert price_table.iloc[0]["Cache writes"] == "$0.125"
    assert price_table.iloc[0]["Input"] == "$2.00"
    assert price_table.iloc[0]["Output"] == "$8.00"
    allowance = next(frame.value for frame in app.dataframe if "Output-only USD" in frame.value.columns)
    assert all(value == "Unavailable" for value in allowance["Output-only USD"])
    assert all("Pricing source" not in frame.value.columns and "Pricing checked" not in frame.value.columns
        for frame in app.dataframe)  # Long provenance fields no longer displace prices.
    assert any("09 Oct 2026, 07:13 UTC" in caption.value for caption in app.caption)
    assert next(b for b in app.button if b.label == "Confirm and start batch").disabled
    next(b for b in app.button if b.label == "Cancel batch").click().run(timeout=20)
    assert not started and "pdf_content_pending_batch" not in app.session_state
    next(b for b in app.button if b.label == "Run Content Extraction Benchmark").click().run(timeout=20)
    next(c for c in app.checkbox if c.label.startswith("I understand this batch")).check().run(timeout=20)
    next(b for b in app.button if b.label == "Confirm and start batch").click().run(timeout=20)
    assert not app.exception, [e.message for e in app.exception]
    assert len(started) == 1
    assert started[0]["confirmation"]["plan_sha256"] == started[0]["plan"]["sha256"]
    app.run(timeout=20)
    assert len(started) == 1  # UI rerun never starts a second batch.


def test_single_pass_batch_preserves_comparisons_and_outputs(pdf_bytes, entry, tmp_path):
    config = settings(entry, two_pass=False)
    config["entries"].append({**entry, "case_id": "C0002"})
    config["parameters"]["C0002"] = ModelParameters(reasoning_effort="high", attempts=1).snapshot()
    documents = uploads(pdf_bytes)
    plan = batch.make_plan(documents, config)
    result = batch.run_batch(documents=documents, plan=plan, confirmation=batch.confirm_plan(plan),
        output_root=tmp_path, client_factory=lambda *_: FakeClient())
    assert all(r["status"] == "completed" for r in result["documents"])
    assert all(r["tokens"]["api_calls"] == 6 for r in result["documents"])
    with zipfile.ZipFile(batch.build_bundle(result)) as z:
        assert z.testzip() is None
        assert all(f"{identity}/{case}.json" in z.namelist()
            for identity in ("D0001", "D0002") for case in ("C0001", "C0002"))


def test_running_batch_ui_survives_reruns_without_duplicate_start(pdf_bytes, entry, monkeypatch):
    from queue import Queue
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(storage, "code_snapshot", lambda: {"sha256": runner.LOADED_CODE_SHA256})
    from .test_parallel_page_requests import make_pdf
    documents = uploads(pdf_bytes)
    documents[1]["pdf_bytes"] = make_pdf(2)
    plan = batch.make_plan(documents, settings(entry))
    progress = BatchProgress(plan)
    events, future = Queue(), Future()
    job = {"future": future, "events": events, "progress": progress, "reported": False}
    events.put({"phase": "document_started", "document_id": "D0001"})
    events.put({"phase": "page_preparation_started", "document_id": "D0001", "pdf_page_number": 2})
    app = AppTest.from_file(str(APP))
    app.session_state["pdf_content_catalog"] = {"models": [entry]}
    app.session_state["pdf_content_batch_job"] = job
    app.run(timeout=20)
    assert not app.exception, [e.message for e in app.exception]
    assert next(b for b in app.button if b.label == "Run Content Extraction Benchmark").disabled
    assert progress.rows["D0001"]["status"] == "running"
    sections = [e.label for e in app.expander]
    assert any("D0001 · 3 PDF pages · fixture-0.pdf" == label for label in sections)
    assert any("D0002 · 2 PDF pages · fixture-1.pdf" == label for label in sections)
    grids = {identity: next(m.value for m in app.markdown if f'data-document-id="{identity}"><div' in m.value)
        for identity in ("D0001", "D0002")}
    assert grids["D0001"].count('data-pdf-page=') == 3
    assert grids["D0002"].count('data-pdf-page=') == 2
    app.run(timeout=20)
    assert not app.exception
    assert progress.states["D0001"].tile(2)[0] == "yellow"
    assert progress.states["D0002"].tile(2)[0] == "gray"
    assert not future.done() and "pdf_content_approved_batch" not in app.session_state
