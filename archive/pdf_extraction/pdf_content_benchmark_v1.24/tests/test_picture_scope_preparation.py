"""Rules4 source-only picture inventory, protected content and fair inputs."""
from copy import deepcopy
from dataclasses import replace
from io import BytesIO
import json
from pathlib import Path
import shutil

from PIL import Image
import pymupdf as fitz
import pytest

from pdf_content_benchmark.config import PreparationConfiguration
from pdf_content_benchmark.pdf_processing import augment_picture_scope, build_input, prepare_pdf, transmitted_image_views
from pdf_content_benchmark.preparation import picture_scope_input_views, picture_scope_inventory
from pdf_content_benchmark.storage import digest


def box(x0, y0, x1, y1):
    return dict(zip(("x0", "y0", "x1", "y1"), (x0, y0, x1, y1)))


def native(identity, text, bounds):
    return {"region_id": identity, "kind": "native_line", "text": text, "bbox": bounds, "role": "body"}


def compact(identity, bounds):
    return {"region_id": identity, "kind": "compact_vector_mark", "source_bbox": bounds,
        "bbox": {"x0": bounds["x0"]-6, "y0": bounds["y0"]-6, "x1": bounds["x1"]+6, "y1": bounds["y1"]+6}}


def prepared(regions=(), visual=(), **extra):
    value = {"pdf_page_number": 1, "native_reliable": True,
        "native_text": "A complete source paragraph remains document content.",
        "source_regions": list(regions), "source_images": [], "table_detection_candidates": [],
        "visual_coverage": {"regions": list(visual)}, **extra}
    return value


def config(**changes):
    return PreparationConfiguration(content_rules_version=4, ocr=False, visual_ocr=False, **changes)


def test_measured_raster_candidate_does_not_own_native_overlay_or_table_or_chart_labels():
    with fitz.open() as pdf:
        page = pdf.new_page(width=600, height=800)
        regions = [{"region_id": "I0001", "kind": "embedded_image", "bbox": box(20, 20, 580, 700)},
            native("N1", "Original body wording.", box(40, 90, 300, 110)),
            {"region_id": "T1", "kind": "native_table", "bbox": box(30, 200, 570, 300)},
            {"region_id": "VL1", "kind": "visual_ocr_location", "bbox": box(50, 400, 90, 420)}]
        visual = [compact("VRnative", box(70, 95, 80, 108)), compact("VRtable", box(60, 210, 70, 230)),
            compact("VRchart", box(60, 510, 70, 530)), compact("VRphoto", box(50, 400, 90, 420))]
        value = prepared(regions, visual, table_detection_candidates=[{"table_id": "T1", "bbox": box(30, 200, 570, 300), "structure_supplied": False}],
            visual_requirements=[{"requirement_id": "REQ1", "kind": "schematic_metrics", "bbox": box(30, 500, 570, 600)}])
        before = deepcopy(value)
        inventory = picture_scope_inventory(page, value, config())
    assert inventory[0]["picture_region_id"] == "I0001"
    assert inventory[0]["owned_region_ids"] == ["I0001", "VL1", "VRphoto"]
    assert inventory[0]["protected_region_ids"] == ["N1", "T1"]
    assert {"native_text", "detected_table", "required_chart_or_diagram"} <= set(inventory[0]["protection_reasons"])
    assert value == before


def test_overlapping_images_give_visual_occurrence_to_one_smallest_measured_owner():
    with fitz.open() as pdf:
        page = pdf.new_page(width=600, height=800)
        value = prepared([{"region_id": "I1", "kind": "embedded_image", "bbox": box(20,20,580,700)},
            {"region_id": "I2", "kind": "embedded_image", "bbox": box(100,100,200,200)}],
            [compact("VR1", box(120,120,140,150))])
        inventory = picture_scope_inventory(page, value, config())
    assert "VR1" not in inventory[0]["owned_region_ids"]
    assert "VR1" in inventory[1]["owned_region_ids"]


def test_weak_native_whole_page_scan_cannot_be_filtered_by_picture_sentence_threshold():
    with fitz.open() as pdf:
        page = pdf.new_page(width=600, height=800)
        value = prepared([{"region_id": "I1", "kind": "embedded_image", "bbox": box(0,0,600,800)}],
            [compact("VR1", box(30,30,45,60))], native_text="", ocr_status="failed_image_fallback")
        candidate = picture_scope_inventory(page, value, config())[0]
    assert candidate["candidate_kind"] == "document_scan" and candidate["owned_region_ids"] == []
    assert candidate["protected_region_ids"] == ["I1"]


