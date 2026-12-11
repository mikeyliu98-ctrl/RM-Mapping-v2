"""Source-bound header context for consecutive tables with matching PDF columns."""
import json
import re
from decimal import Decimal
from unicodedata import normalize

from policy_mapping_v2.workflow.storage import digest, file_digest

ROADMAP_TABLE_RULES = """Apply these source-evidence checks consistently in matching, revalidation,
and arbitration. Treat source_table_commitment as verified table geometry and
original cell text. It supplies evidence and never overrides the frozen Roadmap
criteria. Use the linked activity, KPI and governing header together. Do not
borrow a pathway or outcome from a neighboring activity.

For 1B, forage tonnage or yield alone does not establish an improved feeding
practice or outcome. Check whether the same governing activity establishes a
listed feeding or forage-quality pathway and a corresponding outcome. A
demonstration count is not evidence of adoption. For 1C, test the actual
veterinary service, disease, workforce or infrastructure pathway in the frozen
criteria. A named animal-health facility may be evidence of infrastructure
strengthening when its governing activity commits to improving that capacity.
Do not require unrelated additional pathways. For 3K, assess a farmer adoption
indicator together with its governing crop training or technical dissemination
activity. Adoption with no linked extension mechanism cannot establish 3K.
Distinguish variety development and explicit traits (3A) from nutrition-
enhancing production or processing technology (4J). Test all supplied plausible
criteria, including these alternatives when supplied.

A baseline warning means the source reports an incompatible or ambiguous
baseline. Do not infer a conversion. An empty optional baseline is acceptable
when the intended target, its unit and its Roadmap link are supported
independently. A source-supported instrument and Roadmap fit are separate tests.
Use Capacity building for explicit training, advisory delivery, or capacity-
building activities. Use Vision only where the frozen rules permit it and the
source commits to a direction without a more specific delivery instrument.
Reject when a required source field or Roadmap criterion remains unsupported.
""".strip()


def header_links(metadata):
    value=metadata.get('table_header_context','[]')
    try:
        links=json.loads(value) if isinstance(value,str) else value
        return links if isinstance(links,list) else []
    except (ValueError,TypeError):
        return []


def measured_tables(page):
    """Detect source grids from the PDF geometry across PyMuPDF versions."""
    try:
        return page.find_tables(use_layout=False).tables
    except TypeError as exc:
        if "unexpected keyword argument 'use_layout'" not in str(exc):
            raise
        return page.find_tables().tables


def measured_table_rows(page, table):
    """Read native text inside measured cells, preserving spaces and punctuation."""
    import pymupdf

    if page.rotation:
        # The detector measures rotated pages in its own transformed coordinates.
        return table.extract()
    flags = pymupdf.TEXTFLAGS_TEXT & ~pymupdf.TEXT_PRESERVE_LIGATURES
    return [[page.get_text("text", clip=cell, flags=flags).strip() if cell else None
             for cell in row.cells] for row in table.rows]


def _measured_table(page, box, cache):
    if not box:return None
    if page.number not in cache:
        try:cache[page.number]=measured_tables(page)
        except Exception:cache[page.number]=[]
    import pymupdf as fitz
    area=fitz.Rect(box['x0'],box['y0'],box['x1'],box['y1'])
    matches=[table for table in cache[page.number] if
        (fitz.Rect(table.bbox)&area).get_area()/max(1,area.get_area())>=.8]
    return matches[0] if len(matches) == 1 else None


def _signature(page, block, cache):
    table = _measured_table(page, block.get('bbox'), cache)
    if table is None:
        return None
    edges=[]
    for value in sorted({x for cell in table.cells if cell for x in (cell[0],cell[2])}):
        if not edges or abs(value-edges[-1])>.8:edges.append(value)
    if len(edges)!=table.col_count+1:return None
    return [round(value/page.rect.width,5) for value in edges]


def _header(block):
    table=block.get('table') or {}
    row=sorted((c for c in table.get('cells',[]) if c['row']==0 and c['is_header']),key=lambda c:c['column'])
    words=' '.join(c['text'] for c in row).casefold()
    # Explicit header semantics, never dates inferred from the document title.
    baseline=any(token in words for token in ['baseline','base line','référence'])
    target=any(token in words for token in ['target','cible','objectif'])
    return [c['text'] for c in row] if baseline and target and len(row)>=3 else None


