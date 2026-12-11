"""Source classification, reviewed decisions, and input-scope boundary checks."""

from copy import deepcopy
import json

from PIL import Image
import pytest

from pdf_content_benchmark.audit import audit_page
from pdf_content_benchmark.config import PreparationConfiguration
from pdf_content_benchmark.evidence import build_evidence_allowlist
from pdf_content_benchmark.pdf_processing import build_input
from pdf_content_benchmark.source_contract import derive_source_contract
from pdf_content_benchmark.source_resolutions import make_resolution, resolution_audit, validate_resolution
from pdf_content_benchmark.storage import digest
from .conftest import block, page
from .test_source_diagnostics import prepared, region
from .test_visual_coverage import box, observation_region
from pdf_content_benchmark.visual_coverage import occurrence_inventory


def source_fixture():
    rows = [{"region_id": "VR0001", "kind": "compact_vector_mark", "bbox": box(20, 30, 15, 20),
        "requires_source_review": True, "status": "unrecognized_image_fallback"},
        {"region_id": "VR0002", "kind": "compact_vector_mark", "bbox": box(80, 30, 15, 20),
        "requires_source_review": True, "status": "unrecognized_image_fallback"}]
    result = prepared([], content_rules_version=2, visual_content_policy="text_and_chart_tables",
        visual_coverage={"status": "prepared", "regions": rows, "occurrences": []},
        source_images=[{"ref": "pdf/images/page-00001.png", "kind": "page", "bbox": box(0, 0, 600, 800), "sha256": "a"*64}])
    result["source_regions"] = [{"region_id": r["region_id"], "kind": "visual_region", "bbox": r["bbox"], "text": ""} for r in rows]
    result["prepared_page_sha256"] = digest(result)
    return result


def decision(prep, state="non_text_artwork", **overrides):
    arguments = {"region_id": "VR0001", "state": state, "source_image_ref": "pdf/images/page-00001.png",
        "reviewer": "Fixture human reviewer", "reason": "Reviewed this measured source region", **overrides}
    return make_resolution(prep, **arguments)


def test_nontext_human_decision_is_bound_to_frozen_page_and_image_and_changes_no_content():
    prep = source_fixture()
    output = page("")
    before = deepcopy((prep, output))
    item = decision(prep)
    assert validate_resolution(prep, item)
    result = resolution_audit(output, prep, [item])
    assert result["resolved_region_ids"] == ["VR0001"] and result["flags"] == []
    assert result["decisions"][0]["applied"]
    assert (prep, output) == before and not result["fidelity_certified"]


@pytest.mark.parametrize("state", ["unresolved", "unreadable_text"])
def test_unreadable_and_unresolved_human_decisions_keep_source_review_open(state):
    prep = source_fixture()
    prep["source_region_resolutions"] = [decision(prep, state)]
    result = audit_page(page(""), prep)
    assert result["source_region_resolutions"]["resolved_region_ids"] == []
    assert "unresolved_compact_visual_region" in result["flags"]
    assert {r["region_id"] for r in result["visual_coverage"]["uncertain_regions"]} == {"VR0001", "VR0002"}


def test_review_of_one_region_does_not_clear_another_unreviewed_region():
    prep = source_fixture()
    prep["source_region_resolutions"] = [decision(prep)]
    result = audit_page(page(""), prep)
    assert result["source_region_resolutions"]["resolved_region_ids"] == ["VR0001"]
    assert [r["region_id"] for r in result["visual_coverage"]["uncertain_regions"]] == ["VR0002"]


@pytest.mark.parametrize("bad", [None, [], "malformed", 4, {"human_reviewed": False}])
def test_malformed_resolution_is_reported_without_aborting_audit(bad):
    result = resolution_audit(page(""), source_fixture(), [bad])
    assert result["resolved_region_ids"] == []
    assert result["flags"] == ["invalid_source_region_resolution"]


