import io
import json
from pathlib import Path
import re
from types import SimpleNamespace

from openpyxl import load_workbook
import pymupdf as fitz
import pytest

from knowledge_loader import build_instructions
from model_extraction_benchmark.config import ModelParameters
from model_extraction_benchmark.export import workbook_bytes, save_exports
from model_extraction_benchmark.runner import create_client, run_benchmark, summary_rows
from model_extraction_benchmark.storage import create_run_directory, digest
from model_extraction_benchmark.tests.conftest import FakeClient, QUOTE


def test_success_reuses_production_prompt_schema_and_pages(benchmark_run):
    run = benchmark_run
    assert run["status"] == "completed", run.get("errors")
    model = run["models"][0]
    assert model["status"] == "completed", model["errors"]
    assert model["coverage"] == {"action": ["P0001"], "target": ["P0001"]}
    assert model["records"][0]["source_validation_errors"] == []
    assert model["evaluation"]["metrics"]["f1"] == 1
    assert model["tokens"]["input_tokens"] == 2000
    assert model["tokens"]["cached_input_tokens"] == 500
    assert model["tokens"]["api_calls"] == 2
    first = model["calls"][0]
    assert first["instructions_sha256"] == digest(build_instructions("action_extraction").encode())
    payload = json.loads((Path(run["directory"]) / first["input_file"]).read_text())
    assert payload["schema"]["name"] == "ChunkActionExtractionOutput"
    assert payload["instructions"] == build_instructions("action_extraction")
    assert "Current document-title fallback" in payload["input"][0]["content"][0]["text"]
    assert json.loads(payload["input"][0]["content"][1]["text"])["primary_units"][0]["pdf_page_number"] == 1


def test_client_allows_long_responses_with_short_connection_timeout():
    client = create_client("offline-test-key", ModelParameters())
    try:
        assert client.timeout.read == 600
        assert client.timeout.connect == 10
        assert client.max_retries == 0
    finally:
        client.close()


def test_completed_batch_is_checkpointed_before_next_request(tmp_path, pdf_bytes, model_entry):
    client = FakeClient()
    original = client.create
    checkpoints = []

    def create(**kwargs):
        if kwargs["text"]["format"]["name"] == "ChunkTargetExtractionOutput":
            checkpoint_path = next(tmp_path.glob("*/models/*.json"))
            checkpoint = json.loads(checkpoint_path.read_text())
            assert checkpoint["status"] == "running"
            assert checkpoint["coverage"]["action"] == ["P0001"]
            assert checkpoint["records"][0]["evidence_quote"] == QUOTE
            checkpoints.append(checkpoint)
        return original(**kwargs)

    client.responses.create = create
    run = run_benchmark(pdf_bytes=pdf_bytes, filename="policy.pdf", entries=[model_entry],
        output_root=tmp_path, client_factory=lambda key, params: client)
    assert run["status"] == "completed" and len(checkpoints) == 1


def test_one_model_failure_does_not_stop_other_models(tmp_path, pdf_bytes, model_entry, reference):
    denied = {**model_entry, "model_id": "denied-model"}
    instances = []
    def factory(key, params):
        client = FakeClient()
        original = client.create
        def route(**kwargs):
            if kwargs["model"] == "denied-model":
                error = RuntimeError("Account does not have access")
                error.status_code = 403
                raise error
            return original(**kwargs)
        client.responses.create = route
        instances.append(client)
        return client
    run = run_benchmark(pdf_bytes=pdf_bytes, filename="policy.pdf", entries=[model_entry, denied],
        output_root=tmp_path, reference=reference, client_factory=factory)
    assert run["status"] == "partial"
    assert [m["status"] for m in run["models"]] == ["completed", "failed"]
    assert run["models"][1]["tokens"]["api_calls"] == 1
    assert run["models"][1]["cost"]["total_estimated_cost"] is None
    assert all(c.closed for c in instances)


