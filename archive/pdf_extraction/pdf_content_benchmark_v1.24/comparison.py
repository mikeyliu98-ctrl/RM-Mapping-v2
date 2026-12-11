"""Deterministic disagreement signals for independent whole-document passes.

Agreement is never evidence of completeness: two passes can omit the same source
content.  This module compares saved output only and never chooses or rewrites a
candidate.  Wording, case, punctuation, numeric notation and repeated occurrences
remain significant.  Only whitespace, provenance geometry/IDs, and adjacent
paragraph segmentation are ignored.
"""

from collections import Counter
from difflib import SequenceMatcher
import re

from .evaluation import tokens
from .schemas import DocumentContent, PageExtraction


COMPARATOR_VERSION = "page-content-comparison-v1"
_VISUAL_TYPES = {"image", "diagram", "chart", "unreadable"}


def _normal_text(value):
    """Collapse whitespace without changing spelling or Unicode characters."""
    return re.sub(r"\s+", " ", value or "").strip()


def _table_signature(table):
    if table is None:
        return None
    return {
        "row_count": table["row_count"],
        "column_count": table["column_count"],
        "cells": [
            {
                "row": cell["row"], "column": cell["column"],
                "row_span": cell["row_span"], "column_span": cell["column_span"],
                "is_header": cell["is_header"], "text_tokens": tokens(cell["text"]),
            }
            for cell in sorted(table["cells"], key=lambda cell: (cell["row"], cell["column"]))
        ],
    }


def _ordered_tokens(page):
    result = []
    for block in sorted(page["blocks"], key=lambda item: item["reading_order"]):
        # Compare extra table text too: it can contain a title absent from cells.
        result.extend(tokens(block["text"]))
        if block["table"] is not None:
            for cell in sorted(block["table"]["cells"], key=lambda item: (item["row"], item["column"])):
                result.extend(tokens(cell["text"]))
        elif block["list_items"] and not block["text"]:
            for item in block["list_items"]:
                result.extend(tokens(item))
    return result


def _content_signature(page):
    result = []
    for block in sorted(page["blocks"], key=lambda item: item["reading_order"]):
        event = {
            "block_type": block["block_type"], "heading_level": block["heading_level"],
            "text_tokens": tokens(block["text"]),
            "list_items": [tokens(item) for item in block["list_items"]],
            "table": _table_signature(block["table"]),
            "estimated_chart_values": [tokens(item) for item in block["estimated_chart_values"]],
        }
        if block["block_type"] in _VISUAL_TYPES:
            # Different full-page/crop paths are provenance choices. Losing the
            # retained source image itself remains a review signal.
            event["retained_source_image"] = bool(block["source_image_ref"])
        mergeable = (
            block["block_type"] == "paragraph" and block["heading_level"] is None
            and not block["list_items"] and not block["estimated_chart_values"]
        )
        if mergeable and result and result[-1]["mergeable"]:
            result[-1]["content"]["text_tokens"].extend(event["text_tokens"])
        else:
            result.append({"mergeable": mergeable, "content": event})
    return [item["content"] for item in result]


def _table_signatures(page):
    return [_table_signature(block["table"])
            for block in sorted(page["blocks"], key=lambda item: item["reading_order"])
            if block["table"] is not None]


def _list_signatures(page):
    return [{"text_tokens": tokens(block["text"]),
             "list_items": [tokens(item) for item in block["list_items"]]}
            for block in sorted(page["blocks"], key=lambda item: item["reading_order"])
            if block["block_type"] == "list" or block["list_items"]]


def _notes(page):
    uncertainty, visual, estimates = [], [], []

    def add_notes(notes, location):
        normalized = sorted(_normal_text(note) for note in notes if _normal_text(note))
        if normalized:
            uncertainty.append({"location": location, "notes": normalized})

    add_notes(page["uncertainty_notes"], {"kind": "page"})
    table_index = 0
    for block in sorted(page["blocks"], key=lambda item: item["reading_order"]):
        location = {"kind": block["block_type"], "text_tokens": tokens(block["text"])}
        add_notes(block["uncertainty_notes"], location)
        if _normal_text(block["visual_extraction_notes"]):
            visual.append({"location": location, "note": _normal_text(block["visual_extraction_notes"])})
        if block["estimated_chart_values"]:
            estimates.append({"location": location,
                              "values": [_normal_text(value) for value in block["estimated_chart_values"]]})
        if block["table"] is not None:
            add_notes(block["table"]["uncertainty_notes"], {"kind": "table", "index": table_index})
            for cell in sorted(block["table"]["cells"], key=lambda item: (item["row"], item["column"])):
                add_notes(cell["uncertainty_notes"], {"kind": "cell", "table_index": table_index,
                    "row": cell["row"], "column": cell["column"]})
            table_index += 1
    return uncertainty, visual, estimates


def _text_differences(first, second):
    # The full token lists can be reconstructed from authoritative candidate
    # JSON. Keep reports bounded on severely different pages.
    matcher = SequenceMatcher(None, first, second, autojunk=False)
    differences = []
    for kind, i, j, k, l in matcher.get_opcodes():
        if kind != "equal":
            differences.append({"kind": kind, "first_start": i, "second_start": k,
                "first_token_count": j-i, "second_token_count": l-k,
                "first_tokens": first[i:min(j, i+40)], "second_tokens": second[k:min(l, k+40)]})
    return {"ordered_token_similarity": matcher.ratio(),
            "text_differences": differences[:50],
            "text_differences_truncated": len(differences) > 50}


