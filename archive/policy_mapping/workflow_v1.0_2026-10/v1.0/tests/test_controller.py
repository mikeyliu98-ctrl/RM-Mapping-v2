"""Offline durable-run controls, independent stage checkpoints, and cost guards."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import threading

import pytest
from pydantic import BaseModel, ConfigDict

from policy_mapping_workflow import controller
from policy_mapping_workflow.catalog import cost_summary
from policy_mapping_workflow.errors import WorkflowBudgetReached, WorkflowStopped
from policy_mapping_workflow.storage import atomic_json, digest, read_json
from policy_mapping_workflow.tests.test_importer_profiles import document, write_source
from policy_mapping_workflow.tests.test_transport import FakeClient, FakeResponse


PRICING = {"frozen_at": "2026-10-23T00:00:00Z", "models": {"gpt-6-luna": {
    "model_id": "gpt-6-luna", "provider": "openai",
    "pricing": {"status": "verified", "input": 1.0, "cached_input": 0.1,
                "output": 2.0, "currency": "USD", "unit": "per_million_tokens"}}}}


class OfflineBridge:
    def __init__(self, *, fail=None):
        self.stages = []
        self.inputs = []
        self.fail = fail

    def run(self, stage, inputs, context):
        self.stages.append(stage)
        self.inputs.append(deepcopy(inputs))
        context["check_cancel"]()
        context["logger"].log_event(pipeline_stage=stage, event_type="OFFLINE_STAGE_OBSERVED",
            status="PASSED", summary=f"Observed offline {stage} checkpoint.",
            payload={"upstream": sorted(inputs["previous"])})
        if self.fail == stage:
            raise RuntimeError("Offline bridge failure sk-controller-sensitive-token")
        return {"stage": stage, "documents": [{"source_id": d["source_id"]} for d in inputs["documents"]],
                "partial": False, "summary": {"documents": len(inputs["documents"])},
                "upstream": sorted(inputs["previous"])}


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    text: str


class CallingBridge:
    def run(self, stage, inputs, context):
        factory = context["agent_factory"]
        factory.call(agent_name="action_extraction", agent_number=1,
            parameters=factory.settings["agents"]["agent1"], instructions="Offline instructions",
            output_model=Answer, input_items=[{"role": "user", "content": [{"type": "input_text", "text": "Source text"}]}],
            audit_context={"pipeline_stage": stage, "source_id": "D001", "page_ids": ["D001-P00001"]})
        return {"partial": False}


@pytest.fixture
def frozen_run(tmp_path, monkeypatch):
    # Freeze a small stable provenance value. This isolates tests from other
    # developers editing code while preserving the exact code-change gate.
    code = {"files": {"offline-controller.py": "a"*64}, "sha256": "b"*64}
    monkeypatch.setattr(controller, "_code_provenance", lambda: deepcopy(code))
    monkeypatch.setattr(controller, "pricing_snapshot", lambda settings: deepcopy(PRICING))
    source = write_source(tmp_path / "source", document(), handoff=False)
    def create(settings=None):
        return controller.create_run([source], "Ethiopia", settings=settings, output_root=tmp_path / "runs")
    return create


def no_client(*args, **kwargs):
    raise AssertionError("Controller tests must not construct an API client")


def execute(directory, bridge=None, **kwargs):
    return controller.execute_run(directory, bridge=bridge or OfflineBridge(), client_factory=no_client, **kwargs)


def manifest(directory):
    return read_json(Path(directory) / "manifest.json")


def test_create_freezes_sources_rules_settings_and_import_without_api(frozen_run):
    directory = frozen_run()
    state = controller.load_run(directory)
    assert state["status"] == "ready" and state["api_calls"] == 0
    assert state["stages"]["import"]["status"] in controller.SUCCESS
    assert state["stages"]["actions"]["status"] == "pending"
    configuration = read_json(directory / "configuration.json")
    assert state["settings"] == configuration["settings"]
    assert configuration["settings"]["agents"]["agent1"]["model"] == "gpt-6-luna"
    assert configuration["settings"]["agents"]["agent5"]["reasoning_effort"] == "high"
    assert configuration["settings"]["table_reader"]["model"] == "gpt-6-luna"
    assert configuration["settings"]["pdf_extraction"]["backend"] == "local"
    assert directory.name.endswith("gpt-6-luna")
    assert len(state["documents"][0]["units"]) == 1
    assert all((directory / relative).is_file() for relative in state["frozen_files"])
    assert any(row["event_type"] == "INPUTS_FROZEN" for row in controller.log_events(directory))


def test_run_all_and_pause_resume_use_same_directory_and_preserve_checkpoints(frozen_run):
    directory = frozen_run()
    first = OfflineBridge()
    paused = execute(directory, first, stop_after="evidence")
    assert paused["status"] == "paused"
    assert first.stages == ["actions", "targets", "evidence"]
    original = Path(paused["stages"]["actions"]["output_path"]).read_bytes()
    resumed = OfflineBridge()
    complete = execute(directory, resumed)
    assert resumed.stages == ["mapping", "closure", "export"]
    assert complete["status"] == "completed" and complete["directory"] == str(directory)
    assert Path(complete["stages"]["actions"]["output_path"]).read_bytes() == original
    assert len(complete["stages"]["actions"]["attempts"]) == 1
    before = len(controller.log_events(directory))
    assert execute(directory, OfflineBridge())["status"] == "completed"
    assert len(controller.log_events(directory)) == before


def test_action_and_target_branches_are_independently_runnable(frozen_run):
    directory = frozen_run()
    target = OfflineBridge()
    one = execute(directory, target, stages=["targets"])
    assert target.stages == ["targets"] and one["stages"]["actions"]["status"] == "pending"
    assert target.inputs[0]["previous"].keys() == {"import"}
    two = execute(directory, stages=["actions"])
    assert two["stages"]["targets"]["status"] in controller.SUCCESS
    evidence = OfflineBridge()
    execute(directory, evidence, stages=["evidence"])
    assert set(evidence.inputs[0]["previous"]) == {"import", "actions", "targets"}


def test_rerun_invalidates_only_descendants_and_preserves_all_old_attempt_files(frozen_run):
    directory = frozen_run()
    complete = execute(directory)
    saved = {stage: Path(record["output_path"]).read_bytes()
             for stage, record in complete["stages"].items() if record.get("output_path")}
    previous_target_hash = complete["stages"]["targets"]["output_sha256"]
    revised = execute(directory, stages=["actions"])
    assert len(revised["stages"]["actions"]["attempts"]) == 2
    assert revised["stages"]["targets"]["output_sha256"] == previous_target_hash
    for stage in ("evidence", "mapping", "closure", "export"):
        record = revised["stages"][stage]
        assert record["status"] == "stale" and record["output_path"] is None
        assert len(record["attempts"]) == 1
        old = Path(record["attempts"][0]["directory"]) / "output.json"
        assert old.read_bytes() == saved[stage]
    assert any(row["event_type"] == "DOWNSTREAM_INVALIDATED" for row in controller.log_events(directory))
    resumed = execute(directory)
    assert resumed["status"] == "completed"
    assert len(resumed["stages"]["export"]["attempts"]) == 2


def test_missing_prerequisite_blocks_stage_before_bridge_or_new_attempt(frozen_run):
    directory = frozen_run()
    fake = OfflineBridge()
    with pytest.raises(ValueError, match="requires completed or usable partial checkpoints: actions, targets"):
        execute(directory, fake, stages=["evidence"])
    assert not fake.stages
    assert not manifest(directory)["stages"]["evidence"]["attempts"]
    assert not list((directory / "calls").glob("*.json"))


@pytest.mark.parametrize("target", ["input", "settings", "profile", "code"])
def test_changed_frozen_inputs_settings_rules_or_code_are_rejected(frozen_run, monkeypatch, target):
    directory = frozen_run()
    if target == "input":
        path = directory / "inputs/imported.json"
        value = read_json(path)
        value["documents"][0]["units"][0]["text"] = "Changed after import"
        atomic_json(path, value)
    elif target == "settings":
        state = manifest(directory)
        state["settings"]["agents"]["agent1"]["reasoning_effort"] = "high"
        atomic_json(directory / "manifest.json", state)
    elif target == "profile":
        with (directory / "profile/action_extraction.txt").open("a") as handle:
            handle.write("Changed policy rules")
    else:
        monkeypatch.setattr(controller, "_code_provenance", lambda: {"files": {}, "sha256": "changed"})
    fake = OfflineBridge()
    with pytest.raises(ValueError, match="changed"):
        execute(directory, fake, stages=["actions"])
    assert not fake.stages
    assert not manifest(directory)["stages"]["actions"]["attempts"]


def test_modified_parent_checkpoint_cannot_feed_a_later_stage(frozen_run):
    directory = frozen_run()
    state = execute(directory, stages=["actions", "targets"])
    path = Path(state["stages"]["actions"]["output_path"])
    value = read_json(path)
    value["documents"].append({"source_id": "wrong-source"})
    atomic_json(path, value)
    fake = OfflineBridge()
    with pytest.raises(ValueError, match="actions checkpoint was modified"):
        execute(directory, fake, stages=["evidence"])
    assert not fake.stages
    assert not manifest(directory)["stages"]["evidence"]["attempts"]


def test_process_lock_blocks_duplicate_worker_without_changing_manifest(frozen_run):
    directory = frozen_run()
    before = (directory / "manifest.json").read_bytes()
    script = ("import sys\nfrom policy_mapping_workflow.controller import _lease\n"
              "lease = _lease(sys.argv[1])\nprint('locked', flush=True)\n"
              "sys.stdin.readline()\nlease.close()\n")
    process = subprocess.Popen([sys.executable, "-c", script, str(directory)],
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        assert process.stdout.readline().strip() == "locked"
        assert controller.job_status(directory)["running"]
        with pytest.raises(RuntimeError, match="active worker"):
            execute(directory, stages=["actions"])
        with pytest.raises(RuntimeError, match="active worker"):
            controller.start_run(directory, {})
        assert (directory / "manifest.json").read_bytes() == before
    finally:
        process.communicate("release\n", timeout=10)
    assert process.returncode == 0
    assert not controller.job_status(directory)["running"]
    assert execute(directory, stages=["actions"])["status"] == "paused"


def test_orphaned_running_stage_is_recovered_and_resumed_as_new_attempt(frozen_run):
    directory = frozen_run()
    execute(directory, stages=["actions"])
    state = manifest(directory)
    attempt_dir = directory / "stages/targets/attempt-0001"
    attempt = {"attempt": 1, "directory": str(attempt_dir), "status": "running", "started_at": state["created_at"]}
    atomic_json(attempt_dir / "attempt.json", attempt)
    state["stages"]["targets"].update(status="running", current_attempt=1, attempts=[attempt])
    state["status"] = "running"
    atomic_json(directory / "manifest.json", state)
    recovered = controller.load_run(directory)
    assert recovered["status"] == "interrupted"
    assert recovered["stages"]["targets"]["status"] == "interrupted"
    assert read_json(attempt_dir / "attempt.json")["status"] == "interrupted"
    resumed = execute(directory, stages=["targets"])
    assert [a["status"] for a in resumed["stages"]["targets"]["attempts"]] == ["interrupted", "completed"]
    assert len(resumed["stages"]["actions"]["attempts"]) == 1


def test_bridge_failure_keeps_complete_inputs_and_redacted_failed_attempt(frozen_run):
    directory = frozen_run()
    with pytest.raises(RuntimeError, match="Offline bridge failure"):
        execute(directory, OfflineBridge(fail="actions"), stages=["actions"])
    failed = manifest(directory)
    stage = failed["stages"]["actions"]
    attempt_dir = Path(stage["attempts"][0]["directory"])
    assert stage["status"] == "failed" and (attempt_dir / "input.json").is_file()
    assert read_json(attempt_dir / "attempt.json")["status"] == "failed"
    assert "sk-controller-sensitive-token" not in (attempt_dir / "attempt.json").read_text()
    assert not (attempt_dir / "output.json").exists()
    resumed = execute(directory, stages=["actions"])
    assert [a["status"] for a in resumed["stages"]["actions"]["attempts"]] == ["failed", "completed"]
    assert any(row["event_type"] == "STAGE_COMPLETED" for row in controller.log_events(directory))


def test_stop_request_prevents_stage_and_api_client_construction(frozen_run):
    directory = frozen_run()
    controller.request_stop(directory)
    fake = OfflineBridge()
    with pytest.raises(WorkflowStopped):
        execute(directory, fake)
    assert not fake.stages and not manifest(directory)["stages"]["actions"]["attempts"]
    assert controller.job_status(directory)["stop_requested"]
    assert controller.load_run(directory)["status"] == "stopped"
    assert not list((directory / "calls").glob("*.json"))


def test_inflight_parallel_stage_stop_retains_attempts_and_prevents_evidence(frozen_run, monkeypatch):
    directory = frozen_run()
    entered, release = {key: threading.Event() for key in ('actions', 'targets')}, threading.Event()
    class WaitingBridge(OfflineBridge):
        def run(self, stage, inputs, context):
            entered[stage].set()
            assert release.wait(5)
            return super().run(stage, inputs, context)
    fake = WaitingBridge()
    monkeypatch.setattr("policy_mapping_workflow.bridge.Bridge", lambda: fake)
    job_id = controller.start_run(directory, {}, stages=["actions", "targets"])
    assert job_id and all(event.wait(5) for event in entered.values())
    assert controller.job_status(directory)["running"]
    controller.request_stop(directory)
    release.set()
    controller._JOBS[str(directory)]["thread"].join(10)
    state = controller.load_run(directory)
    assert state["status"] == "stopped"
    assert state["stages"]["actions"]["status"] == "interrupted"
    assert state["stages"]["targets"]["status"] == "interrupted"
    assert state["stages"]["evidence"]["status"] == "pending"
    assert not controller.job_status(directory)["running"]
    # start_run explicitly resumes after a user stop; completed checkpoints are
    # retained and the failed/interrupted stage receives a fresh attempt.
    monkeypatch.setattr("policy_mapping_workflow.bridge.Bridge", OfflineBridge)
    controller.start_run(directory, {}, stages=["actions"])
    controller._JOBS[str(directory)]["thread"].join(10)
    assert len(controller.load_run(directory)["stages"]["actions"]["attempts"]) == 2


def call_record(*, usage=None, status="succeeded", model="gpt-6-luna"):
    return {"model": model, "status": status,
            "usage": {"input_tokens": 100, "cached_input_tokens": 0, "output_tokens": 20} if usage == "known" else usage}


def test_cost_summary_distinguishes_reported_zero_unknown_and_known_subtotal(frozen_run):
    assert cost_summary([], PRICING)["total_estimated_cost"] == 0
    known = call_record(usage="known")
    one = cost_summary([known], PRICING)
    assert one["usage_complete"] and one["total_estimated_cost"] == pytest.approx(0.00014)
    mixed = cost_summary([known, call_record(status="failed")], PRICING)
    assert mixed["total_estimated_cost"] is None and not mixed["usage_complete"]
    assert mixed["known_estimated_cost"] == pytest.approx(0.00014)
    assert "unavailable" in mixed["status"]
    unavailable = cost_summary([call_record(usage="known", model="custom-model")], PRICING)
    assert unavailable["total_estimated_cost"] is None
    directory = frozen_run()
    atomic_json(directory / "calls/known.json", known)
    atomic_json(directory / "calls/unknown.json", call_record(status="failed"))
    state = controller.load_run(directory)
    assert state["api_calls"] == 2 and state["cost"]["total_estimated_cost"] is None


def test_controller_injects_mock_transport_with_frozen_settings_and_complete_call_receipt(frozen_run):
    directory = frozen_run({"agents": {"agent1": {"reasoning_effort": "medium", "attempts": 1}}})
    client = FakeClient([FakeResponse('{"text":"Unchanged source wording"}')])
    constructed = []
    secret = "opaque-controller-provider-key-never-persist"
    def client_factory(provider, key, parameters):
        constructed.append((provider, key, deepcopy(parameters)))
        return client
    state = controller.execute_run(directory, {"openai": secret}, stages=["actions"],
        bridge=CallingBridge(), client_factory=client_factory)
    assert state["status"] == "paused" and state["api_calls"] == 1
    assert constructed[0][0:2] == ("openai", secret)
    assert constructed[0][2]["reasoning_effort"] == "medium"
    assert client.requests[0]["model"] == "gpt-6-luna"
    assert client.requests[0]["reasoning"] == {"effort": "medium"}
    assert client.closed
    receipt = next((directory / "calls").glob("*.json"))
    call = read_json(receipt)
    assert call["status"] == "succeeded" and call["usage"]["cached_input_tokens"] == 4
    assert call["parsed_response"] == {"text": "Unchanged source wording"}
    request = read_json(directory / call["input_file"])
    assert request["logical"]["model"] == "gpt-6-luna"
    assert call["input_sha256"] == digest(request)
    assert state["cost"]["usage_complete"] and state["cost"]["total_estimated_cost"] > 0
    snapshot = read_json(directory / "audit-snapshot.json")
    assert snapshot["agent_io"][0]["status"] == "SUCCEEDED"
    assert snapshot["agent_io"][0]["agent_rule_version"] == "2.7"
    assert all(secret not in p.read_text() for p in directory.rglob("*.json"))


@pytest.mark.parametrize("guard", ["unknown_usage", "reached_cost", "call_limit", "unverified_pricing"])
def test_budget_and_call_guards_stop_before_another_physical_api_request(frozen_run, monkeypatch, guard):
    settings = {"budget_usd": 0.0001} if guard != "call_limit" else {"max_api_calls": 1}
    if guard == "unverified_pricing":
        monkeypatch.setattr(controller, "pricing_snapshot", lambda settings: {"models": {}})
    directory = frozen_run(settings)
    if guard == "unknown_usage":
        atomic_json(directory / "calls/prior.json", call_record(status="failed"))
    elif guard in {"reached_cost", "call_limit"}:
        atomic_json(directory / "calls/prior.json", call_record(usage="known"))
    with pytest.raises(WorkflowBudgetReached):
        execute(directory, CallingBridge(), stages=["actions"])
    state = controller.load_run(directory)
    assert state["status"] == "stopped" and state["stages"]["actions"]["status"] == "interrupted"
    assert len(list((directory / "calls").glob("*.json"))) == (0 if guard == "unverified_pricing" else 1)
