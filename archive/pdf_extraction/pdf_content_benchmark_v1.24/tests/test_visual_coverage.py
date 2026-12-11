"""Offline checks for spatial occurrence counts and honest visual input provenance."""

import json

import pymupdf as fitz

from pdf_content_benchmark.config import PreparationConfiguration
from pdf_content_benchmark.pdf_processing import build_input, prepare_pdf
from pdf_content_benchmark.visual_coverage import (
    audit_visual_coverage, occurrence_inventory, plan_visual_regions, prepare_visual_coverage,
)
from .conftest import block, page


def box(x=10, y=10, width=30, height=10):
    return {"x0": x, "y0": y, "x1": x+width, "y1": y+height}


def observation_region(identifier, x, text="Repeated source label", ref=None):
    return {"region_id": identifier, "kind": "embedded_image_tile", "ref": ref or identifier+".png",
        "bbox": box(x), "attempts": [
            {"attempt_id": variant, "observations": [{"text": text, "bbox": box(x)}]}
            for variant in ("source", "grayscale_autocontrast")]}


def test_overlap_deduplicates_views_but_keeps_separate_label_locations():
    regions = [observation_region("VR0001", 10), observation_region("VR0002", 11),
        observation_region("VR0003", 80), observation_region("VR0004", 150)]
    inventory = occurrence_inventory(regions)
    assert len(inventory) == 3
    assert len(inventory[0]["observations"]) == 4
    assert all(o["recognition_status"] == "consistent_ocr_observation" for o in inventory)
    assert inventory[0]["source_image_refs"] == ["VR0001.png", "VR0002.png"]


def test_count_audit_ignores_block_splitting_and_never_inserts_missing_words():
    inventory = occurrence_inventory([observation_region(f"VR{i:04d}", 80*i) for i in range(1, 5)])
    prepared = {"native_text": "", "native_reliable": True,
        "visual_coverage": {"status": "prepared", "occurrences": inventory, "regions": []}}
    output = page("Repeated source label")
    before = json.dumps(output)
    check = audit_visual_coverage(output, prepared)
    assert check["missing_occurrences"][0]["missing_occurrences"] == 3
    assert json.dumps(output) == before
    output["blocks"] = [block("Repeated", order=0), block("source label", block_id="B2", order=1)]
    assert audit_visual_coverage(output, prepared)["comparisons"] == check["comparisons"]
    output["blocks"] = [block("Repeated source label\n"*4)]
    assert audit_visual_coverage(output, prepared)["missing_occurrences"] == []
    assert check["fidelity_certified"] is False


def test_single_ocr_reading_is_uncertainty_not_a_count_expectation():
    region = observation_region("VR0001", 10)
    region["attempts"] = region["attempts"][:1]
    inventory = occurrence_inventory([region])
    check = audit_visual_coverage(page(""), {"visual_coverage": {"occurrences": inventory, "regions": []}})
    assert inventory[0]["recognition_status"] == "single_ocr_observation"
    assert check["missing_occurrences"] == []


def test_native_overlap_does_not_double_count_a_partially_recognized_line():
    region = observation_region("VR0001", 10, "Native source")
    inventory = occurrence_inventory([region], [{"kind": "native_line", "bbox": box(9, 9, 70, 13),
        "text": "Native source wording"}])
    assert inventory[0]["covered_by_native"]
    check = audit_visual_coverage(page("Native source wording"), {"native_text": "Native source wording",
        "native_reliable": True, "visual_coverage": {"occurrences": inventory, "regions": []}})
    assert check["comparisons"] == []


def vector_fixture():
    pdf = fitz.open()
    p = pdf.new_page(width=300, height=400)
    p.draw_rect(fitz.Rect(5, 5, 290, 390), fill=(.8, .8, .8))
    p.draw_line((10, 200), (290, 200))
    shape = p.new_shape()
    shape.draw_bezier((70, 70), (80, 60), (90, 75), (95, 90))
    shape.draw_line((95, 90), (70, 90))
    shape.finish(fill=(.5, .2, .1), closePath=True)
    shape.commit()
    return pdf


