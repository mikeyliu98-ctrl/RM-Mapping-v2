"""Bounded, source-backed visual text observations; never an automatic transcription.

Recognition agreement is a review signal, not a fidelity certificate. Source locations
deduplicate overlapping views, while identical wording at different locations remains
separate. Unrecognized compact vector marks stay unresolved without guessed labels.
"""

from collections import defaultdict
from io import BytesIO
import math
from pathlib import Path
import re
import time

from PIL import Image, ImageOps
import pymupdf as fitz

from .evaluation import block_text, page_text
from .storage import digest, error_message
from .visual_output_policy import picture_scope_assessment, _picture_protected_boxes, _intersects

VERSION = "visual-occurrence-coverage-v2"
COORDINATES = "PDF points, unrotated page, top-left origin"
TEXT_PROBE_VERSION = "bounded-visual-text-presence-v2"
TEXT_PROBE_DPI = 120
MAX_TEXT_PROBE_PIXELS = 300_000
SECONDARY_TEXT_PROBE_DPI = 240
MAX_SECONDARY_TEXT_PROBE_PIXELS = 750_000
RECOVERY_VERSION = "source-location-visual-ocr-recovery-v1"
LOCATION_COVERAGE_VERSION = "visual-source-location-coverage-v1"
MAX_RECOVERY_PARENT_REGIONS = 3
MAX_RECOVERY_VIEWS_PER_REGION = 2


def _rect(box):
    return fitz.Rect(tuple(box[k] for k in ("x0", "y0", "x1", "y1"))) if isinstance(box, dict) else fitz.Rect(box)


def _box(rect):
    return dict(zip(("x0", "y0", "x1", "y1"), fitz.Rect(rect)))


def _words(text):
    return re.findall(r"[^\W_]+", text.casefold(), re.UNICODE)


def _count(sequence, phrase):
    return sum(sequence[i:i+len(phrase)] == phrase for i in range(len(sequence)-len(phrase)+1)) if phrase else 0


def _same_location(a, b):
    a, b = _rect(a), _rect(b)
    intersection = (a & b).get_area()
    return intersection / max(min(a.get_area(), b.get_area()), 1) > .55


def plan_visual_regions(page, prepared, limit):
    """Select geometry only: compact filled paths and fixed image tiles.

    No expected word, numeral, document name, or page number is consulted. Broad
    rectangles and table rule strokes are not compact glyph candidates.
    """
    page_area = max(page.rect.get_area(), 1)
    native = [_rect(r["bbox"]) for r in prepared.get("source_regions", []) if r.get("kind") == "native_line"]
    # Line boxes include spaces between native spans. A vector glyph can occupy
    # that gap; only occupied character boxes establish coverage there.
    native_characters = [fitz.Rect(char["bbox"]) for block in page.get_text("rawdict")["blocks"]
        if block.get("type") == 0 for line in block.get("lines", [])
        for span in line.get("spans", []) for char in span.get("chars", []) if char["c"].strip()]
    occupied_native = native_characters or native
    compact, image_views = [], []
    for index, drawing in enumerate(page.get_drawings()):
        box = fitz.Rect(drawing["rect"]) & page.rect
        items = drawing.get("items", [])
        if (drawing.get("fill") is None or len(items) < 2 or
            all(item[0] == "re" for item in items) or box.is_empty or
            not (2 <= box.width <= 90 and 2 <= box.height <= 90) or
            not (16 <= box.get_area() <= page_area*.008)):
            continue
        if sum((box & character).get_area() for character in occupied_native)/max(box.get_area(), 1) > .25:
            continue
        compact.append({"kind": "compact_vector_mark", "bbox": _box(box + (-6, -6, 6, 6) & page.rect),
            "source_bbox": _box(box), "source_drawing_index": index,
            "basis": "Complex filled source path without overlapping native line; may be text or non-text artwork"})
    for region in prepared.get("source_regions", []):
        if region.get("kind") != "embedded_image":
            continue
        box = _rect(region["bbox"]) & page.rect
        if box.is_empty or box.get_area()/page_area < .015:
            continue
        # A whole-page scan already has a full OCR pass and four fixed detail views.
        # Avoid duplicating those inputs when its OCR returned coherent readable text.
        full_scan_observed = (prepared.get("ocr_status") == "full" and
            len(_words(prepared.get("ocr_text") or "")) >= 3 and
            len([r for r in prepared.get("source_regions", []) if r.get("kind") == "embedded_image"]) == 1 and
            box.get_area()/page_area >= .90)
        if full_scan_observed:
            continue
        # Source-backed overlapping tiles retain label occurrences at distinct places.
        grid = 3 if box.get_area()/page_area > .20 else 1
        dx, dy = box.width/grid, box.height/grid
        for row in range(grid):
            for column in range(grid):
                tile = fitz.Rect(box.x0+column*dx-dx*.04, box.y0+row*dy-dy*.04,
                    box.x0+(column+1)*dx+dx*.04, box.y0+(row+1)*dy+dy*.04) & box
                # Opaque text overlays can cover an entire otherwise photographic tile.
                if sum((tile & line).get_area() for line in native) / max(tile.get_area(), 1) > .40:
                    continue
                image_views.append({"kind": "embedded_image_tile", "bbox": _box(tile),
                    "source_region_id": region["region_id"],
                    "basis": "Fixed overlapping tile of an embedded source image; OCR may be noisy on photographs"})
    unique = []
    for candidate in compact + image_views:
        box = _rect(candidate["bbox"])
        if any((box & _rect(previous["bbox"])).get_area()/max((box | _rect(previous["bbox"])).get_area(), 1) > .92
               for previous in unique):
            continue
        candidate["region_id"] = f"VR{len(unique)+1:04d}"
        candidate["planned"] = len(unique) < limit
        unique.append(candidate)
    return unique


