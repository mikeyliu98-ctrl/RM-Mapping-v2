"""Conservative source refinements from archived, source-only machine readings.

Original preparations and model responses remain untouched. Native text, chart
values and tables cannot be removed by a negative visual judgement. The evidence
is machine OCR/classification, never human review or certified completeness.
"""
from collections import Counter
from copy import deepcopy
from pathlib import Path
from functools import lru_cache
import json
import pymupdf as fitz

from .evaluation import block_text
from .layout import derived_layout
from .source_grid import refine_table_candidates
from .source_review import _load_verified_review,rect
from .storage import digest

VERSION='source-bound-machine-refinement-v1'


@lru_cache(maxsize=8)
def _checked_plan(directory,signature):
    from .validation.review_source_regions import validate
    return validate(directory,completed=True)


def verified_plan(directory):
    directory=Path(directory).resolve()
    # Content hashes, rather than modification times, invalidate cached evidence.
    names=['plan.json','source.pdf','finished.json','request-budget.json']
    paths=[directory/n for n in names]
    for name in ('code','prepared','inputs','images','results','calls'):
        paths.extend(p for p in (directory/name).rglob('*') if p.is_file())
    signature=digest({str(p.relative_to(directory)):digest(p.read_bytes()) for p in sorted(paths)})
    return deepcopy(_checked_plan(str(directory),signature))


def load_bound_review(prepared,directory):
    """Permit only a matching source projection when transferring preparations."""
    directory=Path(directory).resolve();plan=json.loads((directory/'plan.json').read_text())
    row=plan['pages'][str(prepared['pdf_page_number'])]
    original=json.loads((directory/row['prepared_file']).read_text())
    def native(p):
        return [{k:r.get(k) for k in ('region_id','kind','text','bbox','font_size')} for r in p['source_regions']
            if r['kind']=='native_line']
    def objects(p):
        return [{k:r.get(k) for k in ('region_id','kind','bbox')} for r in p['source_regions']
            if r['kind'] in {'embedded_image','native_table'}]
    if (native(original)!=native(prepared) or objects(original)!=objects(prepared)
        or original['native_text']!=prepared['native_text'] or original['native_reliable']!=prepared['native_reliable']):
        raise ValueError('Reviewed original native/source geometry differs from this preparation')
    evidence=_load_verified_review(directory,original,verified_plan(directory))
    return evidence,plan,row


