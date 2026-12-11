from pathlib import Path

import pymupdf as fitz
import pytest

from pdf_content_benchmark.config import PreparationConfiguration
from pdf_content_benchmark.pdf_processing import build_input, native_reliability, prepare_pdf, reading_order


def test_two_columns_respect_spanning_table_bands():
    pdf = fitz.open()
    page = pdf.new_page(width=600, height=800)
    for y, label in ((90,"A"),(120,"B"),(150,"C"),(350,"D"),(380,"E"),(410,"F")):
        page.insert_text((40,y), "Left "+label)
        page.insert_text((330,y), "Right "+label)
    page.insert_text((40,240), "Table left cell")
    page.insert_text((330,240), "Table right cell")
    text, columns = reading_order(page, table_boxes=[fitz.Rect(30,210,570,270)])
    assert columns
    order = ["Left A","Left B","Left C","Right A","Right B","Right C","Table left cell",
        "Table right cell","Left D","Left E","Left F","Right D","Right E","Right F"]
    assert sorted(order, key=text.index) == order
    pdf.close()


def test_metadata_labels_separate_and_source_geometry_retained(tmp_path, pdf_bytes):
    source = tmp_path / "source.pdf"
    source.write_bytes(pdf_bytes)
    pages, diagnostics = prepare_pdf(source, tmp_path, PreparationConfiguration())
    assert [p["pdf_page_number"] for p in pages] == [1,2,3]
    assert pages[0]["pdf_page_label_metadata"] == "Label iv"
    assert pages[0]["native_reliable"]
    assert all(r["bbox"] and r["region_id"] for r in pages[0]["source_regions"])
    assert all((tmp_path / image["ref"]).exists() for p in pages for image in p["source_images"])
    assert diagnostics["bbox_coordinate_system"].startswith("PDF points")


def scanned_pdf():
    native = fitz.open()
    native.new_page().insert_text((50,100), "Scanned readable words 27 units")
    png = native[0].get_pixmap().tobytes("png")
    pdf = fitz.open()
    p = pdf.new_page()
    p.insert_image(p.rect, stream=png)
    data = pdf.tobytes()
    native.close()
    pdf.close()
    return data


def test_selective_ocr_failure_keeps_images_and_diagnostics(tmp_path, monkeypatch):
    from pdf_content_benchmark import visual_coverage
    def fail(self, **kwargs):
        raise RuntimeError("Tesseract language pack unavailable")
    monkeypatch.setattr(fitz.Page, "get_textpage_ocr", fail)
    # Both ordinary OCR and the independently attempted targeted crops fail.
    monkeypatch.setattr(visual_coverage, "recognize_crop", lambda *a, **kw:
        (_ for _ in ()).throw(RuntimeError("Tesseract language pack unavailable")))
    source = tmp_path / "source.pdf"
    source.write_bytes(scanned_pdf())
    pages, _ = prepare_pdf(source, tmp_path, PreparationConfiguration())
    p = pages[0]
    assert p["ocr_required"] and p["ocr_status"] == "failed_image_fallback"
    assert p["image_fallback_available"] and len(p["source_images"]) >= 2
    assert any(e["stage"] == "ocr" for e in p["errors"])
    assert all(not a["observations"] for r in p["visual_coverage"]["regions"] for a in r["attempts"])
    payload, kinds = build_input(p, tmp_path, PreparationConfiguration())
    assert kinds["page_images"] and not kinds["ocr_text"]
    assert any(part["type"] == "input_image" for part in payload[0]["content"])


def test_selective_ocr_success_recorded(tmp_path, monkeypatch):
    from pdf_content_benchmark import pdf_processing
    sentinel = object()
    original_order = pdf_processing.reading_order
    monkeypatch.setattr(fitz.Page, "get_textpage_ocr", lambda self, **kw: sentinel)
    monkeypatch.setattr(pdf_processing, "reading_order", lambda p, textpage=None, table_boxes=():
        ("Recognized scan wording", False) if textpage is sentinel else original_order(p, textpage, table_boxes))
    source = tmp_path / "source.pdf"
    source.write_bytes(scanned_pdf())
    pages, _ = prepare_pdf(source, tmp_path, PreparationConfiguration())
    assert pages[0]["ocr_status"] == "full" and "Recognized" in pages[0]["ocr_text"]
    assert build_input(pages[0], tmp_path, PreparationConfiguration())[1]["ocr_text"]


