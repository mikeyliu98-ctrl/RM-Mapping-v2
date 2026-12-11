"""Versioned output scope for visual text and source-backed chart tables.

This guard does not recognize the source image or prove model fidelity. It checks
the declared extraction contract, removes explicitly excluded content, and keeps
an incompatible chart as an unresolved partial output. It never manufactures
chart cells, calculates values, or mutates a raw model response.
"""

from copy import deepcopy
import json
import math
import re

from .evaluation import block_text
from .schemas import PageExtraction
from .scope_bindings import VERSION as HASH_BINDING_VERSION, binding_enabled


VERSION = "visual-content-output-v2"
LEGACY_VERSION = "visual-content-output-v1"
ALL_CONTENT = "all_content"
TEXT_AND_CHART_TABLES = "text_and_chart_tables"
CHART_DATA_PREFIX = "Chart data:"
CHART_TITLE_PREFIX = "Chart title:"
CHART_LABELS_PREFIX = "Chart labels:"
TABLE_CAPTION_PREFIX = "Table caption:"
CHART_HEADERS = ("Category", "Series", "Value", "Unit")
PICTURE_SCOPE_PREFIX = "Picture scope v1:"
PICTURE_SCOPE_VERSION = "sentence-bearing-picture-scope-v1"
PICTURE_SCOPE_OUTPUT_VERSION = "visual-content-output-v4"
_PICTURE_CLASSES = {"sentence_text", "data_graphic", "incidental_text", "no_text", "unknown"}
_PICTURE_FIELDS = {"picture_region_id", "classification", "sentence_quotes", "reason", "source_image_sha256"}
_EXCLUDED_CAPTION_ROLES = {"picture_caption", "photo_caption", "photograph_caption"}
_IN_SCOPE_ROLES = {"table_title", "table_caption", "diagram_title", "chart_title", "figure_title", "box_title", "box_heading",
                   "quote_attribution", "pullquote_attribution"}


def _valid_box(value):
    return (isinstance(value, dict) and all(type(value.get(k)) in {int, float} and math.isfinite(value[k])
        for k in ("x0", "y0", "x1", "y1")) and value["x0"] < value["x1"] and value["y0"] < value["y1"])


def _inside(inner, outer, tolerance=.25):
    return _valid_box(inner) and _valid_box(outer) and all(
        outer[k]-tolerance <= inner[k] if k.endswith("0") else inner[k] <= outer[k]+tolerance
        for k in ("x0", "y0", "x1", "y1"))


def _intersects(a, b):
    return _valid_box(a) and _valid_box(b) and a["x0"] < b["x1"] and b["x0"] < a["x1"] and a["y0"] < b["y1"] and b["y0"] < a["y1"]


def _strict_json(value):
    def unique(pairs):
        result = {}
        for key, item in pairs:
            if key in result:
                raise ValueError("Duplicate picture assessment field")
            result[key] = item
        return result
    return json.loads(value, object_pairs_hook=unique)


def _picture_protected_boxes(prepared):
    boxes = [t.get("bbox") for t in prepared.get("table_detection_candidates", [])]
    boxes += [r.get("bbox") for r in prepared.get("source_regions", [])
        if r.get("kind") == "native_table" or r.get("role") in _IN_SCOPE_ROLES]
    requirements = prepared.get("visual_requirements") or []
    if isinstance(requirements, dict):
        requirements = requirements.get("requirements", [])
    boxes += [r.get("bbox") for r in requirements]
    return [box for box in boxes if _valid_box(box)]


def _protected_picture_block(block, prepared):
    if block.get("block_type") in {"table", "chart"} or is_chart_table(block):
        return True
    by_id = {r.get("region_id"): r for r in prepared.get("source_regions", [])}
    sources = [by_id[rid] for rid in block.get("source_region_ids", []) if rid in by_id]
    # Native prose/heading/attribution overlays are document content regardless
    # of the photographic raster underneath them. No sentence heuristic removes it.
    if any(r.get("kind") in {"native_line", "native_table"} or r.get("role") in _IN_SCOPE_ROLES for r in sources):
        return True
    text = _normal_text(block_text(block))
    if any(r.get("kind") == "native_line" and r.get("role") not in _EXCLUDED_CAPTION_ROLES and
        _normal_text(r.get("text", "")) and re.search(r"(?<!\w)" + re.escape(_normal_text(r["text"])) + r"(?!\w)", text)
        for r in prepared.get("source_regions", [])):
        return True
    boxes = _picture_protected_boxes(prepared)
    return any(_intersects(r.get("bbox"), box) for r in sources for box in boxes)


