"""Tests for the prompt-cache pilot profile and the paper-baseline guard (8 Dec 2026)."""

from __future__ import annotations

import json
import threading
from types import SimpleNamespace

from openpyxl import load_workbook
import pytest

from policy_mapping_v2.core.config import ACTION_COLUMNS, ACTION_COLUMNS_WITH_SECONDARY
from policy_mapping_v2.core.deterministic_validator import finalize_rows
from policy_mapping_v2.core.document_processing.chunking import DocumentChunk
from policy_mapping_v2.core.document_processing.readers import DocumentSnapshot, DocumentUnit
from policy_mapping_v2.core.excel_writer import build_policy_mapping_rows_workbook
from policy_mapping_v2.core.export_validator import validate_exported_workbook
from policy_mapping_v2.core.schemas import (
    ActionMatchDecision,
    CandidateType,
    ChunkCompletion,
    ChunkTargetExtractionOutput,
    CompletionStatus,
    Domain,
    InstrumentType,
    MappingValidationDecision,
    MatchOutcome,
    PolicyActionCandidate,
    PolicyActionRow,
    PolicyActionRowWithSecondary,
    ReviewDecision,
    RoadmapOptionAssessment,
    SecondaryActionMatchDecision,
    SourceManifestRecord,
)
from policy_mapping_v2.evidence.plan_coverage import plan_checklist, source_cues
from policy_mapping_v2.matching.matching_checkpoints import request_candidates
from policy_mapping_v2.matching.matching_v28 import (
    GENERIC_REVISION,
    as_review,
    check_review,
    single_review_model,
)
from policy_mapping_v2.matching.validation_payload import compact_validation_input
from policy_mapping_v2.rules.profiles import (
    AUTOMATIC_REVIEW_PROFILES,
    CACHE_PROFILE,
    GENERAL_PROFILE,
    LATEST_PROFILE,
    RECALL_PROFILE,
    available_profiles,
    load_profile,
)
from policy_mapping_v2.tools import cache_report
from policy_mapping_v2.workflow import prompt_cache
from policy_mapping_v2.workflow.page_runner import run_pages
from policy_mapping_v2.workflow.transport import AgentFactory


def _assessment(number):
    return RoadmapOptionAssessment(
        roadmap_action_number=number, intervention_match=True, object_match=True, outcome_match=True,
        actor_or_beneficiary_match=True, scale_match=True, mechanism_match=True,
        mandatory_qualifiers_match=True, disqualifier_triggered=False, stronger_candidate_exists=False,
        assessment="Directly supported by the quoted evidence.")


def _component(passes=True):
    value = _assessment("X").model_dump(mode="json")
    value.pop("roadmap_action_number")
    if not passes:
        value.update(object_match=False, outcome_match=False)
    return value


def _option(number, domain, other=False):
    return {"roadmap_action_number": number, "domain": domain, "domain_other_action": other,
            "roadmap_action_in_brief": f"Action {number}"}


LIVESTOCK = [_option("1A", "Livestock"), _option("1C", "Livestock"), _option("1J", "Livestock", True)]
CROPS = [_option("3D", "Crops"), _option("3N", "Crops", True)]


# --------------------------------------------------------------- profile


def test_cache_profile_is_a_pilot_on_top_of_general_v1_and_leaves_other_profiles_alone():
    assert LATEST_PROFILE == GENERAL_PROFILE  # the pilot is opt-in
    assert CACHE_PROFILE in AUTOMATIC_REVIEW_PROFILES
    cache, general, paper = (load_profile(p) for p in (CACHE_PROFILE, GENERAL_PROFILE, RECALL_PROFILE))
    assert cache["prompt_cache_version"] == prompt_cache.VERSION
    assert cache["prompt_cache_warmup"] and cache["prompt_cache_key"]
    assert cache["general_workflow_version"] == general["general_workflow_version"]
    assert cache["instructions"] == general["instructions"] and cache["roadmap"] == general["roadmap"]
    assert cache["rules_version"].endswith("+prompt-cache-1")
    assert "workflow/prompt_cache.py" in cache["files"]
    for profile in (general, paper):
        assert "prompt_cache_version" not in profile and "prompt_cache_key" not in profile
    labels = {row["profile_id"]: row["label"] for row in available_profiles()}
    assert "pilot" in labels[CACHE_PROFILE] and "paper baseline" in labels[RECALL_PROFILE]


