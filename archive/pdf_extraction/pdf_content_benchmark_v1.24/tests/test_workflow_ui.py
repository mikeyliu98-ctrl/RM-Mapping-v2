"""Offline UI contract checks for explicit page selection and workflow isolation."""

from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

import pdf_content_benchmark
from pdf_content_benchmark import runner, storage
from pdf_content_benchmark.config import ModelParameters


APP = Path(__file__).resolve().parents[1] / "app.py"


@pytest.fixture
def workflow_ui(benchmark_run, entry, monkeypatch):
    """Replace only the workflow service; exercise real Streamlit review controls."""
    run = deepcopy(benchmark_run)
    first = deepcopy(run["models"][0]["document"])
    second = deepcopy(first)
    second["pages"][0]["blocks"][0]["text"] = "Candidate B literal source wording 12.5%"
    run["workflow"] = {
        "status": "draft", "candidates": {"C0001": first, "C0002": second},
        "candidate_labels": {"C0001": "Independent pass 1", "C0002": "Independent pass 2"},
        "comparison": [{"pdf_page_number": number, "agrees": number != 1,
            "differences": ["text"] if number == 1 else [], "review_required": number == 1,
            "flags": ["native_text_disagreement"] if number == 1 else []} for number in range(1, 4)],
        "selections": {}, "verifications": [],
        "configuration": {"verification_entry": entry,
            "verification_parameters": ModelParameters(reasoning_effort="medium", attempts=1).snapshot(),
            "max_verification_rounds": 1},
    }
    calls = {"selection": [], "verification": [], "loaded": []}

    def assemble(value, require_accepted=False):
        workflow = value["workflow"]
        pages, unresolved = [], []
        for number in range(1, 4):
            decision = workflow["selections"].get(str(number), {})
            if decision.get("accepted"):
                candidate = workflow["candidates"][decision["candidate_id"]]
                pages.append(deepcopy(next(page for page in candidate["pages"]
                    if page["pdf_page_number"] == number)))
            else:
                unresolved.append(number)
                pages.append({"schema_version": "pdf-content-v1", "pdf_page_number": number,
                    "printed_page_label": None, "status": "failed", "blocks": [],
                    "uncertainty_notes": ["No accepted selection"]})
        return {"document": {**first, "pages": pages}, "manifest": {"unresolved_pages": unresolved},
            "status": "draft" if unresolved else "accepted", "unresolved_pages": unresolved}

    def save(value):
        assembly = assemble(value)
        files = {"json": "workflow.json", "document": "assembled.json", "markdown": "assembled.md",
            "manifest": "assembly-manifest.json", "excel": "workflow.xlsx", "bundle": "assembled-sources.zip"}
        paths = {}
        for key, filename in files.items():
            path = Path(value["directory"]) / filename
            payload = json.dumps(assembly["document"] if key == "document" else value["workflow"],
                ensure_ascii=False, indent=2).encode()
            path.write_bytes(payload)
            paths[key] = path
        return paths

    def select(value, number, candidate_id, **kwargs):
        calls["selection"].append({"number": number, "candidate_id": candidate_id, **kwargs})
        value["workflow"]["selections"][str(number)] = {"candidate_id": candidate_id, **kwargs}
        save(value)

    def verify(value, numbers, **kwargs):
        calls["verification"].append({"numbers": numbers, **kwargs})
        for number in numbers:
            value["workflow"]["verifications"].append({"pdf_page_number": number,
                "status": "unresolved", "reason": "Human review still required"})
        kwargs["progress"]({"message": "Checked only the selected source page"})
        save(value)

    def load(directory):
        calls["loaded"].append(directory)
        return run

    fake = SimpleNamespace(assemble_run=assemble, save_workflow=save,
        select_page=select, verify_pages=verify, load_workflow=load)
    monkeypatch.setattr(pdf_content_benchmark, "two_pass", fake, raising=False)
    # Concurrent implementation may add new modules while these UI-only tests run.
    monkeypatch.setattr(storage, "code_snapshot", lambda: {"sha256": runner.LOADED_CODE_SHA256})
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    return run, calls, save


