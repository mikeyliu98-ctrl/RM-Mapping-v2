"""Deterministic assembly must preserve content and make every gap explicit."""

from copy import deepcopy

import pytest
from pydantic import ValidationError

from pdf_content_benchmark.assembly import ASSEMBLY_VERSION, assemble_document
from pdf_content_benchmark.schemas import DocumentContent
from pdf_content_benchmark.storage import digest
from .conftest import block, document, page


def candidates():
    a = document([
        page("First pass, first page.", number=1,
             blocks=[block("First pass, first page.", 1, "A-P1")]),
        page("First pass, second page.", number=2,
             blocks=[block("First pass, second page.", 2, "A-P2")]),
        page("First pass, third page.", number=3,
             blocks=[block("First pass, third page.", 3, "A-P3")]),
    ])
    b = deepcopy(a)
    for p in b["pages"]:
        p["blocks"][0]["text"] = p["blocks"][0]["text"].replace("First", "Second")
        p["blocks"][0]["block_id"] = p["blocks"][0]["block_id"].replace("A-", "B-")
    return {"pass-a": a, "pass-b": b}


def metadata(values):
    return {k: deepcopy(v) for k, v in values["pass-a"].items() if k != "pages"}


def selected(candidate_id="pass-a", accepted=True, reason="Verified against the original page", **kwargs):
    return {"candidate_id": candidate_id, "accepted": accepted, "reason": reason, **kwargs}


def test_disjoint_accepted_selections_cover_every_page_and_keep_lineage():
    values = candidates()
    choices = {1: selected("pass-a"), 2: selected("pass-b"),
               3: selected("pass-a", verification="Human checked the visible footnote")}
    result = assemble_document(metadata(values), values, choices, require_accepted=True)
    assert result["status"] == "accepted" and result["unresolved_pages"] == []
    assert [p["pdf_page_number"] for p in result["document"]["pages"]] == [1, 2, 3]
    assert result["document"]["pages"] == [
        values["pass-a"]["pages"][0], values["pass-b"]["pages"][1], values["pass-a"]["pages"][2],
    ]
    manifest = result["manifest"]
    assert manifest["version"] == ASSEMBLY_VERSION
    assert manifest["accepted_pages"] == [1, 2, 3]
    assert manifest["assembled_document_sha256"] == digest(result["document"])
    assert manifest["candidate_document_sha256"] == {key: digest(value) for key, value in values.items()}
    assert manifest["pages"][1]["source_document_sha256"] == digest(values["pass-b"])
    assert manifest["pages"][1]["source_page_sha256"] == manifest["pages"][1]["assembled_page_sha256"]
    assert all(item["copied_exactly"] for item in manifest["pages"])
    assert manifest["pages"][2]["verification"] == "Human checked the visible footnote"
    DocumentContent.model_validate(result["document"], strict=True)


def test_missing_selections_do_not_auto_select_even_when_candidates_agree():
    values = candidates()
    values["pass-b"] = deepcopy(values["pass-a"])
    result = assemble_document(metadata(values), values, {})
    assert result["status"] == "draft" and result["unresolved_pages"] == [1, 2, 3]
    assert all(p["status"] == "failed" and not p["blocks"] for p in result["document"]["pages"])
    assert all("no version selected" in p["uncertainty_notes"][0] for p in result["document"]["pages"])
    assert all(item["candidate_id"] is None and not item["accepted"] for item in result["manifest"]["pages"])
    with pytest.raises(ValueError, match="resolution.*1, 2, 3"):
        assemble_document(metadata(values), values, {}, require_accepted=True)


