"""Source-bound local recovery after AI audit; never manufacture source text."""

from collections import Counter
from copy import deepcopy

from .audit import audit_page, word_counts
from .schemas import PageExtraction
from .storage import digest
from .visual_output_policy import picture_scope_assessment

VERSION = "native-tail-recovery-v1"
CONSENSUS_NOTE = "Raw picture-scope assessments are missing or conflicting; automatic exclusion eligibility remains unresolved."


def picture_adjudication(page, prepared, ledger):
    """Recheck the selected AI's picture decision without its raw-consensus veto.

    Source crop/hash/ownership guards still run. No original diagnostic is edited.
    The caller must independently validate the source-aware verifier decision.
    """
    ledger = deepcopy(ledger or {})
    probe = deepcopy(page)
    for block in probe.get("blocks", []) + ledger.get("picture_scope_diagnostic_blocks", []):
        block["uncertainty_notes"] = [n for n in block.get("uncertainty_notes", []) if n != CONSENSUS_NOTE]
    checked = picture_scope_assessment(probe, prepared, policy_ledger=ledger)
    return {"incidental_region_ids": [rid for rid, decision in checked["decisions"].items()
        if decision.get("valid") and decision.get("source_pixels_supplied") and
        decision.get("exclusion_allowed") and decision.get("classification") in {"incidental_text", "no_text"}],
        "flags": checked["flags"], "basis": "Selected source-bound AI assessment; raw judgments remain unchanged"}


def repair_native_tail(page, prepared, ledger=None):
    """Recover wholly omitted trailing native lines, with exact measured bounds.

    Restricted to reliable, single-column native pages, after all existing text.
    Partial lines, table cells, overlaps and ambiguous counts are left unresolved.
    """
    original = deepcopy(page)
    if (page.get("status") in {"failed", "unreadable"} or not prepared.get("native_reliable") or
            prepared.get("multi_column") or prepared.get("layout", {}).get("gutter_x") is not None):
        return original, []
    audit = audit_page(page, prepared, ledger)
    native = audit.get("native_text_agreement") or {}
    missing = Counter({row["text"]: row["count"] for row in native.get("missing_words", [])})
    if not missing:
        return original, []
    text_blocks = [b for b in page["blocks"] if b.get("text", "").strip() or b.get("list_items") or b.get("table")]
    if not text_blocks:
        return original, []
    by_id = {r["region_id"]: r for r in prepared.get("source_regions", [])}
    boxes = []
    for block in text_blocks:
        measured = [by_id[rid]["bbox"] for rid in block.get("source_region_ids", [])
            if rid in by_id and by_id[rid].get("bbox")]
        if block.get("bbox"):
            measured.append(block["bbox"])
        if not measured:
            return original, []  # Cannot safely place the recovered text.
        boxes.extend(measured)
    bottom = max(box["y1"] for box in boxes)
    referenced = {rid for b in page["blocks"] for rid in b.get("source_region_ids", [])}
    table_boxes = [r["bbox"] for r in by_id.values() if r.get("kind") == "native_table" and r.get("bbox")]
    changes = []
    for region in sorted(by_id.values(), key=lambda r: ((r.get("bbox") or {}).get("y0", 0),
                                                       (r.get("bbox") or {}).get("x0", 0))):
        box = region.get("bbox")
        counts = word_counts(region.get("text", ""))
        if (region.get("kind") != "native_line" or region["region_id"] in referenced or
                region.get("role") in {"picture_caption", "photo_caption", "photograph_caption"} or
                not box or box["y0"] < bottom or not counts or counts - missing):
            continue
        if any(box["x0"] < t["x1"] and box["x1"] > t["x0"] and
               box["y0"] < t["y1"] and box["y1"] > t["y0"] for t in table_boxes):
            continue
        changes.append({"region_id": region["region_id"], "text": region["text"], "bbox": deepcopy(box)})
        missing -= counts
    if missing or not changes:
        return original, []
    result = deepcopy(page)
    order = max(b["reading_order"] for b in result["blocks"]) + 1
    for index, change in enumerate(changes):
        result["blocks"].append({"block_id": f"P{page['pdf_page_number']:05d}-native-tail-{change['region_id']}",
            "pdf_page_number": page["pdf_page_number"], "block_type": "paragraph", "reading_order": order + index,
            "text": change["text"], "heading_level": None, "list_items": [], "bbox": change["bbox"],
            "source_region_ids": [change["region_id"]], "extraction_method": "native_text",
            "uncertainty_notes": [], "source_image_ref": None,
            "visual_extraction_notes": "Exact native source line restored by Python after AI omission.",
            "estimated_chart_values": [], "table": None})
    PageExtraction.model_validate(result)
    if audit_page(result, prepared, ledger)["native_text_agreement"]["missing_word_occurrences"]:
        return original, []
    return result, changes


def replay_candidate(run, record, prepared, ledger):
    if record.get("version") != VERSION:
        raise ValueError("Unsupported native text repair")
    parent = run["workflow"]["candidates"][record["parent_candidate_id"]]
    if digest(parent) != record["parent_candidate_sha256"] or digest(prepared) != record["prepared_page_sha256"]:
        raise ValueError("Native repair parent or frozen source changed")
    number = record["pdf_page_number"]
    source = next(p for p in parent["pages"] if p["pdf_page_number"] == number)
    fixed, changes = repair_native_tail(source, prepared, ledger)
    if not changes:
        raise ValueError("No unambiguous native tail recovery")
    candidate = deepcopy(parent)
    candidate["pages"] = [fixed if p["pdf_page_number"] == number else p for p in candidate["pages"]]
    return candidate, changes