def picture_scope_assessment(page, prepared, *, policy_ledger=None, picture_scope_input=None):
    """Validate explicit machine source assessments, never infer scope from OCR.

    A complete sentence is a disclosed model linguistic judgment, not a punctuation
    count or fidelity certificate. Negative classifications need the exact supplied
    source crop (or original PDF). Native text and chart/table protections survive.
    """
    page = _page_dict(page) if page is not None else {}
    page = page if isinstance(page, dict) else {}
    ledger = policy_ledger if isinstance(policy_ledger, dict) else {}
    context = picture_scope_input if picture_scope_input is not None else prepared.get("picture_scope_input")
    if context is None:
        context = ledger.get("picture_scope_input")
    context = context if isinstance(context, dict) else {}
    bind_source_hash = binding_enabled(prepared, context)
    refs = context.get("transmitted_picture_refs", [])
    refs = refs if isinstance(refs, list) and all(isinstance(ref, str) for ref in refs) else []
    context = {"original_pdf": context.get("original_pdf") is True, "transmitted_picture_refs": sorted(set(refs))}
    if bind_source_hash:
        context["source_hash_binding"] = HASH_BINDING_VERSION
    result = {"version": PICTURE_SCOPE_VERSION, "content_rules_version": prepared.get("content_rules_version", 1),
        "decisions": {}, "excluded_picture_region_ids": [], "excluded_owned_region_ids": [],
        "unresolved_picture_region_ids": [], "issues": [], "flags": [], "picture_scope_input": context,
        "diagnostic_blocks": [], "human_reviewed": False, "fidelity_certified": False,
        "scope_certified_by_ocr": False, "paired_agreement_certified": False}
    if prepared.get("content_rules_version", 1) < 4 or prepared.get("visual_content_policy") != TEXT_AND_CHART_TABLES:
        return result

    def issue(flag, message, identity=None):
        result["issues"].append({"flag": flag, "message": message, "picture_region_id": identity})
        if flag not in result["flags"]:
            result["flags"].append(flag)
        if identity and identity not in result["unresolved_picture_region_ids"]:
            result["unresolved_picture_region_ids"].append(identity)

    by_id = {r.get("region_id"): r for r in prepared.get("source_regions", [])}
    images = {r.get("ref"): r for r in prepared.get("source_images", [])}
    inventory = prepared.get("picture_scope_candidates", [])
    if not isinstance(inventory, list):
        issue("picture_scope_inventory_invalid", "Picture scope inventory must be a list.")
        inventory = []
    if "picture_scope_candidates" not in prepared and any(r.get("kind") == "embedded_image" for r in by_id.values()):
        issue("picture_scope_inventory_missing", "Source pictures lack a measured scope inventory; empty OCR cannot exclude them.")
    candidates, duplicate_ids = {}, set()
    for candidate in inventory:
        if not isinstance(candidate, dict):
            issue("picture_scope_inventory_invalid", "Malformed picture scope candidate.")
            continue
        identity = candidate.get("picture_region_id")
        if not isinstance(identity, str) or not identity:
            issue("picture_scope_inventory_invalid", "Picture candidate has no measured region ID.")
            continue
        if identity in candidates:
            duplicate_ids.add(identity)
            issue("picture_scope_inventory_invalid", "Duplicate picture candidate ID.", identity)
            continue
        image_ref = candidate.get("source_image_ref")
        region, image = by_id.get(identity), images.get(image_ref) if isinstance(image_ref, str) else None
        valid = (type(candidate.get("candidate_kind")) is str and candidate["candidate_kind"] in {"picture", "vector_graphic", "document_scan"} and
            region is not None and region.get("kind") in {"embedded_image", "picture_scope_candidate", "vector_graphic"} and
            _valid_box(candidate.get("bbox")) and candidate["bbox"] == region.get("bbox") and image is not None and
            isinstance(candidate.get("source_image_sha256"), str) and
            re.fullmatch(r"[0-9a-f]{64}", candidate["source_image_sha256"]) is not None and
            candidate["source_image_sha256"] == image.get("sha256") and _inside(candidate["bbox"], image.get("bbox")) and
            (candidate.get("candidate_kind") == "document_scan" or image.get("kind") != "page") and
            isinstance(candidate.get("owned_region_ids", []), list) and
            all(isinstance(rid, str) for rid in candidate.get("owned_region_ids", [])) and
            isinstance(candidate.get("protected_region_ids", []), list) and
            all(isinstance(rid, str) for rid in candidate.get("protected_region_ids", [])))
        if not valid:
            issue("picture_scope_inventory_invalid", "Picture candidate geometry or source image/hash is not grounded in preparation.", identity)
            continue
        candidates[identity] = candidate

    diagnostic_blocks = [b for b in page.get("blocks", []) if isinstance(b.get("visual_extraction_notes"), str) and
        b["visual_extraction_notes"].lstrip().startswith(PICTURE_SCOPE_PREFIX)]
    if not diagnostic_blocks:
        diagnostic_blocks = ledger.get("picture_scope_diagnostic_blocks", [])
    assessments = {}
    for block in diagnostic_blocks:
        result["diagnostic_blocks"].append(deepcopy(block))
        identity = None
        try:
            note = block.get("visual_extraction_notes", "").lstrip()
            value = _strict_json(note[len(PICTURE_SCOPE_PREFIX):].strip())
            if not isinstance(value, dict) or set(value) != _PICTURE_FIELDS:
                raise ValueError("Assessment fields do not match the versioned contract")
            identity = value["picture_region_id"]
            if not isinstance(identity, str) or identity not in candidates or identity in duplicate_ids:
                raise ValueError("Assessment does not identify one valid measured picture candidate")
            candidate = candidates[identity]
            if (block.get("block_type") != "other" or block.get("text") != "" or block.get("list_items") != [] or
                block.get("table") is not None or block.get("source_region_ids") != [identity] or
                block.get("source_image_ref") != candidate["source_image_ref"] or
                block.get("extraction_method") not in {"vision", "mixed"} or
                block.get("pdf_page_number") != prepared.get("pdf_page_number") or
                type(value["source_image_sha256"]) is not str or
                (not bind_source_hash and value["source_image_sha256"] != candidate["source_image_sha256"])):
                raise ValueError("Diagnostic block is not empty or its source region/image/hash/page is misbound")
            if (value["classification"] not in _PICTURE_CLASSES or not isinstance(value["reason"], str) or
                not value["reason"].strip() or not isinstance(value["sentence_quotes"], list) or
                any(not isinstance(q, str) or not q.strip() for q in value["sentence_quotes"])):
                raise ValueError("Malformed picture classification or sentence evidence")
            if value["classification"] == "sentence_text":
                if not value["sentence_quotes"] or any(re.search(r"\[(?:unreadable|unavailable)\]", q, re.I) for q in value["sentence_quotes"]):
                    raise ValueError("Sentence-bearing picture requires at least one literal readable sentence quote")
            elif value["sentence_quotes"]:
                raise ValueError("Only sentence_text assessments may supply sentence quotes")
            assessments.setdefault(identity, []).append((value, block))
        except (ValueError, TypeError, KeyError) as exc:
            issue("picture_scope_assessment_invalid", str(exc), identity if isinstance(identity, str) else None)

    protected_boxes = _picture_protected_boxes(prepared)
    visual_regions = {r.get("region_id"): r for r in prepared.get("visual_coverage", {}).get("regions", [])}
    for identity, candidate in candidates.items():
        if identity in duplicate_ids or identity in result["unresolved_picture_region_ids"]:
            continue
        values = assessments.get(identity, [])
        if candidate["candidate_kind"] == "document_scan":
            result["decisions"][identity] = {"classification": "source_document", "valid": True,
                "source_protected": True, "candidate": deepcopy(candidate), "exclusion_allowed": False}
            continue
        if len(values) != 1:
            issue("picture_usefulness_unresolved", "Picture needs exactly one explicit source assessment; duplicate or absent assessments cannot exclude it.", identity)
            continue
        value, block = values[0]
        if block.get("uncertainty_notes"):
            issue("picture_usefulness_unresolved", "Picture assessment retains uncertainty; it cannot authorize an exclusion.", identity)
            continue
        pixels = context["original_pdf"] or candidate["source_image_ref"] in context["transmitted_picture_refs"]
        if not pixels:
            issue("picture_scope_source_pixels_unavailable", "The original PDF or this exact candidate view was not supplied; scope stays unknown.", identity)
            continue
        if value["classification"] == "unknown":
            issue("picture_usefulness_unresolved", "Model could not determine whether the picture contains a full sentence or meaningful data.", identity)
            continue
        if value["classification"] == "sentence_text":
            native_wording = _normal_text(" ".join(r.get("text", "") for r in prepared.get("source_regions", [])
                if r.get("kind") == "native_line" and r.get("role") not in _EXCLUDED_CAPTION_ROLES))
            wording = "\n".join(block_text(b) for b in page.get("blocks", []) if b not in diagnostic_blocks and
                not _protected_picture_block(b, prepared) and
                (identity in b.get("source_region_ids", []) or b.get("source_image_ref") == candidate["source_image_ref"]))
            if any(_normal_text(q) in native_wording for q in value["sentence_quotes"]):
                issue("picture_sentence_native_overlay_unresolved", "Native document prose cannot establish that the underlying picture contains a qualifying sentence.", identity)
                continue
            if any(_normal_text(q) not in _normal_text(wording) for q in value["sentence_quotes"]):
                issue("picture_sentence_transcription_missing", "A qualifying sentence quote is not retained in picture-grounded authoritative wording.", identity)
                continue
        exclusion = value["classification"] in {"incidental_text", "no_text"}
        # A measured chart/table occupying this candidate cannot be erased by a
        # contrary model classification. Partial overlaps protect their own IDs below.
        if exclusion and any(_intersects(candidate["bbox"], box) for box in protected_boxes):
            issue("picture_scope_protected_source", "Source chart/table/title geometry overrides the proposed picture exclusion.", identity)
            continue
        decision = {**deepcopy(value), "valid": True, "candidate": deepcopy(candidate), "source_pixels_supplied": True,
            "exclusion_allowed": exclusion, "eligibility": "excluded_picture" if exclusion else value["classification"],
            "human_reviewed": False, "fidelity_certified": False}
        if bind_source_hash:
            decision["source_image_sha256"] = candidate["source_image_sha256"]
            decision["source_hash_binding"] = {"version": HASH_BINDING_VERSION,
                "model_reported_sha256": value["source_image_sha256"],
                "canonical_sha256": candidate["source_image_sha256"],
                "model_hash_matched": value["source_image_sha256"] == candidate["source_image_sha256"],
                "basis": "Exact page/candidate/image reference and supplied pixels; source-owned hash from frozen preparation",
                "classification_changed": False, "raw_diagnostic_changed": False}
        result["decisions"][identity] = decision
        if exclusion:
            result["excluded_picture_region_ids"].append(identity)
            protected_ids = candidate.get("protected_region_ids") or []
            protected_ids = set(protected_ids) if isinstance(protected_ids, list) and all(isinstance(rid, str) for rid in protected_ids) else set()
            owned = candidate.get("owned_region_ids") or []
            if not isinstance(owned, list) or any(not isinstance(rid, str) for rid in owned):
                issue("picture_scope_inventory_invalid", "Picture-owned region IDs must be a list of strings.", identity)
                owned = []
            for rid in [identity] + owned:
                region = by_id.get(rid)
                source_box = visual_regions.get(rid, {}).get("source_bbox") or (region or {}).get("bbox")
                if (region is None or rid in protected_ids or region.get("kind") in {"native_line", "native_table"} or
                    region.get("role") in _IN_SCOPE_ROLES or not _inside(source_box, candidate["bbox"]) or
                    (rid != identity and any(_intersects(source_box, box) for box in protected_boxes))):
                    continue
                result["excluded_owned_region_ids"].append(rid)
    result["excluded_owned_region_ids"] = sorted(set(result["excluded_owned_region_ids"]))
    return result


