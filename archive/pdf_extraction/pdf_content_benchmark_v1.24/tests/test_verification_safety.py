"""Source verification must not silently accept unresolved extraction content."""

from copy import deepcopy
import json
from pathlib import Path

import pytest

from pdf_content_benchmark.config import ModelParameters
from pdf_content_benchmark.storage import atomic_json, digest
from pdf_content_benchmark.two_pass import load_workflow, run_two_pass, select_page, verify_pages
from .conftest import FakeClient, FakeResponse, block, page


def _decision(metadata, decision="accept_a", corrected_page=None):
    return {
        "pdf_page_number": metadata["assigned_pdf_page_number"],
        "decision": decision,
        "reason": "The supplied source region supports this transcription.",
        "source_evidence": [metadata["known_regions"][0]["region_id"]],
        "remaining_uncertainties": [],
        "corrected_page": corrected_page,
    }


def _workflow(tmp_path, pdf_bytes, entry, *, status="partial", verifier=None):
    clients = []

    class OfflineClient(FakeClient):
        def create(self, **payload):
            self.requests.append(payload)
            metadata = json.loads(payload["input"][0]["content"][0]["text"])
            if payload["text"]["format"]["name"] == "PageVerification":
                value = verifier(metadata) if verifier else _decision(metadata)
            else:
                value = page(metadata["native_text"], number=metadata["assigned_pdf_page_number"],
                    status=status, uncertainty_notes=[] if status == "complete" else ["Footnote is unreadable"])
            return FakeResponse(value, payload["model"])

    def factory(key, parameters):
        client = OfflineClient()
        clients.append(client)
        return client

    run = run_two_pass(pdf_bytes=pdf_bytes, filename="offline.pdf", entry=entry,
        parameters=ModelParameters(reasoning_effort="low", attempts=1), verification_entry=entry,
        verification_parameters=ModelParameters(reasoning_effort="medium", attempts=1),
        client_factory=factory, output_root=tmp_path, auto_verify=False)
    return run, factory, clients


def _raw_hashes(run):
    directory = Path(run["directory"])
    paths = [directory / "run.json", *directory.glob("C*.json"), *directory.glob("models/*.json")]
    return {str(path.relative_to(directory)): digest(path.read_bytes()) for path in paths}


@pytest.mark.parametrize("decision", ["accept_a", "accept_b"])
@pytest.mark.parametrize("status", ["partial", "unreadable", "failed"])
def test_verifier_cannot_accept_unresolved_raw_candidate(tmp_path, pdf_bytes, entry, decision, status):
    run, factory, _ = _workflow(tmp_path, pdf_bytes, entry, status=status,
        verifier=lambda metadata: _decision(metadata, decision))
    raw_hashes = _raw_hashes(run)
    raw_models = deepcopy(run["models"])
    verify_pages(run, [1], client_factory=factory)
    state = run["workflow"]
    assert state["verifications"][0]["status"] in {"failed", "unresolved"}
    assert 1 in state["assembly"]["unresolved_pages"]
    assert state["assembly"]["manifest"]["pages"][0]["accepted"] is False
    assert _raw_hashes(run) == raw_hashes
    assert run["models"] == raw_models


def test_grounding_incomplete_correction_table_keeps_page_unresolved(tmp_path, pdf_bytes, entry):
    def verifier(metadata):
        number = metadata["assigned_pdf_page_number"]
        incomplete = {"row_count": 2, "column_count": 2, "uncertainty_notes": [], "cells": [
            {"row": 0, "column": 0, "text": "Visible table heading", "row_span": 1,
             "column_span": 2, "is_header": True, "bbox": None, "uncertainty_notes": []}]}
        corrected = page(number=number, blocks=[block("", number=number, block_id="T1",
            block_type="table", table=incomplete)])
        return _decision(metadata, "corrected", corrected)

    run, factory, _ = _workflow(tmp_path, pdf_bytes, entry, verifier=verifier)
    raw_hashes = _raw_hashes(run)
    verify_pages(run, [1], client_factory=factory)
    state = run["workflow"]
    assert state["verifications"][0]["status"] in {"failed", "unresolved"}
    assert 1 in state["assembly"]["unresolved_pages"]
    assert state["assembly"]["manifest"]["pages"][0]["accepted"] is False
    assert state["verifications"][0]["calls"][0]["parsed_response"]["corrected_page"]["status"] == "complete"
    assert _raw_hashes(run) == raw_hashes


def test_corrected_table_cell_uncertainty_cannot_be_accepted(tmp_path, pdf_bytes, entry):
    def verifier(metadata):
        number = metadata["assigned_pdf_page_number"]
        uncertain_table = {"row_count": 1, "column_count": 1, "uncertainty_notes": [], "cells": [
            {"row": 0, "column": 0, "text": "12?", "row_span": 1, "column_span": 1,
             "is_header": False, "bbox": None, "uncertainty_notes": ["Final digit unreadable"]}]}
        corrected = page(number=number, blocks=[block("", number=number, block_id="T1",
            block_type="table", table=uncertain_table)])
        return _decision(metadata, "corrected", corrected)

    run, factory, _ = _workflow(tmp_path, pdf_bytes, entry, verifier=verifier)
    verify_pages(run, [1], client_factory=factory)
    assert 1 in run["workflow"]["assembly"]["unresolved_pages"]
    assert run["workflow"]["verifications"][0]["status"] in {"failed", "unresolved"}


