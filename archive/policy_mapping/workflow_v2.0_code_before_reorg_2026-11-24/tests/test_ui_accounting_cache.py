"""Keep display/accounting reads cheap without caching stale charges or states."""
import os
from pathlib import Path

import pytest

from policy_mapping_workflow import controller
from policy_mapping_workflow.storage import atomic_record, read_json


@pytest.fixture(autouse=True)
def clean_cache():
    controller._ACCOUNTING_CACHE.clear()
    controller._HISTORY_CACHE.clear()
    yield
    controller._ACCOUNTING_CACHE.clear()
    controller._HISTORY_CACHE.clear()


def call(identity='C1', *, status='succeeded', usage=True):
    return dict(call_id=identity, model='test-model', status=status,
        usage=dict(input_tokens=100, output_tokens=20, cached_input_tokens=10, cache_write_tokens=0) if usage else None,
        completed_at='2026-11-23T10:00:00+00:00', service_tier_returned='default', regional_processing=False,
        response={'output_text':'Large provider response that accounting does not need.'})


PRICING = {'models':{'test-model':{'pricing':{
    'status':'verified', 'input':1, 'cached_input':0.5, 'output':2,
    'currency':'USD', 'unit':'per_million_tokens'}}}}


def count_reads(monkeypatch):
    reads=[]
    original=controller.read_json
    def counted(path):
        reads.append(Path(path))
        return original(path)
    monkeypatch.setattr(controller,'read_json',counted)
    return reads


def test_unchanged_receipts_are_not_reparsed_and_costs_remain_identical(tmp_path,monkeypatch):
    paths=[atomic_record(tmp_path/'calls'/f'C{i}.md',call(f'C{i}')) for i in range(3)]
    reads=count_reads(monkeypatch)
    first=controller._calls(tmp_path)
    assert len(reads)==3
    assert controller._calls(tmp_path)==first and len(reads)==3
    assert all('response' not in record for record in first)
    assert controller.cost_summary(first,PRICING)==controller.cost_summary([read_json(p) for p in paths],PRICING)
    first[0]['usage']['input_tokens']=10000
    assert controller._calls(tmp_path)[0]['usage']['input_tokens']==100


def test_new_terminal_failed_and_deleted_receipts_are_visible_immediately(tmp_path,monkeypatch):
    path=atomic_record(tmp_path/'calls/C1.md',call(status='running',usage=False))
    reads=count_reads(monkeypatch)
    assert not controller.cost_summary(controller._calls(tmp_path),PRICING)['usage_complete']
    atomic_record(path,call(status='failed',usage=False))
    assert controller._calls(tmp_path)[0]['status']=='failed'
    assert not controller.cost_summary(controller._calls(tmp_path),PRICING)['usage_complete']
    atomic_record(path,call())
    assert controller.cost_summary(controller._calls(tmp_path),PRICING)['usage_complete']
    second=atomic_record(tmp_path/'calls/C2.md',call('C2'))
    assert len(controller._calls(tmp_path))==2
    second.unlink()
    assert len(controller._calls(tmp_path))==1
    assert len(reads)==4


def test_atomic_replacement_invalidates_even_when_size_and_mtime_match(tmp_path):
    path=atomic_record(tmp_path/'calls/C1.md',call())
    original=path.stat()
    assert controller._calls(tmp_path)[0]['usage']['input_tokens']==100
    changed=call();changed['usage']['input_tokens']=200
    atomic_record(path,changed)
    os.utime(path,ns=(original.st_atime_ns,original.st_mtime_ns))
    assert path.stat().st_size==original.st_size
    assert controller._calls(tmp_path)[0]['usage']['input_tokens']==200


