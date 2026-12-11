"""Readable, deterministic views of saved workflow stage checkpoints."""

import json
import logging
import os
from pathlib import Path
import re
from urllib.parse import quote

from policy_mapping_v2.workflow.storage import (
    RECORD_MARKER,
    atomic_bytes,
    atomic_record,
    read_json,
    saved_path,
)


LOG = logging.getLogger(__name__)


def _owned(root, value):
    if not value:
        return None
    path = (root / value).resolve()
    return path if root in path.parents else None


def _attempt_directory(root, stage_id, state):
    attempts = state.get('attempts', [])
    if attempts:
        return _owned(root, attempts[-1]['directory'])
    if stage_id == 'pdf' and state.get('reused_saved_extraction'):
        return root / 'stages/pdf/reused-extraction'
    return None


def _text(value):
    return re.sub(r'([\\`*_<>\[\]&|])', r'\\\1', ' '.join(str(value).split()))


def _literal(lines, value):
    if not value:
        return
    width = max((len(match) for match in re.findall(r'`+', value)), default=0)
    fence = '`' * max(3, width + 1)
    lines.extend(['', fence + 'text', value, fence, ''])


def _fields(lines, record, omit=()):
    for key, value in record.items():
        if key in omit or value in (None, '', [], {}):
            continue
        label = key.replace('_', ' ').capitalize()
        if key == 'evidence_quote':
            lines.extend(['', '**Source quote**'])
            _literal(lines, value)
        elif isinstance(value, dict):
            lines.extend(['', f'**{label}**', ''])
            _fields(lines, value)
        elif isinstance(value, list) and isinstance(value[0], dict):
            for item in value:
                lines.extend(['', f'**{label}**', ''])
                _fields(lines, item)
        else:
            displayed = ', '.join(map(str, value)) if isinstance(value, list) else value
            lines.append(f'- **{label}** · {_text(displayed)}')


def _link(lines, root, directory, value, label):
    path = _owned(root, value)
    if path and path.is_file():
        relative = Path(os.path.relpath(path, directory)).as_posix()
        lines.extend([f'[{label}]({quote(relative)})', ''])


def _records(lines, title, rows):
    lines.extend(['', f'### {title} ({len(rows)})', ''])
    for index, row in enumerate(rows, 1):
        headline = next((row[key] for key in ('policy_action', 'target_description', 'candidate_id',
                                             'rejection_code', 'name', 'source_id') if row.get(key)), 'Record')
        lines.extend([f'#### {index}. {_text(headline)}', ''])
        _fields(lines, row, omit=('policy_action', 'target_description'))
        lines.append('')


def _pdf_table(lines, table):
    columns = table['column_count']
    if not columns:
        return
    cells = {(cell['row'], cell['column']): cell for cell in table['cells']}
    lines.extend(['', '| ' + ' | '.join(f'Column {col + 1}' for col in range(columns)) + ' |',
                  '| ' + ' | '.join(['---'] * columns) + ' |'])
    for row in range(table['row_count']):
        values = []
        for col in range(columns):
            cell = cells.get((row, col))
            text = _text(cell['text']) if cell else ''
            if cell and (cell['row_span'] > 1 or cell['column_span'] > 1):
                text += f' *(spans {cell["row_span"]} rows × {cell["column_span"]} columns)*'
            values.append(text)
        lines.append('| ' + ' | '.join(values) + ' |')
    lines.append('')


def _pdf(lines, doc, root, directory):
    content = _owned(root, doc.get('assembled_path') or doc.get('content_path'))
    _fields(lines, doc, omit=('artifact_hashes', 'assembled_path', 'pages', 'units', 'source_pdf_path',
                              'content_path', 'provenance_path'))
    if content and content.is_file():
        lines.append('')
        markdown = content.with_suffix('.md')
        if markdown.is_file():
            _link(lines, root, directory, markdown, 'Full extracted content in Markdown, with tables and source images')
        elif content.suffix == '.json':
            _link(lines, root, directory, content, 'Original structured PDF content')
        for page in read_json(content).get('pages', []):
            lines.extend(['', f'### PDF page {page["pdf_page_number"]}', ''])
            _fields(lines, {key: page.get(key) for key in ('printed_page_label', 'status', 'uncertainty_notes')})
            blocks = page.get('blocks', [])
            image_refs = dict.fromkeys(block['source_image_ref'] for block in blocks if block.get('source_image_ref'))
            for index, source in enumerate(image_refs, 1):
                lines.append('')
                _link(lines, root, directory, content.parent / source, f'Source image {index}')
            for block in blocks:
                lines.extend(['', f'#### {_text(block["block_type"])} · {_text(block["block_id"])}', ''])
                if block.get('table'):
                    _pdf_table(lines, block['table'])
                else:
                    _literal(lines, block.get('text'))
                _fields(lines, {key: block.get(key) for key in ('extraction_method', 'uncertainty_notes',
                                                                'visual_extraction_notes')})
    pages = doc.get('pages', {})
    if isinstance(pages, dict) and pages:
        lines.extend(['', '### Page preparation and extraction', ''])
        for page, record in sorted(pages.items(), key=lambda item: int(item[0])):
            values = [record.get(key) for key in ('preparation', 'final', 'message')]
            lines.append(f'- PDF page {page} · ' + ' · '.join(_text(value) for value in values if value))


