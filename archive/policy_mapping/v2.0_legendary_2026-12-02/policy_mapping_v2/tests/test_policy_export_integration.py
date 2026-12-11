"""Real controller/bridge/transport integration with a scripted offline SDK.

Every request traverses the real provider factory, request receipts, strict
Pydantic parsing, usage accounting and durable logger. Only the SDK client is
substituted. All documents and response values are synthetic test data.
"""

from copy import deepcopy
import gzip
import json
from pathlib import Path
import threading
import zipfile
from types import SimpleNamespace
from unittest.mock import patch

from openpyxl import load_workbook
import pymupdf as fitz
import pytest

from policy_mapping_v2.core.audit_logging import validate_system_log_workbook
from policy_mapping_v2.core.knowledge_loader import roadmap_by_number
from policy_mapping_v2.pdf_content.schemas import DocumentContent
from policy_mapping_v2.workflow.controller import (
    create_run,
    execute_run,
    load_run,
    request_stop,
    STAGES,
    SUCCESS,
)
from policy_mapping_v2.workflow.errors import WorkflowStopped
from policy_mapping_v2.workflow.logbook import read_journal
from policy_mapping_v2.workflow.storage import atomic_json, digest, read_json
from policy_mapping_v2.core.schemas import (
    ActionMatchingOutput,
    ActionMatchDecision,
    CandidateType,
    ChunkActionExtractionOutput,
    ChunkCompletion,
    ChunkTargetExtractionOutput,
    CompletionStatus,
    Domain,
    ExtractedPolicyActionDraft,
    ExtractedPolicyTargetDraft,
    InstrumentType,
    MappingValidationOutput,
    MappingValidationDecision,
    MatchOutcome,
    OmissionAuditOutput,
    ReviewDecision,
    RoadmapOptionAssessment,
    TargetMatchingOutput,
    TargetMatchDecision,
    TargetContext,
    ZeroRowChallengeOutput,
)

ACTION = "The Ministry shall establish farm-level emissions measurement."
TARGET = "Increase measurement coverage to 30 percent by 2030."
OFFLINE_KEY = "offline-synthetic-placeholder-never-a-real-api-key"


def _block(identity, text, page, order):
    return {"block_id": identity, "pdf_page_number": page, "block_type": "paragraph",
        "reading_order": order, "text": text, "heading_level": None, "list_items": [],
        "bbox": None, "source_region_ids": [], "extraction_method": "native_text", "uncertainty_notes": [],
        "source_image_ref": None, "visual_extraction_notes": None, "estimated_chart_values": [], "table": None}


def synthetic_sources(destination, *, pages=1, printed_footer=False, strategy_cover=False,
                      draft_cover=False, extra_policy_text=""):
    """Write strict extracted content and matching synthetic original PDFs."""
    paths = []
    for name, body in (("synthetic-policy", ACTION + "\n" + TARGET + extra_policy_text),
                       ("synthetic-background", "This document describes historical conditions only.")):
        directory = Path(destination) / name
        directory.mkdir(parents=True, exist_ok=True)
        source = directory / "source.pdf"
        pdf, extracted_pages = fitz.open(), []
        for number in range(1, pages + 1):
            text = ("SYNTHETIC TEST DATA. Not an official policy.\n"
                    + ("Draft Emissions Measurement Plan\n" if draft_cover and name == "synthetic-policy" else "")
                    + "Synthetic Emissions Measurement Plan\n"
                    + ("(2024 - 2030)\n" if strategy_cover else "")
                    + "2026; Synthetic Ministry\n" + body)
            page = pdf.new_page()
            page.insert_textbox(fitz.Rect(40, 40, 555, 780), text, fontsize=12)
            if printed_footer:
                page.insert_text((40, page.rect.height - 32), f"Page {number + 7}", fontsize=10)
            if strategy_cover and number == 1:
                page.insert_text((40, page.rect.height - 63), "2024\nSynthetic City", fontsize=10)
            extracted_pages.append({"schema_version": "pdf-content-v1", "pdf_page_number": number,
                "printed_page_label": str(number + 7), "status": "complete", "uncertainty_notes": [],
                "blocks": [_block(f"{name}-P{number:05d}-B0001", text, number, 0)]})
        pdf.save(source)
        pdf.close()
        document = {"schema_version": "pdf-content-v1", "document_id": name,
            "filename": name + ".pdf", "pdf_sha256": digest(source.read_bytes()), "total_pdf_pages": pages,
            "bbox_coordinate_system": "PDF points; unavailable positions remain null", "pages": extracted_pages}
        DocumentContent.model_validate(document, strict=True)
        path = directory / "assembled.json"
        atomic_json(path, document)
        paths.append(path)
    return paths


