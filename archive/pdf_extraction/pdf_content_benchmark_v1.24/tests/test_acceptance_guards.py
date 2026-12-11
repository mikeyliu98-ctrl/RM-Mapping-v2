"""Source audits and useful partial proposals must survive acceptance/reload."""

from copy import deepcopy
import json
from pathlib import Path

import pytest

from pdf_content_benchmark.audit import audit_page
from pdf_content_benchmark.config import ModelParameters, PreparationConfiguration
from pdf_content_benchmark.storage import atomic_json, digest
from pdf_content_benchmark.two_pass import (
    ACCEPTANCE_VALIDATION_VERSION, VERIFICATION_PROMPT_VERSION, PageVerification,
    _automatic_acceptance_issues, assemble_run, load_workflow,
    recover_saved_verification_proposal, run_two_pass, save_workflow, select_page,
    verify_pages,
)
from .conftest import FakeClient, FakeResponse, page


@pytest.fixture
def guarded_pair(tmp_path, pdf_bytes, entry):
    return run_two_pass(pdf_bytes=pdf_bytes, filename="fixture.pdf", entry=entry,
        parameters=ModelParameters(reasoning_effort="low", attempts=1),
        verification_parameters=ModelParameters(reasoning_effort="medium", attempts=1),
        pdf_configuration=PreparationConfiguration(ocr=False, send_detail_crops=False),
        output_root=tmp_path, auto_verify=False, max_verification_rounds=2,
        client_factory=lambda key, params: FakeClient())


class CorrectionClient(FakeClient):
    def __init__(self, *, omit_body=False, partial=False, uncertainties=None, decision="corrected"):
        super().__init__()
        self.omit_body = omit_body
        self.partial = partial
        self.uncertainties = uncertainties or []
        self.decision = decision

    def create(self, **payload):
        self.requests.append(payload)
        metadata = json.loads(payload["input"][0]["content"][0]["text"])
        number = metadata["assigned_pdf_page_number"]
        text = metadata["native_text"].splitlines()[0] if self.omit_body else metadata["native_text"]
        correction = page(text, number=number, status="partial" if self.partial else "complete")
        evidence = [metadata["known_regions"][0]["region_id"]]
        value = {"pdf_page_number": number, "decision": self.decision,
            "reason": "Useful source-supported proposal", "source_evidence": evidence,
            "remaining_uncertainties": self.uncertainties,
            "corrected_page": correction if self.decision == "corrected" else None}
        return FakeResponse(value, payload["model"])


def test_complete_correction_with_native_omission_remains_a_draft(guarded_pair):
    verify_pages(guarded_pair, [2], client_factory=lambda key, params: CorrectionClient(omit_body=True))
    state = guarded_pair["workflow"]
    record = state["verifications"][0]
    assert record["decision"]["decision"] == "corrected"
    assert record["source_audit"]["review_priority"] == "high"
    assert "native_text_disagreement" in record["source_audit"]["flags"]
    assert any("High-priority source" in item for item in record["acceptance_blocked"])
    assert record["status"] == "unresolved" and not state["selections"]["2"]["accepted"]
    assert state["selections"]["2"]["candidate_id"] == "V0001"
    assert state["assembly"]["document"]["pages"][1] == state["candidates"]["V0001"]["pages"][0]
    assert state["assembly"]["unresolved_pages"] == [2]


@pytest.mark.parametrize("decision", ["accept_a", "accept_b"])
def test_accept_a_b_are_audited_and_native_disagreement_blocks_acceptance(guarded_pair, monkeypatch, decision):
    import pdf_content_benchmark.two_pass as module
    actual_audit = module.audit_page
    def audit_with_missing_native(page_value, prepared, policy_diagnostics=None):
        result = actual_audit(page_value, prepared, policy_diagnostics)
        result["flags"] = ["native_text_disagreement"]
        result["review_priority"] = "high"
        return result
    monkeypatch.setattr(module, "audit_page", audit_with_missing_native)
    verify_pages(guarded_pair, [2], client_factory=lambda key, params: CorrectionClient(decision=decision))
    record = guarded_pair["workflow"]["verifications"][0]
    assert record["source_audit"]["flags"] == ["native_text_disagreement"]
    assert record["status"] == "unresolved"
    assert not guarded_pair["workflow"]["selections"]["2"]["accepted"]


