"""Final preservation auditing uses offline synthetic runs, never API clients."""
from copy import deepcopy
import json
from pathlib import Path
import zipfile

import openpyxl
import pytest

from pdf_content_benchmark.config import PreparationConfiguration
from pdf_content_benchmark.storage import atomic_json, digest
from pdf_content_benchmark.two_pass import run_two_pass, save_workflow, select_page
from pdf_content_benchmark.validation.final_artifact_audit import (
    audit_final_artifacts, excel_value, file_hashes, known_charge_subtotal, safe_path, save_audit,
)
from .conftest import FakeClient, FakeResponse, block


class LiteralTableClient(FakeClient):
    def create(self, **payload):
        response = super().create(**payload)
        value = json.loads(response.output_text)
        if value["pdf_page_number"] == 1:
            cell = {"row":0, "column":0, "text":"=literal source heading", "row_span":1,
                    "column_span":2, "is_header":True, "bbox":None, "uncertainty_notes":[]}
            value["blocks"].append(block("", block_id="table", order=1, block_type="table",
                table={"row_count":2, "column_count":2, "uncertainty_notes":["Synthetic table note"],
                       "cells":[cell, {**cell, "row":1, "column_span":1, "is_header":False, "text":"=1+1"},
                                {**cell, "row":1, "column":1, "column_span":1, "is_header":False, "text":""}]}))
        return FakeResponse(value, payload["model"])


@pytest.fixture
def finished(tmp_path, pdf_bytes, entry):
    run = run_two_pass(pdf_bytes=pdf_bytes, filename="fixture.pdf", entry=entry,
        pdf_configuration=PreparationConfiguration(ocr=False, visual_ocr=False, content_rules_version=1,
                                                  send_detail_crops=False),
        output_root=tmp_path, auto_verify=False, client_factory=lambda *_:LiteralTableClient())
    select_page(run, 2, "C0001", accepted=False, reason="Pending source review")
    save_workflow(run)
    directory = Path(run["directory"])
    raw = json.loads((directory/"run.json").read_text())
    calls = [c for m in raw["models"] for c in m["calls"]]
    atomic_json(directory/"autorun-report.json", {"raw_run_sha256":digest((directory/"run.json").read_bytes()),
        "raw_run_unchanged":True, "transport_attempts":[{"case_id":c["case_id"], "call_id":c["call_id"],
                                                       "http_attempted":True} for c in calls]})
    atomic_json(directory/"phases/verify.finished.json", {"phase":"verify", "finished_at":"offline-fixture"})
    return directory


