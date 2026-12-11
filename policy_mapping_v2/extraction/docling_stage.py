"""Docling transcription and lossless assembly into the existing policy handoff.

PDF content is untrusted data. Local LLM proposals contain source IDs only;
Python retains wording, tables, numbers, page identity, and source assets.
"""
from collections import Counter
from copy import deepcopy
from dataclasses import fields
from importlib.metadata import version, PackageNotFoundError
from pathlib import Path
from platform import system as operating_system
import math
import shutil

from policy_mapping_v2.pdf_content.schemas import DocumentContent, PageExtraction
from policy_mapping_v2.local_llm.local_reference.client import LocalSettings, bounded_batches
from policy_mapping_v2.extraction.docling_client import DoclingLocalClient as LocalClient
from policy_mapping_v2.local_llm.local_reference.exports import markdown
from policy_mapping_v2.workflow.storage import (
    atomic_bytes,
    atomic_record,
    digest,
    file_digest,
    read_json,
    saved_path,
    saved_records,
    utc_now,
)
from policy_mapping_v2.workflow.errors import WorkflowStopped, WorkflowBudgetReached

ADAPTER_VERSION = 'docling-policy-content-v3'


def normalize_docling(value=None):
    value = dict(value or {})
    allowed = {'ocr', 'force_full_page_ocr', 'ocr_engine', 'ocr_languages', 'artifacts_path', 'offline',
               'local_llm', 'dpi', 'document_timeout', 'text_repair'}
    if set(value) - allowed:
        raise ValueError('Unknown Docling setting')
    result = {'ocr': True, 'force_full_page_ocr': False, 'ocr_engine': 'rapidocr',
              'ocr_languages': ['en'], 'artifacts_path': '', 'dpi': 144,
              'document_timeout': 600, **value}
    for key in ('ocr', 'force_full_page_ocr', 'offline'):
        if type(result.get(key, False)) is not bool:
            raise ValueError(f'{key} must be true or false')
    if result['ocr_engine'] not in {'rapidocr', 'easyocr'}:
        raise ValueError('Use rapidocr or easyocr')
    if not isinstance(result['ocr_languages'], list) or not result['ocr_languages'] or any(
            not isinstance(lang, str) or not lang.strip() for lang in result['ocr_languages']):
        raise ValueError('Choose at least one OCR language code')
    if not isinstance(result['artifacts_path'], str):
        raise ValueError('Docling artifacts_path must be a local directory string')
    if type(result['dpi']) is not int or not 72 <= result['dpi'] <= 200:
        raise ValueError('Source image DPI must be 72–200')
    timeout = result['document_timeout']
    if type(timeout) not in {int, float} or not math.isfinite(timeout) or not 30 <= timeout <= 3600:
        raise ValueError('Docling page timeout must be 30–3600 seconds')
    if result['force_full_page_ocr'] and not result['ocr']:
        raise ValueError('Full-page OCR requires OCR to be enabled')
    local = dict(result.get('local_llm') or {})
    # Docling already preserves text and block order. The optional organizer is
    # opt-in in both the UI and programmatic/default workflow configuration.
    enabled = local.pop('enabled', False)
    if type(enabled) is not bool:
        raise ValueError('Local LLM enabled must be true or false')
    if set(local) - {field.name for field in fields(LocalSettings)}:
        raise ValueError('Unknown local LLM setting')
    result['local_llm'] = {'enabled': enabled, **LocalSettings(**local).snapshot()}
    from policy_mapping_v2.extraction.text_quality import normalize_repair
    result['text_repair'] = normalize_repair(result.get('text_repair'))
    return result


