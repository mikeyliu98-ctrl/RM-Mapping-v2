"""Keep display/accounting reads cheap without caching stale charges or states."""
import os
from pathlib import Path

import pytest

from policy_mapping_v2.workflow import controller
from policy_mapping_v2.workflow.storage import atomic_record, read_json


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


def test_active_workflow_does_not_scan_history_for_disabled_stage_test_controls(tmp_path,monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setattr(controller,'list_runs',lambda:pytest.fail('Disabled stage-test controls must not scan history'))
    run={'status':'running','settings':controller.normalize_settings(),'stages':{
        stage['id']:{'status':'completed'} for stage in controller.STAGES}}
    page=AppTest.from_string('from pathlib import Path\nfrom policy_mapping_v2.app.console import stage_range_controls\n'
        f'stage_range_controls(Path({str(tmp_path)!r}),{run!r},True,{{}})').run(timeout=20)
    assert not page.exception


def test_live_totals_price_finished_requests_while_others_are_in_flight(tmp_path):
    finished, waiting = call('C1'), call('C2', status='running', usage=False)
    live = controller.cost_summary([finished, waiting], PRICING, live=True)
    assert live['api_calls'] == 2 and live['in_flight'] == 1
    assert live['total_estimated_cost'] == controller.cost_summary([finished], PRICING)['total_estimated_cost'] > 0
    # After a run ends, a leftover running receipt is an unreported charge.
    settled = controller.cost_summary([finished, waiting], PRICING)
    assert settled['total_estimated_cost'] is None and settled['in_flight'] == 0
    # A finished request without usage keeps even the live total unverified.
    lost = controller.cost_summary([finished, call('C3', status='failed', usage=False)], PRICING, live=True)
    assert lost['total_estimated_cost'] is None and lost['known_estimated_cost'] > 0
    atomic_record(tmp_path / 'configuration.json', {'pricing': PRICING})
    (tmp_path / 'calls').mkdir()
    for record in (finished, waiting):
        atomic_record(tmp_path / 'calls' / f"{record['call_id']}.json", record)
    assert controller.usage_summary(tmp_path) == live
