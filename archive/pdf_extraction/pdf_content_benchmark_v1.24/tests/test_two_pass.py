"""End-to-end two-pass tests use offline Responses fixtures, never a real key."""

from copy import deepcopy
import json
from pathlib import Path
from threading import Lock
import zipfile

import pytest

from pdf_content_benchmark.catalog import unknown_model
from pdf_content_benchmark.config import ModelParameters, PreparationConfiguration
from pdf_content_benchmark.schemas import DocumentContent
from pdf_content_benchmark.storage import digest
from pdf_content_benchmark.two_pass import (PageVerification, assemble_run, initialize_workflow,
    load_workflow, run_two_pass, save_workflow, select_page, verify_pages)
from .conftest import FakeClient, FakeResponse, page


class VariantClient(FakeClient):
    def create(self, **payload):
        response = super().create(**payload)
        value = json.loads(response.output_text)
        if value["pdf_page_number"] == 2:
            value["blocks"][0]["text"] = value["blocks"][0]["text"].replace("café", "coffee")
        return FakeResponse(value, payload["model"])


class VerificationClient(FakeClient):
    def __init__(self, decision="corrected", wrong_page=False, bad_evidence=False):
        super().__init__()
        self.decision, self.wrong_page, self.bad_evidence = decision, wrong_page, bad_evidence

    def create(self, **payload):
        self.requests.append(payload)
        metadata = json.loads(payload["input"][0]["content"][0]["text"])
        number = metadata["assigned_pdf_page_number"]
        if self.wrong_page:
            number = 99
        evidence = metadata["known_regions"][0]["region_id"] if metadata["known_regions"] else metadata["transmitted_images"][0]["ref"]
        value = {"pdf_page_number": number, "decision": self.decision, "reason": "Checked every source occurrence",
                 "source_evidence": ["fabricated-region"] if self.bad_evidence else [evidence],
                 "remaining_uncertainties": ["Image text cannot be read"] if self.decision == "unresolved" else [],
                 "corrected_page": page(metadata["native_text"] or "Visible image wording", number=number)
                                   if self.decision == "corrected" else None}
        return FakeResponse(value, payload["model"])


@pytest.fixture
def paired(tmp_path, pdf_bytes, entry):
    return run_two_pass(pdf_bytes=pdf_bytes, filename="fixture.pdf", entry=entry,
                        parameters=ModelParameters(reasoning_effort="low", attempts=1),
                        verification_parameters=ModelParameters(reasoning_effort="medium", attempts=1),
                        verification_workers=2,
                        pdf_configuration=PreparationConfiguration(ocr=False, send_detail_crops=False),
                        output_root=tmp_path, auto_verify=False, max_verification_rounds=2,
                        client_factory=lambda key, params: FakeClient())


def test_two_independent_calls_identical_inputs_and_settings(tmp_path, pdf_bytes, entry):
    clients = []
    def factory(key, params):
        client = FakeClient()
        clients.append(client)
        return client
    run = run_two_pass(pdf_bytes=pdf_bytes, filename="fixture.pdf", entry=entry,
        parameters=ModelParameters(reasoning_effort="low", attempts=1), auto_verify=False,
        output_root=tmp_path, pdf_configuration=PreparationConfiguration(ocr=False), client_factory=factory)
    assert len(clients) == 2 and all(c.closed for c in clients)
    assert len(clients[0].requests) == len(clients[1].requests) == 3
    assert clients[0].requests == clients[1].requests
    assert run["models"][0]["input_manifest"] == run["models"][1]["input_manifest"]
    assert len(run["workflow"]["assembly"]["document"]["pages"]) == 3
    assert "workflow" not in json.loads((Path(run["directory"]) / "run.json").read_text())


