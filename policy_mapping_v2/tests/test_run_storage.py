"""run-storage-2: smaller run folders with the same audit trail (offline, no API calls)."""

import base64
import gzip
import json
from pathlib import Path

import pytest

from policy_mapping_v2.workflow.logbook import (
    DurableAuditLogger,
    iter_journal,
    journal_path,
    read_audit_payload,
)
from policy_mapping_v2.workflow.retention import compact_finished_run, expand_finished_run
from policy_mapping_v2.workflow.storage import (
    BLOB_KEY,
    atomic_record,
    copy_record,
    digest,
    pack_blobs,
    read_json,
    record_blob_files,
    saved_path,
)

PNG = base64.b64encode(b'\x89PNG\r\n\x1a\n' + bytes(range(256)) * 200).decode('ascii')
RULES = 'Rule text that every request repeats. ' * 1000


def _request(page_text, image=PNG):
    logical = {'instructions': RULES, 'input': [{'role': 'user', 'content': [
        {'type': 'input_text', 'text': page_text},
        {'type': 'input_image', 'image_url': 'data:image/png;base64,' + image, 'detail': 'high'}]}]}
    return {'version': 'test', 'provider': 'openai', 'logical': logical, 'wire': logical}


def _save_request(run, name, request):
    path = run / 'requests' / name
    atomic_record(path, pack_blobs(request, run / 'blobs'), sanitize=False)
    return path


def test_request_images_and_rules_are_stored_once_and_restore_exactly(tmp_path):
    first, second = _request('Page 1 text'), _request('Page 2 text')
    paths = [_save_request(tmp_path, f'{index}.md.gz', request)
             for index, request in enumerate((first, second))]
    for path, request in zip(paths, (first, second)):
        restored = read_json(path)
        assert restored == request and digest(restored) == digest(request)
        # The wire payload is still written once (YAML anchor), not twice.
        assert gzip.decompress(path.read_bytes()).count(b'stored-blob:sha256:') == 2
    blobs = sorted(path.name for path in (tmp_path / 'blobs').iterdir())
    assert len(blobs) == 2 and any(name.endswith('.png') for name in blobs)
    image = next(path for path in (tmp_path / 'blobs').iterdir() if path.suffix == '.png')
    assert image.read_bytes() == base64.b64decode(PNG)  # a real, viewable page image
    assert sum(path.stat().st_size for path in paths) < 2000


def test_claude_base64_and_non_canonical_data_round_trip(tmp_path):
    odd = PNG[:-4] + '\n' + PNG[-4:]  # not canonical base64: must be kept as text
    request = {'wire': {'messages': [{'content': [
        {'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/png', 'data': PNG}},
        {'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/png', 'data': odd}},
        {'type': 'text', 'text': 'short'}]}]}}
    path = _save_request(tmp_path, 'claude.md.gz', request)
    assert read_json(path) == request
    names = sorted(p.name for p in record_blob_files(path))
    assert len(names) == 1 and names[0].endswith('.bin')  # the odd string stays inline


def test_changed_blob_is_detected(tmp_path):
    path = _save_request(tmp_path, 'r.md.gz', _request('text'))
    image = next(p for p in record_blob_files(path) if p.suffix == '.png')
    image.write_bytes(b'changed')
    with pytest.raises(ValueError, match='Stored blob changed'):
        read_json(path)


def test_copy_record_brings_its_blobs(tmp_path):
    source = _save_request(tmp_path / 'parent', 'r.md.gz', _request('text'))
    target = tmp_path / 'child/inputs/policy-recovery/requests/r.md.gz'
    copy_record(source, target)
    assert read_json(target) == read_json(source)
    assert len(list((target.parent.parent / 'blobs').iterdir())) == 2


def test_small_records_are_unchanged(tmp_path):
    value = {'call_id': 'C1', 'response': {'instructions': 'short'}}
    assert pack_blobs(value, tmp_path / 'blobs') == value and BLOB_KEY not in value
    assert not (tmp_path / 'blobs').exists()


def _agent_call(logger, response):
    return logger.log_agent_call(
        request_id='R1', attempt_number=1, status='SUCCEEDED', agent_number=1, agent_name='agent',
        operating_mode='test', pipeline_stage='actions', agent_rule_version='test', model_name='m',
        model_configuration={}, instructions='i', structured_input={}, raw_response=response,
        parsed_response={'ok': True}, validation_result={}, state_before=None, state_after=None)


def test_logbook_links_raw_reply_to_the_call_receipt_and_detects_changes(tmp_path):
    response = {'id': 'resp_1', 'instructions': RULES, 'output': [{'text': 'reply ' * 500}]}
    call_path = tmp_path / 'calls/R1-1.md'
    atomic_record(call_path, pack_blobs({'call_id': 'R1-1', 'response': response}, tmp_path / 'blobs'),
                  sanitize=False)
    assert read_json(call_path)['response'] == response
    logger = DurableAuditLogger(run_id='test', directory=tmp_path)
    logger.register_external_payload(response, call_path, 'response', root=tmp_path)
    _agent_call(logger, response)
    rows = [row for row in iter_journal(logger.journal_path) if row['family'] == 'agent_io']
    reference = json.loads(rows[0]['payload']['raw_response_json'])
    assert reference['audit_payload_file'] == 'calls/R1-1.md' and reference['audit_payload_field'] == 'response'
    assert reference['canonical_sha256'] == digest(response)
    assert read_audit_payload(tmp_path, reference) == response
    assert not list((tmp_path / 'audit-payloads').glob('*')) or all(
        read_json(path) != response for path in (tmp_path / 'audit-payloads').glob('*'))
    call_path.write_text(call_path.read_text().replace('resp_1', 'resp_2'))
    with pytest.raises(ValueError, match='payload changed'):
        read_audit_payload(tmp_path, reference)


