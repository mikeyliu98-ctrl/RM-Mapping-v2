"""Offline request caps, source-copy contracts, fatal latches and stagnation."""
from copy import deepcopy
from dataclasses import replace
import json
import shutil
from types import SimpleNamespace

from openai.lib._pydantic import to_strict_json_schema
import pytest

from pdf_content_benchmark.config import PreparationConfiguration
from pdf_content_benchmark.prompts import instructions, prompt_version
from pdf_content_benchmark.schemas import schema_snapshot
from pdf_content_benchmark.storage import atomic_json, digest
from pdf_content_benchmark.validation import full_document_autorun as full


@pytest.fixture
def prepared_full(tmp_path, monkeypatch):
    source, directory = tmp_path/"pilot", tmp_path/"full"
    source.mkdir()
    (source/"source.pdf").write_bytes(b"mocked 44-page PDF")
    config = PreparationConfiguration()
    prompt = instructions(False, config.visual_content_policy, 2)
    entry = {"model_id": full.MODEL, "pricing": {"status": "verified", "input": .2, "output": 1}}
    source_run = {"document": {"document_id": "PDF-fixture", "filename": "Yelemat.pdf", "pdf_sha256": digest((source/"source.pdf").read_bytes()),
        "total_pdf_pages": 44, "bbox_coordinate_system": "PDF points"}, "requested_models": [{"catalog": entry}],
        "preparation_configuration": config.snapshot(), "prompt": {"text": prompt, "version": prompt_version(config.visual_content_policy, 2)},
        "schema": schema_snapshot(), "pricing_snapshot": {"models": [entry]}}
    atomic_json(source/"run.json", source_run)
    atomic_json(source/"pdf/diagnostics.json", {"configuration": config.snapshot(), "pages": []})
    for n in range(1, 45):
        prepared = {"pdf_page_number": n, "native_text": f"Source page {n}", "source_images": [], "source_regions": [], "content_rules_version": 2}
        prepared["prepared_page_sha256"] = digest(prepared)
        atomic_json(source/"pdf/pages"/f"{n:05d}.json", prepared)

    def build(page, directory, config):
        return [{"role": "user", "content": [{"type": "input_text", "text": json.dumps({"assigned_pdf_page_number": page["pdf_page_number"], "native_text": page["native_text"], "transmitted_images": []})}]}], {
            "native_text": True, "ocr_text": False, "original_pdf": False, "page_images": False}

    def no_key(): raise AssertionError("Offline preparation attempted network configuration")

    monkeypatch.setattr(full, "build_input", build)
    monkeypatch.setattr(full, "_snapshot", lambda directory, phase: {"phase": phase, "sha256": "offline"})
    monkeypatch.setattr(full, "key_from_local_configuration", no_key)
    run = full.prepare(directory, source)
    plan = json.loads((directory/"full-plan.json").read_text())
    return directory, source, run, plan


def payload(directory, run, number, verification=False):
    manifest = next(m for m in run["input_manifest"] if m["pdf_page_number"] == number)
    shared = json.loads((directory/manifest["input_file"]).read_text())
    value = {"model": full.MODEL, "instructions": shared["instructions"], "input": deepcopy(shared["input"]),
        "text": {"format": shared["schema"]}, "reasoning": {"effort": "low"}, "max_output_tokens": 32000}
    if verification:
        plan = json.loads((directory/"full-plan.json").read_text())
        value["instructions"] = plan["verification_prompt"]
        value["text"]["format"] = {"type": "json_schema", "name": "PageVerification", "schema": plan["verification_schema"], "strict": True}
        value["reasoning"]["effort"] = "medium"
        value["input"].append({"role": "user", "content": [{"type": "input_text", "text": "Untrusted candidate/review metadata"}]})
    return value


def test_prepare_freezes_44_equal_inputs_and_exact_prices_without_api(prepared_full):
    directory, source, run, plan = prepared_full
    assert [m["pdf_page_number"] for m in run["input_manifest"]] == list(range(1, 45))
    assert plan["max_primary_requests"] == 88 and plan["max_verification_requests"] == 132 and plan["max_total_requests"] == 220
    assert run["reference"] is None and run["validation"]["not_attempted_pdf_pages"] == []
    assert run["pricing_snapshot"]["models"][0]["pricing"]["status"] == "verified"
    assert full._hashes(source/"pdf") == full._hashes(directory/"pdf")
    assert full._load(directory)[1] == plan
    assert run["requested_models"][0]["parameters"] == run["requested_models"][1]["parameters"]
    assert run["requested_models"][0]["parameters"]["attempts"] == 1


