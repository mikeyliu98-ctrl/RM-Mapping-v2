"""Reuse only exact, frozen policy requests with independently reparsed responses."""
import json
from pathlib import Path
import threading

from policy_mapping_v2.workflow.storage import decode_record, saved_path, saved_records, digest, read_json
from policy_mapping_v2.workflow.response_normalization import normalize_policy_response

RECOVERABLE_SCHEMAS = {'MappingShortlistRevalidationOutput', 'ChunkActionExtractionOutput', 'ChunkTargetExtractionOutput'}
RESUMABLE_AUDITS = {'agent_5_omission_audit', 'table_visual_source_audit', 'agent_5_mapping_validation',
                    'agent_5_final_conflict_arbitration', 'prose_quote_recovery', 'prose_visual_source_audit',
                    'legislative_reporting_review', 'legislative_numbered_measure_review', 'prose_action_wording_recovery'}


def parse_saved_response(call, output_model):
    """Reparse original provider bytes; only explicit mechanical repairs recover failures."""
    response = call.get('response') or {}
    if response.get('status', 'completed') != 'completed':
        return None
    text = response.get('output_text') or ''.join(
        part.get('text', '') for item in response.get('output', [])
        for part in (item.get('content') or []) if part.get('type') == 'output_text')
    try:
        if call['provider'] == 'claude':
            text = json.loads(text)['response_json']
        values, changes = normalize_policy_response(json.loads(text), output_model)
        parsed = output_model.model_validate(values)
    except (ValueError, KeyError, TypeError):
        if call['status'] == 'failed':
            return None
        raise
    saved = {**call}
    if call['status'] == 'failed':
        codes = {item.get('reason_code') for item in changes}
        if (call.get('schema_name') not in RECOVERABLE_SCHEMAS or call.get('parsed_response') is not None
                or not codes.intersection({'YEAR_RANGE_FORMAT_NORMALIZED', 'EXCLUDED_LINKAGE_CLEARED'})):
            return None
        saved.update(parsed_response=parsed.model_dump(mode='json'), field_normalizations=changes,
            recovery_kind='completed_response_with_year_range_format_repair' if 'YEAR_RANGE_FORMAT_NORMALIZED' in codes
                else 'completed_rejection_with_stale_linkage')
    elif call['status'] != 'succeeded':
        return None
    elif parsed.model_dump(mode='json') != call['parsed_response']:
        raise ValueError('Frozen parsed policy response differs from its provider response')
    completion = getattr(parsed, 'completion', None)
    if completion and (completion.completion_status.value != 'COMPLETE'
            or completion.failed_or_unresolved_page_ids
            or completion.processed_page_ids != completion.assigned_page_ids):
        return None
    if getattr(parsed, 'challenge_complete', True) is False:
        return None
    return parsed, saved



