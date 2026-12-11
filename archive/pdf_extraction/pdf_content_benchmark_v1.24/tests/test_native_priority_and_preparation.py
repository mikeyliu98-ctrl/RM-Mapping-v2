"""Native authority and bounded process preparation; no external API calls."""

from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import os

import pymupdf
import pytest

from pdf_content_benchmark.audit import audit_page
from pdf_content_benchmark.config import PreparationConfiguration
from pdf_content_benchmark.native_priority import VERSION, repair, replay
from pdf_content_benchmark.pdf_processing import prepare_pdf, build_input
from pdf_content_benchmark.storage import digest
from .conftest import block, page, document, FakeClient
from .test_source_diagnostics import prepared, region


def test_native_wording_restores_partial_paragraph_and_preserves_vision_text():
    rows = [region("N1", "The university trained 150 farmers.", 30, 100)]
    value = page(blocks=[block("The university trained farmers.", source_region_ids=["N1"]),
        block("Image-only source sentence.", block_id="V1", block_type="image", order=1, extraction_method="vision")])
    original = deepcopy(value)
    fixed, changes = repair(value, prepared(rows))
    assert changes[0]["kind"] == "native_block_wording"
    assert fixed["blocks"][0]["text"] == rows[0]["text"]
    assert fixed["blocks"][1] == value["blocks"][1]
    assert value == original
    assert audit_page(fixed, prepared(rows))["native_text_agreement"]["missing_word_occurrences"] == 0


def test_whole_missing_line_returns_to_left_column_before_right_column():
    rows = [region("N1", "Left first line.", 30, 100, column=0),
        region("N2", "Left missing sentence.", 30, 150, column=0),
        region("N3", "Left last line.", 30, 200, column=0),
        region("N4", "Right first line.", 330, 100, column=1)]
    for index, row in enumerate(rows): row["reading_order"] = index
    value = page(blocks=[block(r["text"], block_id=r["region_id"], order=index, source_region_ids=[r["region_id"]])
        for index, r in enumerate(rows) if r["region_id"] != "N2"])
    src = prepared(rows, multi_column=True)
    fixed, changes = repair(value, src)
    assert [b["text"] for b in fixed["blocks"]] == [r["text"] for r in rows]
    assert changes[0]["source_region_ids"] == ["N2"]


def test_unanchored_plain_page_uses_complete_native_layer():
    rows = [region("N1", "Document title", 30, 30), region("N2", "Target 150 farmers", 30, 100)]
    value = page(blocks=[block("Document title\nTarget farmers")])
    fixed, changes = repair(value, prepared(rows))
    assert any(c["kind"] == "native_page_fallback" for c in changes)
    assert [b["text"] for b in fixed["blocks"]] == [r["text"] for r in rows]
    assert all(b["source_region_ids"] and b["bbox"] for b in fixed["blocks"])


def test_measured_table_cell_native_wording_keeps_rows_columns_and_spans():
    row = region("N1", "Target 150 farmers", 30, 100)
    cell = {"row": 0, "column": 0, "row_span": 1, "column_span": 1, "text": "Target farmers",
        "is_header": False, "bbox": deepcopy(row["bbox"]), "uncertainty_notes": []}
    value = page(blocks=[block("", block_type="table", source_region_ids=["N1"], table={
        "row_count": 1, "column_count": 1, "cells": [cell], "uncertainty_notes": []})])
    fixed, changes = repair(value, prepared([row]))
    actual = fixed["blocks"][0]["table"]["cells"][0]
    assert actual == {**cell, "text": row["text"]}
    assert changes[0]["kind"] == "native_cell_wording"


def test_actual_repeated_line_is_restored_once_at_its_missing_source_position():
    rows = [region("N1", "Repeated organization name", 30, 100), region("N2", "Repeated organization name", 30, 300)]
    value = page(blocks=[block(rows[0]["text"], source_region_ids=["N1"])])
    fixed, changes = repair(value, prepared(rows))
    assert len(changes) == 1 and changes[0]["source_region_ids"] == ["N2"]
    assert [b["text"] for b in fixed["blocks"]] == [r["text"] for r in rows]


def test_unreliable_native_text_cannot_override_ai_wording():
    rows = [region("N1", "Broken \ufffd text 150", 30, 100)]
    value = page("Readable text")
    assert repair(value, prepared(rows, native_reliable=False)) == (value, [])


def test_native_source_priority_can_recover_after_ai_page_failure():
    rows = [region("N1", "Bahir Dar University", 30, 100)]
    value = page(status="failed", blocks=[], uncertainty_notes=["AI call failed"])
    fixed, changes = repair(value, prepared(rows))
    assert changes and fixed["status"] == "partial"
    assert fixed["blocks"][0]["text"] == rows[0]["text"]
    assert "AI call failed" in fixed["uncertainty_notes"]


