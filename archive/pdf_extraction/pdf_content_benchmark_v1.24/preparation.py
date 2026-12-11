"""Shared crop planning, conservative table hints, and local OCR readiness."""
from dataclasses import replace
from collections import Counter
import math
from pathlib import Path
import re

import pymupdf as fitz
from PIL import Image

from .storage import digest
from .measured_vector_groups import plan_vector_groups

PHOTO_DETAIL_VERSION = "visible-source-photo-subtiles-v1"
MAX_PHOTO_SUBTILES = 6
PICTURE_SCOPE_INVENTORY_VERSION = "measured-picture-scope-inventory-v3"
PICTURE_SCOPE_INVENTORY_VERSIONS = frozenset({"measured-picture-scope-inventory-v1", "measured-picture-scope-inventory-v2", PICTURE_SCOPE_INVENTORY_VERSION})
RULES4_MAX_TRANSMITTED_IMAGES = 21


def picture_scope_inventory(page, prepared, config):
    """Plan measured candidates without deciding that an image has no sentence.

    Native wording, every detector table, chart requirements and source-backed
    native text panels are protected. Geometry establishes ownership of visual
    probes only; it never makes native text a picture or certifies text absence.
    """
    def rect(box):
        return fitz.Rect(tuple(box[k] for k in ("x0", "y0", "x1", "y1")))

    def box(value):
        return dict(zip(("x0", "y0", "x1", "y1"), value))

    def touches(first, second):
        return not (first & second).is_empty

    regions = prepared.get("source_regions", [])
    by_id = {r["region_id"]: r for r in regions}
    native = [(r["region_id"], rect(r["bbox"])) for r in regions if r.get("kind") == "native_line" and r.get("bbox")]
    protected = [(identity, bounds, "native_text") for identity,bounds in native]
    protected += [(t["table_id"], rect(t["bbox"]), "detected_table")
        for t in prepared.get("table_detection_candidates", []) if t.get("bbox")]
    protected += [(r["region_id"], rect(r["bbox"]), "native_table")
        for r in regions if r.get("kind") == "native_table" and r.get("bbox")]
    for requirement in prepared.get("visual_requirements", []):
        bounds = [rect(requirement["bbox"])] if requirement.get("bbox") else []
        bounds += [rect(by_id[identity]["bbox"]) for identity in requirement.get("source_region_ids", [])
            if identity in by_id and by_id[identity].get("bbox")]
        protected += [(requirement.get("requirement_id", "visual_requirement"), b, "required_chart_or_diagram") for b in bounds]
    # Source rectangles with actual native prose can contain vector quote marks
    # beyond a line's own rectangle. Protect that measured panel as a whole.
    page_area = max(page.rect.get_area(), 1)
    for index, drawing in enumerate(page.get_drawings()):
        panel = fitz.Rect(drawing["rect"]) & page.rect
        covered = [(identity, bounds) for identity,bounds in native if touches(panel, bounds)]
        fraction = sum((panel & bounds).get_area() for _,bounds in covered)/max(panel.get_area(), 1)
        prose_lines = sum(len(re.findall(r"\w+", by_id[identity].get("text", ""))) >= 4 for identity,_ in covered)
        if (drawing.get("fill") is not None and .015 < panel.get_area()/page_area < .7
            and fraction >= .08 and prose_lines >= 3):
            protected.extend((identity, panel, "native_text_panel") for identity,_ in covered)
    images = [r for r in regions if r.get("kind") == "embedded_image" and r.get("bbox")]
    views = {image.get("region_id"): image for image in prepared.get("source_images", []) if image.get("kind") == "embedded_image_crop"}
    candidates = []
    for region in images:
        bounds = rect(region["bbox"]) & page.rect
        if bounds.is_empty:
            continue
        scan = (len(images) == 1 and bounds.get_area()/page_area >= .9
            and (not prepared.get("native_reliable") or len(prepared.get("native_text", "").strip()) < config.min_native_characters))
        covered = [(identity, native_box) for identity,native_box in native if touches(bounds, native_box)]
        fraction = sum((bounds & native_box).get_area() for _,native_box in covered)/max(bounds.get_area(), 1)
        prose_lines = sum(len(re.findall(r"\w+", by_id[identity].get("text", ""))) >= 4 for identity,_ in covered)
        native_panel = False
        if fraction >= .08 and prose_lines >= 3:
            profile = _visible_pixel_profile(page, bounds, config.max_detail_pixels)
            native_panel = profile["dominant_quantized_color_fraction"] >= .55
        image = views.get(region["region_id"], {})
        candidates.append({"picture_region_id": region["region_id"], "bbox": box(bounds),
            "source_image_ref": image.get("ref"), "source_image_sha256": image.get("sha256"),
            "candidate_kind": "document_scan" if scan or native_panel else "picture",
            "owned_region_ids": [] if scan or native_panel else [region["region_id"]],
            "protected_region_ids": [region["region_id"]] if scan or native_panel else [],
            "protection_reasons": (["whole_page_weak_native_scan_candidate"] if scan else [])+
                (["native_document_text_panel"] if native_panel else []),
            "geometry_basis": "Measured embedded-image bounds rendered from the visible PDF composite",
            "crop_status": "ready" if image else "unavailable"})
    grouping = plan_vector_groups(page, {**prepared, "picture_scope_candidates": candidates})
    compact_by_id = {r["region_id"]:r for r in (prepared.get("visual_coverage") or {}).get("regions", [])
        if r.get("kind") == "compact_vector_mark"}
    for index, group in enumerate(grouping["groups"], 1):
        bounds = rect(group["bbox"])
        if any(rect(candidate["bbox"]).contains(bounds) for candidate in candidates):
            continue
        identities = [identity for identity in group["compact_region_ids"]
            if not any(touches(rect(compact_by_id[identity]["source_bbox"]),protected_box)
                for _,protected_box,_ in protected)]
        candidates.append({"picture_region_id": f"PIC{index:04d}", "bbox": group["bbox"],
            "source_image_ref": None, "source_image_sha256": None, "candidate_kind": "vector_graphic",
            "owned_region_ids": identities, "protected_region_ids": [], "protection_reasons": [],
            "geometry_basis": "Transitive component of complete measured source margin paths; no native/table/chart/scan overlap",
            "measured_vector_group": {"version":grouping["version"], "group_id":group["group_id"],
                "slot":group["slot"], "member_geometry_sha256":group["member_geometry_sha256"],
                "source_paths":group["members"], "limits":grouping["limits"],
                "verified_compact_region_ids":identities,
                "unverified_compact_region_ids":group["unverified_compact_region_ids"],
                "text_absence_certified":False, "semantic_classification_inferred":False,
                "source_geometry_only":True},
            "crop_status": "planned"})
    for candidate in candidates:
        bounds = rect(candidate["bbox"])
        for identity, protected_box, reason in protected:
            if touches(bounds, protected_box):
                if identity in by_id:
                    candidate["protected_region_ids"].append(identity)
                candidate["protection_reasons"].append(reason)
    # A visual occurrence belongs to at most one smallest measured candidate.
    # Never own a native line, a chart/table region, or an unassigned vector.
    visual = {r["region_id"]: r for r in regions if r.get("kind") in {"visual_region", "visual_probe", "visual_ocr_location"}}
    visual.update({r["region_id"]: r for r in (prepared.get("visual_coverage") or {}).get("regions", [])})
    for identity, region in visual.items():
        if any(identity in candidate["owned_region_ids"] for candidate in candidates):
            continue
        value = region.get("source_bbox", region.get("bbox"))
        if not value:
            continue
        bounds = rect(value)
        hits = [(identity, protected_box, reason) for identity,protected_box,reason in protected if touches(bounds, protected_box)]
        if region.get("kind") == "embedded_image_tile":
            parent = next((candidate for candidate in candidates if candidate["picture_region_id"] == region.get("source_region_id")
                and candidate["candidate_kind"] == "picture" and rect(candidate["bbox"]).contains(bounds)), None)
            # Scope only the fallible OCR expectation from an explicit picture
            # parent. Native overlays remain independent mandatory source text;
            # this never owns their native IDs, native-overlapping OCR locations,
            # compact paths, or any chart/table source region.
            if parent is None or any(reason not in {"native_text", "native_text_panel"} for _,_,reason in hits):
                continue
            parent.setdefault("owned_parent_tile_evidence", []).append({"region_id": identity,
                "explicit_parent_picture_region_id": parent["picture_region_id"],
                "rule_version": "explicit-parent-picture-ocr-tile-v1",
                "native_overlay_region_ids": sorted({rid for rid,_,reason in hits if reason == "native_text"}),
                "chart_or_table_intersections": 0, "native_content_removed": False, "ocr_absence_certified": False,
                "exclusion_requires_negative_picture_assessment": True,
                "basis": "Measured parent picture owns only its fallible photo OCR tile; native content and its location/order checks remain mandatory"})
            owners = [parent]
        elif hits:
            continue
        else:
            owners = [candidate for candidate in candidates if candidate["candidate_kind"] != "document_scan" and rect(candidate["bbox"]).contains(bounds)
                and (candidate["candidate_kind"] != "vector_graphic" or region.get("kind") == "visual_ocr_location"
                    or identity in candidate["measured_vector_group"]["verified_compact_region_ids"])]
        owners.sort(key=lambda candidate: rect(candidate["bbox"]).get_area())
        if owners and (len(owners) == 1 or rect(owners[0]["bbox"]).get_area() < rect(owners[1]["bbox"]).get_area()-.001):
            owners[0]["owned_region_ids"].append(identity)
    for candidate in candidates:
        candidate["owned_region_ids"] = sorted(set(candidate["owned_region_ids"]))
        candidate["protected_region_ids"] = sorted(set(candidate["protected_region_ids"]))
        candidate["protection_reasons"] = sorted(set(candidate["protection_reasons"]))
    return candidates