def app_with_workflow(workflow_ui, entry):
    run, _, _ = workflow_ui
    app = AppTest.from_file(str(APP))
    app.session_state["pdf_content_catalog"] = {"models": [entry]}
    app.session_state["pdf_content_run"] = run
    return app.run(timeout=20)


def test_workflow_mode_defaults_to_efficient_and_preserves_two_pass_settings(workflow_ui, entry):
    app = AppTest.from_file(str(APP))
    app.session_state["pdf_content_catalog"] = {"models": [entry]}
    app.run(timeout=20)
    assert not app.exception, [error.message for error in app.exception]
    workflow = next(widget for widget in app.selectbox if widget.label == "Extraction workflow")
    assert workflow.value == "Efficient extraction and Python assembly"
    workflow.select("Two-pass verification and Python assembly").run(timeout=20)
    assert not app.exception, [error.message for error in app.exception]
    assert next(widget for widget in app.selectbox if widget.label == "Verification model").value == entry["model_id"]
    assert next(widget for widget in app.selectbox if widget.label == "Verification reasoning effort").value == "high"
    assert next(widget for widget in app.checkbox
        if widget.label == "Automatically verify disputed or source-flagged pages").value is True
    assert next(widget for widget in app.number_input
        if widget.label == "Maximum verification rounds per page").value == 1
    next(button for button in app.button if button.label == "Add model run").click().run(timeout=20)
    assert any("exactly one primary model" in warning.value for warning in app.warning)
    assert next(button for button in app.button if button.label == "Run Content Extraction Benchmark").disabled


def test_workflow_draft_downloads_and_candidates_have_no_legacy_export_side_effect(workflow_ui, entry, monkeypatch):
    from pdf_content_benchmark import export

    def forbidden(*args, **kwargs):
        raise AssertionError("Workflow display must not rewrite raw benchmark exports")

    monkeypatch.setattr(export, "save_exports", forbidden)
    app = app_with_workflow(workflow_ui, entry)
    assert not app.exception, [error.message for error in app.exception]
    assert len(app.get("download_button")) == 6
    assert any("unresolved actual PDF pages 1, 2, 3" in warning.value for warning in app.warning)
    assert any("Candidate B literal source wording" in code.value for code in app.code)
    assert next(button for button in app.button if button.label == "Save page selection").disabled
    next(widget for widget in app.selectbox if widget.label == "Actual PDF page to inspect").select(3).run(timeout=20)
    assert any("PDF page 3" in code.value for code in app.code)


def test_human_selection_copies_chosen_candidate_and_requires_acceptance(workflow_ui, entry):
    run, calls, _ = workflow_ui
    original = deepcopy(run["workflow"]["candidates"])
    app = app_with_workflow(workflow_ui, entry)
    next(widget for widget in app.selectbox if widget.label == "Page version to assemble").select_index(1).run(timeout=20)
    next(widget for widget in app.text_area if widget.label == "Reason for this page selection").input(
        "Compared wording and numbers with the source image")
    next(widget for widget in app.checkbox if widget.label == "Accept this page after checking the source").check()
    app.run(timeout=20)
    next(button for button in app.button if button.label == "Save page selection").click().run(timeout=20)
    assert not app.exception, [error.message for error in app.exception]
    assert calls["selection"] == [{"number": 1, "candidate_id": "C0002", "accepted": True,
        "reason": "Compared wording and numbers with the source image", "verification": "human"}]
    assembled = json.loads((Path(run["directory"]) / "assembled.json").read_text())
    assert assembled["pages"][0] == original["C0002"]["pages"][0]
    assert [page["pdf_page_number"] for page in assembled["pages"]] == [1, 2, 3]
    assert assembled["pages"][1]["status"] == "failed"
    assert run["workflow"]["candidates"] == original
    assert any("unresolved actual PDF pages 2, 3" in warning.value for warning in app.warning)


def test_manual_verification_is_page_only_uses_saved_settings_and_obeys_cap(workflow_ui, entry):
    _, calls, _ = workflow_ui
    app = app_with_workflow(workflow_ui, entry)
    next(widget for widget in app.text_input if widget.label == "OpenAI API key").input("offline-test-key")
    next(widget for widget in app.selectbox if widget.label == "Actual PDF page to inspect").select(2)
    app.run(timeout=20)
    next(button for button in app.button if button.label == "Verify this page against source").click().run(timeout=20)
    assert not app.exception, [error.message for error in app.exception]
    assert calls["verification"][0]["numbers"] == [2]
    assert calls["verification"][0]["api_key"] == "offline-test-key"
    assert "entry" not in calls["verification"][0] and "parameters" not in calls["verification"][0]
    app.run(timeout=20)
    assert next(button for button in app.button if button.label == "Verify this page against source").disabled
    assert any("offline-model · reasoning medium" in caption.value for caption in app.caption)