def recognize_crop(image, source_box, language, tessdata):
    """OCR the given pixels and map observed coordinates back to the source crop.

    The crop's PDF box is measured source geometry. Pixel detections are explicitly
    OCR observations and never become invented model bounding boxes.
    """
    stream = BytesIO()
    image.save(stream, format="PNG")
    pixmap = fitz.Pixmap(stream.getvalue())
    with fitz.open("pdf", pixmap.pdfocr_tobytes(language=language, tessdata=tessdata)) as pdf:
        ocr_page = pdf[0]
        box = _rect(source_box)
        sx, sy = box.width/ocr_page.rect.width, box.height/ocr_page.rect.height
        observations = []
        for block in ocr_page.get_text("dict")["blocks"]:
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                value = "".join(span["text"] for span in line["spans"]).strip()
                if not value:
                    continue
                x0, y0, x1, y1 = line["bbox"]
                observed_box = fitz.Rect(box.x0+x0*sx, box.y0+y0*sy, box.x0+x1*sx, box.y0+y1*sy) & box
                if not observed_box.is_empty:
                    observations.append({"text": value, "bbox": _box(observed_box),
                        "geometry_basis": "OCR localization within measured source crop, clipped to that crop"})
        return observations


def _render_crop(page, rect, dpi, pixel_limit):
    """Render measured geometry within the actual pixel budget."""
    scale = min(dpi/72, math.sqrt(pixel_limit/max(rect.get_area(), 1))*.995)
    pixmap = page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=rect, alpha=False)
    image = Image.open(BytesIO(pixmap.tobytes("png"))).convert("RGB")
    if image.width*image.height > pixel_limit:
        ratio = math.sqrt(pixel_limit/(image.width*image.height))
        width, height = max(1, int(image.width*ratio)), max(1, int(image.height*ratio))
        while width*height > pixel_limit:
            if width >= height:
                width -= 1
            else:
                height -= 1
        image = image.resize((width, height), Image.Resampling.LANCZOS)
    return image


def probe_text_presence(image, source_box, language, tessdata, native_regions=()):
    """Use one inexpensive OCR observation only to decide whether to spend more OCR.

    Positive results are candidates, never confirmed transcription. Empty and noisy
    results do not certify that the picture is text-free. Isolated letters/digits
    stay uncertain so chart labels and decorative numerals remain inspectable in
    the retained source; compact vector checks do not use this gate at all.
    """
    started = time.monotonic()
    result = {"version": TEXT_PROBE_VERSION, "status": "failed", "observations": [],
        "text_presence": "unknown", "high_resolution_ocr_eligible": False,
        "pixel_size": [image.width, image.height],
        "pixels_sha256": digest(image.tobytes()), "confirmed_text_presence": False,
        "basis": "Single bounded OCR probe; a detection decision, not a text/no-text certificate"}
    try:
        result["observations"] = recognize_crop(image, source_box, language, tessdata)
        source = _rect(source_box)
        candidates, native_covered = [], []
        for observation in result["observations"]:
            words = _words(observation.get("text", ""))
            # A geometrically invalid OCR line cannot establish text presence.
            try:
                located = _rect(observation["bbox"])
                valid_geometry = not located.is_empty and source.contains(located)
            except (KeyError, TypeError, ValueError):
                valid_geometry = False
            covered = valid_geometry and any(r.get("kind") == "native_line" and
                (_rect(r["bbox"]) & located).get_area()/max(located.get_area(), 1) > .65
                for r in native_regions)
            if covered:
                native_covered.append(observation)
            if valid_geometry and not covered and any(len(word) >= 2 and any(c.isalnum() for c in word) for word in words):
                candidates.append(observation)
        result["native_covered_observation_count"] = len(native_covered)
        if candidates:
            result.update(status="text_evidence", text_presence="possible_text", high_resolution_ocr_eligible=True,
                candidate_observation_count=len(candidates))
        elif result["observations"] and len(native_covered) != len(result["observations"]):
            result.update(status="uncertain", text_presence="uncertain",
                reason="OCR returned noise, isolated characters, or invalid geometry; inspect the source")
        else:
            result.update(status="no_text_evidence", text_presence="not_detected",
                reason="No additional picture text detected beyond supplied native text; small or stylized text may still be present" if native_covered else
                    "No readable text detected by this probe; small or stylized text may still be present")
    except Exception as exc:
        result["error"] = error_message(exc)
    result["duration_seconds"] = time.monotonic()-started
    return result