def test_ocr_only_advisories_do_not_block_a_clean_page():
    result = _automatic_acceptance_issues(page(), {
        "flags": ["ocr_text_disagreement"], "review_priority": "low"})
    assert result == []
    result = _automatic_acceptance_issues(page(), {
        "flags": ["column_order_disagreement", "ocr_text_disagreement"], "review_priority": "high"})
    assert len(result) == 1 and "column_order_disagreement" in result[0]
    assert "ocr_text_disagreement" not in result[0]


def test_partial_correction_with_uncertainty_is_retained_not_rejected(guarded_pair):
    verify_pages(guarded_pair, [2], client_factory=lambda key, params: CorrectionClient(
        partial=True, uncertainties=["Photo label cannot yet be read"]))
    state = guarded_pair["workflow"]
    record = state["verifications"][0]
    assert record["calls"][0]["schema_valid"] and record["calls"][0]["status"] == "succeeded"
    assert record["decision"]["remaining_uncertainties"] == ["Photo label cannot yet be read"]
    correction = state["candidates"]["V0001"]["pages"][0]
    assert correction["status"] == "partial"
    assert "Verification uncertainty: Photo label cannot yet be read" in correction["uncertainty_notes"]
    assert record["status"] == "unresolved" and record["acceptance_blocked"]
    assert not state["selections"]["2"]["accepted"]
    assert state["assembly"]["document"]["pages"][1] == correction
    assert load_workflow(guarded_pair["directory"])["workflow"]["candidates"]["V0001"] == state["candidates"]["V0001"]


def test_remaining_uncertainties_prevent_complete_proposal_becoming_accepted(guarded_pair):
    verify_pages(guarded_pair, [2], client_factory=lambda key, params: CorrectionClient(
        uncertainties=["One label still uncertain"]))
    state = guarded_pair["workflow"]
    assert state["candidates"]["V0001"]["pages"][0]["status"] == "partial"
    assert not state["selections"]["2"]["accepted"]
    assert any("Verifier retains unresolved uncertainty" in item for item in state["verifications"][0]["acceptance_blocked"])


@pytest.mark.parametrize("decision", ["accept_a", "accept_b"])
def test_acceptance_still_requires_no_remaining_uncertainties(decision):
    with pytest.raises(ValueError, match="no unresolved"):
        PageVerification(pdf_page_number=1, decision=decision, reason="Check",
                         source_evidence=["N00001"], remaining_uncertainties=["Unknown label"], corrected_page=None)
    with pytest.raises(ValueError, match="explicit source evidence"):
        PageVerification(pdf_page_number=1, decision="corrected", reason="Check",
                         source_evidence=[], remaining_uncertainties=["Unknown label"], corrected_page=page(status="partial"))


def test_reloading_old_automatic_acceptance_downgrades_without_rewriting_history(guarded_pair):
    verify_pages(guarded_pair, [2], client_factory=lambda key, params: CorrectionClient(omit_body=True))
    directory = Path(guarded_pair["directory"])
    state = guarded_pair["workflow"]
    # Simulate a historical v1 automatic acceptance that did not use its audit.
    state["selections"]["2"]["accepted"] = True
    state["selections"]["2"]["reason"] = "Original v1 source-check decision"
    historical_record = deepcopy(state["verifications"][0])
    historical_record["status"] = "accepted"
    historical_record["prompt_version"] = "source-page-verification-v1"
    state["verifications"][0] = historical_record
    atomic_json(directory / "verification/V0001.json", historical_record)
    atomic_json(directory / "workflow.json", state)
    original_files = {p: digest(p.read_bytes()) for p in directory.rglob("*") if p.is_file()}
    reloaded = load_workflow(directory)
    assert reloaded["workflow"]["verifications"][0] == historical_record
    assert not reloaded["workflow"]["selections"]["2"]["accepted"]
    assert reloaded["workflow"]["status"] == "draft"
    entry = reloaded["workflow"]["acceptance_validation"][-1]
    assert entry["version"] == ACCEPTANCE_VALIDATION_VERSION
    assert entry["original_selection"]["accepted"]
    assert entry["original_verification_id"] == "V0001"
    assert entry["new_api_calls"] == 0 and entry["historical_verifier_record_preserved"]
    assert all(digest(path.read_bytes()) == before for path, before in original_files.items())
    # Persisting only the separate workflow decision log keeps historical API
    # records/calls/raw run unchanged and repeated reload does not duplicate logs.
    save_workflow(reloaded)
    once = len(reloaded["workflow"]["acceptance_validation"])
    again = load_workflow(directory)
    assert len(again["workflow"]["acceptance_validation"]) == once
    assert json.loads((directory / "verification/V0001.json").read_text()) == historical_record
    assert digest((directory / "run.json").read_bytes()) == original_files[directory / "run.json"]


