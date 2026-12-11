"""Rules-two source-location recovery and placement checks without API calls."""

from copy import deepcopy

import pymupdf as fitz
import pytest

from pdf_content_benchmark import visual_coverage as visual
from .conftest import block, page
from .test_visual_coverage import box, observation_region
from .test_visual_text_gate import config, picture_fixture


def inventory(regions):
    return visual.occurrence_inventory(regions, page_number=1, location_version=2)


def located_prepared(regions=None):
    regions = regions or [observation_region("VR0001", 20), observation_region("VR0002", 100)]
    occurrences = inventory(regions)
    return {"pdf_page_number": 1, "width_points": 300, "height_points": 400,
        "source_regions": [{"region_id": r["region_id"], "kind": "visual_region", "bbox": r["bbox"]} for r in regions],
        "source_images": [{"ref": "pdf/images/page-00001.png", "kind": "page", "bbox": box(0, 0, 300, 400)}],
        "visual_coverage": {"occurrences": occurrences, "regions": regions}}, occurrences


def extracted(text, **kwargs):
    return page(text, blocks=[block(text, extraction_method="vision", **kwargs)])


def test_two_text_instances_with_only_full_page_image_do_not_establish_two_locations():
    prepared, occurrences = located_prepared()
    output = extracted("Repeated source label\nRepeated source label", source_image_ref="pdf/images/page-00001.png")
    result = visual.occurrence_location_coverage(output, prepared)
    assert result["supported_source_location_count"] == 2
    assert result["grounded_source_location_count"] == 0 and len(result["missing_occurrences"]) == 2
    assert result["flags"] == ["visual_text_location_disagreement"]
    assert not result["fidelity_certified"] and not result["block_count_is_completeness"]


def test_identical_labels_at_distinct_locations_require_distinct_grounded_citations():
    prepared, occurrences = located_prepared()
    output = page(blocks=[block(o["text"], block_id=f"B{i}", order=i,
        source_region_ids=[o["location_id"]], extraction_method="vision") for i, o in enumerate(occurrences)])
    result = visual.occurrence_location_coverage(output, prepared)
    assert result["grounded_source_location_count"] == 2 and result["missing_occurrences"] == []
    assert result["flags"] == []
    assert {m["location_id"] for m in result["matches"]} == {o["location_id"] for o in occurrences}


def test_repeating_one_location_reference_cannot_cover_another_location():
    prepared, occurrences = located_prepared()
    output = extracted("Repeated source label\nRepeated source label", source_region_ids=[occurrences[0]["location_id"]])
    result = visual.occurrence_location_coverage(output, prepared)
    assert result["grounded_source_location_count"] == 1
    assert result["missing_occurrences"][0]["location_id"] == occurrences[1]["location_id"]
    assert result["unlocated_output_occurrences"][0]["uncredited_occurrence_count"] == 1


def test_one_merged_block_can_cover_two_individually_cited_locations():
    prepared, occurrences = located_prepared()
    output = extracted("Repeated source label\nRepeated source label", source_region_ids=[o["location_id"] for o in occurrences])
    result = visual.occurrence_location_coverage(output, prepared)
    assert result["grounded_source_location_count"] == 2 and result["flags"] == []


def test_split_label_with_identical_exact_location_anchor_matches_in_reading_order():
    prepared, occurrences = located_prepared([observation_region("VR0001", 20, "Organic Honey")])
    anchor = occurrences[0]["location_id"]
    output = page(blocks=[block("Organic", block_id="B1", order=0, source_region_ids=[anchor]),
        block("Honey", block_id="B2", order=1, source_region_ids=[anchor])])
    before = deepcopy(output)
    result = visual.occurrence_location_coverage(output, prepared)
    assert result["grounded_source_location_count"] == 1 and result["flags"] == []
    assert result["matches"][0]["block_ids"] == ["B1", "B2"]
    assert output == before
    output["blocks"][0]["reading_order"], output["blocks"][1]["reading_order"] = 1, 0
    assert visual.occurrence_location_coverage(output, prepared)["grounded_source_location_count"] == 0


def test_split_label_across_distinct_locations_cannot_be_assembled_into_one_source_label():
    regions = [observation_region("VR0001", 20, "Organic Honey"), observation_region("VR0002", 100, "Organic Honey")]
    prepared, occurrences = located_prepared(regions)
    output = page(blocks=[block("Organic", block_id="B1", order=0, source_region_ids=[occurrences[0]["location_id"]]),
        block("Honey", block_id="B2", order=1, source_region_ids=[occurrences[1]["location_id"]])])
    assert visual.occurrence_location_coverage(output, prepared)["grounded_source_location_count"] == 0


def test_split_label_cannot_be_assembled_through_shared_parent_crop_anchor():
    prepared, occurrences = located_prepared([observation_region("VR0001", 20, "Organic Honey")])
    output = page(blocks=[block("Organic", block_id="B1", order=0, source_region_ids=["VR0001"]),
        block("Honey", block_id="B2", order=1, source_region_ids=["VR0001"])])
    assert visual.occurrence_location_coverage(output, prepared)["grounded_source_location_count"] == 0


