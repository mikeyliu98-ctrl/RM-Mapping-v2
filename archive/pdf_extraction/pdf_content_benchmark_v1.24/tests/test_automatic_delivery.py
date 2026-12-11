"""Best-effort delivery exports content without inventing quality passes."""

import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from pdf_content_benchmark import delivery
from pdf_content_benchmark.config import ModelParameters, PreparationConfiguration
from pdf_content_benchmark.progress_view import RunProgress
from pdf_content_benchmark.two_pass import (run_two_pass, load_workflow, select_page,
    record_source_region_resolution, verification_instructions, verification_prompt_version)
from .conftest import FakeClient, FakeResponse
from .test_two_pass import VerificationClient, VariantClient


def run_auto(tmp_path, pdf_bytes, entry, raw_factory=FakeClient, verifier_factory=VerificationClient, **extra):
    clients = []
    def factory(key, parameters):
        client = verifier_factory() if parameters.reasoning_effort == "high" else raw_factory()
        clients.append(client)
        return client
    return run_two_pass(pdf_bytes=pdf_bytes, filename="fixture.pdf", entry=entry,
        delivery_policy=delivery.AUTOMATIC,
        parameters=ModelParameters(reasoning_effort="low", attempts=1),
        verification_parameters=ModelParameters(reasoning_effort="high", attempts=1),
        pdf_configuration=PreparationConfiguration(content_rules_version=5, ocr=False, visual_ocr=False, send_detail_crops=False),
        output_root=tmp_path, client_factory=factory, **extra), clients


class OmitNumber(FakeClient):
    def create(self, **payload):
        response = super().create(**payload)
        value = json.loads(response.output_text)
        value["blocks"][0]["text"] = value["blocks"][0]["text"].replace("10.5%", "")
        return FakeResponse(value, payload["model"])


def test_known_omission_is_delivered_with_failed_quality_check_and_no_human_queue(tmp_path, pdf_bytes, entry):
    run, clients = run_auto(tmp_path, pdf_bytes, entry, OmitNumber, lambda: VerificationClient("accept_a"))
    state = run["workflow"];report = state["delivery"]
    assert state["status"] == "completed_with_warnings"
    assert report["delivered_pages"] == [1, 2, 3] and not report["failed_pages"]
    assert report["pending_human_review_pages"] == [] and not report["human_review_required"]
    assert 1 in report["warning_pages"] and not state["selections"]["1"]["accepted"]
    assert not report["pages"][0]["quality_checks_passed"]
    assert any("missing word" in warning for warning in report["pages"][0]["warnings"])
    assert "10.5%" not in state["assembly"]["document"]["pages"][0]["blocks"][0]["text"]
    assert sum(len(c.requests) for c in clients) == 7  # Six raw calls plus one bounded audit.
    out = Path(run["directory"])
    for name in ["assembled.json", "assembled.md", "workflow.xlsx", "assembly-manifest.json"]:
        assert (out/name).is_file()
    markdown = (out/"assembled.md").read_text()
    assert "Human review: disabled" in markdown and "awaits acceptance" not in markdown
    loaded = load_workflow(out)
    assert loaded["workflow"]["status"] == "completed_with_warnings"
    tracker = RunProgress.from_run(loaded)
    assert tracker.fraction == 1 and tracker.tile(1) == ("green", "Finished · warnings")
    assert all(s.get("verification") != "human" for s in state["selections"].values())


def test_unresolved_live_audit_is_finalizing_not_a_human_review_request():
    tracker = RunProgress(["C0001", "C0002"], automatic_delivery=True)
    tracker.update({"phase": "preparation_started", "total_pages": 2})
    tracker.update({"phase": "verification_finished", "pdf_page_number": 1, "status": "unresolved"})
    assert tracker.tile(1) == ("yellow", "Finalizing · warnings")
    assert "need attention" not in tracker.bar_label()
    assert "needs attention" not in tracker.html()
    tracker.update({"phase": "waiting", "stage": "source_page_verification", "page_ids": ["P00002"],
        "attempt": 2, "elapsed_seconds": 300, "timeout_seconds": 600})
    assert tracker.tile(2) == ("yellow", "Audit slow")
    assert tracker.pages[2].audit_request["attempt"] == 2
    tracker.update({"phase": "verification_finished", "pdf_page_number": 2, "status": "failed"})
    assert tracker.tile(2) == ("yellow", "Finalizing · warnings")


def test_unresolved_audit_falls_back_to_available_raw_output(tmp_path, pdf_bytes, entry):
    run, _ = run_auto(tmp_path, pdf_bytes, entry, OmitNumber, lambda: VerificationClient("unresolved"))
    state = run["workflow"]
    assert state["delivery"]["delivered_pages"] == [1, 2, 3]
    assert state["selections"]["1"]["verification"] == "automatic_best_effort"
    assert state["selections"]["1"]["candidate_id"] in state["raw_case_ids"]
    assert state["verifications"][0]["decision"]["decision"] == "unresolved"


