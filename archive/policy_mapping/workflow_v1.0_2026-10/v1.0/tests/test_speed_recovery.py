"""Offline checks for bounded parallel audits and lossless receipt recovery."""
from copy import deepcopy
import base64
import json
import threading

import pymupdf as fitz
import pytest

from document_processing.chunking import DocumentChunk
from policy_mapping_workflow.bridge import Bridge, WorkflowPipeline, _runtime_for_document
from policy_mapping_workflow.errors import WorkflowStopped
from policy_mapping_workflow.policy_cache import parse_saved_response
from policy_mapping_workflow.response_normalization import normalize_policy_response
from policy_mapping_workflow.scheduling import PageScheduler
from policy_mapping_workflow.screening_recovery import recover_screening
from policy_mapping_workflow.storage import atomic_json, digest, read_json
from policy_mapping_workflow.table_routing import TableEvidenceAudit, verify_visual_sources, visual_proof
from policy_mapping_workflow.visual_reuse import restore_visual_sources
from policy_mapping_workflow.tests.test_bridge import (
    context, document, runtime_from_document, ActionAgent, run_stages,
)
from policy_mapping_workflow.tests.test_transport import make_factory, call, FakeResponse
from schemas import ChunkActionExtractionOutput
from orchestrator import FiveAgentPolicyMappingPipeline, _draft_to_action_candidate


def candidate_for(runtime, number=0):
    unit = runtime.snapshot.units[number]
    chunk = DocumentChunk(chunk_id=f'C{number}', source_id=runtime.record.source_id,
        primary_units=[unit], context_before=[], context_after=[])
    draft = ActionAgent().run(chunk=chunk).actions[0]
    return _draft_to_action_candidate(draft, record=runtime.record, chunk_id=chunk.chunk_id,
        sequence=number + 1)


@pytest.mark.parametrize('period,expected', [('2024 – 2030', '2024–2030'),
    (' 2024 — 2030 ', '2024-2030'), ('2025 / 2026', '2025/2026')])
def test_full_year_ranges_change_format_only(period, expected):
    raw = {'actions': [{'year': period, 'evidence_quote': period, 'policy_action': '177'}]}
    before = deepcopy(raw)
    normalized, changes = normalize_policy_response(raw, ChunkActionExtractionOutput)
    assert normalized['actions'][0] == {**raw['actions'][0], 'year': expected}
    assert raw == before and len(changes) == 1
    assert changes[0]['reason_code'] == 'YEAR_RANGE_FORMAT_NORMALIZED'


def saved_action(tmp_path):
    runtime = runtime_from_document(document(pages=2), 'Ethiopia')
    unit = runtime.snapshot.units[1]
    chunk = DocumentChunk(chunk_id='D001-C2', source_id='D001', primary_units=[unit],
        context_before=[runtime.snapshot.units[0]], context_after=[])
    payload = ActionAgent().run(chunk=chunk).model_dump(mode='json')
    payload['actions'][0]['year'] = '2024 – 2030'
    factory, _, _, parameters = make_factory(tmp_path, [FakeResponse(json.dumps(payload))])
    request = {'document_isolation': {'source_id': 'D001', 'chunk_id': chunk.chunk_id,
        'assigned_page_ids': chunk.primary_unit_ids},
        'context_before': [{'page_id': 'D001-P00001'}],
        'primary_units': [{'page_id': 'D001-P00002'}], 'context_after': []}
    call(factory, parameters, output_model=ChunkActionExtractionOutput,
        input_items=[{'role': 'user', 'content': [{'type': 'input_text', 'text': json.dumps(request)}]}],
        audit_context={'source_id': 'D001', 'pipeline_stage': 'actions',
            'page_ids': ['D001-P00002'], 'assigned_page_ids': ['D001-P00002']})
    path = next((tmp_path/'calls').glob('*.json'))
    receipt = read_json(path)
    receipt.update(status='failed', parsed_response=None, field_normalizations=[], error='Legacy year validation')
    atomic_json(path, receipt)
    return factory, path, receipt


