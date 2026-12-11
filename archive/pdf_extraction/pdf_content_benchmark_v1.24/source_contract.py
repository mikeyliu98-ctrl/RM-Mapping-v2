"""Measured source relationships for titles, attributions and printed metrics.

These narrow preparation hints never generate transcription or certify fidelity.
Unknown relationships remain unknown; native text is still fallible evidence.
"""

from copy import deepcopy
import re

VERSION = "source-visual-contract-v2"
_BOX_TITLE = re.compile(r"^\s*(?:Box|Figure|Fig\.)\s+\d+\s*[:.]", re.IGNORECASE)
_PHOTO_CAPTION = re.compile(r"^\s*(?:Photo(?:graph)?(?:\s+credit)?|Image\s+credit)\s*:", re.IGNORECASE)
_METRIC = re.compile(r"^\s*(?P<value>\d+(?:\.\d+)?\s*(?:[-–]\s*\d+(?:\.\d+)?)?\s*%)\s+(?P<category>(?:increase|decrease|growth|reduction)\b.+?)\s*$", re.IGNORECASE)
_QUALIFIED_METRIC = re.compile(r"\b(?P<value>(?:more than|less than|at least|at most|over|under)\s+\d[\d,.]*)\b", re.IGNORECASE)
_ROLE = re.compile(r"\b(?:Director|Head|Minister|Coordinator|Manager|Officer|Researcher|Professor|President)\b")


def _inside(outer, inner, tolerance=1):
    return all((outer[k]-tolerance <= inner[k] if k.endswith('0') else inner[k] <= outer[k]+tolerance)
               for k in ("x0", "y0", "x1", "y1"))


def _below(region, image, gap=36):
    a, b = region["bbox"], image["bbox"]
    return (0 <= a["y0"]-b["y1"] <= gap and
            min(a["x1"], b["x1"])-max(a["x0"], b["x0"]) > 0)


def _quote_panels(image, lines, figure_boxes):
    """Require a wide measured panel, substantial portrait overlap and side prose."""
    image_box = image["bbox"]
    image_area = max((image_box["x1"]-image_box["x0"])*(image_box["y1"]-image_box["y0"]), 1)
    panels = []
    for box in figure_boxes:
        overlap = max(0, min(box["x1"], image_box["x1"])-max(box["x0"], image_box["x0"]))*max(
            0, min(box["y1"], image_box["y1"])-max(box["y0"], image_box["y0"]))
        if (box["x1"]-box["x0"] <= (image_box["x1"]-image_box["x0"])*1.5 or
            overlap/image_area < .60 or box["y1"] < image_box["y1"]-1):
            continue
        side_prose = [region for region in lines if _inside(box, region["bbox"]) and
            region.get("role") not in {"header", "footer", "figure_title", "picture_caption"} and
            len(region.get("text", "").strip()) >= 20 and
            (region["bbox"]["x1"] <= image_box["x0"]+12 or region["bbox"]["x0"] >= image_box["x1"]-12)]
        if len(side_prose) >= 3:
            panels.append(box)
    return panels


def _attribution_group(anchor, nearby, panels):
    """Keep adjoining same-font lines aligned on either printed edge."""
    group = [anchor]
    size = anchor.get("font_size")
    if not size:
        return group
    for _ in range(len(nearby)):
        added = False
        for region in nearby:
            if region in group or not region.get("font_size") or abs(region["font_size"]-size) > .5:
                continue
            box, original = region["bbox"], anchor["bbox"]
            if not any(_inside(panel, box) for panel in panels):
                continue
            if min(abs(box["x0"]-original["x0"]), abs(box["x1"]-original["x1"])) > 12:
                continue
            if max(box["y1"], *(r["bbox"]["y1"] for r in group))-min(box["y0"], *(r["bbox"]["y0"] for r in group)) > size*6:
                continue
            if any(0 <= box["y0"]-r["bbox"]["y1"] <= size*.8 or
                   0 <= r["bbox"]["y0"]-box["y1"] <= size*.8 for r in group):
                group.append(region)
                added = True
        if not added:
            break
    return sorted(group, key=lambda region: (region["bbox"]["y0"], region["bbox"]["x0"]))


