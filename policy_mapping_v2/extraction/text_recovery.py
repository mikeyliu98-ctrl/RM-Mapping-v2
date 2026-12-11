"""Restore explicit, previously source-reviewed regions without paid requests.

The caller chooses the reviewed reference. This is not an automatic assertion
that every historical model response is correct. Frozen parent runs stay intact.
"""
from copy import deepcopy
from pathlib import Path
import shutil
import tempfile

from policy_mapping_v2.pdf_content.schemas import DocumentContent
from policy_mapping_v2.local_llm.local_reference.exports import markdown
from policy_mapping_v2.workflow.storage import atomic_record, digest, file_digest, read_json, utc_now
from policy_mapping_v2.extraction.text_quality import TextPatches, apply_patches, text_block


def restore_reviewed_regions(document, reference, page_number, block_ids):
    DocumentContent.model_validate(document, strict=True)
    DocumentContent.model_validate(reference, strict=True)
    if (document['pdf_sha256'] != reference['pdf_sha256']
            or document['total_pdf_pages'] != reference['total_pdf_pages']):
        raise ValueError('Reviewed reference belongs to another original PDF')
    result = deepcopy(document)
    page = next(p for p in result['pages'] if p['pdf_page_number']==page_number)
    source_page = next(p for p in reference['pages'] if p['pdf_page_number']==page_number)
    selected = [b for b in page['blocks'] if b['block_id'] in set(block_ids)]
    if len(selected) != len(block_ids) or not selected:
        raise ValueError('Select distinct existing source block IDs')
    reference_blocks = {b['block_id']: b for b in source_page['blocks']}
    patches, changes = [], []
    for block in selected:
        prior = reference_blocks[block['block_id']]
        if (not block['bbox'] or block['bbox'] != prior['bbox']
                or block['source_region_ids'] != prior['source_region_ids']
                or not text_block(block) or not text_block(prior)):
            raise ValueError('Reviewed reference does not identify the same measured source region')
        if not prior['text'].strip() or prior['uncertainty_notes'] or '[unreadable]' in prior['text'].casefold():
            raise ValueError('Reviewed reference region remains uncertain or unreadable')
        patches.append({'block_id':block['block_id'], 'text':prior['text'], 'unreadable':False,
            'explanation':'Recovered the previously source-reviewed text for this exact PDF and measured region.'})
        changes.append({'block_id':block['block_id'], 'pdf_page_number':page_number,
            'before':block['text'], 'after':prior['text'], 'source_bbox':block['bbox'],
            'reference_block_sha256':digest(prior)})
    restored, unresolved = apply_patches(page, block_ids, TextPatches(repairs=patches))
    if unresolved:
        raise ValueError('Reviewed reference failed the source-region repair guard')
    result['pages'][result['pages'].index(page)] = restored
    DocumentContent.model_validate(result, strict=True)
    return result, changes


def create_reviewed_recovery(current, reference, page_number, block_ids, *, country, settings, output_root=None):
    """Freeze a corrected Stage 2 workflow; never start policy/API processing."""
    from policy_mapping_v2.workflow import controller
    current, reference = Path(current).resolve(), Path(reference).resolve()
    before, prior = read_json(current), read_json(reference)
    source_pdf = current.parent/'source.pdf'
    reference_pdf = reference.parent/'source.pdf'
    if file_digest(source_pdf) != before['pdf_sha256'] or file_digest(reference_pdf) != prior['pdf_sha256']:
        raise ValueError('Original source PDF hash differs from the saved extraction')
    after, changes = restore_reviewed_regions(before, prior, page_number, block_ids)
    receipt = {'version':'reviewed-region-recovery-v1', 'timestamp':utc_now(),
        'source_extraction':str(current), 'source_file_sha256':file_digest(current),
        'reference_extraction':str(reference), 'reference_file_sha256':file_digest(reference),
        'pdf_sha256':before['pdf_sha256'], 'before_content_sha256':digest(before),
        'after_content_sha256':digest(after), 'changes':changes,
        'new_api_calls':0, 'new_api_cost_usd':0, 'zero_omissions_certified':False}
    with tempfile.TemporaryDirectory(prefix='policy-reviewed-recovery-') as temporary:
        folder = Path(temporary).resolve()
        shutil.copyfile(source_pdf, folder/'source.pdf')
        references = {b['source_image_ref'] for p in after['pages'] for b in p['blocks'] if b['source_image_ref']}
        for asset in references:
            src, dest = (current.parent/asset).resolve(), (folder/asset).resolve()
            if not src.is_relative_to(current.parent) or not dest.is_relative_to(folder):
                raise ValueError('Source image reference escapes the extraction directory')
            if src.is_file():
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dest)
        assembled = atomic_record(folder/'assembled.md', after, body=markdown(after))
        atomic_record(folder/'run.md', {'adapter':'docling-reviewed-region-recovery-v1',
            'assembled_sha256':digest(after), 'requested_models':[{'model':'docling-local','provider':'local'},
                {'model':'source-reviewed-region-recovery','provider':'local'}],
            'timestamp':receipt['timestamp'], 'api_cost_usd':0})
        # Creation performs the local Stage 2 import and freezes every source hash.
        directory = controller.create_run([assembled], country, settings, output_root=output_root)
    atomic_record(directory/'inputs/text-repair-recovery.md', receipt, body=(
        '# Reviewed source-region recovery\n\nNo new API calls. Prior workflows are preserved.\n\n'
        + '\n\n'.join(f"PDF page {c['pdf_page_number']}, {c['block_id']}\n\nBefore: {c['before']}\n\nAfter: {c['after']}" for c in changes)))
    from policy_mapping_v2.workflow.logbook import DurableAuditLogger
    manifest = controller.load_run(directory)
    logger = DurableAuditLogger.open(directory,run_id=manifest['run_id'],started_at_utc=manifest['created_at'])
    logger.log_event(pipeline_stage='import',event_type='REVIEWED_SOURCE_REGION_RECOVERED',status='COMPLETE',
        source_id='D001',summary='Recovered previously source-reviewed text for the same PDF and measured region.',
        payload=receipt)
    logger.checkpoint(journal_only=settings.get('lean_artifacts',True))
    return directory
