"""Evidence bookkeeping must never fabricate transmission or source approval."""

from copy import deepcopy
import json
from pathlib import Path

import pytest

from pdf_content_benchmark.config import ModelParameters, PreparationConfiguration
from pdf_content_benchmark.evidence import build_evidence_allowlist, resolve_source_evidence
from pdf_content_benchmark.storage import atomic_json, digest
from pdf_content_benchmark.two_pass import (
    _automatic_acceptance_issues, load_workflow, recover_saved_verification_proposal, run_two_pass, verify_pages,
)
from .conftest import FakeClient, FakeResponse, page
from .test_acceptance_guards import failed_v1_partial_record


def box(x0=0, y0=0, x1=600, y1=800):
    return dict(x0=x0, y0=y0, x1=x1, y1=y1)


@pytest.fixture
def sources():
    full = {"ref": "pdf/images/page-00007.png", "kind": "page", "bbox": box(), "sha256": "a" * 64}
    crop = {"ref": "pdf/images/page-00007-image-0001.png", "kind": "embedded_image_crop",
            "bbox": box(10, 20, 100, 200), "sha256": "b" * 64, "region_id": "I0001"}
    detail = {"ref": "pdf/images/page-00007-detail-0001.png", "kind": "detail_crop",
              "bbox": box(5, 15, 105, 205), "sha256": "c" * 64}
    prepared = {"pdf_page_number": 7, "source_regions": [
        {"region_id": f"N{n:05d}", "kind": "native_line", "bbox": box()} for n in range(1, 5)] + [
        {"region_id": "I0001", "kind": "embedded_image", "bbox": deepcopy(crop["bbox"])}],
        "source_images": [full, crop, detail]}
    manifest = {"pdf_page_number": 7, "input_kinds": {"native_text": True, "page_images": True, "original_pdf": False},
                "transmitted_images": [deepcopy(full), deepcopy(detail)]}
    return prepared, manifest


@pytest.mark.parametrize("reference", ["N00001-N00004", "N00001 through N00004", "N00001 to N00004", "N00001–N00004"])
def test_known_native_range_expands_with_raw_provenance(sources, reference):
    prepared, manifest = sources
    original = deepcopy(sources)
    allowlist = build_evidence_allowlist(prepared, manifest)
    result = resolve_source_evidence([reference, "N00002"], allowlist)
    assert result["status"] == "resolved"
    assert result["raw_references"] == [reference, "N00002"]
    assert result["normalized_references"] == [f"N{n:05d}" for n in range(1, 5)]
    assert result["resolutions"][0]["method"] == "expanded_known_native_range"
    assert result["fidelity_established"] is False
    assert sources == original


@pytest.mark.parametrize("reference", [
    "N00004-N00001", "N00001-N00006", "N0001-N00004", "N00001-N99999", "N00001 and N00004",
    "N00001-N00002-extra", "N00001 THROUGH N00004", " N00001", "T00001-T00002", "unknown",
    "pdf/images/page-00008-image-0001.png", "pdf/images/page-00007-image-0002.png", "original_pdf:page:7",
])
def test_unknown_malformed_missing_or_other_page_evidence_is_rejected(sources, reference):
    result = resolve_source_evidence([reference], build_evidence_allowlist(*sources))
    assert result["status"] == "rejected"
    assert result["normalized_references"] == []
    assert result["rejected_references"][0]["raw_reference"] == reference


@pytest.mark.parametrize("reference", ["pdf/images/page-00007-image-0001.png", "I0001"])
def test_retained_crop_maps_to_smallest_actually_transmitted_covering_view(sources, reference):
    allowlist = build_evidence_allowlist(*sources)
    result = resolve_source_evidence([reference], allowlist)
    assert result["status"] == "resolved"
    assert result["normalized_references"] == ["pdf/images/page-00007-detail-0001.png"]
    proof = result["resolutions"][0]["alias"]
    assert proof["retained_crop_transmitted"] is False
    assert proof["retained_source_sha256"] == "b" * 64
    assert proof["transmitted_view_sha256"] == "c" * 64
    assert proof["retained_bbox"] == box(10, 20, 100, 200)
    assert proof["transmitted_bbox"] == box(5, 15, 105, 205)


