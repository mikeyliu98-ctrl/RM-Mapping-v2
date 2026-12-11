"""Coverage, source integrity and real offline execution of the v2.8 path."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
import pytest
from pydantic import ValidationError

from policy_mapping_v2.core.schemas import (
    ActionMatchDecision,
    TargetMatchDecision,
    MatchOutcome,
    RoadmapOptionAssessment,
)
from policy_mapping_v2.rules.profiles import load_profile, freeze_profile
from policy_mapping_v2.matching.matching_v28 import (
    DomainCriteria,
    SpecificTest,
    ActionReview,
    check_review,
    bind_profile_methods,
    DomainActionMatchingOutput,
    DomainTargetMatchingOutput,
    TargetReview,
    as_review,
    single_review_model,
)
from policy_mapping_v2.app.progress_ui import stage_display_status, color
from policy_mapping_v2.export.deliverables import publish_result_workbook, current_workbook
from policy_mapping_v2.workflow.storage import read_json, digest


def option(number):
    return RoadmapOptionAssessment(roadmap_action_number=number,
        intervention_match=True,object_match=True,outcome_match=True,
        actor_or_beneficiary_match=True,scale_match=True,mechanism_match=True,
        mandatory_qualifiers_match=True,disqualifier_triggered=False,
        stronger_candidate_exists=False,assessment='Synthetic, independently assigned component assessment.')


def test_criteria_are_frozen_from_supplied_workbook_without_changing_legacy(tmp_path):
    from policy_mapping_v2.core.knowledge_loader import load_roadmap_actions
    old=deepcopy(load_roadmap_actions())
    profile=freeze_profile('contextual_v2_8',tmp_path/'profile')
    assert profile['matching_criteria_version']=='2.8'
    assert len(profile['roadmap'])==129
    assert digest(profile['roadmap']) == 'd1af460c098d2f46d86929ff832a70ca7e63a1b757015b13d4be25daf9e5f197'
    assert read_json(tmp_path / 'profile/roadmap_actions.md') == profile['roadmap']
    assert (tmp_path / 'profile/sources/rules/roadmap/roadmap_v2_8.md').is_file()
    book=tmp_path/'profile/sources/rules/roadmap/Roadmap_Actions_with_Matching_Criteria_v2.8.xlsx'
    assert digest(book.read_bytes())=='4f39b009d65363d44b7908d8eb223fab9c8539d361906235c8026879906211c5'
    assert load_roadmap_actions()==old
    assert load_profile('audited_v2_7')['rules_version']=='2.7'


@pytest.mark.parametrize("number,domain,pathway,limit", [
    ("3K", "Crops", "demonstration for biofortified staple crops", "need not report a measured adoption KPI"),
    ("3F", "Crops", "combined GAP and IPM indicator", "pesticide-reduction objective or KPI is optional"),
    ("3N", "Crops", "horticultural nurseries", "once applicable specifics are ruled out"),
    ("3D", "Crops", "integrated soil fertility management", "no nutrient management practice"),
    ("1B", "Livestock", "linked to improved feed efficiency", "number of processors alone"),
    ("1J", "Livestock", "adopted egg production target", "make no claim about emissions"),
    ("2J", "Fisheries and Aquaculture", "Simple counts of ponds, lakes, rivers, or reservoirs", "material difference"),
])
def test_reviewed_nutrition_paths_are_frozen_for_matching_and_validation(tmp_path, number, domain, pathway, limit):
    from policy_mapping_v2.workflow.controller import normalize_settings

    profile = freeze_profile(normalize_settings()["profile"], tmp_path / "profile")
    assert profile["matching_calibration"] == "other-review-2"
    rows = DomainCriteria(profile["roadmap"]).options(candidate_text=pathway, candidate_domain=domain)
    rule = next(row for row in rows if row["roadmap_action_number"] == number)
    assert pathway in rule["minimum_match_rule"] and limit in rule["minimum_match_rule"]
    assert rule["domain_other_action"] is (number in {"3N", "1J", "2J"})
    for stage in ("action_matching", "target_matching", "mapping_validation"):
        assert pathway in (tmp_path / "profile" / f"{stage}.txt").read_text()
    original = next(row for row in load_profile("contextual_v2_8")["roadmap"]
                    if row["roadmap_action_number"] == number)
    assert "workflow_calibration" not in original
    if number == "3F":
        assert "reduction in chemical-pesticide reliance" in original["mandatory_qualifiers"]
        assert "adopted beneficiary reach" in rule["mandatory_qualifiers"][1]
        assert "crop IPM reach" in rule["required_object"][0]
    if number == "3D":
        assert "or integrated soil fertility" in rule["required_object"][0]
    if number == "1J":
        assert any("concentrate-feed expansion without" in item for item in rule["disqualifiers"])
    if number == "2J":
        assert any("generic waterbody utilization" in item for item in rule["disqualifiers"])
        previous = load_profile("contextual_v2_8_reviewed")
        assert previous["matching_calibration"] == "other-review-1"
        assert pathway not in previous["instructions"]["mapping_validation"]


def test_domain_inventory_retains_all_specifics_other_and_biofortification_cross_link():
    profile=load_profile('contextual_v2_8'); plan=DomainCriteria(profile['roadmap'])
    options=plan.options(candidate_text='Develop and promote bio-fortified crop varieties',candidate_domain='Crops')
    numbers={r['roadmap_action_number'] for r in options}
    assert {f'3{letter}' for letter in 'ABCDEFGHIJKLMN'} <= numbers
    assert '4J' in numbers
    assert len(numbers)==len(options)
    assert options[-1]['roadmap_action_number']=='3N'


def test_specific_then_other_contract_cannot_silently_drop_a_candidate():
    options=[{'roadmap_action_number':'3A','domain_other_action':False},
             {'roadmap_action_number':'3N','domain_other_action':True}]
    review=ActionReview(decision=ActionMatchDecision(candidate_id='A1',outcome='Low',
        roadmap_action_number='3N',evaluated_options=[option('3N')],explanation='Substantive crop production support.'),
        specific_tests=[SpecificTest(roadmap_action_number='3A',survives=False,reason='No genetics pathway.')],
        other_test=SpecificTest(roadmap_action_number='3N',survives=True,reason='Explicit residual crop intervention and production outcome.'))
    check_review(review,options)
    missing=review.model_copy(deep=True);missing.specific_tests=[]
    with pytest.raises(ValueError,match='omitted'):check_review(missing,options)
    missing=review.model_copy(deep=True);missing.other_test=None
    with pytest.raises(ValueError,match='Other test'):check_review(missing,options)
    wrong=review.model_copy(deep=True);wrong.specific_tests[0].survives=True
    with pytest.raises(ValueError,match='supersede'):check_review(wrong,options)


def test_other_has_one_assessment_and_older_paraphrases_can_resume():
    options = [{"roadmap_action_number": "3A"}, {"roadmap_action_number": "3N", "domain_other_action": True}]
    current = single_review_model("D001-T00027", options, target=True)
    prior = single_review_model("D001-T00027", options, target=True, revision=3)
    other = option("3N").model_dump(mode="json")
    raw = {
        "decision": {
            "candidate_id": "D001-T00027",
            "outcome": "Low",
            "roadmap_action_number": "3N",
            "evaluated_options": [option("3A").model_dump(mode="json")],
            "explanation": "Strengthens biotechnology centers for nutrient-dense crops.",
        },
        "specific_tests": {"3A": {"survives": False, "reason": "No breeding pathway is stated."}},
        "other_test": {"roadmap_action_number": "3N", "survives": True,
                       "reason": "Source supports crop capacity.", "component_assessment": other},
    }
    review = as_review(current.model_validate(raw), target=True)
    check_review(review, options)
    duplicate = {**other, "assessment": "The same contribution expressed in different words."}
    raw["decision"]["evaluated_options"].append(duplicate)
    with pytest.raises(ValidationError):
        current.model_validate(raw)
    recovered = as_review(prior.model_validate(raw), target=True)
    check_review(recovered, options)
    assert recovered.model_dump(mode="json") == review.model_dump(mode="json")
    duplicate["outcome_match"] = False
    with pytest.raises(ValueError, match="component judgments disagree"):
        as_review(prior.model_validate(raw), target=True)


def test_profile_binding_is_instance_local():
    from policy_mapping_v2.core.orchestrator import FiveAgentPolicyMappingPipeline
    from policy_mapping_v2.core.roadmap_retriever import retrieve_roadmap_options
    original=FiveAgentPolicyMappingPipeline._map_document
    obj=object.__new__(FiveAgentPolicyMappingPipeline)
    rows=load_profile('contextual_v2_8')['roadmap']
    bind_profile_methods(obj,rows)
    assert FiveAgentPolicyMappingPipeline._map_document is original
    assert obj._map_document.__func__.__globals__['retrieve_roadmap_options'] is not retrieve_roadmap_options
    assert obj._map_document.__func__.__globals__['roadmap_by_number']()['4G']['matching_criteria_version']=='2.8'
    assert original.__globals__['retrieve_roadmap_options'] is retrieve_roadmap_options


def test_context_is_complete_and_source_isolated(tmp_path):
    from policy_mapping_v2.workflow.transport import AgentFactory
    from policy_mapping_v2.workflow.controller import normalize_settings
    from policy_mapping_v2.workflow.logbook import DurableAuditLogger
    docs=[{'source_id':source,'units':[{'unit_id':source+'-P00001','page_number':1,
        'text':text,'metadata':{},'image_path':None}]} for source,text in [
        ('D001','Training centres: capacity KPI and adoption KPI in one governing activity.'),
        ('D002','Unrelated source evidence must not leak.')]]
    f=AgentFactory(settings=normalize_settings({'table_reader':{'enabled':False}}),
        profile=load_profile('contextual_v2_8'),run_dir=tmp_path,logger=SimpleNamespace(),
        api_keys={},documents=docs)
    prepared=f._prepare_input([],{'source_id':'D001','page_ids':['D001-P00001']})
    data=json.dumps(prepared)
    assert 'capacity KPI and adoption KPI' in data and 'Unrelated source evidence' not in data
    with pytest.raises(ValueError,match='another source'):
        f._prepare_input([],{'source_id':'D001','page_ids':['D002-P00001']})


def test_explicit_baseline_scale_is_preserved_without_guessing_ambiguous_values():
    from policy_mapping_v2.workflow.response_normalization import normalize_policy_response
    model=SimpleNamespace(__name__='ChunkTargetExtractionOutput')
    raw={'targets':[{'target_description':'Increase adoption','baseline_value':17.5,
        'evidence_quote':'adoption baseline | 17.5 million | 21% increment'}]}
    normalized,changes=normalize_policy_response(raw,model,scale_baselines=True)
    assert normalized['targets'][0]['baseline_value']==17500000
    assert raw['targets'][0]['baseline_value']==17.5
    assert changes[-1]['reason_code']=='EXPLICIT_BASELINE_MULTIPLIER_NORMALIZED'
    raw['targets'][0]['evidence_quote']='17.5 million beneficiaries; 2 million other actors'
    normalized,changes=normalize_policy_response(raw,model,scale_baselines=True)
    assert normalized['targets'][0]['baseline_value']==17.5


def test_contextual_table_review_keeps_images_authoritative(tmp_path):
    import importlib.util
    spec=importlib.util.spec_from_file_location('v28_table_fixture',Path(__file__).with_name('test_table_repairs_context.py'))
    fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)
    factory,runtime,candidate,logger=fixture.factory_and_runtime(tmp_path)
    factory.profile['matching_criteria_version']='2.8'
    runtime.unit_lookup['D001-P00005'].text='UNVERIFIED_FLATTENED_PAYLOAD'
    factory.register_runtime(runtime)
    request=factory._prepare_input([],{'source_id':'D001','page_ids':['D001-P00005']})
    text=json.dumps(request)
    assert 'UNVERIFIED_FLATTENED_PAYLOAD' not in text
    assert 'Baseline (2023)' in text and 'Target (2030)' in text
    assert sum(p.get('type')=='input_image' for m in request for p in m['content'])==2


def test_finished_extraction_is_green_while_failures_remain_red():
    docs=[{'total':9,'complete':9,'failed':0}]
    assert color(stage_display_status('pdf','partial',docs))=='#bbf7d0'
    assert stage_display_status('mapping','partial',docs)=='partial'
    assert stage_display_status('pdf','running',docs)=='running'
    assert stage_display_status('pdf','partial',[{'total':9,'complete':8,'failed':1}])=='partial'
    assert stage_display_status('pdf','failed',docs)=='failed'


def test_result_copies_are_at_both_first_layers_and_detect_tampering(tmp_path):
    run=tmp_path/'outputs/run'; artifact=run/'stages/export/attempt-0001/artifacts/result.xlsx'
    artifact.parent.mkdir(parents=True);artifact.write_bytes(b'synthetic workbook bytes')
    output={'artifacts':{'workbook':str(artifact)},'complete_export':False}
    receipt=publish_result_workbook(run,output)
    assert Path(receipt['run_copy']).parent==run
    assert Path(receipt['outputs_copy']).parent==run.parent
    assert Path(receipt['outputs_copy']).read_bytes()==artifact.read_bytes()
    assert current_workbook(run,artifact)==run/'result.xlsx'
    (run/'result.xlsx').write_bytes(b'unrelated edited file')
    assert current_workbook(run,artifact)==artifact
    with pytest.raises(FileExistsError):publish_result_workbook(run,output)


@pytest.mark.parametrize(('stage', 'status', 'detail', 'background'), [
    ('pdf', 'partial', 'warnings retained', '#bbf7d0'),
    ('closure', 'partial', 'closure unproven', '#fed7aa'),
    ('closure', 'failed', 'failed', '#fecaca'),
])
def test_progress_tile_distinguishes_page_coverage_from_stage_status(tmp_path, stage, status, detail, background):
    from streamlit.testing.v1 import AppTest
    from policy_mapping_v2.workflow.storage import atomic_json
    atomic_json(tmp_path/'progress/index.json',{'stages':{stage:{'documents':{
        'D001':{'total':9,'complete':9,'failed':0}}}}})
    run = {'stages': {stage: {'status': status}}, 'documents': []}
    stages = [{'id': stage, 'label': stage}]
    source=('from policy_mapping_v2.app.progress_ui import render_progress\n'
        f'render_progress({str(tmp_path)!r}, {run!r}, {stages!r})')
    app=AppTest.from_string(source).run()
    assert not app.exception
    html=app.markdown[0].value
    assert f'background:{background}' in html and f'9/9 pages · {detail}' in html


@pytest.mark.parametrize('route',['specific','other','unresolved','proposal'])
def test_v28_real_offline_pipeline_exports_with_full_domain_receipts(tmp_path,monkeypatch,route):
    import importlib.util
    spec=importlib.util.spec_from_file_location('v28_offline_fixture',Path(__file__).with_name('test_policy_export_integration.py'))
    fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)
    selected='0L' if route=='other' else '0A'
    recovering = False
    if route=='other':
        fixture.ACTION='Establish an agricultural market transaction database.'
        fixture.TARGET='Record 30 percent of agricultural market transactions by 2030.'
    original=fixture.scripted_output
    def scripted(request):
        name=request['text']['format']['name']
        if route == 'proposal':
            assert 'proposal-status-1' in request['instructions']
            if name == 'MappingValidationOutput':
                assert any('Draft policy document' in part.get('text', '')
                           for message in request['input'] for part in message['content'])
        if not name.startswith(('SingleActionMatching_','SingleTargetMatching_')):
            output=original(request)
            if route=='specific' and name=='ChunkActionExtractionOutput':
                for action in output.actions:
                    action.page_or_section='PDF p. 8'
                    action.year='2024–2030'
            if route=='specific' and name=='ChunkTargetExtractionOutput':
                for target in output.targets:
                    target.page_or_section='PDF p. 8'
                    target.year='2024–2030'
            if route=='other' and name=='ChunkActionExtractionOutput':
                for action in output.actions:
                    action.policy_action='Establish an agricultural market transaction database'
                    action.atomic_measure='Agricultural market transaction database'
            if route=='other' and name=='ChunkTargetExtractionOutput':
                for target in output.targets:
                    target.target_description='Record agricultural market transactions'
                    target.target='Record 30 percent of agricultural market transactions'
                    target.atomic_measure='Market transaction recording coverage'
            if route=='other' and name=='MappingValidationOutput':
                for decision in output.decisions:decision.roadmap_action_number=selected
            return output
        from policy_mapping_v2.matching.matching_checkpoints import request_candidates
        from policy_mapping_v2.matching.matching_v28 import single_review_model
        candidate,options=request_candidates({'logical':request})[0]
        if route=='specific':
            assert candidate['page_or_section']=='PDF p. 1; printed p. 8'
            assert candidate['year']=='2024'
            assert any("Verified document publication" in part.get("text", "")
                       for message in request["input"] for part in message["content"])
        target=name.startswith('SingleTargetMatching_')
        model=single_review_model(candidate['candidate_id'],options,target,revision=6)
        unresolved = route == 'unresolved' and not target and not recovering
        tests={o['roadmap_action_number']:{'survives':o['roadmap_action_number']==selected and not unresolved,
            'reason':'Synthetic exact criterion evaluation.'} for o in options if not o.get('domain_other_action')}
        decision_type=TargetMatchDecision if target else ActionMatchDecision
        decision=decision_type(candidate_id=candidate['candidate_id'],outcome='EXCLUDE' if unresolved else 'High',
            roadmap_action_number=None if unresolved else selected,
            evaluated_options=[option('0A' if route == 'other' else selected)],
            explanation='Synthetic source and complete assigned criteria independently reviewed.')
        fallback={o['roadmap_action_number']:{'survives':o['roadmap_action_number']==selected,
            'reason':'Explicit residual agricultural data programme.' if o['roadmap_action_number']==selected else 'This is not the stated policy mechanism.',
            'component_assessment':option(o['roadmap_action_number']).model_copy(update={
                'object_match':o['roadmap_action_number']==selected,
                'outcome_match':o['roadmap_action_number']==selected}).model_dump(mode='json',exclude={'roadmap_action_number'})}
            for o in options if o.get('domain_other_action')} if route=='other' else None
        if route != 'other' and not unresolved:
            tests[selected]['component_assessment'] = option(selected).model_dump(mode='json',exclude={'roadmap_action_number'})
        return model.model_validate({'decision':decision.model_dump(mode='json',exclude={'evaluated_options'}),
            'specific_tests':tests,'other_tests':fallback})
    monkeypatch.setattr(fixture,'scripted_output',scripted)
    paths=fixture.synthetic_sources(tmp_path/'source',printed_footer=route=='specific',strategy_cover=route=='specific',
        draft_cover=route=='proposal')
    from policy_mapping_v2.workflow.controller import create_run, execute_run
    from policy_mapping_v2.rules.profiles import LATEST_PROFILE
    recorder=fixture._recorder()
    run=create_run(paths,'Synthetic Demonstration Country',
        settings={'profile':LATEST_PROFILE if route in {'specific','proposal'} else 'contextual_v2_8',
                  'lean_artifacts': False},
        output_root=tmp_path/'runs')
    state = execute_run(run,{'openai':fixture.OFFLINE_KEY},client_factory=fixture.offline_factory(recorder))
    if route == 'unresolved':
        assert state['stages']['mapping']['status'] == state['stages']['closure']['status'] == 'partial'
        result = read_json(Path(state['stages']['export']['output_path']))
        assert result['complete_export'] is False
        assert len(result['result']['policy_targets']) == 1
        assert result['result']['policy_actions'] == []
        assert 'Incomplete Roadmap reviews' in state['stages']['mapping']['last_error']
    else:
        fixture._assert_delivery(run)
        assert state["stages"]["closure"]["status"] == "completed"
        delivery = read_json(state["stages"]["export"]["output_path"])
        assert delivery["result"]["audit_report"]["omission_audits"]
        if route == 'proposal':
            from openpyxl import load_workbook
            from policy_mapping_v2.rules.proposal_status import PROPOSAL_NOTICE
            workbook = load_workbook(delivery['artifacts']['workbook'], read_only=True)
            try:
                for sheet in workbook:
                    headers, row = list(sheet.values)
                    assert row[headers.index('explanation')].startswith(PROPOSAL_NOTICE)
            finally:
                workbook.close()
        if route=='specific':
            from openpyxl import load_workbook
            with open(delivery["artifacts"]["workbook"], "rb") as source:
                workbook = load_workbook(source, read_only=True)
                try:
                    for sheet in workbook:
                        rows = sheet.iter_rows(values_only=True)
                        next(rows)
                        row = next(rows)
                        assert 'PDF p. 1; printed p. 8' in row and '2024' in row
                finally:
                    workbook.close()
    receipt=read_json(Path(run)/'result-workbook.md')
    assert Path(receipt['outputs_copy']).is_file()
    from policy_mapping_v2.workflow.logbook import read_journal
    reviews=[r['payload'] for r in read_journal(Path(run)/'logbook.jsonl')
             if r['family']=='events' and r['payload'].get('event_type')=='DOMAIN_SPECIFIC_OTHER_REVIEW']
    assert len(reviews)==(1 if route == 'unresolved' else 2)
    if route == 'unresolved':
        from policy_mapping_v2.workflow.controller import create_policy_recovery_run, load_run
        recovering = True
        continuation = create_policy_recovery_run(run, output_root=tmp_path / 'continued',
                                                  reuse_completed_analysis=None)
        assert load_run(continuation)['stages']['evidence']['status'] == 'completed'
        continued = execute_run(continuation, {'openai':fixture.OFFLINE_KEY},
                                client_factory=fixture.offline_factory(fixture._recorder()))
        assert continued['status'] == 'completed'
        delivered = read_json(continued['stages']['export']['output_path'])
        assert delivered['complete_export']
        assert len(delivered['result']['policy_actions']) == len(delivered['result']['policy_targets']) == 1
        calls = [read_json(p) for p in (continuation / 'calls').glob('*.md')]
        assert sum(call['stage'] == 'agent_3_action_matching' for call in calls) == 1
        assert not any(call['stage'] == 'agent_4_target_matching' for call in calls)
