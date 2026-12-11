"""Reuse production PDF snapshots, with benchmark-local column ordering and selective OCR."""

from dataclasses import asdict
import hashlib
from pathlib import Path
import re

import pymupdf as fitz

from document_processing.readers import read_document
from .config import PDFConfiguration


def normalize(text):
    return re.sub(r"\n{3,}", "\n\n", text.replace("\x00", " ")).strip()


def reading_order(page, textpage=None, table_boxes=()):
    """Group lines around a central gutter and full-width separators, never across columns.

    Spanning titles/tables divide the page into horizontal bands. Each band reads
    the left column completely before the right. Return an explicit detection flag.
    """
    data = page.get_text("dict", textpage=textpage)
    lines = []
    for block in data["blocks"]:
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            text = "".join(s["text"] for s in line["spans"]).strip()
            if text:
                lines.append((fitz.Rect(line["bbox"]), text))
    midpoint = page.rect.x0 + page.rect.width / 2
    margin = page.rect.width * 0.025
    left = [b for b, _ in lines if b.x1 <= midpoint + margin and b.x0 < midpoint - margin]
    right = [b for b, _ in lines if b.x0 >= midpoint - margin]
    overlaps = sum(any(abs(a.y0 - b.y0) < 15 for b in right) for a in left)
    columns = len(left) >= 3 and len(right) >= 3 and overlaps >= 3
    if not columns:
        return normalize(page.get_text("text", textpage=textpage, sort=True)), False
    spans = [(b, t) for b, t in lines if b.x0 < midpoint - margin and b.x1 > midpoint + margin]
    # A table row with two cells is not a two-column prose layout.
    if table_boxes and all(any(box.contains(b) for box in table_boxes) for b in left + right):
        return normalize(page.get_text("text", textpage=textpage, sort=True)), False
    remaining = [(b, t) for b, t in lines if (b, t) not in spans]
    output = []

    def band(items):
        return [t for b, t in sorted(items, key=lambda item: (item[0].x0 >= midpoint - margin, item[0].y0, item[0].x0))]

    for box, text in sorted(spans, key=lambda item: item[0].y0):
        before = [(b, t) for b, t in remaining if b.y0 < box.y0]
        output.extend(band(before))
        remaining = [(b, t) for b, t in remaining if b.y0 >= box.y0]
        output.append(text)
    output.extend(band(remaining))
    return "\n".join(output), True


def prepare_pdf(path: Path, workdir: Path, config: PDFConfiguration):
    if path.suffix.lower() != ".pdf":
        raise ValueError("Upload a PDF document.")
    # Preflight before production reader renders anything.
    with fitz.open(path) as pdf:
        if pdf.needs_pass:
            raise ValueError("The PDF is password protected. Upload an unlocked PDF.")
        if not 0 < len(pdf) <= config.max_pdf_pages:
            raise ValueError(f"PDF must contain 1–{config.max_pdf_pages} pages.")
    snapshot = read_document(path, images_dir=workdir / "images", working_dir=workdir)
    diagnostics = []
    with fitz.open(path) as pdf:
        for page, unit in zip(pdf, snapshot.units, strict=True):
            errors = []
            tables = []
            try:
                tables = page.find_tables().tables
            except Exception as exc:
                errors.append(f"Table detection: {type(exc).__name__}: {exc}")
            boxes = [fitz.Rect(t.bbox) for t in tables]
            native_chars = len(unit.text)
            image_boxes = [fitz.Rect(info["bbox"]) for info in page.get_image_info()]
            vector_scan = native_chars == 0 and bool(page.get_drawings())
            needs_full_ocr = native_chars < config.min_native_characters and (bool(image_boxes) or vector_scan)
            # Selective partial OCR keeps native text; meaningful images are reviewed
            # by OCR and by the same rendered page supplied to all tested models.
            embedded = any(b.get_area() / max(page.rect.get_area(), 1) >= config.min_image_area_ratio for b in image_boxes)
            ocr_required = needs_full_ocr or embedded
            ocr_status = "not_needed"
            textpage = None
            if ocr_required:
                if config.ocr:
                    try:
                        textpage = page.get_textpage_ocr(language=config.ocr_language, dpi=config.ocr_dpi, full=needs_full_ocr)
                        ocr_status = "full" if needs_full_ocr else "embedded_images"
                    except Exception as exc:
                        ocr_status = "failed_vision_fallback"
                        errors.append(f"OCR: {type(exc).__name__}: {exc}")
                else:
                    ocr_status = "disabled_vision_fallback"
            text, columns = reading_order(page, textpage, boxes)
            unit.text = text
            unit.layout_sensitive = unit.layout_sensitive or columns or ocr_required or bool(tables)
            unit.unreadable = not text and unit.image_path is None
            diagnostics.append({
                "pdf_page_number": unit.page_number, "page_id": unit.unit_id,
                "printed_page_label": page.get_label(), "native_characters": native_chars,
                "processed_characters": len(text), "multi_column": columns,
                "ocr_required": ocr_required, "ocr_status": ocr_status,
                "image_count": len(image_boxes), "table_count": len(tables),
                "vector_page_without_text": vector_scan,
                "layout_sensitive": unit.layout_sensitive, "text_sha256": unit.sha256,
                "rendered_image": str(unit.image_path.relative_to(workdir)) if unit.image_path else None,
                "image_sha256": hashlib.sha256(unit.image_path.read_bytes()).hexdigest() if unit.image_path else None,
                "errors": errors,
            })
    snapshot.normalized_text_sha256 = hashlib.sha256("\n\f\n".join(u.text for u in snapshot.units).encode()).hexdigest()
    return snapshot, {"configuration": asdict(config), "pdf_engine": "PyMuPDF", "pdf_engine_version": fitz.VersionBind,
        "ocr_engine": "PyMuPDF/Tesseract", "pages": diagnostics,
        "total_pdf_pages": snapshot.total_pdf_pages,
        "ocr_required_pages": [d["pdf_page_number"] for d in diagnostics if d["ocr_required"]],
        "ocr_completed_pages": [d["pdf_page_number"] for d in diagnostics if d["ocr_status"] in {"full", "embedded_images"}],
        "multi_column_pages": [d["pdf_page_number"] for d in diagnostics if d["multi_column"]],
        "normalized_text_sha256": snapshot.normalized_text_sha256,
        "pdf_sha256": snapshot.authoritative_pdf_sha256, "reader_notes": snapshot.reader_notes}
