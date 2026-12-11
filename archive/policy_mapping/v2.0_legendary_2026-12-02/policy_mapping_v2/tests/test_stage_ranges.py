from copy import deepcopy
import importlib.util
from pathlib import Path

import pytest

from policy_mapping_v2.workflow import controller
from policy_mapping_v2.workflow.stage_ranges import plan_range, prepare
from policy_mapping_v2.workflow.storage import read_json, saved_records, file_digest
from policy_mapping_v2.rules.profiles import LATEST_PROFILE
from policy_mapping_v2.matching.matching_checkpoints import request_candidates


def fixture(name):
    spec=importlib.util.spec_from_file_location(name,Path(__file__).with_name(name+'.py'))
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def runner(tmp_path,monkeypatch,stop='export'):
    f=fixture('test_policy_export_integration');matching=fixture('test_live_failure_repairs')
    original=f.scripted_output
    def reply(request):
        name=request['text']['format']['name']
        if name.startswith(('SingleActionMatching_','SingleTargetMatching_')):
            c,options=request_candidates({'logical':request})[0]
            return matching.single_response(c,options,name.startswith('SingleTargetMatching_'))
        return original(request)
    monkeypatch.setattr(f,'scripted_output',reply)
    parent=controller.create_run(f.synthetic_sources(tmp_path/'sources')[:1],'Synthetic country',
        settings={'profile':LATEST_PROFILE},output_root=tmp_path/'runs')
    keys={'openai':f.OFFLINE_KEY}
    controller.execute_run(parent,keys,stop_after=stop,client_factory=f.offline_factory(f._recorder()))
    return parent,f,keys


@pytest.mark.parametrize('start,stop', [('mapping','mapping'),('mapping','export'),('closure','export'),('export','export'),('targets','targets'),('import','import')])
def test_selected_window_reuses_prefix_and_only_runs_selected_stages(tmp_path,monkeypatch,start,stop):
    parent,f,keys=runner(tmp_path,monkeypatch)
    before=file_digest(parent/'manifest.md')
    config=read_json(parent/'configuration.md');settings=deepcopy(config['settings'])
    settings['agents']['agent3']['reasoning_effort']='medium'
    child=prepare(parent,start,stop,settings=settings,output_root=tmp_path/'tests')
    manifest=read_json(child/'manifest.md');plan=manifest['stage_test']
    assert manifest['settings']['agents']['agent3']['reasoning_effort']=='medium'
    assert not saved_records(child/'calls')
    assert not (child/'checkpoints/matching').exists()
    controller._verify_frozen(child,manifest)
    assert all(manifest['stages'][s]['status'] in controller.SUCCESS for s in plan['reused_stages'])
    recorder=f._recorder()
    result=controller.execute_run(child,keys,client_factory=f.offline_factory(recorder))
    assert result['status'] in {'paused','completed','completed_with_warnings'},result.get('last_error')
    assert all(result['stages'][s]['status'] in controller.SUCCESS for s in plan['selected_stages'])
    ids=[s['id'] for s in controller.STAGES]
    assert all(result['stages'][s]['status']=='pending' for s in ids[ids.index(stop)+1:])
    assert file_digest(parent/'manifest.md')==before
    calls=[read_json(p) for p in saved_records(child/'calls')]
    if start in {'mapping','closure','export'}:
        assert not any(c['agent'] in {'action_extraction','target_extraction'} for c in calls)
    if start in {'export','import'}:assert not calls
    if start=='mapping':
        assert any(c['agent']=='action_matching' for c in calls),'Selected matching must perform independent calls'
        assert all(c['parameters']['reasoning_effort']=='medium' for c in calls if c['agent']=='action_matching')
    for c in calls:
        assert c['call_id'] not in {p.stem for p in saved_records(parent/'calls')}


def test_preflight_refuses_missing_required_branch_before_creating_test(tmp_path,monkeypatch):
    parent,f,keys=runner(tmp_path,monkeypatch,stop='actions')
    with pytest.raises(ValueError,match='prerequisites'):
        prepare(parent,'evidence','mapping',output_root=tmp_path/'tests')
    assert not (tmp_path/'tests').exists()