def _json_payload(request, key, *, resolve_criteria=True):
    for message in request["input"]:
        for content in message.get("content", []):
            if content.get("type") != "input_text":
                continue
            text = content["text"]
            try:
                payload = json.loads(text)
            except ValueError:
                continue
            if isinstance(payload, dict) and key in payload:
                if not resolve_criteria:
                    return payload
                # The scripted judge resolves the same lossless shared-criteria
                # references that all real providers are instructed to resolve.
                shared = payload.get('shared_roadmap_criteria') or {}
                for candidate in payload.get('candidates', []):
                    if 'roadmap_options' in candidate:
                        candidate['roadmap_options'] = [shared[row] if isinstance(row, str) else row
                                                        for row in candidate['roadmap_options']]
                    control = candidate.get('roadmap_shortlist_control') or {}
                    for field in ('original_python_shortlist', 'agents_3_4_supplied_roadmap_options'):
                        if field in control:
                            control[field] = [shared[row] if isinstance(row, str) else row for row in control[field]]
                return payload
    raise AssertionError(f"The real request lacks expected {key} payload")


def _matching_payload(request):
    text = request["input"][0]["content"][0]["text"]
    decoder = json.JSONDecoder()
    for index, character in enumerate(text):
        if character == "[":
            try:
                payload, _ = decoder.raw_decode(text[index:])
            except ValueError:
                continue
            if isinstance(payload, list) and payload and "candidate" in payload[0]:
                return payload
    raise AssertionError("The real matcher request lacks candidate/criteria payload")


def _completion(payload):
    isolation = payload["document_isolation"]
    return ChunkCompletion(chunk_id=isolation["chunk_id"], assigned_page_ids=isolation["assigned_page_ids"],
        processed_page_ids=isolation["assigned_page_ids"], completion_status=CompletionStatus.COMPLETE)


def _option():
    return RoadmapOptionAssessment(roadmap_action_number="0A", intervention_match=True, object_match=True,
        outcome_match=True, actor_or_beneficiary_match=True, scale_match=True, mechanism_match=True,
        mandatory_qualifiers_match=True, disqualifier_triggered=False, stronger_candidate_exists=False,
        assessment="Synthetic test fixture: complete 0A criteria supplied and evaluated.")


def scripted_output(request):
    name = request["text"]["format"]["name"]
    if name in {"ChunkActionExtractionOutput", "ChunkTargetExtractionOutput", "OmissionAuditOutput", "ZeroRowChallengeOutput"}:
        payload = _json_payload(request, "primary_units")
        if name == "ChunkActionExtractionOutput":
            return ChunkActionExtractionOutput(completion=_completion(payload), actions=[
                ExtractedPolicyActionDraft(domain=Domain.DATA, policy_action="Establish farm-level emissions measurement",
                    instrument_type=InstrumentType.DATA_SYSTEM, evidence_quote=ACTION,
                    page_or_section=unit["locator"], source_unit_ids=[unit["page_id"]],
                    atomic_measure="farm-level emissions measurement system", year="2026",
                    policy_document="Synthetic Emissions Measurement Plan", publisher="Synthetic Ministry")
                for unit in payload["primary_units"] if ACTION in unit["text"]])
        if name == "ChunkTargetExtractionOutput":
            return ChunkTargetExtractionOutput(completion=_completion(payload), targets=[
                ExtractedPolicyTargetDraft(domain=Domain.DATA, target_description="Increase measurement coverage",
                    target="Increase measurement coverage to 30 percent", target_numeric_value=30, units="percent",
                    evidence_quote=TARGET, page_or_section=unit["locator"], source_unit_ids=[unit["page_id"]],
                    atomic_measure="measurement coverage endpoint", by_when="2030",
                    target_context=TargetContext.ABSOLUTE_INCREASE_TARGET, year="2026",
                    policy_document="Synthetic Emissions Measurement Plan", publisher="Synthetic Ministry")
                for unit in payload["primary_units"] if TARGET in unit["text"]])
        if name == "ZeroRowChallengeOutput":
            return ZeroRowChallengeOutput(completion=_completion(payload), challenge_complete=True,
                zero_row_closeable=True, audit_explanation="Synthetic background source rechecked; no operative commitments.")
        return OmissionAuditOutput(completion=_completion(payload), challenge_complete=True,
            audit_explanation="Synthetic document and complete candidate ledger rechecked; no missed commitments.")
    if name in {"ActionMatchingOutput", "TargetMatchingOutput"}:
        payload = _matching_payload(request)
        for item in payload:
            assert {entry["roadmap_action_number"] for entry in item["roadmap_options"]} == {"0A"}
        decision = ActionMatchDecision if name == "ActionMatchingOutput" else TargetMatchDecision
        output = ActionMatchingOutput if name == "ActionMatchingOutput" else TargetMatchingOutput
        return output(decisions=[decision(candidate_id=item["candidate"]["candidate_id"], outcome=MatchOutcome.HIGH,
            roadmap_action_number="0A", evaluated_options=[_option()], explanation="Synthetic fixture matches supplied full 0A criteria.")
            for item in payload])
    if name == "MappingValidationOutput":
        payload = _json_payload(request, "candidates")
        return MappingValidationOutput(decisions=[MappingValidationDecision(
            candidate_id=item["candidate_id"], candidate_type=CandidateType(item["candidate_type"]),
            decision=ReviewDecision.APPROVE, validated_outcome=MatchOutcome.HIGH,
            roadmap_action_number="0A", explanation="Synthetic adversarial source and Roadmap precision checks passed.")
            for item in payload["candidates"]])
    raise AssertionError(f"Unexpected real transport schema {name}")