def test_recovery_appends_only_complete_source_bound_pages_without_changing_old_outputs(tmp_path):
    factory, path, receipt = saved_action(tmp_path)
    old = {'chunk': {'chunk_id': 'OLD'}, 'output': {'untouched': 'original candidate order'}}
    previous = {'documents': [{'source_id': 'D001', 'status': 'partial',
        'expected_page_ids': ['D001-P00001', 'D001-P00002'],
        'processed_page_ids': ['D001-P00001'], 'outputs': [old], 'chunk_audit': [],
        'errors': [{'page_ids': ['D001-P00002'], 'error': 'year'}]}], 'partial': True}
    original = deepcopy(previous)
    before = path.read_bytes()
    recovered, changes = recover_screening('actions', previous, tmp_path, factory.settings, factory.profile['sha256'])
    row = recovered['documents'][0]
    assert row['status'] == 'complete' and row['processed_page_ids'] == row['expected_page_ids']
    assert row['outputs'][0] == old and len(row['outputs']) == 2
    assert len(changes) == 1 and changes[0]['new_api_calls'] == 0
    assert row['outputs'][1]['output']['actions'][0]['year'] == '2024–2030'
    assert not row['errors'] and row['resolved_historical_errors']
    assert previous == original and path.read_bytes() == before
    changed = read_json(tmp_path/receipt['input_file'])
    changed['logical']['instructions'] = 'tampered request'
    atomic_json(tmp_path/receipt['input_file'], changed)
    with pytest.raises(ValueError, match='request changed'):
        recover_screening('actions', previous, tmp_path, factory.settings, factory.profile['sha256'])


@pytest.mark.parametrize('defect', ['incomplete', 'missing_evidence', 'invalid_json'])
def test_year_repair_cannot_hide_substantive_or_incomplete_responses(tmp_path, defect):
    _, _, receipt = saved_action(tmp_path)
    raw = json.loads(receipt['response']['output_text'])
    if defect == 'incomplete':
        raw['completion'].update(processed_page_ids=[], failed_or_unresolved_page_ids=['D001-P00002'],
            completion_status='INCOMPLETE')
    elif defect == 'missing_evidence':
        del raw['actions'][0]['evidence_quote']
    receipt['response']['output_text'] = '{' if defect == 'invalid_json' else json.dumps(raw)
    assert parse_saved_response(receipt, ChunkActionExtractionOutput) is None


def test_incomplete_screening_blocks_paid_evidence_but_not_complete_document(context, monkeypatch):
    docs = [document(), document('D002')]
    previous = run_stages(docs, context, stages=('actions', 'targets'))
    previous['actions']['documents'][0]['processed_page_ids'] = []
    entered = []
    original = WorkflowPipeline._source_gate_candidates
    def spy(self, **kwargs):
        entered.append(kwargs['runtime'].record.source_id)
        return original(self, **kwargs)
    monkeypatch.setattr(WorkflowPipeline, '_source_gate_candidates', spy)
    result = Bridge().run('evidence', {'documents': docs, 'previous': previous}, context)
    assert entered == ['D002']
    assert result['documents'][0]['status'] == 'failed'
    assert 'Evidence checks deferred' in result['documents'][0]['error']
    assert result['documents'][1]['status'] == 'complete'


def test_table_audits_overlap_and_failed_page_preserves_siblings_and_progress(context, monkeypatch):
    runtime = runtime_from_document(document(pages=3), 'Ethiopia')
    for unit in runtime.snapshot.units:
        unit.metadata['table_image_primary'] = 'true'
    candidates = [candidate_for(runtime, i) for i in range(3)]
    barrier = threading.Barrier(3)
    entered = []
    def audit(factory, runtime, selected, logger, *, page_ids):
        assert len(page_ids) == 1 and len(selected) == 1
        entered.extend(page_ids)
        barrier.wait(timeout=5)
        if page_ids == {'D001-P00002'}:
            raise ValueError('One table failed')
    monkeypatch.setattr('policy_mapping_workflow.bridge.verify_visual_sources', audit)
    monkeypatch.setattr('policy_mapping_workflow.bridge.table_evidence_has_one_row', lambda *_: True)
    monkeypatch.setattr(FiveAgentPolicyMappingPipeline, '_source_gate_candidates',
        lambda self, **kw: (kw['actions'], kw['targets'], []))
    context['stage_dir'] = context['run_dir']/'evidence'
    scheduler = PageScheduler(max_workers=3)
    context['page_scheduler'] = scheduler
    try:
        WorkflowPipeline(context)._source_gate_candidates(runtime=runtime, actions=candidates,
            targets=[], action_origin_pages={}, target_origin_pages={}, explanation_prefix='test')
        progress = read_json(context['stage_dir']/'visual-progress.json')['documents']['D001']['pages']
        assert sorted(entered) == runtime.record.expected_page_ids and scheduler.peak_pages == 3
        assert [progress[key]['status'] for key in sorted(progress)] == ['complete', 'failed', 'complete']
        assert 'One table failed' in progress['D001-P00002']['error']
    finally:
        scheduler.close()