def build_header_context(document,source_pdf,source_id):
    if not source_pdf or not any(
        block.get('table') or (block.get('visual_extraction_notes') or '').startswith('Docling table fallback;')
        for page in document['pages'] for block in page['blocks']
    ):
        return {}
    import pymupdf as fitz
    result={};active=None;previous_page=None;cache={}
    with fitz.open(source_pdf) as pdf:
        for content in document['pages']:
            number=content['pdf_page_number']
            if previous_page is not None and number!=previous_page+1:active=None
            previous_page=number
            found_table=False
            for block in content['blocks']:
                if block['block_type'] in {'title','heading'} and (not block.get('bbox') or block['bbox']['y0'] < pdf[number-1].rect.height*.85):
                    active=None
                fallback=(block.get('visual_extraction_notes') or '').startswith('Docling table fallback;')
                if not block.get('table') and not fallback:continue
                found_table=True
                signature=_signature(pdf[number-1],block,cache)
                headers=_header(block)
                if headers:
                    active={'context_page_id':f'{source_id}-P{number:05d}','pdf_page_number':number,
                        'header_block_id':block['block_id'],'headers':headers,'column_positions':signature,
                        'source_pdf_sha256':document['pdf_sha256'],'header_content_sha256':digest(headers),
                        'header_table_bbox':block.get('bbox'),
                        'basis':'consecutive_table_pages_with_matching_measured_pdf_columns'}
                elif signature and active and active['column_positions'] and len(signature)==len(active['column_positions']) and all(
                        abs(a-b)<=.012 for a,b in zip(signature,active['column_positions'])):
                    result.setdefault(number,[]).append({**active,'table_block_id':block['block_id'],'table_bbox':block.get('bbox')})
                else:
                    active=None
            if not found_table:active=None
    return result


def context_units(runtime,unit):
    """Validate ownership before any header page can be used as context evidence."""
    units=[]
    for link in header_links(unit.metadata):
        page=runtime.unit_lookup.get(link['context_page_id'])
        if (page is None or page.page_number!=link['pdf_page_number'] or
                link['source_pdf_sha256']!=runtime.record.authoritative_pdf_sha256 or
                page.metadata.get('pdf_sha256')!=link['source_pdf_sha256']):
            raise ValueError('Continuation-table header context belongs to another source or page')
        if page.unit_id!=unit.unit_id and page not in units:units.append(page)
    return units


def _normalized_cell(text):
    return " ".join(normalize("NFKC", text or "").split()).casefold()


def _cell_key(text):
    return _normalized_cell(text).rstrip(").,;")


def _quote_cells(quote, headers):
    header_keys = set(map(_cell_key, headers))
    pieces = set()
    for segment in quote.split("|"):
        pieces.add(_cell_key(segment))
        for match in re.finditer(r"\n", segment):
            if _cell_key(segment[:match.start()]) in header_keys:
                pieces.add(_cell_key(segment[match.end():]))
                break
    return pieces


def _header_columns(headers):
    labels = list(map(_normalized_cell, headers))
    activities = [i for i, label in enumerate(labels) if label in {"core activities", "activity", "activities"}]
    indicators = [i for i, label in enumerate(labels) if label in {"key performance indicators", "indicator", "kpi"}]
    baselines = [(i, match[1]) for i, label in enumerate(labels)
                 if (match := re.fullmatch(r"baseline\s*\((\d{4})\)", label))]
    targets = [(i, match[1]) for i, label in enumerate(labels)
               if (match := re.fullmatch(r"target\s*\((\d{4})\)", label))]
    if all(len(columns) == 1 for columns in (activities, indicators, baselines, targets)):
        return activities[0], indicators[0], baselines[0], targets[0]
    return None


def _baseline_note(indicator, baseline, target):
    label = _normalized_cell(indicator)
    goal = _normalized_cell(target)
    if not _scaled_count(baseline):
        return ""
    if label.startswith("% of ") and "(" not in label:
        return "Source reports a count in the baseline column for a percentage indicator."
    if label.startswith(("# of ", "number of ")) and re.match(r"^[\d.]+\s*%", goal) and "increment" not in goal:
        return "Source pairs a count baseline with a percentage endpoint and gives no verified conversion."
    return ""