def occurrence_inventory(regions, native_regions=(), *, page_number=None, location_version=1):
    """Keep repeated spatial occurrences; repeated views of one location count once."""
    occurrences = []
    for region in regions:
        for attempt in region.get("attempts", []):
            for index, observation in enumerate(attempt.get("observations", [])):
                phrase = _words(observation["text"])
                if not phrase or not any(len(word) >= 2 for word in phrase):
                    continue
                if location_version >= 2:
                    located = _valid_rect(observation.get("bbox"))
                    view = _valid_rect(attempt.get("view_bbox", region.get("bbox")))
                    if located is None or view is None or not (view + (-.01, -.01, .01, .01)).contains(located):
                        continue
                key = tuple(phrase)
                existing = next((o for o in occurrences if tuple(_words(o["text"])) == key and
                    _same_location(o["bbox"], observation["bbox"])), None)
                evidence = {"region_id": region["region_id"], "attempt_id": attempt["attempt_id"],
                    "observation_index": index, "text": observation["text"]}
                if location_version >= 2:
                    evidence.update(bbox=observation["bbox"], source_region_id=region.get("source_region_id"),
                        source_view_region_id=attempt.get("source_view_region_id", region["region_id"]),
                        source_image_ref=attempt.get("source_image_ref", region.get("ref")))
                if existing:
                    existing["observations"].append(evidence)
                else:
                    occurrences.append({"occurrence_id": f"VO{len(occurrences)+1:05d}",
                        "text": observation["text"], "bbox": observation["bbox"], "observations": [evidence]})
    for occurrence in occurrences:
        if location_version >= 2:
            # Canonical geometry makes identifiers independent of input/view order.
            canonical = min((o["bbox"] for o in occurrence["observations"]),
                key=lambda b: tuple(b[k] for k in ("x0", "y0", "x1", "y1")))
            occurrence["bbox"] = dict(canonical)
            occurrence["location_id"] = _location_id(canonical, page_number)
            occurrence["visual_region_ids"] = sorted({o["region_id"] for o in occurrence["observations"]})
            occurrence["source_region_ids"] = sorted({occurrence["location_id"]} | {
                o[k] for o in occurrence["observations"] for k in ("region_id", "source_region_id", "source_view_region_id")
                if o.get(k)})
        # Multiple variants from one OCR engine are consistency evidence, not independent ground truth.
        supports = {(o["region_id"], o["attempt_id"]) for o in occurrence["observations"]}
        occurrence["recognition_status"] = "consistent_ocr_observation" if len(supports) >= 2 else "single_ocr_observation"
        occurrence["independent_ocr_engines"] = 1
        occurrence["covered_by_native"] = any(
            (_rect(r["bbox"]) & _rect(occurrence["bbox"])).get_area()/max(_rect(occurrence["bbox"]).get_area(), 1) > .65
            for r in native_regions if r.get("kind") == "native_line")
        occurrence["source_image_refs"] = sorted({r["ref"] for r in regions if r.get("ref") and
            r["region_id"] in {o["region_id"] for o in occurrence["observations"]}})
        if location_version >= 2:
            occurrence["source_image_refs"] = sorted({o["source_image_ref"] for o in occurrence["observations"]
                if o.get("source_image_ref")})
            occurrence["geometry_basis"] = "Fallible OCR localization within measured source views; not model-invented geometry"
    if location_version >= 2:
        # Different OCR readings at the same place share one physical identity;
        # conflicting words cannot manufacture additional source occurrences.
        clusters = []
        for occurrence in sorted(occurrences, key=lambda o: tuple(_rect(o["bbox"]))):
            overlapping = [c for c in clusters if any(_same_location(o["bbox"], occurrence["bbox"]) for o in c)]
            cluster = [occurrence]
            for previous in overlapping:
                clusters.remove(previous)
                cluster.extend(previous)
            clusters.append(cluster)
        for cluster in clusters:
            bounds = [_rect(o["bbox"]) for o in cluster]
            location_box = _box(fitz.Rect(min(b.x0 for b in bounds), min(b.y0 for b in bounds),
                max(b.x1 for b in bounds), max(b.y1 for b in bounds)))
            location_id = _location_id(location_box, page_number)
            for occurrence in cluster:
                occurrence.update(location_id=location_id, location_bbox=location_box)
                occurrence["source_region_ids"] = sorted({location_id} | {
                    ref for ref in occurrence["source_region_ids"] if not ref.startswith("VL-")})
    return occurrences


def _valid_rect(value):
    if value is None:
        return None
    try:
        rect = _rect(value)
        return rect if all(math.isfinite(c) for c in rect) and not rect.is_empty and not rect.is_infinite else None
    except (AssertionError, KeyError, OverflowError, TypeError, ValueError):
        return None


def _location_id(box, page_number=None):
    return "VL-" + digest({"pdf_page_number": page_number,
        "bbox": [round(c, 3) for c in _rect(box)]})[:20]


def _covered_fraction(rect, boxes):
    """Union measured intersections; overlapping OCR views cannot inflate area."""
    pieces = [rect & b for b in boxes if not (rect & b).is_empty]
    boundaries = sorted({c for b in pieces for c in (b.x0, b.x1)})
    area = 0
    for left, right in zip(boundaries, boundaries[1:]):
        intervals = sorted((b.y0, b.y1) for b in pieces if b.x0 < right and b.x1 > left)
        height, previous = 0, -math.inf
        for bottom, top in intervals:
            height += max(top-max(bottom, previous), 0)
            previous = max(previous, top)
        area += (right-left)*height
    return min(area/max(rect.get_area(), 1), 1)


def _recovery_views(rect):
    """Two measured overlapping half-tile views, never a whole-page OCR pass."""
    if rect.width >= rect.height:
        middle, overlap = (rect.x0+rect.x1)/2, rect.width*.04
        return [fitz.Rect(rect.x0, rect.y0, middle+overlap, rect.y1),
            fitz.Rect(middle-overlap, rect.y0, rect.x1, rect.y1)]
    middle, overlap = (rect.y0+rect.y1)/2, rect.height*.04
    return [fitz.Rect(rect.x0, rect.y0, rect.x1, middle+overlap),
        fitz.Rect(rect.x0, middle-overlap, rect.x1, rect.y1)]


