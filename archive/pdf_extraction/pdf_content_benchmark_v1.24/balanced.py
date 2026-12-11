"""Conservative local table/context repairs for efficient content delivery.

No model calls, policy interpretation, or global text deduplication. Each change
is replayable from an unchanged parent and measured native source material.
"""

from copy import deepcopy
from collections import Counter
from pathlib import Path
import re
import unicodedata

from .audit import _overlay_lines
from .schemas import PageExtraction
from .storage import atomic_json, digest, utc_now

VERSION = "balanced-content-v1"


def canonical(text):
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"([^\W\d_])[-\u00ad\u2010]\s*\n\s*([^\W\d_])", r"\1\2", text)
    return " ".join(text.split())


def equivalent(source, output):
    # A printed hyphen at a line break may be retained as a compound hyphen or
    # joined. This is an anchoring equivalence only, never a wording edit.
    retained = re.sub(r"([^\W\d_])([-\u00ad\u2010])\s*\n\s*([^\W\d_])", r"\1\2\3", source)
    return canonical(output) in {canonical(source), canonical(retained)}


def inside(inner, outer):
    if not inner or not outer:
        return False
    x, y = (inner["x0"]+inner["x1"])/2, (inner["y0"]+inner["y1"])/2
    return outer["x0"] <= x <= outer["x1"] and outer["y0"] <= y <= outer["y1"]


def native_cells(prepared):
    """Bind detector cell text to a unique measured rectangle, never its index.

    Older detectors serialize rectangles by column, painted grids by row. Match
    actual source wording under each rectangle instead of assuming either order.
    Uncertain detector geometry supplies no usable cell proof.
    """
    lines = [r for r in prepared.get("source_regions", []) if r.get("kind") == "native_line" and r.get("bbox")]
    effective, _ = _overlay_lines(lines)
    result = []
    for table in prepared.get("table_detection_candidates", []):
        boxes = {tuple(b[k] for k in ("x0", "y0", "x1", "y1")): b for b in table.get("cell_boxes", []) if b}
        evidence = {}
        for box in boxes.values():
            owned = sorted([r for r in lines if inside(r["bbox"], box)], key=lambda r: (r["bbox"]["y0"], r["bbox"]["x0"]))
            text = canonical("\n".join(effective.get(r["region_id"], r.get("text", "")) for r in owned))
            if text:
                evidence.setdefault(text, []).append((box, [r["region_id"] for r in owned]))
        for row, values in enumerate(table.get("rows", [])):
            for column, text in enumerate(values):
                if not text or len(evidence.get(canonical(text), [])) != 1:
                    continue
                box, ids = evidence[canonical(text)][0]
                result.append({"table_id": table["table_id"], "row": row, "column": column,
                    "text": text, "bbox": box, "source_region_ids": ids})
    return result


def normalize_complete_cells(expected, page, prepared, markers=(), vocabulary=()):
    """Normalize only a full, uniquely matched measured source cell occurrence.

    Unlike a page-wide word search, this handles repeated joined words without
    excusing missing occurrences outside that cell. Literal content stays intact.
    """
    from .audit import word_counts, _comparison_text
    result = Counter(expected); changes = []; consumed = set()
    for source in native_cells(prepared):
        if not re.search(r"[-\u00ad\u2010]\s*\n", source["text"]):
            continue
        targets = [(b,c) for b in page["blocks"] if source["table_id"] in b.get("source_region_ids", [])
            for c in (b.get("table") or {}).get("cells", []) if equivalent(source["text"], c["text"]) and
                (c.get("bbox") is None or inside(c["bbox"], source["bbox"]))]
        if len(targets) != 1:
            continue
        block, cell = targets[0]; identity = (block["block_id"], cell["row"], cell["column"])
        if identity in consumed:
            continue
        before = word_counts(_comparison_text(source["text"], markers, vocabulary))
        after = word_counts(_comparison_text(cell["text"], markers, vocabulary))
        if before-result:
            continue
        result = (result-before)+after; consumed.add(identity)
        if before != after:
            changes.append({"kind": "complete_measured_cell_hyphenation", "block_id": block["block_id"],
                "row": cell["row"], "column": cell["column"], "source_region_ids": source["source_region_ids"],
                "authoritative_text_changed": False})
    return result, changes


