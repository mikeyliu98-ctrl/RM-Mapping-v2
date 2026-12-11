"""Source-derived row associations; no document-specific expected answers."""
from copy import deepcopy

import pytest

from pdf_content_benchmark.reading_order import audit_reading_order, split_cross_column_blocks
from .conftest import block, page


def source(identity, text, y, column=0, x=None):
    x = (40 if column == 0 else 330) if x is None else x
    return {"region_id": identity, "kind": "native_line", "text": text,
        "bbox": {"x0": x, "y0": y, "x1": x+180, "y1": y+10},
        "font_size": 10, "role": "body", "band": 0, "column": column}


def prepared(lines, version=4, **extra):
    # Retain explicit measured source columns rather than rerun the layout
    # detector in a unit test of the association proof.
    return {"pdf_page_number": 1, "content_rules_version": version,
        "visual_content_policy": "text_and_chart_tables", "native_reliable": True,
        "source_regions": lines, "source_images": [], "table_detection_candidates": [],
        "layout": {"version": "measured-fixture", "gutter_x": None}, **extra}


def toc_fixture(version=4):
    lines = [source("TITLE", "Measured contents", 100)]
    names = ["Alpha", "Bravo", "Charlie", "Delta", "Echo", "Foxtrot", "Golf", "Hotel", "India", "Juliet", "Kilo"]
    items, ids = [], []
    for i, name in enumerate(names):
        heading = source(f"H{i}", f"{name} source heading", 180+i*40)
        row = [heading]
        if i < 5:
            row.append(source(f"W{i}", f"{name} source continuation", 192+i*40))
        row.append(source(f"P{i}", str(20+i), 180+i*40, 1))
        lines.extend(row)
        items.append(" ".join(r["text"] for r in row))
        ids.extend(r["region_id"] for r in row)
    assert len(lines) == 28
    output = page(blocks=[block("Measured contents", block_id="TITLE", source_region_ids=["TITLE"]),
        block("\n".join(items), block_id="CONTENTS", order=1, block_type="list", list_items=items,
            source_region_ids=ids)])
    return prepared(lines, version), output


def toc_proof(result):
    return result["structured_source_checks"]["toc_row_associations"][0]


def test_all_28_measured_toc_lines_have_exact_associations_without_text_changes():
    prep, output = toc_fixture()
    before = deepcopy((prep, output))
    result = audit_reading_order(output, prep)
    assert result["flags"] == []
    assert result["matched_source_line_occurrences"] == 28
    assert toc_proof(result)["proved"] and len(toc_proof(result)["rows"]) == 11
    assert result["version"] == "source-line-reading-order-v4.2"
    assert (prep, output) == before
    copied, ledger = split_cross_column_blocks(output, prep)
    assert copied == output and not ledger["transformed"]
    assert not result["fidelity_certified"]


@pytest.mark.parametrize("mutation", ["swapped_numbers", "reordered_rows", "omitted_continuation", "duplicate_row", "contradictory_items", "title_after"])
def test_toc_requires_complete_heading_number_pairs_and_source_row_order(mutation):
    prep, output = toc_fixture()
    listing = output["blocks"][1]
    items = deepcopy(listing["list_items"])
    if mutation == "swapped_numbers":
        items[0] = items[0][:-2]+"21"
        items[1] = items[1][:-2]+"20"
    elif mutation == "reordered_rows":
        items[0], items[1] = items[1], items[0]
    elif mutation == "omitted_continuation":
        items[0] = items[0].replace("Alpha source continuation ", "")
    elif mutation == "duplicate_row":
        items.append(items[0])
    elif mutation == "contradictory_items":
        listing["list_items"][0] = "An unrelated invented item 20"
    else:
        output["blocks"][0]["reading_order"] = 2
    listing["text"] = "\n".join(items)
    if mutation != "contradictory_items":
        listing["list_items"] = items
    result = audit_reading_order(output, prep)
    assert result["requires_review"]
    # Omissions may prevent the numeric-row detector from activating at all;
    # they must still remain unresolved through exact native alignment.
    assert {"reading_order_structure_unresolved", "reading_order_alignment_incomplete"} & set(result["flags"])


