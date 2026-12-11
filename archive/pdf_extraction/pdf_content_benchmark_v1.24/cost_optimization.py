"""Versioned, opt-in cost controls; comparison experiments retain their inputs."""

from copy import deepcopy
from dataclasses import asdict, dataclass, replace
import re
from statistics import median

from .audit import audit_page, word_counts, _overlay_lines
from .schemas import PageExtraction
from .storage import digest

VERSION = "efficient-content-v1"


@dataclass(frozen=True)
class OptimizationConfiguration:
    native_first: bool = True
    selective_images: bool = True
    shared_prefix_cache: bool = True

    def __post_init__(self):
        if any(type(value) is not bool for value in asdict(self).values()):
            raise ValueError("Optimization settings must be boolean")

    def snapshot(self):
        return {"version": VERSION, **asdict(self), "extraction_passes": 1, "targeted_audit": True}

    @classmethod
    def from_snapshot(cls, value):
        if value.get("version") != VERSION or value.get("extraction_passes") != 1 or value.get("targeted_audit") is not True:
            raise ValueError("Unsupported efficient extraction configuration")
        return cls(**{key: value[key] for key in cls.__dataclass_fields__})


def supports_explicit_cache(model_id):
    # Only families whose current documented API supports explicit breakpoints.
    return bool(re.match(r"^gpt-(?:6(?:[.-]|$)|5\.6(?:[.-]|$))", model_id))


def cache_parameters(parameters, model_id, enabled):
    return replace(parameters, cache_strategy="shared_prefix") if enabled and supports_explicit_cache(model_id) else parameters


def select_image_views(page, original):
    """Omit only views wholly covered at equal or higher measured pixel density.

    Keep the full-page orientation view and every picture-scope contract view.
    Do not infer picture eligibility or discard a crop merely because OCR failed.
    Missing pixel measurements keep the original view. Source pixels are untouched.
    """
    mandatory = {candidate.get("source_image_ref") for candidate in page.get("picture_scope_candidates", [])}
    selected = [view for view in original if view["kind"] == "page" or view["ref"] in mandatory]
    omitted = []

    def density(view):
        box = view.get("bbox") or {}
        try:
            return min(view["pixel_width"] / (box["x1"]-box["x0"]),
                       view["pixel_height"] / (box["y1"]-box["y0"]))
        except (KeyError, ZeroDivisionError):
            return None

    def covers(outer, inner):
        a, b = outer.get("bbox"), inner.get("bbox")
        da, db = density(outer), density(inner)
        return bool(a and b and da and db and da >= db * .999 and
            a["x0"] <= b["x0"] and a["y0"] <= b["y0"] and a["x1"] >= b["x1"] and a["y1"] >= b["y1"])

    pending = [view for view in original if view not in selected]
    pending.sort(key=lambda view: (-(density(view) or 0),
        -((view.get("bbox", {}).get("x1", 0)-view.get("bbox", {}).get("x0", 0))*
          (view.get("bbox", {}).get("y1", 0)-view.get("bbox", {}).get("y0", 0))), view["ref"]))
    for view in pending:
        covering = next((other for other in selected if covers(other, view)), None)
        if covering:
            omitted.append({"ref": view["ref"], "covered_by": covering["ref"],
                "reason": "Whole source rectangle covered at equal or higher measured pixel density"})
        else:
            selected.append(view)
    refs = {view["ref"] for view in selected}
    return [view for view in original if view["ref"] in refs], {
        "version": "measured-image-view-selection-v1", "original_views": len(original),
        "selected_views": len(selected), "omitted_views": omitted,
        "picture_scope_views_preserved": True, "source_pixels_modified": False}