def converter_for(settings):
    """Lazy optional imports: the console and saved imports need no Docling models."""
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions, RapidOcrOptions, EasyOcrOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption
    options = PdfPipelineOptions()
    options.do_ocr = settings['ocr']
    options.do_table_structure = True
    options.table_structure_options.do_cell_matching = True
    options.enable_remote_services = False
    options.document_timeout = settings['document_timeout']
    if settings.get('offline'):
        from docling.datamodel.accelerator_options import AcceleratorOptions
        # Leave GPU memory available for the dedicated local vision model.
        options.accelerator_options = AcceleratorOptions(device='cpu')
    if settings['artifacts_path']:
        options.artifacts_path = Path(settings['artifacts_path']).expanduser()
    if settings['ocr_engine'] == 'easyocr':
        options.ocr_options = EasyOcrOptions(lang=settings['ocr_languages'], use_gpu=False,
            force_full_page_ocr=settings['force_full_page_ocr'],
            **({'download_enabled': False} if settings.get('offline') else {}))
    else:
        options.ocr_options = RapidOcrOptions(backend='onnxruntime',
            force_full_page_ocr=settings['force_full_page_ocr'])
    if settings.get('offline') and operating_system() == 'Windows':
        from docling.backend.pypdfium2_backend import PyPdfiumDocumentBackend

        # Avoid the threaded renderer's Windows heap corruption (docling-parse #357).
        pdf_format = PdfFormatOption(pipeline_options=options, backend=PyPdfiumDocumentBackend)
    else:
        pdf_format = PdfFormatOption(pipeline_options=options)
    return DocumentConverter(format_options={InputFormat.PDF: pdf_format})


def bbox(raw, height):
    if not raw:
        return None
    left, right = sorted((float(raw['l']), float(raw['r'])))
    top, bottom = float(raw['t']), float(raw['b'])
    if str(raw.get('coord_origin', 'TOPLEFT')).upper().endswith('BOTTOMLEFT'):
        top, bottom = height - top, height - bottom
    top, bottom = sorted((top, bottom))
    if not all(math.isfinite(v) for v in (left, right, top, bottom)) or left >= right or top >= bottom:
        return None
    return dict(x0=left, y0=top, x1=right, y1=bottom)


def ordered_items(raw):
    """Walk Docling body/furniture trees; retain orphan items rather than omit them."""
    used = set()
    def resolve(ref):
        node = raw
        for component in ref.lstrip('#/').split('/'):
            node = node[int(component)] if isinstance(node, list) else node[component]
        return node
    def visit(node):
        ref = node.get('$ref')
        if ref:
            if ref in used:
                return
            used.add(ref)
            node = resolve(ref)
        if node.get('self_ref', '').startswith(('#/texts/', '#/tables/', '#/pictures/')):
            used.add(node['self_ref'])
            yield node
        for child in node.get('children', []):
            yield from visit(child)
    for tree in ('body', 'furniture'):
        yield from visit(raw.get(tree, {}))
    for collection in ('texts', 'tables', 'pictures'):
        for index, item in enumerate(raw.get(collection, [])):
            ref = item.get('self_ref', f'#/{collection}/{index}')
            if ref not in used:
                yield from visit({'$ref': ref})


def _unresolved_source_image(rect, number, order):
    return {'block_id':f'P{number:05d}-B{order+1:05d}', 'pdf_page_number':number,
        'block_type':'image', 'reading_order':order, 'text':'', 'heading_level':None,
        'list_items':[], 'bbox':dict(x0=rect.x0,y0=rect.y0,x1=rect.x1,y1=rect.y1),
        'source_region_ids':['original-source-page'], 'extraction_method':'unavailable',
        'uncertainty_notes':['Empty Docling conversion; visual source content remains unresolved.'],
        'source_image_ref':f'pdf/images/page-{number:05d}.png',
        'visual_extraction_notes':'Original page image retained for OCR/source inspection; no text invented.',
        'estimated_chart_values':[], 'table':None}