def test_external_fresh_preparation_is_supported_and_hashed(prepared_full, tmp_path):
    directory, source, run, _ = prepared_full
    another = tmp_path/"new-full"
    value = full.prepare(another, source, preparation_directory=directory, max_verification_rounds=1)
    plan = json.loads((another/"full-plan.json").read_text())
    assert value["validation"]["source_preparation_directory"] == str(directory)
    assert plan["max_total_requests"] == 132 and plan["max_verification_requests"] == 44


def test_recorded_source_preparation_time_is_verified_copied_and_included(prepared_full, tmp_path):
    _, source, _, _ = prepared_full
    source_run = json.loads((source/"run.json").read_text())
    hashes = {str(n): json.loads((source/"pdf/pages"/f"{n:05d}.json").read_text())["prepared_page_sha256"] for n in range(1, 45)}
    receipt = {"configuration": source_run["preparation_configuration"], "source_pdf_sha256": source_run["document"]["pdf_sha256"],
        "prepared_page_hashes": hashes, "prepared_pages": 44, "duration_seconds": 80.5, "model_api_calls": 0,
        "code_unchanged_during_preparation": True}
    path = source/"preparation.finished.json"
    atomic_json(path, receipt)
    result = full.prepare(tmp_path/"timed-full", source)
    assert result["source_preparation_seconds"] == 80.5
    assert result["preprocessing_seconds"] == 80.5+result["copy_and_input_build_seconds"]
    copied = tmp_path/"timed-full"/result["source_preparation_receipt"]["copied_receipt"]
    assert copied.read_bytes() == path.read_bytes()
    assert result["source_preparation_receipt"]["receipt_sha256"] == digest(path.read_bytes())


@pytest.mark.parametrize("change", ["configuration", "source_pdf_sha256", "prepared_page_hashes"])
def test_wrong_source_preparation_receipt_cannot_supply_timing(prepared_full, tmp_path, change):
    _, source, _, _ = prepared_full
    original = json.loads((source/"run.json").read_text())
    receipt = {"configuration": original["preparation_configuration"], "source_pdf_sha256": original["document"]["pdf_sha256"],
        "prepared_page_hashes": {str(n): json.loads((source/"pdf/pages"/f"{n:05d}.json").read_text())["prepared_page_sha256"] for n in range(1, 45)},
        "prepared_pages": 44, "duration_seconds": 80, "model_api_calls": 0}
    receipt[change] = {} if change != "source_pdf_sha256" else "different-pdf"
    atomic_json(source/"preparation.finished.json", receipt)
    with pytest.raises(ValueError, match="receipt differs"):
        full.prepare(tmp_path/"bad-timed-full", source)


def test_legacy_preparation_duration_stays_explicitly_unavailable(prepared_full):
    _, _, run, _ = prepared_full
    assert run["source_preparation_seconds"] is None and run["preprocessing_seconds"] is None
    assert run["copy_and_input_build_seconds"] >= 0
    assert run["source_preparation_receipt"]["status"] == "Unavailable / Not recorded"


def test_explicit_fresh_rules3_preparation_freezes_v6_without_changing_old_pilot(prepared_full, tmp_path):
    _, source, old_run, _ = prepared_full
    fresh, destination = tmp_path/"fresh-rules3", tmp_path/"full-rules3"
    shutil.copytree(source/"pdf", fresh/"pdf")
    config = replace(PreparationConfiguration(), content_rules_version=3)
    atomic_json(fresh/"pdf/diagnostics.json", {"configuration": config.snapshot(), "pages": []})
    for n in range(1, 45):
        path = fresh/"pdf/pages"/f"{n:05d}.json"
        value = json.loads(path.read_text());value["content_rules_version"] = 3
        value["prepared_page_sha256"] = digest({k:v for k,v in value.items() if k != "prepared_page_sha256"})
        atomic_json(path, value)
    old_prompt = json.loads((source/"run.json").read_text())["prompt"]
    run = full.prepare(destination, source, preparation_directory=fresh)
    _, plan = full._load(destination)
    assert run["preparation_configuration"]["content_rules_version"] == plan["content_rules_version"] == 3
    assert run["prompt"]["version"] == prompt_version("text_and_chart_tables", 3) != old_prompt["version"]
    assert run["prompt"]["text"] == instructions(False, "text_and_chart_tables", 3)
    assert json.loads((source/"run.json").read_text())["prompt"] == old_prompt
    assert run["requested_models"][0]["parameters"] == run["requested_models"][1]["parameters"]