def _import(lines, doc, root, directory):
    _fields(lines, doc, omit=('units', 'content_path', 'source_pdf_path', 'provenance_path'))
    lines.append('')
    _link(lines, root, directory, doc.get('source_pdf_path'), 'Original PDF')
    _link(lines, root, directory, doc.get('provenance_path'), 'Source provenance')
    for unit in doc.get('units', []):
        lines.extend([f'### PDF page {unit["page_number"]} · {_text(unit["unit_id"])}', ''])
        metadata = unit.get('metadata', {})
        _fields(lines, {key: metadata.get(key) for key in (
            'printed_page_label', 'extraction_status', 'extraction_warnings', 'visual_evidence_required')})
        _link(lines, root, directory, unit.get('image_path'), 'Source page image')
        _literal(lines, unit.get('text'))


def _screening(lines, doc, stage_id):
    assigned = doc.get('expected_page_ids', [])
    processed = set(doc.get('processed_page_ids', []))
    missing = [page for page in assigned if page not in processed]
    lines.extend([f'**Page coverage** · {len(processed)}/{len(assigned)}', ''])
    _fields(lines, {'unresolved_pages': missing})
    label = 'Action candidates' if stage_id == 'actions' else 'Target candidates'
    outputs = doc.get('outputs', [])
    count = sum(len(chunk.get('output', {}).get(stage_id, [])) for chunk in outputs)
    lines.extend([f'**{label}** · {count}', ''])
    for chunk in outputs:
        info = chunk.get('chunk', {})
        payload = chunk.get('output', {})
        lines.extend([f'### Chunk {_text(info.get("chunk_id", ""))}', ''])
        _fields(lines, payload.get('completion', {}))
        _records(lines, label, payload.get(stage_id, []))
        _records(lines, 'Screening rejections', payload.get('rejected_candidates', []))


def _mapping(lines, mapping):
    extraction = mapping.get('extraction', {})
    candidates = {row['candidate_id']: row for key in ('actions', 'targets') for row in extraction.get(key, [])}
    matches = {row['candidate_id']: row for key in ('action_matches', 'target_matches') for row in mapping.get(key, [])}
    validations = {row['candidate_id']: row for row in mapping.get('mapping_validations', [])}
    clause_context = {}
    for unit in extraction.get('runtime', {}).get('units', []):
        clause_context.update(json.loads(unit.get('metadata', {}).get('legislative_candidate_contexts', '{}')))
    lines.extend([f'**Included action rows** · {len(mapping.get("action_rows", []))}', '',
                  f'**Included target rows** · {len(mapping.get("target_rows", []))}', '', '### Candidate decisions', ''])
    for candidate_id in dict.fromkeys([*candidates, *matches, *validations]):
        row = candidates.get(candidate_id, {})
        headline = row.get('policy_action') or row.get('target_description') or ''
        lines.extend([f'#### {_text(candidate_id)} · {_text(headline)}', ''])
        _fields(lines, {key: row.get(key) for key in ('page_or_section', 'source_unit_ids', 'target', 'evidence_quote')})
        if context := clause_context.get(candidate_id):
            _fields(lines, {key: context.get(key) for key in ('clause', 'governing_page_id', 'governing_text', 'definitions')})
        for title, decisions in (('Initial Roadmap match', matches), ('Precision validation', validations)):
            if candidate_id in decisions:
                if 'OPERATIVE_STATUS_UNVERIFIED' in decisions[candidate_id].get('error_codes', []):
                    title = 'Operative-source gate'
                lines.extend(['', f'**{title}**', ''])
                _fields(lines, decisions[candidate_id], omit=('candidate_id', 'evaluated_options'))
                for option in decisions[candidate_id].get('evaluated_options', []):
                    code = _text(option.get('roadmap_action_number', ''))
                    assessment = _text(option.get('assessment', ''))
                    failures = ', '.join(option.get('failure_codes', []))
                    lines.append(f'- **Assessed option {code}** · {assessment}' + (f' · {_text(failures)}' if failures else ''))
        lines.append('')


def _closure(lines, doc):
    for audit in doc.get('omission_audits', []):
        lines.extend([f'### Omission pass {audit["pass_number"]}', '',
                      f'**Pages screened** · {len(audit.get("processed_page_ids", []))}', ''])
        _fields(lines, audit, omit=('pass_number', 'source_id', 'processed_page_ids', 'audit_explanation'))
        _literal(lines, audit.get('audit_explanation'))
    mapping = doc.get('mapping') or doc.get('partial_mapping') or {}
    record = mapping.get('extraction', {}).get('runtime', {}).get('record', {})
    _fields(lines, {key: record.get(key) for key in ('omission_audit_complete', 'zero_row_challenge_complete',
                                                    'final_disposition', 'failure_reason')})
    _records(lines, 'Action rows after omission checks', mapping.get('action_rows', []))
    _records(lines, 'Target rows after omission checks', mapping.get('target_rows', []))