def _empty_source_fallback(source_page, number):
    """Recover measured native text, or retain unresolved original source pixels.

    This narrow backstop handles a converter returning no items. It does not
    replace normal Docling layout or infer source wording from a picture.
    """
    import pymupdf as fitz
    rect = source_page.rect
    image_ref = f'pdf/images/page-{number:05d}.png'
    native = [block for block in source_page.get_text('blocks')
              if len(block) >= 7 and block[6] == 0 and isinstance(block[4], str) and block[4].strip()]
    visual = bool(source_page.get_image_info() or source_page.get_drawings())
    if not native and not visual:
        # Render only a structurally empty page. A low-resolution thumbnail must
        # never discard small native text, faint drawings or a scanned image.
        scale = min(1., 1000/max(rect.width, rect.height))
        pixmap = source_page.get_pixmap(matrix=fitz.Matrix(scale, scale), colorspace=fitz.csGRAY, alpha=False)
        if not any(value < 255 for value in pixmap.samples):
            return [], ['Verified blank original page: no source text, drawings, images or rendered foreground content.']
    atoms = []
    for index, block in enumerate(native):
        measured = fitz.Rect(block[:4]) & rect
        if measured.is_empty or measured.is_infinite:
            continue
        atoms.append({'id':f'native-{index+1}', 'text':block[4].strip(),
                      'bbox':dict(x0=measured.x0,y0=measured.y0,x1=measured.x1,y1=measured.y1)})
    from policy_mapping_v2.extraction.local_ocr.preparation import spatial_order
    ordered, _ = spatial_order(atoms, source_page)
    blocks = []
    for atom in ordered:
        blocks.append({'block_id':f'P{number:05d}-B{len(blocks)+1:05d}', 'pdf_page_number':number,
            'block_type':'paragraph', 'reading_order':len(blocks), 'text':atom['text'],
            'heading_level':None, 'list_items':[], 'bbox':atom['bbox'],
            'source_region_ids':[atom['id']], 'extraction_method':'native_text',
            'uncertainty_notes':[], 'source_image_ref':image_ref,
            'visual_extraction_notes':'Measured original-PDF native text retained after empty Docling conversion.',
            'estimated_chart_values':[], 'table':None})
    notes = ['Native text fallback: measured original-PDF text retained after empty Docling conversion.'] if blocks else []
    if not blocks or visual:
        # A native header alone is not evidence that the scanned body is empty.
        blocks.append(_unresolved_source_image(rect, number, len(blocks)))
        notes.append('Empty Docling conversion: original visual content retained; transcription remains unresolved.')
    return blocks, notes


