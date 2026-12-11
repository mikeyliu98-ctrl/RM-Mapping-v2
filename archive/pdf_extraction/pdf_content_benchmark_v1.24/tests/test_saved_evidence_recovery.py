"""Replay the seven saved citation rejections only in a copied offline snapshot."""

from copy import deepcopy
import json
from pathlib import Path
import shutil

import pytest

from pdf_content_benchmark.storage import digest
from pdf_content_benchmark.two_pass import load_workflow, recover_saved_verification_proposal

SAVED_RUN = Path(__file__).resolve().parents[1] / "outputs/2026-10-08_18-05-29_gpt-6-luna"
FAILURES = {7: "V0007", 12: "V0011", 15: "V0014", 17: "V0016", 25: "V0024", 26: "V0025", 34: "V0033"}


@pytest.fixture(scope="module")
def copied_saved_run(tmp_path_factory):
    if not SAVED_RUN.is_dir():
        pytest.skip("The local saved full-document run is not included in this checkout")
    before = {p.relative_to(SAVED_RUN): digest(p.read_bytes()) for p in SAVED_RUN.rglob("*") if p.is_file()}
    raw = json.loads((SAVED_RUN / "run.json").read_text())
    state = json.loads((SAVED_RUN / "workflow.json").read_text())
    copied = tmp_path_factory.mktemp("evidence-recovery") / "copied-validation-run"
    required = {Path("run.json"), Path("workflow.json")}
    for candidate_id in state["candidates"]:
        if candidate_id not in state["raw_case_ids"]:
            required.add(Path("verification") / f"{candidate_id}.json")
    for manifest in raw["input_manifest"]:
        number = manifest["pdf_page_number"]
        required.add(Path("pdf/pages") / f"{number:05d}.json")
        if number in FAILURES:
            required.add(Path(manifest["input_file"]))
    for record in state["verifications"]:
        if record["pdf_page_number"] not in FAILURES:
            continue
        required.add(Path("verification") / f"{record['verification_id']}.json")
        for call in record["calls"]:
            required.add(Path("verification/calls") / digest(record["verification_id"])[:16] / f"{call['call_id']}.json")
            required.add(Path("verification") / call["input_file"])
    for relative in required:
        target = copied / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SAVED_RUN / relative, target)
    run = load_workflow(copied)
    yield run
    after = {p.relative_to(SAVED_RUN): digest(p.read_bytes()) for p in SAVED_RUN.rglob("*") if p.is_file()}
    assert after == before, "Offline recovery must never mutate original saved run artifacts"


@pytest.mark.parametrize("number,verification_id", list(FAILURES.items()))
def test_saved_schema_valid_citation_rejections_recover_as_unaccepted_drafts(copied_saved_run, number, verification_id, monkeypatch):
    import pdf_content_benchmark.two_pass as module
    monkeypatch.setattr(module, "create_client", lambda *args, **kwargs: pytest.fail("Saved-response recovery must not create an API client"))
    monkeypatch.setattr(module, "ContentResponsesAdapter", lambda *args, **kwargs: pytest.fail("Saved-response recovery must not make API calls"))
    before = deepcopy(copied_saved_run)
    copied = Path(copied_saved_run["directory"])
    files_before = {p.relative_to(copied): digest(p.read_bytes()) for p in copied.rglob("*") if p.is_file()}
    recovered = recover_saved_verification_proposal(copied_saved_run, verification_id)
    assert recovered["status"] == "draft" and recovered["accepted"] is False
    assert recovered["pdf_page_number"] == number
    assert recovered["source_evidence_validation"]["status"] == "resolved"
    assert recovered["provenance"]["original_call_status"] == "succeeded"
    assert recovered["provenance"]["original_schema_valid"] is True
    assert recovered["provenance"]["original_verifier_status"] == "failed"
    assert recovered["provenance"]["new_api_calls"] == 0
    original_output = recovered["decision"]
    candidate = recovered["candidate_document"]["pages"][0]
    if number == 12:
        assert original_output["decision"] == "accept_b"
        source = copied_saved_run["workflow"]["candidates"]["C0002"]
        assert candidate == next(p for p in source["pages"] if p["pdf_page_number"] == number)
        assert recovered["candidate_source"] == "raw_candidate_selection"
    else:
        assert original_output["decision"] == "corrected"
        assert [b["text"] for b in candidate["blocks"]] == [b["text"] for b in original_output["corrected_page"]["blocks"]]
        assert [b["table"] for b in candidate["blocks"]] == [b["table"] for b in original_output["corrected_page"]["blocks"]]
    if number in {12, 26}:
        assert any(r["method"] == "expanded_known_native_range" for r in recovered["source_evidence_validation"]["resolutions"])
    else:
        aliases = [r["alias"] for r in recovered["source_evidence_validation"]["resolutions"] if "alias" in r]
        assert aliases and all(a["retained_crop_transmitted"] is False for a in aliases)
    # In particular, reference resolution does not approve page 7's reading order.
    assert copied_saved_run == before
    assert {p.relative_to(copied): digest(p.read_bytes()) for p in copied.rglob("*") if p.is_file()} == files_before