def test_clean_automatic_acceptance_and_explicit_human_selection_survive_load(guarded_pair):
    loaded = load_workflow(guarded_pair["directory"])
    assert loaded["workflow"]["status"] == "accepted"
    assert not loaded["workflow"].get("acceptance_validation")
    verify_pages(loaded, [2], client_factory=lambda key, params: CorrectionClient(omit_body=True))
    select_page(loaded, 2, "V0001", True, "Human explicitly retained this incomplete draft", verification="human")
    loaded_again = load_workflow(loaded["directory"])
    assert loaded_again["workflow"]["selections"]["2"]["accepted"]
    assert loaded_again["workflow"]["selections"]["2"]["verification"] == "human"


def test_old_prompt_version_cannot_silently_resume_using_current_prompt(guarded_pair):
    state = guarded_pair["workflow"]
    state["configuration"]["verification_prompt_version"] = "source-page-verification-v1"
    before = deepcopy(state)
    with pytest.raises(ValueError, match="do not resume with a changed prompt"):
        verify_pages(guarded_pair, [2], client_factory=lambda key, params: pytest.fail("No API client may be created"))
    assert state == before
    assert VERIFICATION_PROMPT_VERSION == "source-page-verification-v3"


def test_verifier_prompt_is_frozen_and_hash_checked(guarded_pair):
    state = guarded_pair["workflow"]
    state["configuration"]["verification_prompt_text"] += " Changed locally"
    with pytest.raises(ValueError, match="verification prompt hash mismatch"):
        verify_pages(guarded_pair, [2], client_factory=lambda key, params: pytest.fail("No API client may be created"))


def failed_v1_partial_record(run, *, uncertainties=None):
    directory = Path(run["directory"])
    number = 2
    manifest = run["input_manifest"][number - 1]
    prepared = json.loads((directory / "pdf/pages/00002.json").read_text())
    value = {"pdf_page_number": number, "decision": "corrected", "reason": "Useful partial correction",
             "source_evidence": [prepared["source_regions"][0]["region_id"]],
             "remaining_uncertainties": uncertainties or ["Small image label remains uncertain"],
             "corrected_page": page(prepared["native_text"], number=number, status="partial")}
    shared = json.loads((directory / manifest["input_file"]).read_text())
    verifier_input = {"instructions": "Original frozen verifier v1 instructions", "input": deepcopy(shared["input"]), "schema": {}}
    input_hash = digest(verifier_input)
    atomic_json(directory / "verification/inputs" / f"{input_hash}.json", verifier_input)
    call = {"call_id": "saved-00001", "case_id": "V0001", "status": "failed", "error_category": "invalid_response",
            "error": "v1 rejected remaining uncertainties", "output_text": json.dumps(value),
            "input_sha256": input_hash, "input_file": f"inputs/{input_hash}.json",
            "instructions_sha256": digest(verifier_input["instructions"].encode()), "page_ids": ["P00002"],
            "usage": {"input_tokens": 100, "output_tokens": 50}}
    record = {"verification_id": "V0001", "pdf_page_number": number, "status": "failed", "calls": [call],
              "original_input_sha256": manifest["input_sha256"], "prompt_version": "source-page-verification-v1",
              "decision": None, "errors": [{"category": "invalid_response", "message": call["error"]}]}
    atomic_json(directory / "verification/calls" / digest("V0001")[:16] / f"{call['call_id']}.json", call)
    atomic_json(directory / "verification/V0001.json", record)
    run["workflow"]["verifications"] = [record]
    return record


