"""Build policy page references from the locked page inventory and PDF margins."""

from pathlib import Path
import re

from policy_mapping_v2.workflow.storage import file_digest


PAGE_MARKER = re.compile(r"page\s+([a-z]?\d{1,4}|[ivxlcdm]+|[a-z]-\d{1,4})(?:\s+of\s+\d{1,4})?",
                         re.IGNORECASE)
STANDALONE_NUMBER = re.compile(r"[0-9]{1,4}")


def _margin_labels(page, imported_label):
    import pymupdf

    explicit = set()
    standalone = set()
    for block in page.get_text("dict", flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES)["blocks"]:
        for line in block.get("lines", []):
            text = " ".join("".join(span["text"] for span in line["spans"]).split())
            rect = pymupdf.Rect(line["bbox"]) * page.rotation_matrix
            x = (rect.x0 + rect.x1) / (2 * page.rect.width)
            y = (rect.y0 + rect.y1) / (2 * page.rect.height)
            if not (0 <= x <= 1 and (0 <= y <= .08 or .92 <= y <= 1)):
                continue
            marker = PAGE_MARKER.fullmatch(text)
            if marker:
                explicit.add(marker[1])
            elif imported_label and text == imported_label:
                explicit.add(text)
            elif STANDALONE_NUMBER.fullmatch(text):
                # Page numbers usually sit at an edge or centered. Reduce mirrored
                # left/right footers to the same horizontal position for comparison.
                edge = min(x, 1 - x)
                if edge <= .2 or edge >= .45:
                    standalone.add((text, round(edge, 3), round(y, 3)))
    if explicit:
        return (next(iter(explicit)) if len(explicit) == 1 else None), None
    return None, next(iter(standalone)) if len(standalone) == 1 else None


def _printed_labels(pdf, imported):
    choices = [_margin_labels(page, imported.get(page.number + 1, "")) for page in pdf]
    labels = {}
    for index, (label, number) in enumerate(choices):
        if label:
            labels[index + 1] = (label, "source_pdf_margin")
        elif number:
            for neighbor in (index - 1, index + 1):
                if not 0 <= neighbor < len(choices):
                    continue
                other = choices[neighbor][1]
                if (other and int(other[0]) - int(number[0]) == neighbor - index
                        and abs(other[1] - number[1]) <= .03 and abs(other[2] - number[2]) <= .025):
                    labels[index + 1] = (number[0], "consecutive_source_pdf_margin")
                    break
    return labels


def bind_page_locators(runtime):
    """Attach source-verified labels to the working units, once per document."""
    units = runtime.snapshot.units
    if all("printed_page_label_basis" in unit.metadata for unit in units):
        return
    source = getattr(runtime.snapshot, "authoritative_pdf_path", None)
    if not source or Path(source).suffix.lower() != ".pdf" or not Path(source).is_file():
        return
    if file_digest(source) != runtime.record.authoritative_pdf_sha256:
        raise ValueError("Original PDF changed before page locator verification")

    import pymupdf

    imported = {unit.page_number: unit.metadata.get("printed_page_label", "") for unit in units}
    with pymupdf.open(source) as pdf:
        if len(pdf) != len(units):
            raise ValueError("Original PDF page count differs from the frozen page inventory")
        labels = _printed_labels(pdf, imported)
    for unit in units:
        label, basis = labels.get(unit.page_number, ("", "unverified"))
        unit.metadata.update(printed_page_label=label, printed_page_label_basis=basis)
        unit.locator = f"PDF p. {unit.page_number}"
        if label:
            unit.locator += f"; printed p. {label}"


def bind_candidate_locators(runtime, candidates, origins, logger):
    """Use only primary pages assigned to the extraction or omission request."""
    if not origins:
        return
    for candidate in candidates:
        pages = candidate.source_unit_ids
        assigned = origins.get(candidate.origin_chunk_id, set())
        if (not pages or not set(pages).issubset(assigned)
                or any(page not in runtime.unit_lookup for page in pages)):
            continue
        units = sorted((runtime.unit_lookup[page] for page in set(pages)), key=lambda unit: unit.page_number)
        locator = "; ".join(unit.locator for unit in units)
        if locator == candidate.page_or_section:
            continue
        before = candidate.page_or_section
        candidate.page_or_section = locator
        logger.log_event(pipeline_stage="workflow_evidence", event_type="SOURCE_LOCATOR_BOUND",
            status="RECORDED", source_id=candidate.source_id, candidate_ids=[candidate.candidate_id],
            page_ids=pages, summary="Bound the candidate locator to the assigned source pages.",
            payload={"before": before, "after": locator, "pages": [
                {"pdf_page_number": unit.page_number, "printed_page_label": unit.metadata.get("printed_page_label"),
                 "label_basis": unit.metadata.get("printed_page_label_basis", "imported")}
                for unit in units]})
