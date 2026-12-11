"""Automatic resolution must retain source text and reject unsupported waivers."""

from copy import deepcopy

import pytest

from pdf_content_benchmark.acceptance import TEXT_COMPLETENESS, text_acceptance
from pdf_content_benchmark.automatic_completion import CONSENSUS_NOTE, VERSION, picture_adjudication, repair_native_tail, replay_candidate
from pdf_content_benchmark.storage import digest
from pdf_content_benchmark.two_pass import verification_instructions, verification_prompt_version
from .conftest import block, document, page
from .test_source_diagnostics import prepared, region
from .test_sentence_picture_scope import source, sentinel, PIXELS


def native_case():
    regions = [region("N1", "Document title", 30, 30), region("N2", "Example University", 30, 300)]
    src = prepared(regions, native_text="Document title\nExample University", multi_column=False)
    value = page(blocks=[block("Document title", source_region_ids=["N1"], bbox=regions[0]["bbox"])])
    return value, src


def test_exact_native_tail_is_appended_without_rewriting_existing_blocks():
    value, src = native_case()
    before = deepcopy((value, src))
    fixed, changes = repair_native_tail(value, src)
    assert changes == [{"region_id": "N2", "text": "Example University", "bbox": src["source_regions"][1]["bbox"]}]
    assert fixed["blocks"][0] == value["blocks"][0]
    assert fixed["blocks"][1]["text"] == "Example University"
    assert fixed["blocks"][1]["extraction_method"] == "native_text"
    assert fixed["blocks"][1]["reading_order"] > fixed["blocks"][0]["reading_order"]
    assert (value, src) == before


@pytest.mark.parametrize("failure", ["unreliable", "columns", "overlap", "partial_line", "unknown_position", "already_referenced", "table", "failed"])
def test_ambiguous_native_recovery_is_left_unresolved(failure):
    value, src = native_case()
    if failure == "unreliable": src["native_reliable"] = False
    elif failure == "columns": src["multi_column"] = True
    elif failure == "overlap": src["source_regions"][1]["bbox"]["y0"] = 30
    elif failure == "partial_line": value["blocks"][0]["text"] += " Example"
    elif failure == "unknown_position": value["blocks"][0].update(bbox=None, source_region_ids=[])
    elif failure == "already_referenced": value["blocks"][0]["source_region_ids"].append("N2")
    elif failure == "table": src["source_regions"].append({"region_id": "T1", "kind": "native_table", "bbox": src["source_regions"][1]["bbox"], "text": ""})
    else: value["status"] = "failed"
    fixed, changes = repair_native_tail(value, src)
    assert fixed == value and not changes


def test_repair_replay_rejects_mutated_source_and_parent():
    value, src = native_case()
    parent = document([value]);run = {"workflow": {"candidates": {"V0001": parent}}}
    record = {"version": VERSION, "parent_candidate_id": "V0001", "parent_candidate_sha256": digest(parent),
        "prepared_page_sha256": digest(src), "pdf_page_number": 1}
    assert replay_candidate(run, record, src, None)[1]
    bad = deepcopy(src);bad["native_text"] += " changed"
    with pytest.raises(ValueError, match="source changed"): replay_candidate(run, record, bad, None)
    parent["pages"][0]["blocks"][0]["text"] = "Changed title"
    with pytest.raises(ValueError, match="source changed"): replay_candidate(run, record, src, None)


def test_incidental_adjudication_keeps_original_uncertainty_and_validates_source():
    src = source();diagnostic = sentinel();diagnostic["uncertainty_notes"] = [CONSENSUS_NOTE]
    value = page(blocks=[diagnostic]);ledger = {"picture_scope_input": PIXELS}
    before = deepcopy(value)
    assert picture_adjudication(value, src, ledger)["incidental_region_ids"] == ["I1"]
    assert value == before
    assert not picture_adjudication(value, src, {})["incidental_region_ids"]
    diagnostic["uncertainty_notes"].append("Actual source lettering is unreadable.")
    assert not picture_adjudication(value, src, ledger)["incidental_region_ids"]


