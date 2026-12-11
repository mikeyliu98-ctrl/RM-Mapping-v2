"""Offline source rechecks must not rewrite or waive successful API evidence."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from pdf_content_benchmark.config import PreparationConfiguration
from pdf_content_benchmark.storage import atomic_json, digest
from pdf_content_benchmark.two_pass import run_two_pass, save_workflow, verify_pages, load_workflow
from pdf_content_benchmark.validation import recheck_corrected_source as helper
from .conftest import FakeClient
from .test_two_pass import VerificationClient


@pytest.fixture
def saved(tmp_path, pdf_bytes, entry):
    run = run_two_pass(pdf_bytes=pdf_bytes, filename="fixture.pdf", entry=entry,
        pdf_configuration=PreparationConfiguration(ocr=False, visual_ocr=False, content_rules_version=2,
                                                  send_detail_crops=False),
        output_root=tmp_path/"source", auto_verify=False, client_factory=lambda *_:FakeClient())
    verify_pages(run,[2],client_factory=lambda *_:VerificationClient())
    source=Path(run["directory"])
    record=run["workflow"]["verifications"][0]
    assert record["status"] == "accepted"
    record["status"]="unresolved"
    record["source_audit"].update(flags=["obsolete_source_proof"],review_priority="high",requires_review=True)
    record["acceptance_blocked"]=["High-priority source discrepancies require review: obsolete_source_proof"]
    run["workflow"]["selections"]["2"]["accepted"]=False
    atomic_json(source/"verification"/f"{record['verification_id']}.json",record)
    save_workflow(run)
    calls=[c for m in run["models"] for c in m["calls"]]+record["calls"]
    atomic_json(source/"smoke-report.json",{"completed_at":"offline-fixture", "scope_pdf_pages":[1,2,3],
        "raw_run_unchanged":True,"source_artifacts_unchanged":True,
        "raw_run_sha256":digest((source/"run.json").read_bytes()),
        "model_requests":{"primary":6,"verification":1,"total":len(calls),"maximum":9},
        "unresolved_selected_pages":[2]})
    return source


def load(source):
    run=helper.read(source/"run.json")
    return {**run,"directory":str(source),"workflow":helper.read(source/"workflow.json")}


def change_output(source, change):
    run=load(source);record=run["workflow"]["verifications"][0];call=record["calls"][0]
    parsed=deepcopy(call["parsed_response"]);change(parsed)
    call["parsed_response"]=parsed;call["output_text"]=json.dumps(parsed);record["decision"]=parsed
    atomic_json(source/"verification/calls"/digest(record["verification_id"])[:16]/f"{call['call_id']}.json",call)
    atomic_json(source/"verification"/f"{record['verification_id']}.json",record)
    atomic_json(source/"workflow.json",run["workflow"])


def test_snapshot_promotes_only_after_all_guards_and_preserves_original_history(saved,tmp_path,monkeypatch):
    import openai
    monkeypatch.setattr(openai,"OpenAI",lambda **_:pytest.fail("No API client allowed"))
    before=helper.file_hashes(saved)
    report=helper.recheck_corrected_proposal(saved,2,output_root=tmp_path/"copies")
    child=Path(report["directory"])
    assert report["accepted_rechecked_pages"]==[2] and report["new_api_calls"]==0
    assert not report["unresolved_selected_pages"] and not report["human_reviewed"]
    assert helper.file_hashes(saved)==before
    original=helper.read(saved/"workflow.json");updated=helper.read(child/"workflow.json")
    assert updated["verifications"]==original["verifications"]
    assert updated["verifications"][0]["status"]=="unresolved"
    assert updated["candidates"]==original["candidates"]
    assert updated["selections"]["2"]["accepted"]
    assert load_workflow(child)["workflow"]["selections"]["2"]["accepted"]
    assert digest((child/"workflow.json").read_bytes())==report["rechecked_workflow_sha256"]
    assert (child/"source-recheck-archive/smoke-report.json").read_bytes()==(saved/"smoke-report.json").read_bytes()
    assert helper.read(child/"smoke-report.json")["kind"]=="offline-source-rechecked-selected-page-smoke"
    assert (child/"run.json").read_bytes()==(saved/"run.json").read_bytes()


@pytest.mark.parametrize("guard",["scope","chart"])
def test_scope_or_prior_chart_guard_still_blocks_and_cannot_be_waived(saved,tmp_path,monkeypatch,guard):
    if guard=="scope":
        def blocked(run,number,prepared,audit):
            audit.update(flags=["picture_scope_consensus_unresolved"],review_priority="high",requires_review=True)
            return [{"flag":"picture_scope_consensus_unresolved","message":"Independent raw scope is unresolved"}]
        monkeypatch.setattr(helper,"_audit_picture_scope_consensus",blocked)
    else:
        def blocked(page,prepared,prior):
            assert len(prior)==2
            return [{"flag":"chart_printed_metric_unresolved","message":"Prior chart table would regress"}]
        monkeypatch.setattr(helper,"chart_contract_issues",blocked)
    report=helper.recheck_corrected_proposal(saved,2,output_root=tmp_path/"blocked")
    assert report["accepted_rechecked_pages"]==[] and 2 in report["unresolved_selected_pages"]
    assert report["source_recheck_decisions"][0]["acceptance_blocked"]


@pytest.mark.parametrize("change,match",[
    (lambda p:p["remaining_uncertainties"].append("Unreadable source"),"remaining uncertainties"),
    (lambda p:p["source_evidence"].append("fabricated-region"),"unavailable source evidence"),
    (lambda p:p["corrected_page"]["blocks"][0].update(text="New invented source text"),"change the stored corrected candidate"),
])
def test_original_uncertainty_bad_evidence_or_candidate_changes_refused(saved,change,match):
    change_output(saved,change)
    with pytest.raises(ValueError,match=match):helper.evaluate_saved_corrected(load(saved),2)


def test_changed_frozen_source_image_is_refused(saved):
    run=load(saved);manifest=next(m for m in run["input_manifest"] if m["pdf_page_number"]==2)
    prepared=helper.read(saved/"pdf/pages/00002.json")
    (saved/prepared["source_images"][0]["ref"]).write_bytes(b"changed pixels")
    with pytest.raises(ValueError,match="source image hash mismatch"):
        helper.evaluate_saved_corrected(run,2)


def test_success_schema_and_source_only_block_requirements_are_strict(saved):
    run=load(saved);record=run["workflow"]["verifications"][0]
    record["acceptance_blocked"].append("Verifier retains unresolved uncertainty")
    with pytest.raises(ValueError,match="source-proof acceptance block"):
        helper.evaluate_saved_corrected(run,2)


def test_requires_completed_receipt_before_creating_snapshot(tmp_path):
    with pytest.raises(ValueError,match="completed full or smoke"):
        helper.recheck_corrected_proposal(tmp_path,1,output_root=tmp_path/"new")
    assert not (tmp_path/"new").exists()