def _scaled_count(value):
    match = re.fullmatch(r"([+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)(?:\s+(thousand|million|billion|trillion))?",
                         _normalized_cell(value))
    if not match:
        return None
    coefficient = Decimal(match[1].replace(",", ""))
    exponent = {None: 0, "thousand": 3, "million": 6, "billion": 9, "trillion": 12}[match[2]]
    return coefficient, coefficient.scaleb(exponent)


def table_commitment_contexts(runtime, candidates, *, include_fisheries_siblings=False):
    """Bind candidates to unique native table cells and geometrically merged activities."""
    from policy_mapping_v2.core.deterministic_validator import original_evidence_part
    from policy_mapping_v2.core.schemas import Domain

    pending = {}
    for candidate in candidates:
        if len(candidate.source_unit_ids) != 1:
            continue
        unit = runtime.unit_lookup.get(candidate.source_unit_ids[0])
        if unit and (unit.metadata.get("tables") not in (None, "", "[]", []) or header_links(unit.metadata)):
            pending.setdefault(unit.unit_id, []).append(candidate)
    source = getattr(runtime.snapshot, "authoritative_pdf_path", None)
    if not pending or not source or not source.is_file():
        return {}
    source_hash = runtime.record.authoritative_pdf_sha256
    if file_digest(source) != source_hash:
        raise ValueError("Original PDF changed before table commitment verification")

    import pymupdf

    contexts = {}
    cache = {}
    with pymupdf.open(source) as pdf:
        for unit_id, items in pending.items():
            unit = runtime.unit_lookup[unit_id]
            page = pdf[unit.page_number - 1]
            links = header_links(unit.metadata)
            context_units(runtime, unit)
            linked = {}
            for link in links:
                header_page = pdf[link["pdf_page_number"] - 1]
                header = _measured_table(header_page, link.get("header_table_bbox"), cache)
                table = _measured_table(page, link.get("table_bbox"), cache)
                if header is None or table is None:
                    continue
                header_rows = measured_table_rows(header_page, header)
                if header_rows and list(map(_normalized_cell, header_rows[0])) == list(map(_normalized_cell, link["headers"])):
                    linked[tuple(table.bbox)] = link
            if page.number not in cache:
                try:
                    cache[page.number] = measured_tables(page)
                except Exception:
                    cache[page.number] = []
            matches = {candidate.candidate_id: {} for candidate in items}
            for table in cache[page.number]:
                rows = measured_table_rows(page, table)
                if not rows:
                    continue
                link = linked.get(tuple(table.bbox))
                headers = link["headers"] if link else rows[0]
                columns = _header_columns(headers)
                if columns is None:
                    continue
                evidence = {candidate.candidate_id: _quote_cells(
                    original_evidence_part(candidate.evidence_quote), headers) for candidate in items}
                activity_col, indicator_col, (baseline_col, baseline_year), (target_col, target_year) = columns
                activity_cell = None
                for row_number in range(0 if link else 1, len(rows)):
                    row = rows[row_number]
                    geometry = table.rows[row_number].cells
                    if geometry[activity_col]:
                        activity_cell = (row_number, row[activity_col], geometry[activity_col])
                    kpi_box = geometry[indicator_col]
                    if (not activity_cell or not activity_cell[1] or not kpi_box
                            or kpi_box[1] < activity_cell[2][1] - .1 or kpi_box[3] > activity_cell[2][3] + .1):
                        continue
                    activity_row, activity, _ = activity_cell
                    for candidate in items:
                        pieces = evidence[candidate.candidate_id]
                        is_target = hasattr(candidate, "target_numeric_value")
                        if is_target:
                            indicator, baseline, target = row[indicator_col], row[baseline_col], row[target_col]
                            if (not indicator or not target or _cell_key(indicator) not in pieces
                                    or _cell_key(target) not in pieces):
                                continue
                        elif _cell_key(activity) not in pieces:
                            continue
                        anchor = [source_hash, unit.page_number, list(table.bbox),
                                  row_number if is_target else activity_row, is_target]
                        context = {"commitment_id": digest(anchor), "pdf_page_number": unit.page_number,
                                   "source_pdf_sha256": source_hash, "activity": activity,
                                   "headers": headers, "header_page_id": link["context_page_id"] if link else unit_id}
                        if is_target:
                            context.update(indicator=indicator, baseline=baseline, target=target,
                                           baseline_year=baseline_year, target_year=target_year,
                                           baseline_warning=_baseline_note(indicator, baseline, target))
                            if include_fisheries_siblings and getattr(candidate, "domain", None) == Domain.FISHERIES:
                                # Consecutive rows without a new activity cell share
                                # the same physical span; never pull in nearby activities.
                                siblings = []
                                for sibling in range(activity_row, len(rows)):
                                    boxes = table.rows[sibling].cells
                                    if sibling > activity_row and boxes[activity_col]:
                                        break
                                    sibling_box = boxes[indicator_col]
                                    if (sibling_box and sibling_box[1] >= activity_cell[2][1] - .1
                                            and sibling_box[3] <= activity_cell[2][3] + .1):
                                        indicator_text, target_text = rows[sibling][indicator_col], rows[sibling][target_col]
                                        if indicator_text and target_text:
                                            siblings.append({"indicator": indicator_text, "target": target_text})
                                if len(siblings) > 1:
                                    context["same_activity_kpis"] = siblings
                        query = _normalized_cell(" ".join([activity, context.get("indicator", "")]))
                        if re.search(r"\bbio[\s-]*fortif", query):
                            context["comparison_action_numbers"] = ["3A", "4J"]
                        matches[candidate.candidate_id][context["commitment_id"]] = context
            for candidate_id, possible in matches.items():
                if len(possible) == 1:
                    contexts[candidate_id] = next(iter(possible.values()))
    return contexts