def refine_source(pdf_page,prepared,directory):
    """Separate source classification from extraction; preserve every native line."""
    evidence,plan,row=load_bound_review(prepared,directory)
    # A real source path is mandatory; page geometry alone cannot identify a PDF.
    if digest(Path(pdf_page.parent.name).read_bytes())!=plan['pdf_sha256']:
        raise ValueError('Source refinement was given a different PDF')
    result=refine_table_candidates(pdf_page,prepared);changes=[]
    _,layout=derived_layout(prepared)
    for table in list(result.get('table_detection_candidates',[])):
        decision=evidence['tables'].get(table['table_id'])
        if not decision or decision['classification']!='native_text_panel' or table.get('structure_supplied'):continue
        bounds=rect(table['bbox'])
        panels=[b for b in layout.get('spanning_bands',[]) if {'Known image/native typography composite','uncertain detector grid not trusted'}.issubset(set(b.get('basis','').split('; ')))
            and (rect(b['bbox']) & bounds).get_area()/max(rect(b['bbox']).get_area(),1)>.85]
        grids=result['painted_table_geometry']['report']['candidates']
        if not panels or any((rect(g['bbox']) & bounds).get_area()>0 for g in grids):continue
        result.setdefault('source_refinement_archive',{}).setdefault('table_detector_panels',[]).append(deepcopy(table))
        result['table_detection_candidates'].remove(table)
        result['source_regions']=[r for r in result['source_regions'] if not(r['kind']=='native_table' and r['region_id']==table['table_id'])]
        result['layout']['spanning_bands']=[b for b in result['layout'].get('spanning_bands',[])
            if not(b.get('role')=='table' and (rect(b['bbox']) & bounds).get_area()/max(rect(b['bbox']).get_area(),1)>.85)]
        changes.append({'kind':'native_quote_portrait_panel','table_id':table['table_id'],'original_detector':deepcopy(table),
            'native_lines_removed':0,'basis':'Two source-only clear readings, measured native-quote/portrait layout, no painted-cell tiling'})
    # A background closure removes no native expectation and retains original OCR diagnostics.
    if prepared.get('native_reliable'):
        for identity,decision in evidence['images'].items():
            if decision['classification']!='document_background':continue
            target=next(t for t in row['targets']['image_targets'] if t['picture_region_id']==identity)
            natives=[r for r in prepared['source_regions'] if r['kind']=='native_line'
                and rect(target['bbox']).contains((rect(r['bbox']).tl+rect(r['bbox']).br)/2)]
            if not natives or target.get('raw_bitmap_soft_mask_xref') or target.get('raw_bitmap_has_alpha'):continue
            owned=[]
            for region in result.get('visual_coverage',{}).get('regions',[]):
                if region.get('kind')=='embedded_image_tile' and region.get('source_region_id')==identity:
                    region['machine_review_original_requires_source_review']=region.get('requires_source_review')
                    region['requires_source_review']=False;region['source_review_disposition']='native_text_over_verified_background_bitmap'
                    owned.append(region['region_id'])
            changes.append({'kind':'document_background','picture_region_id':identity,'resolved_tile_ids':owned,
                'native_line_ids_preserved':[r['region_id'] for r in natives],
                'raw_bitmap_ref':target['raw_bitmap_ref'],'raw_bitmap_sha256':target['raw_bitmap_sha256'],
                'ocr_failures_archived':True,'absence_certified':False})
    regions={r['region_id']:r for r in prepared.get('visual_coverage',{}).get('regions',[])}
    result['source_visual_readings']=[{**deepcopy(f),'bbox':deepcopy(regions[i]['source_bbox']),
        'source_image_ref':regions[i]['ref'],'source_image_sha256':regions[i]['sha256'],
        'recognition_basis':'Two exact clear source-only machine readings','human_reviewed':False}
        for i,f in evidence['visual'].items() if f['classification'] in {'quotation_mark','literal_text'} and i in regions]
    result['source_machine_review']={'version':VERSION,'directory':str(Path(directory).resolve()),
        'source_prepared_page_sha256':evidence['source_prepared_page_sha256'],'evidence_sha256':evidence['evidence_sha256'],
        'pdf_sha256':plan['pdf_sha256'],'changes':changes,'human_reviewed':False,'fidelity_certified':False,
        'conflicts':deepcopy(evidence['issues'])}
    return result,evidence


