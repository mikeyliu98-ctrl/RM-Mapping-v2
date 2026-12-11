"""Offline integration checks for independently runnable analytical stages."""

from copy import deepcopy
import json

from openpyxl import load_workbook
import pytest

from audit_logging import PipelineAuditLogger
from config import AgentModelConfiguration
from knowledge_loader import roadmap_by_number
from policy_mapping_workflow.bridge import (
    Bridge, WorkflowPipeline, dump_extraction, dump_mapping, dump_runtime,
    load_extraction, load_mapping, load_runtime, runtime_from_document,
    table_evidence_has_one_row,
)
from schemas import (
    ActionMatchDecision, CandidateType, ChunkActionExtractionOutput, ChunkCompletion,
    ChunkTargetExtractionOutput, CompletionStatus, Domain, ExtractedPolicyActionDraft,
    ExtractedPolicyTargetDraft, ErrorCode, InstrumentType, MappingValidationDecision, MatchOutcome,
    OmissionAuditOutput, ReviewDecision, RoadmapOptionAssessment, TargetContext,
    PolicyTargetCandidate, TargetMatchDecision, ZeroRowChallengeOutput,
)


ACTION = "The Ministry shall establish farm-level emissions measurement."
TARGET = "Increase measurement coverage to 30 percent by 2030."


def document(source_id="D001", text=ACTION + "\n" + TARGET, *, status="complete", pages=1):
    return {"source_id": source_id, "filename": f"{source_id}.pdf", "pdf_sha256": "a" * 64,
        "content_sha256": "b" * 64, "total_pdf_pages": pages, "content_path": "/frozen/assembled.json",
        "status": status, "errors": [], "warnings": [],
        "units": [{"unit_id": f"{source_id}-P{number:05d}", "locator": f"PDF p. {number}; printed p. {number + 3}",
            "text": text, "page_number": number, "section_title": "", "image_path": None,
            "layout_sensitive": False, "unreadable": False, "metadata": {"tables": "[]"}}
            for number in range(1, pages + 1)]}


def completion(chunk):
    return ChunkCompletion(chunk_id=chunk.chunk_id, assigned_page_ids=chunk.primary_unit_ids,
        processed_page_ids=chunk.primary_unit_ids, completion_status=CompletionStatus.COMPLETE)


def option():
    return RoadmapOptionAssessment(roadmap_action_number="0A", intervention_match=True,
        object_match=True, outcome_match=True, actor_or_beneficiary_match=True,
        scale_match=True, mechanism_match=True, mandatory_qualifiers_match=True,
        disqualifier_triggered=False, stronger_candidate_exists=False, assessment="Offline criteria match.")


class ActionAgent:
    def run(self, *, chunk, **kwargs):
        if "FAIL" in chunk.primary_units[0].text:
            raise ValueError("Offline source-specific failure")
        return ChunkActionExtractionOutput(completion=completion(chunk), actions=[
            ExtractedPolicyActionDraft(domain=Domain.DATA,
                policy_action="Establish farm-level emissions measurement", instrument_type=InstrumentType.DATA_SYSTEM,
                evidence_quote=ACTION, page_or_section=unit.locator, source_unit_ids=[unit.unit_id],
                atomic_measure="farm-level emissions measurement system", year="2026", policy_document="Explicit Plan", publisher="Ministry")
            for unit in chunk.primary_units if ACTION in unit.text])


class TargetAgent:
    def run(self, *, chunk, **kwargs):
        return ChunkTargetExtractionOutput(completion=completion(chunk), targets=[
            ExtractedPolicyTargetDraft(domain=Domain.DATA, target_description="Increase measurement coverage",
                target="Increase coverage to 30 percent", target_numeric_value=30, units="percent",
                evidence_quote=TARGET, page_or_section=unit.locator, source_unit_ids=[unit.unit_id],
                atomic_measure="measurement coverage endpoint", by_when="2030",
                target_context=TargetContext.ABSOLUTE_INCREASE_TARGET, year="2026", policy_document="Explicit Plan", publisher="Ministry")
            for unit in chunk.primary_units if TARGET in unit.text])