def test_footer_geometry_groups_graphics_but_leaves_isolated_numerals_and_body_marks_unassigned():
    with fitz.open() as pdf:
        page = pdf.new_page(width=600, height=800)
        seeds = [compact("logo1", box(200,740,220,765)), compact("logo2", box(208,745,225,760)),
            compact("logo3", box(224,748,235,763)), compact("page_number", box(560,760,568,773)),
            compact("body_quote", box(80,300,95,320))]
        for seed in seeds:
            bounds = fitz.Rect(tuple(seed["source_bbox"].values()))
            seed["source_drawing_index"] = len(page.get_drawings())
            page.draw_polyline([bounds.tl, fitz.Point(bounds.x1,bounds.y0+1),bounds.br,bounds.bl],
                closePath=True,fill=(.3,.3,.3),color=None)
        inventory = picture_scope_inventory(page, prepared(visual=seeds), config())
    assert len(inventory) == 1 and inventory[0]["candidate_kind"] == "vector_graphic"
    assert inventory[0]["owned_region_ids"] == ["logo1", "logo2", "logo3"]
    assert inventory[0]["bbox"] == box(200,740,235,765)


def test_measured_native_quote_panel_protects_quote_paths_outside_individual_line_boxes():
    with fitz.open() as pdf:
        page = pdf.new_page(width=600, height=800)
        page.draw_rect(fitz.Rect(100,600,400,760), fill=(.7,.2,.1))
        lines = [native(f"N{i}", "A source quote continues with original words.", box(120,620+i*18,380,632+i*18)) for i in range(5)]
        value = prepared(lines, [compact(f"quote{i}", box(105+i*5,735,115+i*5,755)) for i in range(3)])
        assert picture_scope_inventory(page, value, config()) == []


def test_broad_footer_color_bar_does_not_turn_unrelated_logo_paths_into_body_prose():
    with fitz.open() as pdf:
        page = pdf.new_page(width=600, height=800)
        page.draw_rect(fitz.Rect(0,720,600,800), fill=(.9,.8,.7))
        value = prepared([native("Nbrand1", "Bahir Dar", box(40,745,84,755)),
            native("Nbrand2", "University", box(40,755,86,765))],
            [compact("L1", box(300,740,320,765)), compact("L2", box(310,745,325,760)), compact("L3", box(324,748,335,763))])
        for seed in value["visual_coverage"]["regions"]:
            bounds = fitz.Rect(tuple(seed["source_bbox"].values()))
            seed["source_drawing_index"] = len(page.get_drawings())
            page.draw_polyline([bounds.tl,fitz.Point(bounds.x1,bounds.y0+1),bounds.br,bounds.bl],
                closePath=True,fill=(.3,.3,.3),color=None)
        inventory = picture_scope_inventory(page, value, config())
    assert len(inventory) == 1 and not {"Nbrand1", "Nbrand2"} & set(inventory[0]["owned_region_ids"])


@pytest.mark.parametrize("variant,owned", [("boundary",True), ("native_background",True),
    ("native_overlay",True), ("table",False), ("chart",False), ("compact",False),
    ("native_ocr_location",False), ("missing_parent",False), ("scan_parent",False)])
def test_only_explicit_picture_ocr_tiles_can_cross_native_overlays_while_native_locations_stay_protected(variant, owned):
    with fitz.open() as pdf:
        page = pdf.new_page(width=600, height=800)
        page.draw_rect(fitz.Rect(20,600,580,760), fill=(.7,.2,.1))
        lines = [native(f"N{i}", "Source document paragraph with complete original wording.", box(40,620+i*18,540,632+i*18)) for i in range(4)]
        value = prepared([{"region_id":"I1","kind":"embedded_image","bbox":box(0,0,600,612)},
            {"region_id":"I2","kind":"embedded_image","bbox":box(20,600,580,760)}]+lines,
            [{"region_id":"VRtile","kind":"embedded_image_tile","source_region_id":"I1","bbox":box(0,400,600,601)}])
        region = value["visual_coverage"]["regions"][0]
        if variant == "native_background": region["bbox"]["y1"] = 610
        elif variant == "native_overlay": value["source_regions"].append(native("Nactual", "Original word", box(40,590,90,600)))
        elif variant == "table": value["table_detection_candidates"] = [{"table_id":"T1","bbox":box(20,590,40,605),"structure_supplied":False}]
        elif variant == "chart": value["visual_requirements"] = [{"requirement_id":"R1","kind":"schematic_metrics","bbox":box(20,590,40,605)}]
        elif variant == "compact": region.update(kind="compact_vector_mark", source_bbox=box(40,550,60,601))
        elif variant == "native_ocr_location":
            region["kind"] = "visual_ocr_location"
            value["source_regions"].append(native("Nactual", "Original word", box(40,590,90,600)))
        elif variant == "missing_parent": region.pop("source_region_id")
        elif variant == "scan_parent": region.update(source_region_id="I2", bbox=box(30,600,560,610))
        inventory = picture_scope_inventory(page, value, config())
    picture = next(candidate for candidate in inventory if candidate["picture_region_id"] == "I1")
    assert ("VRtile" in picture["owned_region_ids"]) is owned
    assert not any(identity.startswith("N") for candidate in inventory for identity in candidate["owned_region_ids"])
    if owned:
        evidence = picture["owned_parent_tile_evidence"][0]
        assert evidence["explicit_parent_picture_region_id"] == "I1"
        assert evidence["native_content_removed"] is evidence["ocr_absence_certified"] is False
        assert evidence["exclusion_requires_negative_picture_assessment"] is True
        assert evidence["chart_or_table_intersections"] == 0
        if variant == "native_overlay": assert evidence["native_overlay_region_ids"] == ["Nactual"]