class ScriptedResponse:
    def __init__(self, parsed, number):
        self.id = f"OFFLINE-SYNTHETIC-{number:04d}"
        self.model, self.status, self.service_tier = "gpt-6-luna", "completed", "default"
        self.incomplete_details = None
        self.output_text = parsed.model_dump_json(by_alias=True)
        self.usage = {"input_tokens": 20, "output_tokens": 6, "total_tokens": 26,
            "input_tokens_details": {"cached_tokens": 4}, "output_tokens_details": {"reasoning_tokens": 2}}

    def model_dump(self, **kwargs):
        return deepcopy(vars(self))


class ScriptedClient:
    def __init__(self, recorder, *, after_call=None):
        self.recorder, self.after_call, self.closed = recorder, after_call, False
        self.responses = SimpleNamespace(create=self.create)

    def create(self, **request):
        assert not self.closed
        parsed = scripted_output(request)
        with self.recorder["lock"]:
            self.recorder["requests"].append(deepcopy(request))
            number = len(self.recorder["requests"])
        if self.after_call:
            self.after_call(number)
        return ScriptedResponse(parsed, number)

    def close(self):
        self.closed = True


def offline_factory(recorder, *, after_call=None):
    def create(provider, key, parameters):
        assert provider == "openai" and key == OFFLINE_KEY
        client = ScriptedClient(recorder, after_call=after_call)
        recorder["clients"].append(client)
        return client
    return create


def _recorder():
    return {"requests": [], "clients": [], "lock": threading.Lock()}


