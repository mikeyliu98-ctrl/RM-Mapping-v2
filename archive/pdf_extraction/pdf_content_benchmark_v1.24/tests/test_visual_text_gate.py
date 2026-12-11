"""Version-one selective OCR gate regression checks, without text-free claims."""

from types import SimpleNamespace

import pymupdf as fitz
import pytest

from pdf_content_benchmark import visual_coverage
from pdf_content_benchmark.config import PreparationConfiguration
from .test_visual_coverage import box, vector_fixture
from .conftest import page


def config(policy="text_and_chart_tables", **settings):
    values = PreparationConfiguration().snapshot()
    values.update(visual_content_policy=policy, content_rules_version=1)
    values.update(settings)
    return SimpleNamespace(**values)


def picture_fixture():
    pdf = fitz.open()
    pdf.new_page(width=300, height=400)
    prepared = {"pdf_page_number": 1, "source_images": [], "source_regions": [
        {"region_id": "I0001", "kind": "embedded_image", "bbox": box(20, 20, 100, 120)}]}
    return pdf, prepared


def prepare_picture(tmp_path, monkeypatch, recognize, **settings):
    monkeypatch.setattr(visual_coverage, "recognize_crop", recognize)
    pdf, prepared = picture_fixture()
    result = visual_coverage.prepare_visual_coverage(pdf[0], prepared, tmp_path, config(**settings),
        {"status": "ready", "tessdata": "offline", "files": {}})
    pdf.close()
    return result, prepared


def test_empty_probe_avoids_two_expensive_ocr_passes_and_retains_source(tmp_path, monkeypatch):
    calls = []
    result, prepared = prepare_picture(tmp_path, monkeypatch,
        lambda image, *args: calls.append(image.size) or [])
    region = result["regions"][0]
    assert len(calls) == 2 and region["attempts"] == []
    assert calls[0][0] < calls[1][0]
    assert len(region["text_presence_probes"]) == 2
    assert result["text_presence_probe_ocr_call_count"] == 2
    assert result["secondary_text_presence_probe_count"] == 1
    assert region["text_presence_probe"]["status"] == "no_text_evidence"
    assert region["text_presence"] == "not_detected"
    assert not region["text_presence_probe"]["confirmed_text_presence"]
    assert region["status"] == "unrecognized_image_fallback" and region["requires_source_review"]
    assert not region["high_resolution_ocr_performed"] and region["detection_only"]
    assert result["high_resolution_ocr_skipped_region_count"] == 1
    assert result["occurrences"] == []
    assert (tmp_path/region["ref"]).is_file()
    assert prepared["source_images"][0]["detection_only"]
    assert visual_coverage.audit_visual_coverage(page(""), {"visual_coverage": result})["flags"] == ["visual_ocr_inconclusive"]


def test_plausible_label_spends_full_resolution_ocr_but_probe_never_becomes_count_evidence(tmp_path, monkeypatch):
    calls = []
    def recognize(image, *args):
        calls.append(image.size)
        return [{"text": "Visible label 24", "bbox": box(30, 40)}]
    result, prepared = prepare_picture(tmp_path, monkeypatch, recognize)
    region = result["regions"][0]
    assert len(calls) == 3 and calls[0][0] < calls[1][0]
    assert region["text_presence_probe"]["status"] == "text_evidence"
    assert region["text_presence"] == "possible_text" and region["high_resolution_ocr_performed"]
    assert not region["detection_only"] and not prepared["source_images"][0]["detection_only"]
    assert len(region["attempts"]) == 2
    assert len(result["occurrences"]) == 1
    assert len(result["occurrences"][0]["observations"]) == 2
    assert not region["text_presence_probe"]["confirmed_text_presence"]


@pytest.mark.parametrize("text", ["1", "A", "I i l", "::: / |", "—"])
def test_isolated_or_noisy_probe_text_stays_uncertain_and_is_never_transcription(tmp_path, monkeypatch, text):
    calls = []
    result, _ = prepare_picture(tmp_path, monkeypatch, lambda image, *args:
        calls.append(True) or [{"text": text, "bbox": box(30, 40)}])
    region = result["regions"][0]
    assert len(calls) == 2
    assert region["text_presence"] == "uncertain"
    assert region["text_presence_probe"]["status"] == "uncertain"
    assert region["requires_source_review"] and region["detection_only"]
    assert region["attempts"] == [] and result["occurrences"] == []


def test_chart_multidigit_tick_is_text_evidence_without_estimating_values(tmp_path, monkeypatch):
    result, _ = prepare_picture(tmp_path, monkeypatch, lambda *args: [{"text": "25", "bbox": box(30, 40)}])
    assert result["regions"][0]["text_presence"] == "possible_text"
    assert result["regions"][0]["high_resolution_ocr_performed"]
    assert all(o["text"] == "25" for o in result["occurrences"])


def test_observation_outside_measured_crop_cannot_open_gate(tmp_path, monkeypatch):
    calls = []
    result, _ = prepare_picture(tmp_path, monkeypatch, lambda image, *args:
        calls.append(True) or [{"text": "False located label", "bbox": box(200, 200)}])
    assert len(calls) == 2
    assert result["regions"][0]["text_presence"] == "uncertain"
    assert result["occurrences"] == []