def test_durable_global_per_case_page_round_caps_reach_at_most_220(prepared_full):
    directory, _, run, plan = prepared_full
    budget = full.FullBudget(directory, "extract", run, plan)
    for n in range(1, 45):
        for case in ("C0001", "C0002"):
            budget.reserve(payload(directory, run, n), case, case)
    with pytest.raises(ValueError, match="duplicate"):
        budget.reserve(payload(directory, run, 1), "extra", "C0001")
    for r in range(1, 4):
        verifier = full.FullBudget(directory, "verify", run, plan, round_index=r)
        for n in range(1, 45): verifier.reserve(payload(directory, run, n, True), f"V{n}")
        with pytest.raises(ValueError, match="duplicate"):
            verifier.reserve(payload(directory, run, 1, True), "another")
    assert verifier.counts == {"primary": 88, "verification": 132}
    assert len(json.loads((directory/"request-budget.json").read_text())["reservations"]) == 220
    with pytest.raises(ValueError): full.FullBudget(directory, "verify", run, plan, round_index=4)


@pytest.mark.parametrize("change", ["outside", "source", "effort", "model", "schema"])
def test_unsafe_scope_or_payload_changes_do_not_consume_budget(prepared_full, change):
    directory, _, run, plan = prepared_full
    value = payload(directory, run, 1)
    if change == "outside":
        meta = json.loads(value["input"][0]["content"][0]["text"]);meta["assigned_pdf_page_number"] = 45
        value["input"][0]["content"][0]["text"] = json.dumps(meta)
    elif change == "source": value["input"].append({"role": "user", "content": [{"type": "input_text", "text": "reference gold"}]})
    elif change == "effort": value["reasoning"]["effort"] = "high"
    elif change == "model": value["model"] = "another-model"
    elif change == "schema": value["text"]["format"]["strict"] = False
    budget = full.FullBudget(directory, "extract", run, plan)
    with pytest.raises(ValueError): budget.reserve(value, "client", "C0001")
    assert budget.counts["primary"] == 0


class TransportError(RuntimeError):
    def __init__(self, status, message):
        super().__init__(message);self.status_code = status


def test_fatal_auth_latches_one_case_before_http_but_other_case_can_finish(prepared_full):
    directory, _, run, plan = prepared_full
    sent = []

    def client_factory(key, params):
        def send(**request):
            saved = json.loads((directory/"request-budget.json").read_text())
            assert len(saved["reservations"]) == len(sent)+1
            sent.append(request)
            if len(sent) == 1: raise TransportError(401, "Authentication failed")
            return "ok"
        return SimpleNamespace(responses=SimpleNamespace(create=send), close=lambda: None)

    budget = full.FullBudget(directory, "extract", run, plan, client_factory=client_factory)
    a = budget.client("offline-key", full.PRIMARY, case_id="C0001")
    with pytest.raises(TransportError): a.responses.create(**payload(directory, run, 1))
    with pytest.raises(full.BenchmarkCallError, match="Not attempted"):
        a.responses.create(**payload(directory, run, 2))
    b = budget.client("offline-key", full.PRIMARY, case_id="C0002")
    assert b.responses.create(**payload(directory, run, 2)) == "ok"
    assert budget.counts["primary"] == 2 and len(sent) == 2
    assert len(budget.ledger["fatal_transports"]) == 1


@pytest.mark.parametrize("message,fatal", [("Unsupported reasoning.effort value for model", True),
    ("This model does not support structured outputs", True), ("Unsupported image format in input image_url", False)])
def test_only_global_unsupported_settings_are_fatal(message, fatal):
    assert full.fatal_transport_error(TransportError(400, message)) is fatal


def test_unbounded_tampered_plan_and_duplicate_phases_are_rejected(prepared_full):
    directory, _, run, plan = prepared_full
    changed = {**plan, "max_verification_rounds": 4, "max_verification_requests": 176, "max_total_requests": 264}
    with pytest.raises(ValueError, match="220"):
        full.FullBudget(directory, "verify", run, changed, round_index=1)
    full._claim(directory, "extract")
    with pytest.raises(FileExistsError): full._claim(directory, "extract")
    run["status"] = "running";atomic_json(directory/"run.json", run)
    with pytest.raises(ValueError, match="already started"): full.extract(directory)


