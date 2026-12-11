"""Offline fixtures; API clients never access the network."""

import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pymupdf as fitz
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

QUOTE = "The Ministry shall establish a national agricultural monitoring system."


@pytest.fixture
def pdf_bytes():
    pdf = fitz.open()
    page = pdf.new_page()
    page.insert_text((55, 65), "National Agricultural Policy 2026")
    page.insert_text((55, 100), QUOTE)
    page.insert_text((55, 135), "The Ministry will publish annual agricultural statistics.")
    result = pdf.tobytes()
    pdf.close()
    return result


def action_draft(quote=QUOTE):
    return {"proposed_domain": "Data", "proposed_policy_action": "Establish a national agricultural monitoring system",
        "proposed_instrument_type": "Data system", "evidence_span": quote,
        "locator": "PDF p. 1", "page_ids": ["P0001"], "atomic_measure": "national agricultural monitoring system"}


class FakeResponse:
    def __init__(self, output, model="account-model", status="completed"):
        self.output_text = json.dumps(output) if not isinstance(output, str) else output
        self.model = model
        self.status = status
        self.id = "resp-offline-test"
        self.service_tier = "default"
        self.usage = SimpleNamespace(model_dump=lambda: {
            "input_tokens": 1000, "input_tokens_details": {"cached_tokens": 250},
            "output_tokens": 100, "output_tokens_details": {"reasoning_tokens": 20}, "total_tokens": 1100})

    def model_dump(self, **kwargs):
        return {"model": self.model, "status": self.status, "output_text": self.output_text, "id": self.id, "usage": self.usage.model_dump()}


class FakeClient:
    def __init__(self, behavior="success"):
        self.behavior = behavior
        self.requests = []
        self.closed = False
        self.responses = SimpleNamespace(create=self.create)

    def create(self, **kwargs):
        self.requests.append(kwargs)
        if self.behavior == "denied":
            exc = RuntimeError("Model access denied")
            exc.status_code = 403
            raise exc
        if self.behavior == "invalid":
            return FakeResponse("This is not JSON")
        task = kwargs["input"][0]["content"][0]["text"]
        payload = json.loads(kwargs["input"][0]["content"][1]["text"])
        isolation = payload["document_isolation"]
        pages = isolation["assigned_page_ids"]
        output = {"completion": {"chunk_id": isolation["chunk_id"], "assigned_page_ids": pages,
            "processed_page_ids": pages if self.behavior != "coverage" else [],
            "failed_or_unresolved_page_ids": [], "completion_status": "COMPLETE"}, "rejected_candidates": []}
        if kwargs["text"]["format"]["name"] == "ChunkActionExtractionOutput":
            output["actions"] = [action_draft()] if "P0001" in pages else []
        else:
            output["targets"] = []
        return FakeResponse(output, kwargs["model"])

    def close(self):
        self.closed = True


@pytest.fixture
def reference():
    return {"records": [{"record_id": "G0001", "record_type": "action",
        "policy_action": "Establish a national agricultural monitoring system",
        "evidence_quote": QUOTE, "pdf_page_numbers": [1]}], "metadata": {}, "sha256": "reference-test"}


@pytest.fixture
def model_entry():
    return {"model_id": "account-model", "name": "Account model", "benchmark_supported": True,
        "reasoning_efforts": ["low", "medium", "high"], "endpoint": "responses", "pricing": {
            "status": "verified", "input": 2.0, "cached_input": 0.2, "output": 8.0,
            "source_url": "https://developers.openai.com/api/docs/models/account-model"}}


@pytest.fixture
def benchmark_run(tmp_path, pdf_bytes, model_entry, reference):
    from model_extraction_benchmark.config import ModelParameters
    from model_extraction_benchmark.runner import run_benchmark
    return run_benchmark(pdf_bytes=pdf_bytes, filename="policy.pdf", entries=[model_entry], reference=reference,
        output_root=tmp_path / "runs", parameters={"account-model": ModelParameters(attempts=1)},
        client_factory=lambda key, params: FakeClient())