def test_one_text_instance_with_two_location_references_is_underconstrained():
    prepared, occurrences = located_prepared()
    output = extracted("Repeated source label", source_region_ids=[o["location_id"] for o in occurrences])
    result = visual.occurrence_location_coverage(output, prepared)
    assert result["grounded_source_location_count"] == 0
    assert len(result["missing_occurrences"]) == 2 and result["ambiguous_matches"]


def test_shared_crop_citation_does_not_locate_two_same_word_labels():
    region = observation_region("VR0001", 20)
    region["bbox"] = box(10, 5, 160, 40)
    for attempt in region["attempts"]:
        attempt["observations"].append({"text": "Repeated source label", "bbox": box(100)})
    prepared, occurrences = located_prepared([region])
    prepared["source_images"].append({"ref": "wide-crop.png", "kind": "visual_coverage_crop", "bbox": region["bbox"]})
    output = extracted("Repeated source label\nRepeated source label", source_region_ids=["VR0001"], source_image_ref="wide-crop.png")
    result = visual.occurrence_location_coverage(output, prepared)
    assert len(occurrences) == 2 and result["grounded_source_location_count"] == 0
    assert result["ambiguous_matches"] and len(result["missing_occurrences"]) == 2


def test_overlapping_views_do_not_inflate_occurrences_and_ids_ignore_input_order():
    regions = [observation_region("VR0001", 20), observation_region("VR0002", 21), observation_region("VR0003", 100)]
    first = inventory(regions)
    reversed_regions = deepcopy(list(reversed(regions)))
    for region in reversed_regions:
        region["attempts"].reverse()
    second = inventory(reversed_regions)
    assert len(first) == len(second) == 2
    assert {o["location_id"] for o in first} == {o["location_id"] for o in second}
    assert len(first[0]["observations"]) == 4
    assert set(first[0]["source_image_refs"]) == {"VR0001.png", "VR0002.png"}


def test_unambiguous_measured_bbox_can_locate_one_occurrence_but_guessed_bbox_cannot():
    prepared, occurrences = located_prepared()
    output = extracted("Repeated source label", bbox=occurrences[1]["bbox"])
    result = visual.occurrence_location_coverage(output, prepared)
    assert result["grounded_source_location_count"] == 1
    assert result["matches"][0]["location_id"] == occurrences[1]["location_id"]
    output["blocks"][0]["bbox"] = dict(occurrences[1]["bbox"], x0=100.5)
    assert visual.occurrence_location_coverage(output, prepared)["grounded_source_location_count"] == 0


def test_full_page_geometry_reference_does_not_establish_position():
    prepared, occurrences = located_prepared()
    prepared["source_regions"].append({"region_id": "I0001", "kind": "embedded_image", "bbox": box(0, 0, 300, 400)})
    output = extracted("Repeated source label", source_region_ids=["I0001"], bbox=box(0, 0, 300, 400))
    assert visual.occurrence_location_coverage(output, prepared)["grounded_source_location_count"] == 0


def test_wrong_actual_page_never_matches_source_location():
    prepared, occurrences = located_prepared()
    output = extracted("Repeated source label", source_region_ids=[occurrences[0]["location_id"]])
    output["pdf_page_number"] = 2
    assert visual.occurrence_location_coverage(output, prepared)["grounded_source_location_count"] == 0


def test_conflicting_words_from_same_physical_location_are_uncertainty_not_two_labels():
    regions = [observation_region("VR0001", 20, "First OCR reading"), observation_region("VR0002", 21, "Conflicting OCR reading")]
    prepared, occurrences = located_prepared(regions)
    assert len({o["location_id"] for o in occurrences}) == 1
    assert occurrences[0]["location_bbox"] == occurrences[1]["location_bbox"]
    result = visual.occurrence_location_coverage(extracted("First OCR reading"), prepared)
    assert result["supported_source_location_count"] == 0
    assert result["flags"] == ["visual_ocr_location_conflict"]
    assert len(result["conflicting_source_locations"]) == 1


def test_unknown_single_ocr_reading_does_not_create_hard_location_expectation():
    region = observation_region("VR0001", 20)
    region["attempts"] = region["attempts"][:1]
    prepared, _ = located_prepared([region])
    result = visual.occurrence_location_coverage(extracted(""), prepared)
    assert result["supported_source_location_count"] == 0 and result["flags"] == []
    assert not result["source_ocr_is_reference_truth"]


def run_recovery(tmp_path, monkeypatch, recognize, **settings):
    monkeypatch.setattr(visual, "recognize_crop", recognize)
    pdf, prepared = picture_fixture()
    result = visual.prepare_visual_coverage(pdf[0], prepared, tmp_path,
        config(content_rules_version=2, **settings), {"status": "ready", "tessdata": "offline", "files": {}})
    pdf.close()
    return result, prepared


