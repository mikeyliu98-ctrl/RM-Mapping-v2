import gzip
import json
from pathlib import Path

import pytest
from policy_mapping_v2.workflow.logbook import (
    DurableAuditLogger,
    iter_journal,
    read_audit_payload,
    read_audit_snapshot,
    compact_audit_result,
)
from policy_mapping_v2.workflow.storage import atomic_json, read_json, digest
from policy_mapping_v2.workflow import storage


def test_compact_json_round_trip_preserves_text_numbers_and_canonical_hash(tmp_path):
    data={'rows':[{'text':'መርሃ ግብር — 100 by 2030','value':100.05,'bbox':[1.25,2.5,30,40]} for _ in range(30)]}
    for suffix in ['.json','.json.gz']:
        path=tmp_path/('data'+suffix)
        atomic_json(path,data,sanitize=False)
        assert read_json(path)==data
        assert digest(read_json(path))==digest(data)
    assert (tmp_path/'data.json').stat().st_size < len(json.dumps(data,ensure_ascii=False,indent=2).encode())*.7
    assert (tmp_path/'data.json.gz').stat().st_size < (tmp_path/'data.json').stat().st_size*.2


def test_markdown_round_trip_preserves_types_exact_quotes_and_legacy_reads(tmp_path):
    from policy_mapping_v2.workflow.storage import atomic_record, markdown_preview, saved_records

    quote = 'የምርት ግብ\n```\n2024-01-02\n## Workflow data\n\n```yaml\nExample'
    data = {'text': quote, 'year': '2024', 'unit': 'yes', 'value': 17.7, 'blank': None,
            'confirmed': False, 'records': [{'quoted': '001'}]}
    legacy = tmp_path / 'output.json'
    atomic_json(legacy, data, sanitize=False)
    for path in ('output.md', 'compressed.md.gz'):
        output = atomic_record(tmp_path / path, data, body='# Stage output\n\nPDF p. 12')
        assert read_json(output) == data
    assert read_json(legacy) == data
    assert saved_records(tmp_path) == [tmp_path / 'output.md']
    assert markdown_preview((tmp_path / 'output.md').read_text()) == '# Stage output\n\nPDF p. 12'


@pytest.mark.parametrize("winerror", [5, 32, 33])
def test_atomic_write_retries_windows_replace_conflicts(tmp_path, monkeypatch, winerror):
    path = tmp_path / "progress.json"
    atomic_json(path, {"page": 1})
    replace = storage.os.replace
    source_names = []

    def temporarily_locked(source, target):
        source_names.append(source)
        assert read_json(path) == {"page": 1}
        if len(source_names) < 3:
            error = PermissionError("File temporarily locked")
            error.winerror = winerror
            raise error
        replace(source, target)

    monkeypatch.setattr(storage.os, "replace", temporarily_locked)
    delays = []
    monkeypatch.setattr(storage.time, "sleep", delays.append)
    atomic_json(path, {"page": 2})
    assert read_json(path) == {"page": 2}
    assert len(set(source_names)) == 1
    assert delays == [0.05, 0.1]
    assert not list(tmp_path.glob(".writing-*"))


@pytest.mark.parametrize("winerror, retries", [(5, 6), (None, 0)])
def test_atomic_write_keeps_existing_content_when_replace_fails(tmp_path, monkeypatch, winerror, retries):
    path = tmp_path / "state.bin"
    storage.atomic_bytes(path, b"old")

    def blocked(*_):
        error = PermissionError("Access is denied")
        error.winerror = winerror
        raise error

    delays = []
    monkeypatch.setattr(storage.os, "replace", blocked)
    monkeypatch.setattr(storage.time, "sleep", delays.append)
    with pytest.raises(PermissionError, match="Access is denied"):
        storage.atomic_bytes(path, b"new")
    assert len(delays) == retries
    assert path.read_bytes() == b"old"
    assert not list(tmp_path.glob(".writing-*"))


def test_repeated_audit_payload_stored_once_compressed_and_redacted(tmp_path):
    logger=DurableAuditLogger(run_id='test',directory=tmp_path)
    value={'text':'exact policy wording 100 litres by 2030 '*5000,'api_key':'secret'}
    for _ in range(3):logger.log_event(pipeline_stage='test',event_type='TEST',payload=value)
    references=[json.loads(row['payload']['payload_json']) for row in iter_journal(logger.journal_path) if row['family']=='events']
    assert len({ref['audit_payload_file'] for ref in references})==1
    assert references[0]['audit_payload_file'].endswith('.md.gz')
    restored=read_audit_payload(tmp_path,references[0])
    assert restored['text']==value['text'] and restored['api_key']=='[REDACTED]'
    assert references[0]['stored_bytes'] < references[0]['canonical_bytes']*.1
    assert len(list((tmp_path/'audit-payloads').glob('*')))==1
    assert logger.journal_path.stat().st_size < 5000


