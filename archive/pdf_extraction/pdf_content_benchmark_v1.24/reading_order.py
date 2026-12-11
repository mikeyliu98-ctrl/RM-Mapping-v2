"""Occurrence-aware source-line order checks and reversible, measured text splits.

The source layout remains fallible evidence, not a reading-order reference or a
completeness certificate. Nothing here changes a raw response or approves a page.
Only source-supported typography and paired footnote markers are normalized for alignment;
every emitted text fragment is a slice of the original response string.
"""
from copy import deepcopy
import hashlib
import json
import math
import re

from .evaluation import block_text
from .layout import derived_layout
from .text_alignment import comparison_text, footnote_markers, lex_with_source_spans

VERSION = "source-line-reading-order-v3"
RULES4_VERSION = "source-line-reading-order-v4.2"
_LEX = re.compile(r"\w+|[^\w\s]", re.UNICODE)
_CAPTIONS = {"picture_caption", "photo_caption", "photograph_caption"}


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def _lex(text, markers=(), vocabulary=()):
    return lex_with_source_spans(text, markers, vocabulary)


def _box(box):
    return isinstance(box, dict) and all(isinstance(box.get(k), (float, int)) and math.isfinite(box[k])
        for k in ("x0", "y0", "x1", "y1")) and box["x0"] < box["x1"] and box["y0"] < box["y1"]


def _key(region):
    box = region["bbox"]
    return (region["band"], 2 if region.get("role") == "footnote" else region.get("column") or 0,
        box["y0"], box["x0"])


def _group(region):
    return (region["band"], region.get("column"), region.get("role"))


def _contains(outer, inner):
    x, y = (inner["x0"]+inner["x1"])/2, (inner["y0"]+inner["y1"])/2
    return outer["x0"] <= x <= outer["x1"] and outer["y0"] <= y <= outer["y1"]