def test_failed_source_cannot_be_accepted_and_keeps_failure_notes():
    values = candidates()
    values["pass-a"]["pages"][1] = page(
        number=2, status="failed", printed_page_label="iv", blocks=[],
        uncertainty_notes=["Connection failed on both attempts"],
    )
    choices = {n: selected() for n in (1, 2, 3)}
    result = assemble_document(metadata(values), values, choices)
    assert result["unresolved_pages"] == [2]
    failed = result["document"]["pages"][1]
    assert failed["printed_page_label"] == "iv"
    assert failed["status"] == "failed" and failed["blocks"] == []
    assert failed["uncertainty_notes"][0] == "Connection failed on both attempts"
    assert "cannot be accepted" in failed["uncertainty_notes"][1]
    record = result["manifest"]["pages"][1]
    assert record["requested_accepted"] and not record["accepted"] and not record["copied_exactly"]
    assert record["source_page_sha256"] == digest(values["pass-a"]["pages"][1])
    with pytest.raises(ValueError, match="resolution.*2"):
        assemble_document(metadata(values), values, choices, require_accepted=True)


def test_selected_candidate_missing_page_produces_placeholder():
    values = candidates()
    del values["pass-b"]["pages"][1]
    result = assemble_document(metadata(values), values, {1: selected(), 2: selected("pass-b"), 3: selected()})
    assert result["unresolved_pages"] == [2]
    assert "has no output" in result["document"]["pages"][1]["uncertainty_notes"][0]
    assert result["manifest"]["pages"][1]["source_page_sha256"] is None


def test_unaccepted_selection_retains_candidate_exactly_but_cannot_finalize():
    values = candidates()
    choices = {1: selected(), 2: selected("pass-b", accepted=False, reason="Awaiting source review"), 3: selected()}
    result = assemble_document(metadata(values), values, choices)
    assert result["document"]["pages"][1] == values["pass-b"]["pages"][1]
    assert result["unresolved_pages"] == [2] and result["status"] == "draft"
    assert result["manifest"]["pages"][1]["copied_exactly"]
    with pytest.raises(ValueError, match="resolution.*2"):
        assemble_document(metadata(values), values, choices, require_accepted=True)


def test_partial_unreadable_table_content_and_notes_are_not_rewritten():
    values = candidates()
    cells = [
        {"row": 0, "column": 0, "text": "Cofee break", "row_span": 1, "column_span": 2,
         "is_header": True, "bbox": None, "uncertainty_notes": ["Printed source spelling retained"]},
        {"row": 1, "column": 0, "text": "12.50%", "row_span": 1, "column_span": 1,
         "is_header": False, "bbox": None, "uncertainty_notes": []},
        {"row": 1, "column": 1, "text": "Original\nwording, café", "row_span": 1, "column_span": 1,
         "is_header": False, "bbox": None, "uncertainty_notes": []},
    ]
    source = page(number=1, status="partial", printed_page_label="xx",
        uncertainty_notes=["One image label unreadable"], blocks=[
            block("", 1, "A-P1-table", block_type="table", extraction_method="mixed",
                  table={"row_count": 2, "column_count": 2, "cells": cells,
                         "uncertainty_notes": ["Grid supported by the source"]},
                  source_image_ref="pdf/images/page-00001-detail-0004.png",
                  source_region_ids=["N00004"], uncertainty_notes=["Header uncertainty"],
                  bbox={"x0": 10.0, "y0": 20.0, "x1": 30.0, "y1": 40.0}),
            block("[unreadable]", 1, "A-P1-image", order=1, block_type="image", extraction_method="vision",
                  source_image_ref="pdf/images/page-00001.png", visual_extraction_notes="Known image retained",
                  uncertainty_notes=["Do not estimate values"]),
        ])
    values["pass-a"]["pages"][0] = source
    values["pass-a"]["pages"][2] = page(number=3, status="unreadable", blocks=[],
                                         uncertainty_notes=["Scan cannot be read"])
    result = assemble_document(metadata(values), values, {n: selected() for n in (1, 2, 3)}, require_accepted=True)
    assert result["document"]["pages"][0] == source
    assert result["document"]["pages"][0]["status"] == "partial"
    assert result["document"]["pages"][2]["status"] == "unreadable"
    assert digest(result["document"]["pages"][0]) == digest(source)
    assert result["manifest"]["pages"][0]["source_page_sha256"] == digest(source)


