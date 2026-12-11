"""Offline concurrency, isolation and loss-prevention tests; no paid requests."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from threading import Event, Lock
from types import SimpleNamespace
import time

import pymupdf as fitz
import pytest

from pdf_content_benchmark.config import ModelParameters, PreparationConfiguration
from pdf_content_benchmark.runner import run_benchmark
from pdf_content_benchmark.storage import digest
from .conftest import FakeClient, FakeResponse


def make_pdf(count):
    with fitz.open() as pdf:
        for number in range(1, count + 1):
            source = pdf.new_page()
            source.insert_text((40, 50), f"Actual PDF page {number}. Preserve this complete source sentence and target value {number * 2}.5 percent.")
        return pdf.tobytes()


def configuration():
    return PreparationConfiguration(input_mode="native_ocr", render_dpi=72, ocr=False,
        visual_ocr=False, send_detail_crops=False)


def test_one_hundred_is_shared_across_both_cases_and_every_page_survives(tmp_path, entry):
    lock, full, release = Lock(), Event(), Event()
    active, peak, request_count = 0, 0, 0
    clients, requests = [], []

    class TrackedClient(FakeClient):
        def create(self, **payload):
            nonlocal active, peak, request_count
            with lock:
                active += 1
                request_count += 1
                peak = max(peak, active)
                requests.append(payload)
                if active == 100:
                    full.set()
            try:
                assert release.wait(25), "Test did not release simulated requests"
                return super().create(**payload)
            finally:
                with lock:
                    active -= 1

    def factory(*_):
        client = TrackedClient()
        with lock:
            clients.append(client)
        return client

    entries = [{**entry, "case_id": case} for case in ("C0001", "C0002")]
    data = make_pdf(52)  # 104 requests: exercise the upper limit and queued tail.
    with ThreadPoolExecutor(max_workers=1) as test_pool:
        future = test_pool.submit(run_benchmark, pdf_bytes=data, filename="parallel.pdf", entries=entries,
            parameters={e["case_id"]: ModelParameters(attempts=1) for e in entries},
            pdf_configuration=configuration(), output_root=tmp_path, page_workers=100,
            client_factory=factory)
        try:
            assert full.wait(25), "Did not reach the configured 100 parallel page requests"
            time.sleep(0.05)
            assert peak == 100
        finally:
            release.set()
        run = future.result(timeout=30)
    assert request_count == 104 and peak == 100
    assert all(client.closed for client in clients)
    assert run["concurrency"]["extraction_page_workers"] == 100
    all_ids = []
    for model in run["models"]:
        assert model["status"] == "completed"
        assert [p["pdf_page_number"] for p in model["document"]["pages"]] == list(range(1, 53))
        assert len(model["calls"]) == 52
        for call in model["calls"]:
            all_ids.append(call["call_id"])
            saved = Path(run["directory"]) / "calls" / digest(model["case_id"])[:16] / f"{call['call_id']}.json"
            assert json.loads(saved.read_text()) == call
    assert len(all_ids) == len(set(all_ids)) == 104
    # Scheduling and call-ID namespaces do not alter model-visible inputs/settings.
    for number in range(1, 53):
        matching = [payload for payload in requests if json.loads(payload["input"][0]["content"][0]["text"])["assigned_pdf_page_number"] == number]
        assert len(matching) == 2 and matching[0] == matching[1]


def test_out_of_order_completion_and_one_bad_page_do_not_drop_other_pages(tmp_path, entry):
    finished = []
    class OutOfOrderClient(FakeClient):
        def create(self, **payload):
            number = json.loads(payload["input"][0]["content"][0]["text"])["assigned_pdf_page_number"]
            time.sleep((6-number) * .02)
            if number == 3:
                return FakeResponse("invalid JSON", payload["model"])
            return super().create(**payload)

    run = run_benchmark(pdf_bytes=make_pdf(5), filename="out-of-order.pdf", entries=[entry],
        parameters={entry["model_id"]: ModelParameters(attempts=1)}, pdf_configuration=configuration(),
        page_workers=5, output_root=tmp_path, client_factory=lambda *_: OutOfOrderClient(),
        progress=lambda e: finished.append(e["pdf_page_number"]) if e.get("phase") == "page_finished" else None)
    model = run["models"][0]
    assert finished != sorted(finished)
    assert [p["pdf_page_number"] for p in model["document"]["pages"]] == [1, 2, 3, 4, 5]
    assert [p["pdf_page_number"] for p in model["document"]["pages"] if p["status"] == "failed"] == [3]
    assert len(model["calls"]) == 5 and model["tokens"]["api_calls"] == 5
    assert model["status"] == "partial"


@pytest.mark.parametrize("workers", [0, 101, -1, True, 1.5])
def test_invalid_parallel_limit_is_rejected_before_calls(tmp_path, entry, workers):
    with pytest.raises(ValueError, match="between 1 and 100"):
        run_benchmark(pdf_bytes=make_pdf(1), filename="fixture.pdf", entries=[entry],
            page_workers=workers, output_root=tmp_path,
            client_factory=lambda *_: pytest.fail("Must not call API"))


def test_parallel_rate_limit_retries_keep_distinct_call_records(tmp_path, entry):
    class RetryClient(FakeClient):
        def create(self, **payload):
            number = json.loads(payload["input"][0]["content"][0]["text"])["assigned_pdf_page_number"]
            if number == 2 and not self.requests:
                self.requests.append(payload)
                exc = RuntimeError("Simulated rate limit")
                exc.status_code = 429
                exc.response = SimpleNamespace(headers={"retry-after-ms": "1"})
                raise exc
            return super().create(**payload)
    run = run_benchmark(pdf_bytes=make_pdf(3), filename="retry.pdf", entries=[entry],
        parameters={entry["model_id"]: ModelParameters(attempts=2)}, pdf_configuration=configuration(),
        page_workers=3, output_root=tmp_path, client_factory=lambda *_: RetryClient())
    model = run["models"][0]
    assert model["status"] == "completed"
    calls = [call for call in model["calls"] if call["page_ids"] == ["P00002"]]
    assert [call["attempt"] for call in calls] == [1, 2]
    assert calls[0]["error_category"] == "rate_limit"
    assert calls[0]["retry_delay_seconds"] == .001
    assert calls[0]["input_sha256"] == calls[1]["input_sha256"]
    assert len({call["call_id"] for call in model["calls"]}) == 4


def test_fatal_access_error_does_not_stop_another_model_case(tmp_path, entry):
    entries = [{**entry, "case_id": "C0001"}, {**entry, "case_id": "C0002"}]
    run = run_benchmark(pdf_bytes=make_pdf(4), filename="access.pdf", entries=entries,
        parameters={"C0001": ModelParameters(reasoning_effort="high", attempts=1),
                    "C0002": ModelParameters(reasoning_effort="low", attempts=1)},
        pdf_configuration=configuration(), page_workers=3, output_root=tmp_path,
        client_factory=lambda key, params: FakeClient("denied" if params.reasoning_effort == "high" else "success"))
    by_case = {model["case_id"]: model for model in run["models"]}
    assert by_case["C0001"]["status"] == "failed"
    assert by_case["C0002"]["status"] == "completed"
    assert len(by_case["C0002"]["calls"]) == 4
    assert len(by_case["C0001"]["document"]["pages"]) == 4


def test_verifier_accepts_one_hundred_limit_and_preserves_page_order(tmp_path, pdf_bytes, entry):
    from .test_two_pass import VerificationClient
    from pdf_content_benchmark.two_pass import run_two_pass, verify_pages
    run = run_two_pass(pdf_bytes=pdf_bytes, filename="verification.pdf", entry=entry,
        parameters=ModelParameters(reasoning_effort="low", attempts=1),
        verification_parameters=ModelParameters(reasoning_effort="medium", attempts=1),
        pdf_configuration=PreparationConfiguration(ocr=False, send_detail_crops=False),
        output_root=tmp_path, page_workers=100, verification_workers=100, auto_verify=False,
        client_factory=lambda *_: FakeClient())
    verify_pages(run, [3, 1, 2], client_factory=lambda *_: VerificationClient("accept_a"))
    assert run["workflow"]["configuration"]["verification_workers"] == 100
    assert run["workflow"]["verification_batches"][0]["max_concurrent_pages"] == 3
    assert [p["pdf_page_number"] for p in run["workflow"]["assembly"]["document"]["pages"]] == [1, 2, 3]
    assert all(record["status"] == "accepted" for record in run["workflow"]["verifications"])


def test_ui_defaults_to_one_hundred_extraction_and_verification(monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py")).run(timeout=20)
    assert not app.exception
    assert next(n for n in app.number_input if n.label == "Concurrent extraction page requests").value == 100
    next(s for s in app.selectbox if s.label == "Extraction workflow").select("Two-pass verification and Python assembly")
    app.run(timeout=20)
    assert not app.exception
    assert next(n for n in app.number_input if n.label == "Concurrent page verifications").value == 100