def picture_scope_consensus_issues(prior_pages, prepared, *, policy_ledgers=(), picture_scope_input=None):
    """Require independent caller-verified raw assessments before acceptance.

    Caller must establish distinct successful calls and frozen input hashes. This
    function compares their source-bound decisions; it cannot prove independence.
    """
    if prepared.get("content_rules_version", 1) < 4 or prepared.get("visual_content_policy") != TEXT_AND_CHART_TABLES:
        return []
    pages = list(prior_pages)
    ledgers = list(policy_ledgers)
    checks = [picture_scope_assessment(page, prepared, policy_ledger=ledgers[i] if i < len(ledgers) else None,
        picture_scope_input=picture_scope_input) for i, page in enumerate(pages)]
    issues = [deepcopy(issue) | {"raw_assessment_index": i} for i, check in enumerate(checks) for issue in check["issues"]]
    candidates = [c for c in prepared.get("picture_scope_candidates", []) if isinstance(c, dict) and c.get("candidate_kind") != "document_scan"]
    for candidate in candidates:
        identity = candidate.get("picture_region_id")
        decisions = [check["decisions"].get(identity) for check in checks]
        states = [d["classification"] if d and d.get("valid") else None for d in decisions]
        eligibility = ["excluded_picture" if state in {"incidental_text", "no_text"} else state for state in states]
        if len(checks) < 2 or None in states or len(set(eligibility)) != 1:
            issues.append({"flag": "picture_scope_consensus_unresolved", "picture_region_id": identity,
                "classifications": states, "message": "Two independently recorded raw source assessments must agree; a verifier cannot waive missing, unknown or conflicting picture scope."})
    return issues