# --------------------------------------------------------------- paper baseline guard


def test_paper_baseline_action_schema_and_export_layout_are_unchanged():
    assert "second_roadmap_action_number" not in ActionMatchDecision.model_fields
    assert "second_Roadmap_Action_linkage" not in PolicyActionRow.model_fields
    assert len(ACTION_COLUMNS) == 13 and "second_Roadmap_Action_linkage" not in ACTION_COLUMNS
    assert ACTION_COLUMNS_WITH_SECONDARY[4] == "second_Roadmap_Action_linkage"
    schema = json.dumps(single_review_model("D001-A00001", LIVESTOCK, False, revision=6).model_json_schema())
    assert "second_Roadmap_Action_linkage" not in schema


def _action_candidate():
    return PolicyActionCandidate(
        candidate_id="D001-A00001", source_id="D001", origin_chunk_id="D001-C0001", domain=Domain.LIVESTOCK,
        policy_action="Establish disease-free zones.", year="2026", policy_document="Plan",
        page_or_section="PDF p. 4", publisher="Ministry", instrument_type=InstrumentType.VISION,
        evidence_quote="Establish disease-free zones.", source_unit_ids=["D001-P00004"],
        atomic_measure="Disease-free zones", extraction_explanation="Explicit commitment.")


def _validation(secondary):
    return MappingValidationDecision(
        candidate_id="D001-A00001", candidate_type=CandidateType.ACTION, decision=ReviewDecision.APPROVE,
        validated_outcome=MatchOutcome.HIGH, roadmap_action_number="1C",
        second_roadmap_action_number=secondary, explanation="Supported.")


@pytest.mark.parametrize("secondary_profile", [False, True])
def test_only_secondary_profiles_export_an_action_secondary_and_both_layouts_validate(tmp_path, secondary_profile):
    roadmap = {row["roadmap_action_number"]: row for row in load_profile(GENERAL_PROFILE)["roadmap"]}
    match_type = SecondaryActionMatchDecision if secondary_profile else ActionMatchDecision
    match = match_type(candidate_id="D001-A00001", outcome=MatchOutcome.HIGH, roadmap_action_number="1C",
                       evaluated_options=[_assessment("1C")], explanation="Supported.")
    rows, targets = finalize_rows(country="Testland", actions=[_action_candidate()], targets=[],
        action_matches=[match], target_matches=[], mapping_validations=[_validation("1A")], roadmap=roadmap)
    assert isinstance(rows[0], PolicyActionRowWithSecondary) is secondary_profile
    path = tmp_path / "out.xlsx"
    path.write_bytes(build_policy_mapping_rows_workbook(rows, targets))
    assert validate_exported_workbook(path) == {"policy_actions_rows": 1, "policy_targets_rows": 0}
    headers = next(load_workbook(path, read_only=True)["Policy Actions"].values)
    assert list(headers) == (ACTION_COLUMNS_WITH_SECONDARY if secondary_profile else ACTION_COLUMNS)


def test_paper_baseline_plan_cues_and_validation_order_are_unchanged():
    text = ("Vision 2030\n\nThe Ministry operates 20 cattle dips across arid counties.\n\n"
            "The government will build 10 wholesale hubs for producers by 2012.")
    unit = DocumentUnit("D001-P00001", "PDF p. 1", text, 1)
    chunk = DocumentChunk("D001-C0001", "D001", [unit], [], [])
    paper = [cue["source_cue"] for cue in source_cues(chunk)]
    general = [cue["source_cue"] for cue in source_cues(chunk, include_coordinated=True)]
    assert not any("operates" in cue for cue in paper) and any("operates" in cue for cue in general)
    assert "coordinated items" not in plan_checklist(chunk, ledger=[])["instructions"]
    payload = {"document_isolation": {"source_id": "D001"}, "candidates": [
        {"candidate_id": "D001-A00001", "roadmap_options": [_option("1C", "Livestock")]}], "evidence_pages": []}
    items = [{"role": "user", "content": [{"type": "input_text", "text": json.dumps(payload)}]}]
    assert list(json.loads(compact_validation_input(items)[0]["content"][0]["text"]))[-1] == "shared_roadmap_criteria"


# --------------------------------------------------------------- numeric re-check is additive