def _recover_picture_locations(page, prepared, regions, directory, config, ocr_runtime):
    rules = getattr(config, "content_rules_version", 1)
    summary = {"version": RECOVERY_VERSION, "content_rules_version": rules,
        "status": "no_op", "max_parent_regions": min(MAX_RECOVERY_PARENT_REGIONS, config.max_visual_regions),
        "max_views_per_parent": MAX_RECOVERY_VIEWS_PER_REGION, "max_ocr_calls_per_view": 2,
        "attempted_parent_count": 0, "view_count": 0, "ocr_call_count": 0,
        "failed_ocr_call_count": 0, "exhausted_parent_count": 0,
        "no_op_reason": None, "duration_seconds": 0,
        "basis": "Bounded recovery of unknown source locations; empty OCR is not proof of absent picture text"}
    started = time.monotonic()
    disabled = ("legacy_content_rules" if rules < 2 else "ocr_unavailable" if ocr_runtime.get("status") != "ready" else None)
    source_boxes = {r["region_id"]: _rect(r["bbox"]) for r in prepared.get("source_regions", [])
        if r.get("kind") == "embedded_image" and r.get("bbox")}
    native = [_rect(r["bbox"]) for r in prepared.get("source_regions", []) if r.get("kind") == "native_line"]
    candidates = []
    for region in regions:
        record = {"version": RECOVERY_VERSION, "status": "no_op", "no_op_reason": None,
            "attempt_count": 0, "ocr_call_count": 0, "views": [], "fidelity_certified": False}
        region["recovery"] = record
        if disabled or region["kind"] != "embedded_image_tile" or not region["planned"]:
            record["no_op_reason"] = disabled or ("parent_region_limit" if not region["planned"] else "non_picture_region")
            continue
        probe = region.get("text_presence_probe") or {}
        if probe.get("observations") and probe.get("native_covered_observation_count") == len(probe["observations"]):
            record["no_op_reason"] = "probe_only_observed_supplied_native_text"
            continue
        rect = _rect(region["bbox"])
        observed = [_rect(o["bbox"]) for a in region.get("attempts", []) for o in a.get("observations", [])
            if _valid_rect(o.get("bbox")) is not None]
        unknown = 1-_covered_fraction(rect, native+observed)
        record["uncovered_source_area_fraction"] = unknown
        if unknown <= 0:
            record["no_op_reason"] = "no_uncovered_source_area_identified"
            continue
        parent = source_boxes.get(region.get("source_region_id"), rect)
        candidates.append((region, rect, unknown, parent.get_area()))
    if disabled:
        summary["no_op_reason"] = disabled
    elif not candidates:
        summary["no_op_reason"] = "no_uncovered_picture_candidates"
    # Cover different source locations within the bounded budget. Repeated views
    # of one place do not displace all other tiles; no expected wording is used.
    selected = []
    while candidates and len(selected) < summary["max_parent_regions"]:
        def score(candidate):
            _, rect, unknown, parent_area = candidate
            distance = min((math.hypot((rect.x0+rect.x1-a.x0-a.x1)/2,
                (rect.y0+rect.y1-a.y0-a.y1)/2) for _, a, _, _ in selected), default=1)
            return (parent_area, distance*unknown*rect.get_area(), -rect.y0, -rect.x0)
        chosen = max(candidates, key=score)
        candidates.remove(chosen)
        selected.append(chosen)
    for region, _, _, _ in candidates:
        region["recovery"].update(status="exhausted", no_op_reason="recovery_parent_budget_exhausted")
        summary["exhausted_parent_count"] += 1
    for region, rect, _, _ in selected:
        record = region["recovery"]
        record.update(status="attempted", no_op_reason=None)
        summary["attempted_parent_count"] += 1
        for index, view in enumerate(_recovery_views(rect), 1):
            view_id = f"{region['region_id']}-R{index}"
            detail = {"region_id": view_id, "bbox": _box(view), "status": "failed", "ref": None,
                "sha256": None, "errors": []}
            record["views"].append(detail)
            record["attempt_count"] += 1
            summary["view_count"] += 1
            try:
                image = _render_crop(page, view, config.visual_ocr_dpi, config.max_visual_pixels)
                path = Path(directory)/"pdf"/"images"/f"page-{prepared['pdf_page_number']:05d}-visual-{view_id}.png"
                path.parent.mkdir(parents=True, exist_ok=True)
                image.save(path, format="PNG")
                detail.update(ref=str(path.relative_to(directory)), sha256=digest(path.read_bytes()),
                    pixel_size=[image.width, image.height])
                prepared["source_images"].append({"ref": detail["ref"], "sha256": detail["sha256"],
                    "kind": "visual_coverage_crop", "bbox": detail["bbox"], "region_id": view_id,
                    "parent_region_id": region["region_id"], "recovery_view": True,
                    "reason": "uncovered_picture_location_recovery", "detection_only": False,
                    "text_presence": "unknown"})
                for preprocessing, variant in (("source", image),
                    ("grayscale_autocontrast", ImageOps.autocontrast(ImageOps.grayscale(image)).convert("RGB"))):
                    attempt = {"attempt_id": f"recovery-{index}-{preprocessing}", "preprocessing": preprocessing,
                        "source_view_region_id": view_id, "source_image_ref": detail["ref"], "view_bbox": detail["bbox"],
                        "recovery": True, "preprocessed_pixels_sha256": digest(variant.tobytes()),
                        "status": "failed", "observations": []}
                    began = time.monotonic()
                    record["ocr_call_count"] += 1
                    summary["ocr_call_count"] += 1
                    try:
                        attempt["observations"] = recognize_crop(variant, view, config.ocr_language, ocr_runtime["tessdata"])
                        attempt["status"] = "recognized" if attempt["observations"] else "empty"
                    except Exception as exc:
                        attempt["error"] = error_message(exc)
                        detail["errors"].append(attempt["error"])
                        summary["failed_ocr_call_count"] += 1
                    attempt["duration_seconds"] = time.monotonic()-began
                    region["attempts"].append(attempt)
                detail["status"] = "failed" if len(detail["errors"]) == 2 else "attempted"
            except Exception as exc:
                detail["errors"].append(error_message(exc))
        recovery_attempts = [a for a in region["attempts"] if a.get("recovery")]
        if not recovery_attempts or all(a["status"] == "failed" for a in recovery_attempts):
            record.update(status="failed", outcome="source_image_fallback_retained")
        elif not any(a["observations"] for a in recovery_attempts):
            record.update(status="exhausted", outcome="no_readable_text_established")
            summary["exhausted_parent_count"] += 1
        else:
            record["outcome"] = "fallible_ocr_observations_recorded"
            region["status"] = "observed"
        # A recovery crop is also an image-based fallback. The original detection
        # crop remains detection-only if its probe did not detect text.
        region["recovery_requires_source_review"] = True
    if selected:
        summary["status"] = "failed" if all(r[0]["recovery"]["status"] == "failed" for r in selected) else "attempted"
    summary["duration_seconds"] = time.monotonic()-started
    return summary


