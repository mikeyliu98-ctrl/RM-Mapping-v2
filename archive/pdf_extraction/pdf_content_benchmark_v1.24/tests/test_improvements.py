import json
from types import SimpleNamespace

import pymupdf as fitz
import pytest

from pdf_content_benchmark.audit import audit_document, audit_page
from pdf_content_benchmark.config import ModelParameters, PreparationConfiguration
from pdf_content_benchmark.pdf_processing import build_input, prepare_pdf, reading_order
from pdf_content_benchmark.preparation import ocr_preflight, table_candidate
from pdf_content_benchmark.recovery import recover_page
from pdf_content_benchmark.runner import ground_page, run_benchmark
from .conftest import FakeClient, FakeResponse, block, document, page
from .test_grounding import prepared
from .test_pdf_processing import scanned_pdf
from .test_schema_evaluation_exports import merged_table


def test_real_bundled_ocr_and_transmitted_closeups(tmp_path):
    (tmp_path / "source.pdf").write_bytes(scanned_pdf())
    config = PreparationConfiguration()
    pages, diagnostics = prepare_pdf(tmp_path / "source.pdf", tmp_path, config)
    p = pages[0]
    assert diagnostics["ocr_preflight"]["status"] == "ready"
    assert p["ocr_status"] == "full" and p["ocr_text"] == "Scanned readable words 27 units"
    assert not p["errors"]
    payload, kinds = build_input(p, tmp_path, config)
    metadata = json.loads(payload[0]["content"][0]["text"])
    images = [part for part in payload[0]["content"] if part["type"] == "input_image"]
    assert kinds["ocr_text"] and len(images) == len(metadata["transmitted_images"]) == 5
    assert all(i["sha256"] and i["bbox"] for i in metadata["transmitted_images"])
    assert len(build_input(p, tmp_path, PreparationConfiguration(send_detail_crops=False))[0][0]["content"]) == 3


def test_missing_language_preflight_keeps_image_fallback(tmp_path, monkeypatch):
    (tmp_path / "source.pdf").write_bytes(scanned_pdf())
    empty = tmp_path / "empty-data"
    empty.mkdir()
    config = PreparationConfiguration(ocr_tessdata=str(empty))
    assert ocr_preflight(config)["status"] == "unavailable"
    monkeypatch.setattr(fitz.Page, "get_textpage_ocr", lambda self, **kw: pytest.fail("Unavailable OCR should not run"))
    pages, _ = prepare_pdf(tmp_path / "source.pdf", tmp_path, config)
    assert pages[0]["ocr_status"] == "failed_image_fallback" and pages[0]["image_fallback_available"]


def test_asymmetric_columns_do_not_interleave_left_lines():
    pdf = fitz.open()
    p = pdf.new_page(width=600, height=800)
    for index in range(6):
        p.insert_text((40, 120+index*25), f"Left line {index} " + "extended words "*2, fontsize=10)
        p.insert_text((325, 120+index*25), f"Right line {index}", fontsize=10)
    text, columns = reading_order(p)
    assert columns and text.index("Left line 5") < text.index("Right line 0")
    pdf.close()


def test_uncertain_table_topology_withheld_from_request(tmp_path):
    table = SimpleNamespace(extract=lambda: [["", "", ""], ["Heading", "", "Value"], ["Name", "", "42"]],
        row_count=3, col_count=3, bbox=(0,0,100,100), cells=[None]*9)
    candidate = table_candidate(table, 1)
    assert not candidate["structure_supplied"] and len(candidate["uncertainty_notes"]) == 2
    p = {**prepared(), "total_pdf_pages":1, "image_fallback_available":False, "ocr_text":None,
        "native_reliable":True, "ocr_status":"not_needed", "table_detection_candidates":[candidate],
        "width_points":100, "height_points":100, "pdf_page_label_metadata":None, "errors":[]}
    metadata = json.loads(build_input(p, tmp_path, PreparationConfiguration())[0][0]["content"][0]["text"])
    assert not metadata["table_hints"] and metadata["table_regions"][0]["confidence"] == "uncertain"
    assert "rows" not in metadata["table_regions"][0]