def _export(lines, output, root, directory):
    result = output.get('result', {})
    audit = result.get('audit_report', {})
    _fields(lines, {'complete_export': output.get('complete_export'), 'partial_reason': audit.get('partial_reason')})
    lines.append('')
    artifacts = output.get('artifacts', {})
    if isinstance(artifacts, dict):
        _link(lines, root, directory, artifacts.get('workbook'), 'Analytical Excel workbook')
    _records(lines, 'Exported policy actions', result.get('policy_actions', []))
    _records(lines, 'Exported policy targets', result.get('policy_targets', []))
    _records(lines, 'Document coverage', audit.get('coverage', []))
    _records(lines, 'Reconciliation checks', audit.get('reconciliation_assertions', []))


def stage_markdown(root, directory, stage, state, output):
    """Render the readable part of a workflow checkpoint."""
    stage_id = stage['id']
    lines = [f'# {stage["label"]}', '', f'**Status** · {_text(state["status"].replace("_", " "))}', '']
    _fields(lines, {'attempt': state.get('current_attempt'), 'stage_message': state.get('last_error')})
    _fields(lines, output.get('summary', {}))
    if stage_id == 'export':
        _export(lines, output, root, directory)
    documents = output.get('documents', [])
    if stage_id == 'pdf' and state.get('reused_saved_extraction'):
        lines.extend(['', 'This run used previously extracted PDF content.', ''])
        imported = saved_path(root / 'stages/import/attempt-0001/output.json')
        if not documents and imported.is_file():
            documents = read_json(imported).get('documents', [])
    for doc in documents:
        if not isinstance(doc, dict):
            continue
        lines.extend(['', f'## {_text(doc.get("source_id", ""))} · {_text(doc.get("filename", ""))}', ''])
        _fields(lines, {key: doc.get(key) for key in ('status', 'error', 'errors', 'upstream_content_partial')})
        if stage_id == 'pdf':
            _pdf(lines, doc, root, directory)
        elif stage_id == 'import':
            _import(lines, doc, root, directory)
        elif stage_id in {'actions', 'targets'}:
            _screening(lines, doc, stage_id)
        elif stage_id == 'evidence':
            extraction = doc.get('extraction') or doc.get('partial_extraction') or {}
            if reviews := doc.get('reporting_clause_reviews'):
                _records(lines, 'Numbered legislative provisions reviewed', reviews)
            if unavailable := doc.get('unresolved_prose_reviews'):
                _records(lines, 'Original-page evidence reviews still pending', unavailable)
            _records(lines, 'Actions after evidence checks', extraction.get('actions', []))
            _records(lines, 'Targets after evidence checks', extraction.get('targets', []))
            _records(lines, 'Evidence decisions and repairs', extraction.get('extraction_decisions', []))
        elif stage_id == 'mapping':
            _mapping(lines, doc.get('mapping') or doc.get('partial_mapping') or {})
            _fields(lines, {'source_status': doc.get('source_status_note')})
            if 'proposed_roadmap_matches' in doc:
                _records(lines, 'Proposed Roadmap matches from the Bill', doc['proposed_roadmap_matches'])
            _records(lines, 'Unresolved Roadmap reviews', doc.get('pending_reviews', []))
        elif stage_id == 'closure':
            _fields(lines, {'source_status': doc.get('source_status_note')})
            _closure(lines, doc)
    return '\n'.join(lines).rstrip() + '\n'


def write_stage_checkpoint(root, directory, stage, state, output):
    path = Path(directory) / 'output.md'
    try:
        body = stage_markdown(Path(root).resolve(), path.parent, stage, state, output)
    except Exception:
        LOG.exception('Could not render Markdown summary for %s in %s', stage['id'], root)
        body = f'# {stage["label"]}\n\nThe complete stage data follows.'
    return atomic_record(path, output, body=body)


def write_stage_report(root, stage, state):
    """Return the stage's Markdown file or render a view of an older checkpoint."""
    root = Path(root).resolve()
    directory = _attempt_directory(root, stage['id'], state)
    if not directory or state.get('status') in {'pending', 'running', 'stale'}:
        return None
    path = directory / 'output.md'
    checkpoint = _owned(root, state.get('output_path'))
    if checkpoint and checkpoint.suffix == '.json' and checkpoint.is_file():
        if not path.is_file() or RECORD_MARKER not in path.read_text(encoding='utf-8'):
            return write_stage_checkpoint(root, directory, stage, state, read_json(checkpoint))
    if path.is_file():
        return path
    output = read_json(checkpoint) if checkpoint and checkpoint.is_file() else {}
    if not output and state.get('last_error'):
        return write_stage_checkpoint(root, directory, stage, state, {'error': state['last_error']})
    atomic_bytes(path, stage_markdown(root, directory, stage, state, output).encode('utf-8'))
    return path


def save_stage_report(root, stage, state):
    """A report failure must leave the authoritative stage outcome intact."""
    try:
        return write_stage_report(root, stage, state)
    except Exception:
        LOG.exception('Could not write Markdown report for %s in %s', stage['id'], root)
        return None