@pytest.mark.parametrize('confirmed', [True, False])
def test_visual_reuse_retains_acceptances_and_rejections_and_rejects_changed_inputs(tmp_path, confirmed):
    runtime = runtime_from_document(document(), 'Ethiopia')
    unit = runtime.snapshot.units[0]
    unit.metadata['table_image_primary'] = 'true'
    unit.image_path = tmp_path/'source.png'
    unit.image_path.write_bytes(b'original PDF page pixels')
    candidate = candidate_for(runtime)
    decision = {'candidate_id': candidate.candidate_id, 'confirmed': confirmed,
        'exact_quote_visible': confirmed, 'same_table_row_and_headings': True,
        'values_units_and_full_period_confirmed': True, 'explanation': 'Offline independent image audit'}
    factory, client, logger, parameters = make_factory(tmp_path,
        [FakeResponse(json.dumps({'decisions': [decision]}))])
    factory.settings['agents']['agent5'] = deepcopy(parameters)
    factory.settings['table_reader'] = {'enabled': True, **parameters}
    factory.profile['instructions']['adversarial_validation'] = 'Independent validation'
    unit.metadata.update(tables='[{"block_id":"TABLE"}]', table_image_sha256=digest(unit.image_path.read_bytes()),
        pdf_sha256=runtime.record.authoritative_pdf_sha256)
    factory.register_runtime(runtime)
    verify_visual_sources(factory, runtime, [candidate], logger)
    assert len(client.requests) == 1
    unit.metadata.pop('visual_evidence_proofs')
    assert restore_visual_sources(factory, runtime, [candidate], logger) == 1
    assert visual_proof(candidate, runtime.unit_lookup) is confirmed
    proof = json.loads(unit.metadata.pop('visual_evidence_proofs'))[0]
    assert proof['receipt']['new_api_calls'] == 0 and len(client.requests) == 1
    original_pdf = runtime.record.authoritative_pdf_sha256
    runtime.record.authoritative_pdf_sha256 = 'f' * 64
    assert restore_visual_sources(factory, runtime, [candidate], logger) == 0
    runtime.record.authoritative_pdf_sha256 = original_pdf
    candidate.policy_action += ' changed'
    assert restore_visual_sources(factory, runtime, [candidate], logger) == 0
    candidate.policy_action = candidate.policy_action.removesuffix(' changed')
    unit.image_path.write_bytes(b'changed pixels')
    assert restore_visual_sources(factory, runtime, [candidate], logger) == 0
    unit.image_path.write_bytes(b'original PDF page pixels')
    factory.settings['agents']['agent5']['reasoning_effort'] = 'low'
    assert restore_visual_sources(factory, runtime, [candidate], logger) == 0


def test_empty_non_table_page_gets_original_image_when_optional_images_are_disabled(tmp_path, context):
    pdf = tmp_path/'source.pdf'
    with fitz.open() as source:
        source.new_page()  # Blank pages still require a visible, honest screening input.
        source.save(pdf)
    doc = document(text='')
    doc.update(source_pdf_path=str(pdf), pdf_sha256=digest(pdf.read_bytes()))
    factory, client, _, _ = make_factory(tmp_path/'run')
    context.update(run_dir=tmp_path/'run', include_images=False, agent_factory=factory)
    runtime = _runtime_for_document(doc, context)
    unit = runtime.snapshot.units[0]
    assert unit.image_path.is_file() and unit.metadata['policy_image_required'] == 'true'
    prepared = factory._prepare_input([], {'page_ids': [unit.unit_id]})
    assert sum(part['type'] == 'input_image' for message in prepared for part in message['content']) == 1
    unit.image_path.write_bytes(b'changed original')
    with pytest.raises(ValueError, match='image changed'):
        factory._prepare_input([], {'page_ids': [unit.unit_id]})
    assert not client.requests


def test_stopped_queued_audit_is_marked_interrupted_without_starting(context, monkeypatch):
    runtime = runtime_from_document(document(), 'Ethiopia')
    runtime.snapshot.units[0].metadata['table_image_primary'] = 'true'
    context['stage_dir'] = context['run_dir']/'evidence'
    def cancelled():
        raise WorkflowStopped('User stopped')
    scheduler = PageScheduler(check_cancel=cancelled)
    context['page_scheduler'] = scheduler
    monkeypatch.setattr('policy_mapping_workflow.bridge.verify_visual_sources',
        lambda *a, **kw: pytest.fail('Audit started after stop'))
    try:
        with pytest.raises(WorkflowStopped):
            WorkflowPipeline(context)._source_gate_candidates(runtime=runtime,
                actions=[candidate_for(runtime)], targets=[], action_origin_pages={},
                target_origin_pages={}, explanation_prefix='test')
        progress = read_json(context['stage_dir']/'visual-progress.json')['documents']['D001']['pages']
        assert progress['D001-P00001']['status'] == 'interrupted'
    finally:
        scheduler.close()