def test_partial_views_cannot_be_combined_into_an_invented_covering_view(sources):
    prepared, manifest = sources
    left = {"ref": "pdf/images/page-00007-detail-0002.png", "kind": "detail_crop", "bbox": box(10, 20, 60, 200), "sha256": "d" * 64}
    right = {"ref": "pdf/images/page-00007-detail-0003.png", "kind": "detail_crop", "bbox": box(60, 20, 100, 200), "sha256": "e" * 64}
    prepared["source_images"].extend([left, right])
    manifest["transmitted_images"] = [deepcopy(left), deepcopy(right)]
    result = resolve_source_evidence(["I0001"], build_evidence_allowlist(prepared, manifest))
    assert result["status"] == "rejected"


@pytest.mark.parametrize("invalid_box", [None, box(10, 20, 10, 200), box(10, 20, float("nan"), 200)])
def test_missing_or_invalid_retained_geometry_cannot_be_mapped(sources, invalid_box):
    prepared, manifest = sources
    prepared["source_images"][1]["bbox"] = invalid_box
    assert resolve_source_evidence(["pdf/images/page-00007-image-0001.png"],
        build_evidence_allowlist(prepared, manifest))["status"] == "rejected"


def test_allowlist_requires_actual_modalities_and_page_scoped_pdf(sources):
    prepared, manifest = sources
    manifest["input_kinds"] = {"native_text": False, "page_images": False, "original_pdf": True}
    manifest["transmitted_images"] = []
    allowlist = build_evidence_allowlist(prepared, manifest)
    assert allowlist["native_region_ids"] == [] and allowlist["retained_reference_aliases"] == []
    assert resolve_source_evidence(["original_pdf:page:7"], allowlist)["status"] == "resolved"
    for ref in ["N00001", "N00001-N00004", "I0001", "original_pdf:page:8", "pdf/images/page-00007.png"]:
        assert resolve_source_evidence([ref], allowlist)["status"] == "rejected"


def test_transmitted_metadata_must_match_prepared_source_and_same_page(sources):
    prepared, manifest = sources
    manifest["transmitted_images"][0]["sha256"] = "f" * 64
    with pytest.raises(ValueError, match="differs from its prepared source"):
        build_evidence_allowlist(prepared, manifest)
    manifest["pdf_page_number"] = 8
    with pytest.raises(ValueError, match="wrong actual PDF page"):
        build_evidence_allowlist(prepared, manifest)


@pytest.fixture
def evidence_pair(tmp_path, pdf_bytes, entry):
    return run_two_pass(pdf_bytes=pdf_bytes, filename="fixture.pdf", entry=entry,
        parameters=ModelParameters(reasoning_effort="low", attempts=1),
        verification_parameters=ModelParameters(reasoning_effort="medium", attempts=1),
        pdf_configuration=PreparationConfiguration(ocr=False, send_detail_crops=False),
        output_root=tmp_path, auto_verify=False, max_verification_rounds=2,
        client_factory=lambda key, params: FakeClient())


class EvidenceClient(FakeClient):
    def __init__(self, evidence, *, uncertainties=None, status="complete"):
        super().__init__()
        self.evidence = evidence
        self.uncertainties = uncertainties or []
        self.status = status

    def create(self, **payload):
        self.requests.append(payload)
        metadata = json.loads(payload["input"][0]["content"][0]["text"])
        number = metadata["assigned_pdf_page_number"]
        value = {"pdf_page_number": number, "decision": "corrected", "reason": "Retain readable source text",
            "source_evidence": self.evidence, "remaining_uncertainties": self.uncertainties,
            "corrected_page": page(metadata["native_text"], number=number, status=self.status)}
        return FakeResponse(value, payload["model"])


