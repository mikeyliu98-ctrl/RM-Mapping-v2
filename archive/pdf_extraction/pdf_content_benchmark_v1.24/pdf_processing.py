"""Prepare one immutable input per actual PDF page, with explicit provenance."""

import base64
from dataclasses import replace
from contextlib import nullcontext
import json
import math
from pathlib import Path

import pymupdf as fitz

from .layout import VERSION as LAYOUT_VERSION, ordered_lines, reading_order
from .preparation import (PICTURE_SCOPE_INVENTORY_VERSION, PICTURE_SCOPE_INVENTORY_VERSIONS, detail_regions,
    detail_render_config, ocr_preflight, picture_scope_input_views,
    picture_scope_inventory, table_candidate)
from .storage import atomic_json, digest, error_message
from .visual_coverage import prepare_visual_coverage
from .source_contract import derive_source_contract
from .scope_bindings import VERSION as SOURCE_HASH_BINDING_VERSION, source_context


def box_dict(box):
    rect = fitz.Rect(box)
    return dict(zip(("x0", "y0", "x1", "y1"), rect))


def render(page, path, config, clip=None):
    rect = fitz.Rect(clip) if clip is not None else page.rect
    scale = min(config.render_dpi / 72, math.sqrt(config.max_render_pixels / max(rect.get_area(), 1)))
    page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=rect, alpha=False).save(path)


def native_regions(page):
    regions = []
    for block in page.get_text("dict")["blocks"]:
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            text = "".join(span["text"] for span in line["spans"])
            if text.strip():
                regions.append({"region_id": f"N{len(regions)+1:05d}", "kind": "native_line",
                    "text": text, "bbox": box_dict(line["bbox"]),
                    "font_size": max(s["size"] for s in line["spans"])})
    return regions


def native_reliability(text):
    # A heuristic, exposed in diagnostics, not a proof of native transcription quality.
    bad = sum(text.count(c) for c in ("\ufffd", "\x00"))
    controls = sum(ord(c) < 32 and c not in "\n\r\t" for c in text)
    return bad + controls == 0, {"replacement_or_null_characters": bad, "unexpected_controls": controls}


def augment_picture_scope(page, prepared, directory, config):
    """Add fresh rules4 geometry/crops to a caller-owned source-preparation copy.

    Return the same annotated dictionary. The caller records any reused OCR
    provenance, explicitly sets its global profile, and freezes the new page hash.
    Existing frozen picture inventories are never overwritten or reinterpreted.
    """
    if config.content_rules_version < 4 or page.rotation != 0 or page.number+1 != prepared["pdf_page_number"]:
        raise ValueError("Picture augmentation requires rules4 and its actual unrotated source PDF page")
    if "picture_scope_candidates" in prepared:
        raise ValueError("An existing picture inventory must remain frozen; supply a fresh source-only copy")
    from .source_grid import refine_table_candidates
    refined = refine_table_candidates(page, prepared)
    prepared.clear()
    prepared.update(refined)
    directory = Path(directory)
    images = directory/"pdf/images"
    images.mkdir(parents=True, exist_ok=True)

    def record_error(stage, exc):
        prepared.setdefault("errors", []).append({"stage": stage, "message": error_message(exc)})

    try:
        prepared["picture_scope_candidates"] = picture_scope_inventory(page, prepared, config)
        for candidate in prepared["picture_scope_candidates"]:
            if candidate["crop_status"] != "planned":
                continue
            identity = candidate["picture_region_id"]
            rect = fitz.Rect(tuple(candidate["bbox"][key] for key in ("x0", "y0", "x1", "y1")))
            crop_path = images/f"page-{prepared['pdf_page_number']:05d}-picture-{identity}.png"
            try:
                if crop_path.exists():
                    raise ValueError("Picture augmentation cannot overwrite an existing source crop")
                render(page, crop_path, detail_render_config(config), clip=rect)
                candidate.update(source_image_ref=str(crop_path.relative_to(directory)),
                    source_image_sha256=digest(crop_path.read_bytes()), crop_status="ready")
                prepared["source_images"].append({"ref": candidate["source_image_ref"],
                    "kind": "picture_scope_candidate_crop", "bbox": candidate["bbox"],
                    "region_id": identity, "sha256": candidate["source_image_sha256"]})
                prepared["source_regions"].append({"region_id": identity,
                    "kind": "picture_scope_candidate", "text": "", "bbox": candidate["bbox"]})
            except Exception as exc:
                candidate.update(crop_status="unavailable", crop_error=error_message(exc))
                record_error("picture_scope_crop", exc)
        for candidate in prepared["picture_scope_candidates"]:
            candidate["candidate_sha256"] = digest(candidate)
        unavailable = [c["picture_region_id"] for c in prepared["picture_scope_candidates"] if c["crop_status"] != "ready"]
        prepared["picture_scope_preparation"] = {"version": PICTURE_SCOPE_INVENTORY_VERSION,
            "source_hash_binding": SOURCE_HASH_BINDING_VERSION,
            "status": "partial" if unavailable else "ready", "candidate_count": len(prepared["picture_scope_candidates"]),
            "unavailable_candidate_ids": unavailable, "inventory_sha256": digest(prepared["picture_scope_candidates"]),
            "classification_basis": "Source geometry only; no sentence/nontext/model/human classification inferred",
            "unassigned_visual_region_ids": sorted({r["region_id"] for r in (prepared.get("visual_coverage") or {}).get("regions", [])}
                - {identity for candidate in prepared["picture_scope_candidates"] for identity in candidate["owned_region_ids"]})}
    except Exception as exc:
        prepared["picture_scope_candidates"] = []
        prepared["picture_scope_preparation"] = {"version": PICTURE_SCOPE_INVENTORY_VERSION, "status": "failed", "error": error_message(exc)}
        record_error("picture_scope_inventory", exc)
    return prepared