def test_latest_workflow_exports_recovered_classification_after_omission_stage(tmp_path, monkeypatch):
    from policy_mapping_v2.matching.automatic_review import PositionVote
    from policy_mapping_v2.matching.mapping_recovery import FOCUSED_SCHEMA_VERSION, focused_output_model
    from policy_mapping_v2.matching.matching_checkpoints import request_candidates
    from policy_mapping_v2.matching.matching_v28 import single_review_model
    from policy_mapping_v2.rules.profiles import LATEST_PROFILE

    original = scripted_output
    def respond(request):
        name = request['text']['format']['name']
        if name.startswith(('SingleActionMatching_', 'SingleTargetMatching_')):
            candidate, options = request_candidates({'logical':request})[0]
            target = name.startswith('SingleTargetMatching_')
            model = single_review_model(candidate['candidate_id'], options, target, revision=6)
            decision = (TargetMatchDecision if target else ActionMatchDecision)(
                candidate_id=candidate['candidate_id'], outcome='High', roadmap_action_number='0A',
                evaluated_options=[_option()], explanation='Exact synthetic measurement criterion supported.')
            specifics = {r['roadmap_action_number']:{'survives':r['roadmap_action_number']=='0A',
                'reason':'Compared the supplied complete criterion.'} for r in options if not r.get('domain_other_action')}
            specifics['0A']['component_assessment'] = _option().model_dump(mode='json', exclude={'roadmap_action_number'})
            return model.model_validate({'decision':decision.model_dump(mode='json', exclude={'evaluated_options'}),
                'specific_tests':specifics, 'other_tests':None})
        if name == 'PositionVote':
            return PositionVote(selected_position='REVIEW', explanation='The provisional label requires correction.')
        if name == 'ExclusionReview':
            item = _json_payload(request, 'candidates')['candidates'][0]
            model = focused_output_model(SimpleNamespace(original_payload=item), FOCUSED_SCHEMA_VERSION)
            return model.model_validate(dict(decision=dict(candidate_id=item['candidate_id'],
                candidate_type='policy_action', decision='REVISE', validated_outcome='High', roadmap_action_number='0A',
                explanation='Measurement is a source-supported Data system, not a regulation.'),
                criteria_assessments={f'rm_{r["roadmap_action_number"]}': dict(
                    passes=r['roadmap_action_number']=='0A', explanation='Complete supplied criterion assessed.',
                    component_assessment=_option().model_dump(mode='json') if r['roadmap_action_number']=='0A' else None)
                    for r in item['roadmap_options']}, corrected_instrument_type='Data system',
                instrument_basis_quote='farm-level emissions measurement'))
        result = original(request)
        if name == 'ChunkActionExtractionOutput':
            for candidate in result.actions:
                candidate.instrument_type = InstrumentType.REGULATION
        if name == 'MappingValidationOutput':
            result.decisions = [MappingValidationDecision(candidate_id=d.candidate_id,
                candidate_type=d.candidate_type, decision='REJECT', validated_outcome='EXCLUDE',
                error_codes=['WRONG_INSTRUMENT'], explanation='The intervention is not a regulation.')
                if d.candidate_type == CandidateType.ACTION else d for d in result.decisions]
        return result

    monkeypatch.setitem(globals(), 'scripted_output', respond)
    recorder = _recorder()
    run = create_run(synthetic_sources(tmp_path/'sources'), 'Synthetic country',
        settings={'profile':LATEST_PROFILE, 'agents':{f'agent{i}':{'provider':'openai', 'model':'gpt-6-luna',
            'reasoning_effort':'high' if i==5 else 'low'} for i in range(1,6)}}, output_root=tmp_path/'runs')
    summary = execute_run(run, {'openai':OFFLINE_KEY}, client_factory=offline_factory(recorder))
    assert summary['status'] == 'completed'
    for stage in ('mapping', 'closure'):
        mapping = _read_output(run, stage)['documents'][0]['mapping']
        assert mapping['extraction']['actions'][0]['instrument_type'] == 'Regulation'
        assert mapping['action_rows'][0]['instrument_type'] == 'Data system'
    export = _read_output(run, 'export')
    assert export['result']['policy_actions'][0]['instrument_type'] == 'Data system'
    workbook = load_workbook(export['artifacts']['workbook'], read_only=True)
    rows = list(workbook['Policy Actions'].values)
    assert 'Data system' in rows[1] and ACTION in rows[1]
    workbook.close()
    assert sum(r['text']['format']['name']=='ExclusionReview' for r in recorder['requests']) == 1


def test_local_transport_runs_all_five_agents_without_cloud_credentials(tmp_path, monkeypatch):
    import httpx
    from policy_mapping_v2.local_llm.client import LocalPolicyClient
    from policy_mapping_v2.workflow import network
    from policy_mapping_v2.matching.matching_checkpoints import request_candidates
    from policy_mapping_v2.matching.matching_v28 import single_review_model

    def policy_output(logical):
        name = logical["text"]["format"]["name"]
        if not name.startswith(("SingleActionMatching_", "SingleTargetMatching_")):
            return scripted_output(logical)
        candidate, options = request_candidates({"logical": logical})[0]
        target = name.startswith("SingleTargetMatching_")
        model = single_review_model(candidate["candidate_id"], options, target, revision=6)
        decision_type = TargetMatchDecision if target else ActionMatchDecision
        decision = decision_type(candidate_id=candidate["candidate_id"], outcome=MatchOutcome.HIGH,
            roadmap_action_number="0A", evaluated_options=[_option()], explanation="Synthetic criterion review.")
        tests = {row["roadmap_action_number"]: {"survives": row["roadmap_action_number"] == "0A",
            "reason": "Synthetic criterion evaluation."} for row in options if not row.get("domain_other_action")}
        tests["0A"]["component_assessment"] = _option().model_dump(mode="json", exclude={"roadmap_action_number"})
        return model.model_validate({"decision": decision.model_dump(mode="json", exclude={"evaluated_options"}),
                                     "other_tests": None, "specific_tests": tests})

    def reply(request):
        assert request.url.host == "127.0.0.1"
        assert "authorization" not in request.headers
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ok"})
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "policy-local"}]})
        if request.url.path == "/props":
            return httpx.Response(200, json={"modalities": {"vision": True},
                "default_generation_settings": {"n_ctx": 65536}})
        assert request.url.path == "/v1/chat/completions"
        wire = json.loads(request.content)
        assert wire["model"] == "policy-local" and wire["messages"][0]["role"] == "system"
        logical = {"text": {"format": wire["response_format"]["json_schema"]}, "input": [
            {"content": [{"type": "input_text", "text": part["text"]}
                         for part in item["content"] if part["type"] == "text"]}
            for item in wire["messages"][1:]]}
        return httpx.Response(200, json={"model": "policy-local", "choices": [
            {"finish_reason": "stop", "message": {"content": policy_output(logical).model_dump_json(by_alias=True)}}],
            "usage": {"prompt_tokens": 20, "completion_tokens": 6, "total_tokens": 26}})

    transport = httpx.MockTransport(reply)
    agent = {"provider": "local", "model": "policy-local", "server": "http://localhost:8081",
             "reasoning_effort": None, "max_output_tokens": 8192, "attempts": 1}
    with LocalPolicyClient(agent, transport=transport) as client:
        agent["local_runtime"] = client.preflight()

    def client_for(provider, key, parameters):
        assert provider == "local" and not key
        return LocalPolicyClient(parameters, transport=transport)

    monkeypatch.setattr(network, "create_provider_client", client_for)
    run = create_run(synthetic_sources(tmp_path / "sources"), "Synthetic country",
        settings={"agents": {f"agent{i}": agent for i in range(1, 6)}},
        output_root=tmp_path / "local")
    summary = execute_run(run)
    assert summary["status"] == "completed"
    assert read_json(run / "profile" / "profile.json")["matching_criteria_version"] == "2.8"
    assert summary["cost"]["total_estimated_cost"] == 0
    calls = [read_json(path) for path in (run / "calls").glob("*.md")]
    assert len(calls) == 10 and {call["provider"] for call in calls} == {"local"}
    assert {call["agent"] for call in calls} >= {
        "action_extraction", "target_extraction", "action_matching", "target_matching", "mapping_validation",
        "omission_audit", "zero_row_challenge"}
    export = _read_output(run, "export")
    assert export["result"]["audit_report"]["complete_export"]
    assert len(export["result"]["policy_actions"]) == len(export["result"]["policy_targets"]) == 1
    with Path(export["artifacts"]["workbook"]).open("rb") as handle:
        book = load_workbook(handle, read_only=True)
        assert book.sheetnames == ["Policy Actions", "Policy Targets"]
        book.close()