def picture_scope_input_views(prepared, config):
    """Whole candidates precede detail tiles under one explicit image cap."""
    images = prepared.get("source_images", [])
    by_ref = {image["ref"]: image for image in images}
    selected, refs = [], set()

    def add(image):
        if image and image["ref"] not in refs and len(selected) < RULES4_MAX_TRANSMITTED_IMAGES:
            selected.append(image);refs.add(image["ref"])

    for image in images:
        if image["kind"] == "page": add(image)
    for candidate in prepared.get("picture_scope_candidates", []):
        add(by_ref.get(candidate.get("source_image_ref")))
    # Round-robin remaining views by smallest measured candidate containment.
    groups = {candidate["picture_region_id"]: [] for candidate in prepared.get("picture_scope_candidates", [])}
    groups["protected_or_unassigned"] = []
    candidates = prepared.get("picture_scope_candidates", [])
    for image in images:
        if image["ref"] in refs or not ((image["kind"] == "detail_crop" and config.send_detail_crops)
            or (image["kind"] == "visual_coverage_crop" and not image.get("detection_only", False))):
            continue
        bounds = fitz.Rect(tuple(image["bbox"][k] for k in ("x0", "y0", "x1", "y1")))
        owners = [candidate for candidate in candidates if fitz.Rect(tuple(candidate["bbox"][k] for k in ("x0", "y0", "x1", "y1"))).contains(bounds)]
        owner = min(owners, key=lambda c: (c["bbox"]["x1"]-c["bbox"]["x0"])*(c["bbox"]["y1"]-c["bbox"]["y0"])) if owners else None
        groups[owner["picture_region_id"] if owner else "protected_or_unassigned"].append(image)
    buckets = [groups["protected_or_unassigned"]]+[group for identity,group in groups.items() if identity != "protected_or_unassigned"]
    while any(buckets) and len(selected) < RULES4_MAX_TRANSMITTED_IMAGES:
        for group in buckets:
            if group: add(group.pop(0))
    eligible = [image for image in images if image["kind"] in {"page", "embedded_image_crop", "picture_scope_candidate_crop"}
        or (image["kind"] == "detail_crop" and config.send_detail_crops)
        or (image["kind"] == "visual_coverage_crop" and not image.get("detection_only", False))]
    selection_version = (prepared.get("picture_scope_preparation") or {}).get("version", PICTURE_SCOPE_INVENTORY_VERSION)
    return selected, {"version": selection_version, "maximum_transmitted_images": RULES4_MAX_TRANSMITTED_IMAGES,
        "selection_basis": "Page, one complete composite view per measured candidate, then round-robin details",
        "omitted_source_image_refs": [image["ref"] for image in eligible if image["ref"] not in refs],
        "candidate_views_not_transmitted": [c["picture_region_id"] for c in candidates if c.get("source_image_ref") not in refs]}