def assemble_page(raw, number, width, height, *, ocr=True, printed_label=None, source_page=None):
    blocks, notes = [], []
    mapping = {'title': 'title', 'section_header': 'heading', 'list_item': 'list',
               'page_header': 'header', 'page_footer': 'footer', 'footnote': 'footnote',
               'caption': 'caption', 'picture': 'image', 'chart': 'chart', 'formula': 'other'}
    for item in ordered_items(raw):
        provs = item.get('prov') or []
        if not provs:
            notes.append(f"Docling item {item.get('self_ref')} lacks page provenance; retained in raw JSON only.")
            continue
        prov = provs[0]
        if prov.get('page_no') not in {1, number}:
            raise ValueError('Docling item belongs to another PDF page')
        kind = 'table' if item.get('label') == 'table' else mapping.get(item.get('label'), 'paragraph')
        table, block_notes = None, []
        text = item.get('text', '')
        if kind == 'table':
            try:
                data = item.get('data', {})
                cells = []
                for cell in data.get('table_cells', []):
                    cells.append({'row': cell['start_row_offset_idx'], 'column': cell['start_col_offset_idx'],
                        'row_span': cell['end_row_offset_idx'] - cell['start_row_offset_idx'],
                        'column_span': cell['end_col_offset_idx'] - cell['start_col_offset_idx'],
                        'text': cell.get('text', ''), 'is_header': bool(cell.get('column_header') or cell.get('row_header')),
                        'bbox': bbox(cell.get('bbox'), height), 'uncertainty_notes': []})
                if data.get('num_rows', 0) and data.get('num_cols', 0) and cells:
                    table = {'row_count': data['num_rows'], 'column_count': data['num_cols'], 'cells': cells,
                        'uncertainty_notes': ['Docling table topology is model-derived; verify relationships against the original page.']}
                    text = ''
                    from policy_mapping_v2.extraction.table_geometry import reconcile_table
                    try:
                        table = reconcile_table(table, source_page=source_page)
                    except ValueError as exc:
                        text = '\n'.join(cell['text'] for cell in cells)
                        kind, table = 'other', None
                        block_notes.append('Docling table fallback: ' + str(exc))
                else:
                    kind = 'other'
                    text = '\n'.join(str(cell.get('text','')) for cell in data.get('table_cells',[])) or text
                    block_notes.append('Docling table fallback: no usable structured cells; inspect original page.')
            except (ValueError, KeyError, TypeError) as exc:
                data = item.get('data') or {}
                raw_cells = data.get('table_cells', []) if isinstance(data, dict) else []
                text = '\n'.join(str(cell.get('text', '')) for cell in raw_cells if isinstance(cell,dict)) or item.get('text','')
                kind, table = 'other', None
                block_notes.append('Docling table fallback: ' + str(exc))
        if kind in {'image', 'chart'}:
            block_notes.append('Visual content retained as source image; no unprinted values estimated.')
        order = len(blocks)
        blocks.append({'block_id': f'P{number:05d}-B{order+1:05d}', 'pdf_page_number': number,
            'block_type': kind, 'reading_order': order, 'text': text,
            'heading_level': min(6, max(1, int(item.get('level', 2)))) if kind == 'heading' else None,
            'list_items': [], 'bbox': bbox(prov.get('bbox'), height),
            'source_region_ids': [item.get('self_ref', f'item-{order}')],
            'extraction_method': 'mixed' if ocr else 'native_text', 'uncertainty_notes': block_notes,
            'source_image_ref': f'pdf/images/page-{number:05d}.png',
            'visual_extraction_notes': 'Docling table fallback; original image required for row relationships.' if any(note.startswith('Docling table fallback:') for note in block_notes) else 'Docling local extraction; original source image is authoritative.',
            'estimated_chart_values': [], 'table': table})
    if not blocks and source_page is not None:
        try:
            blocks, fallback_notes = _empty_source_fallback(source_page, number)
            notes.extend(fallback_notes)
        except Exception as exc:
            blocks = [_unresolved_source_image(source_page.rect, number, 0)]
            notes.append('Empty Docling conversion: source fallback could not be verified: ' + str(exc))
    if not blocks and not any(note.startswith('Verified blank original page:') for note in notes):
        notes.append('No Docling content detected; this may be blank or unreadable. Inspect source page.')
    # A retained logo/illustration/chart is an intentional source asset, not a
    # text-conversion failure. Genuine table/unreadable failures remain partial.
    partial = bool(any(not note.startswith(('Native text fallback:', 'Verified blank original page:')) for note in notes)
        or any(b['block_type'] == 'unreadable' or any(n.startswith('Docling table fallback:') for n in b['uncertainty_notes']) for b in blocks))
    page = {'schema_version': 'pdf-content-v1', 'pdf_page_number': number,
        'printed_page_label': printed_label, 'status': 'partial' if partial else 'complete',
        'blocks': blocks, 'uncertainty_notes': list(dict.fromkeys(notes))}
    from policy_mapping_v2.extraction.text_quality import assess
    quality = assess(page)
    if quality['needs_repair']:
        page['status'] = 'partial'
        page['uncertainty_notes'].extend('Text quality: ' + reason for reason in quality['reasons'])
    return PageExtraction.model_validate(page, strict=True).model_dump(mode='json')


def apply_groups(blocks, proposals):
    """All-or-nothing grouping of contiguous prose IDs, preserving exact text/order.

Tables and visual items never enter LLM batches. A model cannot create cells,
move prose across another item, drop text, or change source facts.
"""
    atoms = {b['block_id']: b for b in blocks}
    expected = list(atoms)
    groups = proposals['groups']
    flattened = [identity for group in groups for identity in group.get('ids', [])]
    if flattened != expected or Counter(flattened) != Counter(expected):
        raise ValueError('Local grouping omitted, duplicated, invented or reordered a source ID')
    out = []
    allowed = {'heading', 'paragraph', 'list', 'footnote', 'header', 'footer'}
    for group in groups:
        if set(group) != {'kind','ids','cells'} or group['kind'] not in allowed or group['cells'] or not group['ids']:
            raise ValueError('Local grouping must contain prose source IDs only')
        selected = [atoms[identity] for identity in group['ids']]
        original_orders = [b['reading_order'] for b in selected]
        if original_orders != list(range(original_orders[0], original_orders[0]+len(selected))):
            raise ValueError('Local grouping crossed another source item')
        merged = deepcopy(selected[0])
        merged.update(block_type=group['kind'], text='\n'.join(b['text'] for b in selected),
            heading_level=selected[0]['heading_level'] or 2 if group['kind'] == 'heading' else None,
            source_region_ids=[ref for b in selected for ref in b['source_region_ids']])
        bounds = [b['bbox'] for b in selected if b['bbox']]
        if bounds:
            merged['bbox'] = {key: fun(b[key] for b in bounds) for key,fun in
                (('x0',min),('y0',min),('x1',max),('y1',max))}
        out.append(merged)
    return out


