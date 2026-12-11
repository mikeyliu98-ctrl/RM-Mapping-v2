"""Local replay never calls a provider or changes original experiment evidence."""

from copy import deepcopy
import json
from pathlib import Path

import pytest

from pdf_content_benchmark.config import PreparationConfiguration
from pdf_content_benchmark.runner import ground_page
from pdf_content_benchmark.schemas import PageExtraction
from pdf_content_benchmark.storage import atomic_json
from pdf_content_benchmark.two_pass import run_two_pass
from pdf_content_benchmark.validation.revalidate_live_outputs import file_hashes, revalidate
from .conftest import FakeClient, block, page
from .test_grounding import prepared


KINDS = {"original_pdf": False, "page_images": True, "native_text": True, "ocr_text": False}


def test_grounding_preserves_certain_continuation_without_false_partial():
    value = page(blocks=[block("Source fragment", uncertainty_notes=[
        "This paragraph continues in the next body-text block after the orange callout.",
        "Continuation of the preceding paragraph."] )])
    before = deepcopy(value)
    grounded = ground_page(PageExtraction.model_validate(value), prepared(), PreparationConfiguration(), KINDS)
    assert grounded["status"] == "complete"
    assert grounded["blocks"][0]["text"] == before["blocks"][0]["text"]
    assert grounded["blocks"][0]["uncertainty_notes"] == before["blocks"][0]["uncertainty_notes"]
    assert value == before


@pytest.mark.parametrize("note", [
    "Continuation of the preceding paragraph; final words are unreadable.",
    "The paragraph continues but the next line is missing.",
    "This paragraph might continue in the next column.",
])
def test_grounding_does_not_hide_substantive_or_unknown_uncertainty(note):
    grounded = ground_page(PageExtraction.model_validate(page(blocks=[block("Source fragment",
        uncertainty_notes=[note])])), prepared(), PreparationConfiguration(), KINDS)
    assert grounded["status"] == "partial"
    assert note in grounded["blocks"][0]["uncertainty_notes"]


def test_grounding_does_not_promote_preexisting_partial_status():
    grounded = ground_page(PageExtraction.model_validate(page(status="partial", blocks=[block("Source fragment",
        uncertainty_notes=["Continuation of the preceding paragraph."])])),
        prepared(), PreparationConfiguration(), KINDS)
    assert grounded["status"] == "partial"


@pytest.mark.parametrize("pilot_scope", [None, [2]])
@pytest.mark.parametrize("rules_version", [1, 2])
def test_full_saved_workflow_revalidation_preserves_original_and_makes_no_calls(tmp_path, pdf_bytes, entry, monkeypatch, pilot_scope, rules_version):
    source_root = tmp_path / "original"
    run = run_two_pass(pdf_bytes=pdf_bytes, filename="fixture.pdf", entry=entry,
        client_factory=lambda key, parameters: FakeClient(), auto_verify=False,
        pdf_configuration=PreparationConfiguration(ocr=False, visual_ocr=False, content_rules_version=rules_version), output_root=source_root)
    source = Path(run["directory"])
    if pilot_scope:
        atomic_json(source / "pilot-report.json", {"scope_pdf_pages": pilot_scope,
            "model_requests": {"total": 6}, "primary_seconds": 2.5, "verification_wall_seconds": 1.5,
            "reported_usage": run["workflow"]["reported_usage"], "cost": None})
    before = file_hashes(source)
    import openai

    def forbidden(*args, **kwargs):
        pytest.fail("Offline revalidation must not create an API client")

    monkeypatch.setattr(openai, "OpenAI", forbidden)
    report = revalidate(source, output_root=tmp_path / "replay")
    assert report["scope_pdf_pages"] == (pilot_scope or [1, 2, 3])
    if pilot_scope:
        assert report["original_live_model_requests"] == 6
        assert report["original_live_duration_seconds"] == 4
        assert [row["pdf_page_number"] for row in report["selected_page_decisions"]] == pilot_scope
    assert report["new_api_calls"] == 0
    assert report["every_actual_page_preserved_once"] and report["exact_selected_page_copying"]
    assert report["original_files_unchanged"] and report["copied_raw_evidence_unchanged"]
    assert before == file_hashes(source)
    assert report["human_reviewed"] is False and report["fidelity_certified"] is False
    reviewed_state = json.loads((Path(report["directory"]) / "workflow.json").read_text())
    expected = "source-page-verification-v5" if rules_version == 2 else "source-page-verification-v4"
    assert reviewed_state["local_revalidation"]["current_verification_prompt_version"] == expected
    assert reviewed_state["configuration"]["verification_prompt_version"] == expected


def test_local_revalidation_rejects_active_verifier_before_creating_copy(tmp_path):
    source = tmp_path / "active"
    atomic_json(source / "run.json", {"models": [], "document": {"total_pdf_pages": 1}})
    atomic_json(source / "workflow.json", {"verifications": [{"status": "running"}]})
    with pytest.raises(ValueError, match="finish"):
        revalidate(source, output_root=tmp_path / "replay")
    assert not (tmp_path / "replay").exists()


@pytest.mark.parametrize("settings", [
    {"visual_ocr_dpi": 20}, {"max_visual_regions": 25}, {"max_visual_pixels": 0},
])
def test_visual_preparation_limits_are_explicit(settings):
    with pytest.raises(ValueError, match="targeted visual OCR"):
        PreparationConfiguration(**settings)