def test_disputed_page_only_corrected_and_assembled_without_rewriting(tmp_path, pdf_bytes, entry):
    clients, lock = [], Lock()
    def factory(key, params):
        with lock:
            client = VerificationClient() if params.reasoning_effort == "medium" else (FakeClient() if not clients else VariantClient())
            clients.append(client)
            return client
    run = run_two_pass(pdf_bytes=pdf_bytes, filename="fixture.pdf", entry=entry,
        parameters=ModelParameters(reasoning_effort="low", attempts=1),
        verification_parameters=ModelParameters(reasoning_effort="medium", attempts=1), output_root=tmp_path,
        pdf_configuration=PreparationConfiguration(ocr=False, send_detail_crops=False), client_factory=factory)
    state = run["workflow"]
    assert [v["pdf_page_number"] for v in state["verifications"]] == [2]
    assert state["status"] == "accepted"
    assert state["selections"]["2"]["candidate_id"] == "V0001"
    selected = state["candidates"]["V0001"]["pages"][0]
    assert state["assembly"]["document"]["pages"][1] == selected
    assert "café" in selected["blocks"][0]["text"] and "coffee" not in selected["blocks"][0]["text"]
    verifier = clients[-1]
    assert len(verifier.requests) == 1
    assert verifier.requests[0]["text"]["format"]["name"] == "PageVerification"
    frozen = json.loads((Path(run["directory"]) / "run.json").read_text())
    assert frozen["models"][1]["document"]["pages"][1]["blocks"][0]["text"].rstrip().endswith("Footer | printed 11")
    assert any("coffee" in m["document"]["pages"][1]["blocks"][0]["text"] for m in frozen["models"])
    assert "workflow" not in frozen


@pytest.mark.parametrize("decision,expected", [("accept_a", "C0001"), ("accept_b", "C0002")])
def test_accept_a_b_copies_exactly_and_raw_artifacts_do_not_change(paired, decision, expected):
    directory = Path(paired["directory"])
    original = {p: digest(p.read_bytes()) for p in directory.rglob("*") if p.is_file()
                and p.name not in {"workflow.json", "assembled.json", "assembled.md", "assembly-manifest.json", "workflow.xlsx", "assembled-sources.zip"}}
    verify_pages(paired, [2], client_factory=lambda key, params: VerificationClient(decision))
    assert paired["workflow"]["selections"]["2"]["candidate_id"] == expected
    assert paired["workflow"]["assembly"]["document"]["pages"][1] == paired["workflow"]["candidates"][expected]["pages"][1]
    assert all(digest(p.read_bytes()) == h for p, h in original.items())


def test_unresolved_verification_revokes_old_automatic_acceptance_and_keeps_draft(paired):
    assert paired["workflow"]["selections"]["2"]["accepted"]
    verify_pages(paired, [2], client_factory=lambda key, params: VerificationClient("unresolved"))
    assert paired["workflow"]["status"] == "draft"
    assert paired["workflow"]["assembly"]["unresolved_pages"] == [2]
    assert paired["workflow"]["assembly"]["document"]["pages"][1]["blocks"]
    with pytest.raises(ValueError, match="accepted|unresolved|Unresolved"):
        assemble_run(paired, require_accepted=True)


@pytest.mark.parametrize("kwargs", [{"wrong_page": True}, {"bad_evidence": True}])
def test_wrong_page_or_fabricated_source_cannot_be_accepted(paired, kwargs):
    verify_pages(paired, [2], client_factory=lambda key, params: VerificationClient(**kwargs))
    assert paired["workflow"]["verifications"][0]["status"] == "failed"
    assert not paired["workflow"]["selections"]["2"]["accepted"]
    assert paired["workflow"]["assembly"]["unresolved_pages"] == [2]


def test_transport_failure_isolated_to_requested_pages_and_durable(paired):
    class FailingClient(VerificationClient):
        def create(self, **payload):
            self.requests.append(payload)
            number = json.loads(payload["input"][0]["content"][0]["text"])["assigned_pdf_page_number"]
            if number == 1:
                raise TimeoutError("transport fixture timeout")
            return super().create(**payload)
    verify_pages(paired, [1, 2], client_factory=lambda key, params: FailingClient("accept_a"))
    assert [v["status"] for v in paired["workflow"]["verifications"]] == ["failed", "accepted"]
    assert paired["workflow"]["assembly"]["unresolved_pages"] == [1]
    reloaded = load_workflow(paired["directory"])
    assert reloaded["workflow"]["verifications"][0]["tokens"]["unreported_usage_calls"] == 1
    assert reloaded["workflow"]["assembly"] == paired["workflow"]["assembly"]