class ActionMatcher:
    def run(self, *, candidates, **kwargs):
        return [ActionMatchDecision(candidate_id=item.candidate_id, outcome=MatchOutcome.HIGH,
            roadmap_action_number="0A", evaluated_options=[option()], explanation="Complete offline criteria match.")
            for item in candidates]


class TargetMatcher:
    def run(self, *, candidates, **kwargs):
        return [TargetMatchDecision(candidate_id=item.candidate_id, outcome=MatchOutcome.HIGH,
            roadmap_action_number="0A", evaluated_options=[option()], explanation="Complete offline criteria match.")
            for item in candidates]


class Validator:
    def validate_mappings(self, *, candidates, **kwargs):
        return [MappingValidationDecision(candidate_id=item["candidate_id"], candidate_type=CandidateType(item["candidate_type"]),
            decision=ReviewDecision.APPROVE, validated_outcome=MatchOutcome.HIGH,
            roadmap_action_number="0A", explanation="Adversarial precision validation passed.") for item in candidates]

    def omission_audit(self, *, chunk, **kwargs):
        return OmissionAuditOutput(completion=completion(chunk), challenge_complete=True,
            audit_explanation="Every source page was independently challenged; no missed commitments.")

    def zero_row_challenge(self, *, chunk, **kwargs):
        return ZeroRowChallengeOutput(completion=completion(chunk), challenge_complete=True,
            zero_row_closeable=True, audit_explanation="Background-only document has no operative commitments.")


@pytest.fixture
def context(tmp_path, monkeypatch):
    monkeypatch.setattr("orchestrator.retrieve_roadmap_options", lambda **kwargs: [roadmap_by_number()["0A"]])
    classes = {"PolicyActionExtractionAgent": ActionAgent, "PolicyTargetExtractionAgent": TargetAgent,
        "PolicyActionMatchingAgent": ActionMatcher, "PolicyTargetMatchingAgent": TargetMatcher,
        "ResultValidationAgent": Validator}
    calls = []
    def factory(agent_class, kwargs):
        calls.append((agent_class.__name__, kwargs))
        return classes[agent_class.__name__]()
    return {"run_id": "OFFLINE-STAGED", "country": "Ethiopia", "run_dir": tmp_path,
        "logger": PipelineAuditLogger(run_id="OFFLINE-STAGED"), "models": AgentModelConfiguration(),
        "agent_factory": factory, "factory_calls": calls}


def run_stages(documents, context, stages=None):
    outputs = {}
    for stage in stages or ("actions", "targets", "evidence", "mapping", "closure", "export"):
        outputs[stage] = Bridge().run(stage, {"documents": documents, "previous": outputs}, context)
        outputs[stage] = json.loads(json.dumps(outputs[stage]))
    return outputs


def test_full_separate_stages_reuse_precision_and_closure(context):
    docs = [document(), document("D002", "This document describes historical conditions only.")]
    original = deepcopy(docs)
    outputs = run_stages(docs, context)
    assert docs == original
    assert all(not stage["partial"] for stage in outputs.values())
    result = outputs["export"]["result"]
    assert len(result["policy_actions"]) == len(result["policy_targets"]) == 1
    assert len(result["audit_report"]["manifest"]) == 2
    assert result["audit_report"]["manifest"][1]["zero_row_challenge_complete"]
    assert all(assertion["passed"] for assertion in result["audit_report"]["reconciliation_assertions"])
    assert any(name == "ResultValidationAgent" for name, _ in context["factory_calls"])
    assert outputs["mapping"]["documents"][0]["mapping"]["mapping_validations"][0]["decision"] == "APPROVE"
    book = load_workbook(outputs["export"]["artifacts"]["workbook"], read_only=True)
    assert book.sheetnames == ["Policy Actions", "Policy Targets"]
    book.close()
    assert context["logger"].candidate_history