def test_recovery_finds_two_distinct_labels_after_empty_presence_probes(tmp_path, monkeypatch):
    calls = []
    def recognize(image, rect, *args):
        calls.append(tuple(rect))
        if len(calls) <= 2:
            return []
        y = rect.y0+15
        return [{"text": "Printed batch 24", "bbox": box(rect.x0+10, y, 30, 8)}]
    result, prepared = run_recovery(tmp_path, monkeypatch, recognize)
    assert result["recovery"]["attempted_parent_count"] == 1
    assert result["recovery"]["view_count"] == 2 and result["recovery"]["ocr_call_count"] == 4
    assert len(result["occurrences"]) == 2
    assert len({o["location_id"] for o in result["occurrences"]}) == 2
    assert all(o["recognition_status"] == "consistent_ocr_observation" for o in result["occurrences"])
    assert all(o["source_image_refs"] and o["source_region_ids"] for o in result["occurrences"])
    assert all((tmp_path/i["ref"]).is_file() for i in prepared["source_images"])
    assert result["regions"][0]["recovery_requires_source_review"]


def test_recovery_ocr_failure_keeps_sources_and_explicit_failed_diagnostics(tmp_path, monkeypatch):
    def recognize(*args):
        raise RuntimeError("local OCR failed")
    result, prepared = run_recovery(tmp_path, monkeypatch, recognize)
    region = result["regions"][0]
    assert result["recovery"]["status"] == "failed"
    assert result["recovery"]["failed_ocr_call_count"] == 4
    assert region["recovery"]["status"] == "failed" and region["requires_source_review"]
    assert region["ref"] and len(prepared["source_images"]) == 3
    assert all(v["errors"] and v["sha256"] for v in region["recovery"]["views"])
    assert result["occurrences"] == []


def test_empty_recovery_is_exhausted_and_does_not_infer_missing_label_words(tmp_path, monkeypatch):
    result, _ = run_recovery(tmp_path, monkeypatch, lambda *args: [])
    assert result["regions"][0]["recovery"]["status"] == "exhausted"
    assert result["occurrences"] == [] and not result["fidelity_certified"]
    assert result["regions"][0]["requires_source_review"]


def test_recovery_budget_respects_planned_parents_and_configured_pixel_cap(tmp_path, monkeypatch):
    sizes = []
    monkeypatch.setattr(visual, "recognize_crop", lambda image, *args: sizes.append(image.width*image.height) or [])
    pdf = fitz.open()
    p = pdf.new_page(width=400, height=600)
    prepared = {"pdf_page_number": 1, "source_images": [], "source_regions": [
        {"region_id": "I0001", "kind": "embedded_image", "bbox": box(0, 0, 400, 500)}]}
    result = visual.prepare_visual_coverage(p, prepared, tmp_path,
        config(content_rules_version=2, max_visual_regions=4, max_visual_pixels=5000),
        {"status": "ready", "tessdata": "offline", "files": {}})
    assert result["planned_region_count"] == 4 and result["unattempted_region_count"] == 5
    assert result["recovery"]["attempted_parent_count"] == 3
    assert result["recovery"]["view_count"] == 6 and result["recovery"]["ocr_call_count"] == 12
    assert all(size <= 5000 for size in sizes)
    assert all(r["recovery"]["attempt_count"] == 0 for r in result["regions"] if not r["planned"])
    for region in result["regions"]:
        assert all(visual._rect(region["bbox"]).contains(visual._rect(v["bbox"])) for v in region["recovery"]["views"])
    pdf.close()


@pytest.mark.parametrize("settings", [{"ocr": False}, {"visual_ocr": False}, {"max_visual_regions": 0}])
def test_disabled_ocr_never_calls_recovery(tmp_path, monkeypatch, settings):
    result, prepared = run_recovery(tmp_path, monkeypatch, lambda *args: pytest.fail("disabled OCR"), **settings)
    assert result["recovery"]["status"] == "no_op" and prepared["source_images"] == []


def test_whole_page_scan_reuses_its_successful_ocr_without_recovery(tmp_path, monkeypatch):
    monkeypatch.setattr(visual, "recognize_crop", lambda *args: pytest.fail("scan OCR already exists"))
    pdf = fitz.open()
    p = pdf.new_page(width=300, height=400)
    prepared = {"pdf_page_number": 1, "source_images": [], "ocr_status": "full", "ocr_text": "Readable scanned source text",
        "source_regions": [{"region_id": "I0001", "kind": "embedded_image", "bbox": box(0, 0, 300, 400)}]}
    result = visual.prepare_visual_coverage(p, prepared, tmp_path, config(content_rules_version=2),
        {"status": "ready", "tessdata": "offline", "files": {}})
    assert result["regions"] == []
    assert result["recovery"]["no_op_reason"] == "no_uncovered_picture_candidates"
    pdf.close()
