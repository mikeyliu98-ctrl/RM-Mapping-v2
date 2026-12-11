"""Deterministic groups of complete measured source paths for crop preparation.

The planner never decides whether a group is a logo, meaningful diagram,
sentence, or text-free artwork. Geometry permits source crop preparation only;
exclusion still requires the separately validated picture-scope assessment.
"""
from collections import defaultdict
from copy import deepcopy
import math
import re

import pymupdf as fitz

from .storage import digest

VERSION = "measured-margin-vector-components-v1"
LIMITS = {"maximum_source_drawings": 2000, "maximum_neighbors_gap_points": 8,
    "minimum_component_paths": 3, "maximum_component_paths": 512,
    "maximum_groups": 12,
    "header": {"maximum_y_fraction": .10, "maximum_width_fraction": .65,
        "maximum_height_fraction": .10, "maximum_area_fraction": .065},
    "footer": {"minimum_y_fraction": .72, "maximum_width_fraction": .28,
        "maximum_height_fraction": .12, "maximum_area_fraction": .035}}
PROTECTED_ROLES = {"table_title", "table_caption", "diagram_title", "chart_title", "figure_title",
    "box_title", "box_heading", "quote_attribution", "pullquote_attribution"}


def _rect(value):
    values = [value[k] for k in ("x0", "y0", "x1", "y1")] if isinstance(value, dict) else list(value)
    if len(values) != 4 or not all(type(x) in (int, float) and math.isfinite(x) for x in values):
        raise ValueError("Invalid measured source geometry")
    result = fitz.Rect(values)
    if result.is_empty or result.is_infinite:
        raise ValueError("Empty measured source geometry")
    return result


def _box(value):
    return dict(zip(("x0", "y0", "x1", "y1"), map(float, value)))


def _touches(a, b):
    return not (a & b).is_empty


def _protected(page, prepared, drawings):
    regions = prepared.get("source_regions", [])
    by_id = {r["region_id"]: r for r in regions}
    protected = [{"region_id":r["region_id"], "bbox":r["bbox"], "reason":"native_or_source_role"}
        for r in regions if r.get("bbox") and (r.get("kind") in {"native_line", "native_table"} or r.get("role") in PROTECTED_ROLES)]
    protected += [{"region_id":t["table_id"], "bbox":t["bbox"], "reason":"every_detected_table"}
        for t in prepared.get("table_detection_candidates", []) if t.get("bbox")]
    protected += [{"region_id":c["picture_region_id"], "bbox":c["bbox"], "reason":"document_scan"}
        for c in prepared.get("picture_scope_candidates", []) if c.get("candidate_kind") == "document_scan" and c.get("bbox")]
    requirements = prepared.get("visual_requirements", [])
    if isinstance(requirements, dict):
        requirements = requirements.get("requirements", [])
    for requirement in requirements:
        if requirement.get("bbox"):
            protected.append({"region_id":requirement.get("requirement_id"), "bbox":requirement["bbox"], "reason":"required_chart_or_diagram"})
        for identity in requirement.get("source_region_ids", []):
            if identity in by_id and by_id[identity].get("bbox"):
                protected.append({"region_id":identity, "bbox":by_id[identity]["bbox"], "reason":"required_chart_or_diagram"})
    native = [r for r in regions if r.get("kind") == "native_line" and r.get("bbox")]
    for index, drawing in enumerate(drawings):
        panel = fitz.Rect(drawing["rect"]) & page.rect
        if panel.is_empty or drawing.get("fill") is None or not .015 < panel.get_area()/page.rect.get_area() < .7:
            continue
        covered = [r for r in native if _touches(panel, _rect(r["bbox"]))]
        occupied = sum((panel & _rect(r["bbox"])).get_area() for r in covered)/panel.get_area()
        prose = sum(len(re.findall(r"\w+",r.get("text", ""))) >= 4 for r in covered)
        if occupied >= .08 and prose >= 3:
            protected.append({"region_id":f"SOURCE-PANEL-{index}", "bbox":_box(panel), "reason":"source_native_prose_panel"})
    return protected


def connected_components(members, gap_points=8):
    """Transitive closure is independent of input/y-sort order, including bridges."""
    ordered = sorted(deepcopy(members), key=lambda r:r["drawing_index"])
    if len({r["drawing_index"] for r in ordered}) != len(ordered):
        raise ValueError("Duplicate source path identity")
    if type(gap_points) not in (int,float) or not math.isfinite(gap_points) or not 0 <= gap_points <= 8:
        raise ValueError("Component proximity exceeds the bounded eight-point source planner")
    parents = list(range(len(ordered)))

    def find(index):
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    for i, a in enumerate(ordered):
        aa = _rect(a["visible_bbox"])
        for j in range(i):
            bb = _rect(ordered[j]["visible_bbox"])
            dx = max(0,aa.x0-bb.x1,bb.x0-aa.x1)
            dy = max(0,aa.y0-bb.y1,bb.y0-aa.y1)
            if math.hypot(dx,dy) <= gap_points:
                parents[find(i)] = find(j)
    groups = defaultdict(list)
    for i, member in enumerate(ordered):
        groups[find(i)].append(member)
    return sorted(groups.values(), key=lambda group:tuple(r["drawing_index"] for r in group))


