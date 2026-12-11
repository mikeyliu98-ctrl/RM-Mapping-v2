from copy import deepcopy

from pdf_content_benchmark.config import ModelParameters, PreparationConfiguration
from pdf_content_benchmark.runner import ground_page
from pdf_content_benchmark.schemas import PageExtraction
from .conftest import block, page
from .test_schema_evaluation_exports import merged_table


def prepared():
    return {"pdf_page_number":1,"native_text":"Visible original words","source_regions":[
        {"region_id":"N1","bbox":{"x0":10,"y0":10,"x1":100,"y1":25}}],
        "source_images":[{"ref":"pdf/images/page-00001.png","kind":"page"}],
        "table_hints":[],"ocr_required":False,"vector_drawings_present":False,"image_count":0}


def test_known_geometry_preserved_and_unknown_references_flagged():
    source = prepared()
    bbox = source["source_regions"][0]["bbox"]
    p = page(blocks=[block("Visible original words",bbox=bbox,source_region_ids=["N1"])])
    kinds = {"original_pdf":False,"page_images":True,"native_text":True,"ocr_text":False}
    result = ground_page(PageExtraction.model_validate(p),source,PreparationConfiguration(),kinds)
    assert result["blocks"][0]["bbox"] == bbox and result["status"] == "complete"
    p["blocks"][0]["source_region_ids"] = ["fictional"]
    p["blocks"][0]["source_image_ref"] = "https://invalid/image.png"
    result = ground_page(PageExtraction.model_validate(p),source,PreparationConfiguration(),kinds)
    assert result["blocks"][0]["bbox"] is None
    assert result["blocks"][0]["source_image_ref"] is None and result["status"] == "partial"


def test_missing_table_positions_remain_partial_without_inventing_cells():
    table = merged_table()
    table["cells"].pop()
    p = page(blocks=[block("",block_type="table",table=table)])
    kinds = {"original_pdf":False,"page_images":True,"native_text":True,"ocr_text":False}
    result = ground_page(PageExtraction.model_validate(p),prepared(),PreparationConfiguration(),kinds)
    assert result["status"] == "partial" and len(result["blocks"][0]["table"]["cells"]) == 2


def test_unavailable_evidence_and_unreadable_content_are_explicit():
    p = page(blocks=[block("[unreadable]",block_type="unreadable",extraction_method="ocr")])
    kinds = {"original_pdf":False,"page_images":True,"native_text":False,"ocr_text":False}
    result = ground_page(PageExtraction.model_validate(p),prepared(),PreparationConfiguration(),kinds)
    assert result["status"] == "partial"
    assert result["blocks"][0]["extraction_method"] == "unavailable"
    assert result["blocks"][0]["source_image_ref"] == "pdf/images/page-00001.png"