def test_refuses_before_verification_completion(tmp_path):
    with pytest.raises(ValueError, match="verify.finished"):
        audit_final_artifacts(tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_finished_run_checks_whole_pages_notes_spans_literal_formula_strings_and_read_only(finished):
    before = file_hashes(finished)
    report = audit_final_artifacts(finished, expected_page_count=3)
    assert report["passed"], [(c["check"], c.get("error")) for c in report["checks"] if not c["passed"]]
    assembly = next(c["details"] for c in report["checks"] if c["check"] == "deterministic_whole_page_assembly")
    assert assembly["fully_accepted_export_refused"] and 2 in assembly["unresolved_pages"]
    assert assembly["exact_whole_page_copying"]
    excel = next(c["details"] for c in report["checks"] if c["check"] == "actual_excel_cells_and_no_formulas")
    assert excel["formula_cells"] == 0 and excel["table_cell_text_positions_and_spans_match"]
    assert excel["authoritative_rows"]["Assembled table cells"] == 3
    assert file_hashes(finished) == before
    assert excel_value(None) == excel_value("")
    assert excel_value(False) != excel_value(0) != excel_value("")


@pytest.mark.parametrize("field,value", [("column_span", 99), ("text", "changed source wording")])
def test_actual_workbook_table_text_or_span_corruption_is_detected(finished, field, value):
    path = finished/"workflow.xlsx"
    book = openpyxl.load_workbook(path)
    sheet = book["Assembled table cells"]
    keys = [c.value for c in sheet[1]]
    sheet.cell(2, keys.index(field)+1, value)
    book.save(path)
    book.close()
    report = audit_final_artifacts(finished, expected_page_count=3)
    check = next(c for c in report["checks"] if c["check"] == "actual_excel_cells_and_no_formulas")
    assert not check["passed"] and "differs" in check["error"]


def test_real_formula_cell_is_rejected(finished):
    path = finished/"workflow.xlsx"
    book = openpyxl.load_workbook(path)
    book["Assembled blocks"]["A2"] = "=1+1"
    book.save(path)
    book.close()
    report = audit_final_artifacts(finished, expected_page_count=3)
    check = next(c for c in report["checks"] if c["check"] == "actual_excel_cells_and_no_formulas")
    assert not check["passed"] and "Formula cells" in check["error"]


def test_checkpoint_scope_enrichment_is_recorded_without_claiming_byte_identity(finished):
    path = finished/"models/C0001.json"
    checkpoint = json.loads(path.read_text())
    checkpoint["coverage"]["note"] = "Earlier partial-scope checkpoint label"
    atomic_json(path, checkpoint)
    report = audit_final_artifacts(finished, expected_page_count=3)
    check = next(c for c in report["checks"] if c["check"] == "raw_snapshot_and_candidate_integrity")
    assert check["passed"]
    assert "coverage.note" in check["details"]["earlier_checkpoint_finalization_metadata_differences"]["C0001"]


@pytest.mark.parametrize("payload", ["source_text", "numeric_charge"])
def test_checkpoint_content_and_numeric_cost_are_never_exempted_as_enrichment(finished, payload):
    path = finished/"models/C0001.json"
    checkpoint = json.loads(path.read_text())
    if payload == "source_text":
        checkpoint["document"]["pages"][0]["blocks"][0]["text"] += " Invented."
    else:
        checkpoint["cost"]["input_cost"] += 1
    atomic_json(path, checkpoint)
    report = audit_final_artifacts(finished, expected_page_count=3)
    check = next(c for c in report["checks"] if c["check"] == "raw_snapshot_and_candidate_integrity")
    assert not check["passed"] and "checkpoint payload differs" in check["error"]


def test_wrong_draft_banner_and_bundle_bytes_are_detected(finished):
    path = finished/"assembled.md"
    path.write_text(path.read_text().replace("Workflow acceptance: draft", "Workflow acceptance: accepted", 1))
    report = audit_final_artifacts(finished, expected_page_count=3)
    checks = {c["check"]:c for c in report["checks"]}
    assert not checks["markdown_and_acceptance_banner"]["passed"]
    assert not checks["source_images_and_portable_bundle"]["passed"]


def test_unknown_500_usage_is_not_zero_or_a_full_cost(entry):
    good = {"case_id":"A", "call_id":"1", "model_id_requested":entry["model_id"],
            "usage":{"input_tokens":1000, "cached_input_tokens":100, "output_tokens":40}}
    bad = {"case_id":"V", "call_id":"2", "model_id_requested":entry["model_id"],
           "usage":None, "error":"Error code: 500 - server_error"}
    local = {**bad, "call_id":"3", "error":"Local pre-HTTP rejection"}
    run = {"pricing_snapshot":{"models":[entry]}, "models":[{"calls":[good]}]}
    workflow = {"verifications":[{"calls":[bad, local]}]}
    report = {"transport_attempts":[{"case_id":c["case_id"], "call_id":c["call_id"],
                                     "http_attempted":c is not local} for c in [good,bad,local]]}
    cost = known_charge_subtotal(run, workflow, report)
    assert cost["known_reported_token_charge_subtotal_usd"] == pytest.approx(.00214)
    assert cost["recorded_http_attempts"] == 2 and cost["priced_reported_usage_calls"] == 1
    assert cost["unknown_usage_call_count"] == cost["server_500_unknown_usage_count"] == 1
    assert cost["full_total_estimated_cost_usd"] is None and not cost["is_full_run_cost"]


def test_report_destination_and_source_path_cannot_escape_safeguards(tmp_path):
    with pytest.raises(ValueError, match="outside the run"):
        save_audit({"run_directory":str(tmp_path)}, tmp_path/"audit")
    for ref in ("../outside.png", "/tmp/outside.png", "pdf\\images\\outside.png"):
        with pytest.raises(ValueError):
            safe_path(tmp_path, ref)