@pytest.mark.parametrize("failure", [None, "not_verified", "native_missing", "chart_missing", "selected_sentence_missing", "other_picture", "unknown_scope"])
def test_only_raw_picture_sentence_conflict_can_be_settled(failure):
    value = page()
    audit = {"native_text_agreement": {"expected_word_occurrences": 10, "missing_word_occurrences": 0},
        "flags": ["picture_sentence_transcription_missing"], "selected_picture_scope_flags": [],
        "source_picture_adjudication": {"incidental_region_ids": ["I1"]},
        "raw_picture_scope_consensus_issues": [{"flag": "picture_sentence_transcription_missing", "picture_region_id": "I1"}]}
    if failure == "native_missing": audit["native_text_agreement"]["missing_word_occurrences"] = 1
    elif failure == "chart_missing": audit["flags"].append("chart_printed_metric_unresolved")
    elif failure == "selected_sentence_missing": audit["selected_picture_scope_flags"] = ["picture_sentence_transcription_missing"]
    elif failure == "other_picture": audit["raw_picture_scope_consensus_issues"].append({"flag": "picture_sentence_transcription_missing", "picture_region_id": "I2"})
    elif failure == "unknown_scope": audit["source_picture_adjudication"]["incidental_region_ids"] = []
    result = text_acceptance(value, audit, source_verified=failure != "not_verified")
    assert result["ready"] is (failure is None)


@pytest.mark.parametrize("prefix", ["Visual content policy", "Verification picture scope"])
def test_both_exact_geometry_diagnostic_variants_require_coverage(prefix):
    value = page(status="partial", uncertainty_notes=[prefix + ": Source chart/table/title geometry overrides the proposed picture exclusion."])
    audit = {"native_text_agreement": {"expected_word_occurrences": 10, "missing_word_occurrences": 0}}
    assert text_acceptance(value, audit, source_verified=True)["ready"]
    assert not text_acceptance(value, audit)["ready"]
    value["uncertainty_notes"].append("A table has missing values.")
    assert not text_acceptance(value, audit, source_verified=True)["ready"]


def test_text_policy_prompt_allows_source_bound_audit_decisions_and_preserves_strict_prompt():
    strict = verification_instructions("Source task", "text_and_chart_tables", 5)
    automatic = verification_instructions("Source task", "text_and_chart_tables", 5, acceptance_policy=TEXT_COMPLETENESS)
    assert automatic.startswith(strict)
    assert "may resolve missing or conflicting low-pass" in automatic
    assert verification_prompt_version("text_and_chart_tables", 5) == "source-page-verification-v8"
    assert verification_prompt_version("text_and_chart_tables", 5, acceptance_policy=TEXT_COMPLETENESS) == "source-page-verification-v9"


def test_full_automatic_run_recovers_native_omission_and_roundtrips(tmp_path, entry):
    import json
    from pathlib import Path
    import pymupdf
    from .conftest import FakeClient, FakeResponse
    from .test_two_pass import VerificationClient
    from pdf_content_benchmark.config import ModelParameters, PreparationConfiguration
    from pdf_content_benchmark.two_pass import load_workflow, run_two_pass

    pdf = pymupdf.open();sheet = pdf.new_page()
    sheet.insert_text((50, 60), "Document title")
    sheet.insert_text((50, 400), "Example University")
    data = pdf.tobytes();pdf.close()

    class OmittingClient(FakeClient):
        def create(self, **payload):
            response = super().create(**payload)
            metadata = json.loads(payload["input"][0]["content"][0]["text"])
            line = next(r for r in metadata["known_regions"] if r.get("text") == "Document title")
            value = json.loads(response.output_text)
            value["blocks"][0].update(text="Document title", source_region_ids=[line["region_id"]])
            return FakeResponse(value, payload["model"])

    clients = []
    def factory(key, params):
        client = VerificationClient("accept_a") if params.reasoning_effort == "high" else OmittingClient()
        clients.append(client)
        return client
    run = run_two_pass(pdf_bytes=data, filename="native-tail.pdf", entry=entry,
        parameters=ModelParameters(reasoning_effort="low", attempts=1),
        verification_parameters=ModelParameters(reasoning_effort="high", attempts=1),
        pdf_configuration=PreparationConfiguration(content_rules_version=5, ocr=False, visual_ocr=False, send_detail_crops=False),
        output_root=tmp_path, client_factory=factory, max_verification_rounds=3)
    state = run["workflow"]
    assert state["status"] == "accepted" and state["selections"]["1"]["candidate_id"] == "R0001"
    assert len(clients) == 3 and sum(len(c.requests) for c in clients) == 3
    assert state["automatic_completion"][-1]["remaining_pages"] == []
    assert state["source_text_repairs"]["R0001"]["changes"][0]["text"] == "Example University"
    assert len(state["candidates"]["C0001"]["pages"][0]["blocks"]) == 1
    assert state["verifications"][0]["acceptance_blocked"]  # Historical verdict stays unchanged.
    assert load_workflow(Path(run["directory"]))["workflow"]["selections"]["1"]["accepted"]