def test_all_models_receive_identical_inputs(tmp_path, pdf_bytes, model_entry):
    second = {**model_entry, "model_id": "another-model"}
    run = run_benchmark(pdf_bytes=pdf_bytes, filename="policy.pdf", entries=[model_entry, second],
        output_root=tmp_path, client_factory=lambda key, params: FakeClient())
    assert [c["input_sha256"] for c in run["models"][0]["calls"]] == [c["input_sha256"] for c in run["models"][1]["calls"]]
    assert run["models"][0]["configuration"]["parameters"] == run["models"][1]["configuration"]["parameters"]


def test_usage_is_saved_even_on_invalid_model_response(tmp_path, pdf_bytes, model_entry):
    run = run_benchmark(pdf_bytes=pdf_bytes, filename="policy.pdf", entries=[model_entry],
        parameters={model_entry["model_id"]: ModelParameters(attempts=1)}, output_root=tmp_path,
        client_factory=lambda key, params: FakeClient("invalid"))
    model = run["models"][0]
    assert model["status"] == "failed"
    assert model["tokens"]["api_calls"] == 2
    assert model["tokens"]["input_tokens"] == 2000
    assert model["calls"][0]["response"]["output_text"] == "This is not JSON"
    assert model["evaluation"]["metrics"]["schema_compliance"] == 0
    assert model["cost"]["total_estimated_cost"] is not None


def test_incomplete_page_coverage_never_passes(tmp_path, pdf_bytes, model_entry):
    run = run_benchmark(pdf_bytes=pdf_bytes, filename="policy.pdf", entries=[model_entry], output_root=tmp_path,
        client_factory=lambda key, params: FakeClient("coverage"))
    assert run["status"] == "partial"
    assert run["models"][0]["coverage"] == {"action": [], "target": []}
    assert run["models"][0]["chunk_outputs"][0]["completion_exact"] is False


def test_output_limit_recovers_with_smaller_batches_and_preserves_parameters(tmp_path, model_entry):
    document = fitz.open()
    for _ in range(6):
        document.new_page().insert_text((55, 65), QUOTE)
    pdf = document.tobytes()
    document.close()
    client = FakeClient()
    original = client.create

    def create(**kwargs):
        response = original(**kwargs)
        payload = json.loads(kwargs["input"][0]["content"][1]["text"])
        pages = payload["document_isolation"]["assigned_page_ids"]
        if kwargs["text"]["format"]["name"] == "ChunkActionExtractionOutput" and len(pages) > 3:
            response.status = "incomplete"
            response.incomplete_details = SimpleNamespace(reason="max_output_tokens")
            response.usage = SimpleNamespace(model_dump=lambda: {"input_tokens": 1000,
                "input_tokens_details": {}, "output_tokens": 16000,
                "output_tokens_details": {"reasoning_tokens": 10645}, "total_tokens": 17000})
        return response

    client.responses.create = create
    events = []
    run = run_benchmark(pdf_bytes=pdf, filename="policy.pdf", entries=[{**model_entry, "reasoning_efforts": ["xhigh"]}],
        parameters={"C0001": ModelParameters(reasoning_effort="xhigh", max_output_tokens=16000, attempts=2)},
        output_root=tmp_path, client_factory=lambda key, params: client, progress=events.append)
    model = run["models"][0]
    assert run["status"] == "completed", model["errors"]
    assert model["coverage"] == {"action": [f"P{n:04d}" for n in range(1, 7)], "target": [f"P{n:04d}" for n in range(1, 7)]}
    assert len(model["calls"]) == 4  # Incomplete batch, two smaller batches, target batch.
    assert model["calls"][0]["incomplete_reason"] == "max_output_tokens"
    assert "10,645 reasoning tokens" in model["calls"][0]["error"]
    assert model["calls"][0]["usage"]["output_tokens"] == 16000
    assert all(request["max_output_tokens"] == 16000 and request["reasoning"] == {"effort": "xhigh"} for request in client.requests)
    recovery = next(event for event in events if event.get("phase") == "batch_split")
    assert recovery["retry_page_batches"] == [["P0001", "P0002", "P0003"], ["P0004", "P0005", "P0006"]]
    split_error = next(error for error in model["errors"] if error.get("resolution") == "split_and_retry")
    assert split_error["retry_page_batches"] == recovery["retry_page_batches"]
    assert len(model["records"]) == 1  # The unfinished parent response is not accepted.
    assert model["records"][0]["source_unit_ids"] == ["P0001"]