def test_native_priority_replay_rejects_parent_and_source_tampering():
    src = prepared([region("N1", "Target 150 farmers", 30, 100)])
    parent = document([page("Target farmers")])
    run = {"workflow": {"candidates": {"C0001": parent}}}
    record = {"version": VERSION, "parent_candidate_id": "C0001", "parent_candidate_sha256": digest(parent),
        "prepared_page_sha256": digest(src), "pdf_page_number": 1}
    assert replay(run, record, src, None)[1]
    bad = deepcopy(src);bad["native_text"] += " tampered"
    with pytest.raises(ValueError, match="parent or source changed"): replay(run, record, bad, None)
    parent["pages"][0]["blocks"][0]["text"] += " tampered"
    with pytest.raises(ValueError, match="parent or source changed"): replay(run, record, src, None)


@pytest.mark.parametrize("workers", [0, 11, True, 2.5])
def test_invalid_local_worker_count_is_rejected(workers):
    with pytest.raises(ValueError, match="preparation workers"):
        PreparationConfiguration(preparation_workers=workers)


def test_failed_worker_keeps_explicit_failure_input_without_stopping_other_pages(tmp_path):
    from pdf_content_benchmark.preparation_workers import failed_preparation
    config = PreparationConfiguration(content_rules_version=5)
    failed = failed_preparation(2, 3, config, "Worker terminated")
    items, kinds = build_input(failed, tmp_path, config)
    assert items and not kinds["page_images"] and not failed["image_fallback_available"]
    assert failed["status"] == "failed" and failed["errors"][0]["stage"] == "preparation_worker"


def test_ten_process_preparation_matches_serial_content_and_page_numbers(tmp_path):
    source = tmp_path/"source.pdf"
    pdf = pymupdf.open()
    for index in range(12):
        sheet = pdf.new_page()
        sheet.insert_text((30, 60), f"Document page {index+1}; native words 150 farmers.")
    pdf.save(source);pdf.close()
    config = PreparationConfiguration(ocr=False, visual_ocr=False, send_detail_crops=False)
    serial, _ = prepare_pdf(source, tmp_path/"serial", config)
    events = []
    # Streamlit invokes preparation from its background workflow thread.
    with ThreadPoolExecutor(max_workers=1) as caller:
        parallel, diagnostics = caller.submit(prepare_pdf, source, tmp_path/"parallel",
            replace(config, preparation_workers=10), events.append).result(timeout=60)
    # OCR execution durations are retained diagnostics, not model inputs.
    def content(value):
        if isinstance(value, dict):
            return {k: content(v) for k, v in value.items() if k not in {"duration_seconds", "prepared_page_sha256"}}
        if isinstance(value, list): return [content(v) for v in value]
        return value
    assert content(serial) == content(parallel)
    assert all(digest(build_input(a, tmp_path/"serial", config)) ==
        digest(build_input(b, tmp_path/"parallel", replace(config, preparation_workers=10)))
        for a, b in zip(serial, parallel))
    assert [p["pdf_page_number"] for p in parallel] == list(range(1,13))
    execution = diagnostics["preparation_execution"]
    assert execution["worker_limit"] == 10 and execution["backend"] == "spawn_process_pool"
    assert all(row["process_id"] != os.getpid() for row in execution["pages"])
    assert len({row["process_id"] for row in execution["pages"]}) <= 10
    active = peak = 0
    for event in events:
        if event["phase"] == "page_preparation_started": active += 1;peak = max(peak, active)
        elif event["phase"] == "preparation": active -= 1
    assert peak == 10 and active == 0


def test_native_priority_full_automatic_workflow_restores_omitted_number(tmp_path, pdf_bytes, entry):
    from .test_automatic_delivery import OmitNumber
    from .test_two_pass import VerificationClient
    from pdf_content_benchmark.config import ModelParameters
    from pdf_content_benchmark.delivery import AUTOMATIC
    from pdf_content_benchmark.two_pass import run_two_pass, load_workflow
    run = run_two_pass(pdf_bytes=pdf_bytes, filename="fixture.pdf", entry=entry, native_text_priority=True,
        delivery_policy=AUTOMATIC, parameters=ModelParameters(reasoning_effort="low", attempts=1),
        verification_parameters=ModelParameters(reasoning_effort="high", attempts=1),
        pdf_configuration=PreparationConfiguration(content_rules_version=5, ocr=False, visual_ocr=False, send_detail_crops=False),
        client_factory=lambda key, params: VerificationClient("accept_a") if params.reasoning_effort=="high" else OmitNumber(),
        output_root=tmp_path)
    state = run["workflow"]
    assert state["native_priority_repairs"]
    assert state["selections"]["1"]["candidate_id"].startswith("NP")
    assert "10.5%" in "\n".join(b["text"] for b in state["assembly"]["document"]["pages"][0]["blocks"])
    assert "10.5%" not in state["candidates"]["C0001"]["pages"][0]["blocks"][0]["text"]
    assert state["delivery"]["pending_human_review_pages"] == []
    assert load_workflow(run["directory"])["workflow"]["selections"]["1"]["candidate_id"].startswith("NP")