def derive_source_contract(prepared, figure_boxes=()):
    """Return a copy with independently located, explicitly limited hints.

    Figure boxes are measured filled backgrounds, not model-produced rectangles.
    Percent ranges qualify only as two source statements inside the same titled
    figure. Other chart formats still require visual transcription and review.
    """
    result = deepcopy(prepared)
    if result.get("content_rules_version", 1) < 2:
        return result
    lines = [r for r in result.get("source_regions", []) if r.get("kind") == "native_line" and r.get("bbox")]
    images = [r for r in result.get("source_regions", []) if r.get("kind") == "embedded_image" and r.get("bbox")]
    hints, requirements = [], []
    for region in lines:
        text = region.get("text", "")
        if _BOX_TITLE.match(text):
            region.update(role="figure_title", scope_classification_basis="Explicit numbered Box/Figure title in native source text")
            hints.append({"region_id": region["region_id"], "role": "figure_title", "basis": region["scope_classification_basis"]})
        elif (_PHOTO_CAPTION.match(text) and len(text) <= 220 and result.get("native_reliable")
              and any(_below(region, image) for image in images)):
            region.update(role="picture_caption", scope_classification_basis="Explicit Photo/Image credit prefix directly below a measured source image")
            hints.append({"region_id": region["region_id"], "role": "picture_caption", "basis": region["scope_classification_basis"]})
    # A printed role below a portrait that shares a wide text panel is quote
    # attribution. No name, identity or role is inferred from photograph pixels.
    for image in images:
        panels = _quote_panels(image, lines, figure_boxes)
        if not panels or not result.get("native_reliable"):
            continue
        nearby = [r for r in lines if _below(r, image, gap=65) and len(r.get("text", "")) < 160
                  and r.get("role") not in {"figure_title", "picture_caption", "footer", "header"}]
        role_lines = [r for r in nearby if _ROLE.search(r.get("text", ""))]
        for role_line in role_lines:
            group = _attribution_group(role_line, nearby, panels)
            for region in group:
                region.update(role="quote_attribution", scope_classification_basis="Contiguous same-font name/role/affiliation lines aligned below a portrait that substantially overlaps a measured wide panel with side prose")
                if not any(hint["region_id"] == region["region_id"] and hint["role"] == "quote_attribution" for hint in hints):
                    hints.append({"region_id": region["region_id"], "role": "quote_attribution", "basis": region["scope_classification_basis"]})
    if result.get("native_reliable") and result.get("visual_content_policy") == "text_and_chart_tables":
        titles = [r for r in lines if r.get("role") == "figure_title"]
        used = set()
        for box in sorted(figure_boxes, key=lambda b: (b['x1']-b['x0'])*(b['y1']-b['y0'])):
            within = [r for r in lines if _inside(box, r['bbox'])]
            metrics = []
            for region in within:
                match = _METRIC.match(region.get('text',''))
                qualified = _QUALIFIED_METRIC.search(region.get('text',''))
                if region['region_id'] in used or not (match or qualified):
                    continue
                payload = ({'category':match['category'], 'value':match['value'], 'unit':'%'} if match else
                           {'value':qualified['value']})
                metrics.append((region,payload))
            figure_titles = [r for r in titles if _inside(box, r['bbox'])]
            if len(metrics) < 2 or not figure_titles:
                continue
            source_ids = [r['region_id'] for r,_ in metrics]
            requirement = {'requirement_id': f"METRICS{len(requirements)+1:04d}", 'kind': 'infographic_metrics',
                'source_region_ids': source_ids, 'title_region_ids': [r['region_id'] for r in figure_titles],
                'bbox': deepcopy(box), 'source_evidence': source_ids,
                'printed_metrics': [payload for _,payload in metrics],
                'basis': 'Two or more explicitly printed percent-change or qualified-count statements inside the same measured titled figure; no curve values inferred'}
            requirements.append(requirement)
            used.update(source_ids)
    result['visual_requirements'] = requirements
    result['source_contract'] = {'version': VERSION, 'classifications': hints,
        'limitations': 'Narrow source formatting rules; unknown pictures, charts and languages remain subject to source review. Native extraction can be imperfect.'}
    return result