def test_malformed_pdf_saved_as_failed_run_without_api_calls(tmp_path, model_entry):
    def never(*args):
        pytest.fail("API client created before PDF validation")
    run = run_benchmark(pdf_bytes=b"broken", filename="policy.pdf", entries=[model_entry], output_root=tmp_path, client_factory=never)
    assert run["status"] == "failed"
    assert run["models"] == []
    assert Path(run["directory"], "run.json").exists()
    assert workbook_bytes(run)


def test_wrong_reference_document_is_rejected(tmp_path, pdf_bytes, model_entry, reference):
    reference["metadata"]["pdf_sha256"] = "different"
    with pytest.raises(ValueError, match="hash"):
        run_benchmark(pdf_bytes=pdf_bytes, filename="policy.pdf", entries=[model_entry], reference=reference,
            output_root=tmp_path, client_factory=lambda key, params: FakeClient())


def test_reference_page_outside_pdf_prevents_api_calls(tmp_path, pdf_bytes, model_entry, reference):
    reference["records"][0]["pdf_page_numbers"] = [2]
    def never(*args):
        pytest.fail("Invalid reference started API calls")
    run = run_benchmark(pdf_bytes=pdf_bytes, filename="policy.pdf", entries=[model_entry], reference=reference,
        output_root=tmp_path, client_factory=never)
    assert run["status"] == "failed"
    assert "outside" in run["errors"][0]["message"]


def test_reproducibility_snapshots_and_unique_ids(tmp_path, pdf_bytes, model_entry, monkeypatch):
    monkeypatch.setattr("model_extraction_benchmark.runner.utc_now", lambda: "2026-10-06T17:20:30+00:00")
    runs = [run_benchmark(pdf_bytes=pdf_bytes, filename="policy.pdf", entries=[model_entry], output_root=tmp_path,
        client_factory=lambda key, params: FakeClient()) for _ in range(2)]
    assert runs[0]["run_id"] != runs[1]["run_id"]
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}_account-model", runs[0]["run_id"])
    assert runs[1]["run_id"] == runs[0]["run_id"] + "_02"
    assert Path(runs[0]["directory"], "run.json").exists()
    assert Path(runs[1]["directory"], "run.json").exists()
    run = runs[0]
    assert run["prompt_snapshots"]["action_extraction"]["text"] == build_instructions("action_extraction")
    assert run["code"]["sha256"]
    assert run["extraction_sop_version"] == "2.6"
    assert run["pdf_processing"]["configuration"]["ocr_language"] == "eng"
    assert run["models"][0]["configuration"]["parameters"]["omitted_parameters"]["temperature"] == "API default"


def test_folder_name_lists_distinct_model_codes_for_comparisons(tmp_path):
    directory = create_run_directory(tmp_path, ["gpt-6.1-sol", "gpt-6-luna", "gpt-6.1-sol"], "2026-10-06T17:20:30+00:00")
    assert directory.name.endswith("_gpt-6.1-sol+gpt-6-luna")


def test_folder_model_codes_cannot_escape_output_root_or_exceed_name_limit(tmp_path):
    directory = create_run_directory(tmp_path, ["../../outside/model:code", "long-model-" * 40], "2026-10-06T17:20:30+00:00")
    assert directory.parent == tmp_path
    assert len(directory.name.encode()) <= 255
    assert "/" not in directory.name and ":" not in directory.name


def test_excel_has_all_required_sheets_and_safe_text(benchmark_run):
    model = benchmark_run["models"][0]
    model["records"][0]["audit_notes"] = '=HYPERLINK("https://untrusted.invalid", "click")'
    data = workbook_bytes(benchmark_run)
    book = load_workbook(io.BytesIO(data))
    assert book.sheetnames[:4] == ["Benchmark Summary", "Model Configuration", "Cost & Token Usage", "PDF Processing Diagnostics"]
    assert book.sheetnames[-2:] == ["Evaluation Results", "Error Log"]
    extraction = book[book.sheetnames[4]]
    headers = [c.value for c in extraction[1]]
    assert "evidence_quote" in headers
    assert extraction.cell(2, headers.index("evidence_quote") + 1).value == QUOTE
    assert extraction.cell(2, headers.index("audit_notes") + 1).data_type == "s"
    assert book["Benchmark Summary"].freeze_panes == "B2"
    book.close()