def duplicate_proof(page, block, prepared):
    """Prove this source occurrence survives in one other cell/text block.

    Repeated text elsewhere on the page is insufficient. In particular, recovery
    fragments can disappear only when their own measured cell is represented in
    full. A numeric value in another row can never justify deletion.
    """
    if block.get("table") or block.get("list_items") or not block.get("text", "").strip():
        return None
    regions = {r["region_id"]: r for r in prepared.get("source_regions", []) if r.get("kind") == "native_line"}
    ids = set(block.get("source_region_ids", []))
    if not ids or not ids.issubset(regions) or not prepared.get("native_reliable"):
        return None
    for other in page["blocks"]:
        if other["block_id"] == block["block_id"]:
            continue
        if (not other.get("table") and ids.issubset(other.get("source_region_ids", [])) and
                canonical(block["text"]) == canonical(other.get("text", ""))):
            return {"survivor_block_id": other["block_id"], "source_region_ids": sorted(ids), "basis": "same native occurrence and wording"}
    for source in native_cells(prepared):
        if not ids.issubset(source["source_region_ids"]):
            continue
        for other in page["blocks"]:
            if source["table_id"] not in other.get("source_region_ids", []):
                continue
            matches = [c for c in (other.get("table") or {}).get("cells", []) if
                equivalent(source["text"], c["text"]) and
                (c.get("bbox") is None or inside(c["bbox"], source["bbox"]))]
            # Identical values without cell geometry are ambiguous, even if all
            # words/numbers happen to be present somewhere in the same table.
            if len(matches) == 1:
                cell = matches[0]
                return {"survivor_block_id": other["block_id"], "row": cell["row"], "column": cell["column"],
                    "source_region_ids": sorted(ids), "source_cell_bbox": source["bbox"],
                    "basis": "complete wording of the same measured source cell"}
    return None


def table_plan(page, block, prepared):
    """Locate every output row and heading uniquely in a single source table."""
    if not block.get("table"):
        return None
    sources = [t for t in prepared.get("table_detection_candidates", []) if t["table_id"] in block.get("source_region_ids", [])]
    if len(sources) != 1:
        return None
    source = sources[0]; rows = source.get("rows", [])
    headings = {}
    for heading in page["blocks"]:
        if heading["block_type"] not in {"heading", "title"}:
            continue
        matches = [i for i, row in enumerate(rows) if equivalent(" ".join(t for t in row if t), heading["text"])]
        if len(matches) == 1 and len([t for t in rows[matches[0]] if t]) == 1:
            headings[matches[0]] = heading
    if not headings:
        return None
    mapped = {}
    for index in range(block["table"]["row_count"]):
        texts = [canonical(c["text"]) for c in block["table"]["cells"] if c["row"] == index and len(canonical(c["text"])) >= 18]
        matches = set()
        for text in texts:
            candidates = [i for i, row in enumerate(rows) if i not in headings and any(equivalent(t or "", text) for t in row)]
            if len(candidates) == 1:
                matches.add(candidates[0])
        if len(matches) != 1:
            return {"repairable": False, "table_id": block["block_id"], "reason": "Some table rows lack an unambiguous native source anchor"}
        mapped[index] = matches.pop()
    positions = list(mapped.values())
    if positions != sorted(set(positions)):
        return {"repairable": False, "table_id": block["block_id"], "reason": "Output rows disagree with measured source sequence"}
    groups = {}
    for row, source_row in mapped.items():
        before = [i for i in headings if i < source_row]
        anchor = max(before) if before else -1
        groups.setdefault(anchor, []).append(row)
    # An empty heading at page end still belongs after preceding table rows.
    headings = {key:value for key,value in headings.items() if key in groups}
    return {"repairable": True, "table_id": block["block_id"], "headings": headings, "groups": groups,
        "source_rows": mapped, "source_table_id": source["table_id"]}


def structure_issues(page, prepared):
    issues = []
    for block in page["blocks"]:
        plan = table_plan(page, block, prepared)
        if not plan:
            continue
        if not plan["repairable"]:
            issues.append({"flag": "table_context_unresolved", "block_id": block["block_id"], "reason": plan["reason"]})
        elif len(plan["groups"]) > 1 or any(h["reading_order"] > block["reading_order"] for h in plan["headings"].values()):
            issues.append({"flag": "table_heading_row_association", "block_id": block["block_id"],
                "reason": "Spanning source headings must precede their own table row groups"})
    return issues