@pytest.mark.parametrize('field,value', [('service_tier_returned','priority'),('regional_processing',True)])
def test_unsupported_billing_conditions_are_preserved_by_projection(tmp_path,field,value):
    record=call();record[field]=value
    atomic_record(tmp_path/'calls/C1.md',record)
    original=controller.cost_summary([record],PRICING)
    assert controller.cost_summary(controller._calls(tmp_path),PRICING)==original
    assert not original['usage_complete'] and original['total_estimated_cost'] is None


def test_accounting_cache_has_a_hard_memory_entry_bound(tmp_path,monkeypatch):
    monkeypatch.setattr(controller,'_ACCOUNTING_CACHE_LIMIT',2)
    for i in range(4):atomic_record(tmp_path/'calls'/f'C{i}.md',call(f'C{i}'))
    assert len(controller._calls(tmp_path))==4
    assert len(controller._ACCOUNTING_CACHE)==2


def test_history_projects_small_rows_and_refreshes_new_or_changed_manifests(tmp_path,monkeypatch):
    value={'run_id':'test-run','country':'Ethiopia','status':'running','documents':[
        {'filename':'source.pdf','units':[{'text':'Large extracted content'}]}],
        'stages':{'import':{'status':'completed'},'actions':{'status':'running'}}}
    path=atomic_record(tmp_path/'run/manifest.md',value)
    reads=count_reads(monkeypatch)
    first=controller.list_runs(tmp_path)
    assert first[0]['stage_statuses']['actions']=='running'
    assert first[0]['document_names']==['source.pdf'] and 'documents' not in first[0]
    assert controller.list_runs(tmp_path)==first and len(reads)==1
    value['status']='completed';value['stages']['actions']['status']='completed'
    atomic_record(path,value)
    assert controller.list_runs(tmp_path)[0]['status']=='completed' and len(reads)==2
    atomic_record(tmp_path/'second/manifest.md',value)
    assert len(controller.list_runs(tmp_path))==2 and len(reads)==3


def test_repeat_controls_only_hydrate_the_selected_saved_workflow(tmp_path,monkeypatch):
    from streamlit.testing.v1 import AppTest
    from policy_mapping_workflow import app
    current=tmp_path/'current';other=tmp_path/'other';unused=tmp_path/'unused'
    run={'directory':str(current),'status':'ready','settings':{},'stages':{
        stage['id']:{'status':'completed' if stage['id'] in {'pdf','import'} else 'pending'}
        for stage in controller.STAGES}}
    run['documents']=[{'filename':'source.pdf'}]
    atomic_record(other/'manifest.md',run)
    monkeypatch.setattr(controller,'list_runs',lambda:[
        {'directory':str(path),'run_id':path.name,'country':'Ethiopia',
         'stage_statuses':{'import':'completed'},'document_names':['source.pdf']}for path in (other,unused)])
    reads=[]
    original=app.read_json
    def counted(path):
        reads.append(Path(path))
        assert Path(path).parent!=unused,'An unselected history entry must not be hydrated'
        return original(path)
    monkeypatch.setattr(app,'read_json',counted)
    source=('from pathlib import Path\nfrom policy_mapping_workflow.app import repeated_test_controls\n'
            f'repeated_test_controls(Path({str(current)!r}),{{}},{run!r},False)')
    page=AppTest.from_string(source).run(timeout=20)
    assert not page.exception and not reads
    next(w for w in page.selectbox if w.label=='Workflow supplying the saved results').set_value(str(other)).run(timeout=20)
    assert not page.exception
    assert reads==[other/'manifest.md']


def test_active_workflow_does_not_scan_history_for_disabled_repeat_controls(tmp_path,monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setattr(controller,'list_runs',lambda:pytest.fail('Disabled repeat controls must not scan history'))
    run={'status':'running','settings':{},'stages':{'import':{'status':'completed'}}}
    page=AppTest.from_string('from pathlib import Path\nfrom policy_mapping_workflow.app import repeated_test_controls\n'
        f'repeated_test_controls(Path({str(tmp_path)!r}),{{}},{run!r},True)').run(timeout=20)
    assert not page.exception
