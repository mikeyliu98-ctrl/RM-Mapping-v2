"""Regressions from actual v2.8 source/API shapes, plus resumable offline SDK work."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from policy_mapping_v2.core.schemas import (
    ExtractedPolicyTargetDraft,
    ActionMatchDecision,
    TargetMatchDecision,
)
from policy_mapping_v2.workflow.storage import atomic_record, read_json
from policy_mapping_v2.rules.profiles import load_profile
from policy_mapping_v2.workflow.response_normalization import normalize_policy_response
from policy_mapping_v2.evidence.evidence_repair import propose_quote_repair, numeric_signature
from policy_mapping_v2.matching.matching_v28 import (
    single_review_model,
    DomainCriteria,
    as_review,
    check_review,
)
from policy_mapping_v2.matching.matching_checkpoints import canonical_review, request_candidates

FIXTURES=Path(__file__).parent/'fixtures'


def test_actual_wire_aliases_preserve_the_population_baseline():
    raw=read_json(FIXTURES/'live-v28-source-regression.json')['raw_adoption']
    assert 'proposed_target_description' in raw and 'evidence_span' in raw
    normalized,changes=normalize_policy_response(raw,ExtractedPolicyTargetDraft,scale_baselines=True)
    parsed=ExtractedPolicyTargetDraft.model_validate(normalized)
    assert parsed.baseline_value==17500000 and parsed.target_numeric_value==21
    assert parsed.evidence_quote==raw['evidence_span']
    assert raw['baseline_value']==17.5
    assert changes[0]['reason_code']=='EXPLICIT_BASELINE_MULTIPLIER_NORMALIZED'


def test_explicit_shared_million_units_are_not_multiplied_twice():
    raw=read_json(FIXTURES/'live-v28-source-regression.json')['raw_adoption']
    raw.update(units='million people',baseline_value=17.5)
    normalized,changes=normalize_policy_response(raw,ExtractedPolicyTargetDraft,scale_baselines=True)
    assert normalized['baseline_value']==17.5 and not changes


@pytest.mark.parametrize('index',[0,1,2,3])
def test_real_discarded_measures_have_exact_cell_quote_recovery(index):
    from policy_mapping_v2.core.deterministic_validator import evidence_is_verbatim
    from policy_mapping_v2.workflow.bridge import table_evidence_has_one_row
    f=read_json(FIXTURES/'live-v28-source-regression.json')
    original=deepcopy(f)
    units={u['unit_id']:SimpleNamespace(**u) for u in f['units']}
    raw=(f['actions']+[f['targets'][-1]])[index]
    candidate=SimpleNamespace(**raw,candidate_id='RECOVERY')
    candidate.model_dump=lambda **kwargs:deepcopy(raw)
    proposal=propose_quote_repair(candidate,units)
    assert proposal is not None
    assert numeric_signature(proposal['before'])==numeric_signature(proposal['after'])
    assert evidence_is_verbatim(proposal['after'],units[raw['source_unit_ids'][0]].text,layout_sensitive=True)
    candidate.evidence_quote=proposal['after']
    # Exact cell recovery alone cannot manufacture independent image approval.
    assert table_evidence_has_one_row(candidate,units) is False
    assert f==original


def test_wrong_value_or_unseen_actor_cannot_be_repaired_from_another_row():
    f=read_json(FIXTURES/'live-v28-source-regression.json')
    units={u['unit_id']:SimpleNamespace(**u) for u in f['units']}
    milk=deepcopy(f['targets'][-1]);milk['evidence_quote']=milk['evidence_quote'].replace('10 billions','900 billions')
    assert propose_quote_repair(SimpleNamespace(**milk),units) is None
    bio=deepcopy(f['actions'][1]);bio['evidence_quote']=bio['evidence_quote'].replace('EIAR, EAA','UNSEEN MINISTRY, EAA')
    assert propose_quote_repair(SimpleNamespace(**bio),units) is None


def fixture_options(case):
    catalog={r['roadmap_action_number']:r for r in load_profile('contextual_v2_8')['roadmap']}
    return [catalog[n] for n in case['option_numbers']]


def test_live_missing_comparisons_remain_unresolved_instead_of_being_filled():
    case=read_json(FIXTURES/'live-v28-matching-regression.json')['missing_specific']
    with pytest.raises(ValueError,match='lacks required|unassigned'):
        canonical_review(case['review'],fixture_options(case),case['target'])


def test_live_other_container_error_is_recoverable_only_when_judgments_are_complete():
    cases=read_json(FIXTURES/'live-v28-matching-regression.json')
    recovered=0
    for case in cases.values():
        try:r=canonical_review(case['review'],fixture_options(case),case['target'])
        except ValueError:continue
        check_review(r,fixture_options(case));recovered+=1
        assert r.decision.candidate_id==case['candidate']['candidate_id']
        assert r.decision.outcome.value==case['review']['decision']['outcome']
    assert recovered>=1


def test_visual_request_failure_is_not_treated_as_a_policy_exclusion(tmp_path,monkeypatch):
    spec=importlib.util.spec_from_file_location('repair_table_fixture',Path(__file__).with_name('test_table_repairs_context.py'))
    fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)
    factory,runtime,candidate,logger=fixture.factory_and_runtime(tmp_path)
    runtime.record.exact_uploaded_filename='synthetic-table.pdf'
    from policy_mapping_v2.workflow import bridge
    pipeline=object.__new__(bridge.WorkflowPipeline)
    pipeline.agent_factory=factory;pipeline.audit_logger=logger
    pipeline._workflow_context={'run_dir':tmp_path/'run','stage_dir':tmp_path/'run/stages/evidence/artifacts',
        'roadmap_snapshot':load_profile('contextual_v2_8')['roadmap']}
    def fail(*a,**kw):raise RuntimeError('Scripted unavailable independent source audit')
    monkeypatch.setattr(bridge,'verify_visual_sources',fail)
    with pytest.raises(RuntimeError,match='unavailable independent source audit'):
        pipeline._source_gate_candidates(runtime=runtime,actions=[],targets=[candidate],
            action_origin_pages={},target_origin_pages={},explanation_prefix='test')


def single_response(candidate,options,target,selected='0A',*,revision=6):
    from policy_mapping_v2.core.schemas import RoadmapOptionAssessment
    detail=RoadmapOptionAssessment(roadmap_action_number=selected,intervention_match=True,object_match=True,
        outcome_match=True,actor_or_beneficiary_match=True,scale_match=True,mechanism_match=True,
        mandatory_qualifiers_match=True,disqualifier_triggered=False,stronger_candidate_exists=False,
        assessment='Synthetic independent criterion assessment.')
    cls=TargetMatchDecision if target else ActionMatchDecision
    decision=cls(candidate_id=candidate['candidate_id'],outcome='High',roadmap_action_number=selected,
        evaluated_options=[detail],explanation='Synthetic, source-supported singleton match.')
    value={'decision':decision.model_dump(mode='json'),
        'specific_tests':{r['roadmap_action_number']:{'survives':r['roadmap_action_number']==selected,
            'reason':'Synthetic criterion comparison.'}for r in options if not r.get('domain_other_action')},
        'other_test':None}
    if revision >= 5:
        value["decision"].pop("evaluated_options")
        value["specific_tests"][selected]["component_assessment"] = detail.model_dump(
            mode="json", exclude={"roadmap_action_number"})
    if revision >= 6:
        value.pop('other_test')
        value['other_tests'] = None
    return single_review_model(candidate['candidate_id'],options,target,revision=revision).model_validate(value)


def test_singleton_schema_forbids_missing_tests_wrong_ids_and_other_in_specifics():
    plan=DomainCriteria(load_profile('contextual_v2_8')['roadmap'])
    options=plan.options(candidate_text='Farm emissions measurement system',candidate_domain='Data')
    output=single_response({'candidate_id':'A1'},options,False)
    schema=type(output);valid=output.model_dump(mode='json',by_alias=True)
    missing=deepcopy(valid);missing['specific_tests'].pop(next(iter(missing['specific_tests'])))
    with pytest.raises(ValidationError):schema.model_validate(missing)
    incomplete=deepcopy(valid);incomplete['specific_tests']['0A'].pop('component_assessment')
    with pytest.raises(ValidationError):schema.model_validate(incomplete)
    wrong=deepcopy(valid);wrong['decision']['candidate_id']='A2'
    with pytest.raises(ValidationError):schema.model_validate(wrong)
    extra=deepcopy(valid);extra['specific_tests']['0L']={'survives':False,'reason':'Wrong container'}
    with pytest.raises(ValidationError):schema.model_validate(extra)
    check_review(as_review(output),options)


def test_focused_assessment_repairs_only_the_selected_option():
    from policy_mapping_v2.matching.matching_v28 import (
        assessment_repair_model,
        complete_assessments,
        MissingComponentAssessment,
    )

    options = DomainCriteria(load_profile("contextual_v2_8")["roadmap"]).options(
        candidate_text="Farm emissions measurement system", candidate_domain="Data")
    original = as_review(single_response({"candidate_id": "A1"}, options, False, revision=4))
    selected = original.decision.evaluated_options[0]
    unrelated = next(item["roadmap_action_number"] for item in options if item["roadmap_action_number"] != "0A")
    original.decision.evaluated_options = [selected.model_copy(update={"roadmap_action_number": unrelated})]
    with pytest.raises(MissingComponentAssessment, match="0A"):
        check_review(original, options)
    schema = assessment_repair_model("A1", ("0A",))
    assessment = selected.model_dump(exclude={"roadmap_action_number"})
    repaired = complete_assessments(original,
        schema.model_validate({"candidate_id": "A1", "assessments": {"0A": assessment}}), options)
    assert repaired.decision.roadmap_action_number == original.decision.roadmap_action_number
    assert repaired.specific_tests == original.specific_tests
    assert [detail.roadmap_action_number for detail in repaired.decision.evaluated_options] == ["0A", unrelated]
    assessment["outcome_match"] = False
    with pytest.raises(ValueError, match="contradicts"):
        complete_assessments(original,
            schema.model_validate({"candidate_id": "A1", "assessments": {"0A": assessment}}), options)


def test_wire_capacity_defers_requests_until_their_payload_fits():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from policy_mapping_v2.workflow.network import WireCapacity

    capacity = WireCapacity(10)
    ready = Event()

    def request():
        ready.set()
        with capacity.reserve(5):
            return capacity.active

    with ThreadPoolExecutor(max_workers=1) as pool:
        with capacity.reserve(8):
            waiting = pool.submit(request)
            assert ready.wait(2) and not waiting.done()
            with capacity.reserve(2):
                assert capacity.active == 10
        assert waiting.result(timeout=2) == 5
    assert capacity.active == 0


def load_offline_fixture():
    spec=importlib.util.spec_from_file_location('repair_offline_sdk',Path(__file__).with_name('test_policy_export_integration.py'))
    fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)
    return fixture


def test_partial_mapping_resume_reuses_successes_and_rejects_tampered_checkpoint(tmp_path,monkeypatch):
    fixture=load_offline_fixture()
    fixture.ACTION+=' The Ministry shall maintain quality controls for farm-level emissions measurement.'
    original=fixture.scripted_output;failed={'enabled':True};matching_calls=[]
    def scripted(request):
        name=request['text']['format']['name']
        if name.startswith(('SingleActionMatching_','SingleTargetMatching_')):
            candidate,options=request_candidates({'logical':request})[0]
            matching_calls.append(candidate['candidate_id'])
            if candidate['candidate_id']=='D001-A00002' and failed['enabled']:
                raise ConnectionError('Synthetic interrupted candidate; preceding reviews must survive')
            return single_response(candidate,options,name.startswith('SingleTargetMatching_'))
        output=original(request)
        if name=='ChunkActionExtractionOutput' and output.actions:
            second=output.actions[0].model_copy(deep=True)
            second.policy_action='Maintain quality controls for farm-level emissions measurement'
            second.atomic_measure='Farm-level measurement quality control'
            output.actions.append(second)
        return output
    monkeypatch.setattr(fixture,'scripted_output',scripted)
    from policy_mapping_v2.workflow.controller import create_run, execute_run, load_run
    paths=fixture.synthetic_sources(tmp_path/'source')[:1]
    settings={'profile':'contextual_v2_8','policy_page_workers':1,
              'agents':{f'agent{i}':{'attempts':1}for i in range(1,6)}}
    run=create_run(paths,'Synthetic Demonstration Country',settings=settings,output_root=tmp_path/'runs')
    recorder=fixture._recorder();factory=fixture.offline_factory(recorder)
    execute_run(run,{'openai':fixture.OFFLINE_KEY},stop_after='evidence',client_factory=factory)
    first=execute_run(run,{'openai':fixture.OFFLINE_KEY},stages=['mapping'],client_factory=factory)
    assert first['stages']['mapping']['status']=='partial'
    assert [item["candidate_id"] for item in first["stages"]["mapping"]["pending_reviews"]] == ["D001-A00002"]
    assert len(list((Path(run)/'checkpoints/matching').glob('*.md')))==2
    before=list(matching_calls);failed['enabled']=False
    resumed=execute_run(run,{'openai':fixture.OFFLINE_KEY},stages=['mapping'],client_factory=factory)
    assert resumed['stages']['mapping']['status']in {'completed','completed_with_warnings'}
    assert matching_calls[len(before):]==['D001-A00002']
    out=read_json(resumed['stages']['mapping']['output_path'])['documents'][0]['mapping']
    assert len(out['action_rows'])==2 and len(out['target_rows'])==1
    checkpoint=next((Path(run)/'checkpoints/matching').glob('*.md'))
    data = read_json(checkpoint)
    data['signature'] = 'tampered'
    atomic_record(checkpoint, data)
    before=len(matching_calls)
    result=execute_run(run,{'openai':fixture.OFFLINE_KEY},stages=['mapping'],client_factory=factory)
    assert result['stages']['mapping']['status']=='failed'
    assert len(matching_calls)==before


def test_closure_connection_failure_preserves_excel_and_reuses_saved_audit(tmp_path, monkeypatch):
    failure_pass = 1
    from openai import APIConnectionError
    from httpx import Request
    from openpyxl import load_workbook
    from policy_mapping_v2.workflow import transport
    from policy_mapping_v2.workflow.controller import create_run, execute_run
    from policy_mapping_v2.workflow.logbook import iter_journal
    from policy_mapping_v2.workflow.policy_cache import FrozenPolicyResponses

    fixture = load_offline_fixture()
    commitments = [(45, "2035", "Extend measurement coverage to 45 percent by 2035."),
                   (55, "2040", "Extend measurement coverage to 55 percent by 2040.")]
    extra = "".join("\n" + quote for _, _, quote in commitments)
    paths = fixture.synthetic_sources(tmp_path / "source", extra_policy_text=extra)[:1]
    original = fixture.scripted_output
    failing = False
    audit_count = 0

    def scripted(request):
        nonlocal audit_count
        name = request["text"]["format"]["name"]
        if name.startswith(("SingleActionMatching_", "SingleTargetMatching_")):
            candidate, options = request_candidates({"logical": request})[0]
            return single_response(candidate, options, name.startswith("SingleTargetMatching_"))
        if name == "MappingValidationOutput" and failing:
            payload = fixture._json_payload(request, "candidates", resolve_criteria=False)
            assert all(reference in payload["shared_roadmap_criteria"] for row in payload["candidates"]
                       for reference in row["roadmap_options"])
            if any(row["candidate_id"] == f"D001-T{failure_pass + 1:05d}" for row in payload["candidates"]):
                raise APIConnectionError(request=Request("POST", "https://example.invalid")) from BrokenPipeError(32, "Broken pipe")
        result = original(request)
        if name == "OmissionAuditOutput" and failing:
            value, deadline, quote = commitments[audit_count]
            audit_count += 1
            result.missed_targets = [ExtractedPolicyTargetDraft(
                domain="Data", target_description="Extend measurement coverage",
                target=f"Extend measurement coverage to {value} percent", target_numeric_value=value, units="percent",
                by_when=deadline, evidence_quote=quote, page_or_section="PDF p. 1",
                source_unit_ids=["D001-P00001"], atomic_measure=f"measurement coverage endpoint in {deadline}",
                year="2026", policy_document="Synthetic Emissions Measurement Plan", publisher="Synthetic Ministry",
            )]
        return result

    monkeypatch.setattr(fixture, "scripted_output", scripted)
    monkeypatch.setattr(transport, "retry_wait_seconds", lambda *_: 0)
    monkeypatch.setattr(transport, "uniform", lambda *_: 0)
    run = create_run(paths, "Synthetic Country", settings={"profile": "contextual_v2_8", "policy_page_workers": 1},
                     output_root=tmp_path / "runs")
    recorder = fixture._recorder()
    keys = {"openai": fixture.OFFLINE_KEY}
    factory = fixture.offline_factory(recorder)
    before = execute_run(run, keys, stop_after="mapping", client_factory=factory)
    failing = True
    stopped = execute_run(run, keys, stages=["closure", "export"], client_factory=factory)
    assert stopped["stages"]["closure"]["status"] == "partial"
    partial = read_json(stopped["stages"]["closure"]["output_path"])["documents"][0]
    assert partial["failed_pages"] == [1] and partial["closure_transport_failure"]
    assert partial["omission_closure_unproven"] and len(partial["mapping"]["extraction"]["targets"]) == failure_pass
    delivered = read_json(stopped["stages"]["export"]["output_path"])
    assert not delivered["complete_export"]
    book = load_workbook(delivered["artifacts"]["workbook"], read_only=True)
    try:
        assert [sheet.max_row for sheet in book] == [2, failure_pass + 1]
    finally:
        book.close()
    failures = [read_json(path) for path in (run / "calls").glob("*.md") if
                read_json(path)["status"] == "failed"]
    assert len(failures) == 2
    assert len({call["request_id"] for call in failures}) == 1  # no recursive batch splitting
    assert all(call["transport_diagnostics"]["category"] == "connection_error" for call in failures)
    assert next(call for call in failures if call["attempt"] == 2)["network_policy"]["isolated_retry_connection"]

    failing = False
    resumed = execute_run(run, keys, client_factory=factory)
    assert resumed["status"] == "completed"
    assert resumed["stages"]["mapping"]["output_sha256"] == before["stages"]["mapping"]["output_sha256"]
    output = read_json(resumed["stages"]["export"]["output_path"])
    assert output["complete_export"] and len(output["result"]["policy_targets"]) == failure_pass + 1
    audit_calls = [request for request in recorder["requests"]
                   if request["text"]["format"]["name"] == "OmissionAuditOutput"]
    assert len(audit_calls) == 1
    restored = [event for event in iter_journal(run / "logbook.jsonl") if event["family"] == "events"
                and event["payload"].get("event_type") == "OMISSION_PASS_RESTORED"]
    assert len(restored) == failure_pass - 1
    retained = [event["payload"] for event in iter_journal(run / "logbook.jsonl") if event["family"] == "events"
                and event["payload"].get("event_type") == "OMISSION_ADDITIONS_MAPPED"]
    assert retained
    preserved = json.loads(retained[-1]['payload_json'])
    if 'audit_payload_file' in preserved:
        from policy_mapping_v2.workflow.logbook import read_audit_payload
        preserved = read_audit_payload(run, preserved)
    assert 'D001-A00001' in preserved['preserved_candidate_ids']
    assert all(client.closed for client in recorder["clients"])

    receipt = next(path for path in (run / "calls").glob("*.md")
                   if read_json(path)["schema_name"] == "OmissionAuditOutput")
    call = read_json(receipt)
    call["parsed_response"]["audit_explanation"] = "Changed after the receipt was written"
    atomic_record(receipt, call)
    with pytest.raises(ValueError, match="differs from the logbook"):
        FrozenPolicyResponses(run)
