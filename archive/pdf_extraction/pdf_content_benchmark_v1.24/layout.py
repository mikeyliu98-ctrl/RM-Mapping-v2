"""Source geometry partitions columns into bands; inference remains review evidence."""
from copy import deepcopy
import re
from statistics import median

import pymupdf as fitz

VERSION = "content-bands-v3"


def _rect(box):
    return fitz.Rect(tuple(box[k] for k in ("x0", "y0", "x1", "y1"))) if isinstance(box, dict) else fitz.Rect(box)


def _box(rect):
    return dict(zip(("x0", "y0", "x1", "y1"), rect))


def _columns(lines, width, height, tables):
    body = [l for l in lines if height*.10 < l["rect"].y0 < height*.95
        and not any(t.contains((l["rect"].tl+l["rect"].br)/2) for t in tables)]
    clusters = []
    for line in sorted(body, key=lambda l: l["rect"].x0):
        x = line["rect"].x0
        if clusters and abs(x-median(l["rect"].x0 for l in clusters[-1])) <= 20:
            clusters[-1].append(line)
        else:
            clusters.append([line])
    pairs = []
    for i, left in enumerate(clusters):
        for right in clusters[i+1:]:
            lx, rx = median(l["rect"].x0 for l in left), median(l["rect"].x0 for l in right)
            overlap = sum(any(abs(a["rect"].y0-b["rect"].y0) < 15 for b in right) for a in left)
            ends = [l["rect"].x1 for l in left if l["rect"].x1 < rx-2]
            if min(len(left), len(right)) >= 3 and rx-lx > width*.18 and overlap >= 3 and ends:
                pairs.append((min(len(left), len(right))*overlap, lx, rx, (max(ends)+rx)/2))
    best = max(pairs, default=None, key=lambda p: p[0])
    return {"version": VERSION, "multi_column": bool(best), "left_column_start": best[1] if best else None,
        "right_column_start": best[2] if best else None, "gutter_x": best[3] if best else None}


def _separators(lines, layout, width, height, candidates):
    """Only actual wide source objects divide columns; a one-column photo does not."""
    if not layout.get("multi_column") or layout.get("gutter_x") is None:
        return []
    lx, rx, gutter = (layout[k] for k in ("left_column_start", "right_column_start", "gutter_x"))
    boxes = []
    for rect, kind, basis in candidates:
        if kind == "spanning_figure" and rect.get_area()/max(width*height, 1) >= .90:
            continue
        if rect.x0 <= lx+20 and rect.x1 >= rx+20 and rect.width >= width*.65 and rect.height >= 20:
            boxes.append((rect, kind, basis))
    sizes = [l["font_size"] for l in lines if l.get("font_size") and height*.1 < l["rect"].y0 < height*.95]
    size = median(sizes) if sizes else 10
    for line in lines:
        rect = line["rect"]
        if line.get("role") in {"header", "footer"} or rect.y0 < height*.08 or rect.y0 > height*.95:
            continue
        if (rect.x0 <= lx+20 and rect.x1 >= rx+20) or (line.get("font_size", 0) > size*1.4 and rect.x0 < gutter < rect.x1):
            boxes.append((rect, "spanning", "native text spans inferred columns"))
    # Large encompassing figures/tables own contained headings. Merge overlapping
    # separators, but never create a band from merely nearby one-column objects.
    output = []
    for rect, kind, basis in sorted(boxes, key=lambda b: (-b[0].get_area(), b[0].y0)):
        if any(big.contains(rect) for big, _, _ in output):
            continue
        overlaps = [i for i, (big, _, _) in enumerate(output) if min(big.y1, rect.y1) > max(big.y0, rect.y0)]
        for i in reversed(overlaps):
            previous, old_kind, old_basis = output.pop(i)
            rect |= previous
            if old_kind != "spanning":
                kind = old_kind
            basis += "; " + old_basis
        output.append((rect, kind, basis))
    return sorted(output, key=lambda b: b[0].y0)


def _assign(lines, layout, separators, height):
    output = []
    gutter = layout.get("gutter_x")
    for line in lines:
        value = dict(line)
        rect = line["rect"]
        if line.get("role") == "header" or rect.y0 < height*.08:
            value.update(role="header", band=-1, column=None)
        elif line.get("role") == "footer" or rect.y0 > height*.95:
            value.update(role="footer", band=9999, column=None)
        else:
            middle = (rect.y0+rect.y1)/2
            preceding = sum(middle > b.y1 for b, _, _ in separators)
            inside = next(((i, kind) for i, (b, kind, _) in enumerate(separators) if b.y0 <= middle <= b.y1), None)
            if inside:
                value.update(role=inside[1], band=inside[0]*2+1, column=None)
            else:
                value.update(role="body", band=preceding*2,
                    column=int(rect.x0 >= gutter) if gutter is not None else None)
        output.append(value)
    _mark_body_continuations(output, layout, separators)
    _mark_footnotes(output, height)
    return output