def _prepare(page, prepared):
    regions, layout = derived_layout(prepared)
    excluded = {r.get("region_id") for r in prepared.get("source_regions", [])
        if prepared.get("visual_content_policy") == "text_and_chart_tables" and r.get("role") in _CAPTIONS}
    uncertain = {t.get("table_id") for t in prepared.get("table_detection_candidates", []) if not t.get("structure_supplied", False)}
    tables = [r for r in regions if r.get("kind") == "native_table" and _box(r.get("bbox"))
        and r.get("region_id") not in uncertain]
    lines, skipped = [], []
    for r in regions:
        if r.get("kind") != "native_line" or not r.get("text", "").strip() or r.get("region_id") in excluded:
            continue
        if not _box(r.get("bbox")) or not isinstance(r.get("band"), (float, int)):
            skipped.append(r.get("region_id"))
            continue
        r["table_region_id"] = next((t.get("region_id") for t in tables if _contains(t["bbox"], r["bbox"])), None)
        lines.append(r)
    blocks = sorted(page.get("blocks", []), key=lambda b: b.get("reading_order", 0))
    markers = footnote_markers(regions)
    output_text = comparison_text("\n".join(block_text(block) for block in blocks), markers)
    vocabulary = {match.group() for match in _LEX.finditer(output_text) if any(c.isalnum() for c in match.group())}
    stream, entries = [], []
    for block in blocks:
        text = block_text(block)
        lexed = _lex(text, markers, vocabulary)
        entry = {"block": block, "text": text, "lexed": lexed, "start": len(stream), "end": len(stream)+len(lexed)}
        entries.append(entry)
        stream.extend(t[0] for t in lexed)
    cell_anchors = {}
    if _rules4(prepared):
        for anchor in prepared.get("validated_table_cell_source_anchors", []):
            rid = anchor.get("source_region_id")
            if rid in cell_anchors:
                cell_anchors[rid] = None
                continue
            choices = []
            for entry in entries:
                block = entry["block"]
                if block.get("block_id") != anchor.get("output_block_id") or not block.get("table"):
                    continue
                cells = sorted(block["table"]["cells"], key=lambda c:(c["row"],c["column"]))
                lengths = [len(_lex(c["text"], markers, vocabulary)) for c in cells]
                if sum(lengths) != len(entry["lexed"]):
                    continue
                cursor = entry["start"]
                for cell, length in zip(cells, lengths):
                    if ((cell["row"],cell["column"]) == (anchor.get("row"),anchor.get("column"))
                            and cell["text"] == anchor.get("exact_cell_text")):
                        choices.append((cursor,cursor+length))
                    cursor += length
            cell_anchors[rid] = choices[0] if len(choices)==1 else None
    rows = []
    for source in sorted(lines, key=_key):
        phrase = [t[0] for t in _lex(source["text"], markers, vocabulary)]
        candidates = [(i, i+len(phrase)) for i in range(len(stream)-len(phrase)+1)
            if stream[i:i+len(phrase)] == phrase]
        # IDs are never sufficient alone: the complete source-line wording must
        # occur in that block. They disambiguate separately located repetitions.
        claimed = [e for e in entries if source["region_id"] in e["block"].get("source_region_ids", [])]
        supported = [c for c in candidates if any(e["start"] <= c[0] and c[1] <= e["end"] for e in claimed)]
        choices = supported or candidates
        cell_span = cell_anchors.get(source["region_id"])
        if cell_span is not None:
            choices = [c for c in choices if cell_span[0] <= c[0] and c[1] <= cell_span[1]]
        rows.append({"source": source, "candidates": choices,
            "matching_basis": "exact_line_in_source_proved_table_cell" if cell_span is not None else
                "exact_line_and_source_region_id" if supported else "exact_line_occurrence"})
    # Assign no output occurrence twice. A unique, independently grounded line
    # can resolve another identical source line; unresolved alternatives survive.
    assigned = {}
    while True:
        changed = False
        for row in rows:
            rid = row["source"]["region_id"]
            if rid in assigned:
                continue
            available = [c for c in row["candidates"] if not any(c[0] < b and a < c[1] for a, b in assigned.values())]
            if len(available) == 1:
                # Two simultaneously unique source occurrences competing for
                # the same output cannot both be considered resolved.
                contenders = [other for other in rows if other is not row and other["source"]["region_id"] not in assigned
                    and other["candidates"] == available]
                if contenders:
                    continue
                assigned[rid] = available[0]
                changed = True
        if not changed:
            break
    for row in rows:
        row["span"] = assigned.get(row["source"]["region_id"])
    return rows, entries, regions, layout, skipped


def _evidence(row):
    source = row["source"]
    return {"region_id": source["region_id"], "text": source["text"], "bbox": source["bbox"],
        "band": source["band"], "column": source.get("column"), "role": source.get("role"),
        "output_token_span": list(row["span"]), "matching_basis": row["matching_basis"]}


def _row_endings(rows):
    """Measured numeric row endings do not establish independent prose columns."""
    left = [r for r in rows if r["source"].get("column") == 0]
    right = [r for r in rows if r["source"].get("column") == 1]
    numeric = [r for r in right if re.fullmatch(r"\s*\d+(?:[–-]\d+)?\s*", r["source"].get("text", ""))]
    return (len(left) >= 3 and len(right) >= 3 and len(numeric) >= len(right)*.8
        and sum(any(abs(a["source"]["bbox"]["y0"]-b["source"]["bbox"]["y0"]) < 15 for a in left) for b in numeric) >= len(numeric)*.8)


def _rules4(prepared):
    return prepared.get("content_rules_version", 1) >= 4 and prepared.get("visual_content_policy") == "text_and_chart_tables"


