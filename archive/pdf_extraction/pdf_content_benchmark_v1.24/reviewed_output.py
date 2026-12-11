"""Read immutable mixed-source assemblies separately from benchmark run scores."""
import json
from pathlib import Path
from .schemas import DocumentContent
from .storage import digest


def list_reviewed_outputs(root):
    return sorted([p.parent for p in Path(root).glob('*/source-repair-lineage.json')],
        key=lambda p:(p/'source-repair-lineage.json').stat().st_mtime,reverse=True)


def load_reviewed_output(directory):
    directory=Path(directory).resolve()
    read=lambda name:json.loads((directory/name).read_text())
    receipt=read('source-repair-lineage.json');document=read('assembled.json');manifest=read('assembly-manifest.json')
    DocumentContent.model_validate(document,strict=True)
    if (receipt['version'] not in {'source-reviewed-local-page-repairs-v1','human-feedback-page-repairs-v1'} or receipt['assembled_sha256']!=digest(document)
        or manifest['assembled_document_sha256']!=digest(document) or receipt['assembly_manifest_sha256']!=digest(manifest)
        or receipt['human_reviewed'] is not False or receipt['fidelity_certified'] is not False
        or receipt['accepted_pages']!=manifest['accepted_pages'] or receipt['unresolved_pages']!=manifest['unresolved_pages']
        or receipt['source_review_decisions_sha256']!=digest(read('source-review-decisions.json'))
        or receipt['derived_candidates_sha256']!=digest(read('derived-candidates.json'))):
        raise ValueError('Assembled draft or provenance differs from its frozen receipt')
    if [p['pdf_page_number'] for p in document['pages']]!=list(range(1,document['total_pdf_pages']+1)):
        raise ValueError('Assembled draft does not cover every actual PDF page exactly once')
    for page,row in zip(document['pages'],manifest['pages']):
        if (page['pdf_page_number']!=row['pdf_page_number'] or not row['copied_exactly']
            or row['source_page_sha256']!=digest(page) or row['assembled_page_sha256']!=digest(page)):
            raise ValueError('Selected whole-page content changed during assembly')
    if receipt['version']=='human-feedback-page-repairs-v1':
        from .human_feedback import replay_feedback
        from .export import markdown_document
        feedback=read('human-feedback.json');candidates=read('derived-candidates.json')
        prior_manifest=read('prior-assembly-manifest.json')
        replay=replay_feedback(candidates['prior'],prior_manifest,feedback)
        bindings={'human_feedback_sha256':feedback,
            'human_review_checklist_sha256':read('human-review-checklist.json'),
            'reference_draft_sha256':read('reference-draft.json'),
            'prior_manifest_sha256':prior_manifest,
            'prior_lineage_sha256':read('prior-source-repair-lineage.json'),
            'prior_output_files_sha256':read('prior-output-files.json')}
        if (any(receipt[key]!=digest(value) for key,value in bindings.items())
            or replay['document']!=document or replay['manifest']!=manifest or replay['candidates']!=candidates
            or replay['human_feedback_pages']!=receipt['human_feedback_pages']
            or replay['human_corrected_pages']!=receipt['human_corrected_pages']
            or receipt['automatically_accepted_pages']!=prior_manifest['accepted_pages']
            or set(receipt['automatically_accepted_pages']) & set(receipt['human_feedback_pages'])
            or sorted(receipt['automatically_accepted_pages']+receipt['human_feedback_pages'])!=receipt['accepted_pages']
            or digest((directory/'source.pdf').read_bytes())!=document['pdf_sha256']
            or digest((directory/'assembled.md').read_bytes())!=receipt['markdown_file_sha256']
            or (directory/'assembled.md').read_text()!=markdown_document(document)):
            raise ValueError('Human feedback output or its recorded scope differs from deterministic replay')
    return {'directory':str(directory),'document':document,'manifest':manifest,'receipt':receipt}


def source_image_path(loaded,number):
    if type(number) is not int or not 1<=number<=loaded['document']['total_pdf_pages']:raise ValueError('Invalid actual PDF page')
    directory=Path(loaded['directory']);ref=f'pdf/images/page-{number:05d}.png';path=directory/ref
    if digest(path.read_bytes())!=loaded['receipt']['source_images'][ref]:raise ValueError('Assembled source image hash differs')
    return path
