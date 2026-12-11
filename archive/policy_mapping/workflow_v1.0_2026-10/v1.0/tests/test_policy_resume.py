"""Policy recovery retains source-bound screening without new API calls."""
from copy import deepcopy
from types import SimpleNamespace

import pymupdf as fitz
import pytest

from policy_mapping_workflow import controller
from policy_mapping_workflow.bridge import dump_runtime, runtime_from_document, _prepare_runtime_images
from policy_mapping_workflow.policy_resume import freeze_policy_recovery
from policy_mapping_workflow.storage import read_json, atomic_json, digest
from policy_mapping_workflow.tests.test_controller import PRICING
from policy_mapping_workflow.tests.test_importer_profiles import document, write_source


class Branches:
    def run(self, stage, inputs, context):
        runtime = runtime_from_document(inputs['documents'][0], context['country'])
        expected = runtime.record.expected_page_ids
        complete = stage == 'actions'
        row = {'source_id': 'D001', 'status': 'complete' if complete else 'partial',
               'runtime': dump_runtime(runtime), 'expected_page_ids': expected,
               'processed_page_ids': expected if complete else [], 'outputs': [],
               'chunk_audit': [], 'errors': []}
        return {'stage': stage, 'documents': [row], 'partial': not complete,
                'summary': {'documents': 1, 'completed': int(complete), 'partial': int(not complete), 'failed': 0}}


def parent_run(tmp_path, monkeypatch):
    monkeypatch.setattr(controller, 'pricing_snapshot', lambda _: deepcopy(PRICING))
    source = write_source(tmp_path/'source', document(), handoff=False)
    parent = controller.create_run([source], 'Ethiopia', output_root=tmp_path/'parents')
    controller.execute_run(parent, bridge=Branches(), stop_after='targets')
    return parent


def test_recovery_keeps_completed_actions_and_only_unresolved_target_scope(tmp_path, monkeypatch):
    parent = parent_run(tmp_path, monkeypatch)
    before = (parent/'manifest.json').read_bytes()
    recovered = controller.create_policy_recovery_run(parent, output_root=tmp_path/'recovered')
    state = controller.load_run(recovered)
    frozen = controller._verify_frozen(recovered, state)
    assert state['api_calls'] == 0 and state['settings']['include_images']
    assert state['stages']['actions']['status'] in controller.SUCCESS
    assert state['stages']['targets']['status'] == 'partial'
    assert frozen['policy_recovery']['focused_page_image_ids'] == ['D001-P00001']
    assert state['stages']['actions']['attempts'][0]['new_api_calls'] == 0
    assert (parent/'manifest.json').read_bytes() == before
    assert (recovered/'inputs/policy-recovery/parent-logbook.jsonl').is_file()
    assert not (recovered/'inputs/policy-recovery/parent-logbook.xlsx').exists()
    assert not (recovered/'inputs/policy-recovery/parent-audit-snapshot.json').exists()
    class CompleteBranch(Branches):
        def run(self, stage, inputs, context):
            return super().run('actions', inputs, context)
    controller.execute_run(recovered, bridge=CompleteBranch(), stages=['targets'])
    again=controller.create_policy_recovery_run(recovered, output_root=tmp_path/'again')
    assert read_json(again/'inputs/policy-recovery.json')['focused_page_image_ids']==['D001-P00001']


def test_recovery_rejects_changed_screening_checkpoint(tmp_path, monkeypatch):
    parent = parent_run(tmp_path, monkeypatch)
    m=controller.load_run(parent)
    path=m['stages']['targets']['output_path']
    changed=read_json(path);changed['documents'][0]['processed_page_ids']=['FOREIGN']
    atomic_json(path,changed)
    with pytest.raises(ValueError):
        controller.create_policy_recovery_run(parent, output_root=tmp_path/'bad')


def test_recovery_rejects_other_model_parameters(tmp_path, monkeypatch):
    parent=parent_run(tmp_path,monkeypatch)
    m=controller.load_run(parent); settings=deepcopy(m['settings'])
    settings['agents']['agent2']['reasoning_effort']='high'
    with pytest.raises(ValueError,match='changing agents'):
        freeze_policy_recovery(parent,tmp_path/'bad',m['documents'],settings)