def test_audit_api_failure_preserves_raw_output_and_error(tmp_path, pdf_bytes, entry):
    run, _ = run_auto(tmp_path, pdf_bytes, entry, OmitNumber, lambda: FakeClient("denied"))
    state = run["workflow"]
    assert state["delivery"]["delivered_pages"] == [1, 2, 3]
    assert state["delivery"]["pages"][0]["errors"]
    assert not state["delivery"]["human_review_required"]


def test_invalid_verifier_evidence_cannot_select_unsupported_candidate(tmp_path, pdf_bytes, entry):
    run, _ = run_auto(tmp_path, pdf_bytes, entry, OmitNumber, lambda: VerificationClient(bad_evidence=True))
    state = run["workflow"]
    assert state["selections"]["1"]["candidate_id"] in state["raw_case_ids"]
    assert state["delivery"]["pages"][0]["errors"]


def test_failed_page_is_exported_as_failed_placeholder_and_no_review_is_requested(tmp_path, pdf_bytes, entry):
    run, _ = run_auto(tmp_path, pdf_bytes, entry, lambda: FakeClient("page2_invalid"), lambda: FakeClient("denied"))
    state = run["workflow"]
    assert state["status"] == "completed_with_failures"
    assert state["delivery"]["failed_pages"] == [2]
    assert state["delivery"]["delivered_pages"] == [1, 3]
    assert state["delivery"]["pending_human_review_pages"] == []
    assert state["assembly"]["document"]["pages"][1]["status"] == "failed"
    assert RunProgress.from_run(run).tile(2) == ("red", "Failed")
    assert (Path(run["directory"])/"assembled.json").is_file()


def test_no_audit_mode_still_finalizes_automatically(tmp_path, pdf_bytes, entry):
    run, clients = run_auto(tmp_path, pdf_bytes, entry, OmitNumber, auto_verify=False)
    assert sum(len(c.requests) for c in clients) == 6
    assert run["workflow"]["delivery"]["delivered_pages"] == [1, 2, 3]
    assert run["workflow"]["delivery"]["warning_pages"] == [1]


def test_human_selection_and_source_review_are_disabled(tmp_path, pdf_bytes, entry):
    run, _ = run_auto(tmp_path, pdf_bytes, entry, auto_verify=False)
    with pytest.raises(ValueError, match="Human page selection is disabled"):
        select_page(run, 1, "C0001", True, "Manual approval")
    with pytest.raises(ValueError, match="Human source review is disabled"):
        record_source_region_resolution(run, 1, region_id="N1", state="extracted_text", source_image_ref="unused", reviewer="Human", reason="Manual")


def test_automatic_ui_has_downloads_and_no_human_approval_controls(tmp_path, pdf_bytes, entry):
    run, _ = run_auto(tmp_path, pdf_bytes, entry, OmitNumber, lambda: VerificationClient("unresolved"))
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1]/"app.py"))
    app.session_state["pdf_content_catalog"] = {"models": [entry]}
    app.session_state["pdf_content_run"] = run
    app.run(timeout=30)
    assert not app.exception, [e.message for e in app.exception]
    labels = {w.label for kind in [app.button, app.checkbox, app.selectbox] for w in kind}
    assert not labels.intersection({"Save page selection", "Accept this page after checking the source", "Save source-region decision", "Verify this page against source"})
    assert len(app.get("download_button")) == 6
    assert not any("needs source review" in e.value or "cannot be published" in e.value for e in app.warning)
    assert any("Page delivered automatically" in e.value for e in app.success)


def test_best_effort_prompt_is_versioned_and_does_not_replace_quality_rules():
    prompt = verification_instructions("Transcribe source", "text_and_chart_tables", 5,
        acceptance_policy="text_completeness_v1", delivery_policy=delivery.AUTOMATIC)
    assert "Human review is disabled" in prompt and "do not summarize or invent missing text" in prompt
    assert verification_prompt_version(delivery_policy=delivery.AUTOMATIC) == "source-page-verification-v10"


def test_unknown_delivery_policy_is_rejected_before_api_calls(tmp_path, pdf_bytes, entry):
    with pytest.raises(ValueError, match="Unsupported delivery policy"):
        run_two_pass(pdf_bytes=pdf_bytes, filename="fixture.pdf", entry=entry,
            delivery_policy="invent_missing_text", output_root=tmp_path,
            client_factory=lambda *_: pytest.fail("Must not send a request"))


def test_saved_delivery_copy_preserves_originals_and_candidate_text(tmp_path, pdf_bytes, entry):
    run, _ = run_auto(tmp_path/"runs", pdf_bytes, entry, OmitNumber, lambda: VerificationClient("unresolved"))
    before = json.loads((Path(run["directory"])/"workflow.json").read_text())
    receipt = delivery.create_copy(run["directory"], tmp_path/"delivery")
    assert receipt["new_api_calls"] == 0 and receipt["original_files_unchanged"] > 0
    assert json.loads((Path(run["directory"])/"workflow.json").read_text()) == before
    loaded = load_workflow(tmp_path/"delivery")
    assert loaded["workflow"]["candidates"] == before["candidates"]
    assert loaded["workflow"]["verifications"] == before["verifications"]
    assert loaded["workflow"]["delivery"]["pending_human_review_pages"] == []