def _read_output(run_dir, stage):
    manifest = load_run(run_dir)
    return read_json(manifest["stages"][stage]["output_path"])


def _assert_delivery(run_dir, expected_calls=10):
    manifest = load_run(run_dir)
    assert manifest["status"] == "completed"
    assert all(stage["status"] in SUCCESS for stage in manifest["stages"].values())
    calls = [read_json(path) for path in sorted((Path(run_dir) / "calls").glob("*.md"))]
    assert len(calls) == expected_calls
    assert all(call["status"] == "succeeded" and call["usage"]["total_tokens"] == 26 for call in calls)
    for call in calls:
        request_path = Path(run_dir) / call["input_file"]
        assert request_path.is_file() and digest(read_json(request_path)) == call["input_sha256"]
        assert call["response"]["id"].startswith("OFFLINE-SYNTHETIC-")
        assert call["parsed_response"]
    assert manifest["cost"]["usage_complete"]
    assert manifest["cost"]["total_estimated_cost"] > 0
    assert manifest["cost"]["input_tokens"] == 20 * expected_calls
    output = _read_output(run_dir, "export")
    result = output["result"]
    assert result["audit_report"]["complete_export"]
    assert len(result["policy_actions"]) == len(result["policy_targets"]) == 1
    assert all(assertion["passed"] for assertion in result["audit_report"]["reconciliation_assertions"])
    assert len(result["audit_report"]["manifest"]) == 2
    assert result["audit_report"]["manifest"][1]["zero_row_challenge_complete"]
    book = load_workbook(output["artifacts"]["workbook"], read_only=True)
    assert book.sheetnames == ["Policy Actions", "Policy Targets"]
    book.close()
    counts = validate_system_log_workbook(Path(output["artifacts"]["system_log"]))
    assert counts["agent_calls"] == expected_calls
    from policy_mapping_v2.workflow.logbook import read_audit_snapshot
    snapshot = read_audit_snapshot(Path(run_dir) / "audit-snapshot.md")
    assert len(snapshot["agent_io"]) == expected_calls
    assert not (Path(run_dir) / "audit-snapshot.md.gz").exists()
    assert "system_audit_log" not in output
    assert manifest["storage_cleanup"]["files_compacted"] > 0
    assert manifest["storage_cleanup"]["bytes_saved"] > 0
    assert not manifest["storage_cleanup"]["warnings"]
    for stage in manifest["stages"].values():
        for attempt in stage["attempts"]:
            input_path = Path(attempt["directory"]) / "input.md"
            compressed = input_path.with_suffix(".md.gz")
            if compressed.is_file():
                assert not input_path.exists()
                assert digest(gzip.decompress(compressed.read_bytes())) == attempt["input_sha256"]
    journal = read_journal(Path(run_dir) / "logbook.md")
    assert journal
    final_counts = validate_system_log_workbook(Path(run_dir) / "logbook.xlsx")
    assert final_counts["agent_calls"] == expected_calls
    assert [row["payload"] for row in journal if row["family"] == "events"][-1]["event_type"] == "WORKFLOW_FINISHED"
    package = Path(manifest["stages"]["export"]["output_path"]).parent / "artifacts/workflow-delivery.zip"
    report_paths = {key: Path(stage["output_path"]).with_suffix(".md") for key, stage in
                    manifest["stages"].items() if stage.get("output_path")}
    assert not [path for path in Path(run_dir).rglob('*') if path.is_file()
                and path.name.endswith(('.json', '.json.gz', '.jsonl'))]
    assert all(Path(stage['output_path']).suffix == '.md' for stage in manifest['stages'].values()
               if stage.get('output_path'))
    report_paths["pdf"] = Path(run_dir) / "stages/pdf/reused-extraction/output.md"
    assert set(report_paths) == {"pdf", "import", "actions", "targets", "evidence", "mapping", "closure", "export"}
    reports = {key: path.read_text(encoding="utf-8") for key, path in report_paths.items()}
    assert ACTION in reports["actions"] and "Source quote" in reports["actions"]
    assert TARGET in reports["targets"]
    assert "Evidence decisions and repairs" in reports["evidence"]
    assert "Precision validation" in reports["mapping"]
    assert "Omission pass 1" in reports["closure"]
    assert "Reconciliation checks" in reports["export"]
    with zipfile.ZipFile(package) as delivery:
        assert {"logbook.xlsx", "logbook.md", "configuration.md", "manifest.md"}.issubset(delivery.namelist())
        assert {path.relative_to(run_dir).as_posix() for path in report_paths.values()}.issubset(delivery.namelist())
        assert sum(name.startswith("calls/") for name in delivery.namelist()) == expected_calls
        assert delivery.read("logbook.md") == (Path(run_dir) / "logbook.md").read_bytes()
    io = [row["payload"] for row in journal if row["family"] == "agent_io"]
    assert len(io) == expected_calls
    assert {item["agent_number"] for item in io} == {1, 2, 3, 4, 5}
    assert all(Path(path).is_file() for path in output["artifacts"].values())
    return {"run_dir": str(run_dir), "api_calls_simulated": expected_calls,
        "estimated_cost_from_synthetic_usage": manifest["cost"]["total_estimated_cost"],
        "real_api_calls": 0, "actual_api_cost": 0,
        "system_log_counts": counts, "artifacts": output["artifacts"],
        "final_logbook_counts": final_counts, "workflow_delivery": str(package),
        "policy_actions": result["policy_actions"], "policy_targets": result["policy_targets"]}