def test_whole_candidate_views_precede_portrait_tiles_and_cap_at_21():
    candidates = [{"picture_region_id": f"I{i}", "bbox": box(i*20,0,i*20+20,100), "source_image_ref": f"whole-{i}"} for i in range(3)]
    images = [{"ref": "page", "kind": "page", "bbox": box(0,0,600,800)}]
    images += [{"ref": f"portrait-{i}", "kind": "detail_crop", "bbox": box(1,1,19,99)} for i in range(30)]
    images += [{"ref": c["source_image_ref"], "kind": "embedded_image_crop", "bbox": c["bbox"]} for c in candidates]
    images += [{"ref": "other-picture-detail", "kind": "detail_crop", "bbox": box(41,1,59,99)}]
    value = {"source_images": images, "picture_scope_candidates": candidates, "image_fallback_available": True}
    before = deepcopy(value)
    selected, diagnostics = picture_scope_input_views(value, config())
    assert len(selected) == 21 and [image["ref"] for image in selected[:4]] == ["page", "whole-0", "whole-1", "whole-2"]
    assert [image["ref"] for image in selected].index("other-picture-detail") < 7
    assert diagnostics["candidate_views_not_transmitted"] == [] and diagnostics["omitted_source_image_refs"]
    assert transmitted_image_views(value, config()) == selected and value == before


def test_more_than_image_cap_candidates_are_explicitly_reported_untransmitted():
    candidates = [{"picture_region_id": f"I{i}", "bbox": box(0,0,20,20), "source_image_ref": f"whole-{i}"} for i in range(24)]
    images = [{"ref": "page", "kind": "page", "bbox": box(0,0,600,800)}]
    images += [{"ref": c["source_image_ref"], "kind": "embedded_image_crop", "bbox": c["bbox"]} for c in candidates]
    selected, diagnostics = picture_scope_input_views({"source_images": images, "picture_scope_candidates": candidates}, config())
    assert len(selected) == 21 and diagnostics["candidate_views_not_transmitted"] == ["I20", "I21", "I22", "I23"]


@pytest.mark.parametrize("mode", ["native_ocr", "original_pdf"])
def test_modes_without_explicit_images_do_not_claim_picture_crop_transmission(mode):
    value = {"source_images": [{"ref": "image", "kind": "embedded_image_crop", "bbox": box(0,0,10,10)}], "image_fallback_available": True}
    assert transmitted_image_views(value, config(input_mode=mode)) == []


def image_pdf():
    stream = BytesIO();Image.new("RGB", (100,100), (10,180,220)).save(stream, format="PNG")
    with fitz.open() as document:
        page = document.new_page(width=400, height=500)
        page.insert_image(fitz.Rect(40,100,360,400), stream=stream.getvalue())
        page.insert_text((45,60), "Original native paragraph remains protected and faithfully readable.")
        # The black overlay must remain visible in the composite crop.
        page.draw_rect(fitz.Rect(80,130,180,230), fill=(0,0,0), color=None)
        return document.tobytes()


