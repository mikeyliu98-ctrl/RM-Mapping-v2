"""Source images, independent visual grounding and honest partial screening."""

from copy import deepcopy
import json
from pathlib import Path
from unittest.mock import patch

import pymupdf as fitz
import pytest

from audit_logging import PipelineAuditLogger, validate_system_log_workbook
from document_processing.chunking import DocumentChunk
from knowledge_loader import roadmap_by_number
from policy_mapping_workflow import controller
from policy_mapping_workflow.bridge import Bridge, dump_runtime, runtime_from_document
from policy_mapping_workflow.page_runner import run_pages
from policy_mapping_workflow.storage import atomic_json, digest, read_json
from policy_mapping_workflow.table_routing import build_policy_chunks, preserve_periods, visual_proof
from policy_mapping_workflow.tests.test_bridge import document, ACTION, TARGET
from policy_mapping_workflow.tests.test_importer_profiles import block, page, write_source, document as content_document
from policy_mapping_workflow.tests.test_transport import FakeResponse, make_factory, call
from policy_mapping_workflow.tests.test_workflow_integration import ScriptedClient, _recorder, _json_payload, OFFLINE_KEY
from schemas import ChunkActionExtractionOutput, ChunkCompletion, CompletionStatus


def output(chunk, failed=()):
    return ChunkActionExtractionOutput(completion=ChunkCompletion(chunk_id=chunk.chunk_id,
        assigned_page_ids=chunk.primary_unit_ids, processed_page_ids=chunk.primary_unit_ids,
        failed_or_unresolved_page_ids=list(failed),
        completion_status=CompletionStatus.INCOMPLETE if failed else CompletionStatus.COMPLETE))


@pytest.mark.parametrize("original,expanded", [("2025/6", "2025/2026"), ("2025/26", "2025/2026"),
    ("1999/00", "1999/2000"), ("2029/0", "2029/2030")])
def test_abbreviated_periods_survive_legacy_date_validation(original, expanded):
    raw = {"targets": [{"by_when": original, "baseline_year": "2021", "evidence_quote": original}]}
    parsed, changes = preserve_periods(raw)
    assert parsed["targets"][0]["by_when"] == expanded
    assert parsed["targets"][0]["evidence_quote"] == original
    assert raw["targets"][0]["by_when"] == original
    assert changes[0]["source_value"] == original


def test_nonperiod_dates_and_unrelated_numbers_are_unchanged():
    raw = {"by_when": "2025-06-30", "baseline_year": "2021", "units": "2025/6", "text": "177"}
    assert preserve_periods(raw) == (raw, [])


def test_one_unresolved_page_does_not_discard_siblings_or_parent_output():
    runtime = runtime_from_document(document(pages=6), "Ethiopia")
    requested = []
    def runner(chunk):
        requested.append(chunk.primary_unit_ids)
        return output(chunk, ["D001-P00003"] if len(requested) == 1 else [])
    saved, processed, errors, audits = run_pages(runtime, runner, stage="actions",
        logger=PipelineAuditLogger(run_id="test"), serialize_chunk=lambda chunk: {"chunk_id": chunk.chunk_id})
    assert requested == [runtime.record.expected_page_ids, ["D001-P00003"]]
    assert len(saved) == 2 and len(processed) == 6 and not errors
    assert len(audits) == 2


def test_unresolved_leaf_is_bounded_but_valid_siblings_and_drafts_survive():
    runtime = runtime_from_document(document(pages=6), "Ethiopia")
    requests = []
    def runner(chunk):
        requests.append(chunk.primary_unit_ids)
        return output(chunk, ["D001-P00003"])
    saved, processed, errors, _ = run_pages(runtime, runner, stage="actions",
        logger=PipelineAuditLogger(run_id="test"), serialize_chunk=lambda chunk: {"chunk_id": chunk.chunk_id})
    assert len(requests) == len(saved) == 2
    assert len(processed) == 5 and errors[0]["page_ids"] == ["D001-P00003"]