def test_json_round_trip_has_no_temporary_runtime_dependency(context):
    runtime = runtime_from_document(document(), "Ethiopia")
    assert dump_runtime(load_runtime(json.loads(json.dumps(dump_runtime(runtime))))) == dump_runtime(runtime)
    outputs = run_stages([document()], context, stages=("actions", "targets", "evidence", "mapping"))
    extraction = outputs["evidence"]["documents"][0]["extraction"]
    mapping = outputs["mapping"]["documents"][0]["mapping"]
    assert dump_extraction(load_extraction(extraction)) == extraction
    assert dump_mapping(load_mapping(mapping)) == mapping


def test_one_document_failure_preserves_other_document_and_partial_export(context):
    outputs = run_stages([document(), document("D002", "FAIL")], context)
    assert outputs["actions"]["documents"][1]["status"] == "failed"
    assert outputs["evidence"]["documents"][0]["status"] == "complete"
    assert outputs["export"]["partial"]
    assert len(outputs["export"]["result"]["policy_actions"]) == 1
    manifest = outputs["export"]["result"]["audit_report"]["manifest"]
    assert len(manifest) == 2 and manifest[1]["failure_reason"]
    assert "PARTIAL" in outputs["export"]["artifacts"]["workbook"]


def test_failed_page_inventory_never_satisfies_extraction_coverage(context):
    doc = document(pages=2)
    doc["units"][1]["unreadable"] = True
    output = Bridge().run("actions", {"documents": [doc]}, context)
    assert output["partial"] and output["documents"][0]["status"] == "partial"
    assert output["documents"][0]["processed_page_ids"] == ["D001-P00001"]
    assert output["documents"][0]["outputs"]  # A failed page cannot discard its readable sibling.


def test_evidence_barrier_requires_both_independent_branches(context):
    outputs = run_stages([document()], context, stages=("actions", "evidence"))
    assert outputs["evidence"]["documents"][0]["status"] == "failed"
    assert "targets" in outputs["evidence"]["documents"][0]["error"]


def test_upstream_partial_content_cannot_be_exported_as_complete(context):
    outputs = run_stages([document(status="partial")], context)
    assert all(stage["partial"] for stage in outputs.values())
    assert len(outputs["export"]["result"]["policy_actions"]) == 1
    assert not outputs["export"]["complete_export"]


def table_unit(cells):
    unit = runtime_from_document(document(), "Ethiopia").snapshot.units[0]
    unit.layout_sensitive = True
    unit.metadata["tables"] = json.dumps([{"block_id": "B1", "row_count": 3, "column_count": 3, "cells": cells}])
    return unit


def candidate_for(unit, quote):
    return type("EvidenceCandidate", (), {"source_unit_ids": [unit.unit_id], "evidence_quote": quote})()


def test_table_row_gate_rejects_cross_row_label_value_pairing():
    unit = table_unit([
        {"row": 0, "column": 0, "text": "Indicator", "is_header": True},
        {"row": 0, "column": 1, "text": "2030", "is_header": True},
        {"row": 1, "column": 0, "text": "Coverage", "is_header": False},
        {"row": 1, "column": 1, "text": "30", "is_header": False},
        {"row": 2, "column": 0, "text": "Training", "is_header": False},
        {"row": 2, "column": 1, "text": "60", "is_header": False}])
    assert table_evidence_has_one_row(candidate_for(unit, "Coverage | 30 | 2030"), {unit.unit_id: unit})
    assert not table_evidence_has_one_row(candidate_for(unit, "Coverage | 60 | 2030"), {unit.unit_id: unit})


def test_table_row_gate_supports_explicit_rowspans_and_rejects_missing_structure():
    unit = table_unit([
        {"row": 0, "column": 0, "text": "Indicator", "is_header": True},
        {"row": 1, "column": 0, "row_span": 2, "text": "Coverage", "is_header": False},
        {"row": 2, "column": 1, "text": "30", "is_header": False}])
    assert table_evidence_has_one_row(candidate_for(unit, "Indicator | Coverage | 30"), {unit.unit_id: unit})
    unit.metadata["tables"] = "[]"
    assert not table_evidence_has_one_row(candidate_for(unit, "Indicator | Coverage | 30"), {unit.unit_id: unit})