def _toc_row_associations(rows, entries):
    """Prove measured numeric row endings inside authoritative list wording.

    No expected titles, numbers or document identity is supplied. Every native
    source line must already have its own output occurrence; row grouping uses
    source y positions and exact complete heading-plus-number token sequences.
    """
    result = {"check": "measured_list_row_associations", "proved": False, "rows": [],
        "source_region_ids": [r["source"]["region_id"] for r in rows], "fidelity_certified": False}
    if any(r["span"] is None for r in rows):
        return result | {"reason": "source_line_missing_or_ambiguous"}
    left = [r for r in rows if r["source"].get("column") == 0]
    right = sorted((r for r in rows if r["source"].get("column") == 1), key=lambda r: r["source"]["bbox"]["y0"])
    if len(right) < 3 or any(not re.fullmatch(r"\s*\d+(?:[–-]\d+)?\s*", r["source"]["text"]) for r in right):
        return result | {"reason": "right_column_not_unambiguously_numeric_row_endings"}
    centers = [(r["source"]["bbox"]["y0"]+r["source"]["bbox"]["y1"])/2 for r in right]
    if any(a >= b for a, b in zip(centers, centers[1:])):
        return result | {"reason": "source_row_positions_not_distinct"}
    list_entries = [e for e in entries if e["block"].get("block_type") == "list"]
    if not list_entries:
        return result | {"reason": "no_authoritative_list_structure"}
    for entry in list_entries:
        block = entry["block"]
        if block.get("text") and block.get("list_items") and (
            [t[0] for t in _lex(block["text"])] != [t[0] for t in _lex("\n".join(block["list_items"]))]):
            return result | {"reason": "list_items_disagree_with_authoritative_text"}
    assigned, output_spans = set(), []
    for index, number in enumerate(right):
        low = (centers[index-1]+centers[index])/2 if index else centers[0]-(centers[1]-centers[0])/2
        high = (centers[index]+centers[index+1])/2 if index+1 < len(centers) else centers[-1]+(centers[-1]-centers[-2])/2
        heading = sorted((r for r in left if low <= (r["source"]["bbox"]["y0"]+r["source"]["bbox"]["y1"])/2 < high),
            key=lambda r: (r["source"]["bbox"]["y0"], r["source"]["bbox"]["x0"]))
        if not heading:
            return result | {"reason": "numeric_row_has_no_measured_heading"}
        if not any(abs(r["source"]["bbox"]["y0"]-number["source"]["bbox"]["y0"]) < 15 for r in heading):
            return result | {"reason": "heading_and_number_not_source_aligned"}
        text = " ".join(r["source"]["text"].strip() for r in heading)+" "+number["source"]["text"].strip()
        phrase = [t[0] for t in _lex(text)]
        matches = []
        for entry in list_entries:
            words = [t[0] for t in entry["lexed"]]
            matches += [(entry, (entry["start"]+i, entry["start"]+i+len(phrase)))
                for i in range(len(words)-len(phrase)+1) if words[i:i+len(phrase)] == phrase]
        if len(matches) != 1:
            return result | {"reason": "heading_number_pair_missing_or_ambiguous", "failed_source_row": text}
        entry, span = matches[0]
        if any(not (span[0] <= r["span"][0] and r["span"][1] <= span[1]) for r in heading+[number]):
            return result | {"reason": "paired_output_does_not_own_all_source_occurrences", "failed_source_row": text}
        if any(span[0] < b and a < span[1] for a,b in output_spans):
            return result | {"reason": "source_rows_compete_for_one_output_occurrence"}
        assigned.update(r["source"]["region_id"] for r in heading+[number])
        output_spans.append(span)
        result["rows"].append({"heading_source_region_ids": [r["source"]["region_id"] for r in heading],
            "number_source_region_id": number["source"]["region_id"], "source_row_text": text,
            "number_source_bbox": number["source"]["bbox"], "output_token_span": list(span),
            "model_block_id_for_trace_only": entry["block"]["block_id"]})
    if any(a[1] > b[0] for a,b in zip(output_spans, output_spans[1:])):
        return result | {"reason": "source_row_order_changed"}
    first_y = min(r["source"]["bbox"]["y0"] for r in left if r["source"]["region_id"] in assigned)
    last_y = max(r["source"]["bbox"]["y1"] for r in left if r["source"]["region_id"] in assigned)
    for row in rows:
        if row["source"]["region_id"] in assigned:
            continue
        box = row["source"]["bbox"]
        if box["y1"] <= first_y and row["span"][1] <= output_spans[0][0]:
            continue
        if box["y0"] >= last_y and row["span"][0] >= output_spans[-1][1]:
            continue
        return result | {"reason": "unaccounted_or_misordered_nonrow_source_line", "region_id": row["source"]["region_id"]}
    return result | {"proved": True, "reason": "all_measured_row_pairs_and_outside_source_lines_preserve_order"}


