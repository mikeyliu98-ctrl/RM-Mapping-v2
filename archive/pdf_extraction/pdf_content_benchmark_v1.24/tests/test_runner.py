import json
from pathlib import Path

import pytest

from pdf_content_benchmark.config import ModelParameters, PreparationConfiguration
from pdf_content_benchmark.runner import run_benchmark
from pdf_content_benchmark.schemas import DocumentContent
from pdf_content_benchmark.storage import digest
from .conftest import FakeClient


def test_entire_document_shared_inputs_settings_and_provenance(tmp_path, pdf_bytes, entry):
    clients = []
    def factory(key, params):
        client = FakeClient()
        clients.append(client)
        return client
    params = {"C0001": ModelParameters(attempts=1, reasoning_effort="low"),
        "C0002": ModelParameters(attempts=1, reasoning_effort="high")}
    run = run_benchmark(pdf_bytes=pdf_bytes, filename="full.pdf", entries=[entry, entry], parameters=params,
        output_root=tmp_path, client_factory=factory, api_key="test-secret")
    assert run["status"] == "completed"
    assert len(run["models"]) == 2
    assert run["document"]["pdf_sha256"] == digest(pdf_bytes)
    for model in run["models"]:
        DocumentContent.model_validate(model["document"])
        assert model["coverage"]["reported_complete_pages"] == [1,2,3]
        assert model["coverage"]["failed_or_unresolved_pages"] == []
        assert model["tokens"]["api_calls"] == 3
        assert model["tokens"]["input_tokens"] == 1500
        assert model["cost"]["total_estimated_cost"] == pytest.approx(0.00366)
        assert [c["input_sha256"] for c in model["calls"]] == [m["input_sha256"] for m in run["input_manifest"]]
        assert all(p["printed_page_label"] is None for p in model["document"]["pages"])
        assert len({b["block_id"] for p in model["document"]["pages"] for b in p["blocks"]}) == 3
    assert all(c.closed for c in clients)
    assert [r["input"] for r in clients[0].requests] == [r["input"] for r in clients[1].requests]
    assert clients[0].requests[0]["text"] == clients[1].requests[0]["text"]
    assert clients[0].requests[0]["instructions"] == clients[1].requests[0]["instructions"]
    assert clients[0].requests[0]["reasoning"] != clients[1].requests[0]["reasoning"]
    saved = Path(run["directory"]) / "run.json"
    assert "test-secret" not in saved.read_text()
    assert run["schema"]["version"] == "pdf-content-v1"
    assert run["prompt"]["version"] == "faithful-transcription-v5"
    assert run["preparation_configuration"]["visual_content_policy"] == "text_and_chart_tables"
    assert run["preparation_configuration"]["content_rules_version"] == 2
    assert run["code"]["dependencies"]["openai"]


@pytest.mark.parametrize("behavior", ["page2_invalid", "wrong_page"])
def test_failed_page_keeps_other_pages_and_raw_response(tmp_path, pdf_bytes, entry, behavior):
    run = run_benchmark(pdf_bytes=pdf_bytes, filename="full.pdf", entries=[entry], output_root=tmp_path,
        parameters={entry["model_id"]: ModelParameters(attempts=1)}, client_factory=lambda k,p: FakeClient(behavior))
    model = run["models"][0]
    assert model["status"] == "partial"
    assert [p["status"] for p in model["document"]["pages"]] == ["complete", "failed", "complete"]
    assert model["coverage"]["failed_or_unresolved_pages"] == [2]
    assert model["calls"][1]["output_text"]
    saved = json.loads((Path(run["directory"]) / "models" / "C0001.json").read_text())
    assert len(saved["document"]["pages"][2]["blocks"]) == 1


