"""Source-only prototype: transitive path geometry never grants exclusions."""
from copy import deepcopy
import itertools
import json
from pathlib import Path

import pymupdf as fitz
import pytest

from pdf_content_benchmark.storage import digest
from pdf_content_benchmark.validation.measured_vector_groups import connected_components, plan_vector_groups


def member(index, x0, y0, x1, y1):
    return {"drawing_index":index,"visible_bbox":dict(zip(("x0","y0","x1","y1"),(x0,y0,x1,y1)))}


def test_bridge_component_merges_prior_groups_independently_of_order():
    # The later middle path bridges the first two separated y-sorted groups.
    values = [member(4,20,10.0,24,20),member(9,37,10.01,41,20),member(13,29,10.10,32,20)]
    before = deepcopy(values)
    for ordering in itertools.permutations(values):
        groups = connected_components(list(ordering))
        assert [[m["drawing_index"] for m in c] for c in groups] == [[4,9,13]]
    assert values == before


def fixture(*, broad=False, count=3, footer=False):
    document = fitz.open()
    page = document.new_page(width=300,height=300)
    if broad:
        page.draw_rect(fitz.Rect(0,0,300,300),color=None,fill=(.9,.9,.9))
    y = 260 if footer else 10
    for i in range(count):
        x = 20+i*10
        page.draw_polyline([fitz.Point(x,y),fitz.Point(x+4,y+2),fitz.Point(x+4,y+10),fitz.Point(x,y+8)],
            closePath=True,color=None,fill=(.3,.3,.3))
    prepared = {"pdf_page_number":1,"width_points":300,"height_points":300,"source_regions":[],
        "table_detection_candidates":[],"visual_requirements":[],"visual_coverage":{"regions":[]}}
    return document, page, prepared


def test_whole_measured_paths_and_simple_fragments_form_one_candidate_without_semantics():
    document,page,prepared = fixture(broad=True)
    before = deepcopy(prepared)
    try:
        result = plan_vector_groups(page,prepared)
        assert len(result["groups"]) == 1
        group = result["groups"][0]
        assert [m["drawing_index"] for m in group["members"]] == [1,2,3]
        assert group["bbox"] == {"x0":20.,"y0":10.,"x1":44.,"y1":20.}
        assert group["owned_region_ids"] == [] and group["classification"] is None
        assert not group["exclusion_allowed"] and group["requires_fresh_source_crop_and_assessment"]
        assert not result["text_absence_certified"] and not result["output_text_changed"]
        assert not result["human_reviewed"] and not result["fidelity_certified"]
        assert prepared == before
    finally:
        document.close()


@pytest.mark.parametrize("kind",["native_line","native_table","table_candidate","chart_bbox","chart_region_ids","document_scan"])
def test_native_table_and_chart_geometry_prevents_grouping(kind):
    document,page,prepared = fixture()
    bounds = {"x0":19,"y0":9,"x1":45,"y1":21}
    if kind in {"native_line","native_table"}:
        prepared["source_regions"] = [{"region_id":"N1","kind":kind,"bbox":bounds,"text":"Source document text"}]
    elif kind == "table_candidate":
        prepared["table_detection_candidates"] = [{"table_id":"T1","bbox":bounds,"structure_supplied":False}]
    elif kind == "chart_bbox":
        prepared["visual_requirements"] = [{"requirement_id":"CH1","bbox":bounds,"kind":"schematic_metrics"}]
    elif kind == "document_scan":
        prepared["picture_scope_candidates"] = [{"picture_region_id":"I1","candidate_kind":"document_scan","bbox":bounds}]
    else:
        prepared["source_regions"] = [{"region_id":"FIG1","kind":"source_figure","bbox":bounds}]
        prepared["visual_requirements"] = [{"requirement_id":"CH1","source_region_ids":["FIG1"]}]
    try:
        result = plan_vector_groups(page,prepared)
        assert not result["groups"]
        assert any(r["reason"] == "protected_source_intersection" for r in result["rejections"])
    finally:
        document.close()


def test_component_cannot_bridge_over_native_word_even_when_members_do_not_overlap_it():
    document,page,prepared = fixture()
    prepared["source_regions"] = [{"region_id":"N1","kind":"native_line","text":"must survive",
        "bbox":{"x0":25,"y0":12,"x1":29,"y1":16}}]
    try:
        result = plan_vector_groups(page,prepared)
        assert not result["groups"]
        assert any(r["reason"] == "component_union_crosses_protected_source" for r in result["rejections"])
    finally:
        document.close()


