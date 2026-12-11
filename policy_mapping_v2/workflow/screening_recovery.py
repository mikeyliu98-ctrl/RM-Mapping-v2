"""Recover missing screening pages from complete, source-bound saved responses."""
from copy import deepcopy
import json

from policy_mapping_v2.core.schemas import (
    ChunkActionExtractionOutput,
    ChunkTargetExtractionOutput,
    ChunkAuditRecord,
)
from policy_mapping_v2.workflow.policy_cache import parse_saved_response
from policy_mapping_v2.workflow.storage import saved_records, digest, read_json


def recover_screening(stage, output, receipt_root, settings, profile_sha256):
    from openai.lib._pydantic import to_strict_json_schema
    model = ChunkActionExtractionOutput if stage == 'actions' else ChunkTargetExtractionOutput
    schema_hash = digest(to_strict_json_schema(model))
    recovered = []
    result = deepcopy(output)
    rows = {row['source_id']: row for row in result['documents']}
    receipts = []
    for path in saved_records(receipt_root, 'calls/*.json', recursive=True):
        call = read_json(path)
        if (call.get('schema_name') == model.__name__ and call.get('source_id') in rows
                and call.get('profile_sha256') == profile_sha256 and call.get('schema_sha256') == schema_hash):
            receipts.append((path, call))
    for path, call in sorted(receipts, key=lambda item: item[1].get('completed_at', ''), reverse=True):
        row = rows[call['source_id']]
        expected = row['expected_page_ids']
        pages = call.get('page_ids', [])
        # Focused retries are retained verbatim, with no projected or fabricated
        # completion receipt, and original candidate IDs stay stable on resume.
        if len(pages) != 1 or pages[0] not in expected or pages[0] in row['processed_page_ids']:
            continue
        agent = 'agent1' if stage == 'actions' else 'agent2'
        parameters = (settings['table_reader'] if call.get('input_route') == 'table_source_images'
                      else settings['agents'][agent])
        parameters = {key: value for key, value in parameters.items() if key != 'enabled'}
        if call.get('parameters') != parameters:
            continue
        parsed = parse_saved_response(call, model)
        if parsed is None:
            continue
        typed, repaired = parsed
        if typed.completion.assigned_page_ids != pages:
            raise ValueError('Saved screening response has foreign assigned-page ownership')
        root = path.parent.parent.resolve()
        input_path = (root / call['input_file']).resolve()
        if root not in input_path.parents:
            raise ValueError('Screening receipt request escaped its frozen run')
        request = read_json(input_path)
        if digest(request) != call['input_sha256']:
            raise ValueError('Saved screening request changed')
        payloads = []
        for message in request['logical']['input']:
            for part in message.get('content', []):
                if part.get('type') != 'input_text':
                    continue
                try:
                    data = json.loads(part['text'])
                except ValueError:
                    continue
                if isinstance(data, dict) and 'document_isolation' in data:
                    payloads.append(data)
        if len(payloads) != 1:
            raise ValueError('Saved screening request lacks unique source isolation')
        payload = payloads[0]
        isolation = payload['document_isolation']
        if (isolation['source_id'] != row['source_id'] or isolation['assigned_page_ids'] != pages
                or isolation['chunk_id'] != typed.completion.chunk_id
                or [unit['page_id'] for unit in payload['primary_units']] != pages):
            raise ValueError('Saved screening request/response ownership differs')
        before = [unit['page_id'] for unit in payload['context_before']]
        after = [unit['page_id'] for unit in payload['context_after']]
        if not set(before + after + pages).issubset(expected):
            raise ValueError('Saved screening context contains foreign pages')
        audit = next((item for item in row['chunk_audit'] if item['chunk_id'] == isolation['chunk_id']), {})
        chunk = {'chunk_id': isolation['chunk_id'], 'source_id': row['source_id'],
            'primary_unit_ids': pages, 'context_before_ids': before, 'context_after_ids': after,
            'split_depth': audit.get('split_depth', 1)}
        provenance = {'source_call': str(path), 'source_call_sha256': digest(path.read_bytes()),
            'input_sha256': call['input_sha256'], 'request_id': call['request_id'],
            'field_normalizations': repaired.get('field_normalizations', []), 'new_api_calls': 0}
        row['outputs'].append({'chunk': chunk, 'output': typed.model_dump(mode='json'),
            'completion_status': 'COMPLETE', 'recovered_from_saved_response': provenance})
        row['processed_page_ids'].extend(pages)
        row['chunk_audit'].append(ChunkAuditRecord(source_id=row['source_id'], chunk_id=chunk['chunk_id'],
            stage=f'recovered_{stage}', primary_unit_ids=pages, context_unit_ids=before + after,
            status='complete', attempts=call['attempt'], split_depth=chunk['split_depth']).model_dump(mode='json'))
        recovered.append({'stage': stage, 'source_id': row['source_id'], 'page_ids': pages, **provenance})
    for row in rows.values():
        expected = row['expected_page_ids']
        done = set(row['processed_page_ids'])
        row['processed_page_ids'] = [page for page in expected if page in done]
        retained, resolved = [], []
        for error in row.get('errors', []):
            (resolved if set(error['page_ids']).issubset(done) else retained).append(error)
        row['errors'] = retained
        if resolved:
            row.setdefault('resolved_historical_errors', []).extend(resolved)
        row['status'] = 'complete' if row['processed_page_ids'] == expected else 'partial'
    result['partial'] = any(row['status'] != 'complete' or row.get('upstream_content_partial')
                            for row in rows.values())
    result['summary'] = {'documents': len(rows), 'completed': sum(row['status'] == 'complete' for row in rows.values()),
        'partial': sum(row['status'] == 'partial' for row in rows.values()), 'failed': 0}
    return result, recovered