def test_ambiguous_saved_selection_page_keys_are_rejected(guarded_pair):
    state = guarded_pair["workflow"]
    state["selections"]["02"] = deepcopy(state["selections"]["2"])
    with pytest.raises(ValueError, match="canonical actual PDF page"):
        assemble_run(guarded_pair)


def test_failed_v1_partial_proposal_is_recovered_read_only_as_unaccepted_draft(guarded_pair):
    record = failed_v1_partial_record(guarded_pair)
    directory = Path(guarded_pair["directory"])
    state_before = deepcopy(guarded_pair)
    original_files = {p: digest(p.read_bytes()) for p in directory.rglob("*") if p.is_file()}
    recovered = recover_saved_verification_proposal(guarded_pair, "V0001")
    assert recovered["status"] == "draft" and recovered["accepted"] is False
    assert recovered["candidate_sha256"] == digest(recovered["candidate_document"])
    candidate = recovered["candidate_document"]["pages"][0]
    assert candidate["status"] == "partial"
    original_proposal = json.loads(record["calls"][0]["output_text"])["corrected_page"]
    assert candidate["blocks"][0]["text"] == original_proposal["blocks"][0]["text"]
    assert "Verification uncertainty: Small image label remains uncertain" in candidate["uncertainty_notes"]
    assert recovered["acceptance_blocked"]
    assert recovered["provenance"]["source_call_id"] == "saved-00001"
    assert recovered["provenance"]["original_prompt_version"] == "source-page-verification-v1"
    assert recovered["provenance"]["new_api_calls"] == 0
    assert recovered["provenance"]["source_call_sha256"] == original_files[
        directory / "verification/calls" / digest("V0001")[:16] / "saved-00001.json"]
    assert guarded_pair == state_before
    assert all(digest(path.read_bytes()) == before for path, before in original_files.items())


def test_recovery_rejects_wrong_source_evidence_and_changed_call_files(guarded_pair):
    record = failed_v1_partial_record(guarded_pair)
    directory = Path(guarded_pair["directory"])
    call_path = directory / "verification/calls" / digest("V0001")[:16] / "saved-00001.json"
    value = json.loads(record["calls"][0]["output_text"])
    value["source_evidence"] = ["invented-region"]
    record["calls"][0]["output_text"] = json.dumps(value)
    atomic_json(directory / "verification/V0001.json", record)
    atomic_json(call_path, record["calls"][0])
    with pytest.raises(ValueError, match="valid source-supported"):
        recover_saved_verification_proposal(guarded_pair, "V0001")
    failed_v1_partial_record(guarded_pair)
    changed = json.loads(call_path.read_text()); changed["error"] = "Changed original"
    atomic_json(call_path, changed)
    with pytest.raises(ValueError, match="saved call differs"):
        recover_saved_verification_proposal(guarded_pair, "V0001")


def test_actual_saved_page_40_source_typo_is_a_high_priority_guard():
    directory = Path(__file__).resolve().parents[1] / "outputs/2026-10-07_16-10-28_gpt-6-luna"
    if not directory.is_dir():
        pytest.skip("Actual saved source is not included in this checkout")
    run = json.loads((directory / "run.json").read_text())
    low = next(model for model in run["models"] if model["case_id"] == "C0002")
    agenda = deepcopy(next(p for p in low["document"]["pages"] if p["pdf_page_number"] == 40))
    prepared = json.loads((directory / "pdf/pages/00040.json").read_text())
    for content in agenda["blocks"]:
        if content["table"]:
            for cell in content["table"]["cells"]:
                if cell["text"] == "Cofee break":
                    cell["text"] = "Coffee break"
    audit = audit_page(agenda, prepared)
    assert audit["review_priority"] == "high" and "native_text_disagreement" in audit["flags"]
    assert any(word["text"] == "Cofee" for word in audit["native_text_agreement"]["missing_words"])
    assert any("High-priority" in issue for issue in _automatic_acceptance_issues(agenda, audit))
