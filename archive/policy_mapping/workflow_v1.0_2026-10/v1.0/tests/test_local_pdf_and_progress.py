"""Local extraction handoff and truthful, document-separated all-stage progress."""
from copy import deepcopy
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from local_pdf_extraction.samples import create_samples
from policy_mapping_workflow import controller
from policy_mapping_workflow.stage_progress import StageProgress, page_snapshot
from policy_mapping_workflow.storage import read_json
from policy_mapping_workflow.tests.test_controller import PRICING


def local_run(tmp_path, *, pages=1, workers=1):
    import pymupdf

    native, _ = create_samples(tmp_path/'samples')
    with pymupdf.open(native) as sample, pymupdf.open() as pdf:
        for _ in range(pages):
            pdf.insert_pdf(sample)
        pdf_bytes = pdf.tobytes()
    with patch.object(controller, 'pricing_snapshot', lambda _: deepcopy(PRICING)):
        return controller.create_pdf_run([{'filename':'local-native.pdf','pdf_bytes':pdf_bytes}],
            'Ethiopia', {'pdf_extraction': {'backend':'local',
                'preparation': {'ocr':False,'preparation_workers':workers}}}, output_root=tmp_path/'runs')


def test_local_pdf_stage_runs_without_cloud_credentials_and_imports_tables(tmp_path):
    directory = local_run(tmp_path)
    no_cloud = lambda *args: pytest.fail('Native local PDF must not construct a cloud client')
    state = controller.execute_run(directory, {}, stop_after='import', client_factory=no_cloud)
    assert state['stages']['pdf']['status'] == 'completed', state['stages']['pdf']
    assert state['stages']['import']['status'] in {'completed','completed_with_warnings'}
    assert state['api_calls'] == 0 and not list((directory/'calls').glob('*.json'))
    assert state['settings']['profile'] == 'audited_v2_7'
    row = read_json(state['stages']['pdf']['output_path'])['documents'][0]
    assert row['actual_provider'] == 'local' and 'local-native-python' in row['assembled_path']
    assert row['local_generation_calls'] == 0
    assert any(json.loads(unit['metadata']['tables']) for unit in state['documents'][0]['units'])
    assert all(unit['page_number'] == 1 for unit in state['documents'][0]['units'])
    events = controller.log_events(directory)
    assert any(event['event_type'] == 'LOCAL_PDF_FINISHED' for event in events)


def test_local_multipage_progress_accepts_queued_pages_without_messages(tmp_path, monkeypatch):
    from policy_mapping_workflow import local_pdf_stage

    directory = local_run(tmp_path, pages=3, workers=2)
    write = local_pdf_stage.atomic_json
    queued_progress = []

    def capture(path, value, **kwargs):
        for document in value.get('documents', []):
            queued_progress.extend(page for page in document['pages'].values()
                                   if page['preparation'] == 'queued')
        return write(path, value, **kwargs)

    monkeypatch.setattr(local_pdf_stage, 'atomic_json', capture)
    state = controller.execute_run(directory, {}, stop_after='import',
        client_factory=lambda *args: pytest.fail('Local PDF preparation must not construct a cloud client'))
    assert queued_progress and all(page['message'] == '' and page['final'] is None for page in queued_progress)
    assert state['stages']['pdf']['status'] == 'completed'
    assert state['stages']['import']['status'] in controller.SUCCESS
    assert len(state['documents'][0]['units']) == 3
    assert state['api_calls'] == 0


def test_all_stages_track_separate_documents_and_only_saved_pages_turn_green(tmp_path):
    documents = [{'source_id':identity,'filename':identity+'.pdf','total_pdf_pages':2,
        'units':[{'unit_id':identity+'-1','page_number':1}, {'unit_id':identity+'-2','page_number':2}]}
        for identity in ('D001','D002')]
    stages = [{'id':value} for value in ('pdf','import','actions','targets','evidence','mapping','closure','export')]
    tracker = StageProgress(tmp_path, documents, stages)
    for stage in stages:
        tracker.begin(stage['id'])
    tracker.request_started('mapping','D001',['D001-1'],'r1')
    tracker.request_finished('mapping','D001',['D001-1'],'r1')
    first = tracker.document('mapping','D001')
    assert first['pages']['1']['status'] == 'running'
    assert first['completed_requests'] == 1 and not first['pages']['1']['active_requests']
    assert tracker.document('mapping','D002')['pages']['1']['status'] == 'queued'
    tracker.pages_saved('actions','D001',['D001-1'],['D001-2'])
    tracker.document_finished('actions',{'source_id':'D001','status':'partial','processed_page_ids':['D001-1']})
    assert tracker.document('actions','D001')['pages']['1']['status'] == 'complete'
    assert tracker.document('actions','D001')['pages']['2']['status'] == 'failed'
    tracker.finish('mapping', interrupted=True)
    assert tracker.document('mapping','D001')['pages']['1']['status'] == 'interrupted'
    index = read_json(tmp_path/'progress/index.json')
    assert len(index['stages']) == 8
    assert len(index['stages']['mapping']['documents']) == 2
    assert page_snapshot(tmp_path,'actions',documents[0],{})['pages']['2']['status'] == 'failed'


def test_local_configuration_rejects_cloud_and_limits_laptop_parallelism():
    from policy_mapping_workflow.pdf_stage import normalize_extraction
    settings = normalize_extraction()
    assert settings['backend'] == 'local'
    assert settings['document_workers'] == settings['page_workers'] == settings['audit_workers'] == 1
    assert settings['preparation']['preparation_workers'] == 2
    with pytest.raises(ValueError, match='1–2 preparation workers'):
        normalize_extraction({'backend':'local','preparation':{'preparation_workers':10}})
    with pytest.raises(ValueError, match='one shared slot'):
        normalize_extraction({'backend':'local','page_workers':100})
    with pytest.raises(ValueError):
        normalize_extraction({'backend':'local','local':{'server':'https://api.openai.com'}})


def test_local_completed_documents_resume_after_sibling_failure(tmp_path, monkeypatch):
    from policy_mapping_workflow import local_pdf_stage
    from policy_mapping_workflow.tests.test_workflow_integration import synthetic_sources
    paths = synthetic_sources(tmp_path/'sources')
    uploads = [{'filename':path.parent.name+'.pdf','pdf_bytes':(path.parent/'source.pdf').read_bytes()} for path in paths]
    with patch.object(controller,'pricing_snapshot',lambda _:deepcopy(PRICING)):
        directory = controller.create_pdf_run(uploads,'Ethiopia',{'pdf_extraction':{'backend':'local',
            'preparation':{'ocr':False,'preparation_workers':1}}},output_root=tmp_path/'runs')
    real, calls, fail = local_pdf_stage.extract, [], [True]
    def engine(*args,**kwargs):
        calls.append(kwargs['filename'])
        if 'background' in kwargs['filename'] and fail[0]:
            raise RuntimeError('Synthetic failure; preserve completed sibling')
        return real(*args,**kwargs)
    monkeypatch.setattr(local_pdf_stage,'extract',engine)
    state = controller.execute_run(directory,{},stop_after='pdf')
    assert state['stages']['pdf']['status'] == 'partial'
    fail[0] = False
    state = controller.execute_run(directory,{},stop_after='pdf')
    assert state['stages']['pdf']['status'] == 'completed'
    assert calls.count('synthetic-policy.pdf') == 1
    assert calls.count('synthetic-background.pdf') == 2
    rows = read_json(state['stages']['pdf']['output_path'])['documents']
    assert rows[0]['resumed_from']