def structure_page(page, client, check_cancel):
    prose = [b for b in page['blocks'] if b['block_type'] in {'paragraph','heading','list','footnote','header','footer'} and b['text']]
    atoms = [{'id':b['block_id'], 'text':b['text'], 'bbox':b['bbox'] or dict(x0=0,y0=0,x1=1,y1=1),
              'method': b['extraction_method']} for b in prose]
    replacements, removed = {}, set()
    for batch_no, batch in enumerate(bounded_batches(atoms, client), 1):
        check_cancel()
        if not batch:
            page['uncertainty_notes'].append('Source item exceeds local context; Docling content retained in full.')
            continue
        selected_ids = {a['id'] for a in batch}
        selected = [b for b in prose if b['block_id'] in selected_ids]
        proposals = client.groups(batch, page['pdf_page_number'], batch_no)
        try:
            result = apply_groups(selected, proposals)
            replacements.update({b['block_id']:b for b in result})
            removed.update(selected_ids - {b['block_id'] for b in result})
        except (ValueError, KeyError, TypeError) as exc:
            page['uncertainty_notes'].append(f'Local grouping rejected; exact Docling content retained: {exc}')
    page['blocks'] = [replacements.get(b['block_id'],b) for b in page['blocks'] if b['block_id'] not in removed]
    for order, block in enumerate(page['blocks']):
        block['reading_order'] = order
    return PageExtraction.model_validate(page, strict=True).model_dump(mode='json')