def test_focused_retry_renders_plain_text_page_without_changing_text(tmp_path):
    source=tmp_path/'source.pdf'
    with fitz.open() as pdf:
        pdf.new_page().insert_text((40,40),'Readable policy text without a table.')
        pdf.save(source)
    original=document(pdf_bytes=source.read_bytes())
    from policy_mapping_workflow.importer import import_documents
    assembled=write_source(tmp_path/'content',original,handoff=False)
    (assembled.parent/'source.pdf').write_bytes(source.read_bytes())
    doc=import_documents([assembled],tmp_path/'inputs')['documents'][0]
    runtime=runtime_from_document(doc,'Ethiopia');unit=runtime.snapshot.units[0]
    before=unit.text
    assert not unit.layout_sensitive and unit.image_path is None
    _prepare_runtime_images(runtime,doc,{'include_images':True,'run_dir':tmp_path,
        'focused_page_image_ids':['D001-P00001'],
        'logger':SimpleNamespace(log_event=lambda **_:None)})
    assert unit.image_path.is_file() and unit.text == before


def test_exact_frozen_provider_response_replays_without_new_request(tmp_path):
    import shutil
    from policy_mapping_workflow.tests.test_transport import make_factory, call, FakeResponse
    parent=tmp_path/'parent'
    factory,client,_,params=make_factory(parent,[FakeResponse()])
    call(factory,params)
    child=tmp_path/'child';seed=child/'inputs/policy-recovery'
    seed.mkdir(parents=True)
    shutil.copytree(parent/'calls',seed/'calls')
    shutil.copytree(parent/'requests',seed/'requests')
    atomic_json(child/'configuration.json',{'policy_recovery':{'parent_run':str(parent)}})
    resumed,unused,logger,params=make_factory(child)
    assert call(resumed,params).text == 'source wording'
    assert not unused.requests and not list((child/'calls').glob('*.json'))
    assert any(row['payload'].get('event_type')=='POLICY_RESPONSE_REUSED'
               for row in __import__('policy_mapping_workflow.logbook',fromlist=['read_journal']).read_journal(child/'logbook.jsonl'))


def test_frozen_response_reparse_rejects_changed_parsed_data(tmp_path):
    import shutil
    from policy_mapping_workflow.tests.test_transport import make_factory, call, FakeResponse
    parent=tmp_path/'parent'
    factory,_,_,params=make_factory(parent,[FakeResponse()]);call(factory,params)
    child=tmp_path/'child';seed=child/'inputs/policy-recovery';seed.mkdir(parents=True)
    shutil.copytree(parent/'calls',seed/'calls');shutil.copytree(parent/'requests',seed/'requests')
    path=next((seed/'calls').glob('*.json'));data=read_json(path);data['parsed_response']['text']='Changed'
    atomic_json(path,data)
    atomic_json(child/'configuration.json',{'policy_recovery':{'parent_run':str(parent)}})
    resumed,client,_,params=make_factory(child)
    with pytest.raises(ValueError,match='provider response'):
        call(resumed,params)
    assert not client.requests


def test_incomplete_policy_coverage_is_not_replayed(tmp_path):
    import shutil
    from schemas import ChunkActionExtractionOutput
    from policy_mapping_workflow.tests.test_transport import make_factory, call, FakeResponse
    payload={'completion':{'chunk_id':'CHUNK','assigned_page_ids':['D001-P00001'],
        'processed_page_ids':[], 'failed_or_unresolved_page_ids':['D001-P00001'],
        'completion_status':'INCOMPLETE'}, 'actions':[], 'rejected_candidates':[]}
    parent=tmp_path/'parent'
    factory,_,_,params=make_factory(parent,[FakeResponse(__import__('json').dumps(payload))])
    call(factory,params,output_model=ChunkActionExtractionOutput)
    child=tmp_path/'child';seed=child/'inputs/policy-recovery';seed.mkdir(parents=True)
    shutil.copytree(parent/'calls',seed/'calls');shutil.copytree(parent/'requests',seed/'requests')
    atomic_json(child/'configuration.json',{'policy_recovery':{'parent_run':str(parent)}})
    payload['completion'].update(processed_page_ids=['D001-P00001'],failed_or_unresolved_page_ids=[],completion_status='COMPLETE')
    resumed,client,_,params=make_factory(child,[FakeResponse(__import__('json').dumps(payload))])
    result=call(resumed,params,output_model=ChunkActionExtractionOutput)
    assert result.completion.completion_status.value=='COMPLETE' and len(client.requests)==1