def generate_demo(destination):
    """Create reviewable offline one-click and pause/resume demonstration runs."""
    destination = Path(destination)
    paths = synthetic_sources(destination / "synthetic-inputs")
    settings = {"profile":"audited_v2_7", "max_api_calls": 30, "lean_artifacts": False,
                "agents": {f"agent{i}": {"attempts": 1} for i in range(1, 6)}}
    proofs, recorders = {}, []
    with patch("policy_mapping_v2.core.orchestrator.retrieve_roadmap_options", lambda **kwargs: [roadmap_by_number()["0A"]]), \
            patch("policy_mapping_v2.core.agents.action_matching_agent.retrieve_roadmap_options", lambda **kwargs: [roadmap_by_number()["0A"]]), \
            patch("policy_mapping_v2.core.agents.target_matching_agent.retrieve_roadmap_options", lambda **kwargs: [roadmap_by_number()["0A"]]):
        for mode in ("one-click", "pause-resume"):
            recorder = _recorder()
            recorders.append(recorder)
            run_dir = create_run(paths, "Synthetic Demonstration Country", settings=settings,
                                 output_root=destination / mode)
            if mode == "pause-resume":
                paused = execute_run(run_dir, {"openai": OFFLINE_KEY}, stop_after="evidence",
                                     client_factory=offline_factory(recorder))
                assert paused["status"] == "paused" and len(recorder["requests"]) == 4
                fingerprints = {stage: paused["stages"][stage]["output_sha256"]
                                for stage in ("import", "actions", "targets", "evidence")}
                atomic_json(destination / "pause-checkpoint.json", {"run_dir": str(run_dir), "status": paused["status"],
                    "api_calls_simulated": 4, "completed_checkpoint_hashes": fingerprints})
            execute_run(run_dir, {"openai": OFFLINE_KEY}, client_factory=offline_factory(recorder))
            if mode == "pause-resume":
                resumed = load_run(run_dir)
                assert all(resumed["stages"][stage]["output_sha256"] == checksum for stage, checksum in fingerprints.items())
                assert all(len(resumed["stages"][stage]["attempts"]) == 1 for stage in fingerprints)
            proofs[mode] = _assert_delivery(run_dir)
        assert proofs["one-click"]["policy_actions"] == proofs["pause-resume"]["policy_actions"]
        assert proofs["one-click"]["policy_targets"] == proofs["pause-resume"]["policy_targets"]
    assert all(client.closed for recorder in recorders for client in recorder["clients"])
    proof = {"synthetic_data_only": True, "real_api_calls": 0, "actual_api_cost_usd": 0,
        "analytical_rows_identical_after_pause_resume": True, "runs": proofs}
    atomic_json(destination / "verification.json", proof)
    (destination / "README.md").write_text(
        "# Synthetic offline workflow demonstration\n\n"
        "All document inputs and API responses are generated test fixtures. Real rulebooks, code and cached pricing "
        "are frozen as reproducibility metadata. No user PDF content, real API credentials, "
        "network requests or paid API usage are involved. The reported token usage is simulated; the small "
        "estimated costs demonstrate accounting against the frozen pricing snapshot and are not actual charges.\n\n"
        "Two strict content documents and their matching synthetic PDFs are frozen: one has one action and "
        "one target; the other contains only background. Each workflow passes through the real controller, "
        "provider factory, production agent methods, strict parsing, source/coverage/evidence gates, Roadmap "
        "matching, precision validation, omission checks, zero-row challenge, reconciliation and exporter. "
        "The SDK client is scripted. All three lexical shortlist entry points are fixed to the complete "
        "authoritative 0A criteria for this deterministic fixture; this does not measure model judgment.\n\n"
        "The one-click run and the run paused after evidence then resumed produce identical analytical "
        "rows. The first four checkpoint hashes remain unchanged after resume, and their API requests are "
        "not repeated. Each run contains 10 simulated API attempts with full request receipts, raw and "
        "parsed responses, usage, timing and linked durable log entries.\n\n"
        "Each final delivery includes the physically validated Policy Actions/Policy Targets workbook, "
        "separate reconstructable system-log workbook, audit JSON, coverage CSV, result JSON and ZIP. "
        "See verification.json for exact paths, reconciliation and artifact counts.\n", encoding="utf-8")
    return proof


