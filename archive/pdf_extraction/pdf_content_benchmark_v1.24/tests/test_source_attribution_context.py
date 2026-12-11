"""Source-only attribution grouping includes complete, measured printed lines."""
from copy import deepcopy
import json
from pathlib import Path

import pymupdf as fitz
import pytest

from pdf_content_benchmark.source_contract import derive_source_contract
from pdf_content_benchmark.storage import digest
from .test_reading_order_v2 import line, preparation


def fixture():
    image = line("I", "", 1, 100, x=330, width=180, size=200, kind="embedded_image")
    rows = [line(f"Q{i}", f"Readable quotation source sentence number {i}.", 0, 150+20*i, x=40, width=230, size=12) for i in range(3)]
    rows += [line("NAME", "Printed speaker name", 1, 316, x=390, width=120),
        line("ROLE", "President, Printed Institution", 1, 328, x=330, width=180),
        line("AFFILIATION", "Exact printed affiliation line.", 1, 340, x=280, width=230)]
    prep = preparation(rows+[image], content_rules_version=2, visual_content_policy="text_and_chart_tables")
    return prep, [{"x0": 0, "y0": 120, "x1": 600, "y1": 390}]


def roles(value):
    return {r["region_id"] for r in value["source_regions"] if r.get("role") == "quote_attribution"}


def test_protruding_portrait_and_right_aligned_name_role_affiliation_are_retained():
    source, boxes = fixture()
    before = deepcopy((source, boxes))
    result = derive_source_contract(source, boxes)
    assert roles(result) == {"NAME", "ROLE", "AFFILIATION"}
    assert result["source_contract"]["version"] == "source-visual-contract-v2"
    assert all(result["source_regions"][i]["text"] == r["text"] for i, r in enumerate(source["source_regions"]))
    assert (source, boxes) == before
    assert "human_reviewed" not in json.dumps(result)


@pytest.mark.parametrize("change", ["no_side_prose", "insufficient_overlap", "unreliable_native", "explicit_photo_caption"])
def test_attribution_requires_positive_source_context(change):
    source, boxes = fixture()
    if change == "no_side_prose":
        source["source_regions"] = [r for r in source["source_regions"] if not r["region_id"].startswith("Q")]
    elif change == "insufficient_overlap":
        boxes[0]["y0"] = 250
    elif change == "unreliable_native":
        source["native_reliable"] = False
    else:
        source["source_regions"] = [r for r in source["source_regions"] if r["region_id"] not in {"NAME", "AFFILIATION"}]
        source["source_regions"][-2]["text"] = "Photo: President pictured at a meeting"
        source["source_regions"][-2]["bbox"]["y0"] = 316
        source["source_regions"][-2]["bbox"]["y1"] = 326
    assert roles(derive_source_contract(source, boxes)) == set()


@pytest.mark.parametrize("change", ["different_font", "separate_block", "unaligned"])
def test_unrelated_text_near_attribution_is_not_swallowed(change):
    source, boxes = fixture()
    affiliate = next(r for r in source["source_regions"] if r["region_id"] == "AFFILIATION")
    if change == "different_font":
        affiliate["font_size"] = 14
    elif change == "separate_block":
        affiliate["bbox"]["y0"] = 360
        affiliate["bbox"]["y1"] = 370
    else:
        affiliate["bbox"]["x0"] = 350
        affiliate["bbox"]["x1"] = 490
    assert roles(derive_source_contract(source, boxes)) == {"NAME", "ROLE"}


def test_legacy_preparation_remains_exactly_unchanged():
    source, boxes = fixture()
    source["content_rules_version"] = 1
    assert derive_source_contract(source, boxes) == source


@pytest.mark.parametrize("number,expected", [(19, [43,44,45]), (21, [13,14,15]), (22, [54,55]),
    (23, [56,57]), (25, [58,59]), (28, [57,58]), (33, [12,13,14]), (36, [43,44])])
def test_saved_source_name_role_and_affiliation_groups_are_complete_and_read_only(number, expected):
    base = Path(__file__).resolve().parents[1] / "outputs/2026-10-20_10-19-04_gpt-6-luna"
    source_path = base / f"pdf/pages/{number:05d}.json"
    if not source_path.exists():
        pytest.skip("Local source PDF evidence is unavailable")
    before_hash = digest(source_path.read_bytes())
    source = json.loads(source_path.read_text())
    source["content_rules_version"] = 2
    before = deepcopy(source)
    with fitz.open(base / "source.pdf") as pdf:
        p = pdf[number-1]
        boxes = [dict(zip(("x0", "y0", "x1", "y1"), d["rect"])) for d in p.get_drawings()
                 if d.get("fill") is not None and .015 < fitz.Rect(d["rect"]).get_area()/p.rect.get_area() < .9]
    result = derive_source_contract(source, boxes)
    assert roles(result) == {f"N{value:05d}" for value in expected}
    assert source == before and digest(source_path.read_bytes()) == before_hash