def _toc_block_row_associations(rows, entries):
    """Prove one exact measured heading/destination row per plain output block.

    Reuse the unchanged list proof's measured source row geometry and occurrence
    ownership, then require each complete source row to occupy one whole heading
    or paragraph block. Only whitespace varies; no punctuation, cross-block
    pairing, inferred number, or segmentation rewrite is permitted.
    """
    eligible = [entry for entry in entries if entry["block"].get("block_type") in {"heading", "paragraph"}
        and not entry["block"].get("list_items") and entry["block"].get("table") is None
        and isinstance(entry["block"].get("text"), str) and entry["block"]["text"].strip()]
    # This adaptation is local proof data. Authoritative blocks remain untouched.
    proof_entries = [{**entry, "block":{**entry["block"], "block_type":"list"}} for entry in eligible]
    proof = _toc_row_associations(rows, proof_entries)
    proof.update(check="measured_block_row_associations", one_row_per_authoritative_block=False,
        no_cross_block_pairs=True, wording_comparison="Exact source wording; whitespace only")
    if not proof["proved"]:
        return proof
    used, exact_rows = set(), []
    normal = lambda text:" ".join(text.split())
    for row in proof["rows"]:
        span = tuple(row["output_token_span"])
        matches = [entry for entry in eligible if (entry["start"],entry["end"]) == span]
        if len(matches) != 1 or span in used:
            return proof | {"proved":False, "reason":"source_row_does_not_occupy_one_distinct_whole_block"}
        entry = matches[0]
        if normal(entry["block"]["text"]) != normal(row["source_row_text"]):
            return proof | {"proved":False, "reason":"row_block_wording_differs_from_exact_source"}
        used.add(span)
        exact_rows.append({**row, "output_block_type":entry["block"]["block_type"],
            "whole_authoritative_block_matched":True, "whitespace_only_variation":True})
    first, last = proof["rows"][0]["output_token_span"][0], proof["rows"][-1]["output_token_span"][1]
    if any(entry["end"] > first and entry["start"] < last and (entry["start"],entry["end"]) not in used
        for entry in entries if entry["lexed"]):
        return proof | {"proved":False, "reason":"extra_authoritative_block_interrupts_measured_rows"}
    return proof | {"rows":exact_rows, "one_row_per_authoritative_block":True,
        "reason":"all_measured_source_rows_exact_in_distinct_ordered_heading_or_paragraph_blocks"}