def _prepare_page_in_document(pdf, index, total, directory, config, ocr_runtime):
    """One page, owned by one process; identical serial and parallel semantics."""
    directory = Path(directory)
    images = directory / "pdf" / "images"
    images.mkdir(parents=True, exist_ok=True)
    number = index + 1
    prepared = {"pdf_page_number": number, "total_pdf_pages": total, "width_points": None, "height_points": None,
        "content_rules_version": config.content_rules_version,
        "source_comparison_version": config.source_comparison_version,
        "visual_content_policy": config.visual_content_policy,
        "pdf_page_label_metadata": None, "source_rotation": None,
        "native_text": "", "ocr_text": None, "source_regions": [], "table_hints": [], "table_detection_candidates": [],
        "source_images": [], "native_reliable": False, "multi_column": False,
        "ocr_required": False, "ocr_status": "not_needed", "errors": [], "status": "ready"}

    def record_error(stage, exc):
        prepared["errors"].append({"stage": stage, "message": error_message(exc)})

    try:
        page = pdf[index]
        prepared["source_rotation"] = page.rotation
        # All supplied geometry and images share unrotated page coordinates.
        page.set_rotation(0)
        prepared.update(width_points=page.rect.width, height_points=page.rect.height,
            pdf_page_label_metadata=page.get_label() or None)
        image_path = images / f"page-{number:05d}.png"
        try:
            render(page, image_path, config)
            prepared["source_images"].append({"ref": str(image_path.relative_to(directory)),
                "kind": "page", "bbox": box_dict(page.rect), "sha256": digest(image_path.read_bytes())})
        except Exception as exc:
            record_error("page_render", exc)

        tables = []
        layout_table_boxes = []
        try:
            tables = list(page.find_tables().tables)
            for ti, table in enumerate(tables, 1):
                candidate = table_candidate(table, ti)
                prepared["table_detection_candidates"].append(candidate)
                if candidate["structure_supplied"]:
                    prepared["table_hints"].append(candidate)
                prepared["source_regions"].append({"region_id": f"T{ti:04d}", "kind": "native_table",
                    "text": "", "bbox": box_dict(table.bbox)})
        except Exception as exc:
            record_error("table_detection", exc)

        if config.content_rules_version >= 4:
            from .source_grid import refine_table_candidates
            prepared = refine_table_candidates(page, prepared)

        try:
            # Uncertain detector grids remain inspectable source evidence,
            # but cannot dictate trusted body/figure reading bands.
            layout_table_boxes = [fitz.Rect(tuple(t["bbox"][k] for k in ("x0", "y0", "x1", "y1")))
                for t in prepared["table_detection_candidates"] if t["structure_supplied"]]
            prepared["native_text"], prepared["multi_column"] = reading_order(page,
                table_boxes=layout_table_boxes)
            prepared["source_regions"].extend(native_regions(page))
            layout_lines, prepared["layout"] = ordered_lines(page, table_boxes=layout_table_boxes)
            for region in prepared["source_regions"]:
                match = next((l for l in layout_lines if region["kind"] == "native_line" and
                    all(abs(region["bbox"][k]-v) < .01 for k, v in zip(("x0","y0","x1","y1"), l["rect"]))), None)
                if match:
                    region.update({k: match[k] for k in ("reading_order", "role", "band", "column")})
            # Evaluate raw text before the shared layout normalizer removes null glyphs.
            prepared["native_reliable"], prepared["native_quality"] = native_reliability(page.get_text("text"))
        except Exception as exc:
            record_error("native_text", exc)

        image_boxes = []
        try:
            image_boxes = [fitz.Rect(item["bbox"]) & page.rect for item in page.get_image_info()]
            for ii, rect in enumerate(image_boxes, 1):
                if rect.is_empty or rect.is_infinite:
                    continue
                region = {"region_id": f"I{ii:04d}", "kind": "embedded_image", "text": "", "bbox": box_dict(rect)}
                prepared["source_regions"].append(region)
                crop_path = images / f"page-{number:05d}-image-{ii:04d}.png"
                try:
                    render(page, crop_path, config, clip=rect)
                    prepared["source_images"].append({"ref": str(crop_path.relative_to(directory)),
                        "kind": "embedded_image_crop", "bbox": box_dict(rect), "region_id": region["region_id"],
                        "sha256": digest(crop_path.read_bytes())})
                except Exception as exc:
                    record_error("image_crop", exc)
        except Exception as exc:
            record_error("image_detection", exc)

        try:
            drawing_items = page.get_drawings()
            drawings = bool(drawing_items)
            figure_boxes = [box_dict(item["rect"]) for item in drawing_items
                if item.get("fill") is not None and .015 < fitz.Rect(item["rect"]).get_area()/max(page.rect.get_area(),1) < .9]
        except Exception as exc:
            drawings = False
            figure_boxes = []
            record_error("vector_detection", exc)
        chars = len(prepared["native_text"])
        full_ocr = not prepared["native_reliable"] or (chars < config.min_native_characters and (bool(image_boxes) or drawings))
        embedded_ocr = config.visual_content_policy == "all_content" and any(
            b.get_area() / max(page.rect.get_area(), 1) >= config.min_image_area_ratio for b in image_boxes)
        prepared["ocr_required"] = full_ocr or embedded_ocr
        prepared["image_count"] = len(image_boxes)
        prepared["vector_drawings_present"] = drawings
        prepared = derive_source_contract(prepared, figure_boxes)
        try:
            crop_regions = detail_regions(page, prepared, config)
        except Exception as exc:
            crop_regions = []
            record_error("detail_crop_planning", exc)
        for ci, (rect, reason) in enumerate(crop_regions, 1):
            try:
                crop_path = images / f"page-{number:05d}-detail-{ci:04d}.png"
                render(page, crop_path, detail_render_config(config), clip=rect)
                prepared["source_images"].append({"ref": str(crop_path.relative_to(directory)), "kind": "detail_crop",
                    "bbox": box_dict(rect), "reason": reason, "sha256": digest(crop_path.read_bytes())})
            except Exception as exc:
                record_error("detail_crop", exc)
        if prepared["ocr_required"]:
            if config.ocr:
                try:
                    if ocr_runtime["status"] != "ready":
                        raise RuntimeError(ocr_runtime.get("message", "OCR unavailable"))
                    textpage = page.get_textpage_ocr(language=config.ocr_language, dpi=config.ocr_dpi,
                        full=full_ocr, tessdata=ocr_runtime["tessdata"])
                    prepared["ocr_text"], _ = reading_order(page, textpage,
                        layout_table_boxes)
                    prepared["ocr_status"] = "full" if full_ocr else "embedded_images"
                    if not prepared["ocr_text"].strip():
                        prepared["ocr_status"] = "empty_result_image_fallback"
                except Exception as exc:
                    prepared["ocr_status"] = "failed_image_fallback"
                    record_error("ocr", exc)
            else:
                prepared["ocr_status"] = "disabled_image_fallback"
        try:
            prepared["visual_coverage"] = prepare_visual_coverage(page, prepared, directory, config, ocr_runtime)
            if config.content_rules_version >= 2:
                for region in prepared["visual_coverage"].get("regions", []):
                    if region.get("bbox"):
                        prepared["source_regions"].append({"region_id": region["region_id"], "kind": "visual_region",
                            "text": "", "bbox": region["bbox"]})
                locations = {}
                for occurrence in prepared["visual_coverage"].get("occurrences", []):
                    if occurrence.get("location_id") and occurrence.get("bbox"):
                        locations[occurrence["location_id"]] = {"region_id": occurrence["location_id"],
                            "kind": "visual_ocr_location", "text": "", "bbox": occurrence.get("location_bbox", occurrence["bbox"])}
                prepared["source_regions"].extend(locations.values())
                known_ids = {r['region_id'] for r in prepared['source_regions']}
                for image in prepared['source_images']:
                    identity = image.get('region_id')
                    if image.get('kind') == 'visual_coverage_crop' and identity and identity not in known_ids:
                        prepared['source_regions'].append({'region_id':identity, 'kind':'visual_region',
                            'text':'', 'bbox':image['bbox']})
                        known_ids.add(identity)
            if config.visual_content_policy == "text_and_chart_tables" and not full_ocr and image_boxes:
                visual = prepared["visual_coverage"]
                prepared["ocr_required"] = bool(visual.get("regions"))
                prepared["ocr_status"] = ("selective_visual_ocr" if visual.get("occurrences")
                    else "selective_visual_text_uncertain" if visual.get("regions") else "not_needed")
        except Exception as exc:
            prepared["visual_coverage"] = {"version": "visual-occurrence-coverage-v1", "status": "failed",
                "regions": [], "occurrences": [], "errors": [{"stage": "visual_coverage", "message": error_message(exc)}]}
            record_error("visual_coverage", exc)
        if config.content_rules_version >= 4:
            prepared = augment_picture_scope(page, prepared, directory, config)
        detection_failed = any(e["stage"] in {"native_text", "image_detection", "vector_detection"} for e in prepared["errors"])
        prepared["blank_candidate"] = not detection_failed and prepared["native_reliable"] and not prepared["native_text"] and not image_boxes and not drawings
    except Exception as exc:
        record_error("page_preparation", exc)
        prepared["status"] = "failed"

    prepared["native_text_sha256"] = digest(prepared["native_text"].encode())
    prepared["ocr_text_sha256"] = digest(prepared["ocr_text"].encode()) if prepared["ocr_text"] is not None else None
    prepared["image_fallback_available"] = any(i["kind"] == "page" for i in prepared["source_images"])
    if config.image_selection_strategy == "selective":
        from PIL import Image
        for view in prepared["source_images"]:
            try:
                with Image.open(directory / view["ref"]) as pixels:
                    view["pixel_width"], view["pixel_height"] = pixels.size
            except Exception as exc:
                record_error("image_pixel_measurement", exc)
    prepared["prepared_page_sha256"] = digest(prepared)
    return prepared