def test_verifier_gets_explicit_allowlist_and_failed_citation_keeps_draft(evidence_pair):
    client = EvidenceClient(["invented-region"])
    verify_pages(evidence_pair, [2], client_factory=lambda key, params: client)
    state = evidence_pair["workflow"]
    record = state["verifications"][0]
    assert record["calls"][0]["schema_valid"] and record["calls"][0]["status"] == "succeeded"
    message = client.requests[0]["input"][-1]["content"][0]["text"]
    allowlist = json.loads(message.split("\n", 1)[1])["source_evidence_allowlist"]
    assert allowlist == record["evidence_allowlist"]
    manifest = evidence_pair["input_manifest"][1]
    shared = json.loads((Path(evidence_pair["directory"]) / manifest["input_file"]).read_text())
    assert client.requests[0]["input"][:len(shared["input"])] == shared["input"]
    assert "source_evidence_allowlist" in client.requests[0]["instructions"]
    assert record["decision"]["source_evidence"] == ["invented-region"]
    assert record["source_evidence_validation"]["status"] == "rejected"
    assert record["status"] == "failed" and record["proposal_retained_as_draft"]
    assert state["selections"]["2"]["candidate_id"] == "V0001"
    assert state["selections"]["2"]["accepted"] is False
    assert record["candidate_sha256"] == digest(state["candidates"]["V0001"])
    loaded = load_workflow(evidence_pair["directory"])
    assert loaded["workflow"]["verifications"][0] == record
    assert loaded["workflow"]["candidates"]["V0001"] == state["candidates"]["V0001"]
    assert not loaded["workflow"]["selections"]["2"]["accepted"]


def _make_post_call_rejection(run, *, decision="corrected"):
    record = failed_v1_partial_record(run, uncertainties=["One label is unreadable"])
    directory = Path(run["directory"])
    call = record["calls"][0]
    output = json.loads(call["output_text"])
    prepared = json.loads((directory / "pdf/pages/00002.json").read_text())
    native = [r["region_id"] for r in prepared["source_regions"] if r["kind"].startswith("native_")]
    output.update(decision=decision, source_evidence=[f"{native[0]} through {native[-1]}"],
                  remaining_uncertainties=[] if decision != "corrected" else output["remaining_uncertainties"])
    if decision != "corrected":
        output["corrected_page"] = None
    call.update(status="succeeded", schema_valid=True, output_text=json.dumps(output), error=None, error_category=None)
    record["errors"] = [{"category": "invalid_response", "message": "Unavailable source evidence after successful call"}]
    atomic_json(directory / "verification/calls" / digest("V0001")[:16] / f"{call['call_id']}.json", call)
    atomic_json(directory / "verification/V0001.json", record)
    return record


@pytest.mark.parametrize("decision", ["corrected", "accept_a", "accept_b"])
def test_successful_schema_valid_call_rejected_afterward_is_recoverable_only_as_draft(evidence_pair, decision):
    record = _make_post_call_rejection(evidence_pair, decision=decision)
    directory = Path(evidence_pair["directory"])
    before = deepcopy(evidence_pair)
    files = {p: digest(p.read_bytes()) for p in directory.rglob("*") if p.is_file()}
    recovered = recover_saved_verification_proposal(evidence_pair, "V0001")
    assert recovered["accepted"] is False and recovered["status"] == "draft"
    assert recovered["source_evidence_validation"]["status"] == "resolved"
    assert recovered["decision"]["source_evidence"] == json.loads(record["calls"][0]["output_text"])["source_evidence"]
    assert recovered["provenance"]["original_call_status"] == "succeeded"
    assert recovered["provenance"]["original_schema_valid"] is True
    assert recovered["provenance"]["original_verifier_errors"] == record["errors"]
    assert recovered["provenance"]["new_api_calls"] == 0
    if decision != "corrected":
        raw_id = before["workflow"]["raw_case_ids"][0 if decision == "accept_a" else 1]
        assert recovered["candidate_document"]["pages"][0] == before["workflow"]["candidates"][raw_id]["pages"][1]
        assert recovered["candidate_source"] == "raw_candidate_selection"
    assert evidence_pair == before
    assert all(digest(p.read_bytes()) == original for p, original in files.items())