def test_resume_requests_only_the_unresolved_page():
    runtime = runtime_from_document(document(pages=6), "Ethiopia")
    previous = {"processed_page_ids": runtime.record.expected_page_ids[:5], "outputs": []}
    requests = []
    def runner(chunk):
        requests.append(chunk.primary_unit_ids)
        return output(chunk)
    _, processed, errors, _ = run_pages(runtime, runner, stage="actions", previous=previous,
        logger=PipelineAuditLogger(run_id="test"), serialize_chunk=lambda chunk: {"chunk_id": chunk.chunk_id})
    assert requests == [["D001-P00006"]] and len(processed) == 6 and not errors


def test_foreign_completion_does_not_count_as_screened():
    runtime = runtime_from_document(document(), "Ethiopia")
    def runner(chunk):
        result = output(chunk)
        result.completion.processed_page_ids = ["FOREIGN-PAGE"]
        return result
    saved, processed, errors, _ = run_pages(runtime, runner, stage="actions",
        logger=PipelineAuditLogger(run_id="test"), serialize_chunk=lambda chunk: {"chunk_id": chunk.chunk_id})
    assert not saved and not processed and errors


def test_table_pages_are_isolated_without_changing_page_coverage():
    runtime = runtime_from_document(document(pages=6), "Ethiopia")
    runtime.snapshot.units[2].metadata["tables"] = '[{"block_id":"TABLE"}]'
    chunks = build_policy_chunks("D001", runtime.snapshot.units)
    assert [c.primary_unit_ids for c in chunks] == [runtime.record.expected_page_ids[:2],
        runtime.record.expected_page_ids[2:3], runtime.record.expected_page_ids[3:]]
    assert chunks[1].context_before[0].unit_id == "D001-P00002"


def test_warnings_are_scoped_to_the_source_page(tmp_path):
    factory, _, _, _ = make_factory(tmp_path)
    # The factory fixture already has one warning; a different page's warnings must not spread.
    factory.pages["D001-P00001"]["extraction_warnings"] = ["This page only"]
    prepared = factory._prepare_input([], {"page_ids": ["D001-P00001"]})
    assert "This page only" in json.dumps(prepared)
    from policy_mapping_workflow.table_routing import page_warnings
    assert page_warnings({"page_number": 1, "metadata": {}},
        ["PDF p. 1: own warning", "PDF p. 2: unrelated", "Global document warning"]) == ["PDF p. 1: own warning"]


def table_source(destination):
    destination.mkdir(parents=True, exist_ok=True)
    pdf = fitz.open()
    first = pdf.new_page()
    first.insert_text((40, 50), ACTION + "\n" + TARGET)
    second = pdf.new_page()
    second.insert_text((40, 50), "The Ministry commits to measurement coverage targets.")
    second.insert_text((40, 95), "Indicator                    2025/6 plan")
    second.insert_text((40, 130), "Measurement coverage         17.7 percent")
    source_pdf = destination / "source.pdf"
    pdf.save(source_pdf)
    pdf.close()
    p1, p2 = page(1, ACTION + "\n" + TARGET), page(2, "The Ministry commits to measurement coverage targets.")
    def cell(row, column, text):
        return {"row": row, "column": column, "text": text, "row_span": 1,
                "column_span": 1, "is_header": row == 0, "bbox": None, "uncertainty_notes": []}
    table = {"row_count": 2, "column_count": 2, "uncertainty_notes": [], "cells": [
        cell(0, 0, "Indicator"), cell(0, 1, "2025/6 plan"),
        cell(1, 0, "Measurement coverage"), cell(1, 1, "177 percent")]}
    p2["blocks"].append(block("TABLE", "", number=2, order=1, table=table))
    return write_source(destination, content_document([p1, p2], total=2, pdf_bytes=source_pdf.read_bytes()), False)


