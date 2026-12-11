"""Evidence-bound human decisions for source visual regions, separate from content."""

from copy import deepcopy
import re
import math

from .storage import utc_now
from .evaluation import tokens, block_text

VERSION = "source-region-resolution-v1"
STATES = ("unresolved", "extracted_text", "quote_glyph", "non_text_artwork", "unreadable_text")


def _region(prepared, region_id):
    return next((r for r in (prepared.get('visual_coverage') or {}).get('regions', [])
                 if isinstance(r, dict) and r.get('region_id') == region_id), None)


def _covers(outer, inner):
    for box in (outer, inner):
        if not isinstance(box, dict) or set(box) != {'x0','y0','x1','y1'}:
            return False
        if any(type(v) not in (int,float) or not math.isfinite(v) for v in box.values()):
            return False
        if box['x0'] >= box['x1'] or box['y0'] >= box['y1']:
            return False
    return all(outer[k] <= inner[k] if k.endswith('0') else outer[k] >= inner[k]
                                 for k in ('x0','y0','x1','y1'))


def make_resolution(prepared, *, region_id, state, source_image_ref, reviewer, reason, text=""):
    if not isinstance(prepared, dict) or any(not isinstance(v,str) for v in
            (region_id,state,source_image_ref,reviewer,reason,text)):
        raise ValueError("Source-review identifiers, classification, text and reviewer fields must be strings")
    if not isinstance(prepared.get('prepared_page_sha256'), str) or not re.fullmatch(r'[0-9a-f]{64}', prepared['prepared_page_sha256']):
        raise ValueError("Resolution requires a frozen SHA-256 prepared-page hash")
    if type(prepared.get('pdf_page_number')) is not int or prepared['pdf_page_number'] < 1:
        raise ValueError("Resolution requires an actual PDF page number")
    region = _region(prepared, region_id)
    if region is None or state not in STATES:
        raise ValueError("Choose an existing source visual region and supported resolution")
    if not reviewer.strip() or not reason.strip():
        raise ValueError("A named human reviewer and source-review reason are required")
    image = next((i for i in prepared.get('source_images', []) if i['ref'] == source_image_ref), None)
    if (image is None or not _covers(image.get('bbox'), region.get('bbox')) or not isinstance(image.get('sha256'),str)
            or not re.fullmatch(r'[0-9a-f]{64}',image['sha256'])):
        raise ValueError("Resolution requires a hash-recorded source image covering the measured region")
    if state in {'extracted_text', 'quote_glyph'} and not text.strip():
        raise ValueError("Record the source wording or printed quote glyph")
    if state == 'quote_glyph' and any(c not in '“”‘’"\'«»‹›„‟❝❞\n\t ' for c in text):
        raise ValueError("A quote-glyph decision must contain only reviewed quotation glyphs")
    return {'version':VERSION, 'pdf_page_number':prepared['pdf_page_number'], 'region_id':region_id,
        'prepared_page_sha256':prepared['prepared_page_sha256'], 'source_bbox':deepcopy(region['bbox']),
        'state':state, 'text':text, 'source_image_ref':source_image_ref, 'source_image_sha256':image['sha256'],
        'human_reviewed':True, 'reviewer':reviewer.strip(), 'reason':reason.strip(), 'reviewed_at':utc_now()}


def validate_resolution(prepared, decision):
    if not isinstance(decision,dict) or decision.get('human_reviewed') is not True or decision.get('version') != VERSION:
        raise ValueError("Source-region decisions require recorded human review")
    if decision.get('prepared_page_sha256') != prepared.get('prepared_page_sha256'):
        raise ValueError("Source-region decision belongs to a different prepared page")
    expected = make_resolution(prepared, region_id=decision['region_id'], state=decision['state'],
        source_image_ref=decision['source_image_ref'], reviewer=decision['reviewer'], reason=decision['reason'], text=decision.get('text',''))
    for field in ('pdf_page_number','source_bbox','source_image_sha256'):
        if decision.get(field) != expected[field]:
            raise ValueError("Source-region decision differs from frozen source evidence")
    return True


def resolution_audit(page, prepared, decisions):
    """Close only explicitly reviewed regions; never suppress unknown text globally."""
    rows, resolved, flags = [], [], []
    if page.get('pdf_page_number') != prepared.get('pdf_page_number'):
        return {'version':VERSION,'decisions':[], 'resolved_region_ids':[],
                'flags':['invalid_source_region_resolution'],'fidelity_certified':False}
    if not isinstance(decisions, (list,tuple)):
        return {'version':VERSION,'decisions':[], 'resolved_region_ids':[],
                'flags':['invalid_source_region_resolution'],'fidelity_certified':False}
    identities = [d.get('region_id') for d in decisions if isinstance(d,dict) and isinstance(d.get('region_id'),str)]
    duplicates = {identity for identity in identities if identities.count(identity) > 1}
    for decision in decisions or []:
        row = deepcopy(decision) if isinstance(decision,dict) else {'invalid_decision':repr(decision)}
        try:
            validate_resolution(prepared, decision)
            if decision['region_id'] in duplicates:
                raise ValueError("Duplicate or conflicting decisions for the same source region")
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            row.update(applied=False, error=str(exc));flags.append('invalid_source_region_resolution');rows.append(row);continue
        state = decision['state']
        if state == 'non_text_artwork':
            resolved.append(decision['region_id']);row.update(applied=True, note='Human confirmed non-text source artwork; no transcription inserted')
        elif state in {'extracted_text','quote_glyph'}:
            word = tokens(decision['text'])
            # Specific source IDs establish location. Full-page image references
            # or another identical label elsewhere cannot establish this region.
            blocks = [b for b in page.get('blocks',[]) if decision['region_id'] in b.get('source_region_ids',[])]
            if any(any(sequence[i:i+len(word)] == word for i in range(len(sequence)-len(word)+1))
                   for sequence in (tokens(block_text(b)) for b in blocks)):
                resolved.append(decision['region_id']);row.update(applied=True, note='Reviewed source text retained in a block grounded at this region')
            else:
                row.update(applied=False, note='Reviewed wording/glyph is not retained at the measured source location')
                flags.append('resolved_visual_text_missing')
        else:
            row.update(applied=False, note='Region remains explicitly unresolved or unreadable')
        rows.append(row)
    return {'version':VERSION,'decisions':rows,'resolved_region_ids':list(dict.fromkeys(resolved)),
        'flags':list(dict.fromkeys(flags)),'fidelity_certified':False}
