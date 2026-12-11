"""Offline disagreement checks independent of block counts and model calls."""

from copy import deepcopy

import pytest

from pdf_content_benchmark.comparison import compare_documents, compare_pages
from .conftest import block, document, page


def table(cells=None, rows=2, columns=2):
    def cell(row, column, text, row_span=1, column_span=1):
        return {"row": row, "column": column, "text": text, "row_span": row_span,
                "column_span": column_span, "is_header": row == 0, "bbox": None,
                "uncertainty_notes": []}
    return {"row_count": rows, "column_count": columns, "uncertainty_notes": [],
            "cells": cells or [cell(0, 0, "Heading", column_span=2),
                              cell(1, 0, "Value"), cell(1, 1, "12.5%") ]}


def test_whitespace_and_adjacent_paragraph_segmentation_agree():
    first = page("Left column wording. Right column wording, 12.5%.")
    second = page(blocks=[block(" Left\ncolumn wording. ", block_id="changed-A"),
        block("Right column\twording, 12.5%.", block_id="changed-B", order=1,
              bbox={"x0": 5, "y0": 5, "x1": 20, "y1": 20}, extraction_method="vision")])
    result = compare_pages(first, second)
    assert result["agrees"] and not result["differences"]
    assert result["details"]["block_count_is_completeness"] is False
    assert result["details"]["requires_source_review"] is True


@pytest.mark.parametrize("second", ["Breeding ewes Breeding ewes Breeding ewes Breeding ewes",
    "Breeding ewes breeding ewes Breeding ewes", "Breeding ewes Breeding ewe Breeding ewes"])
def test_repeated_diagram_label_occurrences_and_wording_preserved(second):
    first = page("Breeding ewes Breeding ewes Breeding ewes")
    result = compare_pages(first, page(second))
    assert not result["agrees"] and "text_content" in result["differences"]


@pytest.mark.parametrize("wording", ["Coffee break", "cofee break", "Cofee break!", "Cofee break 15%"])
def test_spelling_case_punctuation_and_numbers_are_significant(wording):
    assert not compare_pages(page("Cofee break"), page(wording))["agrees"]


def test_reversed_column_order_detected_even_with_identical_occurrences():
    first = page(blocks=[block("Left first.", block_id="L"),
                         block("Right next.", block_id="R", order=1)])
    second = deepcopy(first)
    second["blocks"][0]["reading_order"] = 1
    second["blocks"][1]["reading_order"] = 0
    result = compare_pages(first, second)
    assert "reading_order" in result["differences"]
    assert result["details"]["token_occurrences_equal"]


def test_printed_page_label_is_separate_from_actual_page_number():
    result = compare_pages(page(printed_page_label="iv"), page(printed_page_label="4"))
    assert "printed_page_label" in result["differences"]
    with pytest.raises(ValueError, match="different actual PDF page"):
        compare_pages(page(number=1), page(number=2))


def test_cell_order_is_irrelevant_but_positions_and_spans_are_not():
    first = page(blocks=[block("", block_type="table", table=table())])
    second = deepcopy(first)
    second["blocks"][0]["table"]["cells"].reverse()
    assert compare_pages(first, second)["agrees"]
    second["blocks"][0]["table"]["cells"][-1]["column_span"] = 1
    result = compare_pages(first, second)
    assert not result["agrees"] and "table_structure_or_cells" in result["differences"]
    assert result["details"]["ordered_text_equal"]


def test_same_table_text_different_cell_position_or_header_detected():
    first = page(blocks=[block("", block_type="table", table=table())])
    second = deepcopy(first)
    second["blocks"][0]["table"]["cells"][1]["is_header"] = True
    assert "table_structure_or_cells" in compare_pages(first, second)["differences"]
    second = deepcopy(first)
    a, b = second["blocks"][0]["table"]["cells"][1:]
    a["column"], b["column"] = b["column"], a["column"]
    assert not compare_pages(first, second)["agrees"]


def test_table_block_extra_text_cannot_be_silently_discarded():
    first = page(blocks=[block("Table title", block_type="table", table=table())])
    second = deepcopy(first)
    second["blocks"][0]["text"] = ""
    assert "text_content" in compare_pages(first, second)["differences"]


def test_caption_vs_merged_table_title_row_requires_review():
    first = page(blocks=[block("Table title", block_id="caption", block_type="caption"),
        block("", block_id="table", order=1, block_type="table", table=table())])
    merged = table()
    for cell in merged["cells"]:
        cell["row"] += 1
    merged["row_count"] += 1
    merged["cells"].insert(0, {"row": 0, "column": 0, "text": "Table title", "row_span": 1,
        "column_span": 2, "is_header": True, "bbox": None, "uncertainty_notes": []})
    second = page(blocks=[block("", block_type="table", table=merged)])
    result = compare_pages(first, second)
    assert not result["agrees"] and "content_structure" in result["differences"]
    assert "table_structure_or_cells" in result["differences"]
    assert result["details"]["ordered_text_equal"]


def test_merged_row_span_difference_with_identical_text_requires_review():
    grid = table()
    grid["cells"][0]["column_span"] = 1
    grid["cells"][0]["row_span"] = 2
    grid["cells"].pop(1)
    first = page(blocks=[block("", block_type="table", table=grid)])
    second = deepcopy(first)
    second["blocks"][0]["table"]["cells"][0]["row_span"] = 1
    result = compare_pages(first, second)
    assert "table_structure_or_cells" in result["differences"]
    assert result["details"]["ordered_text_equal"]


