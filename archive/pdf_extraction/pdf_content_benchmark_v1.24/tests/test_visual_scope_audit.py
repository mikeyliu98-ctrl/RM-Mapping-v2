"""Scoped visual outputs retain source checks without treating photos as omissions."""

from copy import deepcopy

import pytest

from pdf_content_benchmark.audit import audit_document, audit_page
from .conftest import block, document, page
from .test_source_diagnostics import prepared, region


def selective(regions=(), **overrides):
    return prepared(list(regions), visual_content_policy="text_and_chart_tables", **overrides)


def exclusion(text="Body text cannot be silently excluded.", reason="model_classified_picture_caption", ids=(), **kw):
    return {"policy": "text_and_chart_tables", "flags": [], "issues": [], "excluded_blocks": [{
        "block_id": "X1", "reason": reason,
        "original_block": block(text, block_id="X1", block_type="caption", source_region_ids=list(ids), **kw)}]}


def test_selective_plain_photo_does_not_require_placeholder_or_caption():
    source = selective([region("N1", "Readable body text remains.", 20, 80)], image_count=1)
    check = audit_page(page("Readable body text remains."), source)
    assert check["flags"] == []
    assert check["visual_content_scope"]["pictures_without_text_in_scope"] is False
    assert check["visual_content_scope"]["picture_captions_in_scope"] is False
    assert check["visual_content_scope"]["exclusion_count_is_completeness"] is False
    assert check["visual_coverage"]["fidelity_certified"] is False


def test_missing_snapshot_policy_retains_legacy_visual_placeholder_review():
    source = prepared([region("N1", "Readable body text remains.", 20, 80)], image_count=1)
    check = audit_page(page("Readable body text remains."), source,
        {"policy": "text_and_chart_tables", "flags": ["chart_table_conversion_unresolved"]})
    assert check["flags"] == ["visual_content_requires_review"]
    assert check["visual_content_scope"]["policy"] == "all_content"


def test_source_classified_caption_is_outside_native_and_order_expectations():
    caption = region("C1", "A picture caption repeated phrase.", 20, 160)
    caption["role"] = "picture_caption"
    body = region("N1", "A picture caption repeated phrase.", 20, 200)
    source = selective([caption, body])
    ledger = exclusion(caption["text"], reason="source_classified_picture_caption", ids=["C1"])
    original = deepcopy((source, ledger))
    check = audit_page(page(body["text"]), source, ledger)
    assert check["native_text_agreement"]["missing_word_occurrences"] == 0
    assert check["native_text_agreement"]["expected_word_occurrences"] == 5
    assert check["native_comparison"]["scope_excluded_native_word_occurrences"] == 5
    assert check["visual_content_scope"]["intentional_exclusions"][0]["source_corroborated_caption_exclusion"]
    assert check["flags"] == []
    assert (source, ledger) == original
    # Identical body wording is still expected once; an intentional caption
    # exclusion cannot excuse omitting both spatial occurrences.
    missing = audit_page(page(""), source, ledger)
    assert missing["native_text_agreement"]["missing_word_occurrences"] == 5


def test_source_caption_scope_is_available_even_if_model_obeys_without_emitting_caption():
    caption = region("C1", "Source classified picture caption.", 20, 160)
    caption["role"] = "photo_caption"
    source = selective([caption, region("N1", "Actual body wording.", 20, 200)])
    check = audit_page(page("Actual body wording."), source)
    assert check["flags"] == []
    assert check["visual_content_scope"]["source_classified_picture_caption_region_ids"] == ["C1"]


@pytest.mark.parametrize("ids", [[], ["UNKNOWN"], ["N1"]])
def test_model_caption_label_never_suppresses_native_prose_omission(ids):
    text = "Body text cannot be silently excluded."
    source = selective([region("N1", text, 20, 80)])
    check = audit_page(page(""), source, exclusion(text, ids=ids))
    assert "native_text_disagreement" in check["flags"]
    assert "caption_scope_requires_review" in check["flags"]
    assert check["native_text_agreement"]["missing_word_occurrences"] == 6
    assert check["review_priority"] == "high"
    assert check["visual_content_scope"]["unverified_caption_exclusions"]


def test_mixed_caption_body_sources_require_classification_review():
    caption = region("C1", "Picture caption wording.", 20, 150)
    caption["role"] = "picture_caption"
    source = selective([caption, region("N1", "Body wording remains.", 20, 200)])
    ledger = exclusion("Picture caption wording. Body wording remains.",
        reason="source_classified_picture_caption", ids=["C1", "N1"])
    check = audit_page(page(""), source, ledger)
    assert "caption_scope_requires_review" in check["flags"]
    assert check["native_text_agreement"]["missing_word_occurrences"] == 3