def prepare_pdf(path, directory, config, progress=None, *, preparation_executor=None):
    from concurrent.futures import ProcessPoolExecutor, FIRST_COMPLETED, wait
    import multiprocessing
    import os
    import time
    from .preparation_workers import prepare_page_worker, failed_preparation

    directory = Path(directory)
    (directory / "pdf" / "images").mkdir(parents=True, exist_ok=True)
    progress = progress or (lambda event: None)
    ocr_runtime = ocr_preflight(config)
    progress({"phase": "ocr_preflight", "message": "OCR language data ready" if ocr_runtime["status"] == "ready"
        else "OCR " + ocr_runtime["status"] + ": " + ocr_runtime.get("message", "disabled")})
    began = time.perf_counter()
    with (fitz.open(path) if preparation_executor is None else nullcontext(None)) as pdf:
        if preparation_executor is None:
            if pdf.needs_pass:
                raise ValueError("Upload an unlocked PDF")
            total = len(pdf)
        else:
            from .execution import PDF_PROBE_LOCK
            with PDF_PROBE_LOCK, fitz.open(path) as probe:
                if probe.needs_pass:
                    raise ValueError("Upload an unlocked PDF")
                total = len(probe)
        if not 0 < total <= config.max_pdf_pages:
            raise ValueError(f"PDF must contain 1–{config.max_pdf_pages} pages")
        workers = min(config.preparation_workers, total)
        progress({"phase": "preparation_started", "total_pages": total,
            "message": f"Preparing {total} PDF pages locally with up to {workers} processes"})
        pages, execution = [None] * total, []

        def started(number):
            progress({"phase": "page_preparation_started", "pdf_page_number": number, "total_pages": total,
                "message": f"Preparing PDF page {number}/{total} locally"})

        def completed(number, prepared, measurement):
            pages[number-1] = prepared
            execution.append({"pdf_page_number": number, **measurement})
            atomic_json(directory / "pdf" / "pages" / f"{number:05d}.json", prepared)
            progress({"phase": "preparation", "pdf_page_number": number, "total_pages": total,
                "page_status": prepared["status"],
                "message": f"Prepared PDF page {number}/{total} · OCR {prepared['ocr_status']}"})

        if workers == 1 and preparation_executor is None:
            for index in range(total):
                started(index+1)
                page_began = time.perf_counter()
                prepared = _prepare_page_in_document(pdf, index, total, directory, config, ocr_runtime)
                completed(index+1, prepared, {"process_id": os.getpid(), "duration_seconds": time.perf_counter()-page_began})
        else:
            # Spawn avoids inheriting Streamlit threads or a live MuPDF document.
            # Only ten jobs are queued at once, so yellow page tiles mean work
            # has actually entered the bounded preparation pool.
            with (nullcontext(preparation_executor) if preparation_executor is not None else
                    ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context("spawn"))) as pool:
                pending, next_index = {}, 0
                def submit(index):
                    started(index+1)
                    future = pool.submit(prepare_page_worker, str(Path(path).resolve()), str(directory.resolve()),
                        config.snapshot(), index, total, ocr_runtime)
                    pending[future] = index+1
                while next_index < workers:
                    submit(next_index);next_index += 1
                while pending:
                    done, _ = wait(pending, return_when=FIRST_COMPLETED)
                    for future in done:
                        number = pending.pop(future)
                        try:
                            prepared, measurement = future.result()
                        except Exception as exc:
                            prepared = failed_preparation(number, total, config, error_message(exc))
                            measurement = {"process_id": None, "duration_seconds": None, "worker_error": error_message(exc)}
                        completed(number, prepared, measurement)
                    while next_index < total and len(pending) < workers:
                        try:
                            submit(next_index)
                        except Exception as exc:
                            number = next_index+1
                            completed(number, failed_preparation(number, total, config, error_message(exc)),
                                {"process_id": None, "duration_seconds": None, "worker_error": error_message(exc)})
                        next_index += 1
    diagnostics = {"configuration": config.snapshot(), "pdf_engine": "PyMuPDF", "pdf_engine_version": fitz.VersionBind,
        "ocr_engine": "PyMuPDF/Tesseract", "ocr_preflight": ocr_runtime, "reading_order": LAYOUT_VERSION,
        "bbox_coordinate_system": "PDF points, unrotated page, top-left origin",
        "native_reliability_basis": "No replacement/null glyphs or unexpected control characters; heuristic only",
        "ocr_text_basis": "Full OCR or OCR-assisted native text with embedded image transcription",
        "preparation_execution": {"configured_workers": config.preparation_workers, "worker_limit": workers,
            "backend": "batch_shared_spawn_process_pool" if preparation_executor is not None else
                "spawn_process_pool" if workers > 1 else "serial", "wall_seconds": time.perf_counter()-began,
            "pages": sorted(execution, key=lambda row: row["pdf_page_number"])},
        "total_pdf_pages": len(pages), "pages": [{k: v for k, v in p.items() if k not in
            {"native_text", "ocr_text", "source_regions", "table_hints"}} for p in pages]}
    atomic_json(directory / "pdf" / "diagnostics.json", diagnostics)
    return pages, diagnostics