def test_round_limits_and_same_resume_settings_enforced(paired):
    factory = lambda key, params: VerificationClient("unresolved")
    verify_pages(paired, [2], client_factory=factory)
    verify_pages(paired, [2], client_factory=factory)
    with pytest.raises(ValueError, match="round limit"):
        verify_pages(paired, [2], client_factory=lambda k,p: pytest.fail("No further API call"))
    with pytest.raises(ValueError, match="recorded verifier"):
        verify_pages(paired, [3], parameters=ModelParameters(reasoning_effort="high"), client_factory=factory)
    with pytest.raises(ValueError, match="unique actual"):
        verify_pages(paired, [2, 2], client_factory=factory)


def test_tampered_frozen_input_remains_unresolved(paired):
    item = paired["input_manifest"][1]
    path = Path(paired["directory"]) / item["input_file"]
    value = json.loads(path.read_text()); value["instructions"] += " modified"
    path.write_text(json.dumps(value))
    verify_pages(paired, [2], client_factory=lambda k,p: VerificationClient())
    assert paired["workflow"]["verifications"][0]["status"] == "failed"
    assert "hash mismatch" in paired["workflow"]["verifications"][0]["errors"][0]["message"]


def test_manual_decision_and_exports_roundtrip_preserve_all_pages(paired):
    select_page(paired, 2, "C0002", False, "Needs human review")
    exports = save_workflow(paired)
    doc = json.loads(exports["document"].read_text())
    DocumentContent.model_validate(doc)
    assert len(doc["pages"]) == 3 and "PDF page 3" in exports["markdown"].read_text()
    assert "draft" in exports["markdown"].read_text()
    manifest = json.loads(exports["manifest"].read_text())
    assert manifest["pages"][1]["accepted"] is False
    with zipfile.ZipFile(exports["excel"]) as archive:
        xml = archive.read("xl/workbook.xml").decode()
        assert "Assembled table cells" in xml and "Page decisions" in xml
        assert not any(b"<f>" in archive.read(name) for name in archive.namelist() if name.startswith("xl/worksheets/") and name.endswith(".xml"))
    assert load_workflow(paired["directory"])["workflow"]["assembly"]["document"] == doc
    select_page(paired, 2, "C0002", True, "Human checked this page against the PDF")
    assert assemble_run(paired, require_accepted=True)["status"] == "accepted"


def test_consensus_does_not_bypass_source_flags(paired):
    paired["models"][0]["source_audit"]["pages"][0]["flags"].append("native_text_disagreement")
    initialize_workflow(paired, verification_parameters=ModelParameters(attempts=1))
    assert paired["workflow"]["comparison"][0]["agrees"]
    assert paired["workflow"]["comparison"][0]["review_required"]
    assert not paired["workflow"]["selections"]["1"]["accepted"]


def test_verification_schema_does_not_allow_unsupported_acceptance():
    with pytest.raises(ValueError, match="evidence"):
        PageVerification(pdf_page_number=1, decision="accept_a", reason="guess", source_evidence=[],
                         remaining_uncertainties=[], corrected_page=None)
    with pytest.raises(ValueError, match="corrected"):
        PageVerification(pdf_page_number=1, decision="unresolved", reason="unclear", source_evidence=[],
                         remaining_uncertainties=[], corrected_page=page())


def test_luna_reasoning_evidence_excludes_unsupported_minimal():
    entry = unknown_model("gpt-6-luna")
    assert entry["reasoning_efforts"] == ["none", "low", "medium", "high", "xhigh", "max"]
    assert entry["reasoning_support_basis"]["source_case"] == "C0001"
    assert entry["pricing"]["status"] != "verified"