def repair_table_fields(runtime, actions, targets, logger):
    """Repair explicit field semantics before the existing visual and source gates."""
    from policy_mapping_v2.core.schemas import InstrumentType

    contexts = table_commitment_contexts(runtime, [*actions, *targets])
    for candidate in [*actions, *targets]:
        context = contexts.get(candidate.candidate_id)
        if context is None:
            continue
        updates = {}
        if hasattr(candidate, "target_numeric_value"):
            if context["baseline_warning"]:
                updates["baseline_value"] = None
            elif (count := _scaled_count(context["baseline"])) and count[0] != count[1]:
                if candidate.baseline_value is not None and Decimal(str(candidate.baseline_value)) == count[0]:
                    updates["baseline_value"] = float(count[1])
            target_number = _number(context["target"])
            percent = candidate.units.casefold().strip() in {"%", "percent", "percentage"}
            if (target_number == (Decimal(str(candidate.target_numeric_value)), percent)
                    and candidate.by_when in (None, "", context["target_year"])):
                updates["by_when"] = candidate.by_when or context["target_year"]
                header_id = context["header_page_id"]
                if header_id not in [*candidate.source_unit_ids, *candidate.document_context_page_ids]:
                    updates["document_context_page_ids"] = [*candidate.document_context_page_ids, header_id]
        elif candidate.instrument_type == InstrumentType.VISION and re.match(
            r"^(?:build the capacity of|train\b|provide training\b|provide extension services\b|demonstrate\b)",
            _normalized_cell(context["activity"]),
        ):
            updates["instrument_type"] = InstrumentType.CAPACITY_BUILDING
        changes = {key: value for key, value in updates.items() if getattr(candidate, key) != value}
        if not changes:
            continue
        before = {key: getattr(candidate, key) for key in changes}
        for key, value in changes.items():
            setattr(candidate, key, value)
        logger.log_event(pipeline_stage="workflow_evidence", event_type="SOURCE_TABLE_FIELDS_REPAIRED",
            status="RECORDED", source_id=candidate.source_id, page_ids=candidate.source_unit_ids,
            candidate_ids=[candidate.candidate_id], summary="Reconciled fields against one original table commitment.",
            payload={"before": before, "after": changes, "source_table_commitment": context})
    return contexts


def _number(value):
    """Read unscaled, unambiguous counts or percent increments."""
    text = _normalized_cell(value)
    match = re.fullmatch(r"([+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)(?:\s*(%)(?:\s+increment)?)?", text)
    return (Decimal(match[1].replace(",", "")), bool(match[2])) if match else None