def transmitted_image_views(page, config):
    """Pure selection shared by input construction and output source grounding."""
    if not page.get("image_fallback_available") or config.input_mode not in {"hybrid", "page_images"}:
        return []
    if config.content_rules_version >= 4:
        original = picture_scope_input_views(page, config)[0]
    else:
        original = [image for image in page["source_images"] if image["kind"] == "page"
        or (image["kind"] == "detail_crop" and config.send_detail_crops)
        or (image["kind"] == "visual_coverage_crop" and not image.get("detection_only", False))]
    if config.image_selection_strategy == "selective":
        from .cost_optimization import select_image_views
        return select_image_views(page, original)[0]
    return original


def validate_picture_scope_preparation(page):
    """Rules4 requires its own frozen source inventory, including empty pages."""
    candidates, receipt = page.get("picture_scope_candidates"), page.get("picture_scope_preparation")
    if (page.get("content_rules_version", 1) < 4 or not isinstance(candidates, list) or not isinstance(receipt, dict)
        or receipt.get("version") not in PICTURE_SCOPE_INVENTORY_VERSIONS
        or receipt.get("candidate_count") != len(candidates) or receipt.get("inventory_sha256") != digest(candidates)):
        raise ValueError("Rules4 requires a fresh matching picture inventory and preparation receipt")
    unavailable = [c["picture_region_id"] for c in candidates if c.get("crop_status") != "ready"]
    if (receipt.get("status") != ("partial" if unavailable else "ready")
        or receipt.get("unavailable_candidate_ids") != unavailable):
        raise ValueError("Rules4 picture inventory preparation status is inconsistent")
    views = {image["ref"]: image for image in page.get("source_images", [])}
    for candidate in candidates:
        if (candidate.get("candidate_sha256") != digest({k:v for k,v in candidate.items() if k != "candidate_sha256"})
            or candidate.get("candidate_kind") not in {"picture", "vector_graphic", "document_scan"}):
            raise ValueError("Rules4 frozen picture candidate changed")
        if candidate["crop_status"] == "ready":
            image = views.get(candidate.get("source_image_ref"))
            if not image or image["sha256"] != candidate.get("source_image_sha256") or image["bbox"] != candidate["bbox"]:
                raise ValueError("Rules4 picture candidate differs from its measured source image")