def test_workflow_omission_retry_limit_preserves_stable_pass_gate():
    from policy_mapping_workflow.bridge import WorkflowPipeline
    pipeline=object.__new__(WorkflowPipeline)
    pipeline._workflow_context={'settings':{'omission_audit_max_passes':6}}
    from types import SimpleNamespace
    pages = ['D001-P00001']
    mapping = SimpleNamespace(extraction=SimpleNamespace(runtime=SimpleNamespace(
        record=SimpleNamespace(expected_page_ids=pages))))
    seen=[]
    def one(mapping, *, pass_number):
        seen.append(pass_number)
        return mapping,SimpleNamespace(processed_page_ids=pages),[],pass_number==4
    pipeline._run_omission_audit_pass=one
    _,audits,_=pipeline._complete_omission_audit(mapping)
    assert seen==[1,2,3,4] and len(audits)==4
    pipeline._workflow_context={'settings':{'omission_audit_max_passes':3}}
    with pytest.raises(RuntimeError,match='closure is unproven'):
        pipeline._complete_omission_audit(mapping)


@pytest.mark.parametrize('value',[0,11,True,2.5])
def test_invalid_omission_pass_limit_is_rejected(value):
    with pytest.raises(ValueError,match='pass limit'):
        controller.normalize_settings({'omission_audit_max_passes':value})


class AnalysisBranches(Branches):
    def run(self, stage, inputs, context):
        if stage in ('actions', 'targets'):
            return super().run('actions', inputs, context)
        from orchestrator import DocumentExtractionResult, DocumentMappingResult
        from policy_mapping_workflow.bridge import dump_extraction, dump_mapping
        runtime = runtime_from_document(inputs['documents'][0], context['country'])
        extraction = DocumentExtractionResult(runtime=runtime)
        row = {'source_id': 'D001', 'status': 'complete'}
        if stage == 'evidence':
            row['extraction'] = dump_extraction(extraction)
        else:
            row['mapping'] = dump_mapping(DocumentMappingResult(extraction=extraction))
        return {'stage': stage, 'documents': [row], 'partial': False,
                'summary': {'documents': 1, 'completed': 1, 'failed': 0, 'partial': 0}}


@pytest.mark.parametrize('via_intermediate', [False, True])
def test_completed_analytical_pair_reuses_gates_and_freezes_original_image(tmp_path, monkeypatch, via_intermediate):
    from pathlib import Path
    monkeypatch.setattr(controller, 'pricing_snapshot', lambda _: deepcopy(PRICING))
    content = document(); content['pages'][0]['blocks'][0]['source_image_ref'] = 'pdf/images/page-00001.png'
    source = write_source(tmp_path/'source', content, handoff=False)
    image = source.parent/'pdf/images/page-00001.png';image.parent.mkdir(parents=True)
    image.write_bytes(b'fixed source image fixture bytes')
    parent = controller.create_run([source], 'Ethiopia', {'include_images': True}, output_root=tmp_path/'parent')
    controller.execute_run(parent, bridge=AnalysisBranches(), stop_after='mapping')
    state = controller.load_run(parent)
    original_path = Path(state['stages']['mapping']['output_path']);original = original_path.read_bytes()
    previous = read_json(original_path)['documents'][0]['mapping']['extraction']['runtime']
    immediate = (controller.create_policy_recovery_run(parent, output_root=tmp_path/'intermediate')
                 if via_intermediate else parent)
    child = controller.create_policy_recovery_run(immediate, output_root=tmp_path/'child', reuse_completed_analysis=True)
    result = controller.load_run(child);frozen = controller._verify_frozen(child, result)
    assert result['api_calls'] == 0
    assert all(result['stages'][s]['status'] in controller.SUCCESS for s in ('evidence', 'mapping'))
    copied = read_json(result['stages']['mapping']['output_path'])['documents'][0]['mapping']['extraction']['runtime']
    frozen_image = Path(copied['units'][0]['image_path'])
    assert child in frozen_image.parents and frozen_image.read_bytes() == image.read_bytes()
    assert copied['units'][0]['metadata'] == previous['units'][0]['metadata']
    assert copied['record'] == previous['record'] and original_path.read_bytes() == original
    assert frozen['policy_recovery']['analysis_reuse']['source_run'] == str(parent)
    frozen_image.write_bytes(b'changed child image')
    with pytest.raises(ValueError):
        controller._verify_frozen(child, result)
    assert image.read_bytes() == b'fixed source image fixture bytes'