def _runtime(units):
    ids = [unit.unit_id for unit in units]
    record = SourceManifestRecord(source_id="D001", country="Testland", exact_uploaded_filename="plan.pdf",
        file_sha256="a" * 64, total_pdf_pages=len(units), expected_page_ids=ids)
    snapshot = DocumentSnapshot("D001", "plan.pdf", "a" * 64, len(units), units, "b" * 64)
    return SimpleNamespace(record=record, snapshot=snapshot, chunks=[DocumentChunk("D001-C0001", "D001", units, [], [])],
                           unit_lookup={unit.unit_id: unit for unit in units})


class _Logger:
    def __init__(self):
        self.events = []

    def log_event(self, **kwargs):
        self.events.append(kwargs)


def test_failed_numeric_recheck_keeps_the_first_pass_complete():
    unit = DocumentUnit("D001-P00001", "PDF p. 1", "Construct 2 multipurpose dams with 2.4 billion m3 capacity.", 1)
    runtime = _runtime([unit])

    def runner(chunk):
        if "-NUMRETRY-" in chunk.chunk_id:
            raise RuntimeError("provider timeout")
        return ChunkTargetExtractionOutput(completion=ChunkCompletion(chunk_id=chunk.chunk_id,
            assigned_page_ids=chunk.primary_unit_ids, processed_page_ids=chunk.primary_unit_ids,
            completion_status=CompletionStatus.COMPLETE), targets=[])

    logger = _Logger()
    _, processed, errors, audits = run_pages(runtime, runner, stage="agent_2_target_extraction", logger=logger,
        serialize_chunk=lambda c: {"chunk_id": c.chunk_id}, retry_empty_numeric_pages=lambda unit, output: True)
    assert processed == ["D001-P00001"] and errors == []
    assert all(audit["status"] == "complete" for audit in audits)
    kinds = [event["event_type"] for event in logger.events]
    assert kinds.count("NUMERIC_ZERO_TARGET_RETRY_SCHEDULED") == 1
    assert "NUMERIC_ZERO_TARGET_RETRY_FAILED" in kinds


# --------------------------------------------------------------- one response schema for every candidate


def test_generic_schema_is_identical_across_candidates_and_option_sets():
    first = single_review_model("D001-A00001", LIVESTOCK, False, revision=GENERIC_REVISION)
    second = single_review_model("D001-A00999", [*LIVESTOCK, *CROPS], False, revision=GENERIC_REVISION)
    assert first is second and first.__name__ == "SingleActionMatching_g8"
    text = json.dumps(first.model_json_schema())
    assert "1A" not in text and "D001" not in text
    assert single_review_model("x", LIVESTOCK, True, revision=GENERIC_REVISION).__name__ == "SingleTargetMatching_g8"


def _generic_output(model, tests, others=None, selected="1C", outcome="High"):
    return model.model_validate({
        "decision": {"candidate_id": "D001-A00001", "outcome": outcome, "selected_Roadmap_Action_number": selected,
                     "second_Roadmap_Action_linkage": None, "explanation": "Supported."},
        "specific_tests": tests, "other_tests": others})


def test_generic_review_is_checked_in_python():
    model = single_review_model("D001-A00001", LIVESTOCK, False, revision=GENERIC_REVISION)
    good = [{"roadmap_action_number": "1A", "survives": False, "reason": "Not genetics.", "component_assessment": None},
            {"roadmap_action_number": "1C", "survives": True, "reason": "Disease control.",
             "component_assessment": _component()}]
    review = as_review(_generic_output(model, good))
    check_review(review, LIVESTOCK, allow_other_secondary=True, expected_candidate_id="D001-A00001")
    assert isinstance(review.decision, SecondaryActionMatchDecision)
    assert review.decision.evaluated_options[0].roadmap_action_number == "1C"
    with pytest.raises(ValueError, match="omitted, duplicated or invented"):
        check_review(as_review(_generic_output(model, good[1:])), LIVESTOCK)
    with pytest.raises(ValueError, match="more than once"):
        as_review(_generic_output(model, [*good, good[1]]))
    with pytest.raises(ValueError, match="lacks its component assessment"):
        as_review(_generic_output(model, [good[0], {**good[1], "component_assessment": None}]))
    others = [{"roadmap_action_number": "1J", "survives": True, "reason": "Livestock Other.",
               "component_assessment": _component()}]
    rejected = [{**test, "survives": False, "component_assessment": None} for test in good]
    fallback = as_review(_generic_output(model, rejected, others, selected="1J", outcome="Medium"))
    check_review(fallback, LIVESTOCK)


