"""Positive whole-cell OCR may prove a literal banner and its measured glyph.

No cell text or model output is repaired here. Every cell/span must already
match native source wording, except the exact whole-cell positive OCR reading.
A reading-order comparison copy can then include its measured outlined glyph.
"""
from copy import deepcopy
import json
from pathlib import Path
import re

from .source_review import rect
from .storage import digest

VERSION='source-bound-positive-cell-review-v1'


def read(path):return json.loads(Path(path).read_text())


def completed_cell_evidence(directory):
    from .validation import source_cell_ocr as source
    directory=Path(directory).resolve();plan=source.validate(directory,completed=True)
    result=read(directory/'probe-result.json');ledger=read(directory/'request-budget.json')
    if (result['status']!='finished' or result.get('api_requests_reserved')!=2 or
        ledger['maximum']!=2 or ledger['frozen_plan_sha256']!=plan['frozen_plan_sha256'] or len(ledger['reservations'])!=2):
        raise ValueError('Whole-cell OCR did not complete its two bounded source calls')
    ids=[];attempts=result['attempts']
    if len(attempts)!=2 or {a['attempt_id'] for a in attempts}!=set(source.ATTEMPTS):raise ValueError('Cell OCR attempts differ')
    shared=read(directory/plan['input_file'])
    request={'model':source.MODEL,'instructions':source.INSTRUCTIONS,'input':shared['input'],
        'text':{'format':shared['schema']},'max_output_tokens':4096,'store':False,
        'service_tier':'default','reasoning':{'effort':'low'}}
    for i,row in enumerate(ledger['reservations']):
        if (row['reservation']!=i+1 or row['attempt_id'] not in source.ATTEMPTS or row['request_sha256']!=digest(request)
            or row['status']!='consumed_before_http' or row['refunded_on_failure'] is not False):raise ValueError('Cell request budget provenance differs')
    if len({r['attempt_id'] for r in ledger['reservations']})!=2:raise ValueError('Cell OCR budget repeats one call')
    for attempt in attempts:
        if (read(directory/'attempts'/f"{attempt['attempt_id']}.json")!=attempt or attempt['status']!='succeeded'
            or attempt['errors'] or len(attempt['calls'])!=1):raise ValueError('Cell OCR raw attempt differs or failed')
        call=attempt['calls'][0]
        if (read(directory/'calls'/digest(attempt['attempt_id'])[:16]/f"{call['call_id']}.json")!=call
            or call['status']!='succeeded' or not call['schema_valid'] or call['input_sha256']!=plan['input_sha256']
            or call['instructions_sha256']!=digest(source.INSTRUCTIONS.encode()) or call['parameters']!=source.PARAMETERS.snapshot()
            or call['case_id']!=attempt['attempt_id'] or not call.get('response_id')):raise ValueError('Cell raw transport binding differs')
        from .evidence_transport import validate_successful_transport
        validate_successful_transport(call,model=source.MODEL,stage='source_cell_context_literal_ocr',
            page_ids=[f"P{plan['scope']['pdf_page_number']:05d}/{plan['scope']['region_id']}"])
        parsed=source.RegionOCR.model_validate_json(call['output_text']).model_dump(mode='json')
        if parsed!=attempt['output'] or parsed!=call['parsed_response'] or parsed['pdf_page_number']!=plan['scope']['pdf_page_number'] or parsed['region_id']!=plan['scope']['region_id']:
            raise ValueError('Cell raw transcription/page identity differs')
        ids.append(call['response_id'])
    agreement=source.consensus(attempts,plan['scope'])
    if agreement['status']!='exact_clear_agreement' or len(set(ids))!=2:raise ValueError('Whole-cell OCR is ambiguous, conflicting or duplicated')
    proof=read(directory/'source-cell-proof.json');context=read(directory/'source-context-proof.json')
    return {'version':VERSION,'directory':str(directory),'pdf_sha256':plan['source']['pdf_sha256'],
        'pdf_page_number':plan['scope']['pdf_page_number'],'text':agreement['text'],'cell':proof,
        'context':context,'response_ids':ids,'input_sha256':plan['input_sha256'],
        'human_reviewed':False,'fidelity_certified':False,'source_text_changed':False}