def prepare_visual_coverage(page, prepared, directory, config, ocr_runtime):
    started = time.monotonic()
    selective = getattr(config, "visual_content_policy", "all_content") == "text_and_chart_tables"
    result = {"version": VERSION, "coordinate_system": COORDINATES,
        "status": "disabled", "regions": [], "occurrences": [], "errors": [],
        "configuration": {k: getattr(config, k) for k in ("visual_ocr", "visual_ocr_dpi", "max_visual_regions", "max_visual_pixels")}
            | {"visual_content_policy": getattr(config, "visual_content_policy", "all_content"),
                "content_rules_version": getattr(config, "content_rules_version", 1),
                "text_presence_probe_version": TEXT_PROBE_VERSION,
                "text_presence_probe_dpi": TEXT_PROBE_DPI,
                "max_text_presence_probe_pixels": MAX_TEXT_PROBE_PIXELS,
                "secondary_text_presence_probe_dpi": SECONDARY_TEXT_PROBE_DPI,
                "max_secondary_text_presence_probe_pixels": MAX_SECONDARY_TEXT_PROBE_PIXELS},
        "engine": "PyMuPDF/Tesseract", "language": config.ocr_language,
        "language_data_sha256": ocr_runtime.get("files", {}),
        "basis": "Bounded source crops and fallible repeated OCR observations; no fidelity certification",
        "fidelity_certified": False,
        "recovery": {"version": RECOVERY_VERSION, "status": "no_op", "no_op_reason": "not_prepared"}}
    if not config.visual_ocr or not config.ocr or config.max_visual_regions == 0:
        result.update(disabled_reason="Visual checks disabled, global OCR disabled, or region limit zero",
            duration_seconds=time.monotonic()-started)
        result["recovery"]["no_op_reason"] = "visual_or_global_ocr_disabled_or_region_limit_zero"
        return result
    try:
        result["regions"] = plan_visual_regions(page, prepared, config.max_visual_regions)
    except Exception as exc:
        result["errors"].append({"stage": "visual_region_planning", "message": error_message(exc)})
        result.update(status="failed", duration_seconds=time.monotonic()-started)
        return result
    for region in result["regions"]:
        region.update(attempts=[], status="not_attempted_region_limit", ref=None, sha256=None,
            text_presence="unknown", text_presence_probe=None, text_presence_probes=[], high_resolution_ocr_performed=False,
            detection_only=False)
        if not region["planned"]:
            continue
        start = time.monotonic()
        try:
            rect = _rect(region["bbox"])
            gated = selective and region["kind"] == "embedded_image_tile"
            if gated:
                image = _render_crop(page, rect, min(TEXT_PROBE_DPI, config.visual_ocr_dpi),
                    min(MAX_TEXT_PROBE_PIXELS, config.max_visual_pixels))
                if ocr_runtime.get("status") == "ready":
                    probe = probe_text_presence(image, rect, config.ocr_language, ocr_runtime["tessdata"],
                        prepared.get("source_regions", []))
                else:
                    probe = {"version": TEXT_PROBE_VERSION, "status": "unavailable", "text_presence": "unknown",
                        "observations": [], "high_resolution_ocr_eligible": False,
                        "confirmed_text_presence": False, "error": ocr_runtime.get("message", "OCR unavailable")}
                probe["attempt_id"] = "primary_text_presence"
                region["text_presence_probes"].append(probe)
                native_only = bool(probe.get("observations")) and probe.get("native_covered_observation_count") == len(probe["observations"])
                if probe["status"] in {"no_text_evidence", "uncertain"} and not native_only:
                    secondary = _render_crop(page, rect, min(SECONDARY_TEXT_PROBE_DPI, config.visual_ocr_dpi),
                        min(MAX_SECONDARY_TEXT_PROBE_PIXELS, config.max_visual_pixels))
                    # When the configured pixel/DPI cap prevents a larger view,
                    # repeating the same pixels adds cost without new evidence.
                    if secondary.width*secondary.height > image.width*image.height:
                        image = secondary
                        probe = probe_text_presence(image, rect, config.ocr_language, ocr_runtime["tessdata"],
                            prepared.get("source_regions", []))
                        probe["attempt_id"] = "secondary_text_presence"
                        region["text_presence_probes"].append(probe)
                region.update(text_presence_probe=probe, text_presence=probe["text_presence"],
                    detection_only=not probe["high_resolution_ocr_eligible"])
                if probe["high_resolution_ocr_eligible"]:
                    image = _render_crop(page, rect, config.visual_ocr_dpi, config.max_visual_pixels)
                else:
                    region["high_resolution_ocr_skipped_reason"] = probe.get("reason", probe.get("error",
                        "Bounded probe did not establish readable text evidence"))
            else:
                image = _render_crop(page, rect, config.visual_ocr_dpi, config.max_visual_pixels)
            path = Path(directory) / "pdf" / "images" / f"page-{prepared['pdf_page_number']:05d}-visual-{region['region_id']}.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            image.save(path, format="PNG")
            region.update(ref=str(path.relative_to(directory)), sha256=digest(path.read_bytes()),
                pixel_size=[image.width, image.height], effective_dpi=min(image.width/rect.width, image.height/rect.height)*72)
            prepared["source_images"].append({"ref": region["ref"], "sha256": region["sha256"],
                "kind": "visual_coverage_crop", "bbox": region["bbox"], "region_id": region["region_id"],
                "reason": region["kind"], "detection_only": region["detection_only"],
                "text_presence": region["text_presence"]})
            prepared["source_regions"].append({"region_id": region["region_id"], "kind": "visual_probe",
                "text": "", "bbox": region["bbox"], "visual_kind": region["kind"],
                "text_presence": region["text_presence"], "detection_only": region["detection_only"]})
            if ocr_runtime.get("status") != "ready":
                region.update(status="ocr_unavailable_image_fallback", error=ocr_runtime.get("message", "OCR unavailable"))
                continue
            if gated and not region["text_presence_probe"]["high_resolution_ocr_eligible"]:
                region["status"] = "failed_image_fallback" if region["text_presence_probe"]["status"] == "failed" else "unrecognized_image_fallback"
                if region["text_presence_probe"].get("error"):
                    region["error"] = region["text_presence_probe"]["error"]
                continue
            region["high_resolution_ocr_performed"] = True
            for name, variant in (("source", image), ("grayscale_autocontrast", ImageOps.autocontrast(ImageOps.grayscale(image)).convert("RGB"))):
                attempt = {"attempt_id": name, "preprocessing": name,
                    "preprocessed_pixels_sha256": digest(variant.tobytes()), "status": "failed", "observations": []}
                astart = time.monotonic()
                try:
                    attempt["observations"] = recognize_crop(variant, rect, config.ocr_language, ocr_runtime["tessdata"])
                    attempt["status"] = "recognized" if attempt["observations"] else "empty"
                except Exception as exc:
                    attempt["error"] = error_message(exc)
                attempt["duration_seconds"] = time.monotonic()-astart
                region["attempts"].append(attempt)
            region["status"] = "observed" if any(a["observations"] for a in region["attempts"]) else "unrecognized_image_fallback"
            if not gated and any(a["observations"] for a in region["attempts"]):
                region["text_presence"] = "possible_text"
        except Exception as exc:
            region.update(status="failed_image_fallback", error=error_message(exc))
        finally:
            region["duration_seconds"] = time.monotonic()-start
    result["recovery"] = _recover_picture_locations(page, prepared, result["regions"], directory, config, ocr_runtime)
    result["occurrences"] = occurrence_inventory(result["regions"], prepared.get("source_regions", []),
        page_number=prepared["pdf_page_number"], location_version=getattr(config, "content_rules_version", 1))
    for region in result["regions"]:
        supported = [o for o in result["occurrences"] if not o["covered_by_native"] and
            any(v["region_id"] == region["region_id"] for v in o["observations"])]
        # Even a stable OCR misreading of a compact mark is not proof of its identity.
        inconclusive = region["status"] in {"not_attempted_region_limit", "ocr_unavailable_image_fallback",
            "unrecognized_image_fallback", "failed_image_fallback"}
        region["requires_source_review"] = region["kind"] == "compact_vector_mark" or inconclusive or region.get("recovery_requires_source_review", False) or any(
            o["recognition_status"] != "consistent_ocr_observation" for o in supported)
        region["review_reason"] = ("Compact non-native vector mark has no verified text/non-text identity" if
            region["kind"] == "compact_vector_mark" else
            "No readable text established by bounded probe; small, isolated, or stylized text remains possible. Inspect the retained source image" if
            region.get("detection_only") else
            "OCR coverage not established; the image may contain text or may be non-text. Inspect the source image")
    result.update(status="prepared" if result["regions"] else "no_candidate_regions",
        planned_region_count=sum(r["planned"] for r in result["regions"]),
        unattempted_region_count=sum(not r["planned"] for r in result["regions"]),
        text_presence_probe_count=sum(r.get("text_presence_probe") is not None for r in result["regions"]),
        text_presence_probe_ocr_call_count=sum(p["status"] != "unavailable" for r in result["regions"] for p in r["text_presence_probes"]),
        secondary_text_presence_probe_count=sum(p.get("attempt_id") == "secondary_text_presence" for r in result["regions"] for p in r["text_presence_probes"]),
        high_resolution_ocr_region_count=sum(r["high_resolution_ocr_performed"] for r in result["regions"]),
        high_resolution_ocr_skipped_region_count=sum(r.get("detection_only", False) for r in result["regions"]),
        duration_seconds=time.monotonic()-started)
    return result


