"""Coverage, source integrity and real offline execution of the v2.8 path."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
import pytest

from schemas import ActionMatchDecision, TargetMatchDecision, MatchOutcome, RoadmapOptionAssessment
from policy_mapping_workflow.profiles import load_profile, freeze_profile
from policy_mapping_workflow.matching_v28 import (
    DomainCriteria, SpecificTest, ActionReview, check_review, bind_profile_methods,
    DomainActionMatchingOutput, DomainTargetMatchingOutput, TargetReview,
)
from policy_mapping_workflow.progress_ui import stage_display_status, color
from policy_mapping_workflow.deliverables import publish_result_workbook, current_workbook
from policy_mapping_workflow.storage import read_json, digest


def option(number):
    return RoadmapOptionAssessment(roadmap_action_number=number,
        intervention_match=True,object_match=True,outcome_match=True,
        actor_or_beneficiary_match=True,scale_match=True,mechanism_match=True,
        mandatory_qualifiers_match=True,disqualifier_triggered=False,
        stronger_candidate_exists=False,assessment='Synthetic, independently assigned component assessment.')


def test_criteria_are_frozen_from_supplied_workbook_without_changing_legacy(tmp_path):
    from knowledge_loader import load_roadmap_actions
    old=deepcopy(load_roadmap_actions())
    profile=freeze_profile('contextual_v2_8',tmp_path/'profile')
    assert profile['matching_criteria_version']=='2.8'
    assert len(profile['roadmap'])==129
    book=tmp_path/'profile/sources/policy_mapping_workflow/v2.0/reference/Roadmap_Actions_with_Matching_Criteria_v2.8.xlsx'
    assert digest(book.read_bytes())=='4f39b009d65363d44b7908d8eb223fab9c8539d361906235c8026879906211c5'
    assert load_roadmap_actions()==old
    assert load_profile('audited_v2_7')['rules_version']=='2.7'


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


def test_profile_binding_is_instance_local():
    from orchestrator import FiveAgentPolicyMappingPipeline
    from roadmap_retriever import retrieve_roadmap_options
    original=FiveAgentPolicyMappingPipeline._map_document
    obj=object.__new__(FiveAgentPolicyMappingPipeline)
    rows=load_profile('contextual_v2_8')['roadmap']
    bind_profile_methods(obj,rows)
    assert FiveAgentPolicyMappingPipeline._map_document is original
    assert obj._map_document.__func__.__globals__['retrieve_roadmap_options'] is not retrieve_roadmap_options
    assert obj._map_document.__func__.__globals__['roadmap_by_number']()['4G']['matching_criteria_version']=='2.8'
    assert original.__globals__['retrieve_roadmap_options'] is retrieve_roadmap_options


def test_context_is_complete_and_source_isolated(tmp_path):
    from policy_mapping_workflow.transport import AgentFactory
    from policy_mapping_workflow.controller import normalize_settings
    from policy_mapping_workflow.logbook import DurableAuditLogger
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
    from policy_mapping_workflow.response_normalization import normalize_policy_response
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


def test_actual_progress_tile_for_nine_finished_pages_is_green(tmp_path):
    from streamlit.testing.v1 import AppTest
    from policy_mapping_workflow.storage import atomic_json
    atomic_json(tmp_path/'progress/index.json',{'stages':{'pdf':{'documents':{
        'D001':{'total':9,'complete':9,'failed':0}}}}})
    source=('from policy_mapping_workflow.progress_ui import render_progress\n'
        f'render_progress({str(tmp_path)!r},'+
        "{'stages':{'pdf':{'status':'partial'}},'documents':[]},"+
        "[{'id':'pdf','label':'1 · Extract PDF content · Docling + local LLM'}])")
    app=AppTest.from_string(source).run()
    assert not app.exception
    html=app.markdown[0].value
    assert '#bbf7d0' in html and '9/9 pages' in html and 'warnings retained' in html


@pytest.mark.parametrize('route',['specific','other'])
def test_v28_real_offline_pipeline_exports_with_full_domain_receipts(tmp_path,monkeypatch,route):
    import importlib.util
    spec=importlib.util.spec_from_file_location('v28_offline_fixture',Path(__file__).with_name('test_policy_export_integration.py'))
    fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)
    selected='0A' if route=='specific' else '0L'
    if route=='other':
        fixture.ACTION='Establish an agricultural market transaction database.'
        fixture.TARGET='Record 30 percent of agricultural market transactions by 2030.'
    original=fixture.scripted_output
    def scripted(request):
        name=request['text']['format']['name']
        if name not in {'DomainActionMatchingOutput','DomainTargetMatchingOutput'}:
            output=original(request)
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
        payload=fixture._matching_payload(request)
        reviews=[]
        text=request['input'][0]['content'][0]['text']
        shared=json.loads(text.split('\nShared complete Roadmap criteria:\n',1)[1])
        for item in payload:
            tests=[SpecificTest(roadmap_action_number=number,survives=number==selected,
                reason='Synthetic exact emissions measurement fixture; other objects do not match.')
                for number in item['roadmap_option_numbers'] if not shared[number].get('domain_other_action')]
            decision_type=ActionMatchDecision if name=='DomainActionMatchingOutput' else TargetMatchDecision
            decision=decision_type(candidate_id=item['candidate']['candidate_id'],outcome='High',
                roadmap_action_number=selected,evaluated_options=[option(selected)],
                explanation='Synthetic source and complete assigned criteria independently reviewed.')
            cls=ActionReview if name=='DomainActionMatchingOutput' else TargetReview
            fallback=SpecificTest(roadmap_action_number=selected,survives=True,
                reason='Explicit agricultural transaction data system and recording target; no specific Data Action fits.') if route=='other' else None
            reviews.append(cls(decision=decision,specific_tests=tests,other_test=fallback))
        cls=DomainActionMatchingOutput if name=='DomainActionMatchingOutput' else DomainTargetMatchingOutput
        return cls(reviews=reviews)
    monkeypatch.setattr(fixture,'scripted_output',scripted)
    paths=fixture.synthetic_sources(tmp_path/'source')
    from policy_mapping_workflow.controller import create_run,execute_run
    recorder=fixture._recorder()
    run=create_run(paths,'Synthetic Demonstration Country',settings={'profile':'contextual_v2_8'},output_root=tmp_path/'runs')
    execute_run(run,{'openai':fixture.OFFLINE_KEY},client_factory=fixture.offline_factory(recorder))
    fixture._assert_delivery(run)
    receipt=read_json(Path(run)/'result-workbook.json')
    assert Path(receipt['outputs_copy']).is_file()
    from policy_mapping_workflow.logbook import read_journal
    reviews=[r['payload'] for r in read_journal(Path(run)/'logbook.jsonl')
             if r['family']=='events' and r['payload'].get('event_type')=='DOMAIN_SPECIFIC_OTHER_REVIEW']
    assert len(reviews)==2