# --------------------------------------------------------------- request layout


def test_candidates_of_one_domain_share_the_first_message_and_saved_requests_decode():
    first = prompt_cache.matching_messages(LIVESTOCK, "Livestock")
    second = prompt_cache.matching_messages([*LIVESTOCK, *CROPS], "Livestock")
    assert first[0] == second[0] and len(first) == 1 and len(second) == 2
    assert "3D" in second[1]["content"][0]["text"] and "3D" not in second[0]["content"][0]["text"]
    assert "{" not in prompt_cache.MATCHING_TASK and "[" not in prompt_cache.MATCHING_TASK
    options = [*CROPS, *LIVESTOCK]  # original order is kept through the round trip
    candidate = {"candidate_id": "D001-A00001", "policy_action": "Establish disease-free zones."}
    message = {"role": "user", "content": [{"type": "input_text", "text":
        "Source isolation key: D001. Review ONLY candidate D001-A00001. \n" + json.dumps(
            {"candidate": candidate, "roadmap_option_numbers": [row["roadmap_action_number"] for row in options]})}]}
    request = {"logical": {"input": [*prompt_cache.matching_messages(options, "Livestock"), message]}}
    assert request_candidates(request) == [(candidate, options)]


def _wire(first_text, instructions="rules"):
    return {"model": "gpt-6-luna", "instructions": instructions, "text": {"format": {"name": "S"}},
            "input": [{"role": "user", "content": [{"type": "input_text", "text": first_text}]}]}


def test_prefix_identity_groups_requests_that_share_a_cacheable_start():
    own = prompt_cache.matching_messages(LIVESTOCK, "Livestock")[0]["content"][0]["text"]
    crops = prompt_cache.matching_messages(CROPS, "Crops")[0]["content"][0]["text"]
    identity = prompt_cache.prefix_identity
    assert identity(_wire(own), "openai") == identity(_wire(own), "openai")
    assert identity(_wire(own), "openai") != identity(_wire(crops), "openai")
    assert identity(_wire(own), "openai") != identity(_wire(own, "other rules"), "openai")
    # A first message without shared criteria (e.g. a validation batch) does not split the group.
    assert identity(_wire('{"candidates": [1]}'), "openai") == identity(_wire('{"candidates": [2]}'), "openai")
    assert prompt_cache.cache_key(identity(_wire(own), "openai")).startswith("pm-")


def test_warmup_gate_lets_one_request_lead_and_bounds_the_wait():
    gate = prompt_cache.WarmupGate()
    role, event, _ = gate.enter("k")
    assert role == "leader"
    results = []
    waiter = threading.Thread(target=lambda: results.append(gate.enter("k", timeout=10)))
    waiter.start()
    event.set()
    waiter.join(5)
    assert results and results[0][0] == "follower"
    lone = prompt_cache.WarmupGate()
    lone.enter("j")
    ticks = iter([0, 0, 50, 200, 200])
    role, _, waited = lone.enter("j", timeout=100, clock=lambda: next(ticks))
    assert role == "timed_out" and waited >= 100


def test_cache_key_is_added_only_for_the_pilot_profile_and_openai():
    payload = _wire(prompt_cache.matching_messages(LIVESTOCK, "Livestock")[0]["content"][0]["text"])
    pilot = SimpleNamespace(profile={"prompt_cache_key": True})
    AgentFactory._set_prompt_cache_key(pilot, payload, "openai")
    assert payload["prompt_cache_key"].startswith("pm-")
    AgentFactory._set_prompt_cache_key(pilot, payload, "claude")
    assert "prompt_cache_key" not in payload
    AgentFactory._set_prompt_cache_key(SimpleNamespace(profile={}), payload, "openai")
    assert "prompt_cache_key" not in payload


def test_warmup_is_limited_to_stage_6_of_the_pilot_profile():
    factory = SimpleNamespace(profile={"prompt_cache_warmup": True}, settings={}, _lock=threading.RLock(),
                              check_cancel=lambda: None)
    enter = AgentFactory._enter_prompt_cache_warmup
    assert enter(factory, _wire("x"), "openai", "actions") == (None, None, 0.0)
    assert enter(factory, _wire("x"), "local", "mapping") == (None, None, 0.0)
    assert enter(factory, _wire("x"), "openai", "mapping")[0] == "leader"
    assert enter(SimpleNamespace(profile={}), _wire("x"), "openai", "mapping") == (None, None, 0.0)


