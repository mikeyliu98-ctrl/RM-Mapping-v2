"""Close cosmetic blockers while preserving text, data and source safeguards."""

from copy import deepcopy

import pytest

from pdf_content_benchmark.acceptance import PROTECTED_PICTURE_NOTE, text_acceptance
from pdf_content_benchmark.chart_link_repair import VERSION, WARNING, repair_page, replay_candidate
from pdf_content_benchmark.storage import digest
from pdf_content_benchmark.visual_output_policy import apply_visual_content_policy
from .conftest import block, document, page
from .test_visual_output_policy import chart_table


def protected_case():
    value = page(status="partial", uncertainty_notes=[PROTECTED_PICTURE_NOTE,
        "The portrait badge is indistinct; the raw picture-scope assessments are unavailable."])
    audit = {"native_text_agreement": {"expected_word_occurrences": 20, "missing_word_occurrences": 0},
        "chart_contract_issues": [], "flags": ["picture_scope_protected_source",
            "model_or_pipeline_unresolved", "substantive_extraction_uncertainty"]}
    return value, audit


def test_source_verified_retained_text_allows_portrait_warning_without_erasing_it():
    value, audit = protected_case()
    before = deepcopy(value)
    result = text_acceptance(value, audit, source_verified=True)
    assert result["ready"] and "picture_scope_protected_source" in result["warnings"]
    assert value == before and value["status"] == "partial"
    assert not text_acceptance(value, audit, source_verified=False)["ready"]


@pytest.mark.parametrize("failure", ["missing_word", "no_native_coverage", "chart_value_loss", "body_text_uncertain"])
def test_geometry_warning_cannot_hide_content_loss(failure):
    value, audit = protected_case()
    if failure == "missing_word":
        audit["native_text_agreement"]["missing_word_occurrences"] = 1
    elif failure == "no_native_coverage":
        audit["native_text_agreement"]["expected_word_occurrences"] = 0
    elif failure == "chart_value_loss":
        audit["flags"].append("chart_printed_metric_unresolved")
    else:
        value["uncertainty_notes"].append("A body text paragraph is missing near the picture.")
    assert not text_acceptance(value, audit, source_verified=True)["ready"]


@pytest.mark.parametrize("kind", ["diagram", "image"])
@pytest.mark.parametrize("marker", ["Chart labels:", "Chart title:"])
def test_formatter_preserves_valid_chart_annotation_on_visual_blocks(kind, marker):
    diagram = block("Original printed diagram wording", block_id="D1", block_type=kind,
        visual_extraction_notes=marker + " T1")
    table = chart_table();table["reading_order"] = 1
    actual, policy = apply_visual_content_policy(page(blocks=[diagram, table]),
        policy="text_and_chart_tables", content_rules_version=1)
    assert actual["blocks"][0]["visual_extraction_notes"] == diagram["visual_extraction_notes"]
    assert actual["blocks"][0]["text"] == diagram["text"]
    assert actual["status"] == "complete" and not policy["flags"]


def test_invalid_chart_link_still_blocks_after_formatter_fix():
    diagram = block("Printed wording", block_id="D1", block_type="diagram", visual_extraction_notes="Chart labels: missing")
    table = chart_table();table["reading_order"] = 1
    actual, policy = apply_visual_content_policy(page(blocks=[diagram, table]),
        policy="text_and_chart_tables", content_rules_version=1)
    assert actual["status"] == "partial"
    assert "chart_annotation_link_unresolved" in policy["flags"]
    assert not text_acceptance(actual, {"flags": policy["flags"]}, source_verified=True)["ready"]


def legacy_case():
    table = chart_table();table["reading_order"] = 1
    raw = page(blocks=[block("Original printed diagram wording", block_id="D1", block_type="diagram",
        visual_extraction_notes="Chart labels: T1"), table])
    parent = deepcopy(raw)
    for item in parent["blocks"]:
        item["block_id"] = "P00001-" + item["block_id"]
    parent["blocks"][0]["visual_extraction_notes"] = "Picture text: Source wording is retained in text; the source image is retained for inspection."
    parent["blocks"][0]["uncertainty_notes"] = [WARNING]
    parent["uncertainty_notes"] = [WARNING];parent["status"] = "partial"
    policy = {"flags": ["chart_annotation_link_unresolved"],
        "issues": [{"flag": "chart_annotation_link_unresolved", "block_id": "P00001-D1"}],
        "replaced_visual_notes": [{"block_id": "P00001-D1", "original_notes": "Chart labels: T1"}]}
    return parent, raw, policy


def test_local_repair_changes_only_link_warning_and_formatter_status():
    parent, raw, policy = legacy_case()
    before = deepcopy((parent, raw, policy))
    fixed, ledger, changes = repair_page(parent, raw, policy)
    assert changes[0]["linked_table_id"] == "P00001-T1"
    assert fixed["blocks"][0]["visual_extraction_notes"] == "Chart labels: P00001-T1"
    assert fixed["status"] == "complete" and not ledger["flags"]
    assert fixed["blocks"][1] == parent["blocks"][1]  # All table cells/values untouched.
    expected = deepcopy(parent)
    expected["blocks"][0]["visual_extraction_notes"] = fixed["blocks"][0]["visual_extraction_notes"]
    expected["blocks"][0]["uncertainty_notes"] = [];expected["uncertainty_notes"] = [];expected["status"] = "complete"
    assert fixed == expected and (parent, raw, policy) == before


@pytest.mark.parametrize("failure", ["wrong_raw_link", "wrong_page", "missing_target", "ambiguous_target"])
def test_local_repair_requires_unambiguous_original_source_metadata(failure):
    parent, raw, policy = legacy_case()
    if failure == "wrong_page":
        raw["pdf_page_number"] = 2
        with pytest.raises(ValueError, match="same actual PDF page"):
            repair_page(parent, raw, policy)
        return
    if failure == "wrong_raw_link":
        raw["blocks"][0]["visual_extraction_notes"] = "Chart labels: another"
    elif failure == "missing_target":
        parent["blocks"].pop()
    else:
        other = deepcopy(parent["blocks"][1]);other["block_id"] = "another-T1";parent["blocks"].append(other)
    fixed, _, changes = repair_page(parent, raw, policy)
    assert not changes and fixed == parent


def test_repair_keeps_unrelated_text_uncertainty():
    parent, raw, policy = legacy_case()
    parent["uncertainty_notes"].append("A body paragraph is unreadable.")
    fixed, _, _ = repair_page(parent, raw, policy)
    assert fixed["status"] == "partial"
    assert fixed["uncertainty_notes"] == ["A body paragraph is unreadable."]
    assert not text_acceptance(fixed, source_verified=True)["ready"]


def test_metadata_candidate_replays_from_parent_and_rejects_parent_mutation():
    parent, raw, policy = legacy_case()
    source = document([parent])
    run = {"workflow": {"candidates": {"V0001": source}, "verifications": [{
        "verification_id": "V0001", "decision": {"decision": "corrected", "corrected_page": raw}, "visual_policy": policy}]}}
    record = {"version": VERSION, "parent_candidate_id": "V0001", "parent_candidate_sha256": digest(source),
        "source_verification_id": "V0001", "pdf_page_number": 1}
    candidate, _, _ = replay_candidate(run, record)
    assert candidate["pages"][0]["status"] == "complete"
    run["workflow"]["candidates"]["V0001"]["pages"][0]["blocks"][0]["text"] = "Changed source text"
    with pytest.raises(ValueError, match="parent content changed"):
        replay_candidate(run, record)
