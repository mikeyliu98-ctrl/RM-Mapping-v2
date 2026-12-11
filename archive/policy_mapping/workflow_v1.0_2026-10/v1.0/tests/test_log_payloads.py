import json
import pytest
from policy_mapping_workflow.logbook import DurableAuditLogger, iter_journal
from policy_mapping_workflow.storage import digest, file_digest


def test_large_payloads_are_preserved_once_and_redacted(tmp_path):
    logger = DurableAuditLogger(run_id='test', directory=tmp_path)
    payload = {'text': 'source wording ' * 5000, 'api_key': 'secret'}
    logger.log_event(pipeline_stage='test', event_type='TEST', payload=payload)
    row = list(iter_journal(logger.journal_path))[0]
    ref = json.loads(row['payload']['payload_json'])
    stored = json.loads((tmp_path / ref['audit_payload_file']).read_text())
    assert stored['text'] == payload['text']
    assert stored['api_key'] == '[REDACTED]'
    assert digest(stored) == ref['canonical_sha256']
    assert logger.journal_path.stat().st_size < 2000
    assert file_digest(logger.journal_path) == digest(logger.journal_path.read_bytes())


def test_candidate_state_continuity_survives_payload_references(tmp_path):
    logger = DurableAuditLogger(run_id='test', directory=tmp_path)
    state = {'text': 'policy wording ' * 4000}
    kwargs = dict(candidate_id='A1', changed_by='test', pipeline_stage='test', change_type='updated')
    logger.log_candidate_transition(**kwargs, state_after=state)
    logger = DurableAuditLogger.open(tmp_path, run_id='test')
    assert json.loads(logger._candidate_latest_json['A1']) == state
    logger.log_candidate_transition(**kwargs, state_after={'text': 'revised'})
    history = logger.candidate_history
    assert history[0].state_after_json == history[1].state_before_json
    logger.log_candidate_transition(**kwargs, state_after=state)
    logger.checkpoint()
    ref = json.loads(logger.candidate_history[-1].state_after_json)
    payload_path = tmp_path / ref['audit_payload_file']
    payload_path.write_text('{}')
    with pytest.raises(ValueError, match='payload changed'):
        DurableAuditLogger.open(tmp_path, run_id='test')
