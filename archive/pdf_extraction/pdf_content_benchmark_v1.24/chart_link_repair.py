"""Replayable local repair of chart markers discarded during formatting.

Only source-verifier metadata and the formatter's own generated warning may
change. Text, cells, source references and geometry are copied without edits.
"""

from copy import deepcopy

from .schemas import PageExtraction
from .storage import digest
from .visual_output_policy import (CHART_TITLE_PREFIX, CHART_LABELS_PREFIX,
    _linked_table, _prefix, is_chart_table)

VERSION = "chart-annotation-metadata-repair-v1"
MESSAGE = "A chart title/label block does not link to a declared chart-derived table on this page."
WARNING = "Visual content policy: " + MESSAGE


def repair_page(page, raw_page, ledger):
    """Restore only unambiguous links explicitly supplied in the raw response."""
    result, policy = deepcopy(page), deepcopy(ledger)
    if page["pdf_page_number"] != raw_page["pdf_page_number"]:
        raise ValueError("Chart metadata repair must use the same actual PDF page")
    number = page["pdf_page_number"]
    raw_blocks = {block["block_id"]: block for block in raw_page["blocks"]}
    blocks = {block["block_id"]: block for block in result["blocks"]}
    tables = [block for block in result["blocks"] if is_chart_table(block)]
    changes = []
    for entry in ledger.get("replaced_visual_notes", []):
        block = blocks.get(entry["block_id"])
        note = entry.get("original_notes")
        prefix = next((p for p in (CHART_TITLE_PREFIX, CHART_LABELS_PREFIX) if _prefix(note, p)), None)
        if block is None or prefix is None or block["block_type"] not in {"diagram", "image"}:
            continue
        raw_matches = [source for key, source in raw_blocks.items()
            if block["block_id"] == f"P{number:05d}-{key}" and source.get("visual_extraction_notes") == note]
        if len(raw_matches) != 1:
            continue
        probe = {**block, "visual_extraction_notes": note}
        table = _linked_table(probe, tables, prefix)
        if table is None:
            continue
        old = block["visual_extraction_notes"]
        block["visual_extraction_notes"] = prefix + " " + table["block_id"]
        block["uncertainty_notes"] = [note for note in block["uncertainty_notes"] if note != WARNING]
        changes.append({"block_id": block["block_id"], "old_notes": old,
            "source_response_notes": note, "new_notes": block["visual_extraction_notes"],
            "linked_table_id": table["block_id"]})
    repaired_ids = {item["block_id"] for item in changes}
    if not changes:
        return result, policy, []
    policy["issues"] = [issue for issue in policy.get("issues", []) if not (
        issue.get("flag") == "chart_annotation_link_unresolved" and issue.get("block_id") in repaired_ids)]
    policy["flags"] = [flag for flag in policy.get("flags", []) if flag != "chart_annotation_link_unresolved" or
        any(issue.get("flag") == flag for issue in policy["issues"])]
    if not any(issue.get("flag") == "chart_annotation_link_unresolved" for issue in policy["issues"]):
        result["uncertainty_notes"] = [note for note in result["uncertainty_notes"] if note != WARNING]
    all_notes = result["uncertainty_notes"] + [note for block in result["blocks"] for note in block["uncertainty_notes"]]
    all_notes += [note for block in result["blocks"] for note in (block.get("table") or {}).get("uncertainty_notes", [])]
    all_notes += [note for block in result["blocks"] for cell in (block.get("table") or {}).get("cells", [])
                  for note in cell["uncertainty_notes"]]
    if result["status"] == "partial" and raw_page["status"] == "complete" and not all_notes:
        result["status"] = "complete"
    policy["metadata_repair"] = {"version": VERSION, "changes": changes,
        "wording_and_cells_unchanged": True, "new_api_calls": 0}
    PageExtraction.model_validate(result)
    return result, policy, changes


def replay_candidate(run, record):
    """Rebuild a metadata-only candidate from its unchanged parent and AI record."""
    if record.get("version") != VERSION:
        raise ValueError("Unsupported chart metadata repair")
    state = run["workflow"]
    parent = state["candidates"][record["parent_candidate_id"]]
    if digest(parent) != record["parent_candidate_sha256"]:
        raise ValueError("Metadata repair parent content changed")
    verifier = next(v for v in state["verifications"] if v["verification_id"] == record["source_verification_id"])
    if verifier["verification_id"] != record["parent_candidate_id"] or verifier["decision"]["decision"] != "corrected":
        raise ValueError("Metadata repair requires a recorded corrected source-verifier parent")
    number = record["pdf_page_number"]
    source_page = next(p for p in parent["pages"] if p["pdf_page_number"] == number)
    fixed, policy, changes = repair_page(source_page, verifier["decision"]["corrected_page"], verifier["visual_policy"])
    if not changes:
        raise ValueError("Metadata repair has no source-confirmed chart links")
    candidate = deepcopy(parent)
    candidate["pages"] = [fixed if p["pdf_page_number"] == number else p for p in candidate["pages"]]
    return candidate, policy, changes