def ocr_preflight(config):
    if not config.ocr:
        return {"status": "disabled", "language": config.ocr_language, "tessdata": None, "files": {}}
    languages = config.ocr_language.split("+")
    if any(not re.fullmatch(r"[A-Za-z0-9_]+", lang) for lang in languages):
        return {"status": "unavailable", "language": config.ocr_language, "tessdata": None,
            "files": {}, "message": "OCR language codes must be names such as eng or eng+fra"}
    local = Path(__file__).parent / "tessdata"
    candidate = config.ocr_tessdata
    if not candidate and all((local / f"{lang}.traineddata").is_file() for lang in languages):
        candidate = str(local)
    try:
        folder = Path(fitz.get_tessdata(candidate)).expanduser().resolve()
        missing = [lang for lang in languages if not (folder / f"{lang}.traineddata").is_file()]
        if missing:
            raise ValueError("Missing OCR language data: " + ", ".join(missing))
        return {"status": "ready", "language": config.ocr_language, "tessdata": str(folder),
            "files": {lang: digest((folder / f"{lang}.traineddata").read_bytes()) for lang in languages},
            "basis": "Language files available; actual OCR calls confirm engine operation"}
    except Exception as exc:
        return {"status": "unavailable", "language": config.ocr_language, "tessdata": None, "files": {},
            "message": str(exc) + ". Configure the content benchmark OCR data folder; image fallback remains available."}