def test_loading_historical_bad_citation_downgrades_without_rewriting_verifier(evidence_pair):
    verify_pages(evidence_pair, [2], client_factory=lambda key, params: EvidenceClient(["invented-region"]))
    directory = Path(evidence_pair["directory"])
    state = evidence_pair["workflow"]
    state["selections"]["2"]["accepted"] = True
    atomic_json(directory / "workflow.json", state)
    record_before = (directory / "verification/V0001.json").read_bytes()
    raw_before = (directory / "run.json").read_bytes()
    loaded = load_workflow(directory)
    assert loaded["workflow"]["selections"]["2"]["accepted"] is False
    validation = loaded["workflow"]["acceptance_validation"][-1]
    assert validation["source_evidence_validation"]["status"] == "rejected"
    assert validation["historical_verifier_record_preserved"] and validation["new_api_calls"] == 0
    assert (directory / "verification/V0001.json").read_bytes() == record_before
    assert (directory / "run.json").read_bytes() == raw_before


def test_resolved_native_range_does_not_bypass_a_genuine_order_guard(evidence_pair, monkeypatch):
    import pdf_content_benchmark.two_pass as module
    actual_audit = module.audit_page

    def order_defect(page_value, prepared, policy_diagnostics=None):
        result = actual_audit(page_value, prepared, policy_diagnostics)
        result.update(flags=["column_order_disagreement"], review_priority="high")
        return result

    monkeypatch.setattr(module, "audit_page", order_defect)
    verify_pages(evidence_pair, [2], client_factory=lambda key, params: EvidenceClient(["N00001-N00001"]))
    record = evidence_pair["workflow"]["verifications"][0]
    assert record["source_evidence_validation"]["status"] == "resolved"
    assert record["decision"]["source_evidence"] == ["N00001-N00001"]
    assert record["status"] == "unresolved"
    assert any("column_order_disagreement" in issue for issue in record["acceptance_blocked"])
    assert evidence_pair["workflow"]["selections"]["2"]["accepted"] is False


def test_benign_continuation_note_is_preserved_without_forcing_new_complete_proposal_partial(evidence_pair):
    note = "The paragraph continues on the next page."
    verify_pages(evidence_pair, [2], client_factory=lambda key, params: EvidenceClient(["N00001"], uncertainties=[note]))
    state = evidence_pair["workflow"]
    correction = state["candidates"]["V0001"]["pages"][0]
    record = state["verifications"][0]
    assert correction["status"] == "complete" and note in correction["uncertainty_notes"]
    assert record["decision"]["remaining_uncertainties"] == [note]
    assert record["uncertainty_diagnostics"]["continuation_annotations"][0]["note"] == note
    assert record["status"] == "accepted" and state["selections"]["2"]["accepted"]
    assert load_workflow(evidence_pair["directory"])["workflow"]["selections"]["2"]["accepted"]


def test_structural_notes_do_not_promote_an_already_partial_proposal(evidence_pair):
    note = "The paragraph continues on the next page."
    verify_pages(evidence_pair, [2], client_factory=lambda key, params: EvidenceClient(
        ["N00001"], uncertainties=[note], status="partial"))
    state = evidence_pair["workflow"]
    assert state["candidates"]["V0001"]["pages"][0]["status"] == "partial"
    assert not state["selections"]["2"]["accepted"]
    assert _automatic_acceptance_issues(state["candidates"]["V0001"]["pages"][0]) == ["Selected page is not complete"]


def test_continuation_with_missing_content_or_unreadability_stays_blocked():
    value = page()
    value["uncertainty_notes"] = ["The paragraph continues on the next page."]
    value["blocks"][0]["uncertainty_notes"] = ["Continuation of the preceding paragraph."]
    assert _automatic_acceptance_issues(value, remaining_uncertainties=["The sentence continues from the previous page."]) == []
    value["blocks"][0]["uncertainty_notes"].append("The paragraph continues on the next page; one word is unreadable.")
    assert "Content block remains uncertain or unreadable" in _automatic_acceptance_issues(value)