def _chart_metric_field_matches(prepared, rows, entries):
    """Map only exact source-confirmed metrics to the same structured data row.

    This supplies a measured row-order anchor where faithful field conversion
    changes contiguous wording. It never exempts surrounding prose, invents a
    metric, copies reference answers, or treats a word bag as a table match.
    """
    requirements = prepared.get("visual_requirements") or []
    if isinstance(requirements, dict):
        requirements = requirements.get("requirements", [])
    by_id = {r["source"]["region_id"]: r for r in rows}
    images = {r.get("ref"): r for r in prepared.get("source_images", [])}
    markers = footnote_markers([r["source"] for r in rows])
    vocabulary = {t[0] for entry in entries for t in entry["lexed"] if any(c.isalnum() for c in t[0])}
    evidence, used = [], set()
    normal = lambda value: " ".join(value.split())
    for requirement in requirements:
        if requirement.get("kind") not in {"chart_table", "infographic_metrics", "schematic_metrics"} or not _box(requirement.get("bbox")):
            continue
        source_ids = requirement.get("source_region_ids") or []
        for metric in requirement.get("printed_metrics") or []:
            if (not isinstance(metric, dict) or any(not isinstance(metric.get(k), str) for k in ("category", "value", "unit")) or
                not metric["category"].strip() or not metric["value"].strip() or
                ("series" in metric and not isinstance(metric["series"], str))):
                continue
            unit = metric["unit"].strip()
            wording = metric["value"].strip()+(" "+unit if unit and unit not in metric["value"] else "")+" "+metric["category"].strip()
            sources = [by_id[rid] for rid in source_ids if rid in by_id and
                _contains(requirement["bbox"], by_id[rid]["source"]["bbox"]) and normal(by_id[rid]["source"]["text"]) == normal(wording)]
            if len(sources) != 1 or sources[0]["span"] is not None:
                continue
            source = sources[0]
            matches = []
            for entry in entries:
                block = entry["block"]
                note = block.get("visual_extraction_notes") or ""
                table = block.get("table")
                image = images.get(block.get("source_image_ref"))
                if (block.get("block_type") != "table" or not note.lstrip().casefold().startswith("chart data:") or
                    not table or table.get("column_count") != 4 or source["source"]["region_id"] not in block.get("source_region_ids", []) or
                    not image or not _box(image.get("bbox")) or not _contains(image["bbox"], source["source"]["bbox"])):
                    continue
                cells = sorted(table["cells"], key=lambda c: (c["row"], c["column"]))
                headers = [c for c in cells if c["row"] == 0]
                if ([c["text"] for c in headers] != ["Category", "Series", "Value", "Unit"] or
                    any(c["row_span"] != 1 or c["column_span"] != 1 or not c["is_header"] for c in headers)):
                    continue
                cursor = entry["start"]
                for row_number in range(table["row_count"]):
                    row_cells = [c for c in cells if c["row"] == row_number]
                    count = sum(len(_lex(c["text"], markers, vocabulary)) for c in row_cells)
                    span, cursor = (cursor, cursor+count), cursor+count
                    if row_number == 0 or [c["column"] for c in row_cells] != [0,1,2,3] or any(c["row_span"] != 1 or c["column_span"] != 1 for c in row_cells):
                        continue
                    fields = dict(zip(("category", "series", "value", "unit"), (normal(c["text"]) for c in row_cells)))
                    if (all(fields[k] == normal(metric[k]) for k in ("category", "value", "unit")) and
                        fields["series"] == normal(metric.get("series", ""))):
                        matches.append((entry, row_number, span, fields))
            if len(matches) != 1:
                continue
            entry, row_number, span, fields = matches[0]
            identity = (entry["block"]["block_id"], row_number)
            if identity in used:
                continue
            used.add(identity)
            source.update(span=span, matching_basis="exact_source_chart_fields_same_row")
            evidence.append({"requirement_id": requirement.get("requirement_id"),
                "source_region_id": source["source"]["region_id"], "source_bbox": source["source"]["bbox"],
                "source_wording": source["source"]["text"], "source_fields": deepcopy(metric),
                "output_fields": fields, "output_token_span": list(span), "output_table_row": row_number,
                "model_block_id_for_trace_only": entry["block"]["block_id"], "fidelity_certified": False})
    return evidence