def test_unrelated_action_branch_not_required_for_target_only_window():
    states={s['id']:{'status':'pending'} for s in controller.STAGES}
    for s in ['pdf','import']:states[s]['status']='completed'
    plan=plan_range({'stages':states},'targets','targets')
    assert plan['reused_stages']==['pdf','import']
    with pytest.raises(ValueError):plan_range({'stages':states},'mapping','actions')


def test_tampered_upstream_checkpoint_is_rejected_before_new_run(tmp_path,monkeypatch):
    parent,f,keys=runner(tmp_path,monkeypatch,stop='evidence')
    manifest=read_json(parent/'manifest.md')
    Path(manifest['stages']['evidence']['output_path']).write_text('changed')
    with pytest.raises(ValueError,match='modified|unavailable'):
        prepare(parent,'mapping','mapping',output_root=tmp_path/'tests')
    assert not (tmp_path/'tests').exists()


def test_ui_prepares_selected_range_and_reasoning_without_starting_paid_work(tmp_path,monkeypatch):
    from streamlit.testing.v1 import AppTest
    from policy_mapping_v2.app import console as app
    from policy_mapping_v2.workflow import stage_ranges
    run={'settings':controller.normalize_settings(),'stages':{
        s['id']:{'status':'completed'} for s in controller.STAGES}}
    child=tmp_path/'test-copy';calls=[]
    monkeypatch.setattr(app,'catalog',lambda provider:{'models':[
        {'model_id':model, 'reasoning_efforts':['low','medium','high']}
        for model in ('gpt-6-luna', 'gpt-6-sol')]})
    monkeypatch.setattr(stage_ranges,'prepare',lambda *a,**k:calls.append((a,k)) or child)
    monkeypatch.setattr(controller,'start_run',lambda *a,**k:pytest.fail('Preparation cannot start paid work'))
    script=('from pathlib import Path\nfrom policy_mapping_v2.app.console import stage_range_controls\n'
        f'stage_range_controls(Path({str(tmp_path)!r}),{run!r},False)')
    ui=AppTest.from_string(script).run(timeout=30)
    assert not ui.exception
    next(w for w in ui.selectbox if w.label=='Stop after stage').set_value('closure').run(timeout=30)
    next(w for w in ui.checkbox if w.label=='Select models and reasoning by agent').check().run(timeout=30)
    role_widgets = [w for w in ui.selectbox if w.label in {'Provider', 'Model', 'Reasoning'}]
    assert [w.label for w in role_widgets] == ['Provider', 'Model', 'Reasoning'] * 3
    assert not any('agent1_' in w.key or 'agent2_' in w.key or 'table_reader_' in w.key for w in role_widgets)
    next(w for w in ui.selectbox if w.key.endswith('_agent5_openai_model')).set_value('gpt-6-sol').run(timeout=30)
    next(w for w in ui.selectbox if w.key.endswith('_agent5_openai_gpt-6-sol_effort')).set_value('medium').run(timeout=30)
    next(w for w in ui.button if w.label=='Prepare stage-range test').click().run(timeout=30)
    assert not ui.exception
    assert len(calls)==1
    args,kwargs=calls[0]
    assert args[1:]==('mapping','closure')
    overrides = kwargs['settings']['stage_models']
    for stage in ('mapping', 'closure'):
        assert overrides[stage]['agent5']['model']=='gpt-6-sol'
        assert overrides[stage]['agent5']['reasoning_effort']=='medium'
    assert run['settings']['agents']['agent5']['reasoning_effort']=='high'


def test_same_agent_uses_different_settings_in_matching_and_omission(tmp_path, monkeypatch):
    parent, fixture, keys = runner(tmp_path, monkeypatch)
    settings = deepcopy(read_json(parent/'configuration.md')['settings'])
    settings['stage_models'] = {
        'mapping': {'agent5': {'model': 'gpt-6-sol', 'reasoning_effort': 'medium'}},
        'closure': {'agent5': {'model': 'gpt-6-luna', 'reasoning_effort': 'low'}},
    }
    child = prepare(parent, 'mapping', 'closure', settings=settings, output_root=tmp_path/'tests')
    assert 'gpt-6-sol' in read_json(child/'configuration.md')['pricing']['models']
    result = controller.execute_run(child, keys, client_factory=fixture.offline_factory(fixture._recorder()))
    assert all(result['stages'][stage]['status'] in controller.SUCCESS for stage in settings['stage_models'])
    calls = [read_json(path) for path in saved_records(child/'calls')]
    matching = [call for call in calls if call['workflow_stage'] == 'mapping' and call['agent'] == 'mapping_validation']
    omission = [call for call in calls if call['workflow_stage'] == 'closure' and call['agent'] == 'omission_audit']
    assert matching and {(call['model'], call['parameters']['reasoning_effort']) for call in matching} == {('gpt-6-sol', 'medium')}
    assert omission and {(call['model'], call['parameters']['reasoning_effort']) for call in omission} == {('gpt-6-luna', 'low')}


