"""Source-disagreement checks. These are review signals, never fidelity certificates."""
from collections import Counter
from copy import deepcopy
import re

from .evaluation import block_text, page_text, tokens
from .layout import derived_layout
from .uncertainty import page_uncertainty
from .visual_coverage import audit_visual_coverage, scoped_visual_evidence
from .reading_order import audit_reading_order
from .source_resolutions import resolution_audit
from .visual_output_policy import chart_contract_issues, picture_scope_assessment

VERSION = "source-disagreement-v4"
_SELECTIVE_VISUAL_POLICY = "text_and_chart_tables"
_PICTURE_CAPTION_ROLES = {"picture_caption", "photo_caption", "photograph_caption"}
_LIGATURES = str.maketrans({"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl", "ﬅ": "st", "ﬆ": "st"})
_SUPERSCRIPTS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")
_LIGATURE_SPLIT = re.compile(r"(\w*[ﬀﬁﬂﬃﬄﬅﬆ]\w*)\s+(\w+)")


def word_counts(text):
    return Counter(t for t in tokens(text) if any(c.isalnum() for c in t))


def discrepancies(expected, actual):
    missing = expected-actual
    return {"expected_word_occurrences": sum(expected.values()), "missing_word_occurrences": sum(missing.values()),
        "missing_words": [{"text": text, "count": count} for text, count in missing.items()],
        "word_occurrence_recall": sum((expected & actual).values())/sum(expected.values()) if expected else None}