class FrozenPolicyResponses:
    def __init__(self, run_dir):
        self.entries = {}
        self.omission_entries = {}
        self._identities = {}
        self._lock = threading.RLock()
        run_dir = Path(run_dir)
        self._restore_audits(run_dir)
        root = run_dir / 'inputs/policy-recovery'
        configuration = saved_path(run_dir / 'configuration.json')
        # Recovery inputs must be part of the run's frozen configuration/files.
        if not configuration.is_file() or not read_json(configuration).get('policy_recovery'):
            return
        for path in saved_records(root, 'calls/*.json', recursive=True):
            self.remember(path, scope='frozen')

    def _restore_audits(self, run_dir):
        """Index successful audits from earlier attempts in this same run."""
        from policy_mapping_v2.workflow.logbook import iter_journal, read_audit_payload

        def logged_digest(value):
            payload = json.loads(value)
            if isinstance(payload, dict) and 'audit_payload_file' in payload:
                return payload['canonical_sha256']
            return digest(payload)

        for entry in iter_journal(run_dir / 'logbook.jsonl'):
            if entry['family'] != 'agent_io':
                continue
            event = entry['payload']
            if event['pipeline_stage'] not in RESUMABLE_AUDITS or event['status'] != 'SUCCEEDED':
                continue
            call_id = f"{event['request_id']}-{event['attempt_number']}"
            if Path(call_id).name != call_id:
                raise ValueError('Invalid saved audit call ID')
            path = saved_path(run_dir / 'calls' / (call_id + '.json'))
            if not path.is_file():
                continue
            call = read_json(path)
            validation = json.loads(event['validation_result_json'])
            if 'audit_payload_file' in validation:
                validation = read_audit_payload(run_dir, validation)
            settings = json.loads(event['model_configuration_json'])
            identity = {'call_id': call_id, 'status': 'succeeded', 'stage': event['pipeline_stage'],
                        'source_id': event['source_id'], 'page_ids': json.loads(event['page_ids_json']),
                        'input_file': validation['request_file']}
            parameters = {**call['parameters'], 'schema_sha256': call['schema_sha256'],
                          'profile_sha256': call['profile_sha256']}
            if (any(call.get(key) != value for key, value in identity.items())
                    or any(settings.get(key) != value for key, value in parameters.items())
                    or digest(call['response']) != logged_digest(event['raw_response_json'])
                    or digest(call['parsed_response']) != logged_digest(event['parsed_response_json'])):
                raise ValueError(f'Saved audit receipt differs from the logbook: {call_id}')
            self.remember(path)

    def remember(self, path, *, scope='same_run'):
        """Index metadata only; large provider/image payloads stay on disk."""
        path = Path(path)
        raw = path.read_bytes()
        call = decode_record(path, raw.decode('utf-8'))
        if not (call.get('status') == 'succeeded' or (scope == 'frozen'
                and call.get('status') == 'failed' and call.get('response')
                and call.get('schema_name') in RECOVERABLE_SCHEMAS)):
            return
        file_hash = digest(raw)
        with self._lock:
            old = self._identities.get(call['call_id'])
            if old is not None:
                if old != file_hash:
                    raise ValueError('Conflicting copies of the same policy response receipt')
                return
            self._identities[call['call_id']] = file_hash
            metadata = {key: call.get(key) for key in ('call_id', 'completed_at', 'schema_sha256',
                'profile_sha256', 'parameters', 'schema_name', 'source_id')}
            metadata.update(file_sha256=file_hash, reuse_scope=scope)
            if scope=='frozen' and call.get('schema_name')=='OmissionAuditOutput' and call.get('status')=='succeeded':
                self.omission_entries.setdefault((call.get('source_id'),tuple(call.get('page_ids',[]))),[]).append((path,metadata))
            entries = self.entries.setdefault(call['input_sha256'], [])
            entries.append((path, metadata))
            entries.sort(key=lambda item: (item[1].get('completed_at', ''), item[1]['call_id']), reverse=True)

    def lookup_broader_omission(self,request,schema,profile_sha256,parameters,output_model,source_id,page_ids):
        if output_model.__name__!='OmissionAuditOutput':return None
        from policy_mapping_v2.closure.omission_context import broader_review_matches
        for path,metadata in self.omission_entries.get((source_id,tuple(page_ids)),[]):
            if (metadata.get('schema_sha256')!=digest(schema) or metadata.get('profile_sha256')!=profile_sha256
                    or metadata.get('parameters')!=parameters):continue
            raw=path.read_bytes()
            if digest(raw)!=metadata['file_sha256']:raise ValueError('Frozen omission response changed')
            call=decode_record(path, raw.decode('utf-8'));root=path.parent.parent.resolve();source=(root/call['input_file']).resolve()
            if root not in source.parents:raise ValueError('Frozen omission request escaped its receipt root')
            old=read_json(source)
            if digest(old)!=call['input_sha256']:raise ValueError('Frozen omission request changed')
            try: equivalent=broader_review_matches(old,request)
            except (ValueError,KeyError,TypeError,AttributeError):equivalent=False
            if not equivalent:continue
            result=parse_saved_response(call,output_model)
            if result is not None:
                parsed,saved=result
                return parsed,path,{**saved,'reuse_scope':'frozen_broader_omission_review',
                    'recovery_kind':'complete_source_review_with_identical_facts_and_broader_evidence',
                    'derived_request_sha256':digest(request)}
        return None

    def lookup(self, request, schema, profile_sha256, parameters, output_model):
        fingerprint = digest(request)
        with self._lock:
            entries = list(self.entries.get(fingerprint, []))
        for path, metadata in entries:
            if (metadata.get('schema_sha256') != digest(schema) or
                    metadata.get('profile_sha256') != profile_sha256 or metadata.get('parameters') != parameters):
                continue
            raw = path.read_bytes()
            if digest(raw) != metadata['file_sha256']:
                raise ValueError('Policy response receipt changed after indexing')
            call = decode_record(path, raw.decode('utf-8'))
            root = path.parent.parent.resolve()
            source = (root / call['input_file']).resolve()
            if root not in source.parents or read_json(source) != request:
                raise ValueError('Frozen policy request differs from its response binding')
            result = parse_saved_response(call, output_model)
            if result is not None:
                parsed, saved = result
                return parsed, path, {**saved, 'reuse_scope': metadata['reuse_scope']}
        return None

    def visual_entries(self):
        with self._lock:
            return sorted([entry for entries in self.entries.values() for entry in entries
                if entry[1].get('schema_name') == 'TableEvidenceAudit'],
                key=lambda entry: entry[1].get('completed_at', ''), reverse=True)