def test_stage_credentials_follow_overrides_only_for_selected_work():
    from policy_mapping_v2.app.console import keys_needed
    claude = {'provider': 'claude', 'model': 'claude-haiku-5-5', 'reasoning_effort': 'high'}
    settings = controller.normalize_settings({'stage_models': {
        'evidence': {'agent5': claude}, 'closure': {'agent1': claude, 'table_reader': claude}}})
    run = {'settings': settings}
    assert keys_needed(run, ['evidence']) == {'claude'}
    assert keys_needed(run, ['mapping']) == {'openai'}
    assert keys_needed(run, ['closure']) == {'openai'}
    assert keys_needed(run, ['evidence', 'mapping']) == {'openai', 'claude'}


def test_window_starting_at_pdf_prepares_original_upload_without_paid_calls(tmp_path,monkeypatch):
    parent,f,keys=runner(tmp_path,monkeypatch,stop='actions')
    child=prepare(parent,'pdf','pdf',output_root=tmp_path/'tests')
    m=read_json(child/'manifest.md')
    assert m['input_kind']=='uploaded_pdfs'
    assert m['stage_test']['reused_stages']==[]
    assert all(s['status']=='pending' for s in m['stages'].values())
    assert not saved_records(child/'calls')


def test_repetitions_keep_the_same_prefix_and_do_not_restart_extraction(tmp_path,monkeypatch):
    from policy_mapping_v2.workflow import repeated_tests
    parent,f,keys=runner(tmp_path,monkeypatch)
    settings = deepcopy(read_json(parent/'configuration.md')['settings'])
    settings['stage_models'] = {'mapping': {'agent3': {'model': 'gpt-6-sol', 'reasoning_effort': 'medium'}}}
    template=prepare(parent,'mapping','mapping',settings=settings,output_root=tmp_path/'tests')
    experiment=repeated_tests.prepare(template,2,output_root=tmp_path/'tests',parallel=True)
    recorder=f._recorder()
    result=repeated_tests.run(experiment,keys,client_factory=f.offline_factory(recorder))
    assert len(result['runs'])==2
    for record in result['runs']:
        assert record['status']=='paused',record.get('error')
        child=Path(record['directory'])
        m=read_json(child/'manifest.md')
        assert m['stages']['mapping']['status'] in controller.SUCCESS
        assert m['stages']['closure']['status']=='pending'
        calls=[read_json(p) for p in saved_records(child/'calls')]
        assert calls and all(c['agent'] in {'action_matching','target_matching','mapping_validation'} for c in calls)
        matchers = [call for call in calls if call['agent'] == 'action_matching']
        assert matchers and {(call['model'],call['parameters']['reasoning_effort']) for call in matchers} == {('gpt-6-sol','medium')}
    assert result['runs'][0]['experiment_identity']==result['runs'][1]['experiment_identity']


def _stage_test_page(tmp_path, monkeypatch, *, start=None):
    from streamlit.testing.v1 import AppTest
    from policy_mapping_v2.workflow import repeated_tests, stage_ranges
    monkeypatch.setattr(controller,'list_runs',lambda:pytest.fail('The stage-test panel reads only this workflow'))
    calls={'range':[],'series':[],'started':[]}
    template=tmp_path/'template'
    monkeypatch.setattr(stage_ranges,'prepare',lambda *a,**k:calls['range'].append((a,k)) or template)
    monkeypatch.setattr(repeated_tests,'prepare',lambda *a,**k:calls['series'].append((a,k)) or tmp_path/'series')
    monkeypatch.setattr(repeated_tests,'start',lambda *a,**k:calls['started'].append((a,k)))
    monkeypatch.setattr(controller,'start_run',lambda *a,**k:pytest.fail('The panel never starts a single run'))
    run={'settings':controller.normalize_settings(),'stages':{s['id']:{'status':'completed'} for s in controller.STAGES}}
    script=('from pathlib import Path\nfrom policy_mapping_v2.app.console import stage_range_controls\n'
            f'stage_range_controls(Path({str(tmp_path)!r}),{run!r},False,{{"openai":"offline-not-a-key"}})')
    ui=AppTest.from_string(script).run(timeout=30)
    assert not ui.exception
    if start:
        next(w for w in ui.selectbox if w.label=='Start at stage').set_value(start).run(timeout=30)
    return ui, calls