class TableClient(ScriptedClient):
    reject_visual = False

    def create(self, **request):
        schema = request["text"]["format"]["name"]
        if schema in {"ChunkActionExtractionOutput", "ChunkTargetExtractionOutput"}:
            payload = _json_payload(request, "document_isolation")
            isolation = payload["document_isolation"]
            if isolation["assigned_page_ids"] == ["D001-P00002"]:
                self.recorder["requests"].append(deepcopy(request))
                value = {"completion": {"chunk_id": isolation["chunk_id"],
                    "assigned_page_ids": isolation["assigned_page_ids"],
                    "processed_page_ids": isolation["assigned_page_ids"],
                    "failed_or_unresolved_page_ids": [], "completion_status": "COMPLETE"},
                    "actions" if schema.startswith("ChunkAction") else "targets": [], "rejected_candidates": []}
                if schema.startswith("ChunkTarget"):
                    from schemas import ExtractedPolicyTargetDraft, Domain, TargetContext
                    target = ExtractedPolicyTargetDraft(domain=Domain.DATA,
                        target_description="Increase measurement coverage", target="Increase coverage to 17.7 percent",
                        target_numeric_value=17.7, units="percent", by_when="2025/2026",
                        target_context=TargetContext.ABSOLUTE_INCREASE_TARGET,
                        evidence_quote="Measurement coverage | 17.7 percent | 2025/6 plan",
                        page_or_section=payload["primary_units"][0]["locator"] + "; table TABLE, measurement row, plan column",
                        source_unit_ids=["D001-P00002"], atomic_measure="measurement coverage endpoint")
                    value["targets"] = [target.model_dump(mode="json")]
                    value["targets"][0]["by_when"] = "2025/6"
                response = FakeResponse(json.dumps(value))
                response.model = request["model"]
                return response
        if schema == "TableEvidenceAudit":
            self.recorder["requests"].append(deepcopy(request))
            payload = _json_payload(request, "candidates")
            response = FakeResponse(json.dumps({"decisions": [{"candidate_id": row["candidate_id"],
                "confirmed": not self.reject_visual, "exact_quote_visible": not self.reject_visual,
                "same_table_row_and_headings": not self.reject_visual,
                "values_units_and_full_period_confirmed": not self.reject_visual,
                "explanation": "Offline independent visual check"} for row in payload["candidates"]]}))
            response.model = request["model"]
            return response
        return super().create(**request)


def run_table_case(tmp_path, *, reject_visual=False):
    path = table_source(tmp_path / "source")
    run = controller.create_run([path], "Synthetic Country", output_root=tmp_path / "runs")
    recorder = _recorder()
    client = TableClient(recorder)
    client.reject_visual = reject_visual
    with patch("orchestrator.retrieve_roadmap_options", lambda **kwargs: [roadmap_by_number()["0A"]]), \
         patch("agents.action_matching_agent.retrieve_roadmap_options", lambda **kwargs: [roadmap_by_number()["0A"]]), \
         patch("agents.target_matching_agent.retrieve_roadmap_options", lambda **kwargs: [roadmap_by_number()["0A"]]):
        state = controller.execute_run(run, {"openai": OFFLINE_KEY},
            client_factory=lambda *_: client, stop_after="mapping" if reject_visual else None)
    return run, state, recorder


def test_table_image_reader_and_independent_audit_recover_correct_value_and_period(tmp_path):
    run, state, recorder = run_table_case(tmp_path)
    assert state["status"] in controller.SUCCESS
    table_requests = [
        request for request in recorder["requests"]
        if request["text"]["format"]["name"] in {"ChunkActionExtractionOutput", "ChunkTargetExtractionOutput"}
        and _json_payload(request, "document_isolation")["document_isolation"]["assigned_page_ids"] == ["D001-P00002"]
    ]
    assert len(table_requests) == 2
    assert all(request["model"] == "gpt-6-luna" for request in table_requests)
    assert all(request["reasoning"] == {"effort": "high"} for request in table_requests)
    for request in table_requests:
        assert any(part["type"] == "input_image" for message in request["input"] for part in message["content"])
        assert '"177 percent"' not in " ".join(part["text"] for message in request["input"]
            for part in message["content"] if part["type"] == "input_text")
    output = read_json(state["stages"]["export"]["output_path"])
    assert output["result"]["audit_report"]["complete_export"] is True
    rows = output["result"]["policy_targets"]
    assert any(row["target_numeric_value"] == 17.7 and row["by_when"] == "2025/2026" for row in rows)
    frozen = read_json(state["documents"][0]["content_path"])
    assert frozen["pages"][1]["blocks"][1]["table"]["cells"][-1]["text"] == "177 percent"
    calls = [read_json(p) for p in (run / "calls").glob("*.json")]
    assert any(call.get("field_normalizations", []) for call in calls)
    assert any(call["schema_name"] == "TableEvidenceAudit" and call["agent"] == "adversarial_validation" for call in calls)
    assert validate_system_log_workbook(run / "logbook.xlsx")["agent_calls"] == len(calls)