def test_native_prose_panel_also_protects_quote_marks_outside_individual_line_boxes():
    document,page,prepared = fixture(footer=True)
    page.draw_rect(fitz.Rect(5,210,295,290),color=None,fill=(.8,.4,.2))
    prepared["source_regions"] = [{"region_id":f"N{i}","kind":"native_line","text":"four source words here",
        "bbox":{"x0":65,"y0":215+i*12,"x1":260,"y1":225+i*12}} for i in range(3)]
    try:
        result = plan_vector_groups(page,prepared)
        assert not result["groups"]
        assert any(r["reason"] == "source_native_prose_panel" for r in result["protected_geometry"])
    finally:
        document.close()


def test_oversize_connected_component_is_rejected_whole_without_truncation():
    document,page,prepared = fixture(count=12,footer=True)
    try:
        result = plan_vector_groups(page,prepared)
        assert not result["groups"]
        rejected = [r for r in result["rejections"] if r["reason"] == "whole_component_cap_no_truncation"]
        assert len(rejected) == 1 and len(rejected[0]["drawing_indices"]) == 12
    finally:
        document.close()


@pytest.mark.parametrize("kind",["isolated","rotation","wrong_page"])
def test_unknown_isolated_marks_and_unsupported_page_identity_do_not_become_groups(kind):
    document,page,prepared = fixture(count=1 if kind == "isolated" else 3)
    if kind == "rotation":
        page.set_rotation(90)
    if kind == "wrong_page":
        prepared["pdf_page_number"] = 2
    try:
        if kind == "isolated":
            assert not plan_vector_groups(page,prepared)["groups"]
        else:
            with pytest.raises(ValueError,match="identity/rotation"):
                plan_vector_groups(page,prepared)
    finally:
        document.close()


BASE = Path(__file__).resolve().parents[1]
SAVED = BASE/"outputs/2026-10-20_full_gpt-6-luna_rules-v4_1"


@pytest.mark.parametrize("number,groups",[(1,3),(3,4),(5,1),(6,1)])
def test_actual_margin_groups_cover_whole_unowned_paths_with_stable_hashes(number,groups):
    path = SAVED/f"pdf/pages/{number:05}.json"
    if not path.exists():
        pytest.skip("Saved immutable source evidence unavailable")
    data = path.read_bytes()
    prepared = json.loads(data)
    source = SAVED/"source.pdf"
    pdf_hash = digest(source.read_bytes())
    with fitz.open(source) as document:
        result = plan_vector_groups(document[number-1],prepared,source_pdf_sha256=pdf_hash)
        again = plan_vector_groups(document[number-1],prepared,source_pdf_sha256=pdf_hash)
    assert result == again and len(result["groups"]) == groups
    current_owned = {rid for c in prepared["picture_scope_candidates"] for rid in c["owned_region_ids"]}
    unowned = {r["region_id"] for r in prepared["visual_coverage"]["regions"] if r["kind"] == "compact_vector_mark" and r["region_id"] not in current_owned}
    proposed_ids = {rid for c in result["groups"] for rid in c["compact_region_ids"]}
    assert unowned <= proposed_ids
    if number == 1:
        tpgs = next(c for c in result["groups"] if 49 in {m["drawing_index"] for m in c["members"]})
        assert tpgs["bbox"]["x1"] == pytest.approx(367.08599853515625)
        assert {47,48,49,50} <= {m["drawing_index"] for m in tpgs["members"]}
    assert path.read_bytes() == data and digest(source.read_bytes()) == pdf_hash


@pytest.mark.parametrize("number",[17,30,32,40,41])
def test_actual_quote_data_diagrams_and_outlined_table_numerals_are_not_margin_exclusions(number):
    path = SAVED/f"pdf/pages/{number:05}.json"
    if not path.exists():
        pytest.skip("Saved immutable source evidence unavailable")
    prepared = json.loads(path.read_text())
    with fitz.open(SAVED/"source.pdf") as document:
        result = plan_vector_groups(document[number-1],prepared)
    assert not result["groups"]
    assert not result["exclusion_allowed"] and not result["text_absence_certified"]