@pytest.mark.parametrize("key,value", [
    ("pdf_sha256", "different-pdf"), ("total_pdf_pages", 4),
    ("document_id", "other-document"), ("filename", "other.pdf"),
    ("bbox_coordinate_system", "different-coordinate-system"),
])
def test_inconsistent_document_metadata_is_rejected(key, value):
    values = candidates()
    original_metadata = metadata(values)
    values["pass-b"][key] = value
    with pytest.raises(ValueError, match=f"metadata differs: {key}"):
        assemble_document(original_metadata, values, {1: selected()})


@pytest.mark.parametrize("changes,match", [
    ({"candidate_id": "unknown"}, "Unknown candidate_id"),
    ({"candidate_id": ["pass-a", "pass-b"]}, "one candidate_id"),
    ({"accepted": "true"}, "explicitly true or false"),
    ({"reason": ""}, "nonempty"),
    ({"verification": {"accepted": True}}, "verification must be a string"),
    ({"alternative_candidate_id": "pass-b"}, "Unknown selection fields"),
])
def test_ambiguous_or_invalid_selection_is_rejected(changes, match):
    values = candidates()
    choice = {**selected(), **changes}
    with pytest.raises(ValueError, match=match):
        assemble_document(metadata(values), values, {1: choice})


@pytest.mark.parametrize("number", [0, 4, "1", True])
def test_selection_page_number_is_actual_integer_in_range(number):
    values = candidates()
    with pytest.raises(ValueError, match="invalid actual PDF page"):
        assemble_document(metadata(values), values, {number: selected()})


def test_wrong_block_page_and_duplicate_source_page_are_rejected():
    values = candidates()
    values["pass-a"]["pages"][0]["blocks"][0]["pdf_page_number"] = 2
    with pytest.raises(ValidationError, match="Block page number"):
        assemble_document(metadata(values), values, {})
    values = candidates()
    values["pass-a"]["pages"].append(deepcopy(values["pass-a"]["pages"][0]))
    with pytest.raises(ValidationError, match="Duplicate or out-of-range"):
        assemble_document(metadata(values), values, {})


def test_duplicate_block_ids_in_source_and_across_selected_candidates_are_rejected():
    values = candidates()
    values["pass-a"]["pages"][1]["blocks"][0]["block_id"] = "A-P1"
    with pytest.raises(ValidationError, match="globally unique"):
        assemble_document(metadata(values), values, {})
    values = candidates()
    values["pass-b"]["pages"][1]["blocks"][0]["block_id"] = "A-P1"
    with pytest.raises(ValidationError, match="globally unique"):
        assemble_document(metadata(values), values, {1: selected("pass-a"), 2: selected("pass-b"), 3: selected()})


def test_no_mutation_or_aliasing_and_repeatability():
    values = candidates()
    doc_meta = metadata(values)
    choices = {n: selected() for n in (1, 2, 3)}
    original = deepcopy((doc_meta, values, choices))
    result = assemble_document(doc_meta, values, choices)
    assert (doc_meta, values, choices) == original
    assert assemble_document(doc_meta, values, choices) == result
    result["document"]["pages"][0]["blocks"][0]["text"] = "Changed only in result"
    result["manifest"]["pages"][0]["reason"] = "Changed only in result"
    assert (doc_meta, values, choices) == original


@pytest.mark.parametrize("changes", [{"pdf_sha256": ""}, {"total_pdf_pages": 0},
                                      {"total_pdf_pages": True}, {"schema_version": "future-schema"}])
def test_metadata_requires_document_identity_and_supported_schema(changes):
    values = candidates()
    doc_meta = {**metadata(values), **changes}
    with pytest.raises(ValueError):
        assemble_document(doc_meta, values, {})


def test_metadata_without_schema_version_and_empty_candidates_create_explicit_draft():
    values = candidates()
    doc_meta = metadata(values)
    del doc_meta["schema_version"]
    result = assemble_document(doc_meta, {}, {})
    assert result["document"]["schema_version"] == "pdf-content-v1"
    assert result["unresolved_pages"] == [1, 2, 3]
    assert result["manifest"]["candidate_document_sha256"] == {}