def test_rejected_visual_evidence_cannot_become_a_validated_candidate(tmp_path):
    run, state, _ = run_table_case(tmp_path, reject_visual=True)
    evidence = read_json(state["stages"]["evidence"]["output_path"])["documents"][0]["extraction"]
    assert all(target["target_numeric_value"] != 17.7 for target in evidence["targets"])
    assert any(decision["candidate_id"] == "D001-T00002" and decision["error_codes"]
               for decision in evidence["extraction_decisions"])


def test_visual_proof_is_bound_to_the_saved_request_and_image(tmp_path):
    from policy_mapping_workflow.bridge import load_extraction
    run, state, _ = run_table_case(tmp_path)
    extraction = load_extraction(read_json(state["stages"]["evidence"]["output_path"])["documents"][0]["extraction"])
    candidate = next(target for target in extraction.targets if target.target_numeric_value == 17.7)
    assert visual_proof(candidate, extraction.runtime.unit_lookup) is True
    unit = extraction.runtime.unit_lookup[candidate.source_unit_ids[0]]
    proofs = json.loads(unit.metadata["visual_evidence_proofs"])
    proofs[0]["receipt"]["input_sha256"] = "forged receipt"
    unit.metadata["visual_evidence_proofs"] = json.dumps(proofs)
    assert visual_proof(candidate, extraction.runtime.unit_lookup) is False


def test_changed_table_pixels_are_rejected_before_a_request(tmp_path):
    factory, client, _, parameters = make_factory(tmp_path, [FakeResponse()])
    path = tmp_path / "source.png"
    path.write_bytes(b"original pixels")
    factory.settings["table_reader"] = {"enabled": True, **parameters, "model": "gpt-6-sol"}
    factory.pages["D001-P00001"].update(image_path=str(path), metadata={
        "tables": '[{"block_id":"TABLE"}]', "table_image_sha256": digest(path.read_bytes())})
    path.write_bytes(b"changed pixels")
    with pytest.raises(ValueError, match="image changed"):
        call(factory, parameters)
    assert not client.requests


def test_table_without_source_image_never_silently_uses_flattened_text(tmp_path):
    factory, client, _, parameters = make_factory(tmp_path, [FakeResponse()])
    factory.settings["table_reader"] = {"enabled": True, **parameters, "model": "gpt-6-sol"}
    factory.pages["D001-P00001"]["metadata"]["tables"] = '[{"block_id":"TABLE"}]'
    with pytest.raises(ValueError, match="image unavailable"):
        call(factory, parameters)
    assert not client.requests


def test_all_failed_stages_are_failed_and_downstream_agents_are_blocked(tmp_path, monkeypatch):
    source = write_source(tmp_path / "source", content_document(), False)
    directory = controller.create_run([source], "Synthetic Country", output_root=tmp_path / "runs")
    class FailedBridge:
        stages = []
        def run(self, stage, inputs, context):
            self.stages.append(stage)
            if stage == "export":
                return {"partial": True, "summary": {"unreadable_or_unresolved": 1}}
            return {"partial": True, "summary": {"documents": 1, "completed": 0, "failed": 1},
                    "documents": [{"source_id": "D001", "status": "failed", "error": "Offline failure"}]}
    bridge = FailedBridge()
    state = controller.execute_run(directory, bridge=bridge)
    assert state["status"] == "failed"
    assert bridge.stages == ["actions", "targets", "export"]
    assert all(state["stages"][stage]["status"] == "blocked" for stage in ("evidence", "mapping", "closure"))
    assert state["stages"]["actions"]["status"] == "failed"
    assert state["stages"]["export"]["status"] == "completed_with_warnings"