def build_input(page, directory, config):
    # A failed local worker still needs an immutable failure input/manifest so
    # other pages can continue. It cannot claim a ready picture inventory, and
    # extraction skips failed preparation unless original-PDF mode was selected.
    if config.content_rules_version >= 4 and page.get("status") != "failed":
        validate_picture_scope_preparation(page)
    mode = config.input_mode
    has_image = page["image_fallback_available"] and mode in {"hybrid", "page_images"}
    native = mode in {"hybrid", "native_ocr"}
    visual = page.get("visual_coverage") or {}
    # Retain all raw observations locally, but do not feed noisy single readings
    # or already-supplied native text back to a model as another transcription.
    transmitted_occurrences = [o for o in visual.get("occurrences", []) if
        o.get("recognition_status") == "consistent_ocr_observation" and not o.get("covered_by_native")]
    visual_observations = bool(transmitted_occurrences)
    source_readings = page.get("source_visual_readings", [])
    ocr = native and (page["ocr_text"] is not None or visual_observations or bool(source_readings))
    kinds = {"original_pdf": mode == "original_pdf", "page_images": has_image,
        "native_text": native, "ocr_text": ocr}
    metadata = {"schema_version": "pdf-content-v1", "assigned_pdf_page_number": page["pdf_page_number"],
        "content_rules_version": config.content_rules_version,
        "visual_content_policy": config.visual_content_policy,
        "total_pdf_pages": page["total_pdf_pages"], "page_size_points": [page["width_points"], page["height_points"]],
        "pdf_page_label_metadata": page["pdf_page_label_metadata"], "input_kinds": kinds,
        "native_text": page["native_text"] if native else None,
        "native_reliable": page["native_reliable"] if native else None,
        "ocr_text": page["ocr_text"] if native else None, "ocr_status": page["ocr_status"],
        "known_regions": page["source_regions"] if native else [],
        "table_hints": page["table_hints"] if native else [],
        "table_regions": [{k: t[k] for k in ("table_id", "bbox", "confidence", "uncertainty_notes")}
            for t in page.get("table_detection_candidates", [])] if native else [],
        "layout": page.get("layout") if native else None,
        "allowed_source_images": page["source_images"], "preparation_errors": page["errors"],
        "chart_estimation_enabled": config.estimate_chart_values,
        "original_pdf_api_preparation": "API extracts text and page images internally" if mode == "original_pdf" else None}
    if source_readings and native:
        metadata["source_visual_readings"] = source_readings
        kinds["source_only_model_ocr"] = True
        metadata["source_visual_readings_basis"] = "Two exact clear source-only OCR calls; machine evidence, not human reference or certified completeness"
    if config.content_rules_version >= 2:
        metadata["source_contract"] = page.get("source_contract") if native else None
        metadata["visual_requirements"] = (page.get("visual_requirements", []) if native else
            [{k:v for k,v in requirement.items() if k in {"requirement_id", "kind", "bbox", "source_image_ref"}}
             for requirement in page.get("visual_requirements", [])])
        metadata["known_visual_regions"] = [{k:r[k] for k in ("region_id", "kind", "bbox")}
            for r in page["source_regions"] if r.get("kind") in {"visual_region", "visual_ocr_location"}]
        metadata["visual_region_geometry_basis"] = "Measured source crops and OCR locations; geometry alone is not supplied OCR wording"
    sent = transmitted_image_views(page, config)
    if config.image_selection_strategy == "selective":
        from .cost_optimization import select_image_views
        original = (picture_scope_input_views(page, config)[0] if config.content_rules_version >= 4 else
            transmitted_image_views(page, replace(config, image_selection_strategy="all")))
        metadata["cost_image_selection"] = select_image_views(page, original)[1]
    metadata["transmitted_images"] = [{k: v for k, v in i.items()} for i in sent]
    sent_refs = {i["ref"] for i in sent}
    if config.content_rules_version >= 4:
        _, selection_diagnostics = picture_scope_input_views(page, config)
        if not has_image:
            selection_diagnostics.update(omitted_source_image_refs=[image["ref"] for image in page["source_images"]],
                candidate_views_not_transmitted=[candidate["picture_region_id"] for candidate in page.get("picture_scope_candidates", [])])
        metadata["picture_scope_candidates"] = page.get("picture_scope_candidates", [])
        metadata["picture_scope_preparation"] = page.get("picture_scope_preparation")
        metadata["picture_scope_image_selection"] = selection_diagnostics
        metadata["picture_scope_input"] = source_context(page, {"original_pdf": kinds["original_pdf"],
            "transmitted_picture_refs": [candidate["source_image_ref"] for candidate in page.get("picture_scope_candidates", [])
                if candidate.get("source_image_ref") in sent_refs]})
    # Page-images-only and original-PDF modes do not quietly include OCR text.
    # Geometry/coverage diagnostics identify real views and their blind spots.
    metadata["visual_coverage"] = {"version": visual.get("version"), "status": visual.get("status", "not_available"),
        "ocr_observations_transmitted": native and visual_observations,
        "regions": [{k: r.get(k) for k in ("region_id", "kind", "bbox", "ref", "sha256", "status", "requires_source_review",
            "text_presence", "detection_only", "high_resolution_ocr_performed")}
            | {"image_transmitted": r.get("ref") in sent_refs} for r in visual.get("regions", [])],
        "occurrences": transmitted_occurrences if native else [],
        "withheld_observation_count": len(visual.get("occurrences", []))-(len(transmitted_occurrences) if native else 0),
        "withheld_observation_basis": "Single/noisy readings and native-overlapping observations remain in local diagnostics",
        "basis": "Fallible OCR observations and measured source locations; inspect images before using text"}
    parts = [{"type": "input_text", "text": json.dumps(metadata, ensure_ascii=False)}]
    if has_image:
        for item in sent:
            parts.append({"type": "input_text", "text": "Image view: " + item["ref"] + "; bbox=" + json.dumps(item["bbox"])})
            pixels = (Path(directory) / item["ref"]).read_bytes()
            if config.content_rules_version >= 4 and digest(pixels) != item["sha256"]:
                raise ValueError("Rules4 transmitted source image differs from its frozen pixel hash")
            encoded = base64.b64encode(pixels).decode("ascii")
            parts.append({"type": "input_image", "image_url": "data:image/png;base64," + encoded,
                "detail": config.image_detail})
    if mode == "original_pdf":
        encoded = base64.b64encode((Path(directory) / "source.pdf").read_bytes()).decode("ascii")
        parts.append({"type": "input_file", "filename": "source.pdf",
            "file_data": "data:application/pdf;base64," + encoded, "detail": config.image_detail})
    return [{"role": "user", "content": parts}], kinds