@pytest.mark.parametrize("version", [1, 2, 3])
def test_legacy_numeric_endings_keep_the_original_conservative_result(version):
    prep, output = toc_fixture(version)
    result = audit_reading_order(output, prep)
    assert result["flags"] == ["reading_order_structure_unresolved"]
    assert result["version"] == "source-line-reading-order-v3"
    assert "structured_source_checks" not in result


def test_numeric_row_words_without_authoritative_list_structure_stay_unresolved():
    prep, output = toc_fixture()
    output["blocks"][1]["block_type"] = "paragraph"
    output["blocks"][1]["list_items"] = []
    result = audit_reading_order(output, prep)
    assert result["flags"] == ["reading_order_structure_unresolved"]
    assert toc_proof(result)["reason"] == "no_authoritative_list_structure"


def cell(row, column, text):
    return {"row": row, "column": column, "text": text, "row_span": 1, "column_span": 1,
        "is_header": row == 0, "bbox": None}


def chart_fixture(version=4):
    metrics = [{"category": "increase in body weight.", "value": "200 - 300%", "unit": "%"},
        {"category": "increase in egg numbers.", "value": "100 - 160%", "unit": "%"}]
    lines = [source("BEFORE", "Source paragraph preceding the graphic.", 100),
        source("M1", "200 - 300% increase in body weight.", 150),
        source("M2", "100 - 160% increase in egg numbers.", 180),
        source("AFTER", "Source paragraph following the graphic.", 250),
        source("LAST", "A further independent paragraph follows.", 290)]
    chart_box = {"x0": 20, "y0": 140, "x1": 260, "y1": 210}
    prep = prepared(lines, version,
        source_images=[{"ref": "source-chart.png", "bbox": chart_box, "kind": "visual_crop"}],
        visual_requirements=[{"requirement_id": "DATA", "kind": "infographic_metrics", "bbox": chart_box,
            "source_region_ids": ["M1", "M2"], "printed_metrics": metrics}])
    rows = [["Category", "Series", "Value", "Unit"]]+[[m["category"], "", m["value"], m["unit"]] for m in metrics]
    table = {"row_count": 3, "column_count": 4,
        "cells": [cell(r,c,text) for r,row in enumerate(rows) for c,text in enumerate(row)]}
    output = page(blocks=[block(lines[0]["text"], block_id="BEFORE", source_region_ids=["BEFORE"]),
        block("", block_id="DATA", order=1, block_type="table", table=table,
            source_region_ids=["M1", "M2"], source_image_ref="source-chart.png",
            visual_extraction_notes="Chart data: exact printed ranges; no estimates."),
        block(lines[3]["text"], block_id="AFTER", order=2, source_region_ids=["AFTER"]),
        block(lines[4]["text"], block_id="LAST", order=3, source_region_ids=["LAST"])])
    return prep, output


def metric_matches(result):
    return result["structured_source_checks"]["chart_metric_field_matches"]


def test_source_confirmed_exact_chart_rows_align_reordered_fields_without_rewriting():
    prep, output = chart_fixture()
    before = deepcopy((prep, output))
    result = audit_reading_order(output, prep)
    assert result["flags"] == []
    assert result["matched_source_line_occurrences"] == 5
    assert [(m["source_region_id"],m["output_table_row"]) for m in metric_matches(result)] == [("M1",1),("M2",2)]
    assert (prep, output) == before
    assert all(not m["fidelity_certified"] for m in metric_matches(result))


