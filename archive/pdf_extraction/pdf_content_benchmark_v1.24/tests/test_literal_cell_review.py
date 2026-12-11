"""Positive literal cell evidence must bind every cell, span, source and glyph."""
from copy import deepcopy
import json
from pathlib import Path
import pytest

from pdf_content_benchmark.audit import audit_page
from pdf_content_benchmark.literal_cell_review import apply_literal_cell_review,completed_cell_evidence
from pdf_content_benchmark.storage import digest
from pdf_content_benchmark.two_pass import _candidate_visual_ledger

ROOT=Path(__file__).resolve().parents[1]


@pytest.fixture(scope='module')
def actual():
    directory=ROOT/'validation/improvements_2026_10_20/source-cell-context-p40'
    source=ROOT/'outputs/2026-10-20_full_gpt-6-luna_rules-v4_1'
    prepared=ROOT/'outputs/2026-10-20_sentence_scope_source-v5/pdf/pages/00040.json'
    if not directory.exists() or not prepared.exists():pytest.skip('Saved local source evidence is unavailable')
    w=json.loads((source/'workflow.json').read_text());run=json.loads((source/'run.json').read_text());run['workflow']=w
    page=next(p for p in w['candidates']['V0036']['pages'] if p['pdf_page_number']==40)
    p=json.loads(prepared.read_text())
    return directory,p,page,run


def test_positive_banner_closes_only_source_proved_cell_and_path(actual):
    directory,p,page,run=actual;before=digest(page);original=digest(p)
    revised,overrides,e=apply_literal_cell_review(page,p,directory)
    assert digest(page)==before and digest(p)==original
    assert overrides=={'N00004':'Day 1 Saturday, 24 December 2022'}
    assert e['extra_literal_token']=='1' and e['resolved_region_ids']==['VR0001']
    assert e['all_output_cells_and_spans_source_matched'] and not e['human_reviewed']
    p=deepcopy(p);p['literal_cell_review_directories']=[str(directory)]
    a=audit_page(page,p,_candidate_visual_ledger(run,'V0036',40))
    assert not a['flags'] and not a['requires_review']
    assert a['source_line_reading_order']['matched_source_line_occurrences']==a['source_line_reading_order']['expected_source_line_occurrences']==78


@pytest.mark.parametrize('mutation',['different_pdf','different_page','wrong_word','typo_corrected','wrong_span',
    'missing_cell','wrong_row','glyph_not_cited','source_visual_discarded'])
def test_cell_review_cannot_waive_content_or_location_errors(actual,mutation):
    directory,p,page,_=actual;p=deepcopy(p);page=deepcopy(page);b=next(b for b in page['blocks'] if b['table'])
    if mutation=='different_pdf':p['source_machine_review']['pdf_sha256']='0'*64
    if mutation=='different_page':page['pdf_page_number']=41
    if mutation=='wrong_word':b['table']['cells'][0]['text']='Day 7 Saturday, 24 December 2022'
    if mutation=='typo_corrected':
        c=next(c for c in b['table']['cells'] if 'Cofee' in c['text']);c['text']=c['text'].replace('Cofee','Coffee')
    if mutation=='wrong_span':b['table']['cells'][0]['column_span']=3
    if mutation=='missing_cell':b['table']['cells'].pop()
    if mutation=='wrong_row':b['table']['cells'][0]['row']=2
    if mutation=='glyph_not_cited':b['source_region_ids'].remove('VR0001')
    if mutation=='source_visual_discarded':b['source_image_ref']=None
    with pytest.raises(ValueError):apply_literal_cell_review(page,p,directory)


def test_invalid_cell_evidence_is_an_explicit_high_priority_error(actual):
    directory,p,page,run=actual;p=deepcopy(p);p['literal_cell_review_directories']=[str(directory)]
    broken=deepcopy(page);b=next(b for b in broken['blocks'] if b['table']);b['table']['cells'][0]['text']='Day 7'
    a=audit_page(broken,p,_candidate_visual_ledger(run,'V0036',40))
    assert 'invalid_literal_cell_review' in a['flags'] and a['review_priority']=='high'