def compare_pages(first: dict, second: dict) -> dict:
    """Compare the same actual PDF page without changing either candidate.

    ``agrees`` means equal comparable content with no unresolved extraction
    status/uncertainty. It never means source-verified, complete, or accepted.
    Partial pages therefore require review even if their text matches. Visual
    descriptions are retained as advisory differences: Python cannot establish
    their semantic equivalence, but a photo-description paraphrase alone does not
    justify another extraction call. Actual text and explicit uncertainty remain
    acceptance-blocking comparisons. A caption represented as a merged table
    title row is deliberately a structural disagreement rather than guessed
    equivalence.
    """
    first = PageExtraction.model_validate(first).model_dump(mode="json")
    second = PageExtraction.model_validate(second).model_dump(mode="json")
    if first["pdf_page_number"] != second["pdf_page_number"]:
        raise ValueError("Cannot compare different actual PDF page numbers")

    differences, advisories = [], []
    first_tokens, second_tokens = _ordered_tokens(first), _ordered_tokens(second)
    first_notes, first_visual, first_estimates = _notes(first)
    second_notes, second_visual, second_estimates = _notes(second)
    content_equal = _content_signature(first) == _content_signature(second)
    ordered_equal = first_tokens == second_tokens
    occurrences_equal = Counter(first_tokens) == Counter(second_tokens)
    table_equal = _table_signatures(first) == _table_signatures(second)
    list_equal = _list_signatures(first) == _list_signatures(second)
    label_equal = _normal_text(first["printed_page_label"]) == _normal_text(second["printed_page_label"])
    notes_equal, visual_equal = first_notes == second_notes, first_visual == second_visual
    estimates_equal = first_estimates == second_estimates

    if not label_equal:
        differences.append("printed_page_label")
    if not ordered_equal:
        differences.append("reading_order" if occurrences_equal else "text_content")
    if not table_equal:
        differences.append("table_structure_or_cells")
    if not list_equal:
        differences.append("list_structure_or_items")
    if not content_equal:
        differences.append("content_structure")
    if not notes_equal:
        differences.append("uncertainty_notes")
    if not visual_equal:
        advisories.append("visual_extraction_notes")
    if not estimates_equal:
        differences.append("estimated_chart_values")
    if first["status"] != second["status"]:
        differences.append("page_status")
    unresolved = first["status"] != "complete" or second["status"] != "complete"
    unreadable_blocks = any(block["block_type"] == "unreadable"
        for page in (first, second) for block in page["blocks"])
    if unresolved or unreadable_blocks:
        differences.append("unresolved_extraction")
    has_uncertainty = bool(first_notes or second_notes)
    if has_uncertainty:
        differences.append("extraction_uncertainty")
    if first_estimates or second_estimates:
        differences.append("chart_estimates_require_review")

    details = {
        "comparator_version": COMPARATOR_VERSION,
        "basis": "Independent output agreement; not source verification or completeness",
        "block_count_is_completeness": False,
        "first_status": first["status"], "second_status": second["status"],
        "content_equal": content_equal, "ordered_text_equal": ordered_equal,
        "token_occurrences_equal": occurrences_equal, "table_structure_equal": table_equal,
        "list_structure_equal": list_equal, "printed_page_label_equal": label_equal,
        "uncertainty_equal": notes_equal, "visual_notes_equal": visual_equal,
        "has_uncertainty": has_uncertainty,
        "requires_source_review": True,
        "source_review_reason": "Independent agreement cannot detect a shared omission",
        "first_token_count": len(first_tokens), "second_token_count": len(second_tokens),
        "first_printed_page_label": first["printed_page_label"],
        "second_printed_page_label": second["printed_page_label"],
        "first_uncertainty": first_notes, "second_uncertainty": second_notes,
        "first_visual_notes": first_visual, "second_visual_notes": second_visual,
        "advisories": advisories,
        "visual_notes_limitation": "Descriptive notes are compared conservatively as advisory wording "
            "differences, not semantic judgements. Any visible wording belongs in extracted text; "
            "unreadable content belongs in explicit uncertainty/status fields. Source checks remain necessary.",
        **_text_differences(first_tokens, second_tokens),
    }
    return {"agrees": not differences, "differences": differences,
            "advisories": advisories, "details": details}


def compare_documents(first: dict, second: dict) -> list[dict]:
    """Compare complete page inventories from two passes of the same PDF.

    Missing pages must have explicit failed/unresolved placeholders. Silently
    incomplete inventories and differing document identities are rejected.
    """
    first = DocumentContent.model_validate(first).model_dump(mode="json")
    second = DocumentContent.model_validate(second).model_dump(mode="json")
    if not first["pdf_sha256"] or first["pdf_sha256"] != second["pdf_sha256"]:
        raise ValueError("Documents must have the same nonempty PDF hash")
    if first["total_pdf_pages"] != second["total_pdf_pages"]:
        raise ValueError("Documents must have the same actual PDF page count")
    expected = set(range(1, first["total_pdf_pages"]+1))
    first_pages = {page["pdf_page_number"]: page for page in first["pages"]}
    second_pages = {page["pdf_page_number"]: page for page in second["pages"]}
    if set(first_pages) != expected or set(second_pages) != expected:
        raise ValueError("Each document must contain every actual PDF page number exactly once")
    return [{"pdf_page_number": number, **compare_pages(first_pages[number], second_pages[number])}
            for number in sorted(expected)]