# --------------------------------------------------------------- cost report


def _call(path, stage, agent, usage, warm=None):
    policy = {"prompt_cache_warmup": warm} if warm else {}
    data = {"workflow_stage": stage, "agent": agent, "status": "succeeded", "usage": usage, "network_policy": policy}
    path.write_text("# call\n\n## Workflow data\n\n```yaml\n" + json.dumps(data) + "\n```\n", encoding="utf-8")


def test_cache_report_adds_up_tokens_and_cost(tmp_path):
    run = tmp_path / "run"
    (run / "calls").mkdir(parents=True)
    _call(run / "calls" / "a.md", "mapping", "action_matching",
          {"input_tokens": 1_000_000, "cached_input_tokens": 0, "cache_write_tokens": 1_000_000, "output_tokens": 0},
          warm="leader")
    _call(run / "calls" / "b.md", "mapping", "action_matching",
          {"input_tokens": 1_000_000, "cached_input_tokens": 800_000, "cache_write_tokens": 0, "output_tokens": 0},
          warm="follower")
    _call(run / "calls" / "b 2.md", "mapping", "action_matching",  # iCloud conflict copy is ignored
          {"input_tokens": 9_000_000, "cached_input_tokens": 0, "cache_write_tokens": 0, "output_tokens": 0})
    groups = cache_report.summarise(run)
    row = groups[("mapping", "action_matching")]
    assert row["calls"] == 2 and row["cached"] == 800_000 and row["fresh"] == 200_000
    assert cache_report.cost(row, cache_report.DEFAULT_PRICES) == pytest.approx(0.125 + 0.008 + 0.02)
    text = cache_report.report([run, run])
    assert "| mapping | action_matching | 2 |" in text and "## Comparison" in text and "leader 1" in text


# --------------------------------------------------------------- the matcher end to end


def test_pilot_matcher_sends_the_shared_layout_and_accepts_a_generic_review():
    from policy_mapping_v2.matching.matching_v28 import DomainCriteria, attach_matcher

    profile = load_profile(CACHE_PROFILE)
    plan = DomainCriteria(profile["roadmap"])
    checkpoints = SimpleNamespace(find=lambda *a, **k: None, incomplete=lambda *a, **k: None,
                                  save=lambda *a, **k: None)
    factory = SimpleNamespace(profile=profile, _lock=threading.RLock(), matching_criteria_plan=plan,
                              matching_checkpoints=checkpoints)
    sent = []

    def structured_call(*, input_items, output_model, receipt, audit_context):
        sent.append((input_items, output_model))
        payload = json.loads(input_items[-1]["content"][0]["text"].split("\n", 1)[1])
        required = payload["required_specific_action_numbers"]
        tests = [{"roadmap_action_number": number, "survives": number == required[0],
                  "reason": "Assessed against the quote.",
                  "component_assessment": _component() if number == required[0] else None} for number in required]
        return output_model.model_validate({"decision": {
            "candidate_id": "D001-A00001", "outcome": "High", "selected_Roadmap_Action_number": required[0],
            "second_Roadmap_Action_linkage": None, "explanation": "Supported."},
            "specific_tests": tests, "other_tests": None})

    agent = SimpleNamespace(agent_name="action_matching", structured_call=structured_call,
                            audit_logger=_Logger())
    attach_matcher(agent, profile["roadmap"], factory=factory)
    decisions = agent._match_batch(source_id="D001", batch=[_action_candidate()], terminology_support={})
    (items, model), = sent
    assert model.__name__ == "SingleActionMatching_g8"
    first = items[0]["content"][0]["text"]
    assert first.startswith(prompt_cache.MATCHING_TASK) and "D001-A00001" not in first
    family = json.loads(first.split(prompt_cache.CRITERIA_MARKER, 1)[1])
    assert family and {row["domain"] for row in family.values()} == {"Livestock"}
    assert items[-1]["content"][0]["text"].startswith("Source isolation key: D001. Review ONLY candidate D001-A00001.")
    decision, = decisions
    assert isinstance(decision, SecondaryActionMatchDecision) and decision.outcome == MatchOutcome.HIGH
    assert any(event["event_type"] == "DOMAIN_SPECIFIC_OTHER_REVIEW" and event["payload"]["matcher_version"] == "single-v8"
               for event in agent.audit_logger.events)
