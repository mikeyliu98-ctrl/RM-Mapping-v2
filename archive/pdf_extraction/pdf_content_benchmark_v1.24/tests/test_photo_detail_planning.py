"""Source-only photo detail priorities preserve legacy rules and hard budgets."""

from copy import deepcopy
from io import BytesIO
import random

from PIL import Image
import pymupdf as fitz
import pytest

from pdf_content_benchmark.config import PreparationConfiguration
from pdf_content_benchmark.pdf_processing import native_regions
from pdf_content_benchmark import preparation


def picture_page(scan=False):
    pdf = fitz.open()
    page = pdf.new_page(width=600, height=800)
    rng = random.Random(23011)
    image = Image.frombytes("RGB", (300,300), rng.randbytes(300*300*3))
    stream = BytesIO();image.save(stream, format="PNG")
    page.insert_image(page.rect if scan else fitz.Rect(20,20,580,600), stream=stream.getvalue())
    if not scan:
        stream = BytesIO();Image.new("RGB", (460,140), (115,32,43)).save(stream, format="PNG")
        page.insert_image(fitz.Rect(120,100,580,240), stream=stream.getvalue())
        for y in range(125,226,20):
            page.insert_text((140,y), "Visible document prose and original numbers 24 31", fontsize=12, color=(1,1,1))
    prepared = {"pdf_page_number":1,"native_reliable":True,"native_text":page.get_text(),"source_regions":native_regions(page),
        "table_detection_candidates":[],"ocr_status":"not_needed"}
    for index, image in enumerate(page.get_image_info(),1):
        prepared["source_regions"].append({"region_id":f"I{index:04d}","kind":"embedded_image",
            "bbox":dict(zip(("x0","y0","x1","y1"),fitz.Rect(image["bbox"]) & page.rect))})
    return pdf,prepared


def test_tighter_photo_subtiles_outrank_native_panels_and_cover_visible_picture():
    pdf, prepared = picture_page()
    result = preparation.detail_regions(pdf[0], prepared, PreparationConfiguration())
    tiles = [rect for rect,reason in result if reason == "visible_photo_subtile"]
    assert len(result) == 8 and len(tiles) == 6
    assert all(reason == "visible_photo_subtile" for _,reason in result[:6])
    focus = next(r["focused_bbox"] for r in prepared["detail_planning"]["images"] if "focused_bbox" in r)
    focused = fitz.Rect(tuple(focus[k] for k in ("x0","y0","x1","y1")))
    assert focused == fitz.Rect(20,240,580,600)
    assert all(focused.contains(rect) for rect in tiles)
    for x in range(25,580,40):
        for y in range(245,600,40):
            assert any(rect.contains(fitz.Point(x,y)) for rect in tiles)
    assert not prepared["detail_planning"]["fidelity_certified"]
    pdf.close()


@pytest.mark.parametrize("rules,policy", [(1,"text_and_chart_tables"),(1,"all_content"),(2,"all_content")])
def test_old_rules_and_all_content_bypass_new_pixel_planning(monkeypatch,rules,policy):
    pdf, prepared = picture_page()
    before = deepcopy(prepared)
    monkeypatch.setattr(preparation,"_source_photo_subtiles",lambda *a: pytest.fail("Legacy branch must not change"))
    actual = preparation.detail_regions(pdf[0],prepared,PreparationConfiguration(content_rules_version=rules,visual_content_policy=policy))
    assert actual and all(reason != "visible_photo_subtile" for _,reason in actual)
    assert prepared == before
    pdf.close()


def test_tables_preserve_highest_priority_and_configured_crop_cap():
    pdf, prepared = picture_page()
    prepared["table_detection_candidates"] = [{"bbox":{"x0":10,"y0":300,"x1":590,"y1":750}}]
    actual = preparation.detail_regions(pdf[0],prepared,PreparationConfiguration(max_detail_crops=3))
    assert len(actual) == 3
    assert [reason for _,reason in actual] == ["table","large_table_detail","large_table_detail"]
    pdf.close()


@pytest.mark.parametrize("count",[1,2,4,8])
def test_small_caps_keep_spatially_spread_prefix_within_source_bounds(count):
    pdf,prepared = picture_page()
    actual = preparation.detail_regions(pdf[0],prepared,PreparationConfiguration(max_detail_crops=count))
    assert len(actual) <= count and all(pdf[0].rect.contains(rect) for rect,_ in actual)
    if count == 4:
        # The prefix visits both horizontal sides and both vertical halves;
        # truncation does not merely retain one row or the leftmost column.
        centers = [((r.x0+r.x1)/2,(r.y0+r.y1)/2) for r,_ in actual]
        assert min(x for x,_ in centers) < 200 and max(x for x,_ in centers) > 400
        assert min(y for _,y in centers) < 420 and max(y for _,y in centers) > 420
    pdf.close()


@pytest.mark.parametrize("settings",[{"max_detail_crops":0},{"send_detail_crops":False}])
def test_disabled_details_do_not_render_or_plan_photo_pixels(monkeypatch,settings):
    pdf,prepared = picture_page()
    monkeypatch.setattr(preparation,"_source_photo_subtiles",lambda *a: pytest.fail("disabled"))
    assert preparation.detail_regions(pdf[0],prepared,PreparationConfiguration(**settings)) == []
    pdf.close()


def test_full_page_scan_retains_existing_views_without_photo_prioritization():
    pdf,prepared = picture_page(scan=True)
    actual = preparation.detail_regions(pdf[0],prepared,PreparationConfiguration())
    assert actual and all(reason != "visible_photo_subtile" for _,reason in actual)
    assert prepared["detail_planning"]["status"] == "no_candidates"
    pdf.close()


def test_pixel_profile_is_bounded_even_for_thin_rectangles_and_tiny_caps():
    pdf,prepared = picture_page()
    assert preparation._visible_pixel_profile(pdf[0],fitz.Rect(0,0,600,1),3)["sample_pixels"] <= 3
    pdf.close()


def test_pixel_profile_failure_preserves_existing_crop_fallback(monkeypatch):
    pdf,prepared = picture_page()
    monkeypatch.setattr(preparation,"_visible_pixel_profile",lambda *a: (_ for _ in ()).throw(RuntimeError("source sampling failed")))
    actual = preparation.detail_regions(pdf[0],prepared,PreparationConfiguration())
    assert actual and all(reason != "visible_photo_subtile" for _,reason in actual)
    assert prepared["detail_planning"]["errors"]
    pdf.close()