def test_analytical_recovery_rejects_tampered_mapping_checkpoint(tmp_path, monkeypatch):
    monkeypatch.setattr(controller, 'pricing_snapshot', lambda _: deepcopy(PRICING))
    source = write_source(tmp_path/'source', document(), handoff=False)
    parent = controller.create_run([source], 'Ethiopia', {'include_images': True}, output_root=tmp_path/'parent')
    controller.execute_run(parent, bridge=AnalysisBranches(), stop_after='mapping')
    state = controller.load_run(parent)
    path = state['stages']['mapping']['output_path']
    changed = read_json(path);changed['documents'][0]['mapping']['extraction']['runtime']['record']['publisher'] = 'Changed'
    atomic_json(path, changed)
    with pytest.raises(ValueError):
        controller.create_policy_recovery_run(parent, output_root=tmp_path/'bad', reuse_completed_analysis=True)


def test_completed_evidence_reuses_without_repeating_it_when_mapping_is_unfinished(tmp_path,monkeypatch):
    monkeypatch.setattr(controller,'pricing_snapshot',lambda _:deepcopy(PRICING))
    source=write_source(tmp_path/'source',document(),handoff=False)
    parent=controller.create_run([source],'Ethiopia',{'include_images':False},output_root=tmp_path/'parent')
    controller.execute_run(parent,bridge=AnalysisBranches(),stop_after='evidence')
    child=controller.create_policy_recovery_run(parent,output_root=tmp_path/'child',reuse_completed_analysis=True)
    state=controller.load_run(child)
    frozen=controller._verify_frozen(child,state)
    assert state['stages']['evidence']['status'] in controller.SUCCESS
    assert state['stages']['mapping']['status']=='pending'
    assert not state['settings']['include_images']
    assert state['api_calls']==0
    assert frozen['policy_recovery']['analysis_reuse']['stages']==['evidence']


def test_late_pdf_import_image_hashes_support_recovery_and_reject_tampering(tmp_path,monkeypatch):
    from pathlib import Path
    from pdf_content_benchmark import efficient
    from policy_mapping_workflow.tests.test_workflow_integration import synthetic_sources
    monkeypatch.setattr(controller,'pricing_snapshot',lambda _:deepcopy(PRICING))
    source=synthetic_sources(tmp_path/'sources')[0]
    content=read_json(source)
    content['pages'][0]['blocks'][0]['source_image_ref']='pdf/images/page-00001.png'
    pdf_bytes=(source.parent/'source.pdf').read_bytes()
    def engine(**values):
        output=Path(values['output_root'])/'offline-test'
        image=output/'pdf/images/page-00001.png'
        image.parent.mkdir(parents=True)
        with fitz.open(stream=pdf_bytes,filetype='pdf') as pdf:
            pdf[0].get_pixmap().save(image)
        (output/'source.pdf').write_bytes(pdf_bytes)
        atomic_json(output/'assembled.json',content)
        return {'directory':str(output),'document':content,'models':[{'case_id':'C0001','document':content}]}
    monkeypatch.setattr(efficient,'run_efficient',engine)
    parent=controller.create_pdf_run([{'filename':content['filename'],'pdf_bytes':pdf_bytes}],
        'Ethiopia', {'pdf_extraction': {'backend': 'cloud'}}, output_root=tmp_path/'parent')
    controller.execute_run(parent,bridge=AnalysisBranches(),stop_after='evidence')
    before=controller.load_run(parent)
    imported=read_json(before['stages']['import']['output_path'])
    image=Path(imported['documents'][0]['units'][0]['image_path'])
    relative=str(image.relative_to(parent))
    assert relative not in before['frozen_files'] and relative in imported['artifact_hashes']
    child=controller.create_policy_recovery_run(parent,output_root=tmp_path/'child',reuse_completed_analysis=True)
    assert controller.load_run(child)['stages']['evidence']['status'] in controller.SUCCESS
    image.write_bytes(b'tampered imported pixels')
    with pytest.raises(ValueError,match='changed|unbound'):
        controller.create_policy_recovery_run(parent,output_root=tmp_path/'bad',reuse_completed_analysis=True)