def table_candidate(table, index):
    rows = table.extract()
    notes = []
    if rows and any(all(not str(v or "").strip() for v in row) for row in rows):
        notes.append("Detected grid includes an entirely empty row; topology unverified")
    empty_columns = [c for c in range(table.col_count) if all(not str(row[c] or "").strip() for row in rows)]
    if empty_columns:
        notes.append(f"Detected columns {empty_columns} contain no text and may be false subdivisions or merged cells")
    return {"table_id": f"T{index:04d}", "bbox": dict(zip(("x0", "y0", "x1", "y1"), table.bbox)),
        "row_count": table.row_count, "column_count": table.col_count, "rows": rows,
        "cell_boxes": [dict(zip(("x0", "y0", "x1", "y1"), c)) if c is not None else None for c in table.cells],
        "structure_supplied": not notes, "confidence": "candidate" if not notes else "uncertain",
        "uncertainty_notes": notes}


def _visible_pixel_profile(page, box, limit):
    """A bounded composite thumbnail for planning, never text recognition."""
    scale = min(128/max(box.width, box.height), math.sqrt(min(limit, 16384)/max(box.get_area(), 1)))*.99
    pixmap = page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=box, alpha=False)
    image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
    image.thumbnail((128, 128))
    if image.width*image.height > limit:
        ratio = math.sqrt(limit/(image.width*image.height))
        width, height = max(1, int(image.width*ratio)), max(1, int(image.height*ratio))
        while width*height > limit:
            if width >= height:
                width -= 1
            else:
                height -= 1
        image = image.resize((width, height))
    pixels = list(image.get_flattened_data() if hasattr(image, "get_flattened_data") else image.getdata())
    palette = Counter(tuple(c//32 for c in value) for value in pixels)
    return {"sample_pixels": len(pixels), "distinct_rgb_colors": len(set(pixels)),
        "dominant_quantized_color_fraction": max(palette.values())/max(len(pixels), 1),
        "basis": "Visible PDF composite thumbnail; coarse color variation only, not a photo/text classification certificate"}


def _source_photo_subtiles(page, prepared, config):
    """Prioritize unknown raster detail using pixels and measured source bounds.

    No expected word, object, document identity or reference location is used.
    Later flat native-text image panels are a planning occlusion hint. Crops are
    rendered from the visible page, so hidden underlying pixels never surface.
    """
    diagnostic = {"version": PHOTO_DETAIL_VERSION, "status": "no_candidates", "max_subtiles_per_image": MAX_PHOTO_SUBTILES,
        "images": [], "errors": [], "text_presence_certified": False, "fidelity_certified": False}
    images = [r for r in prepared.get("source_regions", []) if r.get("kind") == "embedded_image"]
    native = [fitz.Rect(tuple(r["bbox"][k] for k in ("x0","y0","x1","y1")))
        for r in prepared.get("source_regions", []) if r.get("kind") == "native_line" and r.get("bbox")]
    page_area = max(page.rect.get_area(), 1)
    profiles, plans = [], []
    for index, region in enumerate(images):
        box = fitz.Rect(tuple(region["bbox"][k] for k in ("x0","y0","x1","y1"))) & page.rect
        if box.is_empty:
            continue
        try:
            profile = _visible_pixel_profile(page, box, config.max_detail_pixels)
            fraction = min(sum((box & line).get_area() for line in native)/max(box.get_area(), 1), 1)
            flat_panel = (profile["dominant_quantized_color_fraction"] >= .55 and fraction >= .08)
            record = {"region_id": region["region_id"], "source_bbox": dict(zip(("x0","y0","x1","y1"), box)),
                "native_line_area_fraction_heuristic": fraction, "flat_native_panel_candidate": flat_panel, **profile}
            diagnostic["images"].append(record)
            profiles.append((index, region, box, record))
        except Exception as exc:
            diagnostic["errors"].append({"region_id": region["region_id"], "stage": "visible_pixel_profile", "message": str(exc)})
    for index, region, box, profile in profiles:
        scan = (len(images) == 1 and box.get_area()/page_area >= .9 and
            (len(prepared.get("native_text", "")) < config.min_native_characters or prepared.get("ocr_status") == "full"))
        if (scan or not prepared.get("native_reliable") or box.get_area()/page_area <= .20 or
                profile["flat_native_panel_candidate"] or profile["distinct_rgb_colors"] < 64 or
                profile["dominant_quantized_color_fraction"] >= .55):
            profile["subtile_status"] = "not_prioritized_scan_or_low_variation_or_native_panel"
            continue
        pieces = [box]
        occluders = [(r["region_id"], b) for order,r,b,p in profiles if order > index and p["flat_native_panel_candidate"]]
        for _, panel in occluders:
            remaining = []
            for piece in pieces:
                overlap = piece & panel
                if overlap.is_empty:
                    remaining.append(piece)
                    continue
                for candidate in ((piece.x0,piece.y0,piece.x1,overlap.y0),
                    (piece.x0,overlap.y1,piece.x1,piece.y1),
                    (piece.x0,overlap.y0,overlap.x0,overlap.y1),
                    (overlap.x1,overlap.y0,piece.x1,overlap.y1)):
                    rect = fitz.Rect(candidate)
                    if not rect.is_empty:
                        remaining.append(rect)
            pieces = remaining
        if not pieces:
            profile["subtile_status"] = "no_remaining_rectangular_source_partition"
            continue
        focus = max(pieces, key=lambda r: r.get_area())
        if focus.get_area()/page_area < .08 or any(fitz.Rect(tuple(t["bbox"][k] for k in ("x0","y0","x1","y1"))).contains(focus)
            for t in prepared.get("table_detection_candidates", [])):
            profile["subtile_status"] = "remaining_partition_small_or_inside_table"
            continue
        columns, rows = (3,2) if focus.width >= focus.height else (2,3)
        dx, dy = focus.width/columns, focus.height/rows
        tiles = [fitz.Rect(focus.x0+c*dx-dx*.06, focus.y0+r*dy-dy*.06,
            focus.x0+(c+1)*dx+dx*.06, focus.y0+(r+1)*dy+dy*.06) & focus
            for r in range(rows) for c in range(columns)]
        # Center then farthest remaining positions provides a balanced prefix
        # when table crops or a small configured cap truncate the six-tile grid.
        ordered = []
        while tiles:
            def score(tile):
                x,y = (tile.x0+tile.x1)/2, (tile.y0+tile.y1)/2
                if not ordered:
                    return -math.hypot(x-(focus.x0+focus.x1)/2, y-(focus.y0+focus.y1)/2)
                return min(math.hypot(x-(p.x0+p.x1)/2, y-(p.y0+p.y1)/2) for p in ordered)
            chosen = max(tiles, key=score)
            tiles.remove(chosen)
            ordered.append(chosen)
        profile.update(subtile_status="prioritized_unknown_raster_detail",
            focused_bbox=dict(zip(("x0","y0","x1","y1"), focus)),
            later_native_panel_region_ids=[identity for identity,panel in occluders if not (box & panel).is_empty],
            planned_subtile_count=len(ordered))
        plans.extend((92-rank*.1, tile, "visible_photo_subtile") for rank,tile in enumerate(ordered))
    if plans:
        diagnostic["status"] = "planned"
    return plans, diagnostic


def detail_regions(page, prepared, config):
    """Fixed PDF-coordinate views shared by every model, including vector figures."""
    if not config.send_detail_crops or config.max_detail_crops == 0:
        return []
    candidates = []
    page_area = max(page.rect.get_area(), 1)
    def rect(box):
        return fitz.Rect(tuple(box[k] for k in ("x0", "y0", "x1", "y1")))

    table_boxes = [rect(t["bbox"]) for t in prepared.get("table_detection_candidates", [])]

    def add(box, priority, reason):
        box = fitz.Rect(box) & page.rect
        if not box.is_empty and box.get_area() >= 20:
            candidates.append((priority, box, reason))

    for box in table_boxes:
        add(box + (-4, -4, 4, 4), 100, "table")
        if box.get_area()/page_area > .20:
            middle = (box.y0+box.y1)/2
            overlap = box.height*.025
            add((box.x0-4, box.y0-4, box.x1+4, middle+overlap), 95, "large_table_detail")
            add((box.x0-4, middle-overlap, box.x1+4, box.y1+4), 95, "large_table_detail")
    figures = [rect(r["bbox"]) for r in prepared["source_regions"] if r["kind"] == "embedded_image"]
    # Filled background boxes can also bound a vector diagram. Ignore page backgrounds
    # and table-contained artwork; never derive glyph coordinates from image pixels.
    for drawing in page.get_drawings():
        box = fitz.Rect(drawing["rect"])
        if .015 < box.get_area()/page_area < .70 and not any(t.contains(box) for t in table_boxes):
            figures.append(box)
    figures.sort(key=lambda b: b.get_area(), reverse=True)
    selected_figures = []
    for box in figures:
        if any(big.contains(box) and box.get_area()/page_area > .02 for big in selected_figures):
            continue
        selected_figures.append(box)
        ratio = box.get_area()/page_area
        if ratio < .90:
            add(box + (-3, -3, 3, 3), 80 if ratio < .02 else 65, "figure_or_logo")
        if ratio > .20:
            # Four overlapping close-ups preserve small labels on large photos/scans.
            mx, my = (box.x0+box.x1)/2, (box.y0+box.y1)/2
            dx, dy = box.width*.025, box.height*.025
            for tile in ((box.x0, box.y0, mx+dx, my+dy), (mx-dx, box.y0, box.x1, my+dy),
                (box.x0, my-dy, mx+dx, box.y1), (mx-dx, my-dy, box.x1, box.y1)):
                add(tile, 90, "large_figure_detail")
    tiny = [r for r in prepared["source_regions"] if r["kind"] == "native_line" and r.get("font_size", 99) < 8
        and not (prepared.get("native_reliable") and r.get("role") in {"header", "footer"})]
    groups = []
    for region in sorted(tiny, key=lambda r: r["bbox"]["y0"]):
        box = rect(region["bbox"])
        if groups and box.y0-groups[-1].y1 < 12:
            groups[-1] |= box
        else:
            groups.append(box)
    for box in groups:
        if not any(t.contains(box) for t in table_boxes):
            add(box + (-4, -4, 4, 4), 80, "small_native_text")
    if getattr(config, "content_rules_version", 1) >= 2 and getattr(config, "visual_content_policy", "all_content") == "text_and_chart_tables":
        photo_plans, prepared["detail_planning"] = _source_photo_subtiles(page, prepared, config)
        for priority, box, reason in photo_plans:
            add(box, priority, reason)
    unique = []
    for priority, box, reason in sorted(candidates, key=lambda item: (-item[0], item[1].y0, item[1].x0)):
        if any((box & prev[0]).get_area()/max((box | prev[0]).get_area(), 1) > .92 for prev in unique):
            continue
        unique.append((box, reason))
    return unique[:config.max_detail_crops]


def detail_render_config(config):
    return replace(config, render_dpi=config.detail_dpi, max_render_pixels=config.max_detail_pixels)
