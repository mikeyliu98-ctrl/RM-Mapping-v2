"""Offline source-scope contracts; no API calls or saved production fixtures."""

from copy import deepcopy
from hashlib import sha256

import pytest

from pdf_content_benchmark.prompts import instructions, prompt_version
from pdf_content_benchmark.schemas import PageExtraction
from pdf_content_benchmark.visual_output_policy import (
    ALL_CONTENT, CHART_HEADERS, TEXT_AND_CHART_TABLES, LEGACY_VERSION,
    apply_visual_content_policy,
)
from .conftest import block, page


def chart_table(value="24.5", *, identifier="T1", units="kg", series="製品 A"):
    rows = [list(CHART_HEADERS), ["2025", series, value, units]]
    cells = [{"row": row, "column": column, "text": text, "row_span": 1, "column_span": 1,
              "is_header": row == 0, "bbox": None, "uncertainty_notes": []}
             for row, values in enumerate(rows) for column, text in enumerate(values)]
    return block("", block_id=identifier, block_type="table", extraction_method="vision",
                 source_image_ref="pdf/images/chart.png", visual_extraction_notes="Chart data: Generated structural headers; printed values transcribed verbatim.",
                 table={"row_count": 2, "column_count": 4, "cells": cells, "uncertainty_notes": []})


def apply(value, *, prepared=None):
    return apply_visual_content_policy(value, policy=TEXT_AND_CHART_TABLES, prepared=prepared, content_rules_version=1)


@pytest.mark.parametrize("enabled,expected", [
    (False, "b8eb153d9d3a8fb0a6044600567ddf4733dccda5b225bd99157ac73373645de1"),
    (True, "723ba7acce8e1b437479b1f8f5202e56771787cfd33ecf33cf8c86a17d1ba5fc"),
])
def test_frozen_legacy_prompt_is_byte_identical(enabled, expected):
    assert sha256(instructions(enabled, ALL_CONTENT).encode()).hexdigest() == expected
    assert instructions(enabled) == instructions(enabled, ALL_CONTENT)
    assert prompt_version(ALL_CONTENT) == "faithful-transcription-v3"


def test_new_prompt_scopes_pictures_and_printed_chart_values():
    value = instructions(False, TEXT_AND_CHART_TABLES, content_rules_version=1)
    assert prompt_version(TEXT_AND_CHART_TABLES, content_rules_version=1) == "faithful-transcription-v4"
    for phrase in ("picture/photo captions", "Category, Series, Value, Unit", "[unavailable]",
                   "Only explicitly printed exact source values", "Do not interpolate",
                   "OCR failure cannot prove no text exists", "not already present in table cells"):
        assert phrase in value
    assert "If an\nimage has no readable wording, retain it" not in value
    assert "Chart estimation is DISABLED" in value


def test_invalid_policy_fails_before_changing_any_data():
    value = page()
    original = deepcopy(value)
    with pytest.raises(ValueError, match="Unsupported visual"):
        apply_visual_content_policy(value, policy="invent-data")
    with pytest.raises(ValueError, match="Unsupported visual"):
        instructions(visual_content_policy="invent-data")
    assert value == original


def test_legacy_policy_keeps_empty_pictures_captions_and_charts():
    value = page(blocks=[block("", block_type="image", visual_extraction_notes="A photograph"),
                        block("Photo caption", order=1, block_id="C1", block_type="caption"),
                        block("Chart labels", order=2, block_id="G1", block_type="chart")])
    actual, ledger = apply_visual_content_policy(value, policy=ALL_CONTENT, content_rules_version=1)
    assert actual == value and actual is not value
    assert ledger["excluded_blocks"] == ledger["issues"] == []
    assert ledger["version"] == LEGACY_VERSION