def _mark_body_continuations(lines, layout, separators):
    """Reading bands need not include prose under a clipped/padded asset box.

    Keep original rectangles. A continuous, same-size, column-aligned source run
    crossing an object's edge supplies membership evidence; the object is not a
    model-generated union and its rectangle is never changed to fit output order.
    """
    outside = [l for l in lines if l.get("role") == "body" and l.get("font_size")
        and len(l.get("text", "")) > 20]
    sizes = sorted(l["font_size"] for l in outside)
    if not sizes:
        return
    size = sizes[len(sizes)//2]
    for index, (box, role, _) in enumerate(separators):
        if role == "table":
            continue
        for column, anchor in enumerate((layout.get("left_column_start"), layout.get("right_column_start"))):
            if anchor is None:
                continue
            aligned = sorted((l for l in lines if l.get("font_size") and abs(l["font_size"]-size) <= .5
                and abs(l["rect"].x0-anchor) <= 20 and len(l.get("text", "")) > 20
                and l.get("role") not in {"header", "footer"}), key=lambda l: l["rect"].y0)
            inside = [l for l in aligned if l.get("band") == index*2+1]
            before = [l for l in aligned if l.get("role") == "body" and l.get("band") == index*2]
            after = [l for l in aligned if l.get("role") == "body" and l.get("band") == index*2+2]
            for edge, outer, scan, band in (("top", before[-1:] , inside, index*2),
                ("bottom", after[:1], list(reversed(inside)), index*2+2)):
                if not outer:
                    continue
                previous = outer[0]
                for line in scan:
                    if line.get("band") != index*2+1:
                        break
                    gap = line["rect"].y0-previous["rect"].y1 if edge == "top" else previous["rect"].y0-line["rect"].y1
                    if gap < -.8 or gap > size*2:
                        break
                    line.update(role="body", band=band, column=column,
                        layout_band_note="Column-aligned native prose continues across the source object's "+edge+" edge; source bbox unchanged")
                    previous = line


def _mark_footnotes(lines, height):
    """Small numbered source footnotes belong after body text, not body columns."""
    sizes = [l["font_size"] for l in lines if l.get("font_size") and l.get("role") == "body"
        and len(l.get("text", "")) > 20]
    size = sorted(sizes)[len(sizes)//2] if sizes else None
    if size is None:
        return
    starts = [l for l in lines if l.get("role") == "body" and l.get("font_size", size) <= size*.85
        and l["rect"].y0 > height*.4 and re.match(r"^\s*[1-9]\d?\s*(?:[A-Z][a-z]|A\b)", l.get("text", ""))]
    for start in starts:
        following = sorted((l for l in lines if l.get("role") == "body" and l.get("band") == start["band"]
            and l.get("column") == start["column"] and l["rect"].y0 >= start["rect"].y0
            and abs(l["rect"].x0-start["rect"].x0) < 20), key=lambda l: l["rect"].y0)
        bottom = start["rect"].y0
        for line in following:
            if line.get("font_size", size) > size*.85 or line["rect"].y0-bottom > 20:
                break
            line.update(role="footnote", column=None)
            bottom = line["rect"].y1


def _order_key(line):
    return (line["band"], 2 if line.get("role") == "footnote" else (line["column"] if line["column"] is not None else 0),
        line["rect"].y0, line["rect"].x0)


def ordered_lines(page, textpage=None, table_boxes=()):
    lines = []
    for block in page.get_text("dict", textpage=textpage)["blocks"]:
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            value = "".join(s["text"] for s in line["spans"]).strip()
            if value:
                lines.append({"text": value, "rect": fitz.Rect(line["bbox"]),
                    "font_size": max(s["size"] for s in line["spans"])})
    tables = [fitz.Rect(b) for b in table_boxes]
    height, width = page.rect.height, page.rect.width
    layout = _columns(lines, width, height, tables)
    candidates = [(t, "table", "native table geometry") for t in tables]
    # Filled source backgrounds delimit composite portrait/quote and diagram bands.
    # Ignore strokes, tiny decorations and full-page backgrounds.
    try:
        for drawing in page.get_drawings():
            rect = fitz.Rect(drawing["rect"])
            if drawing.get("fill") is not None and .015 < rect.get_area()/max(width*height, 1) < .90:
                candidates.append((rect, "spanning_figure", "filled vector source geometry"))
        for item in page.get_image_info():
            rect = fitz.Rect(item["bbox"])
            if .015 < rect.get_area()/max(width*height, 1) < .90:
                candidates.append((rect, "spanning_figure", "embedded-image source geometry"))
    except Exception:
        # Optional visual geometry must not erase readable native lines.
        pass
    separators = _separators(lines, layout, width, height, candidates)
    output = sorted(_assign(lines, layout, separators, height), key=_order_key)
    for index, line in enumerate(output):
        line["reading_order"] = index
    layout.update(spanning_bands=[{"bbox": _box(rect), "role": kind, "basis": basis} for rect, kind, basis in separators],
        native_continuation_band_annotations=[{"text": l["text"], "bbox": _box(l["rect"]),
            "band": l["band"], "column": l["column"], "note": l["layout_band_note"]}
            for l in output if l.get("layout_band_note")],
        basis="Native positions and wide source figure/table geometry; heuristic requiring source review")
    return output, layout


def derived_layout(prepared):
    """Rebuild diagnostic bands from retained geometry on a copy, including v2 runs."""
    regions = deepcopy(prepared.get("source_regions", []))
    layout = deepcopy(prepared.get("layout", {}))
    width, height = prepared.get("width_points"), prepared.get("height_points")
    if not width or not height or layout.get("gutter_x") is None:
        return regions, {"version": VERSION, "basis": "Existing source columns; insufficient geometry to derive bands",
            "derived_from_version": layout.get("version"), "spanning_bands": []}
    lines = [{**r, "rect": _rect(r["bbox"])} for r in regions if r.get("kind") == "native_line" and r.get("bbox")]
    candidates = []
    uncertain_tables = [t for t in prepared.get("table_detection_candidates", []) if not t.get("structure_supplied", False)]

    def uncertain_grid(box):
        rect = _rect(box)
        return any((rect & _rect(t["bbox"])).get_area()/max(rect.get_area(), 1) > .90 for t in uncertain_tables)

    for band in layout.get("spanning_bands", []):
        if band.get("role") == "table" and uncertain_grid(band["bbox"]):
            continue
        candidates.append((_rect(band["bbox"]), band.get("role", "spanning_figure"), band.get("basis", "saved source band")))
    for region in regions:
        if region.get("bbox") and region.get("kind") in {"native_table", "embedded_image"}:
            if region["kind"] == "native_table" and uncertain_grid(region["bbox"]):
                continue
            candidates.append((_rect(region["bbox"]), "table" if region["kind"] == "native_table" else "spanning_figure",
                "retained source-region geometry"))
    for view in prepared.get("source_images", []):
        if view.get("bbox") and view.get("kind") == "detail_crop" and view.get("reason") in {"figure_or_logo", "table"}:
            if view["reason"] == "table" and uncertain_grid(view["bbox"]):
                continue
            candidates.append((_rect(view["bbox"]), "spanning_figure" if view["reason"] == "figure_or_logo" else "table",
                "retained source-object detail geometry"))
    # A detector may call a portrait/quote decoration a table. Its uncertain grid
    # cannot be trusted as a separator. A composite figure can instead be supported
    # by known image geometry opposite a distinct multi-line native quotation.
    sizes = sorted(l["font_size"] for l in lines if l.get("font_size") and l.get("role") not in {"header", "footer"}
        and len(l.get("text", "")) > 20)
    body_size = sizes[len(sizes)//2] if sizes else None
    for table in uncertain_tables:
        box = _rect(table["bbox"])
        decorative = [l for l in lines if body_size and l.get("font_size", body_size) >= body_size*1.15
            and l.get("role") not in {"header", "footer"} and box.contains((l["rect"].tl+l["rect"].br)/2)]
        images = [r for r in regions if r.get("kind") == "embedded_image" and r.get("bbox")
            and box.contains((_rect(r["bbox"]).tl+_rect(r["bbox"]).br)/2)]
        text_columns = {int(l["rect"].x0 >= layout["gutter_x"]) for l in decorative}
        image_columns = {int((_rect(r["bbox"]).x0+_rect(r["bbox"]).x1)/2 >= layout["gutter_x"]) for r in images}
        if images and len(decorative) >= 3 and any(a != b for a in text_columns for b in image_columns):
            union = fitz.Rect(decorative[0]["rect"])
            for item in decorative[1:]:
                union |= item["rect"]
            for item in images:
                union |= _rect(item["bbox"])
            candidates.append((union, "spanning_figure", "Known image/native typography composite; uncertain detector grid not trusted"))
    separators = _separators(lines, layout, width, height, candidates)
    positioned = _assign([{**r, "rect": _rect(r["bbox"])} for r in regions if r.get("bbox")], layout, separators, height)
    by_id = {r["region_id"]: r for r in positioned if r.get("region_id")}
    for region in regions:
        match = by_id.get(region.get("region_id"))
        if match:
            region.update({k: match[k] for k in ("role", "band", "column")})
    return regions, {**layout, "version": VERSION, "derived_from_version": layout.get("version"),
        "spanning_bands": [{"bbox": _box(rect), "role": kind, "basis": basis} for rect, kind, basis in separators],
        "native_continuation_band_annotations": [{"region_id": r.get("region_id"), "text": r.get("text"),
            "bbox": _box(r["rect"]), "band": r["band"], "column": r["column"], "note": r["layout_band_note"]}
            for r in positioned if r.get("layout_band_note")],
        "basis": "Diagnostic bands rebuilt from retained source geometry; original preparation unchanged"}


def reading_order(page, textpage=None, table_boxes=()):
    lines, layout = ordered_lines(page, textpage, table_boxes)
    return "\n".join(l["text"] for l in lines), layout["multi_column"]