def scoped_visual_evidence(extracted_page, prepared, picture_scope=None):
    """Exclude only explicitly owned out-of-scope picture locations for rules 4.

    Unassigned compact paths, native lines and chart/table geometry are protected
    by the validated assessment. Empty or failed OCR never supplies a decision.
    Source evidence itself remains unchanged and archived in preparation.
    """
    evidence = prepared.get("visual_coverage") or {}
    if prepared.get("content_rules_version", 1) < 4 or prepared.get("visual_content_policy") != "text_and_chart_tables":
        return evidence, None
    scope = picture_scope if picture_scope is not None else picture_scope_assessment(extracted_page, prepared,
        policy_ledger=prepared.get("visual_policy_diagnostics"))
    excluded = set(scope["excluded_owned_region_ids"])
    protected_boxes = _picture_protected_boxes(prepared) + [r["bbox"] for r in prepared.get("source_regions", [])
        if r.get("kind") == "native_line" and _valid_rect(r.get("bbox"))]
    regions = [r for r in evidence.get("regions", []) if r.get("region_id") not in excluded]
    occurrences, removed = [], list(evidence.get("scope_excluded_occurrence_ids", []))
    for occurrence in evidence.get("occurrences", []):
        views = set(occurrence.get("visual_region_ids") or [])
        location_box = occurrence.get("location_bbox", occurrence.get("bbox"))
        protected = not _valid_rect(location_box) or any(_intersects(location_box, box) for box in protected_boxes)
        if not protected and (occurrence.get("location_id") in excluded or (views and views.issubset(excluded))):
            if occurrence.get("occurrence_id") not in removed:
                removed.append(occurrence.get("occurrence_id"))
        else:
            occurrences.append(occurrence)
    return {**evidence, "regions": regions, "occurrences": occurrences,
        "errors": [error for error in evidence.get("errors", []) if error.get("region_id") not in excluded],
        "scope_excluded_region_ids": sorted(excluded), "scope_excluded_occurrence_ids": removed,
        "scope_exclusion_is_completeness": False}, scope