def test_explicit_human_partial_acceptance_preserves_uncertainty_and_page_hash(tmp_path, pdf_bytes, entry):
    run, _, _ = _workflow(tmp_path, pdf_bytes, entry)
    before = deepcopy(run["workflow"]["candidates"]["C0001"]["pages"][0])
    select_page(run, 1, "C0001", True, "Human accepts available transcription with the footnote explicitly unresolved")
    assembly = run["workflow"]["assembly"]
    lineage = assembly["manifest"]["pages"][0]
    assert lineage["accepted"] and lineage["verification"] == "human"
    assert assembly["document"]["pages"][0] == before
    assert assembly["document"]["pages"][0]["status"] == "partial"
    assert assembly["document"]["pages"][0]["uncertainty_notes"] == ["Footnote is unreadable"]
    assert lineage["source_page_sha256"] == lineage["assembled_page_sha256"] == digest(before)


def test_transport_failure_does_not_stop_other_page_verification(tmp_path, pdf_bytes, entry):
    def verifier(metadata):
        number = metadata["assigned_pdf_page_number"]
        if number == 1:
            raise TimeoutError("Offline simulated transport timeout")
        corrected = page(metadata["native_text"], number=number)
        return _decision(metadata, "corrected", corrected)

    run, factory, clients = _workflow(tmp_path, pdf_bytes, entry, verifier=verifier)
    raw_hashes = _raw_hashes(run)
    extraction_client_count = len(clients)
    verify_pages(run, [1, 2], client_factory=factory)
    records = run["workflow"]["verifications"]
    assert [record["status"] for record in records] == ["failed", "accepted"]
    assert 1 in run["workflow"]["assembly"]["unresolved_pages"]
    assert 2 not in run["workflow"]["assembly"]["unresolved_pages"]
    verifier_clients = clients[extraction_client_count:]
    requests = [request for client in verifier_clients for request in client.requests]
    assert len(requests) == 2
    assert sorted(json.loads(request["input"][0]["content"][0]["text"])["assigned_pdf_page_number"]
                  for request in requests) == [1, 2]
    assert all(client.closed for client in verifier_clients)
    assert _raw_hashes(run) == raw_hashes
    with pytest.raises(ValueError, match="round limit"):
        verify_pages(run, [1], client_factory=factory)


def test_unavailable_source_evidence_cannot_accept_a_complete_page(tmp_path, pdf_bytes, entry):
    def verifier(metadata):
        value = _decision(metadata)
        value["source_evidence"] = ["not-a-transmitted-source-region"]
        return value

    run, factory, _ = _workflow(tmp_path, pdf_bytes, entry, status="complete", verifier=verifier)
    verify_pages(run, [1], client_factory=factory)
    assert run["workflow"]["verifications"][0]["status"] == "failed"
    assert 1 in run["workflow"]["assembly"]["unresolved_pages"]


def test_changed_frozen_page_input_is_detected_before_a_verification_call(tmp_path, pdf_bytes, entry):
    run, factory, clients = _workflow(tmp_path, pdf_bytes, entry, status="complete")
    source_input = Path(run["directory"]) / run["input_manifest"][0]["input_file"]
    value = json.loads(source_input.read_text())
    value["instructions"] += " Changed frozen prompt"
    source_input.write_text(json.dumps(value))
    verify_pages(run, [1], client_factory=factory)
    assert not clients[-1].requests
    record = run["workflow"]["verifications"][0]
    assert record["status"] == "failed"
    assert any("hash mismatch" in error["message"] for error in record["errors"])
    assert 1 in run["workflow"]["assembly"]["unresolved_pages"]


def test_raw_candidate_tampering_is_rejected_before_resume_and_assembly(tmp_path, pdf_bytes, entry):
    run, factory, clients = _workflow(tmp_path, pdf_bytes, entry)
    raw_hashes = _raw_hashes(run)
    before_clients = len(clients)
    run["workflow"]["candidates"]["C0001"]["pages"][0]["blocks"][0]["text"] += " Invented addition"
    with pytest.raises(ValueError, match="frozen source record"):
        verify_pages(run, [1], client_factory=factory)
    assert len(clients) == before_clients
    assert not run["workflow"]["verifications"]
    atomic_json(Path(run["directory"]) / "workflow.json", run["workflow"])
    with pytest.raises(ValueError, match="frozen source record"):
        load_workflow(run["directory"])
    assert _raw_hashes(run) == raw_hashes


def test_verified_correction_tampering_is_rejected_against_its_saved_record(tmp_path, pdf_bytes, entry):
    def verifier(metadata):
        corrected = page(metadata["native_text"], number=metadata["assigned_pdf_page_number"])
        return _decision(metadata, "corrected", corrected)

    run, factory, _ = _workflow(tmp_path, pdf_bytes, entry, verifier=verifier)
    verify_pages(run, [1], client_factory=factory)
    state = run["workflow"]
    candidate_id = state["selections"]["1"]["candidate_id"]
    assert candidate_id not in state["raw_case_ids"]
    state["candidates"][candidate_id]["pages"][0]["blocks"][0]["text"] += " Invented correction"
    atomic_json(Path(run["directory"]) / "workflow.json", state)
    with pytest.raises(ValueError, match="frozen source record"):
        load_workflow(run["directory"])