def test_one_run_prepares_a_stage_range_test_as_before(tmp_path,monkeypatch):
    ui,calls=_stage_test_page(tmp_path,monkeypatch)
    assert next(w for w in ui.number_input if w.label=='Number of runs').value==1
    assert not any(w.label=='Run simultaneously' for w in ui.checkbox)
    next(w for w in ui.button if w.label=='Prepare stage-range test').click().run(timeout=30)
    assert len(calls['range'])==1 and not calls['series'] and not calls['started']


def test_several_simultaneous_runs_share_the_chosen_request_limit(tmp_path,monkeypatch):
    ui,calls=_stage_test_page(tmp_path,monkeypatch)
    next(w for w in ui.selectbox if w.label=='Stop after stage').set_value('closure').run(timeout=30)
    next(w for w in ui.number_input if w.label=='Number of runs').set_value(3).run(timeout=30)
    assert not any(w.label=='Prepare stage-range test' for w in ui.button)
    next(w for w in ui.checkbox if w.label=='Run simultaneously').check().run(timeout=30)
    limit=next(w for w in ui.number_input if w.label=='Maximum API requests in flight across all runs')
    assert limit.value==1000
    limit.set_value(400).run(timeout=30)
    next(w for w in ui.button if w.label=='Run 3 stage-range tests').click().run(timeout=30)
    assert not ui.exception and not calls['series'] and not calls['range'], 'Nothing starts before the cost approval'
    assert any(w.label.startswith('I approve this number of runs') for w in ui.checkbox), 'The approval dialog opened'
    # The browser keeps the dialog open across its own reruns; AppTest needs a script that renders it.
    from streamlit.testing.v1 import AppTest
    dialog=AppTest.from_string('from pathlib import Path\nfrom policy_mapping_v2.app.console import confirm_stage_tests\n'
        f'confirm_stage_tests(Path({str(tmp_path)!r}),{{"openai":"offline-not-a-key"}},"mapping","closure",{{}},3,True,400)')
    dialog.run(timeout=30)
    next(w for w in dialog.checkbox if w.label.startswith('I approve this number of runs')).check().run(timeout=30)
    next(w for w in dialog.button if w.label=='Confirm and start runs').click().run(timeout=30)
    assert not dialog.exception
    (range_args,range_kwargs),=calls['range']
    assert range_args[1:]==('mapping','closure')
    (series_args,series_kwargs),=calls['series']
    assert series_args==(tmp_path/'template',3)
    assert series_kwargs==dict(reuse_extraction=True,stop_after='closure',parallel=True,request_limit=400)
    assert len(calls['started'])==1


def test_runs_that_repeat_pdf_extraction_are_never_simultaneous(tmp_path,monkeypatch):
    ui,calls=_stage_test_page(tmp_path,monkeypatch,start='pdf')
    next(w for w in ui.number_input if w.label=='Number of runs').set_value(2).run(timeout=30)
    assert next(w for w in ui.checkbox if w.label=='Run simultaneously').disabled
    assert not any(w.label=='Maximum API requests in flight across all runs' for w in ui.number_input)


def test_request_limit_is_bounded_and_recorded(tmp_path,monkeypatch):
    from policy_mapping_v2.workflow import repeated_tests
    parent,f,keys=runner(tmp_path,monkeypatch)
    template=prepare(parent,'mapping','mapping',output_root=tmp_path/'tests')
    for bad in (0, 1001, True):
        with pytest.raises(ValueError,match='request limit'):
            repeated_tests.prepare(template,2,output_root=tmp_path/'tests',parallel=True,request_limit=bad)
    experiment=repeated_tests.prepare(template,2,output_root=tmp_path/'tests',parallel=True,request_limit=250)
    assert read_json(experiment/'experiment.md')['shared_api_request_limit']==250
