"""Connect isolated local transcription to the same document handoff and logbook."""
from dataclasses import fields
from copy import deepcopy
from pathlib import Path
import re
import shutil

from local_pdf_extraction.client import LocalSettings
from local_pdf_extraction.pipeline import ExtractionSettings, extract
from .storage import atomic_json, digest, read_json, utc_now


def normalize_local(value=None):
    value = dict(value or {})
    allowed = {field.name for field in fields(LocalSettings)} | {'ocr_model_paths', 'structure_all'}
    if set(value)-allowed:
        raise ValueError('Unknown local extraction setting; no API credentials belong in local configuration')
    params = LocalSettings(**{key: item for key, item in value.items() if key in {field.name for field in fields(LocalSettings)}})
    paths = value.get('ocr_model_paths') or {}
    if not isinstance(paths, dict) or set(paths)-{'Det', 'Cls', 'Rec'}:
        raise ValueError('Local OCR paths must use Det, Cls and Rec keys')
    if type(value.get('structure_all', False)) is not bool:
        raise ValueError('structure_all must be true or false')
    return {**params.snapshot(), 'ocr_model_paths': paths, 'structure_all': value.get('structure_all', False)}


def run_local(documents, context):
    settings = context['settings']['pdf_extraction']
    stage_dir = Path(context['stage_dir'])
    stage_dir.mkdir(parents=True, exist_ok=True)
    local = settings['local']
    model_settings = LocalSettings(**{field.name: local[field.name] for field in fields(LocalSettings)})
    rows = []
    def checkpoint():
        atomic_json(stage_dir/'progress.json', {'updated_at': utc_now(), 'documents': rows})
    for document in documents:
        context['check_cancel']()
        identity = document['source_id']
        priors = sorted((Path(context['run_dir'])/'stages/pdf').glob('attempt-*/artifacts/progress.json'), reverse=True)
        previous = []
        if context.get('reuse_pdf_results', True):
            for path in priors:
                if path != stage_dir/'progress.json':
                    previous.extend((path, row) for row in read_json(path).get('documents', [])
                        if row['source_id'] == identity and row.get('actual_provider') == 'local')
        completed = next(((path, row) for path, row in previous if row.get('status') == 'completed'
            and row.get('pdf_sha256') == document['pdf_sha256'] and row.get('assembled_path')), None)
        if completed:
            from .pdf_stage import verify_artifacts
            path, row = completed
            verify_artifacts(Path(context['run_dir']), row)
            rows.append({**deepcopy(row), 'resumed_from': str(path)})
            checkpoint()
            context['logger'].log_event(pipeline_stage='pdf', event_type='LOCAL_PDF_REUSED', status='COMPLETE',
                source_id=identity, summary='Reused a completed source-bound local extraction; no inference.',
                payload={'previous_progress': str(path)})
            continue
        state = {'source_id': identity, 'filename': document['filename'], 'status': 'pending',
            'total_pdf_pages': document['total_pdf_pages'], 'pages': {}, 'fraction': 0, 'actual_provider': 'local'}
        rows.append(state)
        checkpoint()
        output = stage_dir/identity/'local-pdf-extraction'
        # Copy interrupted checkpoints into this attempt; the extractor verifies
        # source, configuration, code and every page asset before reusing them.
        if not output.exists() and context.get('reuse_pdf_results', True):
            for prior, row in previous:
                candidates = sorted((prior.parent/identity).glob('local-*'))
                seed = next((path for path in candidates if (path/'configuration.json').is_file()), None)
                if seed:
                    shutil.copytree(seed, output)
                    state['resumed_from'] = str(seed)
                    break
        def update(event):
            context['check_cancel']()
            pages = event['pages']
            state.update(status='running', message=event['message'], pages={str(number): {
                'final': 'accepted' if value['status'] == 'complete' else 'delivered_with_warnings' if value['status'] == 'warning'
                    else 'failed' if value['status'] == 'failed' else None,
                'preparation': {'queued': 'queued', 'preparing': 'running'}.get(value['phase'], 'complete'),
                'extraction': {'local': 'running'} if value['phase'] in {'structuring', 'assembling'} else {},
                'message': value.get('message', '')} for number, value in pages.items()},
                fraction=sum(value['status'] in {'complete', 'warning', 'failed'} for value in pages.values())/max(1,len(pages)))
            checkpoint()
        context['logger'].log_event(pipeline_stage='pdf', event_type='LOCAL_PDF_STARTED', status='RUNNING',
            source_id=identity, summary='Local PDF/OCR processing; one model inference slot and no cloud fallback.',
            payload={'local': local, 'effective_document_workers': 1, 'effective_inference_workers': 1})
        try:
            content, manifest = extract(document['source_pdf_path'], output, local=model_settings,
                settings=ExtractionSettings(dpi=200, ocr=settings['preparation']['ocr'],
                    preparation_workers=settings['preparation']['preparation_workers'],
                    structure_all=local['structure_all']), model_paths=local['ocr_model_paths'],
                progress=update, check_cancel=context['check_cancel'], filename=document['filename'])
            if content['pdf_sha256'] != document['pdf_sha256']:
                raise ValueError('Local extraction belongs to a different original PDF')
            model = (manifest.get('server') or {}).get('model') or (
                'rapidocr-python' if manifest.get('ocr_models') else 'native-python')
            slug = re.sub(r'[^A-Za-z0-9._-]+', '-', model).strip('-')[-96:] or 'local-model'
            labelled = output.with_name('local-'+slug)
            if labelled != output and not labelled.exists():
                output.rename(labelled)
                output = labelled
            hashes = {str(path.relative_to(context['run_dir'])): digest(path.read_bytes())
                for path in output.rglob('*') if path.is_file() and path.suffix != '.zip'}
            state.update(status='partial' if any(page['status'] in {'failed', 'unreadable'} for page in content['pages']) else 'completed',
                assembled_path=str(output/'assembled.json'), pdf_sha256=document['pdf_sha256'],
                failed_pages=[page['pdf_page_number'] for page in content['pages'] if page['status'] in {'failed','unreadable'}],
                artifact_hashes=hashes, fraction=1.0, local_generation_calls=manifest.get('local_generation_calls', 0),
                actual_provider='local', actual_model=model, message='Local PDF content assembled; source/OCR uncertainty retained.')
            context['logger'].log_event(pipeline_stage='pdf', event_type='LOCAL_PDF_FINISHED', status='COMPLETE',
                source_id=identity, summary='Local content extraction finished; policy interpretation remains in later stages.',
                payload={'model': model, 'manifest': str(output/'run.json'), 'local_generation_calls': manifest.get('local_generation_calls', 0),
                    'api_cost_usd': 0, 'hardware_cost': 'not measured', 'assembled_sha256': digest(content),
                    'actual_model_settings': model_settings.snapshot()})
        except Exception as exc:
            state.update(status='failed', error=str(exc), message='Local document failed; remaining documents can continue.')
            context['logger'].log_error(pipeline_stage='pdf', component='Local PDF extractor', source_id=identity,
                error=exc, resolution_status='UNRESOLVED')
        finally:
            # Raw requests/responses live in the local artifact directory. Link
            # each receipt into the full workflow journal without cloud billing.
            for path in sorted((output/'calls').glob('*.json')):
                receipt = read_json(path)
                context['logger'].log_event(pipeline_stage='pdf', event_type='LOCAL_MODEL_RECEIPT',
                    status='COMPLETE' if receipt['status'] == 'complete' else 'FAILED', source_id=identity,
                    summary=f"Local inference {receipt['id']} · {receipt['status']}",
                    payload={'receipt': str(path), 'receipt_sha256': digest(path.read_bytes()),
                        'page': receipt['pdf_page_number'], 'usage': receipt.get('usage'),
                        'seconds': receipt.get('seconds'), 'api_cost_usd': 0})
        checkpoint()
    failed = sum(row['status'] == 'failed' for row in rows)
    partial = sum(row['status'] == 'partial' for row in rows)
    return {'stage': 'pdf', 'backend': 'local', 'documents': rows, 'partial': bool(failed or partial),
        'source_paths': [row['assembled_path'] for row in rows if row.get('assembled_path')],
        'artifact_hashes': {key:value for row in rows for key,value in row.get('artifact_hashes', {}).items()},
        'summary': {'documents':len(rows), 'completed':len(rows)-failed-partial,'failed':failed,
            'partial':partial+(1 if failed and failed < len(rows) else 0)}}
