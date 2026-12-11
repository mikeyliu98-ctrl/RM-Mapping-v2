"""Native Claude transport, credentials, independent audits and UI routing, offline."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
from openai.lib._pydantic import to_strict_json_schema
import pytest
from streamlit.testing.v1 import AppTest

from pdf_content_benchmark import batch, claude_catalog, runner, two_pass
from pdf_content_benchmark.adapters import ContentResponsesAdapter, BenchmarkCallError, usage_snapshot
from pdf_content_benchmark.audit_binding import validate_binding
from pdf_content_benchmark.catalog import estimate_cost
from pdf_content_benchmark.config import ModelParameters, PreparationConfiguration, DEFAULT_MODEL_ID, DEFAULT_CLAUDE_MODEL_ID
from pdf_content_benchmark.cost_optimization import OptimizationConfiguration
from pdf_content_benchmark.efficient import run_efficient
from pdf_content_benchmark.providers import (ClaudeClient, claude_request, claude_schema,
    normalize_claude_response, verify_transport, API_VERSION)
from pdf_content_benchmark.schemas import PageExtraction
from pdf_content_benchmark.storage import digest, atomic_json
from .conftest import page
from .test_cost_optimization import config, plain_pdf, response_proposal
from .test_document_batches import settings, uploads

APP=Path(__file__).resolve().parents[1]/'app.py'


def native_response(value, stop='end_turn', **overrides):
    return {'id':'msg-offline','model':DEFAULT_CLAUDE_MODEL_ID,'stop_reason':stop,
        'content':[{'type':'thinking','thinking':'private reasoning'}, {'type':'text','text':json.dumps(value)}],
        'usage':{'input_tokens':100,'cache_read_input_tokens':20,'cache_creation_input_tokens':30,
            'output_tokens':50,'output_tokens_details':{'thinking_tokens':10},'service_tier':'standard','inference_geo':'global'},**overrides}


def logical_request():
    return {'model':DEFAULT_CLAUDE_MODEL_ID,'instructions':'Faithfully extract original text.',
        'input':[{'role':'user','content':[{'type':'input_text','text':'Source words 17.7'},
            {'type':'input_image','image_url':'data:image/png;base64,YWJj','detail':'high'},
            {'type':'input_file','file_data':'data:application/pdf;base64,ZGVm','filename':'source.pdf'}]}],
        'text':{'format':{'type':'json_schema','name':'PageExtraction','schema':to_strict_json_schema(PageExtraction),'strict':True}},
        'max_output_tokens':32000,'store':False,'service_tier':'default','reasoning':{'effort':'low'}}


def test_native_request_preserves_all_modalities_and_schema_constraints():
    original=logical_request();before=deepcopy(original);body=claude_request(original)
    assert original==before and body['system']==original['instructions']
    content=body['messages'][0]['content'];assert [x['type'] for x in content]==['text','image','document']
    assert content[1]['source']['data']=='YWJj' and content[2]['source']['data']=='ZGVm'
    assert body['output_config']['effort']=='low' and body['max_tokens']==32000
    assert not {'store','reasoning','temperature','text','input','max_output_tokens'}.intersection(body)
    sent=body['output_config']['format']['schema']
    assert sent['properties']['pdf_page_number']['description'].endswith('{"minimum": 1}')
    assert 'minimum' not in sent['properties']['pdf_page_number']
    with pytest.raises(ValueError):PageExtraction.model_validate({**page(),'pdf_page_number':0})


def test_schema_property_names_are_not_treated_as_keywords():
    schema={'type':'object','properties':{'minimum':{'type':'integer','minimum':2},'maxLength':{'type':'string','maxLength':4}},'additionalProperties':False}
    result=claude_schema(schema)
    assert set(result['properties'])=={'minimum','maxLength'}
    assert result['properties']['minimum']['description'].endswith('{"minimum": 2}')


@pytest.mark.parametrize('kwargs',[{'temperature':1},{'reasoning_effort':'minimal'},{'cache_strategy':'shared_prefix'},{'endpoint':'chat'}])
def test_unsupported_claude_parameters_fail_explicitly(kwargs):
    with pytest.raises(ValueError):ModelParameters(provider='claude',**kwargs)


def test_openai_legacy_snapshots_and_claude_roundtrip():
    assert 'provider' not in ModelParameters().snapshot() and 'claude_workspace_id' not in ModelParameters().snapshot()
    params=ModelParameters(provider='claude',reasoning_effort='high',claude_workspace_id='wrkspc_offline')
    assert batch._parameters(params.snapshot())==params
    assert params.snapshot()['endpoint']=='messages' and params.snapshot()['api_version']==API_VERSION


def test_native_usage_prices_disjoint_cache_partitions():
    normalized=normalize_claude_response(native_response(page()))
    usage=usage_snapshot(normalized)
    assert usage['input_tokens']==150 and usage['cached_input_tokens']==20 and usage['cache_write_tokens']==30
    assert usage['output_tokens']==50 and usage['reasoning_tokens']==10
    assert usage['raw_usage']['provider_raw_usage']['input_tokens']==100
    pricing=claude_catalog.load_catalog()['models'][0]['pricing']
    result=estimate_cost(pricing,[{'usage':usage,'service_tier_returned':'default'}],1,1)
    assert result['total_estimated_cost']==pytest.approx((100*.1+20*.01+30*.125+50*.5)/1e6)
    assert estimate_cost(pricing,[{'usage':{**usage,'input_tokens':100001}}],1,1)['total_estimated_cost'] is None


def test_http_client_uses_only_claude_credentials_and_handles_pagination():
    seen=[]
    def handler(request):
        seen.append(request)
        assert request.url.host=='api.anthropic.com'
        assert request.headers['authorization']=='Bearer claude-secret'
        assert request.headers['anthropic-version']==API_VERSION
        assert request.headers['anthropic-workspace-id']=='wrkspc_fixture'
        if request.method=='POST':return httpx.Response(200,json=native_response(page()))
        cursor=request.url.params.get('after_id')
        return httpx.Response(200,json={'data':[{'id':'claude-second' if cursor else DEFAULT_CLAUDE_MODEL_ID}],
            'has_more':not bool(cursor),'last_id':DEFAULT_CLAUDE_MODEL_ID})
    client=ClaudeClient('claude-secret',ModelParameters(provider='claude',claude_workspace_id='wrkspc_fixture'),transport=httpx.MockTransport(handler))
    try:
        assert len(client.models.list())==2
        assert client.messages.create(**claude_request(logical_request()))['stop_reason']=='end_turn'
    finally:client.close()
    assert len(seen)==3


@pytest.mark.parametrize('stop,category',[('max_tokens','incomplete_output'),('refusal','incomplete_output')])
def test_truncated_or_refused_claude_keeps_usage_and_errors(tmp_path,stop,category):
    calls=[];client=SimpleNamespace(messages=SimpleNamespace(create=lambda **_:native_response(page(),stop=stop)))
    adapter=ContentResponsesAdapter(client=client,model_id=DEFAULT_CLAUDE_MODEL_ID,
        parameters=ModelParameters(provider='claude',attempts=1),run_directory=tmp_path,calls=calls,errors=[])
    with pytest.raises(BenchmarkCallError) as exc:
        adapter.call(input_items=logical_request()['input'],output_model=PageExtraction,instructions='extract')
    assert exc.value.category==category and calls[0]['usage']['input_tokens']==150
    assert calls[0]['response']['provider_response']['stop_reason']==stop


def test_claude_errors_redact_key_and_classify_retry(tmp_path):
    seen=[]
    def handler(request):
        seen.append(request)
        if len(seen)==1:return httpx.Response(429,headers={'retry-after':'0'},json={'error':{'message':'slow down'}})
        return httpx.Response(401,json={'error':{'message':'Invalid sk-ant-api-FAKESECRET'}})
    client=ClaudeClient('sk-ant-api-FAKESECRET',ModelParameters(provider='claude'),transport=httpx.MockTransport(handler));calls=[]
    adapter=ContentResponsesAdapter(client=client,model_id=DEFAULT_CLAUDE_MODEL_ID,
        parameters=ModelParameters(provider='claude'),run_directory=tmp_path,calls=calls,errors=[],sleeper=lambda _:None)
    try:
        with pytest.raises(BenchmarkCallError):adapter.call(input_items=logical_request()['input'],output_model=PageExtraction,instructions='extract')
    finally:client.close()
    assert [c['error_category'] for c in calls]==['rate_limit','authentication']
    assert 'FAKESECRET' not in json.dumps(calls)


def claude_factory(key,params):
    assert key=='claude-fixture-key' and params.provider=='claude'
    def handler(request):
        body=json.loads(request.content)
        text=next(x['text'] for x in body['messages'][0]['content'] if x['type']=='text')
        data=json.loads(text);n=data['assigned_pdf_page_number']
        if params.reasoning_effort=='low':
            value=page(data['native_text'],number=n,status='partial',uncertainty_notes=['Check source'])
        else:
            review=json.loads(body['messages'][-1]['content'][0]['text'].split('\n',1)[1])
            value=response_proposal(review['candidate'],decision='accept')
        if 'response_json' in body['output_config']['format']['schema'].get('properties',{}):
            value={'response_json':json.dumps(value)}
        return httpx.Response(200,json=native_response(value))
    return ClaudeClient(key,params,transport=httpx.MockTransport(handler))


def test_real_efficient_claude_workflow_audit_export_and_replay(tmp_path):
    entry={**claude_catalog.load_catalog()['models'][0],'case_id':'C0001'}
    run=run_efficient(pdf_bytes=plain_pdf(),filename='claude.pdf',entry=entry,api_key='claude-fixture-key',
        pdf_configuration=config(),optimization=OptimizationConfiguration(native_first=False),native_text_priority=False,
        output_root=tmp_path,page_workers=2,verification_workers=2,client_factory=claude_factory)
    assert DEFAULT_CLAUDE_MODEL_ID in Path(run['directory']).name
    assert len(run['workflow']['verifications'])==2
    for record in run['workflow']['verifications']:
        assert record['status']!='failed',record.get('errors')
        call=record['calls'][0];assert call['provider']=='claude' and call['parameters']['reasoning_effort']=='high'
        shared=json.loads((Path(run['directory'])/'verification'/call['input_file']).read_text());verify_transport(shared,call)
        changed=deepcopy(shared);changed['provider_transport']['body']['system']='different source'
        with pytest.raises(ValueError,match='wire transport'):verify_transport(changed,call)
    assert all(c['parameters']['reasoning_effort']=='low' for c in run['models'][0]['calls'])
    loaded=two_pass.load_workflow(run['directory'])
    assert loaded['workflow']['assembly']['document']==run['workflow']['assembly']['document']
    assert (Path(run['directory'])/'agent-input.json').exists()
    assert not any('claude-fixture-key' in p.read_text() for p in Path(run['directory']).rglob('*.json'))


def test_two_document_claude_batch_names_and_independent_outputs(tmp_path):
    entry={**claude_catalog.load_catalog()['models'][0],'case_id':'C0001'}
    params=lambda effort:ModelParameters(provider='claude',reasoning_effort=effort,attempts=1).snapshot()
    configuration=settings(entry,two_pass=False,workflow_mode='efficient-content-v1',optimization=OptimizationConfiguration(native_first=False).snapshot(),
        parameters={'C0001':params('low')},verification_parameters=params('high'),pdf_configuration=config().snapshot(),native_text_priority=False)
    docs=uploads(plain_pdf());plan=batch.make_plan(docs,configuration)
    result=batch.run_batch(documents=docs,plan=plan,confirmation=batch.confirm_plan(plan),api_key='claude-fixture-key',
        output_root=tmp_path,client_factory=claude_factory)
    assert DEFAULT_CLAUDE_MODEL_ID in Path(result['directory']).name
    assert len(result['documents'])==2 and all(d['status'] not in {'failed','completed_with_failures'} for d in result['documents'])
    assert len({d['run_directory'] for d in result['documents']})==2
    for d in result['documents']:
        assert DEFAULT_CLAUDE_MODEL_ID in Path(d['run_directory']).name
        assert (Path(d['run_directory'])/'assembled.json').exists()


def test_claude_discovery_uses_separate_cache_and_preserves_known_prices(tmp_path):
    model={'id':DEFAULT_CLAUDE_MODEL_ID,'capabilities':{'effort':{'supported':True,'low':{'supported':True},'high':{'supported':True}},'image_input':{'supported':True}},'max_tokens':128000}
    client=SimpleNamespace(models=SimpleNamespace(list=lambda:[model,{'id':'claude-unknown'}]))
    path=tmp_path/'claude.json';catalog=claude_catalog.refresh_catalog(client,path=path)
    assert catalog['provider']=='claude' and catalog['models'][0]['reasoning_efforts']==['low','high']
    assert catalog['models'][1]['pricing']['status']!='verified'
    def unavailable(url):raise RuntimeError('offline docs')
    refreshed=claude_catalog.refresh_catalog(client,path=path,verify_pricing=True,fetcher=unavailable)
    assert refreshed['models'][0]['pricing']['status']=='verified' and refreshed['models'][0]['pricing']['cached']
    assert refreshed['errors'] and not (tmp_path/'catalog.json').exists()


def test_new_flat_claude_pricing_is_verified_and_saved(tmp_path):
    client=SimpleNamespace(models=SimpleNamespace(list=lambda:[{'id':'claude-fixture'}]))
    source='claude-fixture\nPrices per million tokens\nInput\n$1\nOutput\n$5\nCache read\n$0.1\n5m cache write\n$1.25\n'
    result=claude_catalog.refresh_catalog(client,path=tmp_path/'catalog.json',verify_pricing=True,fetcher=lambda _:source)
    assert result['models'][0]['pricing']['input']==1 and result['models'][0]['pricing']['cached_input']==.1
    assert list((tmp_path/'claude-sources').glob('*.json'))


def test_ui_provider_switches_defaults_and_keeps_two_keys(monkeypatch):
    monkeypatch.delenv('OPENAI_API_KEY',raising=False);monkeypatch.delenv('ANTHROPIC_API_KEY',raising=False);monkeypatch.delenv('CLAUDE_API_KEY',raising=False)
    app=AppTest.from_file(str(APP))
    from pdf_content_benchmark.catalog import unknown_model
    app.session_state['pdf_content_catalog']={'models':[{**unknown_model(DEFAULT_MODEL_ID),'reasoning_efforts':['low','high']}]}
    app.run(timeout=20);assert not app.exception
    app.text_input(key='content-openai-api-key').set_value('openai-fixture')
    app.text_input(key='content-claude-api-key').set_value('claude-fixture')
    app.radio(key='content-api-provider').set_value('Claude').run(timeout=20)
    assert not app.exception,[e.message for e in app.exception]
    assert app.text_input(key='content-openai-api-key').value=='openai-fixture'
    assert app.text_input(key='content-claude-api-key').value=='claude-fixture'
    assert next(s for s in app.selectbox if s.label=='Model · Run 1').value==DEFAULT_CLAUDE_MODEL_ID
    assert app.selectbox(key='content-claude-verifier-model').value==DEFAULT_CLAUDE_MODEL_ID
    assert next(s for s in app.selectbox if s.label=='Reasoning effort · Run 1').value=='low'
    assert next(s for s in app.selectbox if s.label=='Verification reasoning effort').value=='high'
    assert next(c for c in app.checkbox if c.label=='Send temperature · Run 1').disabled
    app.radio(key='content-api-provider').set_value('OpenAI').run(timeout=20)
    assert not app.exception and next(s for s in app.selectbox if s.label=='Model · Run 1').value==DEFAULT_MODEL_ID


def test_ui_refresh_sends_only_selected_provider_key(monkeypatch):
    from pdf_content_benchmark import catalog as openai_catalog
    captured=[]
    entry=claude_catalog.load_catalog()['models'][0]
    def client_factory(key,params):
        captured.append((key,params.provider))
        return SimpleNamespace(close=lambda:None)
    monkeypatch.setattr(runner,'create_client',client_factory)
    monkeypatch.setattr(claude_catalog,'refresh_catalog',lambda client,**kwargs:{'provider':'claude','models':[entry],'errors':[]})
    monkeypatch.setattr(openai_catalog,'refresh_catalog',lambda client,**kwargs:{'models':[openai_catalog.unknown_model(DEFAULT_MODEL_ID)],'errors':[]})
    app=AppTest.from_file(str(APP)).run(timeout=20)
    app.text_input(key='content-openai-api-key').set_value('openai-key-only')
    app.text_input(key='content-claude-api-key').set_value('claude-key-only')
    app.radio(key='content-api-provider').set_value('Claude').run(timeout=20)
    next(b for b in app.button if b.label=='Refresh Claude Models').click().run(timeout=20)
    assert not app.exception and captured==[('claude-key-only','claude')]
    app.radio(key='content-api-provider').set_value('OpenAI').run(timeout=20)
    next(b for b in app.button if b.label=='Refresh OpenAI Models').click().run(timeout=20)
    assert not app.exception and captured[-1]==('openai-key-only','openai')


def test_claude_raw_content_tampering_and_provider_mismatch_rejected(tmp_path):
    calls=[];client=SimpleNamespace(messages=SimpleNamespace(create=lambda **_:native_response(page())))
    adapter=ContentResponsesAdapter(client=client,model_id=DEFAULT_CLAUDE_MODEL_ID,parameters=ModelParameters(provider='claude'),
        run_directory=tmp_path,calls=calls,errors=[])
    adapter.call(input_items=logical_request()['input'],output_model=PageExtraction,instructions='extract')
    saved=json.loads((tmp_path/calls[0]['input_file']).read_text());verify_transport(saved,calls[0])
    call=deepcopy(calls[0]);call['response']['provider_response']['content'][-1]['text']='altered'
    with pytest.raises(ValueError,match='original native response'):verify_transport(saved,call)
    wrong=ContentResponsesAdapter(client=client,model_id=DEFAULT_CLAUDE_MODEL_ID,parameters=ModelParameters(),
        run_directory=tmp_path,calls=[],errors=[])
    with pytest.raises(BenchmarkCallError,match='does not match'):wrong.call(input_items=[],output_model=PageExtraction,instructions='extract')


def test_invalid_workspace_input_disables_run_without_crashing():
    app=AppTest.from_file(str(APP)).run(timeout=20)
    app.radio(key='content-api-provider').set_value('Claude').run(timeout=20)
    app.text_input(key='content-claude-workspace').set_value('partial').run(timeout=20)
    assert not app.exception and any('wrkspc_' in e.value for e in app.error)
    assert next(b for b in app.button if b.label=='Run Content Extraction Benchmark').disabled


def test_two_pass_claude_uses_paired_requests_and_native_verifier(tmp_path):
    entry=claude_catalog.load_catalog()['models'][0];bodies=[]
    def factory(key,params):
        def handler(request):
            body=json.loads(request.content);bodies.append(body)
            metadata=json.loads(body['messages'][0]['content'][0]['text']);n=metadata['assigned_pdf_page_number']
            if params.reasoning_effort=='low':
                value=page(metadata['native_text'],number=n,status='partial',uncertainty_notes=['Check source'])
            else:
                value={'pdf_page_number':n,'decision':'corrected','reason':'Source checked',
                    'source_evidence':[metadata['known_regions'][0]['region_id']], 'remaining_uncertainties':[],
                    'corrected_page':page(metadata['native_text'],number=n)}
            if 'response_json' in body['output_config']['format']['schema'].get('properties',{}):
                value={'response_json':json.dumps(value)}
            return httpx.Response(200,json=native_response(value))
        return ClaudeClient(key,params,transport=httpx.MockTransport(handler))
    run=two_pass.run_two_pass(pdf_bytes=plain_pdf(),filename='paired-claude.pdf',entry=entry,
        parameters=ModelParameters(provider='claude',reasoning_effort='low',claude_workspace_id='wrkspc_pair'),
        pdf_configuration=config(),output_root=tmp_path,client_factory=factory,
        acceptance_policy='text_completeness_v1',delivery_policy='automatic_best_effort_v1')
    assert len(run['models'])==2 and all(m['status']!='failed' for m in run['models'])
    assert run['workflow']['configuration']['verification_parameters']['claude_workspace_id']=='wrkspc_pair'
    assert run['workflow']['verifications'] and all(v['status']!='failed' for v in run['workflow']['verifications'])
    extraction=[b for b in bodies if b['output_config'].get('effort')=='low']
    from collections import Counter
    assert len(extraction)==4 and set(Counter(digest(b) for b in extraction).values())=={2}
    assert two_pass.load_workflow(run['directory'])['workflow']['assembly']['document']==run['workflow']['assembly']['document']