def test_image_log_is_compact_and_full_request_remains_byte_exact(tmp_path):
    pixels = b'original source pixels' * 20000
    url = 'data:image/png;base64,' + base64.b64encode(pixels).decode()
    factory, client, logger, parameters = make_factory(tmp_path, [FakeResponse()])
    factory.settings['include_images'] = True
    call(factory, parameters, input_items=[{'role': 'user', 'content': [
        {'type': 'input_text', 'text': 'Exact source words 17.7'}, {'type': 'input_image', 'image_url': url}]}])
    record = read_json(next((tmp_path/'calls').glob('*.json')))
    request = read_json(tmp_path/record['input_file'])
    log_input = json.loads(logger.snapshot()['agent_io'][0]['structured_input_json'])
    reference = log_input[0]['content'][1]['image_url']
    assert request['logical']['input'][0]['content'][1]['image_url'] == url
    assert client.requests[0]['input'][0]['content'][1]['image_url'] == url
    assert log_input[0]['content'][0]['text'] == 'Exact source words 17.7'
    assert reference['image_sha256'] == digest(pixels)
    assert reference['request_sha256'] == digest(request)
    assert reference['request_file'] == record['input_file']
    assert reference['json_pointer'] == '/logical/input/0/content/1/image_url'
    assert (tmp_path/'logbook.jsonl').stat().st_size < len(url)/10
    assert 'data:image/png;base64,' not in (tmp_path/'logbook.jsonl').read_text()


@pytest.mark.parametrize('provider', ['openai', 'claude'])
def test_pdf_and_claude_binary_audit_fields_reference_original_request(provider):
    from policy_mapping_workflow.audit_inputs import compact_audit_payload
    pixels = b'full document PDF or page pixels'
    encoded = base64.b64encode(pixels).decode()
    raw = ({'body': {'input': [{'type': 'input_file', 'file_data': 'data:application/pdf;base64,'+encoded}]}}
        if provider == 'openai' else {'body': {'messages': [{'content': [{'type': 'image',
            'source': {'type': 'base64', 'media_type': 'image/png', 'data': encoded}}]}]}})
    original = deepcopy(raw)
    compact = compact_audit_payload(raw, 'requests/fixture.json', digest(raw))
    reference = (compact['body']['input'][0]['file_data'] if provider == 'openai'
                 else compact['body']['messages'][0]['content'][0]['source']['data'])
    assert reference['storage'] == 'full_request_file' and reference['request_sha256'] == digest(raw)
    kind = 'content' if provider == 'openai' else 'image'
    assert reference[kind+'_sha256'] == digest(pixels)
    assert raw == original


def test_essential_images_survive_mapping_and_omission_with_optional_images_disabled(tmp_path, context, monkeypatch):
    from policy_mapping_workflow.tests.test_bridge import Validator
    from schemas import OmissionAuditOutput, ZeroRowChallengeOutput
    source = tmp_path/'blank.pdf'
    with fitz.open() as pdf:
        pdf.new_page()
        pdf.save(source)
    doc = document(text='')
    doc.update(source_pdf_path=str(source), pdf_sha256=digest(source.read_bytes()))
    context['include_images'] = False
    observed = []
    old_audit = Validator.omission_audit
    old_zero = Validator.zero_row_challenge
    def audit(self, *, chunk, **kwargs):
        assert chunk.primary_units[0].image_path.is_file()
        observed.append('omission')
        return old_audit(self, chunk=chunk, **kwargs)
    def zero(self, *, chunk, **kwargs):
        assert chunk.primary_units[0].image_path.is_file()
        observed.append('zero')
        return old_zero(self, chunk=chunk, **kwargs)
    monkeypatch.setattr(Validator, 'omission_audit', audit)
    monkeypatch.setattr(Validator, 'zero_row_challenge', zero)
    result = run_stages([doc], context)
    assert not result['export']['partial'] and {'omission', 'zero'} <= set(observed)


@pytest.mark.parametrize('custom_cache', [None, '/private/tmp/user-selected-python-cache'])
def test_launcher_keeps_generated_python_cache_outside_cloud_project(monkeypatch, custom_cache):
    from policy_mapping_workflow import launch
    if custom_cache:
        monkeypatch.setenv('PYTHONPYCACHEPREFIX', custom_cache)
    else:
        monkeypatch.delenv('PYTHONPYCACHEPREFIX', raising=False)
    captured = {}
    monkeypatch.setattr(launch, 'healthy', lambda: False)
    def start(command, **kwargs):
        captured.update(command=command, **kwargs)
        return 0
    monkeypatch.setattr(launch.subprocess, 'call', start)
    assert launch.main() == 0
    cache = captured['env']['PYTHONPYCACHEPREFIX']
    if custom_cache:
        assert cache == custom_cache
    else:
        assert 'roadmap-workflow-python-cache' in cache and str(launch.ROOT) not in cache
    assert '--server.headless' in captured['command'] and 'false' in captured['command']