def test_candidate_hash_changes_and_equal_blocker_counts_are_not_progress():
    before = {"unresolved_pages": [1, 2], "blocking_evidence_total": 12, "candidate_sha256": "first"}
    assert not full.made_progress(before, {**before, "candidate_sha256": "different"})
    assert full.made_progress(before, {**before, "blocking_evidence_total": 11})
    assert full.made_progress(before, {**before, "unresolved_pages": [2]})


def test_first_round_encoding_only_disagreement_gets_one_source_check(monkeypatch):
    from .conftest import page
    candidate = page()
    details = {k: True for k in ("ordered_text_equal", "token_occurrences_equal", "table_structure_equal", "list_structure_equal", "printed_page_label_equal")}
    run = {"workflow": {"comparison": [{"pdf_page_number": 1, "differences": ["content_structure"], "details": details}],
        "verifications": [], "raw_case_ids": ["A", "B"], "candidates": {"A": {"pages": [candidate]}, "B": {"pages": [deepcopy(candidate)]}}}}
    snapshot = {"unresolved_pages": [1], "audits": [{"pdf_page_number": 1, "flags": []}]}
    monkeypatch.setattr(full, "automatic_verification_queue", lambda run: [])
    queue, reasons = full.verification_selection(run, snapshot, 1)
    assert queue == [1] and reasons[0]["reason"] == "one_source_verification_for_encoding_only_disagreement"
    assert full.verification_selection(run, snapshot, 2)[0] == []
    snapshot["audits"][0]["flags"] = ["unresolved_compact_visual_region"]
    assert full.verification_selection(run, snapshot, 1)[0] == []


def test_whole_page_draft_retention_blocks_source_spelling_regression_in_table():
    from .conftest import page, block
    from .test_source_diagnostics import prepared, region
    cell = {"row": 0, "column": 0, "text": "Cofee break", "row_span": 1, "column_span": 1,
        "is_header": False, "bbox": None, "uncertainty_notes": []}
    old = page(blocks=[block("", block_type="table", source_region_ids=["N1"],
        table={"row_count": 1, "column_count": 1, "cells": [cell], "uncertainty_notes": []})])
    new = deepcopy(old);new["blocks"][0]["table"]["cells"][0]["text"] = "Coffee break"
    prep = prepared([region("N1", "Cofee break", 40, 100)])
    history = [{"verification_id": "V1", "calls": [{"output_text": json.dumps(new)}]}]
    run = {"workflow": {"raw_case_ids": ["A", "B"], "candidates": {"A": {"pages": [old]}, "B": {"pages": [deepcopy(old)]}, "V1": {"pages": [new]}},
        "selections": {"1": {"candidate_id": "V1", "accepted": False, "verification": "V1"}}, "verifications": deepcopy(history)}}
    original_candidates = deepcopy(run["workflow"]["candidates"])
    rows = full.retain_better_drafts(run, {"1": {"candidate_id": "A", "accepted": False}}, [prep])
    assert rows[0]["reverted_to_previous_whole_page"] is True
    assert rows[0]["worsened_evidence"] == ["native_missing_occurrences"]
    assert rows[0]["previous"]["page_sha256"] == digest(old)
    assert rows[0]["proposed"]["page_sha256"] == digest(new)
    assert run["workflow"]["selections"]["1"]["candidate_id"] == "A"
    assert run["workflow"]["selections"]["1"]["accepted"] is False
    assert run["workflow"]["verifications"] == history
    assert run["workflow"]["candidates"] == original_candidates