def test_production_factory_default_is_plain_constructor(context):
    from orchestrator import FiveAgentPolicyMappingPipeline
    class Agent:
        def __init__(self, **kwargs):
            self.values = kwargs
    production = FiveAgentPolicyMappingPipeline(api_key="unused-offline")
    assert production._new_agent(Agent, model="model").values == {"model": "model"}
    injected = WorkflowPipeline(context)
    assert isinstance(injected._new_agent(type("PolicyActionExtractionAgent", (), {}), model="test"), ActionAgent)


def test_frozen_roadmap_must_match_loaded_production_criteria(context):
    from knowledge_loader import load_roadmap_actions
    context["roadmap_snapshot"] = deepcopy(load_roadmap_actions())
    WorkflowPipeline(context)
    context["roadmap_snapshot"][0]["full_description"] += " Changed frozen knowledge"
    with pytest.raises(ValueError, match="differ from the frozen"):
        WorkflowPipeline(context)


def test_numeric_substring_does_not_prove_table_value():
    unit = table_unit([
        {"row": 0, "column": 0, "text": "2030", "is_header": True},
        {"row": 1, "column": 0, "text": "Coverage", "is_header": False},
        {"row": 1, "column": 1, "text": "60", "is_header": False}])
    assert not table_evidence_has_one_row(candidate_for(unit, "Coverage | 30 | 2030"), {unit.unit_id: unit})


def test_table_row_gate_is_part_of_normal_and_recovery_source_gates(context):
    runtime = runtime_from_document(document(), "Ethiopia")
    unit = table_unit([
        {"row": 0, "column": 0, "text": "2030", "is_header": True},
        {"row": 1, "column": 0, "text": "Coverage", "is_header": False},
        {"row": 1, "column": 1, "text": "30", "is_header": False},
        {"row": 2, "column": 0, "text": "Training", "is_header": False},
        {"row": 2, "column": 1, "text": "60", "is_header": False}])
    unit.text = "2030\nCoverage | 30\nTraining | 60"
    runtime.snapshot.units[0] = unit
    runtime.unit_lookup[unit.unit_id] = unit
    candidate = PolicyTargetCandidate(domain=Domain.DATA, target_description="Increase coverage",
        target="Increase coverage to 60", target_numeric_value=60, units="percent", evidence_quote="Coverage | 60 | 2030",
        page_or_section=unit.locator, source_unit_ids=[unit.unit_id], atomic_measure="coverage endpoint",
        candidate_id="D001-T00001", source_id="D001", origin_chunk_id="D001-C0001")
    actions, targets, decisions = WorkflowPipeline(context)._source_gate_candidates(runtime=runtime, actions=[], targets=[candidate],
        action_origin_pages={}, target_origin_pages={"D001-C0001": {unit.unit_id}}, explanation_prefix="Test")
    assert not targets and not actions
    assert decisions[0].error_codes == [ErrorCode.INCOMPLETE_EVIDENCE]


def test_changed_content_cannot_reuse_old_extraction_branches(context):
    outputs = run_stages([document()], context, stages=("actions", "targets"))
    changed = document(text=ACTION + "\nA changed policy paragraph.")
    output = Bridge().run("evidence", {"documents": [changed], "previous": outputs}, context)
    assert output["documents"][0]["status"] == "failed"
    assert "different frozen document" in output["documents"][0]["error"]


def test_image_opt_out_removes_imported_page_images():
    doc = document()
    doc["units"][0]["image_path"] = "/frozen/page.png"
    assert runtime_from_document(doc, "Ethiopia", include_images=False).snapshot.units[0].image_path is None