@pytest.mark.parametrize("bad", [None, "", 5, {}, "false", True])
def test_malformed_resolution_collection_is_rejected(bad):
    result = resolution_audit(page(""), source_fixture(), bad)
    assert result["resolved_region_ids"] == [] and result["flags"] == ["invalid_source_region_resolution"]


@pytest.mark.parametrize("field,value", [("human_reviewed", "false"), ("human_reviewed", 1),
    ("reviewer", None), ("reason", 5), ("text", []), ("state", "arbitrary"),
    ("prepared_page_sha256", "b"*64), ("source_image_sha256", "b"*64),
    ("source_bbox", box(21, 30, 15, 20)), ("pdf_page_number", 2)])
def test_forged_or_mismatched_resolution_fields_never_close_source(field, value):
    prep = source_fixture()
    item = decision(prep)
    item[field] = value
    result = resolution_audit(page(""), prep, [item])
    assert result["resolved_region_ids"] == [] and result["flags"] == ["invalid_source_region_resolution"]


@pytest.mark.parametrize("bad_hash", [None, "hash", "a"*63, "g"*64, 5, int("1"*64)])
def test_source_image_hash_must_be_sha256(bad_hash):
    prep = source_fixture()
    prep["source_images"][0]["sha256"] = bad_hash
    with pytest.raises(ValueError):
        decision(prep)


@pytest.mark.parametrize("bad_hash", [None, "hash", "a"*63, 5, int("1"*64)])
def test_prepared_page_hash_requires_a_sha256_string(bad_hash):
    prep = source_fixture()
    prep["prepared_page_sha256"] = bad_hash
    with pytest.raises(ValueError):
        decision(prep)


@pytest.mark.parametrize("bad_box", [None, {}, box(20, 30, 5, 5), box(20, 30, -5, 5),
    {"x0": 0, "y0": 0, "x1": float("nan"), "y1": 800},
    {"x0": 0, "y0": 0, "x1": "600", "y1": 800}])
def test_resolution_source_image_must_have_finite_bounds_covering_the_entire_region(bad_box):
    prep = source_fixture()
    prep["source_images"][0]["bbox"] = bad_box
    with pytest.raises(ValueError):
        decision(prep)


def test_contradictory_decisions_for_same_source_location_cannot_clear_it():
    prep = source_fixture()
    result = resolution_audit(page(""), prep, [decision(prep), decision(prep, "unreadable_text")])
    assert result["resolved_region_ids"] == [] and result["flags"] == ["invalid_source_region_resolution"]


def test_actual_pdf_page_mismatch_cannot_apply_reviewed_resolution():
    prep = source_fixture()
    result = resolution_audit(page("", number=2), prep, [decision(prep)])
    assert result["resolved_region_ids"] == [] and result["flags"] == ["invalid_source_region_resolution"]


def test_reviewed_numeric_text_is_not_matched_as_substring_of_a_different_number():
    prep = source_fixture()
    item = decision(prep, "extracted_text", text="1")
    output = page(blocks=[block("10", source_region_ids=["VR0001"])])
    result = resolution_audit(output, prep, [item])
    assert result["resolved_region_ids"] == [] and result["flags"] == ["resolved_visual_text_missing"]


def test_reviewed_text_requires_specific_source_region_not_generic_page_image():
    prep = source_fixture()
    item = decision(prep, "extracted_text", text="Printed label")
    output = page(blocks=[block("Printed label", source_image_ref="pdf/images/page-00001.png")])
    assert resolution_audit(output, prep, [item])["resolved_region_ids"] == []
    output["blocks"][0]["source_region_ids"] = ["VR0001"]
    assert resolution_audit(output, prep, [item])["resolved_region_ids"] == ["VR0001"]