def extract_document(document, output, settings, *, check_cancel, progress, converter=None, client_factory=LocalClient,
                     retain_all_page_images=True, text_repairer=None):
    import pymupdf as fitz
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    settings = normalize_docling(settings)
    from policy_mapping_v2.extraction.text_quality import TextRepairer
    if text_repairer is None and settings['ocr'] and settings['text_repair']['enabled']:
        text_repairer = TextRepairer(settings['text_repair'], check_cancel=check_cancel)
    try:
        docling_version = version('docling')
    except PackageNotFoundError:
        docling_version = 'unavailable'
    from policy_mapping_v2.extraction.local_ocr import ocr as repair_ocr, preparation as repair_layout
    from policy_mapping_v2.local_llm import local_reference
    from policy_mapping_v2.paths import PACKAGE_ROOT
    adapter_files = [Path(__file__), Path(__file__).with_name('text_quality.py'), Path(repair_ocr.__file__),
                     Path(repair_layout.__file__), Path(__file__).with_name('docling_client.py'),
                     Path(__file__).with_name('table_geometry.py'), *Path(local_reference.__file__).parent.glob('*.py')]
    code_hash = digest({p.resolve().relative_to(PACKAGE_ROOT).as_posix(): file_digest(p) for p in adapter_files})
    configuration = {'adapter': ADAPTER_VERSION, 'adapter_sha256': code_hash, 'docling_version': docling_version,
        'pdf_sha256': document['pdf_sha256'], 'settings': settings}
    if text_repairer:
        configuration['text_repair'] = text_repairer.snapshot()
    if not retain_all_page_images:
        configuration['source_images'] = 'visual_pages_only'
    config_path = saved_path(output / 'configuration.json')
    if config_path.exists() and read_json(config_path) != configuration:
        raise ValueError('Saved Docling settings/source/code changed; create a fresh extraction attempt')
    atomic_record(config_path, configuration)
    if text_repairer:
        # The per-document provider cap survives stop/resume and checkpoints.
        text_repairer.vision_pages = sum(any(a.get('attempted') and a['method']=='source_image_transcription'
            for a in read_json(path).get('attempts', [])) for path in saved_records(output/'quality', '*.md'))
    source = Path(document['source_pdf_path'])
    if file_digest(source) != document['pdf_sha256']:
        raise ValueError('Uploaded PDF hash changed')
    atomic_bytes(output/'source.pdf', source.read_bytes())
    converter = converter or converter_for(settings)
    local = dict(settings['local_llm'])
    enabled = local.pop('enabled')
    client = client_factory(LocalSettings(**local), output, check_cancel=check_cancel) if enabled else None
    pages, warnings = [], []
    try:
        with fitz.open(output/'source.pdf') as pdf:
            if len(pdf) != document['total_pdf_pages']:
                raise ValueError('PDF page count differs from frozen upload')
            for index, original in enumerate(pdf):
                check_cancel()
                number = index+1
                saved = saved_path(output / 'pages' / f'page-{number:05d}.json')
                proof = saved_path(output / 'pages' / f'page-{number:05d}.receipt.json')
                # Page reuse requires every saved asset plus adapter/settings/source identity.
                if saved.is_file() and proof.is_file():
                    receipt = read_json(proof)
                    valid = receipt.get('configuration_sha256') == digest(configuration) and all(
                        (output/name).is_file() and file_digest(output/name) == sha
                        for name,sha in receipt.get('assets', {}).items())
                    if not valid or not receipt.get('assets'):
                        raise ValueError(f'Saved Docling page {number} or its assets changed')
                    page = PageExtraction.model_validate(read_json(saved), strict=True).model_dump(mode='json')
                    if page['status'] != 'failed':
                        pages.append(page)
                        progress(number, page, 'Reused source-bound Docling page checkpoint.')
                        continue
                progress(number, None, 'Docling is extracting layout, text, OCR and table cells.')
                try:
                    result = converter.convert(output/'source.pdf', page_range=(number,number))
                    conversion_status = str(getattr(result,'status','success')).lower()
                    if 'failure' in conversion_status or 'skipped' in conversion_status:
                        raise ValueError(f'Docling conversion status: {conversion_status}')
                    raw = result.document.export_to_dict()
                    atomic_record(output / 'docling' / f'page-{number:05d}.md.gz', raw,
                                  body=result.document.export_to_markdown())
                    page = assemble_page(raw,number,original.rect.width,original.rect.height,
                        ocr=settings['ocr'],printed_label=original.get_label() or None,source_page=original)
                    visual = any(block['block_type'] in {'table', 'image', 'diagram', 'chart', 'unreadable'}
                                 or (block['visual_extraction_notes'] or '').startswith('Docling table fallback;')
                                 for block in page['blocks'])
                    if retain_all_page_images or visual:
                        image = output/'pdf/images'/f'page-{number:05d}.png'
                        image.parent.mkdir(parents=True,exist_ok=True)
                        scale = min(settings['dpi']/72, 2400/max(original.rect.width,original.rect.height))
                        original.get_pixmap(matrix=fitz.Matrix(scale,scale),alpha=False).save(image)
                    else:
                        for block in page['blocks']:
                            block['source_image_ref'] = None
                    if 'partial' in conversion_status:
                        page['status'] = 'partial'
                        page['uncertainty_notes'].append('Docling reported partial conversion; inspect raw JSON and source page.')
                    if text_repairer:
                        page, repair_record = text_repairer.repair(page, original, output,
                            progress=lambda message: progress(number, None, message))
                        if repair_record:
                            # Repaired prose must retain its exact source image even
                            # in lean mode; it is needed for downstream evidence.
                            image = output/'pdf/images'/f'page-{number:05d}.png'
                            if not image.is_file():
                                image.parent.mkdir(parents=True,exist_ok=True)
                                original.get_pixmap(matrix=fitz.Matrix(settings['dpi']/72,settings['dpi']/72),alpha=False).save(image)
                    if client:
                        progress(number, None, 'Docling content saved; local LLM is organizing prose source IDs.')
                        try:
                            page = structure_page(deepcopy(page),client,check_cancel)
                        except (WorkflowStopped,WorkflowBudgetReached):
                            raise
                        except Exception as exc:
                            page['status'] = 'partial'
                            page['uncertainty_notes'].append(f'Local model unavailable; exact Docling content retained: {exc}')
                except (WorkflowStopped,WorkflowBudgetReached):
                    raise
                except Exception as exc:
                    page = {'schema_version':'pdf-content-v1','pdf_page_number':number,
                        'printed_page_label':original.get_label() or None,'status':'failed','blocks':[],
                        'uncertainty_notes':[f'Docling extraction failed: {exc}']}
                PageExtraction.model_validate(page,strict=True)
                saved = atomic_record(saved, page)
                names = [saved, output / 'docling' / f'page-{number:05d}.md.gz',
                         output / 'pdf/images' / f'page-{number:05d}.png',
                         output / 'quality' / f'page-{number:05d}.md']
                atomic_record(proof,{'configuration_sha256':digest(configuration), 'assets': {
                    str(p.relative_to(output)):file_digest(p) for p in names if p.is_file()}})
                pages.append(page)
                progress(number,page,'Docling page assembled and checkpoint saved.')
    finally:
        if client:
            client.close()
    content = {'schema_version':'pdf-content-v1','document_id':'PDF-'+document['pdf_sha256'][:16],
        'filename':document['filename'],'pdf_sha256':document['pdf_sha256'],
        'total_pdf_pages':document['total_pdf_pages'], 'bbox_coordinate_system':'PDF points; top-left origin', 'pages':pages}
    DocumentContent.model_validate(content,strict=True)
    atomic_record(output / 'assembled.md', content, body=markdown(content))
    calls = saved_records(output / 'calls')
    repairs = [read_json(p) for p in saved_records(output/'quality', '*.md')]
    vision_pages = sum(any(a['method']=='source_image_transcription' and a.get('attempted') for a in r['attempts']) for r in repairs)
    manifest = {**configuration, 'status':'partial' if any(p['status']!='complete' for p in pages) else 'complete',
        'timestamp':utc_now(), 'requested_models':[{'model':'docling'+(' + local-llm' if enabled else ''),'provider':'local'}],
        'local_generation_calls':len(calls), 'api_cost_usd':None if vision_pages else 0,'hardware_cost':'not measured',
        'text_repair': {'pages_checked': len(pages), 'pages_retried': len(repairs),
            'pages_repaired': sum(r['status']=='repaired' for r in repairs),
            'incidental_artifact_regions': sum(len(r.get('incidental_artifact_block_ids', [])) for r in repairs),
            'unresolved_pages': [r['pdf_page_number'] for r in repairs if r['status']=='unresolved'],
            'vision_transcription_pages': vision_pages, 'cost_records': 'Workflow calls and frozen pricing snapshot'},
        'assembled_sha256':digest(content),'zero_omissions_certified':False}
    atomic_record(output/'run.md',manifest)
    return content,manifest