def test_textless_picture_and_picture_caption_are_omitted_with_source_ledger():
    picture = block("", block_type="image", source_region_ids=["I1"],
                    source_image_ref="pdf/images/picture.png", visual_extraction_notes="Photograph of a machine")
    caption = block("The machine on its first day", order=1, block_id="C1", block_type="caption",
                    source_region_ids=["N1"], visual_extraction_notes="Picture caption: I1")
    prose = block("Original explanatory body prose.", order=2, block_id="P1")
    value = page(blocks=[picture, caption, prose])
    original = deepcopy(value)
    actual, ledger = apply(value)
    assert actual["blocks"] == [{**prose, "reading_order": 0}]
    assert actual["status"] == "complete"
    assert value == original
    assert [entry["original_block"] for entry in ledger["excluded_blocks"]] == [picture, caption]
    assert ledger["flags"] == [] and ledger["raw_preserved"]


def test_picture_text_keeps_every_repeated_occurrence_without_generated_description():
    first = block("Organic Honey", block_type="image", source_region_ids=["I1"],
                  source_image_ref="pdf/images/one.png", visual_extraction_notes="A red jar sits on the table")
    second = {**first, "block_id": "I2", "reading_order": 1, "source_region_ids": ["I2"]}
    actual, ledger = apply(page(blocks=[first, second]))
    assert [b["text"] for b in actual["blocks"]] == ["Organic Honey", "Organic Honey"]
    assert actual["blocks"][0]["source_region_ids"] == ["I1"]
    assert "red jar" not in actual["blocks"][0]["visual_extraction_notes"]
    assert ledger["replaced_visual_notes"][0]["original_notes"] == first["visual_extraction_notes"]


def test_unknown_text_presence_is_not_promoted_to_complete_when_empty_picture_excluded():
    visual = block("", block_type="image", uncertainty_notes=["OCR failed; possible label unreadable"],
                   source_image_ref="pdf/images/picture.png")
    actual, ledger = apply(page(blocks=[visual]))
    assert actual["blocks"] == [] and actual["status"] == "partial"
    assert "visual_text_presence_unresolved" in ledger["flags"]
    assert ledger["excluded_blocks"][0]["original_block"] == visual


def test_unreadable_picture_text_is_retained_as_partial():
    visual = block("牌 [unreadable]", block_type="image", source_image_ref="pdf/images/sign.png")
    actual, ledger = apply(page(blocks=[visual]))
    assert actual["blocks"][0]["text"] == visual["text"]
    assert actual["status"] == "partial" and "visual_text_unreadable" in ledger["flags"]


def test_unclassified_caption_remains_in_raw_ledger_and_needs_review():
    caption = block("Annual production", block_type="caption")
    actual, ledger = apply(page(blocks=[caption]))
    assert actual["blocks"] == [] and actual["status"] == "partial"
    assert ledger["excluded_blocks"][0]["original_block"] == caption
    assert "caption_classification_requires_review" in ledger["flags"]


def test_table_caption_chart_title_and_chart_labels_resolve_local_grounded_ids():
    table = chart_table(identifier="P00001-T1")
    table["reading_order"] = 1
    title = block("生産量", block_id="H1", block_type="heading", visual_extraction_notes="Chart title: T1")
    labels = block("Year\nWeight (kg)\n製品 A", order=2, block_id="L1", block_type="other",
                   visual_extraction_notes="Chart labels: P00001-T1")
    caption = block("Source: plant records", order=3, block_id="C1", block_type="caption",
                    visual_extraction_notes="Table caption: T1")
    actual, ledger = apply(page(blocks=[title, table, labels, caption]))
    assert actual["blocks"] == [title, table, labels, caption]
    assert actual["status"] == "complete" and ledger["flags"] == []


def test_caption_marker_cannot_keep_a_caption_without_matching_table():
    caption = block("Machine photograph", block_type="caption", visual_extraction_notes="Table caption: nonexistent")
    actual, ledger = apply(page(blocks=[caption]))
    assert actual["blocks"] == [] and actual["status"] == "partial"
    assert "caption_classification_requires_review" in ledger["flags"]


def test_source_classified_photo_caption_excluded_even_if_mislabelled_body():
    body = block("The photograph caption", source_region_ids=["N1"])
    actual, ledger = apply(page(blocks=[body]), prepared={"source_regions": [{"region_id": "N1", "role": "photo_caption"}]})
    assert actual["blocks"] == [] and actual["status"] == "complete"
    assert ledger["excluded_blocks"][0]["reason"] == "source_classified_picture_caption"