def test_saved_workflow_loader_uses_workflow_directory(workflow_ui, entry, monkeypatch):
    run, calls, save = workflow_ui
    save(run)
    import pdf_content_benchmark.config as config

    monkeypatch.setattr(config, "RUNS", Path(run["directory"]).parent)
    app = AppTest.from_file(str(APP))
    app.session_state["pdf_content_catalog"] = {"models": [entry]}
    app.run(timeout=20)
    next(widget for widget in app.selectbox if widget.label == "Extraction workflow").select(
        "Two-pass verification and Python assembly").run(timeout=20)
    next(button for button in app.button if button.label == "Load saved two-pass workflow").click().run(timeout=20)
    assert not app.exception, [error.message for error in app.exception]
    assert calls["loaded"] == [Path(run["directory"])]
    assert len(app.get("download_button")) == 6


def test_changing_candidate_clears_previous_acceptance_and_reason(workflow_ui, entry):
    run, _, _ = workflow_ui
    run["workflow"]["selections"]["1"] = {"candidate_id": "C0001", "accepted": True,
        "reason": "Reviewed candidate A", "verification": "human"}
    app = app_with_workflow(workflow_ui, entry)
    assert next(widget for widget in app.checkbox
        if widget.label == "Accept this page after checking the source").value is True
    next(widget for widget in app.selectbox if widget.label == "Page version to assemble").select_index(1).run(timeout=20)
    assert not next(widget for widget in app.checkbox
        if widget.label == "Accept this page after checking the source").value
    assert next(widget for widget in app.text_area if widget.label == "Reason for this page selection").value == ""
    assert next(button for button in app.button if button.label == "Save page selection").disabled


def test_verified_correction_refreshes_selection_without_accepting_an_old_candidate(workflow_ui, entry):
    run, _, save = workflow_ui
    fake = pdf_content_benchmark.two_pass
    original_verify = fake.verify_pages

    def corrected_verify(value, numbers, **kwargs):
        original_verify(value, numbers, **kwargs)
        number = numbers[0]
        document = deepcopy(value["workflow"]["candidates"]["C0001"])
        document["pages"] = [deepcopy(next(page for page in document["pages"]
            if page["pdf_page_number"] == number))]
        document["pages"][0]["blocks"][0]["text"] = "Source-verified correction 12.5%"
        value["workflow"]["candidates"]["V0001"] = document
        value["workflow"]["candidate_labels"]["V0001"] = "Verified correction"
        value["workflow"]["selections"][str(number)] = {"candidate_id": "V0001", "accepted": True,
            "reason": "Verified wording against source region", "verification": "V0001"}
        save(value)

    fake.verify_pages = corrected_verify
    app = app_with_workflow(workflow_ui, entry)
    next(widget for widget in app.text_input if widget.label == "OpenAI API key").input("offline-test-key").run(timeout=20)
    next(button for button in app.button if button.label == "Verify this page against source").click().run(timeout=20)
    assert not app.exception, [error.message for error in app.exception]
    assert next(widget for widget in app.selectbox if widget.label == "Page version to assemble").value == "V0001"
    assert next(widget for widget in app.checkbox if widget.label == "Accept this page after checking the source").value
    next(widget for widget in app.selectbox if widget.label == "Page version to assemble").select_index(0).run(timeout=20)
    assert not next(widget for widget in app.checkbox if widget.label == "Accept this page after checking the source").value
    assert next(widget for widget in app.text_area if widget.label == "Reason for this page selection").value == ""