def _prefix(value, prefix):
    return isinstance(value, str) and value.lstrip().casefold().startswith(prefix.casefold())


def is_chart_table(block):
    """A recorded classification, not proof the source actually contains a chart."""
    return block.get("block_type") == "table" and _prefix(block.get("visual_extraction_notes"), CHART_DATA_PREFIX)


def _linked_table(block, tables, prefix):
    note = block.get("visual_extraction_notes") or ""
    if not _prefix(note, prefix):
        return None
    # Grounding prefixes local IDs. Either exact grounded or original local ID
    # is valid only if the reference resolves uniquely within this page.
    local_id = note.lstrip()[len(prefix):].strip().split(maxsplit=1)
    if not local_id:
        return None
    local_id = local_id[0].rstrip(".,;)")
    matches = [table for table in tables if table["block_id"] == local_id or
               table["block_id"].endswith("-" + local_id)]
    return matches[0] if len(matches) == 1 else None


def _chart_header_cells(table):
    return sorted((cell for cell in table["cells"] if cell["row"] == 0), key=lambda c: c["column"])


def _page_dict(value):
    return value.model_dump(mode="json") if isinstance(value, PageExtraction) else value


def _normal_text(value):
    return " ".join(str(value).split())


def _chart_rows(block):
    table = block["table"]
    headers = _chart_header_cells(table)
    if tuple(cell["text"] for cell in headers) != CHART_HEADERS:
        return []
    rows = []
    for row_number in range(1, table["row_count"]):
        cells = {cell["column"]: cell for cell in table["cells"] if cell["row"] == row_number and
                 cell["row_span"] == 1 and cell["column_span"] == 1}
        if all(column in cells for column in range(4)):
            rows.append({field.casefold(): cells[column]["text"] for column, field in enumerate(CHART_HEADERS)})
    return rows