def _analysis(page, prepared):
    rows, entries, regions, layout, skipped = _prepare(page, prepared)
    rules4 = _rules4(prepared)
    metric_matches = _chart_metric_field_matches(prepared, rows, entries) if rules4 else []
    matched = [r for r in rows if r["span"] is not None]
    anchors = list(matched)
    by_id = {r.get("region_id"): r for r in regions}
    for entry in entries:
        block = entry["block"]
        if block.get("block_type") not in {"image", "diagram", "chart"} or entry["lexed"]:
            continue
        images = [by_id[rid] for rid in block.get("source_region_ids", []) if rid in by_id
            and by_id[rid].get("kind") == "embedded_image" and _box(by_id[rid].get("bbox"))
            and isinstance(by_id[rid].get("band"), (int, float))]
        if len(images) == 1:
            source = dict(images[0], text="", table_region_id=None)
            # A portrait can start in the top margin but belong to a measured
            # composite quote panel. Its tall bbox is not a running header.
            panels = [(i, band) for i, band in enumerate(layout.get("spanning_bands", []))
                if band.get("role") == "spanning_figure" and _box(band.get("bbox"))
                and all(band["bbox"][k]-.8 <= source["bbox"][k] if k.endswith("0")
                    else source["bbox"][k] <= band["bbox"][k]+.8 for k in ("x0", "y0", "x1", "y1"))]
            if panels:
                source.update(band=panels[0][0]*2+1, column=None, role="spanning_figure")
            elif source.get("role") in {"header", "footer"}:
                continue  # A margin-starting asset alone supplies no body flow.
            anchors.append({"source": source, "span": (entry["start"]-.25, entry["start"]-.25),
                "matching_basis": "measured_source_image_id"})
    anchors.sort(key=lambda r: _key(r["source"]))
    issues, unconstrained, toc_checks = [], [], []

    def inversion(kind, earlier, later):
        if earlier["span"][0] > later["span"][0]:
            issues.append({"kind": kind, "earlier_source_after_later": _evidence(earlier),
                "later_source_before_earlier": _evidence(later)})

    bands = sorted({r["source"]["band"] for r in anchors})
    for band in bands:
        members = [r for r in anchors if r["source"]["band"] == band]
        roles = {r["source"].get("role") for r in members}
        # A composite illustration/table has no proven linear internal flow.
        # Header items also have no required order relative to a page label.
        if roles <= {"header", "footer", "spanning_figure", "table"}:
            continue
        if _row_endings(members):
            proof = _toc_row_associations([r for r in rows if r["source"]["band"] == band], entries) if rules4 else None
            if proof is not None and proof.get("reason") == "no_authoritative_list_structure":
                block_proof = _toc_block_row_associations([r for r in rows if r["source"]["band"] == band], entries)
                if block_proof["proved"]:
                    proof = block_proof
                else:
                    proof = proof | {"block_row_fallback":block_proof}
            if proof is not None:
                toc_checks.append({"band": band, **proof})
            if proof is None or not proof["proved"]:
                unconstrained.append({"band": band, "reason": "aligned_numeric_row_endings_require_structured_row_order",
                    **({"structural_check": proof} if proof is not None else {})})
            continue
        left = [r for r in members if r["source"].get("column") == 0]
        right = [r for r in members if r["source"].get("column") == 1]
        if left and right:
            inversion("within_column_band", max(left, key=lambda r: r["span"][0]), min(right, key=lambda r: r["span"][0]))
        for column in (0, 1, None):
            flow = [r for r in members if r["source"].get("column") == column
                and r["source"].get("role") not in {"header", "footer", "spanning_figure", "table"}]
            for earlier, later in zip(flow, flow[1:]):
                a, b = earlier["source"], later["source"]
                if a.get("table_region_id") and a["table_region_id"] == b.get("table_region_id"):
                    continue
                if column is None and abs(a["bbox"]["x0"]-b["bbox"]["x0"]) > 20:
                    continue  # No measured single column links separate boxes.
                inversion("within_column_source_sequence", earlier, later)
    for earlier_band, later_band in zip(bands, bands[1:]):
        earlier = max((r for r in anchors if r["source"]["band"] == earlier_band), key=lambda r: r["span"][0])
        later = min((r for r in anchors if r["source"]["band"] == later_band), key=lambda r: r["span"][0])
        inversion("between_source_bands", earlier, later)
    unresolved = [{"region_id": r["source"]["region_id"], "text": r["source"]["text"], "bbox": r["source"]["bbox"],
        "candidate_count": len(r["candidates"]), "reason": "ambiguous_or_reused_occurrence" if r["candidates"] else "source_line_not_aligned"}
        for r in rows if r["span"] is None]
    flags = (["column_order_disagreement"] if issues else [])
    if unresolved or skipped:
        flags.append("reading_order_alignment_incomplete")
    if unconstrained:
        flags.append("reading_order_structure_unresolved")
    result = {"version": RULES4_VERSION if rules4 else VERSION, "pdf_page_number": page.get("pdf_page_number"), "flags": flags, "issues": issues,
        "requires_review": bool(flags), "matched_source_line_occurrences": len(matched),
        "expected_source_line_occurrences": len(rows), "unresolved_source_lines": unresolved,
        "unpositioned_source_region_ids": skipped, "layout": layout,
        "unresolved_order_regions": unconstrained,
        "matched_lines": [_evidence(r) for r in matched], "fidelity_certified": False,
        "authoritative_text_changed": False,
        "limitations": "Exact source-line matches and measured geometry supply order evidence only. Separate repetitions require separate output spans. Ambiguous/unmatched lines are unresolved; absence of a flag does not certify source completeness or layout correctness."}
    if rules4:
        result["structured_source_checks"] = {"toc_row_associations": toc_checks, "chart_metric_field_matches": metric_matches,
            "source_fields_verified_from_native_wording": True, "authoritative_text_changed": False, "fidelity_certified": False}
    return result, rows, entries, anchors