def test_recorded_quote_glyph_requires_retained_glyph_and_cannot_contain_guessed_letters():
    prep = source_fixture()
    with pytest.raises(ValueError):
        decision(prep, "quote_glyph", text="a quotation")
    item = decision(prep, "quote_glyph", text="“")
    missing = page(blocks=[block("A quotation", source_region_ids=["VR0001"])])
    assert resolution_audit(missing, prep, [item])["resolved_region_ids"] == []
    missing["blocks"][0]["text"] = "“A quotation"
    assert resolution_audit(missing, prep, [item])["resolved_region_ids"] == ["VR0001"]


def test_reviewed_printed_value_retained_in_structured_table_cells_is_found():
    prep = source_fixture()
    item = decision(prep, "extracted_text", text="24%")
    table = {"row_count": 1, "column_count": 1, "uncertainty_notes": [], "cells": [
        {"row": 0, "column": 0, "row_span": 1, "column_span": 1, "is_header": False,
         "text": "24%", "bbox": None, "uncertainty_notes": []}]}
    output = page(blocks=[block("", block_type="table", table=table, source_region_ids=["VR0001"])])
    assert resolution_audit(output, prep, [item])["resolved_region_ids"] == ["VR0001"]


def test_reviewed_text_decision_cannot_hide_missing_other_detected_locations_in_same_tile():
    prep = source_fixture()
    image_region = observation_region("VR0001", 20, "Repeated label")
    image_region.update(kind="embedded_image_tile", bbox=box(10, 5, 200, 80), requires_source_review=True,
        status="observed")
    for attempt in image_region["attempts"]:
        attempt["observations"].append({"text": "Repeated label", "bbox": box(100)})
    prep["visual_coverage"] = {"status": "prepared", "regions": [image_region],
        "occurrences": occurrence_inventory([image_region], page_number=1, location_version=2)}
    prep["source_regions"][0]["bbox"] = image_region["bbox"]
    prep["prepared_page_sha256"] = digest({k:v for k,v in prep.items() if k != "prepared_page_sha256"})
    prep["source_region_resolutions"] = [decision(prep, "extracted_text", text="Repeated label")]
    output = page(blocks=[block("Repeated label", source_region_ids=["VR0001"])])
    result = audit_page(output, prep)
    assert "visual_text_location_disagreement" in result["flags"]
    assert result["visual_location_coverage"]["supported_source_location_count"] == 2


def metric_source(reliable=True):
    lines = [region("TITLE", "Box 2: Chicken productivity gains", 30, 30, width=220),
        region("M1", "200 - 300% increase in body weight.", 30, 70, width=220),
        region("M2", "100 - 160% increase in egg numbers.", 30, 110, width=220)]
    return prepared(lines, content_rules_version=2, visual_content_policy="text_and_chart_tables", native_reliable=reliable)


def test_source_metrics_preserve_page23_printed_ranges_and_do_not_calculate_point_values():
    source = metric_source()
    source["pdf_page_number"] = 23
    original = deepcopy(source)
    result = derive_source_contract(source, [box(20, 20, 250, 150)])
    assert source == original
    requirement = result["visual_requirements"][0]
    assert requirement["printed_metrics"] == [
        {"category": "increase in body weight.", "value": "200 - 300%", "unit": "%"},
        {"category": "increase in egg numbers.", "value": "100 - 160%", "unit": "%"}]
    assert requirement["source_region_ids"] == ["M1", "M2"]
    assert not any("250" == m["value"] for m in requirement["printed_metrics"])


def test_unreliable_or_unlabelled_chart_source_never_invents_numeric_requirements():
    assert derive_source_contract(metric_source(False), [box(20, 20, 250, 150)])["visual_requirements"] == []
    unlabelled = metric_source()
    unlabelled["source_regions"] = unlabelled["source_regions"][:1] + [region("UNKNOWN", "Values are not printed", 30, 80)]
    assert derive_source_contract(unlabelled, [box(20, 20, 250, 150)])["visual_requirements"] == []