def test_candidate_state_history_survives_gzip_reopen_and_detects_tamper(tmp_path):
    state={'text':'exact wording 0 percent to 30 percent by 2030 '*1000}
    arguments=dict(candidate_id='A1',changed_by='test',pipeline_stage='test',change_type='updated')
    logger=DurableAuditLogger(run_id='test',directory=tmp_path)
    logger.log_candidate_transition(**arguments,state_after=state)
    logger=DurableAuditLogger.open(tmp_path,run_id='test')
    assert json.loads(logger._candidate_latest_json['A1'])==state
    logger.log_candidate_transition(**arguments,state_after={'text':'revised'})
    assert logger.candidate_history[0].state_after_json==logger.candidate_history[1].state_before_json
    reference=json.loads(logger.candidate_history[0].state_after_json)
    (tmp_path/reference['audit_payload_file']).write_bytes(b'corrupt')
    with pytest.raises(ValueError,match='payload changed'):
        read_audit_payload(tmp_path,reference)


def test_compact_snapshot_index_expands_to_exact_full_snapshot(tmp_path):
    logger=DurableAuditLogger(run_id='test',directory=tmp_path)
    for _ in range(5):logger.log_event(pipeline_stage='test',event_type='TEST',payload={'text':'source '*1000})
    logger.checkpoint()
    index=read_json(tmp_path/'audit-snapshot.md')
    assert index['schema_version']=='policy-audit-snapshot-ref-v1'
    assert (tmp_path/'audit-snapshot.md').stat().st_size < 2000
    assert read_audit_snapshot(tmp_path/'audit-snapshot.md')==logger.snapshot()
    assert read_audit_snapshot(tmp_path/'audit-snapshot.md.gz')==logger.snapshot()
    assert len([row for row in iter_journal(logger.journal_path) if row['family']=='events'])==5
    legacy=tmp_path/'old-snapshot.json'
    atomic_json(legacy,logger.snapshot(),sanitize=False)
    assert read_audit_snapshot(legacy)==logger.snapshot()


def test_export_removes_only_duplicate_audit_histories():
    audit={'events':[{'text':'payload '*1000} for _ in range(10)]}
    row={'wording':'Increase coverage to 30% by 2030','number':30}
    value={'system_audit_log':audit,'result':{'system_audit_log':audit,'policy_targets':[row],'audit_report':{'counts':{'targets':1}}}}
    reference={'journal_file':'logbook.jsonl','journal_sequence':10,'journal_tail_sha256':'x'}
    compact=compact_audit_result(value,reference)
    assert 'system_audit_log' not in compact and 'system_audit_log' not in compact['result']
    assert compact['system_audit_log_ref']==compact['result']['system_audit_log_ref']==reference
    assert compact['result']['policy_targets']==[row]
    assert compact['result']['audit_report']==value['result']['audit_report']
    assert len(json.dumps(compact)) < len(json.dumps(value))*.1
    assert value['system_audit_log']==audit  # Does not mutate the original in-memory audit.


def test_gzip_diagnostics_reuse_same_document_contract(tmp_path):
    from policy_mapping_v2.extraction.docling_stage import extract_document
    from policy_mapping_v2.tests.test_docling_stage import upload, options, Converter, raw_page
    doc=upload(tmp_path,pages=1)
    output=tmp_path/'extraction'
    extract_document(doc,output,options(),check_cancel=lambda:None,progress=lambda *a:None,converter=Converter())
    raw=output/'docling/page-00001.md.gz'
    assert read_json(raw)==raw_page()
    receipt=read_json(output/'pages/page-00001.receipt.md')
    assert 'docling/page-00001.md.gz' in receipt['assets']
    assert read_json(output/'assembled.md')['pages'][0]['blocks'][0]['text']==raw_page()['texts'][0]['text']



def test_repeated_run_summaries_do_not_copy_pricing_catalog_and_restore_exactly(tmp_path):
    logger=DurableAuditLogger(run_id='test',directory=tmp_path)
    pricing={'models':[{'model':'example','source':'full verified pricing '*1000}]}
    logger.update_run_summary(pricing_snapshot=pricing)
    for count in range(10):logger.update_run_summary(calls=count)
    rows=list(iter_journal(logger.journal_path))
    summaries=[row['payload'] for row in rows if row['family']=='run_summary']
    refs=[row['pricing_snapshot'] for row in summaries if 'pricing_snapshot' in row]
    assert len({ref['audit_payload_file'] for ref in refs})==1
    assert all(len(json.dumps(row))<1500 for row in summaries)
    reopened=DurableAuditLogger.open(tmp_path,run_id='test')
    assert reopened.snapshot()['run_summary']['pricing_snapshot']==pricing
    assert reopened.snapshot()['run_summary']['calls']==9