def test_fresh_rules4_preparation_freezes_inventory_and_sends_actual_visible_composite(tmp_path):
    source = tmp_path/"source.pdf";source.write_bytes(image_pdf())
    pages, diagnostics = prepare_pdf(source, tmp_path, config(send_detail_crops=False))
    value = pages[0]
    candidate = value["picture_scope_candidates"][0]
    assert candidate["source_image_sha256"] == digest((tmp_path/candidate["source_image_ref"]).read_bytes())
    assert candidate["candidate_sha256"] == digest({k:v for k,v in candidate.items() if k != "candidate_sha256"})
    assert value["picture_scope_preparation"]["inventory_sha256"] == digest(value["picture_scope_candidates"])
    image = Image.open(tmp_path/candidate["source_image_ref"])
    assert max(image.getpixel((int(image.width*.25), int(image.height*.25)))) < 10
    items, kinds = build_input(value, tmp_path, config(send_detail_crops=False))
    metadata = json.loads(items[0]["content"][0]["text"])
    assert metadata["picture_scope_candidates"] == value["picture_scope_candidates"]
    assert metadata["picture_scope_input"]["transmitted_picture_refs"] == [candidate["source_image_ref"]]
    assert metadata["transmitted_images"] == transmitted_image_views(value, config(send_detail_crops=False))
    assert sum(part["type"] == "input_image" for part in items[0]["content"]) == len(metadata["transmitted_images"])
    assert len(kinds) == 4 and all(type(v) is bool for v in kinds.values())
    assert diagnostics["configuration"]["content_rules_version"] == 4


@pytest.mark.parametrize("change", ["old_profile", "missing_receipt", "inventory_hash", "candidate_hash", "status", "pixels"])
def test_rules4_input_refuses_old_or_changed_preparation_instead_of_silently_relabeling(tmp_path, change):
    source = tmp_path/"source.pdf";source.write_bytes(image_pdf())
    pages, _ = prepare_pdf(source, tmp_path, config(send_detail_crops=False))
    value = pages[0]
    if change == "old_profile": value["content_rules_version"] = 3
    elif change == "missing_receipt": del value["picture_scope_preparation"]
    elif change == "inventory_hash": value["picture_scope_preparation"]["inventory_sha256"] = "wrong"
    elif change == "candidate_hash":
        value["picture_scope_candidates"][0]["candidate_sha256"] = "wrong"
        value["picture_scope_preparation"]["inventory_sha256"] = digest(value["picture_scope_candidates"])
    elif change == "status": value["picture_scope_preparation"]["status"] = "failed"
    elif change == "pixels":
        (tmp_path/value["picture_scope_candidates"][0]["source_image_ref"]).write_bytes(b"changed source pixels")
    with pytest.raises(ValueError, match="Rules4"):
        build_input(value, tmp_path, config(send_detail_crops=False))


def test_fresh_native_only_rules4_page_has_valid_empty_inventory(tmp_path, pdf_bytes):
    source = tmp_path/"source.pdf";source.write_bytes(pdf_bytes)
    pages, _ = prepare_pdf(source, tmp_path, config(send_detail_crops=False))
    assert pages[0]["picture_scope_candidates"] == []
    assert pages[0]["picture_scope_preparation"]["inventory_sha256"] == digest([])
    metadata = json.loads(build_input(pages[0], tmp_path, config())[0][0]["content"][0]["text"])
    assert metadata["picture_scope_candidates"] == []


def test_explicit_source_only_copy_can_reuse_frozen_rules3_ocr_without_rewriting_it(tmp_path):
    original, target = tmp_path/"original", tmp_path/"derived"
    original.mkdir();source = original/"source.pdf";source.write_bytes(image_pdf())
    prior_config = replace(config(send_detail_crops=False), content_rules_version=3)
    prior, _ = prepare_pdf(source, original, prior_config)
    source_hashes = {str(path.relative_to(original)):digest(path.read_bytes()) for path in original.rglob("*") if path.is_file()}
    original_page = deepcopy(prior[0])
    shutil.copytree(original/"pdf", target/"pdf")
    shutil.copyfile(source, target/"source.pdf")
    copied = deepcopy(prior[0]);copied.pop("prepared_page_sha256")
    copied["content_rules_version"] = 4
    copied["source_evidence_reuse"] = {"prepared_page_sha256": original_page["prepared_page_sha256"],
        "ocr_configuration": prior_config.snapshot(), "new_model_api_calls": 0}
    with fitz.open(source) as pdf:
        assert augment_picture_scope(pdf[0], copied, target, config(send_detail_crops=False)) is copied
    copied["prepared_page_sha256"] = digest(copied)
    for field in ("native_text", "ocr_text", "ocr_status", "table_hints", "visual_coverage"):
        assert copied[field] == original_page[field]
    assert copied["prepared_page_sha256"] != original_page["prepared_page_sha256"]
    assert copied["source_evidence_reuse"]["ocr_configuration"]["content_rules_version"] == 3
    assert "picture_scope_candidates" in copied and build_input(copied, target, config())[0]
    assert prior[0] == original_page
    assert {str(path.relative_to(original)):digest(path.read_bytes()) for path in original.rglob("*") if path.is_file()} == source_hashes