def apply_literal_cell_review(page,prepared,directory):
    evidence=completed_cell_evidence(directory);p=deepcopy(prepared);proof=evidence['cell']
    if (page['pdf_page_number']!=evidence['pdf_page_number'] or prepared['pdf_page_number']!=page['pdf_page_number']
        or prepared.get('source_machine_review',{}).get('pdf_sha256')!=evidence['pdf_sha256']):
        raise ValueError('Cell review belongs to another document or actual page')
    grids=prepared.get('painted_table_geometry',{}).get('report',{}).get('candidates',[])
    matches=[g for g in grids if g['candidate_id']==proof['candidate_id']]
    if len(matches)!=1:raise ValueError('Cell proof lacks its measured source grid')
    grid=matches[0];tables=[b for b in page['blocks'] if b.get('table') and any(
        t['table_id'] in b['source_region_ids'] and t.get('source_grid_candidate_id')==grid['candidate_id']
        for t in prepared['table_detection_candidates'])]
    if len(tables)!=1:raise ValueError('Cell review must bind exactly one source-linked output table')
    block=tables[0];table=block['table']
    if (table['row_count'],table['column_count'])!=(grid['row_count'],grid['column_count']):raise ValueError('Output table shape differs')
    cells={(c['row'],c['column']):c for c in table['cells']}
    if len(cells)!=len(grid['cells']):raise ValueError('Output table physical cells differ')
    normalize=lambda x:re.sub(r'\s+',' ',x).strip()
    for cell in grid['cells']:
        candidate=cells.get((cell['row'],cell['column']))
        if not candidate or (candidate['row_span'],candidate['column_span'])!=(cell['row_span'],cell['column_span']):
            raise ValueError('Output table merged-cell spans differ')
        target=(cell['row'],cell['column'])==(proof['row'],proof['column'])
        expected=evidence['text'] if target else cell['native_text']
        if normalize(candidate['text'])!=normalize(expected):raise ValueError('Output cell wording differs from its exact native/positive-OCR source')
        if not target and (cell['vector_intersections'] or cell['image_intersections']):
            raise ValueError('Another source cell has unreviewed visual content')
    cell=next(c for c in grid['cells'] if (c['row'],c['column'])==(proof['row'],proof['column']))
    if not block.get('source_image_ref'):raise ValueError('Output table discarded source visual')
    views=[i for i in prepared['source_images'] if i['ref']==block['source_image_ref']]
    if len(views)!=1 or not rect(views[0]['bbox']).contains(rect(evidence['context']['source_context_bbox'])):
        raise ValueError('Retained table source does not cover the full reviewed banner context')
    paths=evidence['context']['intersecting_nonrectangle_paths'];resolved=[]
    for region in p['visual_coverage']['regions']:
        if (region.get('kind')=='compact_vector_mark' and region['region_id'] in block['source_region_ids']
            and any(r['drawing_index']==region['source_drawing_index'] and r['bbox']==region['source_bbox'] for r in paths)):
            region['requires_source_review']=False;resolved.append(region['region_id'])
    if not resolved:raise ValueError('No exact source path is located in the reviewed table')
    lines=[r for r in p['source_regions'] if r['kind']=='native_line'
        and rect(proof['bbox']).contains((rect(r['bbox']).tl+rect(r['bbox']).br)/2)]
    if len(lines)!=1 or normalize(lines[0]['text'])!=normalize(cell['native_text']):
        raise ValueError('Whole-cell OCR cannot unambiguously augment a single native source line')
    # The unchanged native stream must be an ordered subsequence of literal OCR,
    # with one added token and exactly one complete measured nonrectangle path.
    native=normalize(lines[0]['text']).split();ocr=normalize(evidence['text']).split();extra=[];position=0
    for word in ocr:
        if position<len(native) and word==native[position]:position+=1
        else:extra.append(word)
    if position!=len(native) or len(extra)!=1 or len(paths)!=1:raise ValueError('Cell OCR changes native wording or has ambiguous glyph ownership')
    overrides={lines[0]['region_id']:evidence['text']}
    anchors=[]
    for source_cell in grid['cells']:
        for region in p['source_regions']:
            if region['kind']=='native_line' and rect(source_cell['bbox']).contains((rect(region['bbox']).tl+rect(region['bbox']).br)/2):
                anchors.append({'source_region_id':region['region_id'],'source_cell_bbox':source_cell['bbox'],
                    'output_block_id':block['block_id'],'row':source_cell['row'],'column':source_cell['column'],
                    'exact_cell_text':cells[(source_cell['row'],source_cell['column'])]['text']})
    evidence.update(resolved_region_ids=resolved,reading_order_source_line_overrides=overrides,
        table_cell_source_anchors=anchors,
        all_output_cells_and_spans_source_matched=True,extra_literal_token=extra[0])
    return p,overrides,evidence