def audit_reading_order(page, prepared):
    """Return occurrence-preserving order evidence; never mutate either input."""
    if page.get("pdf_page_number") != prepared.get("pdf_page_number"):
        raise ValueError("Reading-order evidence belongs to a different PDF page")
    return _analysis(page, prepared)[0]


def _aligned_block(entry, rows):
    selected = [r for r in rows if r["span"] is not None and entry["start"] <= r["span"][0]
        and r["span"][1] <= entry["end"]]
    selected.sort(key=lambda r: r["span"][0])
    cursor = entry["start"]
    for row in selected:
        if row["span"][0] != cursor:
            return None
        cursor = row["span"][1]
    return selected if selected and cursor == entry["end"] else None


def _union(rows):
    boxes = [r["source"]["bbox"] for r in rows]
    return {"x0": min(b["x0"] for b in boxes), "y0": min(b["y0"] for b in boxes),
        "x1": max(b["x1"] for b in boxes), "y1": max(b["y1"] for b in boxes)}


def split_cross_column_blocks(page, prepared):
    """Return a copy plus ledger; split only completely aligned plain paragraphs.

    Safe, complete source alignment also permits a deterministic whole-page order
    correction. Any ambiguous/unmatched source line, ungrounded block, or remaining
    interleaved source interval prevents that reorder. No guessed boxes or text.
    """
    before = audit_reading_order(page, prepared)
    copied = deepcopy(page)
    _, rows, entries, _ = _analysis(page, prepared)
    structured_row_spans = {tuple(row["output_token_span"])
        for proof in before.get("structured_source_checks", {}).get("toc_row_associations", [])
        if proof.get("proved") and proof.get("check") == "measured_block_row_associations"
        for row in proof.get("rows", []) if row.get("whole_authoritative_block_matched")}
    ledger = {"version": RULES4_VERSION if _rules4(prepared) else VERSION, "pdf_page_number": page.get("pdf_page_number"), "original_page_sha256": _digest(page),
        "splits": [], "reordered_blocks": [], "issues": [], "transformed": False,
        "raw_response_changed": False, "acceptance_changed": False, "text_slices_preserved_exactly": True}
    used_ids = {b["block_id"] for b in copied.get("blocks", [])}
    blocks = []
    for entry in entries:
        original = entry["block"]
        aligned = _aligned_block(entry, rows)
        columns = {r["source"].get("column") for r in aligned or [] if r["source"].get("column") is not None}
        claimed_columns = {r["source"].get("column") for r in rows
            if r["source"]["region_id"] in original.get("source_region_ids", [])}
        eligible = original.get("block_type") == "paragraph" and not original.get("table") and not original.get("list_items")
        eligible = eligible and not before["unresolved_order_regions"] and (entry["start"],entry["end"]) not in structured_row_spans
        if not eligible or not aligned or len(columns) < 2:
            blocks.append(deepcopy(original))
            if eligible and not aligned and len(claimed_columns-{None}) > 1:
                ledger["issues"].append({"block_id": original["block_id"], "reason": "cross_column_text_not_completely_and_unambiguously_aligned"})
            continue
        groups = []
        for row in aligned:
            if not groups or _group(groups[-1][-1]["source"]) != _group(row["source"]):
                groups.append([])
            groups[-1].append(row)
        boundaries = [0]+[entry["lexed"][g[0]["span"][0]-entry["start"]][1] for g in groups[1:]]+[len(entry["text"])]
        parts = []
        for index, group in enumerate(groups):
            identity = original["block_id"]+f"::flow-{index+1}"
            while identity in used_ids:
                identity += "-derived"
            used_ids.add(identity)
            block = deepcopy(original)
            block.update(block_id=identity, text=entry["text"][boundaries[index]:boundaries[index+1]],
                bbox=_union(group), source_region_ids=[r["source"]["region_id"] for r in group])
            blocks.append(block)
            parts.append({"block_id": identity, "character_range": boundaries[index:index+2],
                "source_region_ids": block["source_region_ids"], "bbox": block["bbox"]})
        assert "".join(b["text"] for b in blocks[-len(parts):]) == original["text"]
        ledger["splits"].append({"original_block_id": original["block_id"], "original_text_sha256": hashlib.sha256(original["text"].encode()).hexdigest(), "parts": parts})
    for index, block in enumerate(blocks):
        block["reading_order"] = index
    copied["blocks"] = blocks
    interim, current_rows, current_entries, anchors = _analysis(copied, prepared)
    ranked = []
    reasons = []
    for entry in current_entries:
        aligned = _aligned_block(entry, current_rows)
        if aligned:
            roles = {r["source"].get("role") for r in aligned}
            bands = {r["source"]["band"] for r in aligned}
            if len(bands) == 1 and roles <= {"header", "footer", "spanning_figure", "table"}:
                # Preserve internal order in source objects with non-linear flow.
                keys = [(next(iter(bands)), 0, entry["block"]["reading_order"], 0)]
            else:
                keys = [_key(r["source"]) for r in aligned]
            ranked.append((min(keys), max(keys), entry["block"]))
        else:
            reasons.append({"block_id": entry["block"]["block_id"], "reason": "block_not_completely_aligned_for_reorder"})
    if interim["unresolved_source_lines"] or interim["unpositioned_source_region_ids"]:
        reasons.append({"reason": "source_lines_unresolved_for_reorder"})
    if interim["unresolved_order_regions"]:
        reasons.append({"reason": "source_structure_unresolved_for_reorder"})
    ranked.sort(key=lambda value: value[0])
    if any(a[1] >= b[0] for a, b in zip(ranked, ranked[1:])):
        reasons.append({"reason": "source_intervals_interleave_for_reorder"})
    if not reasons:
        for index, (_, _, block) in enumerate(ranked):
            if block["reading_order"] != index:
                ledger["reordered_blocks"].append({"block_id": block["block_id"], "original_reading_order": block["reading_order"], "reading_order": index})
            block["reading_order"] = index
        copied["blocks"] = [v[2] for v in ranked]
    elif interim["issues"]:
        ledger["issues"].extend(reasons)
    ledger["transformed"] = bool(ledger["splits"] or ledger["reordered_blocks"])
    if not ledger["transformed"]:
        copied = deepcopy(page)
    ledger["result_page_sha256"] = _digest(copied)
    ledger["audit_before"] = {k: before[k] for k in ("flags", "issues", "matched_source_line_occurrences", "expected_source_line_occurrences")}
    after = audit_reading_order(copied, prepared)
    ledger["audit_after"] = {k: after[k] for k in ("flags", "issues", "matched_source_line_occurrences", "expected_source_line_occurrences")}
    return copied, ledger