def chart_contract_issues(page, prepared=None, prior_pages=()):
    """Check source requirements and guard a verifier's chart-to-prose regression.

    ``visual_requirements`` is a list of source-derived entries with kind
    chart_table/infographic_metrics/schematic_metrics, a requirement_id, and
    source_region_ids or source_image_ref. Optional printed_metrics contains
    exact source-confirmed category/series/value/unit strings; value is required.
    Native locations, classifications, prior model tables and declared chart
    counts are fallible checks, not a reference or proof of completeness. No
    input or prior-page wording is copied into the candidate.
    """
    page = _page_dict(page)
    prepared = prepared or {}
    issues = []
    tables = [block for block in page.get("blocks", []) if is_chart_table(block)]
    number = page.get("pdf_page_number")
    prior_counts = [sum(is_chart_table(block) for block in _page_dict(prior).get("blocks", []))
                    for prior in prior_pages if prior is not None and _page_dict(prior).get("pdf_page_number") == number]
    required_prior_count = max(prior_counts, default=0)
    if len(tables) < required_prior_count:
        issues.append({"block_id": None, "flag": "chart_table_regression",
            "message": "The candidate retains fewer chart-derived tables than a prior page; resolve the source classification/conversion before acceptance.",
            "prior_declared_chart_tables": required_prior_count, "candidate_declared_chart_tables": len(tables),
            "count_is_completeness_proof": False})
    requirements = prepared.get("visual_requirements") or []
    if isinstance(requirements, dict):
        requirements = requirements.get("requirements", [])
    for requirement in requirements:
        if requirement.get("kind") not in {"chart_table", "infographic_metrics", "schematic_metrics"}:
            continue
        requirement_id = requirement.get("requirement_id")
        required_ids = set(requirement.get("source_region_ids") or [])
        ref = requirement.get("source_image_ref")
        if required_ids:
            matches = [table for table in tables if required_ids.intersection(table.get("source_region_ids", []))]
            covered = set().union(*(set(table.get("source_region_ids", [])) for table in matches)) if matches else set()
        elif ref:
            matches = [table for table in tables if table.get("source_image_ref") == ref]
            covered = set()
        else:
            # A source classifier can know a page contains numeric graphics
            # without precise geometry. Require conversion, mark that limitation
            # explicitly in diagnostics rather than invent a location.
            matches, covered = tables, set()
        if not matches or (required_ids and not required_ids.issubset(covered)):
            issues.append({"block_id": None, "flag": "chart_required_conversion_unresolved",
                "message": "A source-declared chart or numeric infographic region lacks a source-linked structured chart-data table.",
                "requirement_id": requirement_id, "required_source_region_ids": sorted(required_ids),
                "uncovered_source_region_ids": sorted(required_ids - covered)})
            continue
        candidate_rows = [row for table in matches for row in _chart_rows(table)]
        for metric_index, metric in enumerate(requirement.get("printed_metrics") or []):
            if "value" not in metric:
                issues.append({"block_id": None, "flag": "chart_metric_contract_invalid",
                    "message": "A source metric requirement lacks a confirmed value string; inspect the requirement instead of synthesizing chart data.",
                    "requirement_id": requirement_id, "metric_index": metric_index})
                continue
            expected = {key: _normal_text(metric[key]) for key in ("category", "series", "value", "unit") if key in metric}
            if not any(all(_normal_text(row.get(key, "")) == value for key, value in expected.items()) for row in candidate_rows):
                issues.append({"block_id": None, "flag": "chart_printed_metric_unresolved",
                    "message": "An exact source-confirmed metric is absent or changed in the associated structured chart-data rows.",
                    "requirement_id": requirement_id, "metric_index": metric_index, "source_confirmed_fields": expected})
    return issues


