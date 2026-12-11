"""Spawn-safe page preparation. Never share live MuPDF objects or UI state."""

import os
import time


def prepare_page_worker(path, directory, snapshot, index, total, ocr_runtime):
    # Each OCR worker gets one OpenMP thread rather than multiplying CPU threads.
    os.environ.setdefault("OMP_THREAD_LIMIT", "1")
    import pymupdf
    from .config import PreparationConfiguration
    from .pdf_processing import _prepare_page_in_document
    began = time.perf_counter()
    with pymupdf.open(path) as pdf:
        prepared = _prepare_page_in_document(pdf, index, total, directory,
            PreparationConfiguration.from_snapshot(snapshot), ocr_runtime)
    finished = time.perf_counter()
    return prepared, {"process_id": os.getpid(), "duration_seconds": finished-began,
        "started_monotonic": began, "finished_monotonic": finished}


def failed_preparation(number, total, config, message):
    from .storage import digest
    value = {"pdf_page_number": number, "total_pdf_pages": total,
        "width_points": None, "height_points": None, "content_rules_version": config.content_rules_version,
        "source_comparison_version": config.source_comparison_version,
        "visual_content_policy": config.visual_content_policy, "pdf_page_label_metadata": None, "source_rotation": None,
        "native_text": "", "ocr_text": None, "source_regions": [], "table_hints": [], "table_detection_candidates": [],
        "source_images": [], "native_reliable": False, "multi_column": False, "ocr_required": False,
        "ocr_status": "failed_image_fallback", "errors": [{"stage": "preparation_worker", "message": message}],
        "status": "failed", "native_text_sha256": digest(b""), "ocr_text_sha256": None,
        "image_fallback_available": False}
    value["prepared_page_sha256"] = digest(value)
    return value
