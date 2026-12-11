"""Offline scope, durability and phase guards for the bounded paid pilot."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace

from openai.lib._pydantic import to_strict_json_schema
import pytest

from pdf_content_benchmark import SCHEMA_VERSION
from pdf_content_benchmark.schemas import PageExtraction, schema_snapshot
from pdf_content_benchmark.storage import atomic_json, digest
from pdf_content_benchmark.validation import improvement_pilot as pilot


@pytest.fixture
def prepared_pilot(tmp_path, monkeypatch):
    source, destination = tmp_path/"source", tmp_path/"pilot"
    source.mkdir()
    pdf = b"offline mocked PDF source"
    (source/"source.pdf").write_bytes(pdf)
    entry = {"model_id": pilot.MODEL, "case_id": "C0001", "pricing": {"status": "verified", "input": .2, "output": 1.0}}
    source_run = {"document": {"document_id": "PDF-test", "filename": "fixture.pdf", "pdf_sha256": digest(pdf),
        "total_pdf_pages": 44, "bbox_coordinate_system": "PDF points"}, "models": [{"model_id": pilot.MODEL,
        "configuration": {"catalog": entry}}], "preparation_configuration": pilot.PreparationConfiguration().snapshot()}
    atomic_json(source/"run.json", source_run)
    preparations = []

    def no_client(*args, **kwargs):
        raise AssertionError("Preparation attempted to obtain a secret or API client")

    monkeypatch.setattr(pilot, "key_from_local_configuration", no_client)
    monkeypatch.setattr(pilot, "create_client", no_client)
    monkeypatch.setattr(pilot, "_snapshot", lambda directory, phase: {"sha256": "offline-snapshot", "phase": phase})

    def prepare_pdf(path, directory, config, progress):
        preparations.append((Path(path), config))
        values = []
        for number in range(1, 45):
            page = {"pdf_page_number": number, "native_text": f"Fresh source page {number}", "source_regions": [],
                "source_images": [], "content_rules_version": config.content_rules_version}
            page["prepared_page_sha256"] = digest(page)
            atomic_json(directory/"pdf/pages"/f"{number:05d}.json", page)
            values.append(page)
        return values, {"pages": [], "preparation_scope": "local all44"}

    def build_input(page, directory, config):
        metadata = {"assigned_pdf_page_number": page["pdf_page_number"], "native_text": page["native_text"], "transmitted_images": []}
        return [{"role": "user", "content": [{"type": "input_text", "text": json.dumps(metadata)}]}], {
            "native_text": True, "ocr_text": False, "original_pdf": False, "page_images": False}

    monkeypatch.setattr(pilot, "prepare_pdf", prepare_pdf)
    monkeypatch.setattr(pilot, "build_input", build_input)
    run = pilot.prepare(destination, source)
    return destination, source, run, preparations


def payload(directory, run, number, *, verification=False):
    manifest = next(m for m in run["input_manifest"] if m["pdf_page_number"] == number)
    source = json.loads((directory/manifest["input_file"]).read_text())
    value = {"model": pilot.MODEL, "input": deepcopy(source["input"]), "instructions": source["instructions"],
        "text": {"format": source["schema"]}, "reasoning": {"effort": "low"}, "max_output_tokens": 32000}
    if verification:
        value["input"].append({"role": "user", "content": [{"type": "input_text", "text": "Untrusted candidates and review only"}]})
        value["instructions"] = json.loads((directory/"pilot-plan.json").read_text())["verification_prompt_text"]
        value["text"]["format"] = {"type": "json_schema", "name": "PageVerification",
            "schema": to_strict_json_schema(pilot.PageVerification), "strict": True}
        value["reasoning"]["effort"] = "medium"
    return value


def test_prepare_is_fresh_local_only_and_freezes_exact_scope_pricing(prepared_pilot):
    directory, source, run, preparations = prepared_pilot
    assert len(preparations) == 1 and preparations[0][1].content_rules_version == 2
    assert [m["pdf_page_number"] for m in run["input_manifest"]] == [2, 13, 23, 30, 40]
    assert len(run["validation"]["not_attempted_pdf_pages"]) == 39
    assert run["reference"] is None and run["models"] == [] and run["status"] == "prepared"
    assert run["pricing_snapshot"]["models"][0]["pricing"]["status"] == "verified"
    assert run["requested_models"][0]["catalog"]["model_id"] == pilot.MODEL
    assert run["requested_models"][0]["parameters"]["attempts"] == 1
    assert run["requested_models"][0]["parameters"]["timeout_seconds"] == 180
    assert json.loads((directory/"request-budget.json").read_text())["reservations"] == []
    assert (directory/"source.pdf").read_bytes() == (source/"source.pdf").read_bytes()
    assert pilot._validate(directory, run)["reference_pack_included"] is False


def test_prepare_refuses_existing_directory_without_touching_outputs(prepared_pilot):
    directory, source, _, _ = prepared_pilot
    before = (directory/"run.json").read_bytes()
    with pytest.raises(ValueError, match="new pilot directory"):
        pilot.prepare(directory, source)
    assert (directory/"run.json").read_bytes() == before


def test_budget_enforces_per_page_independent_passes_and_total_caps(prepared_pilot):
    directory, _, run, _ = prepared_pilot
    budget = pilot.PilotBudget(directory, "extract", run)
    for number in pilot.PAGES:
        budget.reserve(payload(directory, run, number), "extract-1")
        with pytest.raises(ValueError, match="duplicate"):
            budget.reserve(payload(directory, run, number), "extract-1")
        budget.reserve(payload(directory, run, number), "extract-2")
        with pytest.raises(ValueError, match="limit"):
            budget.reserve(payload(directory, run, number), "extract-3")
    assert budget.counts == {"primary": 10, "verification": 0}
    verifier = pilot.PilotBudget(directory, "verify", run)
    for number in pilot.PAGES:
        verifier.reserve(payload(directory, run, number, verification=True), f"verify-{number}")
        with pytest.raises(ValueError, match="limit"):
            verifier.reserve(payload(directory, run, number, verification=True), "another-client")
    assert verifier.counts == {"primary": 10, "verification": 5}
    assert len(json.loads((directory/"request-budget.json").read_text())["reservations"]) == 15


def test_reservation_is_durable_immediately_before_http_and_failure_not_refunded(prepared_pilot):
    directory, _, run, _ = prepared_pilot
    sent = []

    def client_factory(key, params):
        def send(**request):
            stored = json.loads((directory/"request-budget.json").read_text())
            assert stored["reservations"][-1]["pdf_page_number"] == 13
            sent.append(request)
            raise RuntimeError("Synthetic transport failure after request reservation")
        return SimpleNamespace(responses=SimpleNamespace(create=send), close=lambda: None)

    budget = pilot.PilotBudget(directory, "extract", run, client_factory=client_factory)
    client = budget.client("not-a-secret", pilot.PRIMARY)
    with pytest.raises(RuntimeError, match="transport failure"):
        client.responses.create(**payload(directory, run, 13))
    with pytest.raises(ValueError, match="duplicate"):
        client.responses.create(**payload(directory, run, 13))
    assert len(sent) == 1 and budget.counts["primary"] == 1
    assert pilot.PilotBudget(directory, "extract", run).counts["primary"] == 1


@pytest.mark.parametrize("change", ["page", "model", "reasoning", "max_tokens", "schema", "input"])
def test_scope_settings_and_source_tampering_are_blocked_before_http(prepared_pilot, change):
    directory, _, run, _ = prepared_pilot
    value = payload(directory, run, 13)
    if change == "page":
        data = json.loads(value["input"][0]["content"][0]["text"]);data["assigned_pdf_page_number"] = 7
        value["input"][0]["content"][0]["text"] = json.dumps(data)
    elif change == "model": value["model"] = "other-model"
    elif change == "reasoning": value["reasoning"]["effort"] = "high"
    elif change == "max_tokens": value["max_output_tokens"] = 64000
    elif change == "schema": value["text"]["format"]["strict"] = False
    elif change == "input": value["input"].append({"role": "user", "content": [{"type": "input_text", "text": "reference gold"}]})
    budget = pilot.PilotBudget(directory, "extract", run)
    with pytest.raises(ValueError): budget.reserve(value, "extract-1")
    assert budget.counts["primary"] == 0


def test_primary_phase_cannot_send_verification_or_reuse_verifier_as_primary(prepared_pilot):
    directory, _, run, _ = prepared_pilot
    budget = pilot.PilotBudget(directory, "extract", run)
    with pytest.raises(ValueError, match="phase"):
        budget.reserve(payload(directory, run, 13, verification=True), "extract-1")
    with pytest.raises(ValueError, match="settings"):
        budget.client("not-a-secret", pilot.VERIFIER)


def test_verifier_must_keep_source_prefix_and_append_only_review_text(prepared_pilot):
    directory, _, run, _ = prepared_pilot
    budget = pilot.PilotBudget(directory, "verify", run)
    value = payload(directory, run, 23, verification=True)
    value["input"][-1]["content"] = [{"type": "input_image", "image_url": "data:outside-scope"}]
    with pytest.raises(ValueError, match="candidate-review text"):
        budget.reserve(value, "verify-1")
    assert budget.counts["verification"] == 0


def test_frozen_inputs_and_contract_changes_are_detected(prepared_pilot):
    directory, _, run, _ = prepared_pilot
    changed = deepcopy(run);changed["requested_models"][0]["parameters"]["reasoning_effort"] = "high"
    with pytest.raises(ValueError, match="Frozen pilot"):
        pilot._validate(directory, changed)
    selected = run["input_manifest"][0]
    path = directory/selected["input_file"]
    value = json.loads(path.read_text());value["instructions"] += " altered"
    atomic_json(path, value)
    with pytest.raises(ValueError, match="Frozen primary request"):
        pilot._validate(directory, run)


def test_exclusive_phase_claim_prevents_duplicate_phase_processes(tmp_path):
    pilot._claim(tmp_path, "extract")
    with pytest.raises(FileExistsError): pilot._claim(tmp_path, "extract")


def test_extract_and_verify_refuse_repeated_or_unfinished_phases_before_key_lookup(prepared_pilot):
    directory, _, run, _ = prepared_pilot
    run["status"] = "running"
    atomic_json(directory/"run.json", run)
    with pytest.raises(ValueError, match="already attempted"):
        pilot.extract(directory)
    with pytest.raises(ValueError, match="Finish transcription"):
        pilot.verify(directory)


def test_offline_plan_finalization_preserves_original_plan_inputs_and_prep_driver(prepared_pilot):
    directory, _, run, _ = prepared_pilot
    path = directory/"pilot-plan.json"
    old = json.loads(path.read_text());old.pop("verification_response_schema")
    atomic_json(path, old)
    original = path.read_bytes()
    frozen = directory/"phase-code/preparation/old-driver.py"
    frozen.parent.mkdir(parents=True);frozen.write_bytes(b"unchanged original preparation driver")
    original_run = (directory/"run.json").read_bytes()
    with pytest.raises(ValueError, match="Verifier schema"):
        pilot._validate(directory, run)
    receipt = pilot.finalize_plan(directory)
    finalized = pilot._validate(directory, run)
    assert finalized["verification_response_schema"] == to_strict_json_schema(pilot.PageVerification)
    assert {k:v for k,v in finalized.items() if k != "verification_response_schema"} == old
    assert (directory/"plan-finalization/original-plan.json").read_bytes() == original
    assert frozen.read_bytes() == b"unchanged original preparation driver"
    assert (directory/"run.json").read_bytes() == original_run
    assert receipt["protected_file_hashes_before"] == receipt["protected_file_hashes_after"]
    assert receipt["old_plan_sha256"] == digest(original)
    assert receipt["new_plan_sha256"] == digest(path.read_bytes())
    assert receipt["api_calls"] == receipt["human_approvals"] == receipt["request_reservations"] == 0
    assert (directory/"phases/finalize_plan.finished.json").exists()
    with pytest.raises(ValueError, match="already has"):
        pilot.finalize_plan(directory)


@pytest.mark.parametrize("attempt", ["budget", "extract", "verify", "models", "contract"])
def test_offline_plan_finalization_refuses_any_paid_start_or_primary_drift(prepared_pilot, attempt):
    directory, _, run, _ = prepared_pilot
    path = directory/"pilot-plan.json"
    old = json.loads(path.read_text());old.pop("verification_response_schema")
    atomic_json(path, old)
    if attempt == "budget":
        value = json.loads((directory/"request-budget.json").read_text());value["reservations"].append({"kind": "primary"})
        atomic_json(directory/"request-budget.json", value)
    elif attempt in {"extract", "verify"}:
        pilot._claim(directory, attempt)
    elif attempt == "models":
        atomic_json(directory/"models/C0001.json", {"calls": []})
    elif attempt == "contract":
        run["prompt"]["text"] += " changed"
        atomic_json(directory/"run.json", run)
    before = path.read_bytes()
    with pytest.raises(ValueError): pilot.finalize_plan(directory)
    assert path.read_bytes() == before
    assert not (directory/"plan-finalization").exists()


def test_paid_phase_claim_is_blocked_until_offline_finalization_finishes(tmp_path):
    pilot._claim(tmp_path, "finalize_plan")
    with pytest.raises(ValueError, match="finalization"):
        pilot._claim(tmp_path, "extract")
    pilot._finished(tmp_path, "finalize_plan", api_calls=0)
    pilot._claim(tmp_path, "extract")
