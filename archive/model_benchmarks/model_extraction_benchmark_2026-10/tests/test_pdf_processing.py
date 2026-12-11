from pathlib import Path

import pymupdf as fitz
import pytest

from model_extraction_benchmark.config import PDFConfiguration
from model_extraction_benchmark.pdf_processing import prepare_pdf, reading_order


def test_two_columns_read_left_top_to_bottom_then_right():
    pdf = fitz.open()
    page = pdf.new_page(width=600, height=800)
    page.insert_text((60, 50), "A full width heading describing the national policy document", fontsize=16)
    # Insertion is intentionally row-interleaved, as many native PDFs are encoded.
    for n in range(5):
        page.insert_text((60, 100 + n * 22), f"Left paragraph {n}")
        page.insert_text((340, 100 + n * 22), f"Right paragraph {n}")
    text, columns = reading_order(page)
    assert columns is True
    assert text.index("Left paragraph 4") < text.index("Right paragraph 0")
    assert text.index("Left paragraph 0") < text.index("Left paragraph 4")
    pdf.close()


def test_full_width_heading_separates_column_bands():
    pdf = fitz.open()
    page = pdf.new_page(width=600, height=800)
    for n in range(4):
        for x, label in ((60, "Left"), (340, "Right")):
            page.insert_text((x, 100 + n * 22), f"{label} upper {n}")
            page.insert_text((x, 310 + n * 22), f"{label} lower {n}")
    page.insert_text((60, 260), "A full width policy heading that divides two reading bands", fontsize=16)
    text, detected = reading_order(page)
    assert detected
    assert text.index("Left upper 3") < text.index("Right upper 0") < text.index("A full width") < text.index("Left lower 0")
    pdf.close()


def test_native_text_does_not_trigger_ocr(tmp_path, pdf_bytes, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("OCR called on a normal native text page")
    monkeypatch.setattr(fitz.Page, "get_textpage_ocr", unexpected)
    source = tmp_path / "source.pdf"
    source.write_bytes(pdf_bytes)
    snapshot, diagnostic = prepare_pdf(source, tmp_path / "pdf", PDFConfiguration())
    assert diagnostic["ocr_required_pages"] == []
    assert snapshot.units[0].unit_id == "P0001"
    assert snapshot.units[0].locator == "PDF p. 1"
    assert diagnostic["pdf_sha256"] == snapshot.authoritative_pdf_sha256


def test_scanned_page_ocr_failure_preserves_vision_and_page(tmp_path, monkeypatch):
    pdf = fitz.open()
    page = pdf.new_page()
    image = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 100, 100), False)
    image.clear_with(240)
    page.insert_image(page.rect, pixmap=image)
    source = tmp_path / "scan.pdf"
    pdf.save(source)
    pdf.close()
    def failing(*args, **kwargs):
        raise RuntimeError("Tesseract language unavailable")
    monkeypatch.setattr(fitz.Page, "get_textpage_ocr", failing)
    snapshot, diagnostic = prepare_pdf(source, tmp_path / "work", PDFConfiguration())
    assert diagnostic["ocr_required_pages"] == [1]
    assert diagnostic["pages"][0]["ocr_status"] == "failed_vision_fallback"
    assert "Tesseract" in diagnostic["pages"][0]["errors"][0]
    assert snapshot.units[0].image_path.exists()
    assert snapshot.units[0].layout_sensitive
    assert snapshot.units[0].page_number == 1


def test_actual_pdf_page_number_differs_from_printed_label(tmp_path, pdf_bytes):
    pdf = fitz.open(stream=pdf_bytes, filetype="pdf")
    pdf.set_page_labels([{"startpage": 0, "prefix": "", "style": "r", "firstpagenum": 5}])
    source = tmp_path / "labels.pdf"
    pdf.save(source)
    pdf.close()
    snapshot, diagnostics = prepare_pdf(source, tmp_path / "work", PDFConfiguration())
    assert diagnostics["pages"][0]["printed_page_label"] == "v"
    assert diagnostics["pages"][0]["pdf_page_number"] == 1
    assert snapshot.units[0].locator == "PDF p. 1"


def test_malformed_pdf_is_rejected(tmp_path):
    source = tmp_path / "broken.pdf"
    source.write_bytes(b"not a pdf")
    with pytest.raises(Exception):
        prepare_pdf(source, tmp_path / "work", PDFConfiguration())


def test_pdf_page_limit_checked_before_rendering(tmp_path, pdf_bytes):
    source = tmp_path / "native.pdf"
    source.write_bytes(pdf_bytes)
    with pytest.raises(ValueError, match="pages"):
        prepare_pdf(source, tmp_path / "work", PDFConfiguration(max_pdf_pages=0))