def test_explicit_source_caption_is_narrowly_classified_but_box_title_and_unknown_prose_are_retained():
    lines = [region("CAPTION", "Photo: documented source credit", 30, 220),
        region("BODY", "A person speaks beside the image", 30, 235),
        region("BOX", "Box 3: Printed chart title", 30, 250),
        region("ABOVE", "Photo: above image is not a caption decision", 30, 50)]
    source = prepared(lines, content_rules_version=2, visual_content_policy="text_and_chart_tables")
    source["source_regions"].append({"region_id": "I1", "kind": "embedded_image", "bbox": box(30, 100, 200, 100)})
    result = derive_source_contract(source)
    roles = {r["region_id"]: r.get("role") for r in result["source_regions"]}
    assert roles["CAPTION"] == "picture_caption" and roles["BOX"] == "figure_title"
    assert roles["BODY"] == roles["ABOVE"] == "body"


def test_legacy_source_contract_is_unchanged():
    source = metric_source()
    source["content_rules_version"] = 1
    assert derive_source_contract(source, [box(20, 20, 250, 150)]) == source


@pytest.mark.parametrize("mode", ["page_images", "original_pdf"])
def test_image_modes_expose_visual_geometry_without_native_ocr_or_confirmed_metric_text(tmp_path, mode):
    source = source_fixture()
    image = tmp_path/"pdf/images/page-00001.png"
    image.parent.mkdir(parents=True)
    Image.new("RGB", (30, 40), "white").save(image)
    source["source_images"][0]["sha256"] = digest(image.read_bytes())
    source.update(total_pdf_pages=1, pdf_page_label_metadata=None, native_text="HIDDEN_NATIVE_WORDING",
        ocr_text="HIDDEN_OCR_WORDING", ocr_status="full", image_fallback_available=True, errors=[], table_hints=[],
        source_contract={"private_native_detail": "HIDDEN_CONTRACT_WORDING"},
        visual_requirements=[{"requirement_id": "Q1", "kind": "infographic_metrics", "bbox": box(),
            "source_region_ids": ["N1"], "printed_metrics": [{"value": "HIDDEN_METRIC_VALUE"}]}])
    source["source_regions"].append({"region_id": "N1", "kind": "native_line", "text": "HIDDEN_NATIVE_WORDING", "bbox": box()})
    source["visual_coverage"]["occurrences"] = [{"text": "HIDDEN_OCR_WORDING", "recognition_status": "consistent_ocr_observation", "covered_by_native": False}]
    (tmp_path/"source.pdf").write_bytes(b"%PDF-fixture")
    inputs, kinds = build_input(source, tmp_path, PreparationConfiguration(input_mode=mode))
    metadata = json.loads(inputs[0]["content"][0]["text"])
    assert not kinds["native_text"] and not kinds["ocr_text"]
    assert all(secret not in json.dumps(metadata) for secret in
        ("HIDDEN_NATIVE_WORDING", "HIDDEN_OCR_WORDING", "HIDDEN_CONTRACT_WORDING", "HIDDEN_METRIC_VALUE"))
    assert metadata["known_visual_regions"] and all("text" not in r for r in metadata["known_visual_regions"])


@pytest.mark.parametrize("native", [False, True])
def test_evidence_contract_does_not_advertise_unprovided_native_region_ids(native):
    source = source_fixture()
    source["source_regions"].append({"region_id": "N1", "kind": "native_line", "bbox": box(), "text": "Printed source words"})
    manifest = {"pdf_page_number": 1, "input_kinds": {"native_text": native, "page_images": True, "ocr_text": False,
        "original_pdf": False}, "transmitted_images": deepcopy(source["source_images"])}
    contract = build_evidence_allowlist(source, manifest)
    offered = set(contract["native_region_ids"]) | {r["raw_reference"] for r in contract["retained_reference_aliases"]}
    assert {"VR0001", "VR0002"}.issubset(offered)
    assert ("N1" in offered) == native