def native_page(prepared, config):
    """Return a complete native candidate only for conservative plain-text pages.

    Native words and measured lines, not block count, establish coverage. Tables,
    pictures, chart/diagram obligations and unknown visual text route to the model.
    """
    reasons = []
    if config.input_mode not in {"hybrid", "native_ocr"}: reasons.append("Native text is not an enabled input")
    if prepared.get("status") != "ready" or prepared.get("errors"): reasons.append("Preparation has errors")
    if not prepared.get("native_reliable") or len(prepared.get("native_text", "").strip()) < config.min_native_characters:
        reasons.append("Native text layer is absent, short or unreliable")
    if prepared.get("ocr_required"): reasons.append("Page requires OCR")
    if prepared.get("source_rotation"): reasons.append("Rotated source requires model layout inspection")
    if prepared.get("table_detection_candidates") or prepared.get("table_hints"): reasons.append("Table structure requires model inspection")
    if prepared.get("image_count") or prepared.get("picture_scope_candidates"): reasons.append("Pictures or scans require model inspection")
    if prepared.get("visual_requirements"): reasons.append("Chart/diagram content requires model inspection")
    visual = prepared.get("visual_coverage") or {}
    if visual.get("errors") or visual.get("unattempted_region_count", 0): reasons.append("Visual preparation is incomplete")
    if any(not row.get("covered_by_native") for row in visual.get("occurrences", [])):
        reasons.append("Visual text is not covered by the native layer")
    if any(region.get("requires_source_review") for region in visual.get("regions", [])):
        reasons.append("Unresolved visual region requires model inspection")
    regions = [region for region in prepared.get("source_regions", []) if region.get("kind") == "native_line" and region.get("text", "").strip()]
    if not regions or any(region.get("bbox") is None or type(region.get("reading_order")) is not int for region in regions):
        reasons.append("Native reading order or measured source geometry unavailable")
    orders = [region.get("reading_order") for region in regions]
    if len(set(orders)) != len(orders): reasons.append("Ambiguous native reading order")
    route = {"version": VERSION, "route": "model", "reasons": reasons,
        "native_word_coverage_checked": False, "fidelity_certified": False}
    if reasons:
        return None, route
    effective, _ = _overlay_lines(regions)
    regions = sorted(regions, key=lambda region: region["reading_order"])
    sizes = [region["font_size"] for region in regions if region.get("font_size")]
    body_size = median(sizes) if sizes else None
    blocks, printed = [], []
    height = prepared["height_points"]
    for region in regions:
        text = effective.get(region["region_id"], region["text"])
        if not text.strip():
            continue  # Exact duplicate painted text is retained in source diagnostics.
        box, role = region["bbox"], region.get("role")
        page_label = bool(re.fullmatch(r"(?:\d+|[ivxlcdmIVXLCDM]+)", text.strip()) and
            (box["y0"] > height * .85 or box["y1"] < height * .12))
        kind = "page_label" if page_label else role if role in {"header", "footer", "footnote"} else "paragraph"
        if page_label: printed.append(text.strip())
        if kind == "paragraph" and body_size and region.get("font_size", 0) > body_size * 1.25:
            kind = "heading"
        if kind == "paragraph" and re.match(r"^\s*(?:[•●▪]|[-–]\s|\d+[.)]\s)", text):
            kind = "list"
        blocks.append({"block_id": f"P{prepared['pdf_page_number']:05d}-native-{region['region_id']}",
            "pdf_page_number": prepared["pdf_page_number"], "block_type": kind,
            "reading_order": len(blocks), "text": text, "heading_level": 1 if kind == "heading" else None,
            "list_items": [], "bbox": deepcopy(box), "source_region_ids": [region["region_id"]],
            "extraction_method": "native_text", "uncertainty_notes": [], "source_image_ref": None,
            "visual_extraction_notes": None, "estimated_chart_values": [], "table": None})
    candidate = PageExtraction(schema_version="pdf-content-v1", pdf_page_number=prepared["pdf_page_number"],
        printed_page_label=printed[0] if len(printed) == 1 else None, status="complete", blocks=blocks,
        uncertainty_notes=[]).model_dump(mode="json")
    audit = audit_page(candidate, prepared)
    agreement = audit.get("native_text_agreement") or {}
    # Check the source-layer inventory as well as the word-order diagnostics.
    expected = word_counts("\n".join(effective.get(region["region_id"], region["text"]) for region in regions))
    actual = word_counts("\n".join(block["text"] for block in blocks))
    if expected != actual or agreement.get("missing_word_occurrences", 0) or any(
        flag not in {"ocr_text_disagreement", "visual_ocr_inconclusive"} for flag in audit.get("flags", [])):
        return None, {**route, "reasons": ["Local text coverage or reading-order checks require model inspection"], "source_audit": audit}
    return candidate, {**route, "route": "native_text", "reasons": ["Reliable plain native text; no table, picture, chart or unresolved visual obligation"],
        "native_word_coverage_checked": True, "source_region_ids": [region["region_id"] for region in regions],
        "candidate_sha256": digest(candidate), "source_audit": audit}