def repair_quote_glyphs(page,prepared,evidence,targets):
    """Add only positively read outer quote glyphs to a unique native quote block.

    Original wording is a literal substring of the result. No prose is generated,
    reassembled or normalized. Multiple candidate anchors remain unresolved.
    """
    result=deepcopy(page);changes=[];natives={r['region_id']:r for r in prepared['source_regions'] if r['kind']=='native_line'}
    sizes=sorted(r.get('font_size',0) for r in natives.values() if r.get('role') not in {'header','footer'} and len(r.get('text',''))>20)
    body=sizes[len(sizes)//2] if sizes else 0
    for identity,finding in evidence['visual'].items():
        if finding['classification']!='quotation_mark' or finding['text'] not in {'“','”','‘','’'}:continue
        target=next(t for t in targets['visual_targets'] if t['region_id']==identity);context=rect(target['context_bbox'])
        anchors=[]
        for block in result['blocks']:
            if block['block_type']!='paragraph' or block.get('table') or block.get('list_items'):continue
            lines=[natives[i] for i in block.get('source_region_ids',[]) if i in natives]
            high=[r for r in lines if body and r.get('font_size',0)>=body*1.15 and context.contains((rect(r['bbox']).tl+rect(r['bbox']).br)/2)]
            if len(high)>=3 and len(high)==len(lines):anchors.append(block)
        if len(anchors)!=1:continue
        block=anchors[0]
        # Do not add a second representation of an existing standalone glyph.
        other_glyphs=[b for b in result['blocks'] if b is not block and b.get('text','').strip()==finding['text']]
        if other_glyphs:
            continue
        before=deepcopy(block);opening=finding['text'] in {'“','‘'}
        lines=sorted((natives[i] for i in block['source_region_ids'] if i in natives),key=lambda r:(r['bbox']['y0'],r['bbox']['x0']))
        edge=rect(lines[0 if opening else -1]['bbox']);glyph=rect(target['bbox'])
        # A source mark must be adjacent to the relevant measured text edge,
        # rather than merely sharing a broad full-page context image.
        if (glyph.y1 < edge.y0-2*glyph.height or glyph.y0 > edge.y1+2*glyph.height
            or (opening and glyph.x0 > edge.x0+glyph.width)
            or (not opening and glyph.x1 < edge.x1-glyph.width)):
            continue
        # Opening/closing shape plus unique measured quote typography anchors the glyph.
        # An embedded quote already present at the correct edge is cited, never duplicated.
        if opening and not block['text'].startswith(finding['text']):block['text']=finding['text']+block['text']
        elif not opening and not block['text'].endswith(finding['text']):block['text']+=finding['text']
        if identity not in block['source_region_ids']:block['source_region_ids'].append(identity)
        block['extraction_method']='mixed'
        if block.get('source_image_ref') is None:
            region=next(r for r in prepared['visual_coverage']['regions'] if r['region_id']==identity)
            block['source_image_ref']=region['ref']
        changes.append({'region_id':identity,'text':finding['text'],'block_id':block['block_id'],
            'placement':'opening_edge' if opening else 'closing_edge','original_block_sha256':digest(before),
            'updated_block_sha256':digest(block),'original_wording_preserved':before['text'] in block['text'],
            'basis':'Two exact clear source readings and unique measured native quote typography; no generated prose'})
    return result,changes


def source_review_audit_preparation(page,prepared,evidence):
    """Resolve only retained positive glyphs or retained native diagrams/shapes."""
    result=deepcopy(prepared);decisions=[]
    images={i['ref']:i for i in prepared['source_images']}
    for region in result.get('visual_coverage',{}).get('regions',[]):
        finding=evidence['visual'].get(region['region_id'])
        if not finding:continue
        blocks=[b for b in page['blocks'] if region['region_id'] in b.get('source_region_ids',[])]
        retained=[b for b in page['blocks'] if b.get('source_image_ref') in images
            and rect(images[b['source_image_ref']]['bbox']).contains(rect(region['bbox']))]
        positive=finding['classification'] in {'quotation_mark','literal_text'} and finding['text'].strip()
        if finding['classification']=='quotation_mark':
            opening=finding['text'] in {'“','‘'}
            located=positive and any(b['block_type']=='paragraph' and
                (b['text'].startswith(finding['text']) if opening else b['text'].endswith(finding['text'])) for b in blocks)
        else:
            located=positive and any(b.get('bbox') and rect(b['bbox']).contains(rect(region['source_bbox']))
                and b['text']==finding['text'] for b in blocks)
        # A negative path classification only changes a text-recognition warning when
        # its actual source visual is retained. Native/data/chart checks remain active.
        shape=finding['classification']=='nontext_shape' and not finding['text'] and retained
        if located or shape:
            region['requires_source_review']=False
            decisions.append({'region_id':region['region_id'],'classification':finding['classification'],
                'text':finding['text'],'source_image_retained':bool(retained),
                'source_location_retained':bool(located),'human_reviewed':False,'fidelity_certified':False})
    return result,decisions


def validated_audit_review(prepared):
    """Reproduce source dispositions and verify positive reads before audit use."""
    receipt=prepared['source_machine_review'];directory=Path(receipt['directory'])
    plan=verified_plan(directory);row=plan['pages'][str(prepared['pdf_page_number'])]
    original=json.loads((directory/row['prepared_file']).read_text())
    with fitz.open(directory/'source.pdf') as document:
        expected,evidence=refine_source(document[prepared['pdf_page_number']-1],original,directory)
    if (prepared['source_machine_review']!=expected['source_machine_review'] or
        prepared.get('source_visual_readings')!=expected.get('source_visual_readings') or
        prepared.get('table_detection_candidates')!=expected.get('table_detection_candidates') or
        prepared['native_text']!=original['native_text'] or prepared['native_reliable']!=original['native_reliable']):
        raise ValueError('Machine source dispositions differ from reproducible frozen evidence')
    def native(p):return [r for r in p['source_regions'] if r['kind'] in {'native_line','embedded_image','native_table'}]
    def projection(rows):return [{k:r.get(k) for k in ('region_id','kind','text','bbox','font_size')} for r in rows]
    if projection(native(prepared))!=projection(native(expected)):
        raise ValueError('Source refinement changed protected native content or source objects')
    for region in expected.get('visual_coverage',{}).get('regions',[]):
        current=next((r for r in prepared.get('visual_coverage',{}).get('regions',[]) if r['region_id']==region['region_id']),None)
        if current is None or any(current.get(k)!=region.get(k) for k in
            ('kind','source_bbox','bbox','ref','sha256','source_drawing_index','source_region_id','requires_source_review')):
            raise ValueError('Source review visual geometry or disposition changed')
    return evidence