def plan_vector_groups(page, prepared, *, source_pdf_sha256=None):
    """Return measured crop proposals and rejections without semantic decisions."""
    if page.rotation != 0 or prepared.get("pdf_page_number") != page.number+1:
        raise ValueError("Measured page identity/rotation is unsupported")
    if (abs(prepared.get("width_points",page.rect.width)-page.rect.width) > .01 or
            abs(prepared.get("height_points",page.rect.height)-page.rect.height) > .01):
        raise ValueError("Prepared source dimensions differ from the PDF")
    drawings = page.get_drawings()
    if len(drawings) > LIMITS["maximum_source_drawings"]:
        raise ValueError("Source drawing count exceeds bounded source planner")
    protected = _protected(page,prepared,drawings)
    protected_rects = [_rect(r["bbox"]) for r in protected]
    proposals, rejections = [], []
    for slot in ("header", "footer"):
        limits, members = LIMITS[slot], []
        for index, drawing in enumerate(drawings):
            original = fitz.Rect(drawing["rect"])
            visible = original & page.rect
            if (visible.is_empty or drawing.get("fill") is None or drawing.get("fill_opacity",1) <= 0 or
                    visible.width > page.rect.width*limits["maximum_width_fraction"] or
                    visible.height > page.rect.height*limits["maximum_height_fraction"] or
                    visible.get_area() > page.rect.get_area()*limits["maximum_area_fraction"]):
                continue
            if ((slot == "header" and visible.y1 > page.rect.height*limits["maximum_y_fraction"]) or
                    (slot == "footer" and visible.y0 < page.rect.height*limits["minimum_y_fraction"])):
                continue
            if any(_touches(visible,box) for box in protected_rects):
                rejections.append({"slot":slot,"drawing_indices":[index],"reason":"protected_source_intersection"})
                continue
            # Include tiny letters and simple rectangles omitted by the OCR-probe
            # planner, but preserve every complete path as an indivisible member.
            members.append({"drawing_index":index,"paint_sequence_number":drawing.get("seqno"),
                "original_path_bbox":_box(original),"visible_bbox":_box(visible),
                "source_path_clipped_by_page_bounds":not page.rect.contains(original),
                "primitive_types":sorted({item[0] for item in drawing["items"]}),
                "item_count":len(drawing["items"]),"fill":list(drawing["fill"]),
                "fill_opacity":drawing.get("fill_opacity")})
        for component in connected_components(members,LIMITS["maximum_neighbors_gap_points"]):
            bounds = _rect(component[0]["visible_bbox"])
            for member in component[1:]:
                bounds |= _rect(member["visible_bbox"])
            reason = None
            if not LIMITS["minimum_component_paths"] <= len(component) <= LIMITS["maximum_component_paths"]:
                reason = "component_path_count"
            elif (bounds.width > page.rect.width*limits["maximum_width_fraction"] or
                    bounds.height > page.rect.height*limits["maximum_height_fraction"] or
                    bounds.get_area() > page.rect.get_area()*limits["maximum_area_fraction"]):
                reason = "whole_component_cap_no_truncation"
            elif any(_touches(bounds,box) for box in protected_rects):
                reason = "component_union_crosses_protected_source"
            if reason:
                rejections.append({"slot":slot,"drawing_indices":[r["drawing_index"] for r in component],"reason":reason})
                continue
            indices = {r["drawing_index"] for r in component}
            measured = {r["drawing_index"]:r for r in component}
            compact, rejected_compact = [], []
            for region in (prepared.get("visual_coverage") or {}).get("regions", []):
                index = region.get("source_drawing_index")
                if region.get("kind") != "compact_vector_mark" or type(index) is not int or index not in indices:
                    continue
                try:
                    source_bounds = _rect(region["source_bbox"])
                    measured_bounds = _rect(measured[index]["visible_bbox"])
                    valid = (all(abs(a-b) <= .001 for a,b in zip(source_bounds,measured_bounds)) and
                        bounds.contains(source_bounds))
                except (KeyError,TypeError,ValueError):
                    valid = False
                if valid:
                    compact.append(region)
                else:
                    rejected_compact.append(region.get("region_id"))
            membership = {"actual_pdf_page_number":page.number+1,"slot":slot,"bbox":_box(bounds),"members":component}
            proposals.append({"group_id":"MVG-"+digest(membership)[:20],**membership,
                "member_geometry_sha256":digest(component),"compact_region_ids":[r["region_id"] for r in compact],
                "unverified_compact_region_ids":rejected_compact,
                "owned_region_ids":[],"classification":None,"exclusion_allowed":False,
                "crop_includes_padded_probe_context":False,
                "requires_fresh_source_crop_and_assessment":True})
    proposals.sort(key=lambda r:(r["bbox"]["y0"],r["bbox"]["x0"],r["group_id"]))
    if len(proposals) > LIMITS["maximum_groups"]:
        raise ValueError("Proposed group count exceeds bounded source planner")
    return {"version":VERSION,"actual_pdf_page_number":page.number+1,
        "source_pdf_sha256":source_pdf_sha256,"prepared_page_sha256":prepared.get("prepared_page_sha256"),
        "limits":deepcopy(LIMITS),"groups":proposals,"protected_geometry":protected,"rejections":rejections,
        "source_geometry_only":True,"output_text_changed":False,"exclusion_allowed":False,
        "human_reviewed":False,"fidelity_certified":False,"text_absence_certified":False}