def apply_visual_content_policy(page, *, policy=ALL_CONTENT, prepared=None, content_rules_version=2, prior_pages=(), picture_scope_input=None):
    """Apply the frozen output rules; old snapshots must explicitly use version 1."""
    if type(content_rules_version) is not int or content_rules_version not in {1, 2, 3, 4, 5}:
        raise ValueError("Unsupported content rules version")
    return _apply_visual_content_policy(page, policy=policy, prepared=prepared,
        content_rules_version=content_rules_version, prior_pages=prior_pages, picture_scope_input=picture_scope_input)


def _apply_visual_content_policy(page, *, policy=ALL_CONTENT, prepared=None, content_rules_version=1, prior_pages=(), picture_scope_input=None):
    """Return ``(copied_page, ledger)`` without altering saved/raw content.

    The caller must supply the frozen experiment policy explicitly for new runs.
    Missing policy in a historical snapshot means all_content. No historical
    result should be retroactively passed through this guard under a new policy.
    Exclusion records preserve the original block, including its source regions,
    so source diagnostics can distinguish scoped exclusions from omissions.
    """
    if policy not in {ALL_CONTENT, TEXT_AND_CHART_TABLES}:
        raise ValueError("Unsupported visual content policy")
    result = deepcopy(page.model_dump(mode="json") if isinstance(page, PageExtraction) else page)
    PageExtraction.model_validate(result)
    ledger = {"version": LEGACY_VERSION if content_rules_version == 1 else PICTURE_SCOPE_OUTPUT_VERSION if content_rules_version >= 4 else VERSION,
              "policy": policy, "raw_preserved": True,
              "excluded_blocks": [], "issues": [], "flags": [],
              "limitations": "Declared classifications and structure checks cannot prove source text fidelity or discover every missing chart."}
    if policy == ALL_CONTENT:
        return result, ledger
    if content_rules_version >= 2:
        ledger["content_rules_version"] = content_rules_version

    prepared = prepared or {}
    by_region = {r.get("region_id"): r for r in prepared.get("source_regions", [])}
    originals = {block["block_id"]: deepcopy(block) for block in result["blocks"]}
    tables = [block for block in result["blocks"] if block.get("block_type") == "table"]

    def issue(block, flag, message):
        ledger["issues"].append({"block_id": block["block_id"] if block else None, "flag": flag, "message": message})
        if flag not in ledger["flags"]:
            ledger["flags"].append(flag)
        note = "Visual content policy: " + message
        if block is not None and note not in block["uncertainty_notes"]:
            block["uncertainty_notes"].append(note)
        if note not in result["uncertainty_notes"]:
            result["uncertainty_notes"].append(note)
        if result["status"] == "complete":
            result["status"] = "partial"

    def exclude(block, reason):
        ledger["excluded_blocks"].append({"block_id": block["block_id"], "reason": reason,
                                          "original_block": deepcopy(originals[block["block_id"]])})

    picture_scope = None
    diagnostic_ids = set()
    if content_rules_version >= 4:
        scope_prepared = {**prepared, "content_rules_version": content_rules_version, "visual_content_policy": policy}
        picture_scope = picture_scope_assessment(result, scope_prepared, picture_scope_input=picture_scope_input)
        ledger["picture_scope"] = {k: deepcopy(v) for k, v in picture_scope.items() if k != "diagnostic_blocks"}
        ledger["picture_scope_input"] = deepcopy(picture_scope["picture_scope_input"])
        ledger["picture_scope_diagnostic_blocks"] = deepcopy(picture_scope["diagnostic_blocks"])
        for block in picture_scope["diagnostic_blocks"]:
            if not block.get("text") and not block.get("list_items") and block.get("table") is None:
                diagnostic_ids.add(block["block_id"])
        for entry in picture_scope["issues"]:
            issue(None, entry["flag"], entry["message"])
            ledger["issues"][-1]["picture_region_id"] = entry.get("picture_region_id")

    retained = []
    for block in sorted(result["blocks"], key=lambda b: b["reading_order"]):
        if block["block_id"] in diagnostic_ids:
            ledger.setdefault("diagnostic_block_ids", []).append(block["block_id"])
            continue
        kind = block["block_type"]
        note = block.get("visual_extraction_notes")
        region_ids = block.get("source_region_ids", [])
        roles = [by_region.get(rid, {}).get("role") for rid in region_ids]
        protected = content_rules_version >= 2 and any(role in _IN_SCOPE_ROLES for role in roles)
        source_text = " ".join(by_region.get(rid, {}).get("text", "") for rid in region_ids)
        box_title = content_rules_version >= 2 and bool(re.match(r"^\s*Box\s+[\w.-]+\s*:", block["text"], re.IGNORECASE))
        source_box_title = box_title and " ".join(block["text"].split()) == " ".join(source_text.split())
        protected = protected or source_box_title
        if content_rules_version >= 2 and protected and kind == "caption":
            if source_box_title or any(role in {"table_title", "diagram_title", "chart_title", "figure_title", "box_title", "box_heading"} for role in roles):
                block["block_type"] = kind = "heading"
            elif any(role in {"quote_attribution", "pullquote_attribution"} for role in roles):
                block["block_type"] = kind = "paragraph"
            ledger.setdefault("retained_classifications", []).append({"block_id": block["block_id"],
                "reason": "source_backed_in_scope_title_or_attribution", "source_region_ids": list(region_ids),
                "original_block_type": originals[block["block_id"]]["block_type"], "retained_block_type": kind})
        if roles and all(role in _EXCLUDED_CAPTION_ROLES for role in roles) and not protected:
            exclude(block, "source_classified_picture_caption")
            continue
        if any(role in _EXCLUDED_CAPTION_ROLES for role in roles):
            issue(block, "mixed_picture_caption_requires_review",
                  "A mixed block includes source-classified picture caption regions; split the genuine body text from the excluded caption.")

        if picture_scope and not _protected_picture_block(block, prepared):
            excluded_ids = set(picture_scope["excluded_owned_region_ids"])
            excluded_pictures = set(picture_scope["excluded_picture_region_ids"])
            direct = [decision for identity, decision in picture_scope["decisions"].items() if identity in excluded_pictures and
                block.get("source_image_ref") == decision["candidate"]["source_image_ref"]]
            owned = bool(region_ids) and set(region_ids).issubset(excluded_ids)
            if owned or (not region_ids and len(direct) == 1):
                classification = direct[0]["classification"] if direct else "incidental_text_or_no_text"
                exclude(block, "picture_scope_" + classification)
                continue

        if kind == "caption" and not protected:
            caption_table = _linked_table(block, tables, TABLE_CAPTION_PREFIX)
            chart_title_table = _linked_table(block, tables, CHART_TITLE_PREFIX)
            if caption_table is None and (chart_title_table is None or not is_chart_table(chart_title_table)):
                if content_rules_version >= 2:
                    issue(block, "caption_classification_requires_review",
                          "An ambiguous caption is retained; source evidence is needed to distinguish an excluded picture caption from an in-scope title, attribution, or table caption.")
                elif _prefix(note, "Picture caption:") or _prefix(note, "Photo caption:"):
                    exclude(block, "model_classified_picture_caption")
                else:
                    # An untyped caption can be table wording. Preserve the raw
                    # block in the ledger and make the classification unresolved.
                    issue(block, "caption_classification_requires_review",
                          "An unlinked caption was excluded; confirm whether it is an allowed table caption or chart title.")
                    exclude(block, "unresolved_caption_classification")
                if content_rules_version == 1:
                    continue

        if kind in {"image", "diagram"}:
            if not block["text"].strip():
                if block["uncertainty_notes"]:
                    issue(block, "visual_text_presence_unresolved",
                          "A visual block has no extracted wording and retains uncertainty; inspect whether source text is present.")
                exclude(block, "picture_without_extracted_text")
                continue
            # Picture descriptions belong only to archived raw diagnostics. Keep
            # authoritative text and measured source references, not generated
            # accounts of what a picture depicts.
            annotation = any(_prefix(note, marker) for marker in (CHART_TITLE_PREFIX, CHART_LABELS_PREFIX))
            if note and not annotation:
                ledger.setdefault("replaced_visual_notes", []).append({"block_id": block["block_id"],
                                                                       "original_notes": note})
            # Chart relationships are structured metadata, not a generated image
            # description. Keep the marker until the link check below validates it.
            if not annotation:
                block["visual_extraction_notes"] = "Picture text: Source wording is retained in text; the source image is retained for inspection."
            if re.search(r"\[(?:unreadable|unavailable)\]", block["text"], re.IGNORECASE):
                issue(block, "visual_text_unreadable", "Picture text contains an explicit unreadable or unavailable region.")

        declared_chart = kind == "chart" or _prefix(note, CHART_DATA_PREFIX)
        if declared_chart:
            if not is_chart_table(block):
                issue(block, "chart_table_conversion_unresolved",
                      "Chart content has not been converted into a structured data table; retained wording is an unresolved draft.")
            else:
                if not block.get("source_image_ref"):
                    issue(block, "chart_source_reference_unavailable",
                          "A chart-derived table lacks an available source image or crop reference.")
                table = block["table"]
                headers = _chart_header_cells(table)
                if (table["column_count"] != len(CHART_HEADERS) or
                    tuple(cell["text"] for cell in headers) != CHART_HEADERS or
                    any(not cell["is_header"] or cell["row_span"] != 1 or cell["column_span"] != 1 for cell in headers)):
                    issue(block, "chart_table_headers_invalid",
                          "Chart data requires generated Category, Series, Value, Unit headers in four separate first-row cells.")
                if table["row_count"] < 2:
                    issue(block, "chart_table_data_unresolved", "A chart table has no structured data rows.")
                occupied = sum(cell["row_span"] * cell["column_span"] for cell in table["cells"])
                if occupied != table["row_count"] * table["column_count"]:
                    issue(block, "chart_table_cells_incomplete", "A chart table has missing structured cell positions.")
                for row in range(1, table["row_count"]):
                    value_cells = [cell for cell in table["cells"] if cell["row"] == row and
                                   cell["column"] == 2 and cell["row_span"] == 1 and cell["column_span"] == 1]
                    if len(value_cells) != 1:
                        issue(block, "chart_value_position_unresolved",
                              "Each chart data row requires its own unmerged Value cell; a merged span cannot establish an exact plotted value.")
                for cell in table["cells"]:
                    if cell["row"] == 0:
                        continue
                    if cell["column"] == 2 and not cell["text"].strip():
                        issue(block, "chart_value_unavailable",
                              "An empty plotted Value cell is unresolved; explicitly distinguish an unavailable exact value from a printed zero.")
                    if re.search(r"\[(?:unreadable|unavailable)\]", cell["text"], re.IGNORECASE):
                        value_note = "Exact source chart wording or value is unreadable/unavailable; no estimate is used."
                        if value_note not in cell["uncertainty_notes"]:
                            cell["uncertainty_notes"].append(value_note)
                        issue(block, "chart_value_unavailable", "Chart data contains unreadable or unavailable exact source wording/values.")
                    if cell["column"] == 2 and cell["text"] in block["estimated_chart_values"]:
                        issue(block, "chart_estimate_in_authoritative_cell",
                              "A Value cell duplicates a separately labelled model estimate; estimated values belong only in estimated_chart_values.")

        for marker in (CHART_TITLE_PREFIX, CHART_LABELS_PREFIX):
            if _prefix(note, marker):
                linked = _linked_table(block, tables, marker)
                if linked is None or not is_chart_table(linked):
                    issue(block, "chart_annotation_link_unresolved",
                          "A chart title/label block does not link to a declared chart-derived table on this page.")
        retained.append(block)

    result["blocks"] = retained
    for position, block in enumerate(result["blocks"]):
        block["reading_order"] = position
    if content_rules_version >= 2:
        by_block = {block["block_id"]: block for block in result["blocks"]}
        for entry in chart_contract_issues(result, prepared, prior_pages=prior_pages):
            if not any(existing["flag"] == entry["flag"] and existing.get("message") == entry["message"] for existing in ledger["issues"]):
                issue(by_block.get(entry.get("block_id")), entry["flag"], entry["message"])
                ledger["issues"][-1].update({key: value for key, value in entry.items() if key not in {"flag", "message", "block_id"}})
    return PageExtraction.model_validate(result).model_dump(mode="json"), ledger
