"""Retain complete response fragments without inventing missing JSON or table cells."""
import json

from .schemas import ContentBlock, PageExtraction

VERSION = "complete-block-recovery-v1"


def response_fragments(text):
    """Decode completed top-level fields and completed blocks, never close truncated strings."""
    decoder = json.JSONDecoder()
    try:
        value = json.loads(text)
        return (value, False) if isinstance(value, dict) else ({}, False)
    except (ValueError, TypeError):
        pass
    value, pos = {}, 0

    def whitespace(index):
        while index < len(text) and text[index].isspace():
            index += 1
        return index

    pos = whitespace(pos)
    if pos >= len(text) or text[pos] != "{":
        return {}, True
    pos += 1
    try:
        while True:
            pos = whitespace(pos)
            key, pos = decoder.raw_decode(text, pos)
            if not isinstance(key, str) or key in value:
                break
            pos = whitespace(pos)
            if text[pos] != ":":
                break
            pos = whitespace(pos+1)
            if key == "blocks":
                if text[pos] != "[":
                    break
                value[key] = []
                pos = whitespace(pos+1)
                while pos < len(text) and text[pos] != "]":
                    item, pos = decoder.raw_decode(text, pos)
                    value[key].append(item)
                    pos = whitespace(pos)
                    if text[pos] != ",":
                        break
                    pos = whitespace(pos+1)
                # Header is already decoded. The unresolved suffix is not reconstructed.
                return value, True
            value[key], pos = decoder.raw_decode(text, pos)
            pos = whitespace(pos)
            if text[pos] != ",":
                break
            pos += 1
    except (ValueError, IndexError):
        pass
    return value, True


def recover_page(text, number, *, estimate_chart_values=False):
    value, truncated = response_fragments(text)
    if value.get("schema_version") != "pdf-content-v1" or value.get("pdf_page_number") != number:
        return None, None
    blocks = value.get("blocks")
    if not isinstance(blocks, list):
        return None, None
    # A forbidden estimate or foreign page cannot be made acceptable by recovery.
    if any(isinstance(b, dict) and (b.get("pdf_page_number") != number or
        (b.get("estimated_chart_values") and not estimate_chart_values)) for b in blocks):
        return None, None
    kept, rejected, degraded, positions, ids = [], [], [], [], set()
    for index, raw in enumerate(blocks):
        if not isinstance(raw, dict):
            rejected.append({"index": index, "reason": "Not a content block"})
            continue
        try:
            block = ContentBlock.model_validate(raw).model_dump(mode="json")
        except ValueError:
            # Keep already complete table wording, but never claim its invalid topology is valid.
            if raw.get("block_type") != "table" or not isinstance(raw.get("table"), dict):
                rejected.append({"index": index, "block_id": raw.get("block_id"), "reason": "Block failed validation"})
                continue
            cells = raw["table"].get("cells")
            if not isinstance(cells, list) or not cells or any(not isinstance(c, dict) or
                not isinstance(c.get("text"), str) or type(c.get("row")) is not int or
                type(c.get("column")) is not int for c in cells):
                rejected.append({"index": index, "block_id": raw.get("block_id"), "reason": "Invalid table wording"})
                continue
            if not isinstance(raw.get("uncertainty_notes"), list):
                rejected.append({"index": index, "block_id": raw.get("block_id"), "reason": "Invalid table notes"})
                continue
            wording = [c["text"] for c in sorted(cells, key=lambda c: (c["row"], c["column"]))]
            if isinstance(raw.get("text"), str) and raw["text"]:
                wording.insert(0, raw["text"])
            fallback = {**raw, "block_type": "other", "table": None,
                "text": "\n".join(wording),
                "uncertainty_notes": [*raw.get("uncertainty_notes", []),
                    "Invalid table structure: complete cell wording retained as text; grid unresolved. See raw response and source image."],
                "visual_extraction_notes": "Cell wording retained; row/column spans could not be validated."}
            try:
                block = ContentBlock.model_validate(fallback).model_dump(mode="json")
            except (ValueError, TypeError):
                rejected.append({"index": index, "block_id": raw.get("block_id"), "reason": "Fallback failed validation"})
                continue
            degraded.append(block["block_id"])
        if block["block_id"] in ids:
            rejected.append({"index": index, "block_id": block["block_id"], "reason": "Duplicate block ID"})
            continue
        ids.add(block["block_id"])
        kept.append(block)
    if not kept:
        return None, None
    kept.sort(key=lambda b: b["reading_order"])
    for order, block in enumerate(kept):
        positions.append({"block_id": block["block_id"], "model_position": block["reading_order"], "retained_position": order})
        block["reading_order"] = order
    label = value.get("printed_page_label")
    result = {"schema_version": "pdf-content-v1", "pdf_page_number": number,
        "printed_page_label": label if isinstance(label, str) else None, "status": "partial", "blocks": kept,
        "uncertainty_notes": ["Recovered complete response blocks after a validation/API failure; page remains unresolved."]}
    trace = {"version": VERSION, "pdf_page_number": number, "truncated_json": truncated,
        "retained_block_ids": [b["block_id"] for b in kept], "rejected_blocks": rejected,
        "tables_retained_as_unstructured_text": degraded, "position_mapping": positions,
        "raw_response_is_authoritative_for_model_evaluation": True}
    return PageExtraction.model_validate(result), trace