def test_render_failure_does_not_drop_page_or_other_native_text(tmp_path, pdf_bytes, monkeypatch):
    from pdf_content_benchmark import pdf_processing
    def fail(page, path, config, clip=None):
        if page.number == 1:
            raise RuntimeError("render unavailable")
        page.get_pixmap().save(path)
    monkeypatch.setattr(pdf_processing, "render", fail)
    source = tmp_path / "source.pdf"
    source.write_bytes(pdf_bytes)
    pages, _ = prepare_pdf(source, tmp_path, PreparationConfiguration())
    assert len(pages) == 3
    assert pages[1]["native_text"] and not pages[1]["image_fallback_available"]
    assert pages[2]["image_fallback_available"]
    assert any(e["stage"] == "page_render" for e in pages[1]["errors"])


def test_rotation_matches_text_and_image_coordinates(tmp_path):
    pdf = fitz.open()
    p = pdf.new_page(width=400,height=600)
    p.insert_text((30,70), "Rotated page wording")
    p.set_rotation(90)
    source = tmp_path / "source.pdf"
    pdf.save(source)
    pdf.close()
    pages, _ = prepare_pdf(source, tmp_path, PreparationConfiguration())
    assert pages[0]["source_rotation"] == 90 and pages[0]["width_points"] == 400
    assert "Rotated" in pages[0]["native_text"]
    with fitz.open(source) as original:
        assert original[0].rotation == 90


def test_native_unreliability_is_explicit():
    assert native_reliability("Broken \ufffd words")[0] is False
    assert native_reliability("Original words\n12.5%")[0] is True


def test_page_limit_preflight(tmp_path, pdf_bytes):
    source = tmp_path / "source.pdf"
    source.write_bytes(pdf_bytes)
    with pytest.raises(ValueError, match="pages"):
        prepare_pdf(source, tmp_path, PreparationConfiguration(max_pdf_pages=1))


def test_raw_null_glyphs_trigger_ocr_before_normalization(tmp_path, pdf_bytes, monkeypatch):
    original = fitz.Page.get_text
    def get_text(self, option="text", **kwargs):
        result = original(self, option, **kwargs)
        return result + "\x00" if option == "text" else result
    monkeypatch.setattr(fitz.Page, "get_text", get_text)
    monkeypatch.setattr(fitz.Page, "get_textpage_ocr", lambda self, **kw: (_ for _ in ()).throw(RuntimeError("OCR unavailable")))
    source = tmp_path / "source.pdf"
    source.write_bytes(pdf_bytes)
    pages, _ = prepare_pdf(source, tmp_path, PreparationConfiguration())
    assert all(not p["native_reliable"] and p["ocr_required"] for p in pages)
    assert pages[0]["native_quality"]["replacement_or_null_characters"] == 1


def test_failed_native_detection_does_not_certify_a_blank_page(tmp_path, pdf_bytes, monkeypatch):
    original = fitz.Page.get_text
    def get_text(self, option="text", **kwargs):
        if option == "dict":
            raise RuntimeError("Broken native text")
        return original(self, option, **kwargs)
    monkeypatch.setattr(fitz.Page, "get_text", get_text)
    monkeypatch.setattr(fitz.Page, "get_textpage_ocr", lambda self, **kw: (_ for _ in ()).throw(RuntimeError("OCR unavailable")))
    source = tmp_path / "source.pdf"
    source.write_bytes(pdf_bytes)
    pages, _ = prepare_pdf(source, tmp_path, PreparationConfiguration())
    assert all(not p["blank_candidate"] for p in pages)
