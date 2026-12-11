"""Verify complete omission rounds against the durable hash-chained journal."""
import json
from pathlib import Path

from policy_mapping_v2.workflow.logbook import iter_journal
from policy_mapping_v2.workflow.storage import digest, read_json


def bound_omission_checkpoints(directory, documents, *, mapping_output_sha256):
    from policy_mapping_v2.workflow.bridge import load_mapping
    from policy_mapping_v2.core.schemas import OmissionAuditRecord, ChunkAuditRecord
    directory = Path(directory).resolve()
    result = {}
    attempts = set()
    for entry in iter_journal(directory/'logbook.jsonl'):
        event = entry.get('payload', {})
        if entry.get('family') != 'events' or event.get('pipeline_stage') != 'closure':
            continue
        event_type = event.get('event_type')
        if event_type == 'STAGE_STARTED':
            started = json.loads(event['payload_json'])
            if started.get('upstream', {}).get('mapping') == mapping_output_sha256:
                attempts.add(Path(started['directory']).resolve())
            continue
        if event_type != 'OMISSION_PASS_CHECKPOINT_SAVED':
            continue
        source_id = event.get('source_id')
        if source_id not in documents:
            continue
        binding = json.loads(event['payload_json'])
        path = (directory/binding['checkpoint']).resolve()
        if directory not in path.parents:
            raise ValueError('Omission checkpoint escaped its workflow')
        if attempts.isdisjoint(path.parents):
            continue
        if digest(path.read_bytes()) != binding['sha256']:
            raise ValueError('Omission checkpoint differs from its journal binding')
        data = read_json(path)
        mapping = load_mapping(data['mapping'])
        record, doc = mapping.extraction.runtime.record, documents[source_id]
        expected = [unit['unit_id'] for unit in doc['units']]
        if (record.source_id != source_id or record.authoritative_pdf_sha256 != doc['pdf_sha256']
                or record.normalized_text_sha256 != digest('\n\f\n'.join(u['text'] for u in doc['units']).encode())
                or record.expected_page_ids != expected
                or not record.action_coverage_complete or not record.target_coverage_complete
                or record.action_processed_page_ids != expected or record.target_processed_page_ids != expected):
            raise ValueError('Omission checkpoint belongs to different source content')
        candidates = [*mapping.extraction.actions, *mapping.extraction.targets]
        candidate_ids = [item.candidate_id for item in candidates]
        validation_ids = [item.candidate_id for item in mapping.mapping_validations]
        if (len(set(candidate_ids)) != len(candidate_ids) or len(validation_ids) != len(candidate_ids)
                or set(validation_ids) != set(candidate_ids)):
            raise ValueError('Omission checkpoint contains unadjudicated candidates')
        audits = [OmissionAuditRecord.model_validate(item) for item in data['omission_audits']]
        scopes = data.get('page_scopes', [expected for _ in audits])
        if len(scopes) != len(audits) or not scopes or scopes[0] != expected:
            raise ValueError('Omission checkpoint does not prove an initial full page pass')
        for audit, scope in zip(audits, scopes, strict=True):
            if (audit.source_id != source_id or not audit.challenge_complete or not scope
                    or scope != [page for page in expected if page in scope] or audit.processed_page_ids != scope):
                raise ValueError('Omission checkpoint does not prove its declared page scope')
        if data['complete'] and scopes[-1] != expected:
            raise ValueError('A focused omission follow-up cannot prove full-document closure')
        if (not audits or audits[-1].pass_number != data['pass_number']
                or data['pass_number'] != binding['pass_number']
                or record.omission_audit_passes != data['pass_number']):
            raise ValueError('Omission checkpoint pass number differs from its journal')
        for item in data['chunk_audit']:
            ChunkAuditRecord.model_validate(item)
        # Journal order also handles an explicit rerun with fresh pass numbering.
        result[source_id] = {'path': str(path), 'sha256': binding['sha256'], 'data': data}
    return result


def omission_resume_seed(data):
    return {key: data[key] for key in ('pass_number', 'omission_audits', 'chunk_audit', 'page_scopes', 'complete',
                                      'closure_mode', 'restored_stage6_candidate_ids')
            if key in data}