def test_native_text_overlay_does_not_trigger_extra_picture_ocr(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(visual_coverage, "recognize_crop", lambda image, *args:
        calls.append(True) or [{"text": "Already supplied native paragraph", "bbox": box(30, 40)}])
    pdf, prepared = picture_fixture()
    prepared["source_regions"].append({"kind": "native_line", "bbox": box(29, 39, 34, 14),
        "text": "Already supplied native paragraph"})
    result = visual_coverage.prepare_visual_coverage(pdf[0], prepared, tmp_path, config(),
        {"status": "ready", "tessdata": "offline", "files": {}})
    region = result["regions"][0]
    assert len(calls) == 1 and not region["high_resolution_ocr_performed"]
    assert region["text_presence_probe"]["native_covered_observation_count"] == 1
    assert region["text_presence_probe"]["status"] == "no_text_evidence"
    assert region["text_presence_probe"]["observations"][0]["text"] == "Already supplied native paragraph"
    assert region["attempts"] == [] and result["occurrences"] == []
    pdf.close()


def test_secondary_probe_can_recover_small_text_before_full_ocr(tmp_path, monkeypatch):
    calls = []
    def recognize(image, *args):
        calls.append(image.size)
        return [] if len(calls) == 1 else [{"text": "Small printed label", "bbox": box(30, 40)}]
    result, _ = prepare_picture(tmp_path, monkeypatch, recognize)
    region = result["regions"][0]
    assert len(calls) == 4 and calls[0][0] < calls[1][0] < calls[2][0]
    assert [p["status"] for p in region["text_presence_probes"]] == ["no_text_evidence", "text_evidence"]
    assert region["text_presence_probe"]["attempt_id"] == "secondary_text_presence"
    assert region["high_resolution_ocr_performed"] and not region["detection_only"]
    assert result["secondary_text_presence_probe_count"] == 1
    assert len(result["occurrences"]) == 1 and len(result["occurrences"][0]["observations"]) == 2


def test_same_pixel_budget_does_not_repeat_identical_probe_pixels(tmp_path, monkeypatch):
    calls = []
    result, _ = prepare_picture(tmp_path, monkeypatch, lambda image, *args:
        calls.append(image.size) or [], visual_ocr_dpi=120)
    assert len(calls) == 1 and result["secondary_text_presence_probe_count"] == 0
    assert result["regions"][0]["requires_source_review"]


def test_probe_failure_is_recorded_with_source_fallback_and_no_full_ocr(tmp_path, monkeypatch):
    calls = []
    def recognize(*args):
        calls.append(True)
        raise RuntimeError("bounded recognition failed")
    result, _ = prepare_picture(tmp_path, monkeypatch, recognize)
    region = result["regions"][0]
    assert len(calls) == 1 and region["attempts"] == []
    assert region["status"] == "failed_image_fallback" and region["requires_source_review"]
    assert region["text_presence_probe"]["error"] == "bounded recognition failed"
    assert region["text_presence"] == "unknown" and (tmp_path/region["ref"]).is_file()


def test_unavailable_ocr_keeps_low_resolution_source_without_calling_engine(tmp_path, monkeypatch):
    monkeypatch.setattr(visual_coverage, "recognize_crop", lambda *args: pytest.fail("OCR must be unavailable"))
    pdf, prepared = picture_fixture()
    result = visual_coverage.prepare_visual_coverage(pdf[0], prepared, tmp_path, config(),
        {"status": "unavailable", "message": "Missing local language data", "files": {}})
    region = result["regions"][0]
    assert region["status"] == "ocr_unavailable_image_fallback"
    assert region["text_presence_probe"]["status"] == "unavailable"
    assert region["requires_source_review"] and region["detection_only"]
    assert (tmp_path/region["ref"]).is_file() and result["occurrences"] == []
    pdf.close()


def test_all_content_legacy_policy_keeps_original_two_pass_image_ocr(tmp_path, monkeypatch):
    calls = []
    result, _ = prepare_picture(tmp_path, monkeypatch, lambda image, *args:
        calls.append(image.size) or [], policy="all_content")
    region = result["regions"][0]
    assert len(calls) == 2 and len(region["attempts"]) == 2
    assert region["text_presence_probe"] is None
    assert region["high_resolution_ocr_performed"] and not region["detection_only"]
    assert result["text_presence_probe_count"] == 0


def test_compact_vector_numerals_bypass_picture_gate(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(visual_coverage, "recognize_crop", lambda image, *args:
        calls.append(image.size) or [])
    pdf = vector_fixture()
    prepared = {"pdf_page_number": 1, "source_regions": [], "source_images": []}
    result = visual_coverage.prepare_visual_coverage(pdf[0], prepared, tmp_path, config(),
        {"status": "ready", "tessdata": "offline", "files": {}})
    region = result["regions"][0]
    assert region["kind"] == "compact_vector_mark" and len(calls) == 2
    assert region["text_presence_probe"] is None and region["high_resolution_ocr_performed"]
    assert region["requires_source_review"] and not region["detection_only"]
    pdf.close()


def test_probe_respects_its_pixel_budget_and_more_restrictive_user_budget(tmp_path, monkeypatch):
    calls = []
    result, _ = prepare_picture(tmp_path, monkeypatch, lambda image, *args:
        calls.append(image.width*image.height) or [], max_visual_pixels=5000)
    assert calls == [result["regions"][0]["pixel_size"][0]*result["regions"][0]["pixel_size"][1]]
    assert calls[0] <= 5000
    assert result["configuration"]["text_presence_probe_dpi"] == 120
    assert result["configuration"]["max_text_presence_probe_pixels"] == 300000