def test_mixed_caption_and_body_block_is_retained_unresolved_instead_of_losing_prose():
    body = block("Actual prose\nPhoto caption", source_region_ids=["N1", "N2"])
    actual, ledger = apply(page(blocks=[body]), prepared={"source_regions": [
        {"region_id": "N1", "role": "body"}, {"region_id": "N2", "role": "photo_caption"}]})
    assert actual["blocks"][0]["text"] == body["text"] and actual["status"] == "partial"
    assert "mixed_picture_caption_requires_review" in ledger["flags"]


def test_unconverted_chart_preserves_readable_text_as_an_unresolved_partial():
    visual = block("Year 2025\nSeries A", block_type="chart", source_image_ref="pdf/images/chart.png")
    actual, ledger = apply(page(blocks=[visual]))
    assert actual["blocks"][0]["text"] == visual["text"]
    assert actual["blocks"][0]["table"] is None
    assert actual["status"] == "partial" and "chart_table_conversion_unresolved" in ledger["flags"]


@pytest.mark.parametrize("missing", ["[unavailable]", "[unreadable]", ""])
def test_missing_chart_values_are_explicitly_partial_without_filling_data(missing):
    visual = chart_table(missing)
    actual, ledger = apply(page(blocks=[visual]))
    cell = actual["blocks"][0]["table"]["cells"][6]
    assert cell["text"] == missing
    assert actual["status"] == "partial" and "chart_value_unavailable" in ledger["flags"]
    if missing:
        assert cell["uncertainty_notes"]
    assert actual["blocks"][0]["estimated_chart_values"] == []
    PageExtraction.model_validate(actual)


def test_chart_values_source_language_units_and_printed_zero_are_unchanged():
    visual = chart_table("0", units="", series="")
    actual, ledger = apply(page(blocks=[visual]))
    assert actual["blocks"] == [visual] and actual["status"] == "complete"
    assert ledger["flags"] == []


@pytest.mark.parametrize("change,flag", [
    ("headers", "chart_table_headers_invalid"),
    ("source", "chart_source_reference_unavailable"),
    ("cells", "chart_table_cells_incomplete"),
    ("merged_value", "chart_value_position_unresolved"),
])
def test_chart_structure_or_provenance_failure_never_makes_up_a_table(change, flag):
    visual = chart_table()
    if change == "headers":
        visual["table"]["cells"][2]["text"] = "Estimated Value"
    elif change == "source":
        visual["source_image_ref"] = None
    elif change == "cells":
        visual["table"]["cells"].pop()
    else:
        visual["table"]["cells"][6]["column_span"] = 2
        visual["table"]["cells"].pop()
    original = deepcopy(visual)
    actual, ledger = apply(page(blocks=[visual]))
    assert actual["status"] == "partial" and flag in ledger["flags"]
    assert actual["blocks"][0]["table"]["row_count"] == original["table"]["row_count"]
    assert [c["text"] for c in actual["blocks"][0]["table"]["cells"]] == [c["text"] for c in original["table"]["cells"]]


def test_separately_labelled_estimates_cannot_replace_authoritative_chart_values():
    visual = chart_table("Estimate: 24 kg")
    visual["estimated_chart_values"] = ["Estimate: 24 kg"]
    actual, ledger = apply(page(blocks=[visual]))
    assert actual["status"] == "partial" and "chart_estimate_in_authoritative_cell" in ledger["flags"]
    assert actual["blocks"][0]["table"]["cells"][6]["text"] == "Estimate: 24 kg"
    assert actual["blocks"][0]["estimated_chart_values"] == ["Estimate: 24 kg"]


def test_source_printed_word_estimated_alone_does_not_prove_model_estimation():
    visual = chart_table("Estimated 24")
    actual, ledger = apply(page(blocks=[visual]))
    assert actual["status"] == "complete" and ledger["flags"] == []