def _footnotes(regions):
    body = [r for r in regions if r.get("kind") == "native_line" and r.get("font_size")
        and r.get("role") not in {"header", "footer"} and len(r.get("text", "")) > 20]
    sizes = sorted(r["font_size"] for r in body)
    size = sizes[len(sizes)//2] if sizes else None
    markers = set()
    for r in body:
        # Joined superscripts are normalized only when a smaller source footnote
        # supplies the same marker. Arbitrary product codes are not split.
        if size and r["font_size"] <= size*.85:
            match = re.match(r"^\s*([1-9]\d?)\s*(?:[A-Z][a-z]|A\b)", r.get("text", "").translate(_SUPERSCRIPTS))
            if match:
                markers.add(match[1])
    return markers


def _comparison_text(text, markers=(), vocabulary=()):
    # Expand only typographic glyph variants, not general compatibility Unicode.
    # Ligature-fragment joins require the resulting whole word in the other text.
    value = _LIGATURE_SPLIT.sub(lambda m: m.group(1)+m.group(2)
        if (m.group(1)+m.group(2)).translate(_LIGATURES) in vocabulary else m.group(0), text)
    value = value.translate(_LIGATURES).translate(_SUPERSCRIPTS)
    if markers:
        alternatives = "|".join(sorted(markers, key=len, reverse=True))
        value = re.sub(rf"(?<=[^\W\d_])({alternatives})(?=\W|$)", r" \1", value)
        value = re.sub(rf"(?<!\w)({alternatives})(?=[^\W\d_])", r"\1 ", value)
    return value


def _overlay_lines(regions):
    """Remove only collocated duplicate layers; repeated text elsewhere survives."""
    lines = [r for r in regions if r.get("kind") == "native_line" and r.get("bbox") and r.get("text")]
    effective = {r["region_id"]: r["text"] for r in lines}
    changes = []
    for a in lines:
        aa = a["bbox"]
        for b in lines:
            if a is b or not effective[a["region_id"]] or not effective[b["region_id"]]:
                continue
            bb = b["bbox"]
            if abs(aa["y0"]-bb["y0"]) > .8 or abs(aa["y1"]-bb["y1"]) > .8:
                continue
            at, bt = effective[a["region_id"]].strip(), effective[b["region_id"]].strip()
            if abs(aa["x0"]-bb["x0"]) <= .8 and aa["x1"] <= bb["x1"]+.8 and bt.startswith(at):
                if at == bt and a["region_id"] < b["region_id"]:
                    continue
                effective[a["region_id"]] = ""
                changes.append({"kind": "collocated_duplicate_layer", "region_id": a["region_id"],
                    "supported_by": b["region_id"], "original_text": a["text"], "comparison_text": ""})
            elif aa["x0"] < bb["x0"] < aa["x1"] and bb["x1"] > aa["x1"]:
                # Editors + overlapping ors:..., after the duplicate Edit layer
                # is removed. Trim only an actual letter suffix under shared pixels.
                first = re.match(r"[^\W\d_]+", bt)
                last = re.search(r"[^\W\d_]+$", at)
                if first and last and 2 <= len(first[0]) < len(last[0]) and last[0].endswith(first[0]):
                    effective[b["region_id"]] = bt[len(first[0]):]
                    changes.append({"kind": "collocated_suffix_layer", "region_id": b["region_id"],
                        "supported_by": a["region_id"], "original_text": b["text"], "comparison_text": effective[b["region_id"]]})
    return effective, changes


def _native_comparison(prepared, actual_text, regions):
    markers = _footnotes(regions)
    actual_value = _comparison_text(actual_text, markers)
    vocabulary = word_counts(actual_value)
    native_value = _comparison_text(prepared.get("native_text", ""), markers, vocabulary)
    expected = word_counts(native_value)
    effective, changes = _overlay_lines(regions)
    by_id = {r["region_id"]: r for r in regions if r.get("region_id")}
    for region_id in {c["region_id"] for c in changes}:
        original = word_counts(_comparison_text(by_id[region_id]["text"], markers, vocabulary))
        replacement = word_counts(_comparison_text(effective[region_id], markers, vocabulary))
        expected = (expected-original)+replacement
    actual = word_counts(actual_value)
    return expected, actual, {
        "version": "native-typography-comparison-v2" if prepared.get("source_comparison_version", 1) >= 2 else
            "native-typography-comparison-v1", "authoritative_text_changed": False,
        "footnote_markers": sorted(markers), "collocated_layer_adjustments": changes,
        "line_end_hyphen_adjustments": [],
        "ligature_expansion": True, "superscript_digit_expansion": True,
        "ligature_fragment_joins_require_matching_output_word": True,
        "limitations": "Source typography/overprint normalization is diagnostic only; real repeated locations and numeric marker counts are retained."}, markers, vocabulary


def _reading_order_issues(page, regions, markers, vocabulary, uncertain_table_ids=()):
    text = page_text(page)
    sequence = tokens(_comparison_text(text, markers))
    matched = []
    table_boxes = [r["bbox"] for r in regions if r.get("kind") == "native_table" and r.get("bbox")
        and r.get("region_id") not in uncertain_table_ids]

    def in_table(region):
        box = region.get("bbox")
        if not box:
            return False
        x, y = (box["x0"]+box["x1"])/2, (box["y0"]+box["y1"])/2
        return any(t["x0"] <= x <= t["x1"] and t["y0"] <= y <= t["y1"] for t in table_boxes)
    for region in regions:
        if region.get("kind") != "native_line" or region.get("role") in {"header", "footer", "footnote"}:
            continue
        phrase = tokens(_comparison_text(region.get("text", ""), markers, vocabulary))
        if len(phrase) < 3:
            continue
        starts = [i for i in range(len(sequence)-len(phrase)+1) if sequence[i:i+len(phrase)] == phrase]
        if len(starts) == 1 and region.get("band") is not None:
            matched.append({"region_id": region["region_id"], "band": region.get("band"),
                "column": region.get("column"), "output_position": starts[0], "text": region["text"],
                "source_kind": region["kind"], "source_bbox": region.get("bbox"), "inside_table": in_table(region)})
    # Empty photo blocks have a reading position too. Only exact known image
    # regions identify a column; a full-page image reference supplies no guessed box.
    by_id = {r.get("region_id"): r for r in regions}
    offset = 0
    for block in sorted(page.get("blocks", []), key=lambda b: b["reading_order"]):
        if block.get("block_type") in {"image", "diagram", "chart"}:
            for rid in block.get("source_region_ids", []):
                r = by_id.get(rid, {})
                if r.get("kind") == "embedded_image" and r.get("column") in (0, 1) and r.get("role") == "body":
                    matched.append({"region_id": rid, "band": r.get("band"), "column": r["column"],
                        "output_position": offset if block_text(block).strip() else offset-.5,
                        "text": block.get("text", ""), "source_kind": "embedded_image",
                        "source_bbox": r.get("bbox"), "inside_table": in_table(r),
                        "block_id": block.get("block_id")})
        offset += len(tokens(_comparison_text(block_text(block), markers)))
    order_issues = []
    bands = sorted({r["band"] for r in matched}, key=lambda x: (isinstance(x, str), x))
    for band in bands:
        left = [r for r in matched if r["band"] == band and r["column"] == 0]
        right = [r for r in matched if r["band"] == band and r["column"] == 1]
        if left and right and max(r["output_position"] for r in left) > min(r["output_position"] for r in right):
            order_issues.append({"kind": "within_column_band", "band": band,
                "left_line_after_right": max(left, key=lambda r: r["output_position"]),
                "right_line_before_left": min(right, key=lambda r: r["output_position"])})
        for column in (0, 1):
            flow = sorted((r for r in matched if r["band"] == band and r["column"] == column
                and r.get("source_bbox") and not r["inside_table"]),
                key=lambda r: (r["source_bbox"]["y0"], r["source_bbox"]["x0"]))
            # Logical table cell order can differ from glyph y positions, so table
            # interiors are checked by column precedence/structured cells instead.
            # Body captions and positioned images must still precede the text below.
            for earlier, later in zip(flow, flow[1:]):
                if earlier["output_position"] > later["output_position"]:
                    order_issues.append({"kind": "within_column_source_sequence", "band": band, "column": column,
                        "earlier_source_after_later": earlier, "later_source_before_earlier": later})
    for previous, following in zip(bands, bands[1:]):
        earlier = [r for r in matched if r["band"] == previous]
        later = [r for r in matched if r["band"] == following]
        if max(r["output_position"] for r in earlier) > min(r["output_position"] for r in later):
            order_issues.append({"kind": "between_source_bands", "previous_band": previous, "following_band": following,
                "earlier_source_after_later": max(earlier, key=lambda r: r["output_position"]),
                "later_source_before_earlier": min(later, key=lambda r: r["output_position"])})
    return order_issues


def _visual_scope(prepared, policy_diagnostics):
    """Separate declared exclusions from independently located source evidence.

    A model calling prose a picture caption cannot remove its words from native
    coverage checks. Only a retained source-region classification may do that.
    Exclusion counts and structural checks never certify source completeness.
    """
    policy = prepared.get("visual_content_policy", "all_content")
    diagnostics = policy_diagnostics if policy_diagnostics is not None else prepared.get("visual_policy_diagnostics")
    diagnostics = diagnostics or {}
    selective = policy == _SELECTIVE_VISUAL_POLICY
    by_id = {r.get("region_id"): r for r in prepared.get("source_regions", []) if r.get("region_id")}
    excluded_regions = {rid for rid, region in by_id.items()
        if selective and region.get("role") in _PICTURE_CAPTION_ROLES}
    exclusions, unverified = [], []
    for exclusion in (diagnostics.get("excluded_blocks", []) if selective else []):
        block = exclusion.get("original_block") or {}
        source_ids = block.get("source_region_ids") or []
        caption = block.get("block_type") == "caption" or "caption" in exclusion.get("reason", "")
        corroborated = bool(source_ids) and all(rid in excluded_regions for rid in source_ids)
        row = {"block_id": exclusion.get("block_id", block.get("block_id")),
            "reason": exclusion.get("reason"), "source_region_ids": list(source_ids),
            "source_corroborated_caption_exclusion": corroborated if caption else None}
        exclusions.append(row)
        if caption and not corroborated:
            unverified.append(row)
    flags = list(diagnostics.get("flags", [])) if selective else []
    if unverified:
        flags.append("caption_scope_requires_review")
    if selective and diagnostics.get("policy") not in {None, policy}:
        flags.append("visual_scope_configuration_disagreement")
    metadata = {"policy": policy, "picture_captions_in_scope": not selective,
        "pictures_without_text_in_scope": not selective,
        "chart_representation": "structured_data_table" if selective else "original_content_structure",
        "intentional_exclusions": exclusions,
        "source_classified_picture_caption_region_ids": sorted(excluded_regions),
        "unverified_caption_exclusions": unverified,
        "policy_diagnostic_flags": list(dict.fromkeys(flags)),
        "policy_diagnostic_issues": diagnostics.get("issues", []) if selective else [],
        "ocr_comparison_scope": "Whole-page OCR remains advisory; OCR text without caption localization is not silently filtered.",
        "picture_text_absence_certified": False,
        "exclusion_count_is_completeness": False, "source_classification_is_fidelity_certificate": False,
        "limitations": "Picture descriptions and picture captions are outside the selective output scope. Only source-classified caption regions are removed from native coverage expectations; model caption labels alone are insufficient. An empty OCR probe does not establish that a picture contains no text. Chart structure checks do not establish accurate values or complete chart discovery."}
    return excluded_regions, metadata


def audit_page(page, prepared, policy_diagnostics=None):
    literal_cell_reviews = []
    literal_cell_error = None
    source_flow_overrides = {}
    table_cell_source_anchors = []
    machine_review = None
    machine_error = None
    machine_scope_conflicts = []
    if prepared.get("source_machine_review"):
        try:
            from .source_refinement import validated_audit_review, source_review_audit_preparation
            machine_evidence = validated_audit_review(prepared)
            prepared, machine_decisions = source_review_audit_preparation(page, prepared, machine_evidence)
            for issue in machine_evidence["issues"]:
                if issue['kind'] != 'images':
                    continue
                negative = {'incidental_text', 'no_text'}
                if not all(r['classification']=='picture' and r['picture_scope'] in negative
                    and r['certainty']=='clear' and not r['uncertainty_notes'] for r in issue['readings']):
                    machine_scope_conflicts.append(issue['region_id'])
            machine_review = {"decisions":machine_decisions,"evidence_sha256":machine_evidence["evidence_sha256"],
                "conflicts":machine_evidence["issues"],"human_reviewed":False,"fidelity_certified":False}
        except (ValueError, KeyError, TypeError, OSError) as exc:
            machine_error = str(exc)
    for directory in prepared.get("literal_cell_review_directories", []):
        try:
            from .literal_cell_review import apply_literal_cell_review
            prepared, overrides, evidence = apply_literal_cell_review(page, prepared, directory)
            if set(source_flow_overrides).intersection(overrides):
                raise ValueError("Multiple literal-cell reviews claim the same source line")
            source_flow_overrides.update(overrides)
            table_cell_source_anchors.extend(evidence["table_cell_source_anchors"])
            literal_cell_reviews.append(evidence)
        except (ValueError, KeyError, TypeError, OSError) as exc:
            literal_cell_error = str(exc)
    text = page_text(page)
    regions, layout = derived_layout(prepared)
    excluded_regions, scope = _visual_scope(prepared, policy_diagnostics)
    native, actual, normalization, markers, vocabulary = _native_comparison(prepared, text, regions)
    # Count source locations once. Repeated wording in body prose remains an
    # expectation even when the same wording occurs in an excluded caption.
    effective, _ = _overlay_lines(regions)
    excluded_native = Counter()
    for region in regions:
        if region.get("region_id") in excluded_regions and region.get("kind") == "native_line":
            excluded_native += word_counts(_comparison_text(effective.get(region["region_id"], region.get("text", "")),
                markers, vocabulary))
    native -= excluded_native
    if prepared.get("source_comparison_version", 1) >= 2 and prepared.get("native_reliable"):
        if prepared.get("source_comparison_version", 1) >= 3:
            from .balanced import normalize_complete_cells
            native, normalization["complete_cell_hyphen_adjustments"] = normalize_complete_cells(native, page,
                {**prepared, "source_regions": [r for r in regions if r.get("region_id") not in excluded_regions]}, markers, vocabulary)
        from .hyphenation import match_line_hyphens
        native, normalization["line_end_hyphen_adjustments"] = match_line_hyphens(native, actual,
            _comparison_text(prepared.get("native_text", ""), markers, vocabulary),
            [r for r in regions if r.get("region_id") not in excluded_regions])
        if prepared.get("source_comparison_version", 1) >= 3:
            from .hyphenation import match_scoped_hyphens
            native, extra = match_scoped_hyphens(native, actual,
                [r for r in regions if r.get("region_id") not in excluded_regions],
                prepared.get("table_detection_candidates", []))
            normalization["line_end_hyphen_adjustments"].extend(extra)
            normalization["version"] = "native-typography-comparison-v3"
    normalization["scope_excluded_native_word_occurrences"] = sum(excluded_native.values())
    normalization["scope_excluded_native_region_ids"] = sorted(excluded_regions)
    native_check = discrepancies(native, actual) if prepared.get("native_reliable") else None
    # OCR remains fallible; never deduplicate recognizer output without source geometry.
    ocr_check = discrepancies(word_counts(_comparison_text(prepared.get("ocr_text") or "", markers, vocabulary)), actual) if prepared.get("ocr_text") else None
    flags = list(scope["policy_diagnostic_flags"])
    if machine_error:
        flags.append("invalid_machine_source_review")
    if machine_scope_conflicts:
        flags.append("machine_picture_scope_conflict")
    if literal_cell_error:
        flags.append("invalid_literal_cell_review")
    picture_scope = None
    if prepared.get("content_rules_version", 1) >= 4 and scope["policy"] == _SELECTIVE_VISUAL_POLICY:
        picture_scope = picture_scope_assessment(page, prepared, policy_ledger=policy_diagnostics or prepared.get("visual_policy_diagnostics"))
        flags.extend(picture_scope["flags"])
        scope.update(picture_scope=picture_scope, picture_sentence_minimum=1,
            native_body_overlays_preserved=True, charts_and_meaningful_data_diagrams_in_scope=True,
            picture_classification_is_machine_judgment=True, picture_classification_is_fidelity_certificate=False)
    if native_check and native_check["missing_word_occurrences"]:
        flags.append("native_text_disagreement")
    if ocr_check and ocr_check["missing_word_occurrences"]:
        flags.append("ocr_text_disagreement")
    order_issues = _reading_order_issues(page, [r for r in regions if r.get("region_id") not in excluded_regions], markers, vocabulary,
        {t["table_id"] for t in prepared.get("table_detection_candidates", []) if not t.get("structure_supplied", False)})
    if order_issues:
        flags.append("column_order_disagreement")
    flow_prepared = {**prepared, "source_regions": [r for r in regions if r.get("region_id") not in excluded_regions]}
    if source_flow_overrides:
        flow_prepared = deepcopy(flow_prepared)
        for region in flow_prepared["source_regions"]:
            if region["region_id"] in source_flow_overrides:
                region["original_native_text"] = region["text"]
                region["text"] = source_flow_overrides[region["region_id"]]
                region["source_text_basis"] = "Literal whole-cell OCR, exact source path and exact output-cell proof; native text itself unchanged"
    if table_cell_source_anchors:
        flow_prepared = deepcopy(flow_prepared)
        flow_prepared["validated_table_cell_source_anchors"] = table_cell_source_anchors
    source_flow = (audit_reading_order(page, flow_prepared) if prepared.get("multi_column") or
        prepared.get("layout", {}).get("gutter_x") is not None else
        {"flags": [], "issues": [], "status": "No measured multi-column source flow; existing line checks remain applicable"})
    flags.extend(source_flow["flags"])
    if prepared.get("content_rules_version", 1) >= 2:
        chart_issues = chart_contract_issues(page, prepared)
        flags.extend(issue["flag"] for issue in chart_issues)
    else:
        chart_issues = []
    table_issues = [{"table_id": t["table_id"], "notes": t["uncertainty_notes"]}
        for t in prepared.get("table_detection_candidates", []) if not t["structure_supplied"]]
    if table_issues:
        flags.append("uncertain_source_table_grid")
    if scope["policy"] != _SELECTIVE_VISUAL_POLICY and (prepared.get("image_count", 0) or prepared.get("vector_drawings_present")) and not any(
        b["block_type"] in {"image", "chart", "diagram", "unreadable"} or b.get("visual_extraction_notes") for b in page["blocks"]):
        flags.append("visual_content_requires_review")
    if page["status"] != "complete":
        flags.append("model_or_pipeline_unresolved")
    uncertainty = page_uncertainty(page)
    if uncertainty["substantive_uncertainty_notes"]:
        flags.append("substantive_extraction_uncertainty")
    decisions = resolution_audit(page, prepared, prepared.get("source_region_resolutions", []))
    visual_prepared = deepcopy(prepared)
    resolved = set(decisions["resolved_region_ids"])
    for region in visual_prepared.get("visual_coverage", {}).get("regions", []):
        if region["region_id"] in resolved:
            region["requires_source_review"] = False
    if resolved:
        non_text_resolved = {decision['region_id'] for decision in decisions['decisions']
            if decision.get('applied') and decision.get('state') == 'non_text_artwork'}
        visual_prepared["visual_coverage"]["occurrences"] = [o for o in visual_prepared["visual_coverage"].get("occurrences", [])
            if not o.get("visual_region_ids") or not set(o["visual_region_ids"]).issubset(non_text_resolved)]
    if picture_scope is not None:
        visual_prepared["visual_coverage"], _ = scoped_visual_evidence(page, visual_prepared, picture_scope)
    visual = audit_visual_coverage(page, visual_prepared, picture_scope)
    flags.extend(visual["flags"])
    flags.extend(decisions["flags"])
    locations = None
    if prepared.get("content_rules_version", 1) >= 2:
        from .visual_coverage import occurrence_location_coverage
        locations = occurrence_location_coverage(page, visual_prepared, picture_scope)
        flags.extend(locations["flags"])
    # A failed preparation step may have produced no regions at all. Preserve
    # that uncertainty rather than interpreting an empty inventory as success.
    visual_evidence = visual_prepared.get("visual_coverage") or {}
    if scope["policy"] == _SELECTIVE_VISUAL_POLICY and (visual_evidence.get("status") == "failed" or visual_evidence.get("errors")):
        flags.append("visual_ocr_inconclusive")
    flags = list(dict.fromkeys(flags))
    high = {"invalid_literal_cell_review", "machine_picture_scope_conflict", "invalid_machine_source_review", "native_text_disagreement", "column_order_disagreement", "model_or_pipeline_unresolved",
        "substantive_extraction_uncertainty", "visual_text_occurrence_disagreement", "unresolved_compact_visual_region",
        "caption_scope_requires_review", "visual_scope_configuration_disagreement"}
    high.update({"visual_text_location_disagreement", "visual_ocr_location_conflict", "invalid_source_region_resolution", "resolved_visual_text_missing",
        "reading_order_alignment_incomplete", "reading_order_structure_unresolved"})
    high.update(flag for flag in scope["policy_diagnostic_flags"] if flag.startswith("chart_"))
    high.update(issue["flag"] for issue in chart_issues)
    if picture_scope is not None:
        high.update(picture_scope["flags"])
    priority = "high" if high.intersection(flags) else ("medium" if any(f != "ocr_text_disagreement" for f in flags)
        else ("low" if flags else "none"))
    from .automatic_completion import picture_adjudication
    adjudication = picture_adjudication(page, prepared, policy_diagnostics) if picture_scope is not None else {}
    return {"pdf_page_number": page["pdf_page_number"], "requires_review": bool(flags), "review_priority": priority, "flags": flags,
        "source_picture_adjudication": adjudication,
        "selected_picture_scope_flags": picture_scope["flags"] if picture_scope is not None else [],
        "native_text_agreement": native_check, "ocr_text_agreement": ocr_check, "native_comparison": normalization,
        "layout": layout, "uncertainty_classification": uncertainty, "visual_coverage": visual,
        "source_line_reading_order": source_flow, "source_region_resolutions": decisions,
        "machine_source_review": machine_review, "machine_source_review_error": machine_error,
        "literal_cell_reviews": literal_cell_reviews, "literal_cell_review_error": literal_cell_error,
        "visual_location_coverage": locations, "chart_contract_issues": chart_issues,
        "visual_content_scope": scope,
        "extra_words_vs_native_not_proof_of_invention": sum((actual-native).values()),
        "column_order_issues": order_issues, "uncertain_table_candidates": table_issues,
        "source_images": [i["ref"] for i in prepared.get("source_images", [])]}


def audit_document(document, prepared_pages, policy_diagnostics_by_page=None):
    by_number = {p["pdf_page_number"]: p for p in prepared_pages}
    diagnostics = policy_diagnostics_by_page or {}
    rows = [audit_page(page, by_number[page["pdf_page_number"]],
        diagnostics.get(page["pdf_page_number"], diagnostics.get(str(page["pdf_page_number"]))))
        for page in document["pages"]]
    rules4 = any(p.get("content_rules_version", 1) >= 4 and p.get("visual_content_policy") == _SELECTIVE_VISUAL_POLICY
        for p in prepared_pages)
    return {"version": "source-disagreement-v5" if rules4 else VERSION, "basis": "Agreement with local native/OCR evidence and inferred layout; requires human review",
        "fidelity_certified": False, "block_count_is_completeness": False, "exclusion_count_is_completeness": False,
        "limitations": "Native/OCR text can be wrong or incomplete. Image-only text and invented content need reviewed references. No flags does not prove completeness.",
        "review_required_pages": [r["pdf_page_number"] for r in rows if r["requires_review"]], "pages": rows}
