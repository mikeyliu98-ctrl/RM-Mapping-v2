from copy import deepcopy
import json
import shutil
from types import SimpleNamespace

from policy_mapping_workflow.omission_context import FocusedLedger,broader_review_matches,numeric_fragments


def rows(count=80):
    return [{'candidate_id':f'A{number}','candidate_type':'policy_action','page_ids':[f'P{number}'],
        'wording':f'Fund programme {number}','atomic_measure':f'Fund programme {number}',
        'evidence_quote':f'Invest USD 5.26 billion in programme {number} by 2030.',
        'source_details':{'publisher':'Ministry','year':'2024','by_when':'2030'},
        'match':{'outcome':'EXCLUDE','evaluated_options':['Long rationale '*100]},'validation':None}
        for number in range(count)]


def chunk():
    return SimpleNamespace(primary_unit_ids=['P71'],context_unit_ids=['P70'],
        primary_units=[SimpleNamespace(text='Programme 71 funding')],
        context_before=[SimpleNamespace(text='Programme 70')],context_after=[])


def request(ledger,image='same-pixels'):
    body={'model':'same-model','instructions':'Same criteria','input':[{'role':'user','content':[
        {'type':'input_text','text':'Same pass and coverage\nCurrent ledger summary:\n'+json.dumps(ledger)},
        {'type':'input_image','image_url':image}]}]}
    return {'version':'same-version','provider':'openai','logical':body,'wire':deepcopy(body)}


def test_global_index_covers_every_id_and_local_quotes_remain_complete():
    original=rows();focus=FocusedLedger(original);view=focus.for_chunk(chunk())
    assert [row[0] for row in view[0]['rows']]==[row['candidate_id'] for row in original]
    assert len(view[1:])<len(original)
    full={row['candidate_id']:row for row in view[1:]}
    assert full['A71']['evidence_quote']==original[71]['evidence_quote']
    assert full['A70']['evidence_quote']==original[70]['evidence_quote']
    assert view[0]['common_source_details']['publisher']=='Ministry'
    assert view[0]['atomic_measure_default']
    assert all('5.26 billion' in ' '.join(row[-1]) for row in view[0]['rows'])
    assert 'evaluated_options' in original[0]['match']


def test_numeric_fragments_keep_money_periods_and_every_literal():
    text='Fund USD 5.26 billion for these households by 2025/2026 with a 17.7 percent baseline and 30 percent goal.'
    combined=' '.join(numeric_fragments(text))
    for value in ('USD 5.26 billion','2025/2026','17.7 percent','30 percent'):
        assert value in combined


def test_index_dictionary_encoding_reconstructs_exact_source_facts():
    original=rows(10)
    for index,row in enumerate(original):
        row['source_details'].update(publisher='First Ministry exact wording' if index%2 else 'Second Ministry exact wording',
            baseline_value=0,target_numeric_value=17.7+index,units='percent')
    header=FocusedLedger(original).header
    assert len(header['source_value_strings'])==2
    for source,encoded in zip(original,header['rows']):
        recovered=dict(header['common_source_details'])
        for key,value in zip(header['source_detail_columns'],encoded[5]):
            if value is not None: recovered[key]=header['source_value_strings'][value['v']] if isinstance(value,dict) else value
        assert recovered==source['source_details']


def test_broader_review_proof_rejects_changed_facts_images_or_projection():
    original=rows();view=FocusedLedger(original).for_chunk(chunk())
    assert broader_review_matches(request(original),request(view))
    assert not broader_review_matches(request(original),request(view,image='changed-pixels'))
    changed=deepcopy(view);changed[-1]['evidence_quote']='A different quantity'
    assert not broader_review_matches(request(original),request(changed))
    changed=deepcopy(view);changed[0]['rows'][0][3]='A different measure'
    assert not broader_review_matches(request(original),request(changed))
    assert not broader_review_matches(request(original+[rows(1)[0]]),request(view))
    assert not broader_review_matches(request(view),request(view))
    another_pass=request(view)
    for key in ('logical','wire'):
        another_pass[key]['input'][0]['content'][0]['text']=another_pass[key]['input'][0]['content'][0]['text'].replace('Same pass','Another pass')
    assert not broader_review_matches(request(original),another_pass)


def test_complete_frozen_broader_review_reuses_provider_response_without_call(tmp_path):
    from schemas import OmissionAuditOutput
    from policy_mapping_workflow.tests.test_transport import make_factory,call,FakeResponse
    from policy_mapping_workflow.storage import atomic_json
    original=rows()
    response={'audit_explanation':'Every assigned page reviewed.','challenge_complete':True,
        'completion':{'chunk_id':'chunk','assigned_page_ids':['D001-P00001'],
            'processed_page_ids':['D001-P00001'],'failed_or_unresolved_page_ids':[],
            'completion_status':'COMPLETE'},'missed_actions':[],'missed_targets':[],'rejected_candidates':[]}
    factory,client,_,params=make_factory(tmp_path/'old',[FakeResponse(json.dumps(response))])
    base={'agent_name':'omission_audit','agent_number':5,'output_model':OmissionAuditOutput}
    old_items=request(original)['logical']['input']
    assert call(factory,params,**base,input_items=old_items).challenge_complete
    factory.close()
    child=tmp_path/'new'
    atomic_json(child/'configuration.json',{'policy_recovery':True})
    recovery=child/'inputs/policy-recovery'
    shutil.copytree(tmp_path/'old/calls',recovery/'calls')
    shutil.copytree(tmp_path/'old/requests',recovery/'requests')
    new,client,_,params=make_factory(child,[])
    view=FocusedLedger(original).for_chunk(chunk())
    assert call(new,params,**base,input_items=request(view)['logical']['input']).challenge_complete
    assert not client.requests
    assert not list((child/'calls').glob('*.json'))
    new.close()