def test_full_controller_factory_bridge_one_click_and_pause_resume(tmp_path):
    proof = generate_demo(tmp_path)
    assert proof["analytical_rows_identical_after_pause_resume"]
    assert proof["real_api_calls"] == proof["actual_api_cost_usd"] == 0


def test_lean_export_retains_workbook_reports_and_exact_request_receipts(tmp_path):
    from policy_mapping_v2.workflow.controller import read_stage_input
    from policy_mapping_v2.workflow.logbook import read_audit_snapshot

    paths = synthetic_sources(tmp_path / 'source')
    run = create_run(paths, 'Test Country', {'profile': 'audited_v2_7'}, output_root=tmp_path / 'runs')
    with patch('policy_mapping_v2.core.orchestrator.retrieve_roadmap_options', lambda **kwargs: [roadmap_by_number()['0A']]), \
            patch('policy_mapping_v2.core.agents.action_matching_agent.retrieve_roadmap_options', lambda **kwargs: [roadmap_by_number()['0A']]), \
            patch('policy_mapping_v2.core.agents.target_matching_agent.retrieve_roadmap_options', lambda **kwargs: [roadmap_by_number()['0A']]):
        completed = execute_run(run, {'openai': OFFLINE_KEY}, client_factory=offline_factory(_recorder()))
    assert completed['status'] == 'completed'
    export = _read_output(run, 'export')
    assert export['complete_export'] and set(export['artifacts']) == {'workbook', 'audit', 'coverage', 'result'}
    with Path(export['artifacts']['workbook']).open('rb') as stream:
        workbook = load_workbook(stream, read_only=True)
        assert workbook.sheetnames == ['Policy Actions', 'Policy Targets']
        workbook.close()
    assert not list(Path(run).rglob('*.zip')) and not (Path(run) / 'logbook.xlsx').exists()
    snapshot = read_audit_snapshot(Path(run) / 'audit-snapshot.md')
    for receipt in (read_json(path) for path in (Path(run) / 'calls').glob('*.md')):
        request = Path(run) / receipt['input_file']
        assert request.suffix == '.gz' and digest(read_json(request)) == receipt['input_sha256']
    assert len(snapshot['agent_io']) == completed['api_calls']
    export_input = Path(completed['stages']['export']['attempts'][-1]['directory']) / 'input.md.gz'
    index = read_json(export_input)
    assert index['documents_from_import'] and 'documents' not in index
    assert not index['previous'] and set(index['checkpoint_references']) == set(completed['stages']) - {'export'}
    restored = read_stage_input(export_input, run_dir=run)
    assert restored == {'documents': _read_output(run, 'import')['documents'],
                        'previous': {stage: _read_output(run, stage) for stage in index['checkpoint_references']}}
    evidence_path = Path(run) / index['checkpoint_references']['evidence']['path']
    evidence_path.write_bytes(evidence_path.read_bytes() + b'changed')
    with pytest.raises(ValueError, match='evidence checkpoint was modified'):
        read_stage_input(export_input, run_dir=run)


