"""Real offline checkpoints for explicit, bounded first-round recovery."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from pdf_content_benchmark.storage import atomic_json, digest
from pdf_content_benchmark.validation import recover_full_autorun as recovery
from pdf_content_benchmark.validation import full_document_autorun as full
from .conftest import FakeResponse, page
from .test_full_document_autorun import prepared_full, payload


@pytest.fixture
def interrupted_round(prepared_full, monkeypatch):
    directory, _, run, plan = prepared_full
    prepared = []
    for n in range(1, 45):
        path = directory/"pdf/pages"/f"{n:05d}.json"
        value = json.loads(path.read_text())
        value.update(native_reliable=True, width_points=600, height_points=800,
            source_regions=[{"region_id": "N1", "kind": "native_line", "text": value["native_text"],
                "bbox": {"x0": 40., "y0": 100., "x1": 240., "y1": 110.}, "font_size": 10,
                "role": "body", "column": None, "band": 0}], table_hints=[], table_detection_candidates=[])
        value["prepared_page_sha256"] = digest({k:v for k,v in value.items() if k != "prepared_page_sha256"})
        atomic_json(path, value);prepared.append(value)
        run["input_manifest"][n-1]["prepared_page_sha256"] = value["prepared_page_sha256"]
    models = []
    for index in (1, 2):
        pages = [page(f"Source page {n}", number=n) for n in range(1, 45)]
        for value in pages:
            value["blocks"][0]["block_id"] = f"P{value['pdf_page_number']:05d}-B1"
            value["blocks"][0]["source_region_ids"] = ["N1"]
        if index == 2:
            for value in pages[:2]: value["blocks"][0]["text"] = "Wrong wording"
        document = {"schema_version": "pdf-content-v1", **run["document"], "pages": pages}
        models.append({"case_id": f"C{index:04d}", "model_id": full.MODEL, "document": document,
            "calls": [], "errors": [], "status": "completed", "duration_seconds": 1,
            "coverage": {"reported_complete_pages": list(range(1, 45)), "failed_or_unresolved_pages": [], "recovered_pages": []},
            "tokens": full.token_totals([]), "evaluation": full.evaluate(document, None),
            "transport_attempts": [], "cost": {"total_estimated_cost": 0, "status": "verified estimates"},
            "configuration": {"catalog": run["requested_models"][0]["catalog"], "parameters": full.PRIMARY.snapshot()},
            "input_manifest": deepcopy(run["input_manifest"]), "source_audit": full.audit_document(document, prepared)})
    run.update(models=models, status="completed", total_duration_seconds=1)
    plan["frozen_contract_sha256"] = digest(full._contract(run))
    atomic_json(directory/"full-plan.json", plan);atomic_json(directory/"run.json", run)
    rows = []
    for n in range(1, 45):
        for case in ("C0001", "C0002"):
            rows.append({"reservation": len(rows)+1, "kind": "primary", "phase": "extract",
                "round_index": 0, "pdf_page_number": n, "case_id": case,
                "request_sha256": digest(payload(directory, run, n)), "status": "consumed_before_http", "refunded_on_error": False})
    atomic_json(directory/"request-budget.json", {"pdf_pages": plan["pdf_pages"],
        "frozen_contract_sha256": plan["frozen_contract_sha256"], "reservations": rows})
    full._finished(directory, "extract")
    original_code = full._pilot_snapshot(directory, "verification")
    relative = "pdf_content_benchmark/validation/full_document_autorun.py"
    frozen = directory/"phase-code/verification"/relative
    frozen.parent.mkdir(parents=True, exist_ok=True);frozen.write_bytes((full.PROJECT/relative).read_bytes())
    original_code["supporting_files"][relative] = digest(frozen.read_bytes())
    atomic_json(directory/"phase-code/verification/snapshot.json", original_code)
    entry = deepcopy(run["requested_models"][0]["catalog"]);entry.pop("case_id", None)
    full.initialize_workflow(run, verification_entry=entry, verification_parameters=full.VERIFIER,
        max_verification_rounds=3, verification_workers=2)
    run["workflow"]["full_autorun_verification_code"] = original_code
    full.save_workflow(run, exports=False)
    assert full.automatic_verification_queue(run) == [1, 2]
    phase = {"accept_second": False, "sent": []}

    def client_factory(key, params):
        def create(**request):
            phase["sent"].append(deepcopy(request))
            number = json.loads(request["input"][0]["content"][0]["text"])["assigned_pdf_page_number"]
            decision = "accept_a" if number == 1 or phase["accept_second"] else "unresolved"
            return FakeResponse({"pdf_page_number": number, "decision": decision, "reason": "Offline source check",
                "source_evidence": ["N1"], "remaining_uncertainties": [] if decision == "accept_a" else ["Unresolved source wording"],
                "corrected_page": None}, full.MODEL)
        return SimpleNamespace(responses=SimpleNamespace(create=create), close=lambda: None)

    budget_class = full.FullBudget
    monkeypatch.setattr(full, "FullBudget", lambda *args, **kwargs: budget_class(*args, **kwargs, client_factory=client_factory))
    full._claim(directory, "verify");full._claim(directory, "verify_round_1")
    budget = full.FullBudget(directory, "verify", run, plan, round_index=1)
    full.verify_pages(run, [1, 2], api_key="offline", client_factory=budget.client, progress=lambda event: None)
    monkeypatch.setattr(recovery, "_pid_is_alive", lambda pid: False)
    monkeypatch.setattr(full, "key_from_local_configuration", lambda: pytest.fail("Offline finalization loaded credentials"))
    return directory, run, plan, phase


def test_finalization_is_offline_preserves_history_and_stops_superseded_scope(interrupted_round, tmp_path):
    directory, _, _, phase = interrupted_round
    raw = (directory/"run.json").read_bytes()
    budget = (directory/"request-budget.json").read_bytes()
    workflow = (directory/"workflow.json").read_bytes()
    calls = {str(p.relative_to(directory)):p.read_bytes() for p in (directory/"verification").rglob("*") if p.is_file()}
    old_code = full._hashes(directory/"phase-code/verification")
    evidence = tmp_path/"recovery-evidence"
    result = recovery.finalize_round1(directory, evidence, original_pid=987654)
    assert result["status"] == "complete" and result["new_api_calls"] == 0
    assert result["scope_status"] == "superseded" and result["further_old_scope_api_calls_prohibited"] is True
    assert len(phase["sent"]) == 2 and (directory/"run.json").read_bytes() == raw
    assert (directory/"request-budget.json").read_bytes() == budget
    assert (evidence/"workflow.json").read_bytes() == workflow
    assert full._hashes(directory/"phase-code/verification") == old_code
    assert {str(p.relative_to(directory)):p.read_bytes() for p in (directory/"verification").rglob("*") if p.is_file()} == calls
    record = json.loads((directory/"autorun-rounds/01.json").read_text())
    assert record["before"]["unresolved_pages"] == [1, 2] and record["after"]["unresolved_pages"] == [2]
    assert record["offline_recovery"]["before_selections_reconstructed_from_frozen_raw_run"]
    report = json.loads((directory/"autorun-report.json").read_text())
    assert report["stop_reason"] == "superseded_by_revised_picture_scope"
    assert report["model_requests"] == {"primary": 88, "verification": 2, "total": 90, "maximum": 220}
    assert report["unresolved_pages"] == [2] and report["human_approvals"] == 0


@pytest.mark.parametrize("mutation", ["record_running", "call_running", "record_missing_call", "queue_mismatch", "budget_missing", "budget_request_changed", "batch_missing", "raw_changed"])
def test_incomplete_or_ambiguous_checkpoints_fail_before_recovery_writes(interrupted_round, tmp_path, mutation):
    directory, _, _, _ = interrupted_round
    workflow = json.loads((directory/"workflow.json").read_text())
    record = workflow["verifications"][0]
    if mutation == "record_running": record["status"] = "running"
    elif mutation == "call_running": record["calls"][0]["status"] = "running"
    elif mutation == "record_missing_call": record["calls"] = []
    elif mutation == "queue_mismatch": record["pdf_page_number"] = 3
    elif mutation == "batch_missing": workflow["verification_batches"] = []
    elif mutation.startswith("budget"):
        budget = json.loads((directory/"request-budget.json").read_text())
        if mutation == "budget_missing": budget["reservations"].pop()
        else: budget["reservations"][-1]["request_sha256"] = "changed-request"
        atomic_json(directory/"request-budget.json", budget)
    elif mutation == "raw_changed":
        with (directory/"run.json").open("a") as stream: stream.write(" ")
    atomic_json(directory/"workflow.json", workflow)
    evidence = tmp_path/"should-not-exist"
    with pytest.raises(ValueError): recovery.finalize_round1(directory, evidence, original_pid=987654)
    assert not evidence.exists() and not (directory/"phases/recover_round1.started.json").exists()


def test_live_original_process_refuses_any_recovery(interrupted_round, tmp_path, monkeypatch):
    directory, _, _, _ = interrupted_round
    monkeypatch.setattr(recovery, "_pid_is_alive", lambda pid: True)
    with pytest.raises(ValueError, match="still running"):
        recovery.finalize_round1(directory, tmp_path/"evidence", original_pid=42)
    assert not (directory/"phases/recover_round1.started.json").exists()


def test_duplicate_finalization_is_never_silent(interrupted_round, tmp_path):
    directory, _, _, phase = interrupted_round
    recovery.finalize_round1(directory, tmp_path/"evidence", original_pid=987654)
    with pytest.raises(ValueError, match="unfinished first-round"):
        recovery.finalize_round1(directory, tmp_path/"second-evidence", original_pid=987654)
    assert len(phase["sent"]) == 2


def test_network_continuation_mode_does_not_exist(interrupted_round, tmp_path):
    directory, _, _, phase = interrupted_round
    recovery.finalize_round1(directory, tmp_path/"evidence", original_pid=987654)
    assert not hasattr(recovery, "continue_unused_rounds")
    with pytest.raises(SystemExit): recovery.main(["continue-unused-rounds", str(directory)])
    assert len(phase["sent"]) == 2 and not (directory/"phases/recover_continue_unused_rounds.started.json").exists()
