"""Prefer source-bound native PDF wording when a model omits readable text."""

from collections import Counter
from copy import deepcopy
import re

from .audit import audit_page, word_counts, _comparison_text, _overlay_lines, _footnotes
from .schemas import PageExtraction
from .storage import digest

VERSION = "native-source-priority-v1"
TEXT_TYPES = {"title", "heading", "paragraph", "header", "footer", "footnote", "page_label", "other"}


def _inside(inner, outer):
    if not inner or not outer:
        return False
    x, y = (inner["x0"]+inner["x1"])/2, (inner["y0"]+inner["y1"])/2
    return outer["x0"] <= x <= outer["x1"] and outer["y0"] <= y <= outer["y1"]


def repair(page, prepared, ledger=None):
    """Keep AI structure/visual wording; recover missing native source wording.

    Rebuild a text block or measured table cell only when the model wording is
    contained in that exact native source scope. Unowned missing lines retain
    measured source geometry and reading-order anchors as separate blocks.
    Unreliable native glyphs never override AI/OCR output.
    """
    result = deepcopy(page)
    if not prepared.get("native_reliable"):
        return result, []
    initial = audit_page(result, prepared, ledger)
    excluded = set(initial.get("native_comparison", {}).get("scope_excluded_native_region_ids", []))
    regions = [r for r in prepared.get("source_regions", []) if r.get("kind") == "native_line" and
        r.get("text", "").strip() and r.get("region_id") not in excluded]
    effective, _ = _overlay_lines(regions)
    regions = [{**r, "text": effective.get(r["region_id"], r["text"])} for r in regions]
    regions = [r for r in regions if r["text"].strip()]
    if not regions:
        return result, []
    markers = _footnotes(regions)

    def counts(text):
        return word_counts(_comparison_text(text, markers))

    def missing():
        check = audit_page(result, prepared, ledger).get("native_text_agreement") or {}
        return Counter({r["text"]: r["count"] for r in check.get("missing_words", [])})

    deficit = missing()
    if not deficit:
        return result, []
    changes = []
    by_id = {r["region_id"]: r for r in regions}

    def rank(region):
        if type(region.get("reading_order")) in {int, float}:
            return (0, region["reading_order"], 0, 0, 0)
        box = region.get("bbox") or {}
        return (1, region.get("band", 0), region.get("column") or 0, box.get("y0", 0), box.get("x0", 0))

    regions.sort(key=rank)
    for block in result["blocks"]:
        if block["block_type"] not in TEXT_TYPES or block.get("list_items") or block.get("table"):
            continue
        owned = [r for r in regions if r["region_id"] in block.get("source_region_ids", [])]
        if not owned:
            owned = [r for r in regions if _inside(r.get("bbox"), block.get("bbox")) and
                sum(_inside(r.get("bbox"), b.get("bbox")) for b in result["blocks"] if b["block_type"] in TEXT_TYPES) == 1]
        owned = [r for r in owned if sum(r["region_id"] in b.get("source_region_ids", []) for b in result["blocks"]) <= 1]
        if not owned:
            continue
        wording = "\n".join(r["text"] for r in owned)
        old = block.get("text", "")
        old_counts = counts(re.sub(r"\[unreadable\]", "", old, flags=re.I))
        required = counts(wording)
        if old_counts-required or not ((required-old_counts) & deficit):
            continue
        block["text"] = wording
        block["source_region_ids"] = list(dict.fromkeys(block.get("source_region_ids", [])+[r["region_id"] for r in owned]))
        block["extraction_method"] = "native_text"
        block["visual_extraction_notes"] = "Native source wording takes priority over omitted model wording; original response retained."
        changes.append({"kind": "native_block_wording", "block_id": block["block_id"], "old_text": old,
            "text": wording, "source_region_ids": [r["region_id"] for r in owned]})
        deficit = missing()

    # Cell boxes have already been grounded to measured source cells. Keep row,
    # column and span assignments, replacing only incomplete native cell wording.
    for block in result["blocks"]:
        if not block.get("table"):
            continue
        for cell in block["table"]["cells"]:
            if not cell.get("bbox"):
                continue
            owned = [r for r in regions if _inside(r.get("bbox"), cell["bbox"])]
            if not owned:
                continue
            wording = "\n".join(r["text"] for r in owned)
            required, old = counts(wording), cell["text"]
            old_counts = counts(re.sub(r"\[unreadable\]", "", old, flags=re.I))
            if old_counts-required or not ((required-old_counts) & deficit):
                continue
            cell["text"] = wording
            changes.append({"kind": "native_cell_wording", "block_id": block["block_id"], "row": cell["row"],
                "column": cell["column"], "old_text": old, "text": wording,
                "source_region_ids": [r["region_id"] for r in owned]})
            deficit = missing()

    for region in regions:
        required = counts(region["text"])
        # Repeated wording at a different source position must not be restored
        # beside the already represented occurrence.
        represented = any(region["region_id"] in b.get("source_region_ids", []) and
            not required-counts(b.get("text", "")+" "+" ".join(b.get("list_items", [])))
            for b in result["blocks"] if not b.get("table"))
        if represented:
            continue
        if not required or required-deficit or not region.get("bbox"):
            continue
        block_id = f"P{page['pdf_page_number']:05d}-native-source-{region['region_id']}"
        if any(b["block_id"] == block_id for b in result["blocks"]):
            continue
        restored = {"block_id": block_id, "pdf_page_number": page["pdf_page_number"],
            "block_type": region.get("role") if region.get("role") in {"header", "footer", "footnote"} else "paragraph",
            "reading_order": 0, "text": region["text"], "heading_level": None, "list_items": [],
            "bbox": deepcopy(region["bbox"]), "source_region_ids": [region["region_id"]],
            "extraction_method": "native_text", "uncertainty_notes": [], "source_image_ref": None,
            "visual_extraction_notes": "Exact native source line restored after model omission.",
            "estimated_chart_values": [], "table": None}
        insertion = len(result["blocks"])
        for index, block in enumerate(result["blocks"]):
            anchors = [by_id[rid] for rid in block.get("source_region_ids", []) if rid in by_id]
            if anchors and min(rank(r) for r in anchors) > rank(region):
                insertion = index
                break
        result["blocks"].insert(insertion, restored)
        changes.append({"kind": "native_line_recovery", "block_id": block_id, "text": region["text"],
            "source_region_ids": [region["region_id"]], "bbox": region["bbox"]})
        deficit = missing()
    # A plain native-text page may have no usable AI region IDs at all. When
    # every AI word is accounted for by native text and no table/visual wording
    # would be lost, prefer the complete measured native layer over the shorter
    # model transcription. This also covers partial-line omissions without
    # guessing which unanchored paragraph contained the missing phrase.
    native_counts = counts("\n".join(r["text"] for r in regions))
    model_counts = Counter()
    for block in result["blocks"]:
        model_counts += counts(block.get("text", ""))
        for item in block.get("list_items", []):
            model_counts += counts(item)
    if (deficit and not model_counts-native_counts and not any(b.get("table") or
            b["block_type"] in {"image", "diagram", "chart", "unreadable"} for b in result["blocks"])):
        preserved = [b for b in result["blocks"] if not b.get("text", "").strip() and not b.get("list_items")]
        native_blocks = []
        for region in regions:
            native_blocks.append({"block_id": f"P{page['pdf_page_number']:05d}-native-source-{region['region_id']}",
                "pdf_page_number": page["pdf_page_number"], "block_type": region.get("role") if
                    region.get("role") in {"header", "footer", "footnote"} else "paragraph",
                "reading_order": 0, "text": region["text"], "heading_level": None, "list_items": [],
                "bbox": deepcopy(region.get("bbox")), "source_region_ids": [region["region_id"]],
                "extraction_method": "native_text", "uncertainty_notes": [], "source_image_ref": None,
                "visual_extraction_notes": "Complete native text layer preferred over shorter unanchored AI text.",
                "estimated_chart_values": [], "table": None})
        result["blocks"] = native_blocks+preserved
        changes.append({"kind": "native_page_fallback", "source_region_ids": [r["region_id"] for r in regions],
            "original_block_ids": [b["block_id"] for b in page["blocks"]], "ai_wording_preserved_in_parent": True})
    if not changes:
        return deepcopy(page), []
    for index, block in enumerate(result["blocks"]):
        block["reading_order"] = index
    if result["status"] in {"failed", "unreadable"}:
        result["status"] = "partial"
        result["uncertainty_notes"].append("Native text recovered after AI failure; image-only content may remain incomplete.")
    PageExtraction.model_validate(result)
    final = audit_page(result, prepared, ledger).get("native_text_agreement") or {}
    if final.get("missing_word_occurrences", 0) >= (initial.get("native_text_agreement") or {}).get("missing_word_occurrences", 0):
        return deepcopy(page), []
    return result, changes


def replay(run, record, prepared, ledger):
    if record.get("version") != VERSION:
        raise ValueError("Unsupported native source priority version")
    parent_id = record["parent_candidate_id"]
    if parent_id in run["workflow"].get("native_priority_repairs", {}):
        raise ValueError("Native priority repairs cannot form chains")
    parent = run["workflow"]["candidates"][parent_id]
    if digest(parent) != record["parent_candidate_sha256"] or digest(prepared) != record["prepared_page_sha256"]:
        raise ValueError("Native priority parent or source changed")
    number = record["pdf_page_number"]
    source = next(p for p in parent["pages"] if p["pdf_page_number"] == number)
    fixed, changes = repair(source, prepared, ledger)
    if not changes:
        raise ValueError("No source-bound native omission to repair")
    candidate = deepcopy(parent)
    candidate["pages"] = [fixed if p["pdf_page_number"] == number else p for p in candidate["pages"]]
    return candidate, changes