def test_list_items_are_compared_even_when_text_stays_the_same():
    first = page(blocks=[block("A. First B. Second", block_type="list", list_items=["A. First", "B. Second"])])
    second = deepcopy(first)
    second["blocks"][0]["list_items"] = ["A. First"]
    result = compare_pages(first, second)
    assert result["details"]["ordered_text_equal"]
    assert "list_structure_or_items" in result["differences"]
    assert not result["agrees"]


def test_list_only_content_missing_item_or_reordering_is_detected():
    first = page(blocks=[block("", block_type="list", list_items=["A. First", "B. Second"])])
    second = deepcopy(first)
    second["blocks"][0]["list_items"].reverse()
    assert "reading_order" in compare_pages(first, second)["differences"]
    second["blocks"][0]["list_items"] = ["A. First"]
    assert "text_content" in compare_pages(first, second)["differences"]


def test_complete_blank_pages_agree_but_failures_never_agree():
    blank = page(blocks=[])
    assert compare_pages(blank, blank)["agrees"]
    for status in ("failed", "unreadable", "partial"):
        unresolved = page(blocks=[], status=status)
        result = compare_pages(unresolved, unresolved)
        assert not result["agrees"] and "unresolved_extraction" in result["differences"]


def test_identical_uncertainty_and_unreadable_blocks_still_require_review():
    uncertain = page(uncertainty_notes=["Small text could not be read"])
    assert "extraction_uncertainty" in compare_pages(uncertain, uncertain)["differences"]
    unreadable = page(blocks=[block("", block_type="unreadable")])
    assert not compare_pages(unreadable, unreadable)["agrees"]


def test_visual_notes_are_preserved_as_conservative_advisories():
    first = page(blocks=[block("Organic", block_type="image", source_image_ref="first-crop.png",
        visual_extraction_notes="Jar labels unreadable")])
    second = deepcopy(first)
    second["blocks"][0]["source_image_ref"] = "different-full-page.png"
    assert compare_pages(first, second)["agrees"]
    second["blocks"][0]["visual_extraction_notes"] = "Jar labels read as Organic Honey"
    result = compare_pages(first, second)
    assert "visual_extraction_notes" in result["advisories"]
    assert result["details"]["second_visual_notes"][0]["note"] == "Jar labels read as Organic Honey"
    assert result["agrees"]
    second = deepcopy(first)
    second["blocks"][0]["source_image_ref"] = None
    assert not compare_pages(first, second)["agrees"]


def test_photo_description_paraphrase_alone_does_not_trigger_paid_retry():
    first = page(blocks=[block("Label 2022", block_type="image", source_image_ref="source.png",
        visual_extraction_notes="Photo of cattle standing in a field")])
    second = deepcopy(first)
    second["blocks"][0]["visual_extraction_notes"] = "The photo depicts livestock outdoors"
    result = compare_pages(first, second)
    assert result["agrees"] and not result["differences"]
    assert result["advisories"] == ["visual_extraction_notes"]
    assert result["details"]["requires_source_review"]


def test_pullquote_moved_to_visual_notes_is_still_a_text_disagreement():
    first = page(blocks=[block("Exact original pull-quote", block_type="image", source_image_ref="source.png")])
    second = deepcopy(first)
    second["blocks"][0]["text"] = ""
    second["blocks"][0]["visual_extraction_notes"] = "Exact original pull-quote"
    result = compare_pages(first, second)
    assert not result["agrees"] and "text_content" in result["differences"]
    assert "visual_extraction_notes" in result["advisories"]


def test_chart_estimates_remain_separate_and_require_review():
    estimate = page(blocks=[block("Visible labels", block_type="chart", estimated_chart_values=["Estimate: 12"])])
    assert "chart_estimates_require_review" in compare_pages(estimate, estimate)["differences"]


def test_paragraph_chunking_does_not_hide_meaningful_heading_or_caption_order():
    first = page(blocks=[block("First paragraph.", block_id="A"),
        block("Heading", block_id="H", order=1, block_type="heading", heading_level=2),
        block("Last paragraph.", block_id="B", order=2)])
    second = page(blocks=[block("First paragraph. Last paragraph.", block_id="A"),
        block("Heading", block_id="H", order=1, block_type="heading", heading_level=2)])
    assert not compare_pages(first, second)["agrees"]


def test_compare_documents_orders_actual_pages_and_never_mutates_candidates():
    first = document([page("Second", number=2, blocks=[block("Second", number=2, block_id="P2")]),
                      page("First", number=1, blocks=[block("First", number=1, block_id="P1")])])
    second = deepcopy(first)
    before_first, before_second = deepcopy(first), deepcopy(second)
    result = compare_documents(first, second)
    assert [row["pdf_page_number"] for row in result] == [1, 2]
    assert all(row["agrees"] for row in result)
    assert first == before_first and second == before_second


def test_document_identity_page_count_and_inventory_are_strict():
    first = document([page()])
    second = deepcopy(first)
    second["pdf_sha256"] = "another-PDF"
    with pytest.raises(ValueError, match="same nonempty PDF hash"):
        compare_documents(first, second)
    second = deepcopy(first)
    second["total_pdf_pages"] = 2
    with pytest.raises(ValueError, match="same actual PDF page count"):
        compare_documents(first, second)
    first["total_pdf_pages"] = 2
    with pytest.raises(ValueError, match="every actual PDF page number"):
        compare_documents(first, second)


def test_invalid_page_block_reference_and_duplicate_page_numbers_are_rejected():
    bad = page()
    bad["blocks"][0]["pdf_page_number"] = 2
    with pytest.raises(ValueError, match="Block page number"):
        compare_pages(page(), bad)
    bad_doc = document([page()])
    bad_doc["pages"].append(deepcopy(bad_doc["pages"][0]))
    with pytest.raises(ValueError, match="Duplicate"):
        compare_documents(document([page()]), bad_doc)