def test_planner_flags_compact_filled_mark_without_guessing_its_text(tmp_path, monkeypatch):
    from pdf_content_benchmark import visual_coverage
    pdf = vector_fixture()
    prepared = {"pdf_page_number": 1, "source_regions": [], "source_images": []}
    regions = plan_visual_regions(pdf[0], prepared, 1)
    assert len(regions) == 1 and regions[0]["kind"] == "compact_vector_mark"
    monkeypatch.setattr(visual_coverage, "recognize_crop", lambda *a, **kw: [])
    evidence = prepare_visual_coverage(pdf[0], prepared, tmp_path, PreparationConfiguration(max_visual_regions=1),
        {"status": "ready", "tessdata": "offline", "files": {}})
    region = evidence["regions"][0]
    assert region["status"] == "unrecognized_image_fallback" and region["requires_source_review"]
    assert evidence["occurrences"] == [] and evidence["duration_seconds"] >= 0
    assert (tmp_path/region["ref"]).exists()
    check = audit_visual_coverage(page(""), {"visual_coverage": evidence})
    assert check["flags"] == ["unresolved_compact_visual_region"]
    assert check["uncertain_regions"][0]["bbox"] == region["bbox"]
    assert "text" not in check["uncertain_regions"][0]
    pdf.close()


def test_native_overlapping_mark_and_table_rules_are_not_candidates():
    pdf = vector_fixture()
    assert not plan_visual_regions(pdf[0], {"source_regions": [{"kind": "native_line", "bbox": box(60, 55, 50, 45)}]}, 12)
    pdf.close()


def test_global_and_visual_ocr_off_do_not_render_or_recognize(tmp_path, monkeypatch):
    from pdf_content_benchmark import visual_coverage
    monkeypatch.setattr(visual_coverage, "plan_visual_regions", lambda *a: (_ for _ in ()).throw(AssertionError("disabled")))
    pdf = vector_fixture()
    for config in (PreparationConfiguration(ocr=False), PreparationConfiguration(visual_ocr=False),
                   PreparationConfiguration(max_visual_regions=0)):
        prepared = {"pdf_page_number": 1, "source_regions": [], "source_images": []}
        result = prepare_visual_coverage(pdf[0], prepared, tmp_path, config, {})
        assert result["status"] == "disabled" and result["regions"] == []
        assert prepared["source_images"] == []
    pdf.close()


def test_preparation_cap_and_transmitted_modes_are_explicit(tmp_path, monkeypatch):
    from pdf_content_benchmark import visual_coverage
    pdf = vector_fixture()
    source = tmp_path/"source.pdf"
    pdf.save(source)
    pdf.close()
    monkeypatch.setattr(visual_coverage, "recognize_crop", lambda image, *args: [
        {"text": "Observed label", "bbox": box(72, 76, 20)}])
    prepared, _ = prepare_pdf(source, tmp_path, PreparationConfiguration(max_visual_regions=1, max_visual_pixels=25000))
    p = prepared[0]
    assert len([i for i in p["source_images"] if i["kind"] == "visual_coverage_crop"]) == 1
    pixels = p["visual_coverage"]["regions"][0]["pixel_size"]
    assert pixels[0]*pixels[1] <= 25000
    original = source.read_bytes()
    for mode in ("hybrid", "page_images", "native_ocr", "original_pdf"):
        input_, kinds = build_input(p, tmp_path, PreparationConfiguration(input_mode=mode))
        metadata = json.loads(input_[0]["content"][0]["text"])
        evidence = metadata["visual_coverage"]
        assert evidence["ocr_observations_transmitted"] == (mode in {"hybrid", "native_ocr"})
        assert bool(evidence["occurrences"]) == (mode in {"hybrid", "native_ocr"})
        assert kinds["ocr_text"] == (mode in {"hybrid", "native_ocr"})
        assert evidence["regions"][0]["image_transmitted"] == (mode in {"hybrid", "page_images"})
    assert source.read_bytes() == original


def test_filled_polygon_in_native_whitespace_remains_a_distinct_visual_region():
    pdf = fitz.open()
    p = pdf.new_page(width=300, height=400)
    p.insert_text((50, 80), "A             B", fontsize=18)
    shape = p.new_shape()
    shape.draw_polyline([(85, 52), (100, 52), (100, 84), (91, 84), (91, 61), (85, 61)])
    shape.finish(fill=(.2, .4, .6), closePath=True)
    shape.commit()
    line = next(b["lines"][0] for b in p.get_text("dict")["blocks"] if b["type"] == 0)
    prepared = {"source_regions": [{"kind": "native_line", "text": "A             B", "bbox":
        dict(zip(("x0", "y0", "x1", "y1"), line["bbox"]))}]}
    regions = plan_visual_regions(p, prepared, 12)
    assert len(regions) == 1 and regions[0]["kind"] == "compact_vector_mark"
    assert regions[0]["source_bbox"] == box(85, 52, 15, 32)
    pdf.close()