def test_saved_human_review_is_exported(benchmark_run):
    review = benchmark_run["models"][0]["evaluation"]["reviews"][0]
    review["review_status"] = "Correct"
    review["review_notes"] = "Checked against original PDF"
    workbook_path, json_path = save_exports(benchmark_run)
    persisted = json.loads(json_path.read_text())
    assert persisted["models"][0]["evaluation"]["reviews"][0]["review_status"] == "Correct"
    workbook = load_workbook(workbook_path)
    values = [str(c.value) for row in workbook["Evaluation Results"] for c in row]
    assert "Correct" in values
    assert "Checked against original PDF" in values
    workbook.close()


def test_same_model_runs_with_independent_reasoning_outputs_and_checkpoints(tmp_path, pdf_bytes, model_entry, reference):
    events = []
    clients = []
    def factory(key, parameters):
        client = FakeClient()
        clients.append(client)
        return client
    run = run_benchmark(pdf_bytes=pdf_bytes, filename="policy.pdf", entries=[model_entry, model_entry],
        parameters={"C0001": ModelParameters(reasoning_effort="medium"), "C0002": ModelParameters(reasoning_effort="high")},
        output_root=tmp_path, reference=reference, client_factory=factory, progress=events.append)
    assert run["status"] == "completed"
    assert [m["case_id"] for m in run["models"]] == ["C0001", "C0002"]
    assert [m["model_id"] for m in run["models"]] == [model_entry["model_id"]] * 2
    assert [m["configuration"]["parameters"]["reasoning_effort"] for m in run["models"]] == ["medium", "high"]
    assert {client.requests[0]["reasoning"]["effort"] for client in clients} == {"medium", "high"}
    assert len(list(Path(run["directory"], "models").glob("*.json"))) == 2
    assert len(list(Path(run["directory"], "calls").glob("*/*.json"))) == 4
    assert {e["case_id"] for e in events} == {"C0001", "C0002"}
    call_ids = [call["call_id"] for model in run["models"] for call in model["calls"]]
    assert len(set(call_ids)) == len(call_ids)
    assert run["models"][0]["calls"][0]["input_sha256"] == run["models"][1]["calls"][0]["input_sha256"]
    rows = summary_rows(run)
    assert rows[0]["Model"] != rows[1]["Model"]
    book = load_workbook(io.BytesIO(workbook_bytes(run)))
    sheet = book["Model Configuration"]
    header = [c.value for c in sheet[1]]
    assert [sheet.cell(row, header.index("case_id") + 1).value for row in (2, 3)] == ["C0001", "C0002"]
    assert len([name for name in book.sheetnames if name.startswith("Extract ")]) == 2
    book.close()


def test_failed_reasoning_configuration_does_not_stop_same_model_other_configuration(tmp_path, pdf_bytes, model_entry):
    def factory(key, parameters):
        client = FakeClient()
        original = client.create
        def create(**kwargs):
            if kwargs["reasoning"]["effort"] == "low":
                error = RuntimeError("Reasoning setting unavailable")
                error.status_code = 400
                raise error
            return original(**kwargs)
        client.responses.create = create
        return client
    run = run_benchmark(pdf_bytes=pdf_bytes, filename="policy.pdf", entries=[model_entry, model_entry],
        parameters={"C0001": ModelParameters(reasoning_effort="low"), "C0002": ModelParameters(reasoning_effort="high")},
        output_root=tmp_path, client_factory=factory)
    assert [m["status"] for m in run["models"]] == ["failed", "completed"]
    assert run["models"][0]["errors"][0]["case_id"] == "C0001"
    assert run["models"][1]["records"]