def run_docling(documents,context,*,converter=None,client_factory=LocalClient,api_keys=None,provider_client_factory=None):
    stage_dir = Path(context['stage_dir'])
    stage_dir.mkdir(parents=True,exist_ok=True)
    settings = normalize_docling(context['settings']['pdf_extraction']['docling'])
    rows = []
    def checkpoint():
        atomic_record(stage_dir/'progress.md',{'updated_at':utc_now(),'documents':rows})
    for document in documents:
        context['check_cancel']()
        identity = document['source_id']
        output = stage_dir/identity/'docling-local'
        state = {'source_id':identity,'filename':document['filename'],'pdf_sha256':document['pdf_sha256'],
            'total_pdf_pages':document['total_pdf_pages'],'status':'pending','pages':{},'fraction':0,'actual_provider':'local'}
        rows.append(state)
        if context.get('reuse_pdf_results',True) and not output.exists():
            priors = sorted((path.parent for path in (Path(context['run_dir']) / 'stages/pdf').glob(
                f'attempt-*/artifacts/{identity}/docling-local/configuration.md')),
                key=lambda p: p.stat().st_mtime,reverse=True)
            if priors:
                shutil.copytree(priors[0],output)
                state['resumed_from'] = str(priors[0])
        def update(number,page,message):
            context['check_cancel']()
            state['status']='running'
            state['message']=message
            state['pages'][str(number)]={'final':None if page is None else 'accepted' if page['status']=='complete' else
                'failed' if page['status']=='failed' else 'delivered_with_warnings',
                'preparation':'running' if page is None else 'complete','extraction':{'docling':'running'} if page is None else {},
                'message':message}
            state['fraction']=sum(bool(p['final']) for p in state['pages'].values())/document['total_pdf_pages']
            checkpoint()
        context['logger'].log_event(pipeline_stage='pdf',event_type='DOCLING_STARTED',status='RUNNING',source_id=identity,
            summary='Docling local layout/OCR/table extraction, with source-ID-only local LLM assembly.',payload={'settings':settings})
        close_repair = lambda: None
        try:
            run_settings = context['settings']
            retain_all = not run_settings.get('lean_artifacts', False) or run_settings.get('include_images', False)
            from policy_mapping_v2.extraction.text_quality import TextRepairer, vision_callback
            repairer = None
            if settings['ocr'] and settings['text_repair']['enabled']:
                callback, close_repair = vision_callback({**context, 'repair_source_id': identity}, api_keys or {},
                    client_factory=provider_client_factory)
                reader_parameters = {k:v for k,v in run_settings.get('table_reader', {}).items() if k!='enabled'}
                repairer = TextRepairer(settings['text_repair'], vision=callback, vision_parameters=reader_parameters,
                    check_cancel=context['check_cancel'])
            content,manifest=extract_document(document,output,settings,check_cancel=context['check_cancel'],progress=update,
                converter=converter,client_factory=client_factory, retain_all_page_images=retain_all,text_repairer=repairer)
            failed=[p['pdf_page_number'] for p in content['pages'] if p['status']=='failed']
            partial=any(p['status']!='complete' for p in content['pages'])
            state.update(status='failed' if len(failed)==len(content['pages']) else 'partial' if partial else 'completed',
                failed_pages=failed,artifact_hashes={str(p.relative_to(context['run_dir'])):file_digest(p)
                    for p in output.rglob('*') if p.is_file()},fraction=1,actual_model='docling-local',
                local_generation_calls=manifest['local_generation_calls'],text_repair=manifest['text_repair'])
            if len(failed)!=len(content['pages']):
                state['assembled_path']=str(output / 'assembled.md')
            context['logger'].log_event(pipeline_stage='pdf',event_type='DOCLING_FINISHED',status='WARNING' if partial else 'COMPLETE',
                source_id=identity,summary='Docling extraction checkpoint saved.',payload={'manifest':str(output / 'run.md'),
                    'assembled_sha256':digest(content),'api_cost_usd':manifest['api_cost_usd'],
                    'text_repair':manifest['text_repair'],'failed_pages':failed})
        except (WorkflowStopped,WorkflowBudgetReached):
            raise
        except Exception as exc:
            state.update(status='failed',error=str(exc),message='Docling document failed; diagnostics retained.')
            context['logger'].log_error(pipeline_stage='pdf',component='Docling PDF extractor',source_id=identity,
                error=exc,resolution_status='UNRESOLVED')
        finally:
            close_repair()
            for path in saved_records(output / 'calls'):
                receipt=read_json(path)
                context['logger'].log_event(pipeline_stage='pdf',event_type='LOCAL_MODEL_RECEIPT',
                    status='COMPLETE' if receipt['status']=='complete' else 'FAILED',source_id=identity,
                    summary=f"Local inference {receipt['id']} · {receipt['status']}",
                    payload={'receipt':str(path),'receipt_sha256':file_digest(path),'usage':receipt.get('usage'),'api_cost_usd':0})
            checkpoint()
    failed=sum(row['status']=='failed' for row in rows)
    partial=sum(row['status']=='partial' for row in rows)
    return {'stage':'pdf','backend':'docling','documents':rows,'partial':bool(failed or partial),
        'source_paths':[row['assembled_path'] for row in rows if row.get('assembled_path')],
        'artifact_hashes':{key:value for row in rows for key,value in row.get('artifact_hashes',{}).items()},
        'summary':{'documents':len(rows),'completed':len(rows)-failed-partial,'failed':failed,'partial':partial}}