@pytest.mark.parametrize("mutation", ["swap_values", "swap_categories", "omit_category", "collapse_range", "move_value_to_other_cell", "merge_value_cell", "wrong_source_id", "missing_image", "image_outside", "source_requirement_outside", "fabricated_source_fields", "not_declared_chart"])
def test_chart_exemption_requires_exact_same_row_fields_and_measured_source_provenance(mutation):
    prep, output = chart_fixture()
    chart = output["blocks"][1]
    cells = chart["table"]["cells"]
    at = lambda r,c: next(x for x in cells if x["row"] == r and x["column"] == c)
    if mutation == "swap_values":
        at(1,2)["text"], at(2,2)["text"] = at(2,2)["text"], at(1,2)["text"]
    elif mutation == "swap_categories":
        at(1,0)["text"], at(2,0)["text"] = at(2,0)["text"], at(1,0)["text"]
    elif mutation == "omit_category":
        at(1,0)["text"] = ""
    elif mutation == "collapse_range":
        at(1,2)["text"] = "250%"
    elif mutation == "move_value_to_other_cell":
        at(1,1)["text"], at(1,2)["text"] = at(1,2)["text"], ""
    elif mutation == "merge_value_cell":
        at(1,2)["column_span"] = 2
    elif mutation == "wrong_source_id":
        chart["source_region_ids"] = []
    elif mutation == "missing_image":
        chart["source_image_ref"] = None
    elif mutation == "image_outside":
        prep["source_images"][0]["bbox"] = {"x0": 400, "y0": 400, "x1": 500, "y1": 500}
    elif mutation == "source_requirement_outside":
        prep["visual_requirements"][0]["bbox"] = {"x0": 400, "y0": 400, "x1": 500, "y1": 500}
    elif mutation == "fabricated_source_fields":
        prep["visual_requirements"][0]["printed_metrics"][0]["category"] = "an invented category."
        at(1,0)["text"] = "an invented category."
    else:
        chart["visual_extraction_notes"] = "An ordinary table."
    result = audit_reading_order(output, prep)
    assert "reading_order_alignment_incomplete" in result["flags"]
    assert any(r["region_id"] == "M1" for r in result["unresolved_source_lines"])


@pytest.mark.parametrize("mutation", ["prose_reordered", "prose_omitted", "table_moved", "chart_rows_reordered"])
def test_chart_field_conversion_never_exempts_main_prose_or_measured_row_order(mutation):
    prep, output = chart_fixture()
    if mutation == "prose_reordered":
        output["blocks"][2]["reading_order"],output["blocks"][3]["reading_order"] = 3,2
    elif mutation == "prose_omitted":
        output["blocks"].pop()
    elif mutation == "table_moved":
        output["blocks"][1]["reading_order"] = 4
    else:
        for c in output["blocks"][1]["table"]["cells"]:
            if c["row"]:
                c["row"] = 3-c["row"]
    result = audit_reading_order(output, prep)
    assert result["requires_review"]
    assert len(metric_matches(result)) == 2
    assert ("reading_order_alignment_incomplete" if mutation == "prose_omitted" else "column_order_disagreement") in result["flags"]


@pytest.mark.parametrize("version", [1, 2, 3])
def test_chart_field_conversion_does_not_change_legacy_alignment(version):
    prep, output = chart_fixture(version)
    result = audit_reading_order(output, prep)
    assert result["flags"] == ["reading_order_alignment_incomplete"]
    assert result["matched_source_line_occurrences"] == 3


def test_same_physical_chart_row_cannot_cover_two_separate_source_occurrences():
    prep, output = chart_fixture()
    extra = deepcopy(prep["source_regions"][1])
    extra["region_id"] = "M1_COPY"
    extra["bbox"]["y0"],extra["bbox"]["y1"] = 165,175
    prep["source_regions"].append(extra)
    prep["visual_requirements"][0]["source_region_ids"].append("M1_COPY")
    output["blocks"][1]["source_region_ids"].append("M1_COPY")
    result = audit_reading_order(output, prep)
    assert "reading_order_alignment_incomplete" in result["flags"]
    assert {r["region_id"] for r in result["unresolved_source_lines"]} == {"M1","M1_COPY"}