def test_current_guard_decision_is_distinct_from_historical_verification_and_provenance(workflow_ui, entry):
    run, _, _ = workflow_ui
    workflow = run["workflow"]
    workflow["selections"]["1"] = {"candidate_id": "C0001", "accepted": False,
        "reason": "Independent source checks require review", "verification": "V0001"}
    workflow["verifications"] = [{"verification_id": "V0001", "pdf_page_number": 1,
        "status": "accepted", "decision": {"decision": "accept_a"}}]
    workflow["acceptance_validation_version"] = "guard-fixture-v1"
    workflow["acceptance_validation"] = [{"pdf_page_number": 1, "previous_accepted": True,
        "current_accepted": False, "flags": ["native_text_disagreement"]}]
    workflow["local_recoveries"] = [{"verification_id": "V0002", "raw_response_sha256": "retained-response-hash"}]
    workflow["local_revalidation"] = {"source_workflow_sha256": "original-workflow-hash",
        "model_calls": 0, "note": "Local checks only"}
    app = app_with_workflow(workflow_ui, entry)
    assert not app.exception, [error.message for error in app.exception]
    assert any("Current saved page decision: Awaiting review · Independent pass 1" in caption.value
        for caption in app.caption)
    assert not next(widget for widget in app.checkbox
        if widget.label == "Accept this page after checking the source").value
    inspector = next(expander for expander in app.expander
        if expander.label == "Frozen inputs, settings and verification history")
    inspected = "\n".join(str(element.value) for element in inspector.get("json"))
    assert '"status": "accepted"' in inspected
    assert "acceptance_validation" in inspected and "guard-fixture-v1" in inspected
    assert "local_recoveries" in inspected and "retained-response-hash" in inspected
    assert "local_revalidation" in inspected and "original-workflow-hash" in inspected
    assert workflow["verifications"][0]["status"] == "accepted"


def test_workflow_ui_with_real_two_pass_service_preserves_raw_files(pdf_bytes, entry, tmp_path, monkeypatch):
    """Real Python assembly and exports, mocked extraction API, real review widgets."""
    from pdf_content_benchmark import two_pass
    from pdf_content_benchmark.config import PreparationConfiguration
    from pdf_content_benchmark.tests.conftest import FakeClient

    run = two_pass.run_two_pass(pdf_bytes=pdf_bytes, filename="fixture.pdf", entry=entry,
        parameters=ModelParameters(reasoning_effort="low", attempts=1),
        verification_parameters=ModelParameters(reasoning_effort="medium", attempts=1),
        pdf_configuration=PreparationConfiguration(ocr=False, send_detail_crops=False),
        auto_verify=False, output_root=tmp_path, client_factory=lambda key, params: FakeClient())
    directory = Path(run["directory"])
    raw_paths = [directory / "run.json", *sorted((directory / "models").glob("*.json"))]
    raw_bytes = {path: path.read_bytes() for path in raw_paths}
    second_page = deepcopy(run["workflow"]["candidates"]["C0002"]["pages"][1])
    monkeypatch.setattr(storage, "code_snapshot", lambda: {"sha256": runner.LOADED_CODE_SHA256})
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    app = AppTest.from_file(str(APP))
    app.session_state["pdf_content_catalog"] = {"models": [entry]}
    app.session_state["pdf_content_run"] = run
    app.run(timeout=20)
    assert not app.exception, [error.message for error in app.exception]
    assert len(app.get("download_button")) == 6
    next(widget for widget in app.selectbox if widget.label == "Actual PDF page to inspect").select(2).run(timeout=20)
    next(widget for widget in app.selectbox if widget.label == "Page version to assemble").select_index(1).run(timeout=20)
    next(widget for widget in app.checkbox if widget.label == "Accept this page after checking the source").check()
    next(widget for widget in app.text_area if widget.label == "Reason for this page selection").input(
        "Confirmed candidate B against the actual second source page")
    app.run(timeout=20)
    next(button for button in app.button if button.label == "Save page selection").click().run(timeout=20)
    assert not app.exception, [error.message for error in app.exception]
    assembled = json.loads((directory / "assembled.json").read_text())
    assert assembled["pages"][1] == second_page
    manifest = json.loads((directory / "assembly-manifest.json").read_text())
    assert manifest["pages"][1]["candidate_id"] == "C0002"
    assert all(path.read_bytes() == value for path, value in raw_bytes.items())
    assert two_pass.load_workflow(directory)["workflow"]["selections"]["2"]["accepted"] is True