def audit_visual_coverage(extracted_page, prepared, picture_scope=None):
    evidence, scope = scoped_visual_evidence(extracted_page, prepared, picture_scope)
    groups = defaultdict(list)
    for occurrence in evidence.get("occurrences", []):
        if not occurrence.get("covered_by_native") and occurrence.get("recognition_status") == "consistent_ocr_observation":
            groups[tuple(_words(occurrence["text"]))].append(occurrence)
    actual, native = _words(page_text(extracted_page)), _words(prepared.get("native_text", ""))
    comparisons, missing = [], []
    for phrase, occurrences in groups.items():
        native_count = _count(native, list(phrase)) if prepared.get("native_reliable") else 0
        observed_count = _count(actual, list(phrase))
        row = {"text": occurrences[0]["text"], "source_visual_occurrences": len(occurrences),
            "native_occurrences": native_count, "output_occurrences": observed_count,
            "missing_occurrences": max(len(occurrences)+native_count-observed_count, 0),
            "occurrence_ids": [o["occurrence_id"] for o in occurrences],
            "basis": "OCR consistency and spatial distinction; requires visual confirmation"}
        comparisons.append(row)
        if row["missing_occurrences"]:
            missing.append(row)
    unresolved = [{k: r.get(k) for k in ("region_id", "kind", "bbox", "ref", "sha256", "status", "review_reason",
        "text_presence", "detection_only", "high_resolution_ocr_performed", "high_resolution_ocr_skipped_reason")}
        for r in evidence.get("regions", []) if r.get("requires_source_review")]
    flags = []
    if missing:
        flags.append("visual_text_occurrence_disagreement")
    if any(r["kind"] == "compact_vector_mark" for r in unresolved):
        flags.append("unresolved_compact_visual_region")
    if any(r["kind"] == "embedded_image_tile" for r in unresolved):
        flags.append("visual_ocr_inconclusive")
    if scope is not None:
        flags.extend(flag for flag in scope["flags"] if flag not in flags)
    result = {"version": VERSION, "flags": flags, "missing_occurrences": missing,
        "comparisons": comparisons, "uncertain_regions": unresolved,
        "preparation_status": evidence.get("status", "not_available"),
        "fidelity_certified": False, "block_count_is_completeness": False}
    if scope is not None:
        result.update(version="visual-occurrence-coverage-v3", picture_scope={k: scope[k] for k in
            ("version", "excluded_picture_region_ids", "excluded_owned_region_ids", "unresolved_picture_region_ids", "flags")},
            scope_excluded_occurrence_ids=evidence.get("scope_excluded_occurrence_ids", []))
    return result