def repair(page, prepared):
    result = deepcopy(page); changes = []
    # Preserve every cell and its row/column span. Split only at boundaries no
    # merged cell crosses. No model text is rewritten or numeric value inferred.
    for block in list(result["blocks"]):
        plan = table_plan(result, block, prepared)
        if not plan or not plan["repairable"]:
            continue
        headings, groups = plan["headings"], plan["groups"]
        if len(groups) == 1 and not any(h["reading_order"] > block["reading_order"] for h in headings.values()):
            continue
        boundaries = {min(values) for values in groups.values()} - {0}
        if any(c["row"] < boundary < c["row"]+c["row_span"] for c in block["table"]["cells"] for boundary in boundaries):
            continue
        replacement = []; fragments = []; existing = {b["block_id"] for b in result["blocks"]}
        for anchor in sorted(set(groups) | set(headings)):
            if anchor in headings:
                replacement.append(headings[anchor])
            if anchor not in groups:
                continue
            indices = groups[anchor]; fragment = deepcopy(block)
            fragment["block_id"] = block["block_id"] if not fragments else f"{block['block_id']}-section-{len(fragments)+1}"
            if fragments and fragment["block_id"] in existing:
                replacement = []; break
            fragment["table"]["row_count"] = len(indices)
            fragment["table"]["cells"] = [deepcopy(c) for c in block["table"]["cells"] if c["row"] in indices]
            for cell in fragment["table"]["cells"]:
                cell["row"] -= min(indices)
            # The detector rectangle covers the whole source table, not this
            # new section. Keep individual measured cell boxes, no guessed box.
            fragment["bbox"] = None
            if fragments:
                fragment["text"] = ""  # Preserve table annotations once.
            fragments.append(fragment); replacement.append(fragment)
        if not replacement:
            continue
        owned = {block["block_id"], *(h["block_id"] for h in headings.values())}
        first = min(i for i,b in enumerate(result["blocks"]) if b["block_id"] in owned)
        result["blocks"] = [b for b in result["blocks"] if b["block_id"] not in owned]
        result["blocks"][first:first] = replacement
        changes.append({"kind": "source_heading_table_groups", "block_id": block["block_id"],
            "source_table_id": plan["source_table_id"], "source_rows": {str(k):v for k,v in plan["source_rows"].items()},
            "result_blocks": [b["block_id"] for b in replacement]})
    for block in list(result["blocks"]):
        # Only automatic native-recovery additions are locally removable. The
        # auditor may nominate other duplicates using the same source proof.
        if "-native-source-" not in block["block_id"]:
            continue
        proof = duplicate_proof(result, block, prepared)
        if proof:
            result["blocks"].remove(block)
            changes.append({"kind": "source_proven_duplicate", "block_id": block["block_id"], **proof})
    for position, block in enumerate(result["blocks"]):
        block["reading_order"] = position
    PageExtraction.model_validate(result, strict=True)
    return result, changes


def apply_local_repairs(run, numbers=None):
    from .two_pass import _prepared_page, _candidate_visual_ledger
    state = run["workflow"]; created = []
    for key, selection in list(state["selections"].items()):
        number = int(key)
        if numbers is not None and number not in numbers:
            continue
        parent_id = selection["candidate_id"]; parent = state["candidates"][parent_id]
        source = next(p for p in parent["pages"] if p["pdf_page_number"] == number)
        prepared, _ = _prepared_page(run, number)
        try:
            fixed, changes = repair(source, prepared)
        except (ValueError, TypeError, KeyError) as exc:
            state["errors"].append({"category": "local_structure_repair", "pdf_page_number": number,
                "message": str(exc), "available_parent_retained": True})
            continue
        if not changes:
            continue
        candidate = {**parent, "pages": [fixed]}
        identity = f"BP{len(state.get('balanced_repairs', {}))+1:05d}"
        record = {"version": VERSION, "candidate_id": identity, "pdf_page_number": number, "parent_candidate_id": parent_id,
            "parent_candidate_sha256": digest(parent), "prepared_page_sha256": digest(prepared),
            "candidate_sha256": digest(candidate), "changes": changes, "new_api_calls": 0,
            "created_at": utc_now(), "human_reviewed": False,
            "visual_policy": deepcopy(_candidate_visual_ledger(run, parent_id, number))}
        atomic_json(Path(run["directory"])/"balanced-repairs"/f"{identity}.json", record)
        state.setdefault("balanced_repairs", {})[identity] = record
        state["candidates"][identity] = candidate
        state["candidate_labels"][identity] = f"Source-backed structure/duplicate repair · PDF page {number}"
        state["selections"][key] = {**selection, "candidate_id": identity}
        created.append(identity)
    return created


def replay(run, record):
    from .two_pass import _prepared_page, _candidate_visual_ledger
    if record.get("version") != VERSION:
        raise ValueError("Unsupported balanced repair version")
    if not record.get("changes") or not record.get("candidate_id"):
        raise ValueError("Balanced repairs require a named candidate and source-backed changes")
    seen = {record["candidate_id"]}; parent_id = record["parent_candidate_id"]
    state = run["workflow"]
    while parent_id not in state["raw_case_ids"]:
        if parent_id in seen:
            raise ValueError("Balanced repair parent lineage contains a cycle")
        seen.add(parent_id)
        parent_record = None
        for name in ("balanced_repairs", "native_priority_repairs"):
            if parent_id in state.get(name, {}):
                parent_record = state[name][parent_id]
                break
        if parent_record is None:
            parent_record = next((v for v in state["verifications"] if v["verification_id"] == parent_id), None)
        if not parent_record or not parent_record.get("parent_candidate_id"):
            raise ValueError("Balanced repair parent lineage is not bound to a raw candidate")
        parent_id = parent_record["parent_candidate_id"]
    parent = run["workflow"]["candidates"][record["parent_candidate_id"]]
    prepared, _ = _prepared_page(run, record["pdf_page_number"])
    if digest(parent) != record["parent_candidate_sha256"] or digest(prepared) != record["prepared_page_sha256"]:
        raise ValueError("Balanced repair parent or source changed")
    if _candidate_visual_ledger(run, record["parent_candidate_id"], record["pdf_page_number"]) != record["visual_policy"]:
        raise ValueError("Balanced repair changed picture scope")
    source = next(p for p in parent["pages"] if p["pdf_page_number"] == record["pdf_page_number"])
    fixed, changes = repair(source, prepared)
    return {**parent, "pages": [fixed]}, changes