def test_null_geometry_attaches_only_supplied_source_union():
    p = page(blocks=[block("Visible original words", source_region_ids=["N1"])])
    source = prepared()
    from pdf_content_benchmark.schemas import PageExtraction
    grounded = ground_page(PageExtraction.model_validate(p), source, PreparationConfiguration(),
        {"original_pdf":False, "page_images":True, "native_text":True, "ocr_text":False})
    assert grounded["blocks"][0]["bbox"] == source["source_regions"][0]["bbox"]
    assert p["blocks"][0]["bbox"] is None


def test_invalid_table_preserves_valid_blocks_and_cell_wording():
    table = merged_table()
    table["cells"][1]["row"] = 0
    raw = page(blocks=[block("Opening wording", block_id="A"),
        block("", block_id="T", order=1, block_type="table", table=table),
        block("Closing wording", block_id="C", order=2)])
    recovered, trace = recover_page(json.dumps(raw), 1)
    assert recovered.status == "partial" and len(recovered.blocks) == 3
    assert recovered.blocks[1].table is None and recovered.blocks[1].block_type == "other"
    assert recovered.blocks[1].text == "\n".join(c["text"] for c in sorted(table["cells"], key=lambda c:(c["row"],c["column"])))
    assert trace["tables_retained_as_unstructured_text"] == ["T"]
    assert raw["blocks"][1]["table"] is not None


def test_truncated_json_keeps_only_completed_blocks_and_logs_order():
    raw = page(blocks=[block("Original wording", order=2), block("Unfinished block", block_id="B2", order=3)])
    text = json.dumps(raw)
    text = text[:text.index("Unfinished block")+4]
    recovered, trace = recover_page(text, 1)
    assert recovered.status == "partial" and len(recovered.blocks) == 1
    assert recovered.blocks[0].text == "Original wording" and recovered.blocks[0].reading_order == 0
    assert trace["truncated_json"] and trace["position_mapping"][0]["model_position"] == 2


@pytest.mark.parametrize("change", ["wrong_page", "wrong_version", "foreign_block", "forbidden_estimate"])
def test_recovery_never_masks_page_contract_or_disabled_estimates(change):
    raw = page()
    if change == "wrong_page": raw["pdf_page_number"] = 2
    if change == "wrong_version": raw["schema_version"] = "unknown"
    if change == "foreign_block": raw["blocks"][0]["pdf_page_number"] = 2
    if change == "forbidden_estimate": raw["blocks"][0]["estimated_chart_values"] = ["Estimate: 42 units"]
    assert recover_page(json.dumps(raw), 1) == (None, None)


def test_runner_recovery_is_partial_and_raw_schema_failure_remains(tmp_path, pdf_bytes, entry):
    class Client(FakeClient):
        def create(self, **payload):
            response = super().create(**payload)
            value = json.loads(response.output_text)
            if value["pdf_page_number"] == 2:
                value["blocks"].append(block("More complete wording", number=2, block_id="B2", order=1))
                text = json.dumps(value)
                return FakeResponse(text[:text.index("More complete wording")+5], payload["model"], incomplete=True)
            return response
    run = run_benchmark(pdf_bytes=pdf_bytes, filename="source.pdf", entries=[entry], output_root=tmp_path,
        parameters={entry["model_id"]:ModelParameters(attempts=1)}, client_factory=lambda key, params:Client())
    m = run["models"][0]
    assert [p["status"] for p in m["document"]["pages"]] == ["complete", "partial", "complete"]
    assert m["coverage"]["recovered_pages"] == [2] and m["coverage"]["raw_schema_valid_pages"] == [1,3]
    assert m["calls"][1]["status"] == "failed" and m["recoveries"][0]["truncated_json"]
    assert m["source_audit"]["review_required_pages"] == [2]
    assert m["raw_evaluation"]["metrics"]["token_recall"] is None