def test_omission_recovery_reenters_production_matching_and_validation(context):
    original_factory = context["agent_factory"]
    class EmptyActionAgent:
        def run(self, *, chunk, **kwargs):
            return ChunkActionExtractionOutput(completion=completion(chunk), actions=[])
    class RecoveringValidator(Validator):
        def omission_audit(self, *, chunk, pass_number, **kwargs):
            missed = ActionAgent().run(chunk=chunk).actions if pass_number == 1 else []
            return OmissionAuditOutput(completion=completion(chunk), missed_actions=missed,
                challenge_complete=True, audit_explanation="Recovered a source-grounded candidate." if missed else "Closure established.")
    def factory(cls, kwargs):
        if cls.__name__ == "PolicyActionExtractionAgent":
            return EmptyActionAgent()
        if cls.__name__ == "ResultValidationAgent":
            return RecoveringValidator()
        return original_factory(cls, kwargs)
    context["agent_factory"] = factory
    outputs = run_stages([document(text=ACTION)], context)
    assert not outputs["evidence"]["documents"][0]["extraction"]["actions"]
    result = outputs["export"]["result"]
    assert result["audit_report"]["complete_export"]
    assert len(result["policy_actions"]) == 1
    assert result["audit_report"]["manifest"][0]["omission_audit_passes"] == 2
    assert len(result["audit_report"]["action_match_decisions"]) == 1
    assert len(result["audit_report"]["mapping_validation_decisions"]) == 1
    assert any(item.change_type == "ROUTED" for item in context["logger"].candidate_history)


def test_precision_failure_keeps_extraction_checkpoint_and_candidate_ledger(context):
    original_factory = context["agent_factory"]
    class FailingValidator(Validator):
        def validate_mappings(self, **kwargs):
            raise ValueError("Precision validation is unavailable")
    context["agent_factory"] = lambda cls, kwargs: FailingValidator() if cls.__name__ == "ResultValidationAgent" else original_factory(cls, kwargs)
    outputs = run_stages([document()], context)
    row = outputs["mapping"]["documents"][0]
    assert row["status"] == "failed" and row["partial_extraction"]["actions"]
    result = outputs["export"]["result"]
    assert outputs["export"]["partial"]
    assert not result["policy_actions"]
    assert len(result["audit_report"]["candidate_ledger"]) == 2


def test_export_rerun_rejects_overwrite_before_writing_new_artifacts(context):
    outputs = run_stages([document()], context)
    paths = set((context["run_dir"] / "exports").iterdir())
    with pytest.raises(FileExistsError):
        Bridge().run("export", {"documents": [document()], "previous": outputs}, context)
    assert set((context["run_dir"] / "exports").iterdir()) == paths


def test_report_preserves_actual_provider_and_api_default_setting(context):
    context["model_configuration"] = {"agent_1_model": "gpt-6-luna", "agent_1_provider": "openai",
                                      "agent_1_reasoning": "API default", "agent_5_reasoning": "high"}
    result = run_stages([document()], context)["export"]["result"]
    assert result["audit_report"]["model_configuration"] == context["model_configuration"]


def test_opt_in_source_images_are_bounded_cached_and_outside_frozen_inputs(context):
    import pymupdf as fitz
    from pathlib import Path
    from hashlib import sha256
    frozen = context["run_dir"] / "inputs" / "D001"
    frozen.mkdir(parents=True)
    source = frozen / "source.pdf"
    pdf = fitz.open()
    pdf.new_page(width=2000, height=1500)
    pdf.save(source)
    pdf.close()
    original = source.read_bytes()
    doc = document()
    doc.update(content_path=str(frozen / "assembled.json"), source_pdf_path=str(source),
               pdf_sha256=sha256(original).hexdigest())
    doc["units"][0]["layout_sensitive"] = True
    context["include_images"] = True
    first = Bridge().run("actions", {"documents": [doc]}, context)
    unit = first["documents"][0]["runtime"]["units"][0]
    image = Path(unit["image_path"])
    assert context["run_dir"] / "prepared_images" in image.parents
    assert frozen not in image.parents
    with fitz.open(image) as rendered:
        assert max(rendered[0].rect.width, rendered[0].rect.height) <= 2400
    stamp = image.stat().st_mtime_ns
    Bridge().run("targets", {"documents": [doc]}, context)
    assert image.stat().st_mtime_ns == stamp
    assert source.read_bytes() == original
    assert not list(frozen.glob("*.png"))
    image.write_bytes(b"tampered derived image")
    repaired = Bridge().run("actions", {"documents": [doc]}, context)
    assert repaired["documents"][0]["status"] == "complete"
    assert image.read_bytes().startswith(b"\x89PNG")