def test_targeted_ocr_errors_keep_crop_and_explicit_uncertainty(tmp_path, monkeypatch):
    from pdf_content_benchmark import visual_coverage
    monkeypatch.setattr(visual_coverage, "recognize_crop", lambda *a:
        (_ for _ in ()).throw(RuntimeError("local recognition failed")))
    pdf = vector_fixture()
    prepared = {"pdf_page_number": 1, "source_regions": [], "source_images": []}
    result = prepare_visual_coverage(pdf[0], prepared, tmp_path, PreparationConfiguration(),
        {"status": "ready", "tessdata": "offline", "files": {}})
    region = result["regions"][0]
    assert region["status"] == "unrecognized_image_fallback"
    assert all(a["status"] == "failed" and a["error"] == "local recognition failed" for a in region["attempts"])
    assert region["requires_source_review"] and (tmp_path/region["ref"]).is_file()
    assert result["occurrences"] == []
    pdf.close()


def test_inconsistent_targeted_text_is_retained_locally_and_withheld_from_all_inputs(tmp_path, monkeypatch):
    from pdf_content_benchmark import visual_coverage
    calls = []
    def recognize(image, *args):
        calls.append(True)
        return [{"text": "Noisy source reading" if len(calls) % 2 else "Different noisy reading", "bbox": box(72, 76, 20)}]
    monkeypatch.setattr(visual_coverage, "recognize_crop", recognize)
    pdf = vector_fixture()
    source = tmp_path/"source.pdf"
    pdf.save(source)
    pdf.close()
    prepared, _ = prepare_pdf(source, tmp_path, PreparationConfiguration())
    p = prepared[0]
    p["ocr_text"] = None  # This test isolates targeted OCR provenance from ordinary OCR.
    assert len(p["visual_coverage"]["occurrences"]) == 2
    for mode in ("hybrid", "page_images", "native_ocr", "original_pdf"):
        input_, kinds = build_input(p, tmp_path, PreparationConfiguration(input_mode=mode))
        metadata = json.loads(input_[0]["content"][0]["text"])
        visual = metadata["visual_coverage"]
        assert visual["occurrences"] == [] and visual["withheld_observation_count"] == 2
        assert not kinds["ocr_text"] and not visual["ocr_observations_transmitted"]
        assert "Noisy source reading" not in metadata["visual_coverage"].__str__()


def test_unattempted_photo_regions_keep_source_geometry_and_are_advisory(tmp_path, monkeypatch):
    from pdf_content_benchmark import visual_coverage
    pdf = fitz.open()
    p = pdf.new_page(width=400, height=600)
    prepared = {"pdf_page_number": 1, "source_images": [], "source_regions": [
        {"region_id": "I0001", "kind": "embedded_image", "bbox": box(0, 0, 400, 500)}]}
    monkeypatch.setattr(visual_coverage, "recognize_crop", lambda *a: [])
    result = prepare_visual_coverage(p, prepared, tmp_path, PreparationConfiguration(max_visual_regions=1, content_rules_version=1),
        {"status": "ready", "tessdata": "offline", "files": {}})
    assert result["planned_region_count"] == 1 and result["unattempted_region_count"] == 8
    assert len(prepared["source_images"]) == 1
    assert all(r["bbox"] and r["requires_source_review"] for r in result["regions"])
    assert all(r["ref"] is None and r["attempts"] == [] for r in result["regions"][1:])
    check = audit_visual_coverage(page(""), {"visual_coverage": result})
    assert check["missing_occurrences"] == []
    assert check["flags"] == ["visual_ocr_inconclusive"]
    assert len(check["uncertain_regions"]) == 9
    pdf.close()


def test_successfully_ocr_read_whole_scan_reuses_existing_detail_views():
    pdf = fitz.open()
    p = pdf.new_page(width=300, height=400)
    prepared = {"ocr_status": "full", "ocr_text": "Scanned readable words 27 units", "source_regions": [
        {"kind": "embedded_image", "region_id": "I0001", "bbox": box(0, 0, 300, 400)}]}
    assert plan_visual_regions(p, prepared, 12) == []
    pdf.close()