def test_augmentation_refuses_to_reinterpret_existing_inventory(tmp_path):
    with fitz.open() as pdf:
        page = pdf.new_page()
        value = prepared(picture_scope_candidates=[])
        with pytest.raises(ValueError, match="remain frozen"):
            augment_picture_scope(page, value, tmp_path, config())


@pytest.mark.parametrize("rules", [1,2,3])
def test_legacy_rules_never_add_inventory_or_transmit_embedded_candidate_views(tmp_path, rules):
    source = tmp_path/"source.pdf";source.write_bytes(image_pdf())
    configuration = replace(config(send_detail_crops=False), content_rules_version=rules)
    pages, _ = prepare_pdf(source, tmp_path, configuration)
    assert "picture_scope_candidates" not in pages[0]
    items, _ = build_input(pages[0], tmp_path, configuration)
    metadata = json.loads(items[0]["content"][0]["text"])
    assert "picture_scope_candidates" not in metadata and "picture_scope_input" not in metadata
    assert all(image["kind"] != "embedded_image_crop" for image in metadata["transmitted_images"])


def test_saved_table_day_one_and_native_quote_stay_outside_picture_ownership():
    root = Path(__file__).resolve().parents[1]/"outputs/2026-10-20_12-29-21_Yelemat_Tirufat_rules-v3_source"
    if not root.exists(): pytest.skip("Immutable local source fixture is unavailable")
    with fitz.open(root/"source.pdf") as document:
        for number in (13,40):
            value = json.loads((root/"pdf/pages"/f"{number:05d}.json").read_text())
            original = deepcopy(value)
            inventory = picture_scope_inventory(document[number-1], value, config())
            owned = {identity for candidate in inventory for identity in candidate["owned_region_ids"]}
            assert not owned and value == original
        value = json.loads((root/"pdf/pages/00003.json").read_text())
        inventory = picture_scope_inventory(document[2], value, config())
        assert any(candidate["candidate_kind"] == "vector_graphic" for candidate in inventory)
        assert all(not identity.startswith("N") for candidate in inventory for identity in candidate["owned_region_ids"])
        # The cover's broad colored footer contains two short native university
        # logo lines. It cannot protect all unrelated footer vector artwork.
        value = json.loads((root/"pdf/pages/00001.json").read_text())
        inventory = picture_scope_inventory(document[0], value, config())
        graphics = [candidate for candidate in inventory if candidate["candidate_kind"] == "vector_graphic"]
        assert len(graphics) >= 3
        assert all("native_text_panel" not in candidate["protection_reasons"] for candidate in graphics)
        # The page2 quote is real prose over a picture, so its measured native
        # panel remains protected even though incidental picture labels can be
        # attached to the same underlying raster candidate.
        value = json.loads((root/"pdf/pages/00002.json").read_text())
        inventory = picture_scope_inventory(document[1], value, config())
        assert any("native_text_panel" in candidate["protection_reasons"] for candidate in inventory)
        panels = [candidate for candidate in inventory if "native_document_text_panel" in candidate["protection_reasons"]]
        assert panels and all(candidate["candidate_kind"] == "document_scan" and not candidate["owned_region_ids"] for candidate in panels)


def test_actual_page2_parent_picture_tiles_are_owned_while_all_native_content_stays_protected():
    root = Path(__file__).resolve().parents[1]/"outputs/2026-10-20_12-29-21_Yelemat_Tirufat_rules-v3_source"
    if not root.exists(): pytest.skip("Immutable local source fixture is unavailable")
    value = json.loads((root/"pdf/pages/00002.json").read_text());original = deepcopy(value)
    with fitz.open(root/"source.pdf") as document:
        inventory = picture_scope_inventory(document[1], value, config())
    picture = next(candidate for candidate in inventory if candidate["picture_region_id"] == "I0001")
    assert {f"VR{i:04d}" for i in range(1,10)} <= set(picture["owned_region_ids"])
    assert not any(identity.startswith("N") for identity in picture["owned_region_ids"])
    evidence = {row["region_id"]:row for row in picture["owned_parent_tile_evidence"]}
    assert set(evidence) == {f"VR{i:04d}" for i in range(1,10)}
    assert "N00011" in evidence["VR0001"]["native_overlay_region_ids"]
    assert "N00008" in evidence["VR0002"]["native_overlay_region_ids"]
    assert all(row["native_content_removed"] is False and row["ocr_absence_certified"] is False for row in evidence.values())
    assert value == original
