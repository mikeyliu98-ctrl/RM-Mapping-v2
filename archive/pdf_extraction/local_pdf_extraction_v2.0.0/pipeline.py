"""Bounded local preparation, one inference slot, durable pages and deterministic assembly."""
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from dataclasses import asdict, dataclass
from importlib.metadata import PackageNotFoundError, version
import multiprocessing
from pathlib import Path
import time

import pymupdf as fitz

from pdf_content_benchmark.schemas import DocumentContent
from . import PREPARATION_VERSION, PROMPT_VERSION, VERSION
from .assembly import assemble_page, grid_assignments
from .client import LocalClient, LocalSettings, bounded_batches
from .exports import save
from .ocr import RapidEngine
from .preparation import prepare_page
from .storage import code_snapshot, digest, now, read_json, write_json


@dataclass(frozen=True)
class ExtractionSettings:
    dpi: int = 200
    ocr: bool = True
    preparation_workers: int = 2
    structure_all: bool = False
    mode: str = 'extract'

    def __post_init__(self):
        if not 72 <= self.dpi <= 400 or self.preparation_workers not in {1, 2} or self.mode not in {'extract', 'ocr'}:
            raise ValueError('Local preparation uses 1–2 workers, 72–400 DPI, extract/ocr mode')


_OCR = None


def _prepare_worker(pdf_path, number, directory, options, model_paths):
    global _OCR
    if _OCR is None:
        _OCR = RapidEngine(model_paths)
    return prepare_page(pdf_path, number, directory, engine=_OCR, dpi=options.dpi, ocr=options.ocr)


def _dependencies():
    values = {}
    for name in ('PyMuPDF', 'pydantic', 'rapidocr', 'onnxruntime', 'opencv-python-headless'):
        try:
            values[name] = version(name)
        except PackageNotFoundError:
            values[name] = None
    return values