def occurrence_location_coverage(extracted_page, prepared, picture_scope=None):
    """Check distinct source placements, without using word counts as completeness.

    One physical occurrence can be covered once. A repeated phrase in a broad
    shared image is insufficient: output must cite a specific location or an
    unambiguous measured region/crop. Generic full-page images never locate text.
    Source OCR remains fallible, so disagreements require source review.
    """
    visual, scope = scoped_visual_evidence(extracted_page, prepared, picture_scope)
    number = prepared.get("pdf_page_number")
    supported = [o for o in visual.get("occurrences", []) if not o.get("covered_by_native") and
        o.get("recognition_status") == "consistent_ocr_observation" and _valid_rect(o.get("bbox")) is not None]
    locations = defaultdict(list)
    for occurrence in supported:
        locations[occurrence.get("location_id") or _location_id(occurrence["bbox"], number)].append(occurrence)
    conflicts = [{"location_id": identifier, "texts": sorted({o["text"] for o in observations}),
        "bbox": observations[0].get("location_bbox", observations[0]["bbox"])}
        for identifier, observations in locations.items() if len({tuple(_words(o["text"])) for o in observations}) > 1]
    conflicting = {r["location_id"] for r in conflicts}
    expected = []
    for identifier, observations in sorted(locations.items()):
        if identifier in conflicting:
            continue
        occurrence = observations[0]
        expected.append({"location_id": identifier, "occurrence_ids": sorted({o["occurrence_id"] for o in observations}),
            "text": occurrence["text"], "bbox": occurrence.get("location_bbox", occurrence["bbox"]),
            "source_region_ids": sorted({r for o in observations for r in o.get("source_region_ids", [])}),
            "source_image_refs": sorted({r for o in observations for r in o.get("source_image_refs", [])})})
    source_regions = {r["region_id"]: r for r in prepared.get("source_regions", []) if r.get("region_id")}
    images = {i["ref"]: i for i in prepared.get("source_images", []) if i.get("ref")}
    measured_boxes = [r.get("bbox") for r in source_regions.values()] + [o["bbox"] for o in expected]
    groups = defaultdict(list)
    for occurrence in expected:
        groups[tuple(_words(occurrence["text"]))].append(occurrence)
    matched, matches, unlocated, ambiguous = set(), [], [], []
    page_matches = extracted_page.get("pdf_page_number") == number
    exact_anchors = {o["location_id"] for o in expected} | {ref for o in expected for ref in o["occurrence_ids"]}
    units, anchored_units = [], {}
    for index, block in sorted(enumerate(extracted_page.get("blocks", [])), key=lambda pair: (pair[1].get("reading_order", pair[0]), pair[0])):
        anchors = tuple(sorted(set(block.get("source_region_ids", [])) & exact_anchors))
        key = (block.get("pdf_page_number", number), anchors)
        unit = anchored_units.get(key) if anchors else None
        if unit is None:
            unit = {**block, "text": "", "table": None, "list_items": [], "matched_block_ids": []}
            units.append(unit)
            if anchors:
                anchored_units[key] = unit
        unit["text"] += ("\n" if unit["text"] else "") + block_text(block)
        unit["matched_block_ids"].append(block.get("block_id"))

    def full_page(box):
        rect = _valid_rect(box)
        width, height = prepared.get("width_points"), prepared.get("height_points")
        return rect is not None and width and height and rect.get_area()/(width*height) >= .95

    def covering(box, group):
        rect = _valid_rect(box)
        if rect is None or full_page(box):
            return set()
        return {o["location_id"] for o in group if
            (rect & _rect(o["bbox"])).get_area()/max(_rect(o["bbox"]).get_area(), 1) >= .65}

    for phrase, group in groups.items():
        assignable = []
        for block_index, block in enumerate(units):
            count = _count(_words(block_text(block)), list(phrase))
            if not count:
                continue
            row = {"block_id": block.get("block_id"), "block_ids": block["matched_block_ids"],
                "text": group[0]["text"], "output_occurrence_count": count}
            if not page_matches or block.get("pdf_page_number", number) != number:
                unlocated.append(row | {"reason": "Actual PDF page does not match the source location"})
                continue
            references = set(block.get("source_region_ids", []))
            direct = {o["location_id"] for o in group if o["location_id"] in references or
                references.intersection(o["occurrence_ids"])}
            narrow, broad = set(), []
            if not direct:
                for reference in references:
                    known = source_regions.get(reference)
                    located = covering(known.get("bbox"), group) if known else {
                        o["location_id"] for o in group if reference in o["source_region_ids"]}
                    if len(located) == 1:
                        narrow.update(located)
                    elif located:
                        broad.append(reference)
                candidate_box = _valid_rect(block.get("bbox"))
                if candidate_box is not None and any(_valid_rect(box) is not None and
                    all(abs(a-b) < .001 for a, b in zip(candidate_box, _rect(box))) for box in measured_boxes):
                    located = covering(block["bbox"], group)
                    if len(located) == 1:
                        narrow.update(located)
                    elif located:
                        broad.append("measured_block_bbox")
                image = images.get(block.get("source_image_ref"))
                if image and image.get("kind") != "page":
                    located = covering(image.get("bbox"), group)
                    if len(located) == 1:
                        narrow.update(located)
                    elif located:
                        broad.append(image["ref"])
            candidates = direct or narrow
            if candidates and count >= len(candidates):
                assignable.append((candidates, count, row, block_index, "specific_location_id" if direct else "measured_source_region"))
            else:
                reason = ("Fewer text occurrences than distinct cited source locations" if candidates else
                    "Shared source view is ambiguous between physical occurrences" if broad else
                    "No specific source location; a full-page image reference is insufficient")
                unlocated.append(row | {"reason": reason})
                if broad or candidates:
                    ambiguous.append(row | {"source_references": sorted(broad or candidates), "reason": reason})
        # Credit narrow individual citations before merged multi-location blocks.
        for candidates, count, row, index, method in sorted(assignable, key=lambda r: (len(r[0]), r[3])):
            credited = 0
            for identifier in sorted(candidates):
                if identifier not in matched and credited < count:
                    matched.add(identifier)
                    matches.append({"location_id": identifier, "block_id": row["block_id"], "method": method,
                        "block_ids": row["block_ids"], "output_occurrence_index": credited})
                    credited += 1
            if count > credited:
                unlocated.append(row | {"uncredited_occurrence_count": count-credited,
                    "reason": "A physical source location can be credited only once"})
    missing = [o for o in expected if o["location_id"] not in matched]
    flags = ["visual_text_location_disagreement"] if missing else []
    if conflicts:
        flags.append("visual_ocr_location_conflict")
    if scope is not None:
        flags.extend(flag for flag in scope["flags"] if flag not in flags)
    result = {"version": LOCATION_COVERAGE_VERSION, "pdf_page_number": number, "flags": flags,
        "supported_source_location_count": len(expected), "grounded_source_location_count": len(matched),
        "missing_occurrences": missing, "matches": matches, "unlocated_output_occurrences": unlocated,
        "ambiguous_matches": ambiguous, "conflicting_source_locations": conflicts,
        "source_ocr_is_reference_truth": False, "fidelity_certified": False, "block_count_is_completeness": False,
        "basis": "Distinct fallible OCR source locations and specific output citations/geometry; counts alone do not establish coverage"}
    if scope is not None:
        result.update(version="visual-source-location-coverage-v2", scope_excluded_occurrence_ids=visual.get("scope_excluded_occurrence_ids", []),
            picture_scope_version=scope["version"])
    return result