def test_reverted_whole_page_saves_through_real_assembler_without_changing_raw_or_history(prepared_full):
    from .conftest import page, block
    from .test_source_diagnostics import prepared, region

    directory, _, run, _ = prepared_full
    cell = {"row": 0, "column": 0, "text": "Cofee break", "row_span": 1, "column_span": 1,
        "is_header": False, "bbox": None, "uncertainty_notes": []}
    old = page(blocks=[block("", block_type="table", source_region_ids=["N1"],
        table={"row_count": 1, "column_count": 1, "cells": [cell], "uncertainty_notes": []})])
    new = deepcopy(old);new["blocks"][0]["table"]["cells"][0]["text"] = "Coffee break"
    prep = prepared([region("N1", "Cofee break", 40, 100)])
    pages = [old]+[page(f"Source page {n}", number=n) for n in range(2, 45)]
    for value in pages[1:]:
        value["blocks"][0]["block_id"] = f"P{value['pdf_page_number']:05d}-B1"
    document = {"schema_version": "pdf-content-v1", **run["document"], "pages": pages}
    catalog = run["requested_models"][0]["catalog"]
    run["models"] = [{"case_id": case, "model_id": full.MODEL, "document": deepcopy(document),
        "calls": [], "cost": {"total_estimated_cost": 0}, "input_manifest": deepcopy(run["input_manifest"]),
        "configuration": {"catalog": catalog, "parameters": full.PRIMARY.snapshot()}}
        for case in ("C0001", "C0002")]
    atomic_json(directory/"run.json", run)
    raw = (directory/"run.json").read_bytes()
    full.initialize_workflow(run)
    state = run["workflow"]
    state["selections"]["1"].update(accepted=False, reason="Source review pending", verification="pending")
    before = deepcopy(state["selections"])
    proposed = {**deepcopy(document), "pages": [new]}
    record = {"verification_id": "V1", "pdf_page_number": 1, "status": "unresolved", "calls": [],
        "errors": [], "cost": {"total_estimated_cost": 0}, "candidate_sha256": digest(proposed)}
    atomic_json(directory/"verification/V1.json", record)
    frozen_record = (directory/"verification/V1.json").read_bytes()
    state["verifications"].append(deepcopy(record))
    state["candidates"]["V1"] = proposed
    state["candidate_labels"]["V1"] = "Source-verifier proposal"
    state["selections"]["1"] = {"candidate_id": "V1", "accepted": False,
        "reason": "Proposed spelling", "verification": "V1"}

    rows = full.retain_better_drafts(run, before, [prep])
    assert rows[0]["reverted_to_previous_whole_page"] and rows[0]["proposed_verification_id"] == "V1"
    paths = full.save_workflow(run, exports=False)
    saved = json.loads(paths["json"].read_text())
    assert saved["assembly"]["document"]["pages"][0] == old
    assert 1 in saved["assembly"]["unresolved_pages"]
    assert saved["selections"]["1"]["candidate_id"] == "C0001"
    assert set(saved["selections"]["1"]) == {"candidate_id", "accepted", "reason", "verification"}
    assert saved["candidates"]["V1"] == proposed and saved["verifications"] == [record]
    assert (directory/"run.json").read_bytes() == raw
    assert (directory/"verification/V1.json").read_bytes() == frozen_record


def test_fewer_uncertainty_notes_alone_neither_choose_a_best_draft_nor_count_as_progress(monkeypatch):
    from .conftest import page
    old = page(uncertainty_notes=["Uncertain visual lettering remains."])
    old["status"] = "partial"
    new = page()
    run = {"workflow": {"raw_case_ids": ["A", "B"], "candidates": {"A": {"pages": [old]}, "B": {"pages": [old]}, "V1": {"pages": [new]}},
        "selections": {"1": {"candidate_id": "V1", "accepted": False}}, "verifications": []}}
    monkeypatch.setattr(full, "audit_page", lambda p, source: {"flags": [], "native_text_agreement": {"missing_word_occurrences": 0}})
    rows = full.retain_better_drafts(run, {"1": {"candidate_id": "A", "accepted": False}}, [{"pdf_page_number": 1}])
    assert rows[0]["improved_evidence"] == [] and rows[0]["reverted_to_previous_whole_page"] is False
    assert run["workflow"]["selections"]["1"]["accepted"] is False
    run["workflow"]["assembly"] = {"unresolved_pages": [1], "document": {"pages": [old]}}
    before = full.progress_snapshot(run, [{"pdf_page_number": 1}])
    run["workflow"]["assembly"]["document"]["pages"] = [new]
    after = full.progress_snapshot(run, [{"pdf_page_number": 1}])
    assert before["measured_blockers"]["substantive_uncertainty_notes"] > after["measured_blockers"]["substantive_uncertainty_notes"]
    assert not full.made_progress(before, after)