def test_unregistered_or_different_reply_is_still_copied(tmp_path):
    response = {'id': 'resp_1', 'output': 'reply ' * 1000}
    call_path = atomic_record(tmp_path / 'calls/R1-1.md', {'response': {**response, 'id': 'other'}})
    logger = DurableAuditLogger(run_id='test', directory=tmp_path)
    logger.register_external_payload(response, call_path, 'response', root=tmp_path)  # differs: ignored
    _agent_call(logger, response)
    row = next(row for row in iter_journal(logger.journal_path) if row['family'] == 'agent_io')
    reference = json.loads(row['payload']['raw_response_json'])
    assert reference['audit_payload_file'].startswith('audit-payloads/')
    assert read_audit_payload(tmp_path, reference) == response


def test_finished_run_compaction_is_lossless_and_reversible(tmp_path):
    logger = DurableAuditLogger(run_id='test', directory=tmp_path)
    for index in range(20):
        logger.log_event(pipeline_stage='test', event_type='TEST', summary=f'event {index} ' * 50)
    checkpoint = atomic_record(tmp_path / 'checkpoints/exclusion-recovery/abc.md',
                               {'attempts': {'x': 'state ' * 2000}})
    originals = {path: path.read_bytes() for path in (checkpoint, tmp_path / 'logbook.md')}
    rows = list(iter_journal(journal_path(tmp_path)))
    report = compact_finished_run(tmp_path)
    assert report['files_compacted'] == 2 and not report['warnings']
    assert report['bytes_after'] < report['bytes_before'] / 5
    assert not checkpoint.exists() and not (tmp_path / 'logbook.md').exists()
    # Readers work on the compacted run without restoring it.
    assert journal_path(tmp_path).name == 'logbook.md.gz'
    assert list(iter_journal(journal_path(tmp_path))) == rows
    assert list(iter_journal(tmp_path / 'logbook.md')) == rows
    assert read_json(saved_path(checkpoint)) == read_json(checkpoint.with_name('abc.md.gz'))
    # Resuming restores the exact plain files and keeps the hash chain.
    assert expand_finished_run(tmp_path) == 2
    assert {path: path.read_bytes() for path in originals} == originals
    compact_finished_run(tmp_path)
    reopened = DurableAuditLogger.open(tmp_path, run_id='test')  # writing restores the journal itself
    reopened.log_event(pipeline_stage='test', event_type='AFTER', summary='resumed')
    assert (tmp_path / 'logbook.md').is_file() and not (tmp_path / 'logbook.md.gz').exists()
    assert len(list(iter_journal(tmp_path / 'logbook.md'))) == len(rows) + 1


def test_tampered_compacted_journal_is_detected(tmp_path):
    logger = DurableAuditLogger(run_id='test', directory=tmp_path)
    for index in range(5):
        logger.log_event(pipeline_stage='test', event_type='TEST', summary=f'event {index}')
    compact_finished_run(tmp_path)
    packed = tmp_path / 'logbook.md.gz'
    packed.write_bytes(gzip.compress(gzip.decompress(packed.read_bytes()).replace(b'event 3', b'event 9')))
    with pytest.raises(ValueError, match='integrity'):
        list(iter_journal(journal_path(tmp_path)))


def test_lean_run_finishes_compacted_and_resumes_from_its_checkpoints(tmp_path):
    from unittest.mock import patch
    from policy_mapping_v2.core.knowledge_loader import roadmap_by_number
    from policy_mapping_v2.workflow.controller import create_run, execute_run, load_run
    from policy_mapping_v2.workflow.policy_cache import FrozenPolicyResponses
    from policy_mapping_v2.tests.test_policy_export_integration import (
        OFFLINE_KEY, _recorder as recorder, offline_factory, synthetic_sources)

    roadmap = [roadmap_by_number()['0A']]
    with patch('policy_mapping_v2.core.orchestrator.retrieve_roadmap_options', lambda **kwargs: roadmap), \
            patch('policy_mapping_v2.core.agents.action_matching_agent.retrieve_roadmap_options', lambda **kwargs: roadmap), \
            patch('policy_mapping_v2.core.agents.target_matching_agent.retrieve_roadmap_options', lambda **kwargs: roadmap):
        run = create_run(synthetic_sources(tmp_path / 'source'), 'Test Country', {'profile': 'audited_v2_7'},
                         output_root=tmp_path / 'runs')
        completed = execute_run(run, {'openai': OFFLINE_KEY}, client_factory=offline_factory(recorder()))
        assert completed['status'] == 'completed'
        storage = completed['finished_run_storage']
        assert storage['files_compacted'] >= 1 and not storage['warnings']
        assert (Path(run) / 'logbook.md.gz').is_file() and not (Path(run) / 'logbook.md').exists()
        for path in (Path(run) / 'calls').glob('*.md'):
            call = read_json(path)
            assert digest(read_json(Path(run) / call['input_file'])) == call['input_sha256']
        FrozenPolicyResponses(run)  # reads the compacted journal and verifies every receipt link
        # A no-op continue leaves the finished run compacted.
        execute_run(run, {'openai': OFFLINE_KEY}, client_factory=offline_factory(recorder()))
        assert (Path(run) / 'logbook.md.gz').is_file() and not (Path(run) / 'logbook.md').exists()
        # Re-running the export restores the journal, extends its hash chain, then compacts again.
        before = len(list(iter_journal(journal_path(run))))
        again = execute_run(run, {'openai': OFFLINE_KEY}, stages=['export'],
                            client_factory=offline_factory(recorder()))
        assert again['status'] == 'completed' and load_run(run)['finished_run_storage']['files_compacted'] >= 1
        assert len(list(iter_journal(journal_path(run)))) > before