def test_recovered_content_does_not_improve_raw_model_reference_score(tmp_path, pdf_bytes, entry):
    from pdf_content_benchmark.storage import digest
    from pdf_content_benchmark.runner import summary_rows
    config = PreparationConfiguration()
    (tmp_path / "source.pdf").write_bytes(pdf_bytes)
    prepared_pages, _ = prepare_pdf(tmp_path / "source.pdf", tmp_path, config)
    doc = document([page(p["native_text"], number=p["pdf_page_number"],
        blocks=[block(p["native_text"], number=p["pdf_page_number"], block_id=f"P{p['pdf_page_number']}")]) for p in prepared_pages])
    doc["pdf_sha256"] = digest(pdf_bytes)
    reference = {"document":doc, "reviewed_pages":[1,2,3], "metadata":{"human_reviewed":True,
        "visual_content_policy":config.visual_content_policy,"content_rules_version":config.content_rules_version}}
    run = run_benchmark(pdf_bytes=pdf_bytes, filename="source.pdf", entries=[entry], output_root=tmp_path,
        reference=reference, client_factory=lambda key, params:FakeClient("incomplete"))
    m = run["models"][0]
    assert m["evaluation"]["metrics"]["token_recall"] == 1
    assert m["raw_evaluation"]["metrics"]["token_recall"] == 0
    assert summary_rows(run)[0]["token_recall"] == 0


def test_all_models_receive_identical_closeups_and_ocr(tmp_path, entry):
    clients = []
    def factory(key, params):
        c = FakeClient()
        clients.append(c)
        return c
    run = run_benchmark(pdf_bytes=scanned_pdf(), filename="scan.pdf", entries=[entry,entry],
        output_root=tmp_path, client_factory=factory)
    assert clients[0].requests[0]["input"] == clients[1].requests[0]["input"]
    assert len(run["input_manifest"][0]["transmitted_images"]) == 5
    assert run["input_manifest"][0]["input_kinds"]["ocr_text"]
    assert [m["calls"][0]["input_sha256"] for m in run["models"]] == [run["input_manifest"][0]["input_sha256"]]*2


def test_one_detail_render_failure_does_not_drop_other_closeups(tmp_path, monkeypatch):
    from pdf_content_benchmark import pdf_processing
    original = pdf_processing.render
    def render(p, path, config, clip=None):
        if str(path).endswith("detail-0001.png"):
            raise RuntimeError("One failed closeup")
        return original(p, path, config, clip)
    monkeypatch.setattr(pdf_processing, "render", render)
    (tmp_path / "source.pdf").write_bytes(scanned_pdf())
    pages, _ = prepare_pdf(tmp_path / "source.pdf", tmp_path, PreparationConfiguration())
    assert len([i for i in pages[0]["source_images"] if i["kind"] == "detail_crop"]) == 3
    assert pages[0]["image_fallback_available"] and pages[0]["errors"][0]["stage"] == "detail_crop"


def test_word_occurrence_check_catches_omissions_independent_of_block_splitting():
    source = {**prepared(), "native_reliable":True, "native_text":"Country of millions of hoofs. Breeding ewes. Breeding ewes."}
    p = page("Country of hoofs. Breeding ewes.")
    audit = audit_page(p, source)
    assert audit["requires_review"] and audit["native_text_agreement"]["missing_word_occurrences"] == 4
    assert {w["text"]: w["count"] for w in audit["native_text_agreement"]["missing_words"]} == {"of":1,"millions":1,"Breeding":1,"ewes":1}
    full = page(blocks=[block("Country of millions of hoofs.", block_id="A"),
        block("Breeding ewes. Breeding ewes.", block_id="B", order=1)])
    assert audit_page(full, source)["native_text_agreement"]["missing_word_occurrences"] == 0
    assert audit_document(document([full]), [source])["fidelity_certified"] is False


def test_column_order_review_uses_source_phrases_not_block_counts():
    source = {**prepared(), "native_reliable":True, "native_text":"Left first line\nLeft last line\nRight first line", "source_regions":[
        {"kind":"native_line", "region_id":"N1", "text":"Left first line", "band":0, "column":0},
        {"kind":"native_line", "region_id":"N2", "text":"Left last line", "band":0, "column":0},
        {"kind":"native_line", "region_id":"N3", "text":"Right first line", "band":0, "column":1}]}
    issue = audit_page(page("Left first line\nRight first line\nLeft last line"), source)
    assert "column_order_disagreement" in issue["flags"]
    assert issue["column_order_issues"][0]["left_line_after_right"]["region_id"] == "N2"
