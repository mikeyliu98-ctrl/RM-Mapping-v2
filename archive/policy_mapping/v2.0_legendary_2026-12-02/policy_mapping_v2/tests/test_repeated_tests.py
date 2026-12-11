import importlib.util
from pathlib import Path

import pytest

from policy_mapping_v2.workflow import controller, repeated_tests
from policy_mapping_v2.matching.matching_checkpoints import request_candidates
from policy_mapping_v2.rules.profiles import LATEST_PROFILE
from policy_mapping_v2.workflow.storage import read_json, saved_records


def fixture_module(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name+'.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize('fail_first', [False, True])
@pytest.mark.parametrize('parallel', [False, True])
def test_repetitions_have_identical_conditions_and_independent_calls(tmp_path, monkeypatch, fail_first, parallel):
    fixture = fixture_module('test_policy_export_integration')
    matching = fixture_module('test_live_failure_repairs')
    original = fixture.scripted_output

    def reply(request):
        name = request['text']['format']['name']
        if name.startswith(('SingleActionMatching_', 'SingleTargetMatching_')):
            candidate, options = request_candidates({'logical':request})[0]
            return matching.single_response(candidate, options, name.startswith('SingleTargetMatching_'))
        return original(request)

    monkeypatch.setattr(fixture, 'scripted_output', reply)
    sources = fixture.synthetic_sources(tmp_path/'sources')[:1]
    template = controller.create_run(sources, 'Synthetic Country', settings={'profile':LATEST_PROFILE},
                                     output_root=tmp_path/'runs')
    experiment = repeated_tests.prepare(template, 2, output_root=tmp_path/'runs', parallel=parallel)
    execute = controller.execute_run
    calls = 0

    def execute_with_failure(*args, **kwargs):
        nonlocal calls
        calls += 1
        if fail_first and read_json(Path(args[0])/'repeat-test.md')['number'] == 1:
            raise RuntimeError('Synthetic failure affecting only the first test')
        return execute(*args, **kwargs)

    monkeypatch.setattr(controller, 'execute_run', execute_with_failure)
    recorder = fixture._recorder()
    result = repeated_tests.run(experiment, {'openai':fixture.OFFLINE_KEY},
                               client_factory=fixture.offline_factory(recorder))
    assert result['status'] == 'finished' and len(result['runs']) == 2
    assert result['runs'][0]['status'] == ('failed' if fail_first else 'completed')
    assert result['runs'][1]['status'] == 'completed'
    first, second = [Path(row['directory']) for row in result['runs']]
    assert first != second and first != template
    configurations = [read_json(path/'configuration.md') for path in (first, second)]
    for key in ('settings','source_hashes','profile_sha256','pricing','code'):
        assert configurations[0][key] == configurations[1][key]
    for path in (first, second):
        assert not (path/'inputs/policy-recovery').exists()
        assert not read_json(path/'configuration.md')['policy_recovery']
    receipts = [[read_json(path) for path in saved_records(directory/'calls')] for directory in (first, second)]
    if not fail_first:
        assert {row['request_id'] for row in receipts[0]}.isdisjoint(row['request_id'] for row in receipts[1])
        assert all(any(row['schema_name']=='ChunkActionExtractionOutput' for row in records) for records in receipts)
        if parallel:
            assert all(row['network_policy']['shared_experiment_request_limit']==1000
                       for records in receipts for row in records)
    assert read_json(experiment/'experiment.md')['runs'] == result['runs']


def test_stop_cancels_the_current_run_and_prevents_queued_runs(tmp_path, monkeypatch):
    fixture = fixture_module('test_policy_export_integration')
    template = controller.create_run(fixture.synthetic_sources(tmp_path/'sources')[:1], 'Synthetic Country',
                                     output_root=tmp_path/'runs')
    experiment = repeated_tests.prepare(template, 3, output_root=tmp_path/'runs')
    repeated_tests.stop(experiment)
    result = repeated_tests.run(experiment, {})
    assert result['status'] == 'stopped' and result['runs'] == []


def test_full_pdf_repetitions_start_before_extraction(tmp_path, monkeypatch):
    fixture = fixture_module('test_policy_export_integration')
    template = controller.create_run(fixture.synthetic_sources(tmp_path/'sources')[:1], 'Synthetic Country',
                                     output_root=tmp_path/'runs')
    experiment = repeated_tests.prepare(template, 2, reuse_extraction=False, stop_after='pdf', output_root=tmp_path/'runs')
    seen = []

    def observe(run, keys, **kwargs):
        manifest = read_json(run/'manifest.md')
        assert manifest['input_kind'] == 'uploaded_pdfs'
        assert all(stage['status']=='pending' for stage in manifest['stages'].values())
        assert kwargs['stop_after']=='pdf'
        seen.append(Path(manifest['documents'][0]['source_pdf_path']).read_bytes())
        return {'status':'paused'}

    monkeypatch.setattr(controller,'execute_run',observe)
    result = repeated_tests.run(experiment,{})
    assert len(seen)==2 and seen[0]==seen[1] and result['status']=='finished'


def test_stage3_checkpoint_is_identical_in_each_repeat_without_agent1_calls(tmp_path, monkeypatch):
    fixture = fixture_module('test_policy_export_integration')
    matching = fixture_module('test_live_failure_repairs')
    original = fixture.scripted_output

    def reply(request):
        name = request['text']['format']['name']
        if name.startswith(('SingleActionMatching_', 'SingleTargetMatching_')):
            candidate, options = request_candidates({'logical':request})[0]
            return matching.single_response(candidate,options,name.startswith('SingleTargetMatching_'))
        return original(request)

    monkeypatch.setattr(fixture,'scripted_output',reply)
    template=controller.create_run(fixture.synthetic_sources(tmp_path/'sources')[:1], 'Synthetic Country',
        settings={'profile':LATEST_PROFILE},output_root=tmp_path/'runs')
    keys={'openai':fixture.OFFLINE_KEY}
    factory=fixture.offline_factory(fixture._recorder())
    before=controller.execute_run(template,keys,stop_after='actions',client_factory=factory)
    actions=read_json(before['stages']['actions']['output_path'])
    experiment=repeated_tests.prepare(template,2,reuse_stage3=True,output_root=tmp_path/'runs')
    result=repeated_tests.run(experiment,keys,client_factory=factory)
    for item in result['runs']:
        assert item['status']=='completed',item.get('error')
        directory=Path(item['directory'])
        manifest=read_json(directory/'manifest.md')
        assert read_json(manifest['stages']['actions']['output_path'])==actions
        calls=[read_json(p) for p in saved_records(directory/'calls')]
        assert not any(call['schema_name']=='ChunkActionExtractionOutput' for call in calls)
        assert any(call['schema_name']=='ChunkTargetExtractionOutput' for call in calls)


def test_parallel_runs_overlap_have_separate_results_and_isolate_failures(tmp_path,monkeypatch):
    from threading import Barrier
    fixture=fixture_module('test_policy_export_integration')
    template=controller.create_run(fixture.synthetic_sources(tmp_path/'sources')[:1],'Synthetic Country',
        output_root=tmp_path/'runs')
    experiment=repeated_tests.prepare(template,3,parallel=True,stop_after='mapping',output_root=tmp_path/'runs')
    barrier=Barrier(3)
    capacities=[]
    def execute(child,keys,**kwargs):
        assert kwargs['stop_after']=='mapping'
        capacities.append(kwargs['api_capacity'])
        barrier.wait(timeout=10)
        state=read_json(experiment/'experiment.md')
        assert all(row['status']=='running'for row in state['runs'])
        barrier.wait(timeout=10)
        number=read_json(child/'repeat-test.md')['number']
        if number==1:raise RuntimeError('Failure isolated to test 1')
        return {'status':'paused','last_error':''}
    monkeypatch.setattr(controller,'execute_run',execute)
    result=repeated_tests.run(experiment,{})
    assert [r['status']for r in result['runs']]==['failed','paused','paused']
    assert result['status']=='finished'
    assert len({r['directory']for r in result['runs']})==3
    assert len({r['experiment_identity']for r in result['runs']})==1
    assert len({id(c)for c in capacities})==1 and capacities[0].request_limit==1000
    assert read_json(experiment/'experiment.md')==result


def test_simultaneous_mode_requires_saved_extraction(tmp_path):
    fixture=fixture_module('test_policy_export_integration')
    template=controller.create_run(fixture.synthetic_sources(tmp_path/'sources')[:1],'Synthetic Country',
        output_root=tmp_path/'runs')
    with pytest.raises(ValueError,match='saved PDF extraction'):
        repeated_tests.prepare(template,2,parallel=True,reuse_extraction=False,output_root=tmp_path/'runs')


def test_stopping_parallel_series_notifies_every_active_run(tmp_path,monkeypatch):
    from threading import Barrier,Thread
    fixture=fixture_module('test_policy_export_integration')
    template=controller.create_run(fixture.synthetic_sources(tmp_path/'sources')[:1],'Synthetic Country',
        output_root=tmp_path/'runs')
    experiment=repeated_tests.prepare(template,3,parallel=True,output_root=tmp_path/'runs')
    barrier=Barrier(4);released=Barrier(4);cancelled=[]
    def execute(child,keys,**kwargs):
        barrier.wait(timeout=10)
        released.wait(timeout=10)
        return {'status':'interrupted','last_error':''}
    monkeypatch.setattr(controller,'execute_run',execute)
    monkeypatch.setattr(controller,'request_stop',lambda child:cancelled.append(child))
    thread=Thread(target=repeated_tests.run,args=(experiment,{}))
    thread.start();barrier.wait(timeout=10)
    repeated_tests.stop(experiment)
    released.wait(timeout=10);thread.join(timeout=10)
    assert not thread.is_alive()
    result=read_json(experiment/'experiment.md')
    assert result['status']=='stopped'and len(cancelled)==3
    assert all(r['status']=='interrupted'for r in result['runs'])


def test_shared_network_capacity_limits_requests_and_checks_cancellation():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from policy_mapping_v2.workflow.network import WireCapacity
    from policy_mapping_v2.workflow.errors import WorkflowStopped
    stop=Event();entered=Event();release=Event()
    def check():
        if stop.is_set():raise WorkflowStopped('Series stopped')
    capacity=WireCapacity(100,request_limit=1,check_cancel=check)
    def first():
        with capacity.reserve(5):entered.set();release.wait(timeout=3)
    def queued():
        with capacity.reserve(5):pytest.fail('Stopped request must never reach the provider')
    with ThreadPoolExecutor(max_workers=2)as pool:
        a=pool.submit(first);assert entered.wait(timeout=3)
        b=pool.submit(queued);stop.set();release.set();a.result(timeout=3)
        with pytest.raises(WorkflowStopped):b.result(timeout=3)
    assert capacity.active==capacity.active_requests==0 and capacity.peak_requests==1