def test_one_denied_model_does_not_stop_others(tmp_path, pdf_bytes, entry):
    denied = {**entry, "model_id": "denied"}
    def factory(key, params):
        return FakeClient("denied" if params.reasoning_effort == "low" else "success")
    run = run_benchmark(pdf_bytes=pdf_bytes, filename="full.pdf", entries=[denied, entry], output_root=tmp_path,
        parameters={"denied": ModelParameters(attempts=1, reasoning_effort="low")}, client_factory=factory)
    assert [m["status"] for m in run["models"]] == ["failed", "completed"]
    assert run["models"][0]["coverage"]["failed_or_unresolved_pages"] == [1,2,3]
    assert run["models"][0]["tokens"]["usage_complete"] is False
    assert run["models"][0]["cost"]["total_estimated_cost"] is None
    assert "sk-sensitive-fixture" not in json.dumps(run)


def test_client_setup_failure_isolated(tmp_path, pdf_bytes, entry):
    def factory(key, params):
        if params.reasoning_effort == "low":
            raise RuntimeError("client unavailable")
        return FakeClient()
    run = run_benchmark(pdf_bytes=pdf_bytes, filename="full.pdf", entries=[entry,entry], output_root=tmp_path,
        parameters={"C0001": ModelParameters(reasoning_effort="low")}, client_factory=factory)
    assert [m["status"] for m in run["models"]] == ["failed", "completed"]


def test_valid_partial_response_is_preserved(tmp_path, pdf_bytes, entry):
    run = run_benchmark(pdf_bytes=pdf_bytes, filename="full.pdf", entries=[entry], output_root=tmp_path,
        client_factory=lambda k,p: FakeClient("incomplete"))
    model = run["models"][0]
    assert model["status"] == "partial"
    assert all(p["blocks"] and p["status"] == "partial" for p in model["document"]["pages"])
    assert model["tokens"]["api_calls"] == 3


def test_guessed_geometry_is_unavailable(tmp_path, pdf_bytes, entry):
    run = run_benchmark(pdf_bytes=pdf_bytes, filename="full.pdf", entries=[entry], output_root=tmp_path,
        client_factory=lambda k,p: FakeClient("guess_box"))
    assert all(p["status"] == "partial" and p["blocks"][0]["bbox"] is None for p in run["models"][0]["document"]["pages"])


@pytest.mark.parametrize("enabled", [False, True])
def test_chart_estimation_separate_and_opt_in(tmp_path, pdf_bytes, entry, enabled):
    run = run_benchmark(pdf_bytes=pdf_bytes, filename="full.pdf", entries=[entry], output_root=tmp_path,
        pdf_configuration=PreparationConfiguration(estimate_chart_values=enabled),
        client_factory=lambda k,p: FakeClient("chart_estimate"))
    assert run["models"][0]["status"] == ("completed" if enabled else "failed")


@pytest.mark.parametrize("mode, expected", [("hybrid", {"original_pdf":False,"page_images":True,"native_text":True,"ocr_text":False}),
    ("page_images", {"original_pdf":False,"page_images":True,"native_text":False,"ocr_text":False}),
    ("native_ocr", {"original_pdf":False,"page_images":False,"native_text":True,"ocr_text":False}),
    ("original_pdf", {"original_pdf":True,"page_images":False,"native_text":False,"ocr_text":False})])
def test_input_modes_explicit_and_consistent(tmp_path, pdf_bytes, entry, mode, expected):
    run = run_benchmark(pdf_bytes=pdf_bytes, filename="full.pdf", entries=[entry], output_root=tmp_path,
        pdf_configuration=PreparationConfiguration(input_mode=mode), client_factory=lambda k,p: FakeClient())
    assert run["status"] == "completed"
    assert all(m["input_kinds"] == expected for m in run["input_manifest"])


def test_invalid_pdf_diagnostics_preserved(tmp_path, entry):
    run = run_benchmark(pdf_bytes=b"not a pdf", filename="broken.pdf", entries=[entry], output_root=tmp_path,
        client_factory=lambda k,p: pytest.fail("No client should be created"))
    assert run["status"] == "failed" and run["errors"]
    assert (Path(run["directory"]) / "run.json").exists()


def test_reference_hash_must_match(tmp_path, pdf_bytes, entry):
    with pytest.raises(ValueError, match="hash"):
        run_benchmark(pdf_bytes=pdf_bytes, filename="full.pdf", entries=[entry], output_root=tmp_path,
            reference={"document":{"pdf_sha256":"wrong"}}, client_factory=lambda k,p: FakeClient())
