"""Live inspection must ignore unpublished atomic-write temporary files."""
from copy import deepcopy
import json

import pytest

from pdf_content_benchmark.storage import atomic_json
from pdf_content_benchmark.validation.autorun_status import snapshot


def test_in_progress_atomic_temporary_json_is_never_a_model(tmp_path):
    atomic_json(tmp_path/'run.json',{'document':{'filename':'source.pdf','total_pdf_pages':44}})
    atomic_json(tmp_path/'request-budget.json',{'reservations':[{'kind':'primary'}]})
    atomic_json(tmp_path/'full-plan.json',{'max_total_requests':220})
    atomic_json(tmp_path/'models/C0001.json',{'case_id':'C0001','status':'running',
        'calls':[{'page_ids':['P00001'],'status':'succeeded'}],
        'document':{'pages':[{'pdf_page_number':1,'status':'partial'}]}})
    unpublished=tmp_path/'models/.writing-incomplete.json'
    unpublished.write_text('{"unfinished":')
    before=unpublished.read_bytes()
    result=snapshot(tmp_path)
    assert len(result['models'])==1 and result['models'][0]['finished_pages']==1
    assert result['reserved_http_requests']=={'primary':1}
    assert unpublished.read_bytes()==before


def status_fixture(tmp_path, *, started=True, finished=False, round_finished=False):
    atomic_json(tmp_path/'run.json',{'document':{'filename':'source.pdf','total_pdf_pages':44}})
    atomic_json(tmp_path/'request-budget.json',{'reservations':[
        {'reservation':89,'kind':'verification','pdf_page_number':2,'round_index':1},
        {'reservation':90,'kind':'verification','pdf_page_number':7,'round_index':1},
        # Different kinds, pages and rounds cannot start the waiting records.
        {'reservation':91,'kind':'primary','pdf_page_number':13,'round_index':1},
        {'reservation':92,'kind':'verification','pdf_page_number':30,'round_index':2}]})
    atomic_json(tmp_path/'full-plan.json',{'max_total_requests':220})
    atomic_json(tmp_path/'phases/extract.finished.json',{'phase':'extract'})
    if started:atomic_json(tmp_path/'phases/verify.started.json',{'phase':'verify'})
    if finished:atomic_json(tmp_path/'phases/verify.finished.json',{'phase':'verify'})
    if round_finished:atomic_json(tmp_path/'phases/verify_round_1.finished.json',{'phase':'verify_round_1'})
    state={'verifications':[{'verification_id':f'V{i}','pdf_page_number':number,'round':1,'status':'running'}
        for i,number in enumerate([2,7,13,30],1)]+[
        {'verification_id':'V5','pdf_page_number':40,'round':1,'status':'corrected'},
        {'verification_id':'V6','pdf_page_number':41,'round':1,'status':'unresolved'},
        {'verification_id':'V7','pdf_page_number':42,'round':1,'status':'failed'}],
        'selections':{'2':{'accepted':False},'40':{'accepted':True}},'assembly':{'unresolved_pages':[2,7,13,30,41,42]}}
    atomic_json(tmp_path/'workflow.json',state)
    return state


def test_precreated_running_records_separate_two_reserved_workers_from_waiting_queue(tmp_path):
    state=status_fixture(tmp_path);before=deepcopy(state)
    files={str(p.relative_to(tmp_path)):p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    result=snapshot(tmp_path)
    assert result['phase']=='verification'
    assert result['verification_records']=={'reserved_in_flight_unconfirmed':2,'queued':2,'corrected':1,'unresolved':1,'failed':1}
    assert result['verification_records_raw']=={'running':4,'corrected':1,'unresolved':1,'failed':1}
    assert result['verification_record_details'][0]['matching_reservations']==[89]
    assert result['verification_record_details'][2]['matching_reservations']==[]
    assert all(not row['actual_activity_certified'] for row in result['verification_record_details'])
    assert result['accepted_pages']==[40] and not result['verification_activity']['actual_activity_certified']
    assert json.loads((tmp_path/'workflow.json').read_text())==before
    assert {str(p.relative_to(tmp_path)):p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}==files


def test_extraction_completion_without_verification_claim_is_not_running_verification(tmp_path):
    status_fixture(tmp_path,started=False)
    result=snapshot(tmp_path)
    assert result['phase']=='extraction_done_verification_not_started'
    assert not result['verification_activity']['started_marker_present']
    assert not result['verification_activity']['actual_activity_certified']


@pytest.mark.parametrize('finished_kind',['phase','round'])
def test_finished_phase_or_round_never_calls_leftover_running_records_active(tmp_path,finished_kind):
    status_fixture(tmp_path,finished=finished_kind=='phase',round_finished=finished_kind=='round')
    result=snapshot(tmp_path)
    assert result['verification_records']=={'stale_reserved_after_phase_finished':2,'unstarted_after_phase_finished':2,
        'corrected':1,'unresolved':1,'failed':1}
    assert 'reserved_in_flight_unconfirmed' not in result['verification_records']
    assert result['phase']==('finished' if finished_kind=='phase' else 'verification')
    assert result['verification_records_raw']['running']==4


def test_unpublished_atomic_workflow_and_budget_files_are_ignored(tmp_path):
    status_fixture(tmp_path)
    for name in ['.writing-workflow.json','.writing-request-budget.json']:
        (tmp_path/name).write_text('{"not_published":')
    result=snapshot(tmp_path)
    assert result['verification_records']['reserved_in_flight_unconfirmed']==2
    assert result['verification_records']['queued']==2


def test_terminal_record_stays_terminal_even_with_a_matching_reservation(tmp_path):
    state=status_fixture(tmp_path)
    state['verifications'][0]['status']='failed'
    atomic_json(tmp_path/'workflow.json',state)
    result=snapshot(tmp_path)
    assert result['verification_record_details'][0]['status']=='failed'
    assert result['verification_record_details'][0]['matching_reservations']==[89]
    assert result['verification_records']['reserved_in_flight_unconfirmed']==1
