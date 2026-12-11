"""Offline content fixtures; never use real API clients or keys."""

import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pymupdf as fitz
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def block(text, number=1, block_id="B1", order=0, **overrides):
    return {"block_id": block_id, "pdf_page_number": number, "block_type": "paragraph", "reading_order": order,
        "text": text, "heading_level": None, "list_items": [], "bbox": None, "source_region_ids": [],
        "extraction_method": "native_text", "uncertainty_notes": [], "source_image_ref": None,
        "visual_extraction_notes": None, "estimated_chart_values": [], "table": None, **overrides}


def page(text="Source wording 12.5%", number=1, **overrides):
    return {"schema_version": "pdf-content-v1", "pdf_page_number": number, "printed_page_label": None,
        "status": "complete", "blocks": [block(text, number)], "uncertainty_notes": [], **overrides}


def document(pages):
    return {"schema_version": "pdf-content-v1", "document_id": "PDF-fixture", "filename": "fixture.pdf",
        "pdf_sha256": "fixture-hash", "total_pdf_pages": max(p["pdf_page_number"] for p in pages),
        "bbox_coordinate_system": "PDF points, unrotated page, top-left origin", "pages": pages}


@pytest.fixture
def pdf_bytes():
    pdf = fitz.open()
    for index in range(3):
        p = pdf.new_page()
        p.insert_text((50, 55), f"Document title - actual page {index+1}")
        p.insert_text((50, 95), f"Original source wording, numeric value {10+index}.5%, café.")
        p.insert_text((50, 730), f"Footer | printed {index+10}")
    pdf.set_page_labels([{"startpage": 0, "prefix": "Label ", "style": "r", "firstpagenum": 4}])
    value = pdf.tobytes()
    pdf.close()
    return value


@pytest.fixture
def entry():
    return {"model_id": "offline-model", "vision": True, "structured_outputs": True,
        "reasoning_efforts": ["low", "medium", "high"], "pricing": {"status": "verified",
            "input": 2.0, "cached_input": 0.2, "output": 8.0, "source_url": "https://developers.openai.com/api/docs/pricing"}}


class FakeResponse:
    def __init__(self, value, model, incomplete=False):
        self.output_text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        self.model, self.id = model, "resp-offline"
        self.status = "incomplete" if incomplete else "completed"
        self.incomplete_details = {"reason": "max_output_tokens"} if incomplete else None
        self.service_tier = "default"
        self.usage = SimpleNamespace(model_dump=lambda: {"input_tokens": 500,
            "input_tokens_details": {"cached_tokens": 100}, "output_tokens": 50,
            "output_tokens_details": {"reasoning_tokens": 10}, "total_tokens": 550})

    def model_dump(self, **kwargs):
        return {"status": self.status, "model": self.model, "id": self.id,
            "output_text": self.output_text, "usage": self.usage.model_dump()}


class FakeClient:
    def __init__(self, behavior="success"):
        self.behavior, self.requests, self.closed = behavior, [], False
        self.responses = SimpleNamespace(create=self.create)

    def create(self, **payload):
        self.requests.append(payload)
        metadata = json.loads(payload["input"][0]["content"][0]["text"])
        number = metadata["assigned_pdf_page_number"]
        if self.behavior == "denied":
            error = RuntimeError("Denied sk-sensitive-fixture")
            error.status_code = 403
            raise error
        if self.behavior == "page2_invalid" and number == 2:
            return FakeResponse('{"blocks": [', payload["model"])
        text = metadata.get("native_text") or "Visible image wording"
        output = page(text, number=number)
        if metadata["input_kinds"]["page_images"] and not metadata["input_kinds"]["native_text"]:
            output["blocks"][0]["extraction_method"] = "vision"
        if metadata["input_kinds"]["original_pdf"]:
            output["blocks"][0]["extraction_method"] = "mixed"
        if self.behavior == "wrong_page" and number == 2:
            output = page(text, number=99)
        if self.behavior == "guess_box":
            output["blocks"][0]["bbox"] = {"x0": 1, "y0": 1, "x1": 40, "y1": 40}
        if self.behavior == "chart_estimate":
            output["blocks"][0]["estimated_chart_values"] = ["Estimate: 42 units"]
        return FakeResponse(output, payload["model"], incomplete=self.behavior == "incomplete")

    def close(self):
        self.closed = True


@pytest.fixture
def benchmark_run(tmp_path, pdf_bytes, entry):
    from pdf_content_benchmark.config import ModelParameters
    from pdf_content_benchmark.runner import run_benchmark
    return run_benchmark(pdf_bytes=pdf_bytes, filename="fixture.pdf", entries=[entry], output_root=tmp_path,
        parameters={entry["model_id"]: ModelParameters(attempts=1)}, client_factory=lambda key, params: FakeClient())
