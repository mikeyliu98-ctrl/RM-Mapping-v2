from copy import deepcopy
import io
import json
from pathlib import Path
import zipfile

import openpyxl
import pytest
from pydantic import ValidationError

from pdf_content_benchmark.evaluation import evaluate, load_reference
from pdf_content_benchmark.export import markdown_document, save_exports, source_bundle_bytes, workbook_bytes
from pdf_content_benchmark.schemas import PageExtraction
from .conftest import block, document, page


def merged_table():
    cell = {"row":0,"column":0,"text":"Column headings","row_span":1,"column_span":2,
        "is_header":True,"bbox":None,"uncertainty_notes":[]}
    return {"row_count":2,"column_count":2,"uncertainty_notes":[],"cells":[cell,
        {**cell,"row":1,"column":0,"column_span":1,"is_header":False,"text":"12.5%"},
        {**cell,"row":1,"column":1,"column_span":1,"is_header":False,"text":"Original wording"}]}


def test_schema_table_spans_and_reading_positions():
    p = page(blocks=[block("", block_type="table", table=merged_table())])
    assert PageExtraction.model_validate(p).blocks[0].table.cells[0].column_span == 2
    bad = deepcopy(p)
    bad["blocks"][0]["table"]["cells"][1]["row"] = 0
    with pytest.raises(ValidationError, match="Overlapping"):
        PageExtraction.model_validate(bad)
    bad = deepcopy(p)
    bad["blocks"][0]["reading_order"] = 2
    with pytest.raises(ValidationError, match="Reading positions"):
        PageExtraction.model_validate(bad)
    bad = deepcopy(p)
    bad["blocks"][0]["pdf_page_number"] = 2
    with pytest.raises(ValidationError, match="page number"):
        PageExtraction.model_validate(bad)


def test_text_fidelity_independent_of_block_segmentation():
    gold = document([page("Exact original text. More wording, 12.5%.")])
    split = document([page(blocks=[block("Exact original text.",block_id="P1-A"),
        block("More wording, 12.5%.",block_id="P1-B",order=1)])])
    ref = {"document": gold, "reviewed_pages":[1]}
    scores = evaluate(split,ref)["metrics"]
    assert scores["exact_text_page_rate"] == scores["token_recall"] == scores["token_precision"] == 1
    assert scores["block_count_is_completeness"] is False


def test_missing_and_extra_content_visible_without_claiming_invention():
    gold = document([page("Original source words 15%.")])
    prediction = document([page("Original fabricated words 30%.")])
    evaluation = evaluate(prediction,{"document":gold,"reviewed_pages":[1]})
    assert evaluation["metrics"]["missing_reference_tokens"] == 2
    assert evaluation["metrics"]["extra_extracted_tokens"] == 2
    assert evaluation["pages"][0]["text_differences"]
    assert "not proof" in evaluation["limitations"]


def test_reading_order_and_wrong_pages_detected():
    a, b = "Left column first three words.", "Right column next four words."
    gold = document([page(a+" "+b)])
    swapped = document([page(b+" "+a)])
    metric = evaluate(swapped,{"document":gold,"reviewed_pages":[1]})["metrics"]
    assert metric["token_recall"] == 1 and metric["ordered_token_similarity"] < 1
    gold = document([page(a,number=1,blocks=[block(a,1,"P1")]),page(b,number=2,blocks=[block(b,2,"P2")])])
    prediction = document([page(b,number=1,blocks=[block(b,1,"P1")]),page(a,number=2,blocks=[block(a,2,"P2")])])
    metric = evaluate(prediction,{"document":gold,"reviewed_pages":[1,2]})["metrics"]
    assert metric["page_reference_accuracy"] == 0


def test_table_structure_and_cell_text_evaluated():
    gold = document([page(blocks=[block("", block_type="table",table=merged_table())])])
    reference = {"document":gold,"reviewed_pages":[1]}
    assert evaluate(gold,reference)["metrics"]["table_structure_exact_rate"] == 1
    actual = deepcopy(gold)
    actual["pages"][0]["blocks"][0]["table"]["cells"][0]["column_span"] = 1
    assert evaluate(actual,reference)["metrics"]["table_structure_exact_rate"] == 0


def test_reference_partial_scope_validation_and_hash():
    doc = document([page()])
    ref = load_reference(json.dumps({"document":doc,"reviewed_pages":[1],"metadata":{"human_reviewed":True}}).encode())
    assert ref["reviewed_pages"] == [1] and ref["sha256"]
    with pytest.raises(ValueError,match="reviewed_pages"):
        load_reference(json.dumps({"document":doc,"reviewed_pages":[2]}).encode())
    no_ref = evaluate(doc)["metrics"]
    assert no_ref["token_recall"] is None and no_ref["page_reference_accuracy"] is None


def test_all_exports_preserve_structure_and_disable_formula_injection(benchmark_run):
    run = benchmark_run
    model = run["models"][0]
    model["document"]["pages"][0]["blocks"][0]["text"] = '=HYPERLINK("https://invalid", "source")'
    exports = save_exports(run)
    assert all(p.exists() for p in exports.values())
    directory = Path(run["directory"])
    assert json.loads((directory / "C0001.json").read_text())["schema_version"] == "pdf-content-v1"
    assert "PDF page 3" in exports["markdown"].read_text()
    workbook = openpyxl.load_workbook(io.BytesIO(workbook_bytes(run)))
    assert {"Comparison","Pages","Content blocks","Table cells","Usage and costs","Evaluation and review",
        "PDF diagnostics","Errors","Configuration","Source checks","Partial recovery"} == set(workbook.sheetnames)
    blocks = workbook["Content blocks"]
    key = [c.value for c in blocks[1]].index("text") + 1
    assert blocks.cell(2,key).value.startswith("=HYPERLINK") and blocks.cell(2,key).data_type == "s"
    assert workbook["Content blocks"].freeze_panes == "B2"
    assert workbook["Evaluation and review"].data_validations.count == 6
    assert any(c.data_type == "n" for row in workbook["Usage and costs"] for c in row if c.value is not None)
    bundle = zipfile.ZipFile(io.BytesIO(source_bundle_bytes(run)))
    assert "C0001.json" in bundle.namelist() and "C0001.md" in bundle.namelist()
    assert any(n.endswith(".png") for n in bundle.namelist())


def test_markdown_preserves_merged_cells_source_reference_and_uncertainty():
    doc = document([page(printed_page_label="iv",status="partial",blocks=[block("",block_type="table",table=merged_table()),
        block("Visible chart label 20 units",block_id="B2",order=1,block_type="chart",extraction_method="vision",
            source_image_ref="pdf/images/page-00001.png",visual_extraction_notes="Visible label and units extracted",
            uncertainty_notes=["Legend unreadable"],estimated_chart_values=["Estimate: 15 units"])])])
    result = markdown_document(doc)
    assert 'colspan="2"' in result and "12.5%" in result
    assert "PDF page 1 · Printed label: iv" in result
    assert "pdf/images/page-00001.png" in result and "Legend unreadable" in result
    assert "separate from transcription" in result