def test_untyped_caption_exclusion_and_policy_issue_remain_explicit():
    ledger = exclusion("Allowed table caption may be here.", reason="unresolved_caption_classification")
    ledger["flags"] = ["caption_classification_requires_review"]
    ledger["issues"] = [{"block_id": "X1", "flag": ledger["flags"][0], "message": "Classify using the source."}]
    check = audit_page(page(""), selective(), ledger)
    assert set(check["flags"]) == {"caption_classification_requires_review", "caption_scope_requires_review"}
    assert check["visual_content_scope"]["policy_diagnostic_issues"] == ledger["issues"]


@pytest.mark.parametrize("flag", ["chart_table_conversion_unresolved", "chart_table_headers_invalid",
    "chart_table_cells_incomplete", "chart_value_unavailable", "chart_source_reference_unavailable"])
def test_chart_structure_or_exact_value_failures_are_substantive_review(flag):
    check = audit_page(page("Chart labels were extracted."), selective(),
        {"policy": "text_and_chart_tables", "excluded_blocks": [], "flags": [flag], "issues": []})
    assert check["flags"] == [flag]
    assert check["requires_review"] and check["review_priority"] == "high"
    assert check["visual_content_scope"]["chart_representation"] == "structured_data_table"


def test_selective_policy_preserves_missing_visual_text_occurrences():
    box = {"x0": 10, "y0": 10, "x1": 60, "y1": 30}
    evidence = {"status": "prepared", "regions": [], "occurrences": [{
        "occurrence_id": "VO1", "text": "Visible image label", "bbox": box,
        "covered_by_native": False, "recognition_status": "consistent_ocr_observation"}]}
    check = audit_page(page(""), selective(image_count=1, visual_coverage=evidence))
    assert check["flags"] == ["visual_text_occurrence_disagreement"]
    assert check["review_priority"] == "high"


@pytest.mark.parametrize("status", ["failed_image_fallback", "ocr_unavailable_image_fallback",
    "unrecognized_image_fallback", "not_attempted_region_limit"])
def test_inconclusive_or_failed_picture_detection_is_preserved_as_advisory(status):
    evidence = {"status": "prepared", "regions": [{"region_id": "VR1", "kind": "embedded_image_tile",
        "requires_source_review": True, "status": status, "text_presence": "unknown",
        "detection_only": True}], "occurrences": []}
    check = audit_page(page(""), selective(image_count=1, visual_coverage=evidence))
    assert check["flags"] == ["visual_ocr_inconclusive"]
    assert check["visual_coverage"]["uncertain_regions"][0]["status"] == status
    assert check["visual_coverage"]["uncertain_regions"][0]["text_presence"] == "unknown"


def test_compact_numeral_and_unknown_extraction_notes_still_block_acceptance():
    evidence = {"status": "prepared", "regions": [{"region_id": "VR1", "kind": "compact_vector_mark",
        "requires_source_review": True, "status": "unrecognized_image_fallback"}], "occurrences": []}
    check = audit_page(page("Day", uncertainty_notes=["Decorative numeral is unreadable."]),
        selective(visual_coverage=evidence))
    assert {"unresolved_compact_visual_region", "substantive_extraction_uncertainty"} <= set(check["flags"])
    assert check["review_priority"] == "high"


def test_visual_preparation_failure_without_regions_is_not_silent_success():
    check = audit_page(page(""), selective(visual_coverage={"status": "failed", "regions": [],
        "errors": [{"stage": "visual_region_planning", "message": "Failed to read source drawings."}]}))
    assert check["flags"] == ["visual_ocr_inconclusive"]
    assert check["visual_coverage"]["preparation_status"] == "failed"


def test_mismatched_scope_ledger_cannot_be_silently_used():
    check = audit_page(page(""), selective(), {"policy": "all_content"})
    assert check["flags"] == ["visual_scope_configuration_disagreement"]


def test_document_passes_string_and_integer_page_ledgers_and_prepared_fallback():
    ledger = {"policy": "text_and_chart_tables", "flags": ["chart_table_conversion_unresolved"]}
    p1, p2 = page("", number=1), page("", number=2)
    prep1, prep2 = selective(), selective()
    prep2["pdf_page_number"] = 2
    for identifier in (1, "1"):
        check = audit_document(document([p1, p2]), [prep1, prep2], {identifier: ledger})
        assert check["review_required_pages"] == [1]
        assert check["exclusion_count_is_completeness"] is False
    prep2["visual_policy_diagnostics"] = ledger
    check = audit_document(document([p1, p2]), [prep1, prep2])
    assert check["review_required_pages"] == [2]