def extract(pdf_path, directory, *, settings=None, local=None, max_pages=None, start_page=1,
            engine=None, client=None, model_paths=None, progress=None, check_cancel=None, resume=True,
            retry_incomplete=False, filename=None):
    settings, local = settings or ExtractionSettings(), local or LocalSettings()
    pdf_path, directory = Path(pdf_path).resolve(), Path(directory).resolve()
    progress = progress or (lambda event: None)
    check_cancel = check_cancel or (lambda: None)
    if not pdf_path.is_file():
        raise FileNotFoundError(f'PDF not found: {pdf_path}. Run the samples command to generate bundled test PDFs.')
    data = pdf_path.read_bytes()
    with fitz.open(stream=data, filetype='pdf') as pdf:
        total = len(pdf)
        if pdf.needs_pass or not 1 <= total <= 1000:
            raise ValueError('Use an unlocked PDF containing 1–1000 actual pages')
    if start_page < 1 or start_page > total or (max_pages is not None and max_pages < 1):
        raise ValueError('Requested page range is outside the actual PDF')
    selected = list(range(start_page, min(total+1, start_page+(max_pages or total))))
    engine = engine or RapidEngine(model_paths)
    supplied_models = engine.inventory() if isinstance(engine, RapidEngine) and settings.ocr else {}
    source_name = Path(filename or pdf_path.name).name
    config = {'version': VERSION, 'pdf_sha256': digest(data), 'filename': source_name,
        'settings': asdict(settings), 'local': local.snapshot(), 'selected_pages': selected,
        'prompt_version': PROMPT_VERSION, 'preparation_version': PREPARATION_VERSION,
        'schema_version': 'pdf-content-v1', 'ocr_models': supplied_models, 'code': code_snapshot(),
        'dependencies': _dependencies()}
    config_path = directory/'configuration.json'
    if config_path.exists():
        if not resume or read_json(config_path) != config:
            raise ValueError('Output folder has different frozen source/settings/code. Choose a new output folder.')
    else:
        if directory.exists() and any(directory.iterdir()):
            raise ValueError('Choose an empty output folder or a compatible existing extraction')
        directory.mkdir(parents=True, exist_ok=True)
        write_json(config_path, config)
        (directory/'source.pdf').write_bytes(data)
    if digest((directory/'source.pdf').read_bytes()) != config['pdf_sha256']:
        raise ValueError('Frozen original PDF changed')
    manifest_path = directory/'run.json'
    manifest = read_json(manifest_path) if manifest_path.exists() else {
        'version': VERSION, 'created_at': now(), 'pdf_sha256': config['pdf_sha256'], 'configuration_sha256': digest(config),
        'selected_pages': selected, 'prompt_version': PROMPT_VERSION, 'page_checkpoints': {}, 'server': None,
        'input_kinds': ['native_text', 'OCR text with measured coordinates'], 'vision_used': False,
        'cloud_fallback': False, 'provider_api_cost_usd': 0, 'local_hardware_cost': 'not measured',
        'total_pdf_pages': total, 'filename': source_name, 'requested_models': [{'model_id': local.model, 'provider': 'local'}]}
    if manifest.get('configuration_sha256') != digest(config):
        raise ValueError('Frozen extraction manifest/configuration binding changed')
    states = {str(number): {'status': 'queued', 'phase': 'queued'} for number in selected}
    pages = {}
    began = time.perf_counter()
    def notify(number, phase, status='running', message=''):
        states[str(number)].update(phase=phase, status=status, message=message)
        event = {'phase': phase, 'status': status, 'pdf_page_number': number, 'total_pdf_pages': total,
            'message': message, 'pages': deepcopy(states)}
        write_json(directory/'progress.json', {'updated_at': now(), **event})
        progress(event)
    for number in selected:
        saved = manifest['page_checkpoints'].get(str(number))
        path = directory/'pages'/f'page-{number:05d}.json'
        if saved and path.exists():
            if digest(path.read_bytes()) != saved['sha256']:
                raise ValueError('Saved extraction page changed')
            # Every referenced source asset is part of a resumed page's proof.
            for ref, expected in saved.get('asset_hashes', {}).items():
                asset = (directory/ref).resolve()
                if directory not in asset.parents or not asset.is_file() or digest(asset.read_bytes()) != expected:
                    raise ValueError('Saved page source image/evidence changed')
            saved_page = read_json(path)
            if retry_incomplete and saved_page['status'] != 'complete':
                history = directory/'history'/f'page-{number:05d}-{saved["sha256"]}.json'
                if not history.exists():
                    write_json(history, saved_page)
                continue
            pages[number] = saved_page
            notify(number, 'reused', 'complete', 'Reused a source-bound completed page; no inference')
    remaining = [number for number in selected if number not in pages]
    own_client = client is None
    client = client or LocalClient(local, directory, check_cancel=check_cancel)
    pool = (ProcessPoolExecutor(max_workers=settings.preparation_workers,
        mp_context=multiprocessing.get_context('spawn'))
        if settings.preparation_workers > 1 and type(engine) is RapidEngine else None)
    pending = {}
    next_index = 0
    def dispatch():
        nonlocal next_index
        while pool and len(pending) < settings.preparation_workers*2 and next_index < len(remaining):
            number = remaining[next_index]
            next_index += 1
            notify(number, 'preparing', message='Local PDF rendering, native text and selective OCR')
            pending[number] = pool.submit(_prepare_worker, directory/'source.pdf', number, directory, settings, model_paths)
    try:
        dispatch()
        for number in remaining:
            check_cancel()
            errors, proposals = [], []
            try:
                notify(number, 'preparing', message='Local PDF/OCR preparation; no cloud request')
                prepared = pending.pop(number).result() if pool else prepare_page(
                    directory/'source.pdf', number, directory, engine=engine, dpi=settings.dpi, ocr=settings.ocr)
                if prepared.get('ocr_models'):
                    manifest['ocr_models'] = prepared['ocr_models']
                dispatch()
                notify(number, 'prepared', message=f'Prepared {len(prepared["atoms"])} source atoms; source count is not completeness proof')
                protected = set()
                for grid in prepared['grids']:
                    assignments = grid_assignments(grid, {atom['id']:atom for atom in prepared['atoms']}, protected)
                    protected.update(atom['id'] for values in assignments.values() for atom in values)
                infer_atoms = [atom for atom in prepared['atoms'] if atom['id'] not in protected]
                if settings.mode == 'extract' and infer_atoms and (settings.structure_all or any(a['method'] == 'ocr' for a in infer_atoms)):
                    notify(number, 'structuring', message='Local Qwen proposes source-ID structure; Python owns the text')
                    try:
                        info = client.preflight() if client.info is None else client.info
                        if manifest.get('server') and digest(manifest['server']) != digest(info):
                            raise ValueError('Loaded local model/server properties differ from this frozen run; use a new output folder')
                        manifest['server'] = info
                        manifest['requested_models'] = [{'model_id': info['model'], 'provider': 'local'}]
                        for batch_number, batch in enumerate(bounded_batches(infer_atoms, client), 1):
                            check_cancel()
                            if not batch:
                                errors.append('A source atom exceeds the context; retained in full by Python')
                                continue
                            try:
                                proposals.extend(client.groups(batch, number, batch_number)['groups'])
                            except Exception as exc:
                                errors.append(str(exc))
                    except Exception as exc:
                        errors.append(str(exc))
                notify(number, 'assembling', message='Python assembles every retained source atom and table cell')
                page, conservation = assemble_page(prepared, proposals, errors)
                write_json(directory/'diagnostics'/f'page-{number:05d}.json', conservation)
                path = directory/'pages'/f'page-{number:05d}.json'
                write_json(path, page)
                manifest['page_checkpoints'][str(number)] = {'sha256': digest(path.read_bytes()),
                    'asset_hashes': {**{image['ref']: image['sha256'] for image in prepared['source_images']},
                        f'prepared/page-{number:05d}.json': digest((directory/'prepared'/f'page-{number:05d}.json').read_bytes()),
                        f'diagnostics/page-{number:05d}.json': digest((directory/'diagnostics'/f'page-{number:05d}.json').read_bytes())},
                    'available_source_conservation': conservation['all_available_source_atoms_retained']}
                pages[number] = page
                notify(number, 'finished', 'complete' if page['status'] == 'complete' else 'warning',
                    'Available content saved; uncertainties retained' if page['status'] != 'complete' else 'Extraction and source conservation complete')
            except Exception as exc:
                pages[number] = {'schema_version': 'pdf-content-v1', 'pdf_page_number': number,
                    'printed_page_label': None, 'status': 'failed', 'blocks': [], 'uncertainty_notes': [str(exc)]}
                notify(number, 'failed', 'failed', str(exc))
            manifest.update(updated_at=now(), local_generation_calls=client.calls)
            write_json(manifest_path, manifest)
    finally:
        if pool:
            pool.shutdown(wait=True, cancel_futures=True)
        if own_client:
            client.close()
    for number in range(1, total+1):
        if number not in pages:
            pages[number] = {'schema_version': 'pdf-content-v1', 'pdf_page_number': number,
                'printed_page_label': None, 'status': 'failed', 'blocks': [],
                'uncertainty_notes': ['Page was not selected for this run; not counted as extracted']}
    document = DocumentContent.model_validate({'schema_version': 'pdf-content-v1',
        'document_id': 'PDF-'+config['pdf_sha256'][:16], 'filename': source_name,
        'pdf_sha256': config['pdf_sha256'], 'total_pdf_pages': total,
        'bbox_coordinate_system': 'Unrotated PDF points, top-left origin; OCR pixel coordinates mapped by recorded render scale',
        'pages': [pages[number] for number in sorted(pages)]}).model_dump(mode='json')
    receipts = [read_json(path) for path in (directory/'calls').glob('*.json')]
    elapsed = time.perf_counter()-began
    manifest.update(status='partial' if any(page['status'] != 'complete' for page in document['pages']) else 'complete',
        completed_at=now(), processing_seconds=elapsed,
        cumulative_processing_seconds=manifest.get('cumulative_processing_seconds', 0)+elapsed,
        model_input_kinds=sorted({kind for receipt in receipts for kind in receipt.get('input_kinds', [])}),
        local_usage={'prompt_tokens':sum((receipt.get('usage') or {}).get('prompt_tokens', 0) for receipt in receipts),
            'completion_tokens':sum((receipt.get('usage') or {}).get('completion_tokens', 0) for receipt in receipts),
            'calls_with_unreported_usage':sum(not receipt.get('usage') for receipt in receipts)},
        page_coverage={status:sum(page['status'] == status for page in document['pages'])
            for status in ('complete','partial','unreadable','failed')},
        ocr_models=manifest.get('ocr_models', getattr(engine, 'snapshot', {})), assembled_sha256=digest(document),
        zero_omissions_certified=False)
    write_json(directory/'assembled.json', document)
    write_json(directory/'document.json', document)  # Compatibility with the shared-chat command.
    write_json(manifest_path, manifest)
    save(document, manifest, directory)
    return document, manifest
