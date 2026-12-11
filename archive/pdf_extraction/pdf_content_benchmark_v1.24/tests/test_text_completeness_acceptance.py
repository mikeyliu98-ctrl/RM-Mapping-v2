"""Omission checks must survive relaxed visual-fidelity acceptance."""

from copy import deepcopy
import json

import pytest

from pdf_content_benchmark.acceptance import TEXT_COMPLETENESS, LEGACY_FIDELITY, policy_for, text_acceptance
from pdf_content_benchmark.config import ModelParameters, PreparationConfiguration
from pdf_content_benchmark.two_pass import (load_workflow, run_two_pass, save_workflow,
    verification_queue_decision, reassess_text_completeness)
from .conftest import FakeClient, page


@pytest.mark.parametrize("flag", ["unresolved_compact_visual_region", "machine_picture_scope_conflict",
    "picture_usefulness_unresolved", "visual_text_location_disagreement", "visual_text_occurrence_disagreement"])
def test_picture_and_cosmetic_flags_are_warnings(flag):
    assessment = text_acceptance(page(), {"flags": [flag]})
    assert assessment["ready"] and flag in assessment["warnings"]


@pytest.mark.parametrize("flag", ["native_text_disagreement", "chart_table_regression",
    "chart_printed_metric_unresolved", "invalid_machine_source_review", "new_unknown_guard"])
def test_missing_text_data_and_invalid_sources_still_block(flag):
    assert not text_acceptance(page(), {"flags": [flag]})["ready"]


def test_missing_native_words_block_even_without_flag():
    assert not text_acceptance(page(), {"native_text_agreement": {"missing_word_occurrences": 1}})["ready"]


def test_source_order_disagreement_needs_source_audit_first():
    audit = {"flags": ["column_order_disagreement"]}
    assert not text_acceptance(page(), audit)["ready"]
    assert text_acceptance(page(), audit, source_verified=True)["ready"]
    assert not text_acceptance(page(), audit, ["A paragraph is missing"], source_verified=True)["ready"]


def test_picture_scope_partial_is_deliverable_without_changing_status_or_notes():
    value = page(status="partial", uncertainty_notes=["Verification picture scope: raw picture assessments conflict."])
    before = deepcopy(value)
    audit = {"flags": ["picture_scope_consensus_unresolved", "model_or_pipeline_unresolved", "substantive_extraction_uncertainty"]}
    assert text_acceptance(value, audit)["ready"]
    assert value == before
    assert not text_acceptance(page(status="partial"))["ready"]
    value["uncertainty_notes"].append("A body text paragraph is missing near the picture scope region.")
    assert not text_acceptance(value, audit)["ready"]


def test_unreadable_scanned_page_and_table_text_remain_blocking():
    value = page("[unreadable]", status="complete")
    assert not text_acceptance(value)["ready"]
    value = page(uncertainty_notes=["Scanned document text cannot be read."])
    assert not text_acceptance(value)["ready"]
    value = page()
    value["blocks"][0]["table"] = {"cells": [{"text": "[unreadable]"}]}
    assert not text_acceptance(value)["ready"]


def test_cosmetic_queue_defers_but_text_and_order_differences_get_audit():
    row = {"agrees": False, "flags": ["unresolved_compact_visual_region"],
        "differences": ["content_structure"], "details": {"ordered_text_equal": True}}
    assert not verification_queue_decision(row, [page(), page()], acceptance_policy=TEXT_COMPLETENESS)["automatic_verification_required"]
    for difference in ("text_content", "table_structure_or_cells", "reading_order"):
        row["differences"] = [difference]
        assert verification_queue_decision(row, [page(), page()], acceptance_policy=TEXT_COMPLETENESS)["automatic_verification_required"]


def test_new_rules5_workflow_uses_text_policy_and_roundtrips(tmp_path, pdf_bytes, entry):
    run = run_two_pass(pdf_bytes=pdf_bytes, filename="fixture.pdf", entry=entry,
        parameters=ModelParameters(attempts=1), output_root=tmp_path, auto_verify=False,
        pdf_configuration=PreparationConfiguration(content_rules_version=5, ocr=False, send_detail_crops=False),
        client_factory=lambda *_: FakeClient())
    assert policy_for(run) == TEXT_COMPLETENESS
    assert run["workflow"]["status"] == "accepted"
    assert policy_for(load_workflow(run["directory"])) == TEXT_COMPLETENESS


def test_legacy_policy_preserved_and_explicit_reassessment_changes_no_content(tmp_path, pdf_bytes, entry):
    run = run_two_pass(pdf_bytes=pdf_bytes, filename="fixture.pdf", entry=entry,
        parameters=ModelParameters(attempts=1), output_root=tmp_path, auto_verify=False,
        pdf_configuration=PreparationConfiguration(ocr=False, send_detail_crops=False),
        client_factory=lambda *_: FakeClient())
    assert policy_for(run) == LEGACY_FIDELITY
    del run["workflow"]["configuration"]["acceptance_policy"]
    save_workflow(run)
    assert policy_for(load_workflow(run["directory"])) == LEGACY_FIDELITY
    before = deepcopy(run["workflow"]["candidates"])
    raw_before = (tmp_path / run["run_id"] / "run.json").read_bytes()
    reassess_text_completeness(run)
    assert run["workflow"]["candidates"] == before
    assert run["workflow"]["acceptance_policy_history"][-1]["new_api_calls"] == 0
    assert (tmp_path / run["run_id"] / "run.json").read_bytes() == raw_before


def test_invalid_policy_is_rejected_before_api_calls(tmp_path, pdf_bytes, entry):
    with pytest.raises(ValueError, match="acceptance policy"):
        run_two_pass(pdf_bytes=pdf_bytes, filename="fixture.pdf", entry=entry,
            acceptance_policy="skip_everything", output_root=tmp_path,
            client_factory=lambda *_: pytest.fail("Must not call API"))


def test_verifier_cannot_accept_omitted_numeric_value_under_text_policy(tmp_path, pdf_bytes, entry):
    from .test_two_pass import VerificationClient, VariantClient
    from .conftest import FakeResponse

    class DropsNumber(VerificationClient):
        def create(self, **payload):
            response = super().create(**payload)
            value = json.loads(response.output_text)
            value["corrected_page"]["blocks"][0]["text"] = value["corrected_page"]["blocks"][0]["text"].replace("11.5%", "")
            return FakeResponse(value, payload["model"])

    clients = []
    def factory(key, parameters):
        client = DropsNumber() if parameters.reasoning_effort == "medium" else (FakeClient() if not clients else VariantClient())
        clients.append(client)
        return client

    run = run_two_pass(pdf_bytes=pdf_bytes, filename="fixture.pdf", entry=entry,
        acceptance_policy=TEXT_COMPLETENESS,
        parameters=ModelParameters(reasoning_effort="low", attempts=1),
        verification_parameters=ModelParameters(reasoning_effort="medium", attempts=1),
        pdf_configuration=PreparationConfiguration(ocr=False, send_detail_crops=False),
        output_root=tmp_path, client_factory=factory)
    assert not run["workflow"]["selections"]["2"]["accepted"]
    audit = run["workflow"]["verifications"][0]["source_audit"]
    assert audit["native_text_agreement"]["missing_word_occurrences"] > 0
    assert not audit["text_acceptance"]["ready"]