def fill_linked_target_periods(runtime, candidates, logger):
    """Propose dates only for an exact native indicator/target row and header."""
    pending = []
    for candidate in candidates:
        if len(candidate.source_unit_ids) != 1:
            continue
        unit = runtime.unit_lookup.get(candidate.source_unit_ids[0])
        if unit is None:
            continue
        links = header_links(unit.metadata) if unit.metadata.get("table_image_primary") else []
        if links:
            context_units(runtime, unit)
            pending.append((candidate, unit, links))
    if not pending:
        return

    import pymupdf as fitz
    from policy_mapping_v2.core.deterministic_validator import original_evidence_part

    source = getattr(runtime.snapshot, "authoritative_pdf_path", None)
    if not source or not source.is_file():
        return
    if file_digest(source) != runtime.record.authoritative_pdf_sha256:
        raise ValueError("Original PDF changed before table period verification")

    cache, rows_by_table = {}, {}
    with fitz.open(source) as pdf:
        def rows(page, table):
            if table not in rows_by_table:
                rows_by_table[table] = measured_table_rows(page, table)
            return rows_by_table[table]

        for candidate, unit, links in pending:
            pieces = {_normalized_cell(piece) for piece in original_evidence_part(candidate.evidence_quote).split("|")}
            matches = []
            for link in links:
                headers = link["headers"]
                targets = [(index, re.fullmatch(r"target\s*\((\d{4})\)", _normalized_cell(cell)))
                           for index, cell in enumerate(headers)]
                dates = [(index, match[1]) for index, match in targets if match]
                indicators = [index for index, cell in enumerate(headers)
                              if _normalized_cell(cell) == "key performance indicators"]
                baselines = [(index, match[1]) for index, cell in enumerate(headers)
                             if (match := re.fullmatch(r"baseline\s*\((\d{4})\)", _normalized_cell(cell)))]
                if len(dates) != 1 or len(indicators) != 1 or len(baselines) != 1:
                    continue
                column, year = dates[0]
                baseline_column, baseline_year = baselines[0]
                header_page = pdf[link["pdf_page_number"] - 1]
                table_page = pdf[unit.page_number - 1]
                header = _measured_table(header_page, link.get("header_table_bbox"), cache)
                table = _measured_table(table_page, link.get("table_bbox"), cache)
                if header is None or table is None:
                    continue
                header_rows = rows(header_page, header)
                if not header_rows or list(map(_normalized_cell, header_rows[0])) != list(map(_normalized_cell, headers)):
                    continue
                for row in rows(table_page, table):
                    if len(row) != len(headers):
                        continue
                    label = _normalized_cell(row[indicators[0]])
                    value = _normalized_cell(row[column])
                    if label and value and label in pieces and value in pieces:
                        matches.append((link, year, value, row[baseline_column], baseline_year))
            if len(matches) != 1:
                continue
            link, year, value, baseline, baseline_year = matches[0]
            number = _number(value)
            percent = candidate.units.casefold().strip() in {"%", "percent", "percentage"}
            baseline_mismatch = (candidate.baseline_value is not None and
                                 _number(baseline) != (Decimal(str(candidate.baseline_value)), percent))
            if (number != (Decimal(str(candidate.target_numeric_value)), percent)
                    or baseline_mismatch or (candidate.by_when and candidate.by_when != year)
                    or (candidate.baseline_year and candidate.baseline_year != baseline_year)):
                logger.log_event(pipeline_stage="table_visual_source_audit", event_type="TABLE_VALUE_NEEDS_VERIFICATION",
                    status="WARNING", source_id=runtime.record.source_id, page_ids=[unit.unit_id],
                    candidate_ids=[candidate.candidate_id], summary="The candidate value, baseline or period needs visual verification.",
                    payload={"target_cell": value, "baseline_cell": baseline, "target_year": year,
                             "candidate_value": candidate.target_numeric_value, "candidate_units": candidate.units,
                             "candidate_baseline": candidate.baseline_value, "candidate_year": candidate.by_when})
                continue
            header_id = link["context_page_id"]
            if candidate.by_when and header_id in candidate.document_context_page_ids:
                continue
            candidate.by_when = year
            if header_id not in candidate.document_context_page_ids:
                candidate.document_context_page_ids.append(header_id)
            logger.log_event(pipeline_stage="table_visual_source_audit", event_type="TABLE_PERIOD_FROM_LINKED_HEADER",
                status="RECORDED", source_id=runtime.record.source_id, page_ids=[unit.unit_id, header_id],
                candidate_ids=[candidate.candidate_id], summary="Read the target period from the linked original table header.",
                payload={"by_when": year, "header": link, "target_cell": value})