def test_opt_in_image_preparation_rejects_wrong_original_pdf_hash(context):
    source = context["run_dir"] / "source.pdf"
    source.write_bytes(b"not the declared original PDF")
    doc = document()
    doc["source_pdf_path"] = str(source)
    doc["units"][0]["layout_sensitive"] = True
    context["include_images"] = True
    output = Bridge().run("actions", {"documents": [doc]}, context)
    assert output["documents"][0]["status"] == "failed"
    assert "hash differs" in output["documents"][0]["error"]
    assert not context["factory_calls"]


def test_focused_omission_keeps_validated_rows_in_partial_export(context, monkeypatch):
    from document_processing.chunking import DocumentChunk
    from schemas import OmissionAuditRecord

    docs = [document(pages=3)]
    docs[0]["units"][2]["metadata"]["extraction_status"] = "partial"
    outputs = run_stages(docs, context, stages=("actions", "targets", "evidence", "mapping"))
    assigned = []

    def scripted_pass(pipeline, mapping, *, pass_number):
        runtime = mapping.extraction.runtime
        if pass_number == 1:
            runtime.chunks = [DocumentChunk(unit.unit_id, "D001", [unit], [], [])
                              for unit in runtime.snapshot.units]
        planned = pipeline._omission_follow_up_chunks or runtime.chunks
        pages = [page for chunk in planned for page in chunk.primary_unit_ids]
        assigned.append(pages)
        stable = pass_number == 2
        runtime.record.omission_audit_complete = stable
        return mapping, OmissionAuditRecord(
            source_id="D001", pass_number=pass_number, processed_page_ids=pages,
            challenge_complete=True, new_actions_found=0, new_targets_found=int(not stable),
            audit_explanation="Scripted offline coverage."), [], stable

    monkeypatch.setattr(WorkflowPipeline, "_run_omission_audit_pass", scripted_pass)
    context.update(settings={"targeted_omission_follow_up": True}, page_scheduler=object())
    outputs["closure"] = Bridge().run("closure", {"documents": docs, "previous": outputs}, context)
    assert assigned == [["D001-P00001", "D001-P00002", "D001-P00003"], ["D001-P00003"]]
    row = outputs["closure"]["documents"][0]
    assert row["status"] == "partial" and row["omission_closure_unproven"]
    assert not row["mapping"]["extraction"]["runtime"]["record"]["omission_audit_complete"]
    export = Bridge().run("export", {"documents": docs, "previous": outputs}, context)
    assert not export["complete_export"]
    assert export["result"]["policy_actions"] == row["mapping"]["action_rows"]
    assert export["result"]["policy_targets"] == row["mapping"]["target_rows"]
    assert export["result"]["policy_actions"] and export["result"]["policy_targets"]


def test_source_title_stays_bound_when_omission_adds_a_shortened_title(context):
    from types import SimpleNamespace
    from schemas import DocumentState

    title = "National Nutrition Sensitive Agri-Food Systems Strategy"
    doc = document(text=f"{title}\n\n(2024 – 2030)\n\n{ACTION}")
    runtime = runtime_from_document(doc, "Ethiopia")
    pipeline = WorkflowPipeline(context)
    candidate = SimpleNamespace(candidate_id="A1", policy_document=title, year="2024", publisher="")
    pipeline._update_metadata_from_candidates(runtime, [candidate], [])
    assert candidate.policy_document == f"{title} (2024 – 2030)"
    assert runtime.record.complete_official_title == candidate.policy_document

    runtime.record.current_review_state = DocumentState.OMISSION_AUDIT_PENDING
    later = SimpleNamespace(candidate_id="A2", policy_document=title, year="2030", publisher="Proposed publisher")
    pipeline._update_metadata_from_candidates(runtime, [candidate, later], [])
    assert later.policy_document == candidate.policy_document
    assert runtime.record.year == "2024"
    assert runtime.record.publisher == ""