def test_work_window_pauses_before_a_new_stage_and_keeps_the_saved_source(tmp_path, monkeypatch):
    from policy_mapping_v2.workflow import controller

    paths = synthetic_sources(tmp_path / 'source')
    run = create_run(paths, 'Test Country', {'work_window_seconds': 300}, output_root=tmp_path / 'runs')
    before = load_run(run)
    times = iter([100.0, 400.0])
    monkeypatch.setattr(controller, 'time', SimpleNamespace(monotonic=lambda: next(times)))
    with pytest.raises(WorkflowStopped, match='300-second work window ended'):
        execute_run(run, stages=['actions'])
    after = load_run(run)
    assert after['status'] == 'stopped' and after['stages']['actions']['status'] == 'pending'
    assert after['stages']['import']['output_sha256'] == before['stages']['import']['output_sha256']


def test_stop_after_first_call_preserves_receipt_and_interrupts_stage(tmp_path):
    paths = synthetic_sources(tmp_path / "source", pages=7)
    run_dir = create_run(paths[:1], "Synthetic Demonstration Country", settings={'policy_page_workers': 1},
                         output_root=tmp_path / "runs")
    recorder = _recorder()
    with pytest.raises(WorkflowStopped):
        execute_run(run_dir, {"openai": OFFLINE_KEY}, stages=["actions"],
                    client_factory=offline_factory(recorder, after_call=lambda number: request_stop(run_dir)))
    manifest = load_run(run_dir)
    assert manifest["status"] == "stopped"
    assert manifest["stages"]["actions"]["status"] == "interrupted"
    assert manifest["stages"]["targets"]["status"] == "pending"
    assert len(recorder["requests"]) == 1
    calls = list((Path(run_dir) / "calls").glob("*.md"))
    assert len(calls) == 1 and read_json(calls[0])["status"] == "succeeded"
    assert not manifest["stages"]["actions"].get("output_path")


def test_updated_profile_reaches_every_real_agent_and_report_without_changing_production(tmp_path):
    from policy_mapping_v2.rules.profiles import load_profile
    from policy_mapping_v2.core.config import PROMPT_PATHS
    original_hashes = {name: digest(path.read_bytes()) for name, path in PROMPT_PATHS.items()}
    paths = synthetic_sources(tmp_path / "sources")
    settings = {"profile": "audited_v2_7", "lean_artifacts": False,
                "agents": {f"agent{i}": {"attempts": 1} for i in range(1, 6)}}
    run_dir = create_run(paths, "Synthetic Demonstration Country", settings=settings, output_root=tmp_path / "runs")
    recorder = _recorder()
    with patch("policy_mapping_v2.core.orchestrator.retrieve_roadmap_options", lambda **kwargs: [roadmap_by_number()["0A"]]), \
            patch("policy_mapping_v2.core.agents.action_matching_agent.retrieve_roadmap_options", lambda **kwargs: [roadmap_by_number()["0A"]]), \
            patch("policy_mapping_v2.core.agents.target_matching_agent.retrieve_roadmap_options", lambda **kwargs: [roadmap_by_number()["0A"]]):
        execute_run(run_dir, {"openai": OFFLINE_KEY}, client_factory=offline_factory(recorder))
    proof = _assert_delivery(run_dir)
    assert proof["real_api_calls"] == 0
    output = _read_output(run_dir, "export")
    assert output["result"]["audit_report"]["rules_version"] == "2.7"
    assert output["result"]["audit_report"]["methodology_version"] == "2.2"
    expected_profile = load_profile("audited_v2_7")
    for call_path in (Path(run_dir) / "calls").glob("*.md"):
        call = read_json(call_path)
        request = read_json(Path(run_dir) / call["input_file"])
        assert request["logical"]["instructions"].startswith(expected_profile["instructions"][call["agent"]])
    journal = read_journal(Path(run_dir) / "logbook.md")
    assert all(row["payload"]["agent_rule_version"] == "2.7" for row in journal if row["family"] == "agent_io")
    assert {name: digest(path.read_bytes()) for name, path in PROMPT_PATHS.items()} == original_hashes
