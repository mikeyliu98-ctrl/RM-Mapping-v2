"""Regressions for the real schema rejection and two Luna correction failures."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
from threading import Barrier, Event, Lock

import httpx
from openai.lib._pydantic import to_strict_json_schema
import pytest

from pdf_content_benchmark import batch, claude_catalog, two_pass
from pdf_content_benchmark.adapters import ContentResponsesAdapter, BenchmarkCallError
from pdf_content_benchmark.config import ModelParameters
from pdf_content_benchmark.cost_optimization import OptimizationConfiguration, native_page
from pdf_content_benchmark.efficient import (AuditCorrection, PagePatchAudit, apply_patch, run_efficient,
    PATCH_VERSION, PARTIAL_PATCH_VERSION)
from pdf_content_benchmark.providers import (ClaudeClient, claude_request, transport_snapshot, COMPACT_ENVELOPE,
    canonical_output_text, verify_transport, LEGACY_TRANSPORT_VERSION)
from pdf_content_benchmark.schema_gate import SchemaCompatibilityGate, SchemaCompatibilityBlocked
from pdf_content_benchmark.pdf_processing import prepare_pdf
from pdf_content_benchmark.storage import digest, atomic_json
from .conftest import block
from .test_claude_provider import native_response, logical_request
from .test_cost_optimization import config, plain_pdf, proposal, response_proposal
from .test_document_batches import settings, uploads

ERROR='The compiled grammar is too large, which would cause performance issues. Simplify your tool schemas or reduce the number of strict tools.'


def wrapped(value):
    return native_response({'response_json':json.dumps(value)})


def adapter_at(root,client,gate,**kwargs):
    calls=[];errors=[]
    return ContentResponsesAdapter(client=client,model_id='claude-haiku-5-5',parameters=ModelParameters(provider='claude',attempts=1),
        run_directory=root,calls=calls,errors=errors,schema_gate=gate,**kwargs),calls,errors


def audit_call(adapter):
    return adapter.call(input_items=logical_request()['input'],output_model=AuditCorrection,instructions='Audit source; never interpret policies.')


def accepted():
    return {'decision':'accept','reason':'Source checked','source_evidence':['N00001'],'remaining_uncertainties':[],'changes':[]}


def test_new_claude_audit_grammar_has_no_unions_or_nested_correction_objects():
    logical=logical_request();logical['text']['format']={'name':'AuditCorrection','schema':to_strict_json_schema(AuditCorrection)}
    before=deepcopy(logical);wire=claude_request(logical);old=claude_request(logical,compact_audits=False)
    schema=wire['output_config']['format']['schema']
    assert logical==before and set(schema['properties'])=={'response_json'}
    assert schema['required']==['response_json'] and schema['properties']['response_json']['type']=='string'
    assert 'anyOf' not in json.dumps(schema) and '$defs' not in schema
    assert len(json.dumps(schema))<400 and len(json.dumps(old['output_config']['format']['schema']))>5000
    assert json.dumps(logical['text']['format']['schema'],ensure_ascii=False,separators=(',',':')) in wire['system']
    assert wire['messages']==old['messages']


def test_compact_response_preserves_raw_and_canonical_text_and_validates_original(tmp_path):
    client=type('Client',(),{'messages':type('Messages',(),{'create':staticmethod(lambda **_:wrapped(accepted()))})()})()
    adapter,calls,_=adapter_at(tmp_path,client,SchemaCompatibilityGate());assert audit_call(adapter).decision=='accept'
    call=calls[0];assert call['response_envelope']==COMPACT_ENVELOPE and call['usage']['input_tokens']==150
    assert json.loads(call['output_text'])=={'response_json':call['canonical_output_text']}
    saved=json.loads((tmp_path/call['input_file']).read_text());verify_transport(saved,call)
    changed=deepcopy(call);changed['canonical_output_text']='forged'
    with pytest.raises(ValueError,match='Canonical audit content'):verify_transport(saved,changed)


@pytest.mark.parametrize('value',[{'response_json':{}},{'response_json':'not JSON'}, {'response_json':json.dumps({**accepted(),'changes':[{'operation':'nonsense'}]})}, {'response_json':json.dumps(accepted()),'extra':'forbidden'}])
def test_envelope_cannot_bypass_canonical_validation_and_keeps_usage(tmp_path,value):
    client=type('Client',(),{'messages':type('Messages',(),{'create':staticmethod(lambda **_:native_response(value))})()})()
    adapter,calls,_=adapter_at(tmp_path,client,SchemaCompatibilityGate())
    with pytest.raises(BenchmarkCallError,match='Invalid AuditCorrection'):audit_call(adapter)
    assert calls[0]['usage']['output_tokens']==50 and calls[0]['status']=='failed'


def test_128_parallel_schema_failures_send_only_one_actual_request(tmp_path):
    gate=SchemaCompatibilityGate();count=0;lock=Lock()
    def handler(request):
        nonlocal count
        with lock:count+=1
        return httpx.Response(400,json={'error':{'message':ERROR}})
    def job(n):
        client=ClaudeClient('offline',ModelParameters(provider='claude'),transport=httpx.MockTransport(handler))
        adapter,calls,_=adapter_at(tmp_path/str(n),client,gate)
        try:
            audit_call(adapter);raise AssertionError('Expected rejection')
        except SchemaCompatibilityBlocked:
            assert not calls
            return 'skipped'
        except BenchmarkCallError as exc:
            assert exc.category=='schema_incompatible' and len(calls)==1
            return 'failed'
        finally:client.close()
    with ThreadPoolExecutor(max_workers=32) as pool:results=list(pool.map(job,range(128)))
    assert count==1 and results.count('failed')==1 and results.count('skipped')==127
    assert len(list(tmp_path.rglob('calls/**/*.json')))==1
    assert {x['status'] for x in gate.snapshot()['schemas'].values()}=={'blocked'}


def test_one_successful_probe_then_parallel_release(tmp_path):
    gate=SchemaCompatibilityGate();entered=Event();release=Event();lock=Lock();count=0;parallel=Barrier(4)
    def handler(request):
        nonlocal count
        with lock:count+=1;number=count
        if number==1:
            entered.set();assert release.wait(5)
        else:parallel.wait(timeout=5)
        return httpx.Response(200,json=wrapped(accepted()))
    def job(n):
        client=ClaudeClient('offline',ModelParameters(provider='claude'),transport=httpx.MockTransport(handler));adapter,calls,_=adapter_at(tmp_path/str(n),client,gate)
        try:audit_call(adapter);return calls[0]['schema_compatibility']['request_role']
        finally:client.close()
    with ThreadPoolExecutor(max_workers=9) as pool:
        futures=[pool.submit(job,n) for n in range(9)]
        assert entered.wait(5)
        with lock:assert count==1
        release.set();roles=[f.result(timeout=10) for f in futures]
    assert roles.count('compatibility_probe')==1 and roles.count('parallel_after_compatibility')==8 and count==9


@pytest.mark.parametrize('status,message',[(429,'rate limit'),(400,'image is too large')])
def test_non_schema_failure_releases_another_single_probe(tmp_path,status,message):
    gate=SchemaCompatibilityGate();count=0
    def handler(request):
        nonlocal count
        count+=1
        return httpx.Response(status,json={'error':{'message':message}}) if count==1 else httpx.Response(200,json=wrapped(accepted()))
    client=ClaudeClient('offline',ModelParameters(provider='claude'),transport=httpx.MockTransport(handler))
    try:
        first,_,_=adapter_at(tmp_path/'first',client,gate)
        with pytest.raises(BenchmarkCallError):audit_call(first)
        second,calls,_=adapter_at(tmp_path/'second',client,gate);audit_call(second)
        assert count==2 and calls[0]['schema_compatibility']['request_role']=='compatibility_probe'
    finally:client.close()


@pytest.fixture
def correction_case(tmp_path):
    source=tmp_path/'source.pdf';source.write_bytes(plain_pdf());prepared=prepare_pdf(source,tmp_path,config())[0][0]
    base=native_page(prepared,config())[0];manifest={'pdf_page_number':1,'input_kinds':{'native_text':True,'ocr_text':False,'page_images':False,'original_pdf':False}}
    return base,prepared,manifest


def insertion(base,anchor):
    added=deepcopy(base['blocks'][0]);added.update(block_id='inserted',block_type='paragraph',text='Source-backed added wording')
    return {'operation':'insert_after','target_block_id':anchor,'replacement':added,'row':None,'column':None,'text':None,
        'source_region_ids':added['source_region_ids'],'uncertainty_notes':[],'after_block_id':anchor}


@pytest.mark.parametrize('legacy_target',[True,False])
def test_insert_after_accepts_explicit_anchor_with_unambiguous_legacy_target(correction_case,legacy_target):
    base,prepared,manifest=correction_case;change=insertion(base,base['blocks'][0]['block_id'])
    if not legacy_target:change['target_block_id']=None
    fixed,_=apply_patch(base,proposal(base,changes=[change]),prepared,manifest,config())
    assert fixed['blocks'][1]['block_id']=='inserted'
    with pytest.raises(ValueError,match='legacy patch contracts'):
        apply_patch(base,proposal(base,changes=[change]),prepared,manifest,config(),version=PARTIAL_PATCH_VERSION)


def test_conflicting_insertion_anchors_rejected(correction_case):
    base,prepared,manifest=correction_case;change=insertion(base,base['blocks'][0]['block_id']);change['after_block_id']='different'
    with pytest.raises(ValueError,match='Insertion anchors disagree'):apply_patch(base,proposal(base,changes=[change]),prepared,manifest,config())


def test_empty_visual_cleanup_is_deferred_and_does_not_block_content_changes(correction_case):
    base,prepared,manifest=correction_case;original=deepcopy(base)
    replacement=deepcopy(base['blocks'][0]);replacement.update(text='',block_type='image',source_image_ref=None,extraction_method='vision')
    cleanup={'operation':'replace_block','target_block_id':replacement['block_id'],'replacement':replacement,'row':None,'column':None,'text':None,'source_region_ids':replacement['source_region_ids'],'uncertainty_notes':[]}
    heading=deepcopy(base['blocks'][1]);heading['block_type']='heading';heading['heading_level']=2
    valid={**cleanup,'target_block_id':heading['block_id'],'replacement':heading,'source_region_ids':heading['source_region_ids']}
    fixed,evidence=apply_patch(base,proposal(base,changes=[cleanup,valid]),prepared,manifest,config())
    assert base==original and fixed['blocks'][0]==base['blocks'][0] and fixed['blocks'][1]['block_type']=='heading'
    assert evidence['patch_application']['applied_change_indices']==[1]
    assert evidence['patch_application']['deferred_changes'][0]['change_index']==0
    with pytest.raises(ValueError):apply_patch(base,proposal(base,changes=[cleanup,valid]),prepared,manifest,config(),version=PARTIAL_PATCH_VERSION)


def test_empty_only_cleanup_preserves_exact_original_page(correction_case):
    base,prepared,manifest=correction_case;replacement=deepcopy(base['blocks'][0]);replacement['text']=''
    change={'operation':'replace_block','target_block_id':replacement['block_id'],'replacement':replacement,'row':None,'column':None,'text':None,'source_region_ids':replacement['source_region_ids'],'uncertainty_notes':[]}
    fixed,evidence=apply_patch(base,proposal(base,changes=[change]),prepared,manifest,config())
    assert fixed==base and evidence['patch_application']['applied_change_indices']==[]


def test_shared_two_document_batch_stops_schema_rejections_and_preserves_exports(tmp_path):
    entry={**claude_catalog.load_catalog()['models'][0],'case_id':'C0001'};high_calls=0;lock=Lock()
    def factory(key,params):
        def handler(request):
            nonlocal high_calls
            body=json.loads(request.content)
            if params.reasoning_effort=='high':
                with lock:high_calls+=1
                return httpx.Response(400,json={'error':{'message':ERROR}})
            meta=json.loads(body['messages'][0]['content'][0]['text']);n=meta['assigned_pdf_page_number']
            from .conftest import page
            return httpx.Response(200,json=native_response(page(meta['native_text'],number=n,status='partial',uncertainty_notes=['Check source'])))
        return ClaudeClient(key,params,transport=httpx.MockTransport(handler))
    params=lambda effort:ModelParameters(provider='claude',reasoning_effort=effort,attempts=1).snapshot()
    cfg=settings(entry,two_pass=False,workflow_mode='efficient-content-v1',optimization=OptimizationConfiguration(native_first=False).snapshot(),
        parameters={'C0001':params('low')},verification_parameters=params('high'),pdf_configuration=config().snapshot(),native_text_priority=False)
    docs=uploads(plain_pdf());plan=batch.make_plan(docs,cfg)
    result=batch.run_batch(documents=docs,plan=plan,confirmation=batch.confirm_plan(plan),output_root=tmp_path,client_factory=factory)
    assert high_calls==1
    records=[]
    for doc in result['documents']:
        run=two_pass.load_workflow(doc['run_directory']);records+=run['workflow']['verifications']
        assert run['workflow']['delivery']['delivered_pages']==[1,2] and not run['workflow']['delivery']['human_review_required']
        assert (Path(doc['run_directory'])/'agent-input.json').exists()
        assert any(x['status']=='blocked' for x in run['workflow']['schema_compatibility']['schemas'].values())
    assert sum(v['status']=='failed' for v in records)==1 and sum(v['status']=='skipped' for v in records)==3
    assert sum(len(v['calls']) for v in records)==1


def test_legacy_native_transport_replay_stays_byte_equivalent():
    logical=logical_request();logical['text']['format']={'name':'AuditCorrection','schema':to_strict_json_schema(AuditCorrection)}
    params=ModelParameters(provider='claude',reasoning_effort='low')
    wire=transport_snapshot(logical,params,version=LEGACY_TRANSPORT_VERSION)
    assert 'response_envelope' not in wire and wire['body']['system']==logical['instructions']
    raw=native_response(accepted())
    from pdf_content_benchmark.providers import normalize_claude_response
    normalized=normalize_claude_response(raw)
    call={'provider':'claude','model_id_requested':logical['model'],'parameters':params.snapshot(),
        'transport_sha256':digest(wire),'output_text':normalized.output_text,'response':normalized.model_dump()}
    shared={'instructions':logical['instructions'],'input':logical['input'],'schema':logical['text']['format'],'provider_transport':wire}
    verify_transport(shared,call)


def test_blocked_schema_does_not_block_other_model_or_new_run(tmp_path):
    gate=SchemaCompatibilityGate();logical=logical_request();logical['text']['format']={'name':'AuditCorrection','schema':to_strict_json_schema(AuditCorrection)}
    wire=transport_snapshot(logical,ModelParameters(provider='claude'))
    from pdf_content_benchmark.providers import ClaudeAPIError
    with gate.guard(wire) as lease:lease.reject(ClaudeAPIError(httpx.Response(400,json={'error':{'message':ERROR}})))
    with pytest.raises(SchemaCompatibilityBlocked):
        with gate.guard(wire):pass
    other=deepcopy(wire);other['body']['model']='claude-another-model'
    with gate.guard(other) as lease:assert lease.probe;lease.compatible()
    with SchemaCompatibilityGate().guard(wire) as lease:assert lease.probe


def test_live_empty_cleanup_is_advisory_and_replays_without_human_queue(tmp_path,entry):
    from .conftest import FakeClient,FakeResponse,page
    from .test_cost_optimization import metadata
    class Client(FakeClient):
        def __init__(self,effort):super().__init__();self.effort=effort
        def create(self,**payload):
            data=metadata(payload);n=data['assigned_pdf_page_number']
            if self.effort=='low':return FakeResponse(page(data['native_text'],number=n,status='partial',uncertainty_notes=['Check source']),payload['model'])
            review=json.loads(payload['input'][-1]['content'][0]['text'].split('\n',1)[1]);base=review['candidate'];replacement=deepcopy(base['blocks'][0]);replacement.update(text='',block_type='image')
            change={'operation':'replace_block','target_block_id':replacement['block_id'],'replacement':replacement,'row':None,'column':None,'text':None,'source_region_ids':replacement['source_region_ids'],'uncertainty_notes':[]}
            return FakeResponse(response_proposal(base,changes=[change]),payload['model'])
    run=run_efficient(pdf_bytes=plain_pdf(),filename='cleanup.pdf',entry=entry,pdf_configuration=config(),
        optimization=OptimizationConfiguration(native_first=False),native_text_priority=False,output_root=tmp_path,
        client_factory=lambda _,p:Client(p.reasoning_effort))
    state=run['workflow'];assert all(v['status']!='failed' for v in state['verifications'])
    assert all(v['patch_application']['deferred_changes'] for v in state['verifications'])
    assert state['delivery']['delivered_pages']==[1,2] and not state['delivery']['human_review_required']
    assert two_pass.load_workflow(run['directory'])['workflow']['assembly']['document']==state['assembly']['document']