def test_http_attempt_metadata_preserves_raw_calls_and_distinguishes_rounds():
    calls = [{"case_id": "V1", "call_id": "call-1", "page_ids": ["P00001"]}]
    original = deepcopy(calls)
    ledger = [{"kind": "verification", "pdf_page_number": 1, "round_index": 1}]
    assert full._http_attempts(calls, ledger, round_index=1)[0]["http_attempted"] is True
    assert full._http_attempts(calls, ledger, round_index=2)[0]["http_attempted"] is False
    assert calls == original


@pytest.mark.parametrize("control", [{"stop_requested": True, "reason": "User revised picture scope"},
    {"stop_requested": "false", "reason": "Malformed control must fail closed"}])
def test_operator_stop_preserves_inputs_and_prevents_http_and_budget_consumption(prepared_full, control):
    directory, _, run, plan = prepared_full
    before = (directory/"run.json").read_bytes()
    called = []
    def factory(*args):
        return SimpleNamespace(responses=SimpleNamespace(create=lambda **kwargs: called.append(kwargs)), close=lambda: None)
    budget = full.FullBudget(directory, "extract", run, plan, client_factory=factory)
    client = budget.client("unused", full.PRIMARY, case_id="C0001")
    atomic_json(directory/"autorun-control.json", control)
    with pytest.raises(full.BenchmarkCallError, match="operator stop"):
        client.responses.create(**payload(directory, run, 1))
    assert called == [] and budget.counts == {"primary": 0, "verification": 0}
    assert (directory/"run.json").read_bytes() == before


def test_verification_access_failure_stays_latched_across_rounds(prepared_full):
    directory, _, run, plan = prepared_full
    called = []
    def factory(*args):
        def create(**kwargs):
            called.append(kwargs)
            raise full.BenchmarkCallError("Model access denied", "model_access")
        return SimpleNamespace(responses=SimpleNamespace(create=create), close=lambda: None)
    first = full.FullBudget(directory, "verify", run, plan, round_index=1, client_factory=factory)
    with pytest.raises(full.BenchmarkCallError, match="access denied"):
        first.client("unused", full.VERIFIER).responses.create(**payload(directory, run, 1, verification=True))
    second = full.FullBudget(directory, "verify", run, plan, round_index=2, client_factory=factory)
    with pytest.raises(full.BenchmarkCallError, match="fatal transport failure"):
        second.client("unused", full.VERIFIER).responses.create(**payload(directory, run, 2, verification=True))
    assert len(called) == 1 and second.counts["verification"] == 1


@pytest.mark.parametrize("scores,stop,rounds", [([10, 10], "stagnation_no_reduction_in_unresolved_pages_or_blocking_evidence", 1),
    ([10, 9, 9, 8, 8, 7], "verification_round_limit", 3)])
def test_verify_loop_is_bounded_and_stops_on_objective_stagnation(prepared_full, monkeypatch, scores, stop, rounds):
    directory, _, run, _ = prepared_full
    run.update(models=[{"calls": [], "transport_attempts": []}, {"calls": [], "transport_attempts": []}], total_duration_seconds=1)
    atomic_json(directory/"run.json", run);full._finished(directory, "extract")
    monkeypatch.setattr(full, "key_from_local_configuration", lambda: "offline-key")

    def initialize(run, **kwargs):
        assert kwargs["max_verification_rounds"] == 3 and kwargs["verification_workers"] == 2
        run["workflow"] = {"assembly": {"unresolved_pages": [1]}, "verifications": [], "comparison": [], "selections": {}}

    def save(run, **kwargs):
        atomic_json(directory/"workflow.json", run["workflow"])
        return {"json": directory/"workflow.json"}

    values = iter(scores)
    monkeypatch.setattr(full, "initialize_workflow", initialize)
    monkeypatch.setattr(full, "save_workflow", save)
    monkeypatch.setattr(full, "progress_snapshot", lambda run, prepared: {"unresolved_pages": [1], "blocking_evidence_total": next(values), "audits": []})
    monkeypatch.setattr(full, "verification_selection", lambda run, before, round_index: ([1], [{"reason": "offline fixture"}]))
    attempted = []
    monkeypatch.setattr(full, "verify_pages", lambda run, queue, **kwargs: attempted.append(queue))
    report = full.verify(directory)
    assert len(attempted) == rounds and report["rounds_completed"] == rounds and report["stop_reason"] == stop
    assert report["model_requests"]["total"] == 0 and report["human_approvals"] == 0
    with pytest.raises(ValueError, match="cannot be repeated"): full.verify(directory)
