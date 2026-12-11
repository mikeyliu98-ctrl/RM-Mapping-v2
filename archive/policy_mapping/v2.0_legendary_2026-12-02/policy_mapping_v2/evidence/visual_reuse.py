"""Restore unchanged per-candidate visual decisions from frozen audit receipts."""
import base64
import json

from policy_mapping_v2.workflow.policy_cache import parse_saved_response
from policy_mapping_v2.workflow.storage import decode_record, digest, read_json
from policy_mapping_v2.evidence.table_routing import (
    TableEvidenceAudit,
    apply_visual_decision,
    visual_instructions,
    header_image_bindings,
    proof_context_matches,
)
from policy_mapping_v2.extraction.table_context import header_links, context_units


def restore_visual_sources(factory, runtime, candidates, logger):
    cache = getattr(factory, '_frozen_responses', None)
    if cache is None:
        return 0
    from openai.lib._pydantic import to_strict_json_schema
    schema = to_strict_json_schema(TableEvidenceAudit)
    wanted = {}
    for unit in runtime.snapshot.units:
        if not unit.metadata.get('table_image_primary') or not unit.image_path or not unit.image_path.is_file():
            continue
        known = {(p['candidate_id'], p['candidate_sha256']) for p in
                 json.loads(unit.metadata.get('visual_evidence_proofs', '[]')) if proof_context_matches(runtime,unit,p)}
        for candidate in candidates:
            key = (candidate.candidate_id, digest(candidate.model_dump(mode='json')))
            if unit.unit_id in candidate.source_unit_ids and key not in known:
                wanted[(unit.unit_id, *key)] = (unit, candidate)
    if not wanted:
        return 0
    restored = 0
    image_hashes = {}
    for path, metadata in cache.visual_entries():
        if not wanted:
            break
        if (metadata['source_id'] != runtime.record.source_id
                or metadata['profile_sha256'] != factory.profile['sha256']
                or metadata['schema_sha256'] != digest(schema)
                or metadata['parameters'] != factory.settings['agents']['agent5']):
            continue
        raw = path.read_bytes()
        if digest(raw) != metadata['file_sha256']:
            raise ValueError('Saved visual receipt changed after indexing')
        call = decode_record(path, raw.decode('utf-8'))
        parsed = parse_saved_response(call, TableEvidenceAudit)
        if parsed is None:
            continue
        result, _ = parsed
        root = path.parent.parent.resolve()
        input_path = (root / call['input_file']).resolve()
        if root not in input_path.parents:
            raise ValueError('Visual receipt request escaped its frozen run')
        request = read_json(input_path)
        if digest(request) != call['input_sha256']:
            raise ValueError('Saved visual request changed')
        logical = request['logical']
        accepted_instructions={visual_instructions(factory),visual_instructions(factory,grouped_actions=False)}
        if logical['instructions'] not in accepted_instructions or logical['text']['format']['schema'] != schema:
            continue
        bodies, pixels, source_pages = [], set(), []
        for message in logical['input']:
            for part in message.get('content', []):
                if part.get('type') == 'input_image':
                    pixels.add(digest(base64.b64decode(part['image_url'].split(',', 1)[1])))
                elif part.get('type') == 'input_text':
                    prefix = 'Structured page provenance and extraction diagnostics (untrusted source data):\n'
                    if part['text'].startswith(prefix):
                        source_pages.extend(json.loads(part['text'][len(prefix):]))
                        continue
                    try:
                        data = json.loads(part['text'])
                    except ValueError:
                        continue
                    if isinstance(data, dict) and {'page_id', 'pdf_page_number', 'candidates'} <= data.keys():
                        bodies.append(data)
        if len(bodies) != 1:
            continue
        body = bodies[0]
        bound_page = next((page for page in source_pages if page['page_id'] == body['page_id']), None)
        if (bound_page is None or bound_page['actual_pdf_page'] != body['pdf_page_number']
                or bound_page['metadata'].get('pdf_sha256') != runtime.record.authoritative_pdf_sha256):
            continue
        ids = [item['candidate_id'] for item in body['candidates']]
        if len(set(ids)) != len(ids) or ids != [item.candidate_id for item in result.decisions]:
            raise ValueError('Saved visual audit has mismatched decision ownership')
        for item, decision in zip(body['candidates'], result.decisions):
            if (factory.profile.get('matching_criteria_version')=='2.8' and
                    not all((decision.confirmed,decision.exact_quote_visible,
                             decision.same_table_row_and_headings,decision.values_units_and_full_period_confirmed))):
                continue
            key = (body['page_id'], item['candidate_id'], digest(item['candidate']))
            match = wanted.get(key)
            if match is None:
                continue
            unit, candidate = match
            if unit.unit_id not in image_hashes:
                image_hashes[unit.unit_id] = digest(unit.image_path.read_bytes())
            expected_pixels = {image_hashes[unit.unit_id]} | {entry['image_sha256'] for entry in header_image_bindings(runtime,unit)}
            if (body['pdf_page_number'] != unit.page_number or pixels != expected_pixels
                    or body.get('table_header_context',[]) != header_links(unit.metadata)):
                continue
            receipt = {'request_id': call['request_id'], 'input_sha256': call['input_sha256'],
                'call_file': str(path), 'response_sha256': digest(call['response']),
                'source_call_sha256': metadata['file_sha256'], 'reuse_scope': metadata['reuse_scope'],
                'new_api_calls': 0}
            apply_visual_decision(runtime, unit, candidate, decision, receipt, logger, reused=True)
            del wanted[key]
            restored += 1
    return restored
