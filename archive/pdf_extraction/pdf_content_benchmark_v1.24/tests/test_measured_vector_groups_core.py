"""Core measured source grouping: transitive geometry never grants exclusions."""
from copy import deepcopy
from dataclasses import replace
import base64
import itertools
import json
from pathlib import Path
import shutil

import pymupdf as fitz
import pytest

from pdf_content_benchmark.storage import digest
from pdf_content_benchmark.measured_vector_groups import connected_components, plan_vector_groups
from pdf_content_benchmark.config import PreparationConfiguration
from pdf_content_benchmark.pdf_processing import augment_picture_scope, build_input, transmitted_image_views
from pdf_content_benchmark.preparation import PICTURE_SCOPE_INVENTORY_VERSION, picture_scope_inventory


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


@pytest.mark.parametrize("variant",["missing_index","wrong_index","wrong_source_box","padded_source_box","unknown_probe"])
def test_inventory_cannot_own_unverified_compact_or_unknown_probe_by_containment(variant):
    document,page,prepared = fixture()
    bounds = {"x0":20.,"y0":10.,"x1":24.,"y1":20.}
    region = {"region_id":"VR1","kind":"compact_vector_mark","source_drawing_index":0,
        "source_bbox":bounds,"bbox":{"x0":14.,"y0":4.,"x1":30.,"y1":26.}}
    prepared["visual_coverage"]["regions"] = [region]
    prepared["source_regions"] = [{"region_id":"VR1","kind":"visual_probe","bbox":region["bbox"]}]
    if variant == "missing_index":
        region.pop("source_drawing_index")
    elif variant == "wrong_index":
        region["source_drawing_index"] = 1
    elif variant == "wrong_source_box":
        region["source_bbox"] = {**bounds,"x1":23.}
    elif variant == "padded_source_box":
        region["source_bbox"] = region["bbox"]
    else:
        prepared["visual_coverage"]["regions"] = []
        prepared["source_regions"][0]["bbox"] = bounds
    try:
        candidates = picture_scope_inventory(page,prepared,PreparationConfiguration(content_rules_version=4))
        assert len(candidates) == 1
        assert "VR1" not in candidates[0]["owned_region_ids"]
    finally:
        document.close()


def test_fresh_all44_inventory_keeps_595_original_images_and_transmits_new_measured_crops(tmp_path):
    source = BASE/"outputs/2026-10-20_12-29-21_Yelemat_Tirufat_rules-v3_source"
    if not (source/"preparation.finished.json").exists():
        pytest.skip("Saved immutable source-only preparation unavailable")
    receipt = json.loads((source/"preparation.finished.json").read_text())
    config = replace(PreparationConfiguration.from_snapshot(receipt["configuration"]),content_rules_version=4)
    original_pages, file_hashes, image_hashes = {}, {}, {}
    for n in range(1,45):
        page_path = source/f"pdf/pages/{n:05}.json"
        data = page_path.read_bytes()
        original_pages[n] = json.loads(data)
        file_hashes[page_path] = digest(data)
        for image in original_pages[n]["source_images"]:
            image_hashes[image["ref"]] = image["sha256"]
    assert len(image_hashes) == 595
    for ref,expected in image_hashes.items():
        assert digest((source/ref).read_bytes()) == expected
        target = tmp_path/ref
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(source/ref,target)
    pdf_hash = digest((source/"source.pdf").read_bytes())
    groups, newly_covered, transmitted_crops = {}, set(), 0
    # Previous inventory1 is used only to identify pre-existing unowned source
    # probe IDs; no model response/classification enters the new preparation.
    with fitz.open(source/"source.pdf") as document:
        for number in range(1,45):
            original = original_pages[number]
            value = deepcopy(original)
            value.pop("prepared_page_sha256")
            value["content_rules_version"] = 4
            augment_picture_scope(document[number-1],value,tmp_path,config)
            assert value["picture_scope_preparation"]["version"] == PICTURE_SCOPE_INVENTORY_VERSION
            assert value["picture_scope_preparation"]["status"] == "ready"
            graphics = [c for c in value["picture_scope_candidates"] if c["candidate_kind"] == "vector_graphic"]
            if graphics:
                groups[number] = len(graphics)
            owned = {rid for c in graphics for rid in c["owned_region_ids"]}
            prior = json.loads((SAVED/f"pdf/pages/{number:05}.json").read_text())
            prior_owned = {rid for c in prior["picture_scope_candidates"] for rid in c["owned_region_ids"]}
            prior_unowned = {r["region_id"] for r in prior["visual_coverage"]["regions"]
                if r["kind"] == "compact_vector_mark" and r["region_id"] not in prior_owned}
            newly_covered.update((number,rid) for rid in owned & prior_unowned)
            assert not any(rid.startswith("N") for rid in owned)
            for key in ("native_text","ocr_text","visual_coverage"):
                assert value[key] == original[key]
            if number == 40:
                table=value["table_hints"][0]
                assert table["source_grid_evidence_sha256"]
                assert (table["row_count"],table["column_count"])==((18 if number==40 else 8),4)
                assert not value["painted_table_geometry"]["text_complete_certified"]
            else:
                assert value["table_hints"]==original["table_hints"]
            value["prepared_page_sha256"] = digest(value)
            items,_ = build_input(value,tmp_path,config)
            metadata = json.loads(items[0]["content"][0]["text"])
            selected = transmitted_image_views(value,config)
            assert metadata["transmitted_images"] == selected and len(selected) <= 21
            images = [part for part in items[0]["content"] if part["type"] == "input_image"]
            assert len(images) == len(selected)
            payload_hashes = {digest(base64.b64decode(part["image_url"].split(",",1)[1])) for part in images}
            for candidate in graphics:
                assert candidate["source_image_ref"] in metadata["picture_scope_input"]["transmitted_picture_refs"]
                assert candidate["source_image_sha256"] in payload_hashes
                assert candidate["measured_vector_group"]["member_geometry_sha256"] == digest(candidate["measured_vector_group"]["source_paths"])
                assert candidate["measured_vector_group"]["semantic_classification_inferred"] is False
                assert candidate["measured_vector_group"]["text_absence_certified"] is False
                transmitted_crops += 1
    assert groups == {1:3,3:4,5:1,6:1}
    assert len(newly_covered) == 111 and transmitted_crops == 9
    assert digest((source/"source.pdf").read_bytes()) == pdf_hash
    assert all(digest(path.read_bytes()) == expected for path,expected in file_hashes.items())
    assert all(digest((source/ref).read_bytes()) == expected and digest((tmp_path/ref).read_bytes()) == expected
        for ref,expected in image_hashes.items())


def test_saved_inventory1_keeps_exact_image_selection_metadata_and_payload():
    run_path = SAVED/"run.json"
    if not run_path.exists():
        pytest.skip("Saved immutable inventory1 payload unavailable")
    run = json.loads(run_path.read_text())
    config = PreparationConfiguration.from_snapshot(run["preparation_configuration"])
    for number in (1,3,5,6,40):
        entry = next(row for row in run["input_manifest"] if row["pdf_page_number"] == number)
        frozen = json.loads((SAVED/entry["input_file"]).read_text())
        prepared = json.loads((SAVED/f"pdf/pages/{number:05}.json").read_text())
        before = deepcopy(prepared)
        items,_ = build_input(prepared,SAVED,config)
        assert items == frozen["input"]
        assert prepared == before
