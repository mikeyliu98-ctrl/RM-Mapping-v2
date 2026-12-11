"""Geometry refinements and literal glyph repairs must preserve native content."""
from copy import deepcopy
import json
from pathlib import Path
import pymupdf as fitz
import pytest

from pdf_content_benchmark.source_grid import refine_table_candidates
from pdf_content_benchmark.source_refinement import repair_quote_glyphs,source_review_audit_preparation,validated_audit_review
from pdf_content_benchmark.storage import digest

ROOT=Path(__file__).resolve().parents[1]


def rectangle(x0,y0,x1,y1):return dict(zip(('x0','y0','x1','y1'),(x0,y0,x1,y1)))


def quote_case():
    lines=[{'region_id':f'N{i}','kind':'native_line','text':'body paragraph words here','font_size':10,
        'bbox':rectangle(10,10+i*10,190,20+i*10)} for i in range(8)]
    lines += [{'region_id':f'Q{i}','kind':'native_line','text':'Quoted literal sentence here.','font_size':14,
        'bbox':rectangle(200,110+i*20,350,124+i*20)} for i in range(3)]
    marks=[{'region_id':'V1','kind':'compact_vector_mark','requires_source_review':True,
        'source_bbox':rectangle(200,80,225,105),'bbox':rectangle(198,78,227,107),'ref':'opening.png','sha256':'a'*64},
        {'region_id':'V2','kind':'compact_vector_mark','requires_source_review':True,
        'source_bbox':rectangle(350,150,375,175),'bbox':rectangle(348,148,377,177),'ref':'closing.png','sha256':'b'*64}]
    p={'pdf_page_number':1,'source_regions':lines,'source_images':[{'ref':m['ref'],'bbox':m['bbox']} for m in marks],
        'visual_coverage':{'regions':marks}}
    page={'pdf_page_number':1,'blocks':[{'block_id':'quote','block_type':'paragraph',
        'text':'Quoted literal sentence here.\nQuoted literal sentence here.\nQuoted literal sentence here.',
        'source_region_ids':['Q0','Q1','Q2'],'extraction_method':'native_text','source_image_ref':None,
        'table':None,'list_items':[]}]}
    evidence={'visual':{'V1':{'classification':'quotation_mark','text':'“'},'V2':{'classification':'quotation_mark','text':'”'}}}
    targets={'visual_targets':[{'region_id':m['region_id'],'bbox':m['source_bbox'],
        'context_bbox':rectangle(190,70,390,190)} for m in marks]}
    return page,p,evidence,targets


def test_quote_repair_adds_literal_glyphs_without_rewriting_any_words():
    page,p,e,t=quote_case();before=deepcopy(page);fixed,changes=repair_quote_glyphs(page,p,e,t)
    assert page==before and fixed['blocks'][0]['text']=='“'+page['blocks'][0]['text']+'”'
    assert len(changes)==2 and all(c['original_wording_preserved'] for c in changes)
    assert fixed['blocks'][0]['source_region_ids']==['Q0','Q1','Q2','V1','V2']
    again,notes=repair_quote_glyphs(fixed,p,e,t)
    assert again==fixed


@pytest.mark.parametrize('mutation',['no_native_ids','ambiguous_block','no_quote_typography','remote_glyph','not_a_quote'])
def test_no_invented_or_ambiguous_quote_placement(mutation):
    page,p,e,t=quote_case()
    if mutation=='no_native_ids':page['blocks'][0]['source_region_ids']=[]
    if mutation=='ambiguous_block':page['blocks'].append(deepcopy(page['blocks'][0]))
    if mutation=='no_quote_typography':
        for r in p['source_regions']:r['font_size']=10
    if mutation=='remote_glyph':
        for x in t['visual_targets']:x['bbox']=rectangle(10,600,20,620)
    if mutation=='not_a_quote':
        for v in e['visual'].values():v['classification']='literal_text'
    fixed,changes=repair_quote_glyphs(page,p,e,t)
    assert fixed==page and not changes


def test_positive_quote_requires_citation_and_literal_edge_retention():
    page,p,e,t=quote_case();fixed,_=repair_quote_glyphs(page,p,e,t)
    result,decisions=source_review_audit_preparation(fixed,p,e)
    assert len(decisions)==2 and all(not r['requires_source_review'] for r in result['visual_coverage']['regions'])
    fixed['blocks'][0]['source_region_ids']=[]
    result,decisions=source_review_audit_preparation(fixed,p,e)
    assert not decisions and all(r['requires_source_review'] for r in result['visual_coverage']['regions'])


def test_negative_shape_does_not_discard_the_source_visual_or_native_words():
    page,p,e,_=quote_case();e={'visual':{'V1':{'classification':'nontext_shape','text':''}}}
    result,decisions=source_review_audit_preparation(page,p,e)
    assert not decisions
    page['blocks'][0]['source_image_ref']='opening.png'
    result,decisions=source_review_audit_preparation(page,p,e)
    assert decisions and result['source_regions']==p['source_regions']
    assert result['source_images']==p['source_images'] and page['blocks'][0]['text']


def test_literal_character_elsewhere_in_a_table_does_not_locate_an_outlined_glyph():
    page,p,e,_=quote_case();page['blocks'][0].update(block_type='table',text='2',source_region_ids=['V1'])
    e={'visual':{'V1':{'classification':'literal_text','text':'2'}}}
    result,decisions=source_review_audit_preparation(page,p,e)
    assert not decisions and result['visual_coverage']['regions'][0]['requires_source_review']


@pytest.mark.parametrize('number,rows,cols',[(40,18,4),(41,8,4),(19,2,3),(22,2,3),(28,2,3)])
def test_actual_source_table_geometry_keeps_uncertain_prose_panels(number,rows,cols):
    run=ROOT/'outputs/2026-10-20_full_gpt-6-luna_rules-v4_1'
    if not run.exists():pytest.skip('Local source fixture is unavailable')
    prepared=json.loads((run/f'pdf/pages/{number:05d}.json').read_text());before=digest(prepared)
    with fitz.open(run/'source.pdf') as d:result=refine_table_candidates(d[number-1],prepared)
    table=result['table_detection_candidates'][0]
    assert digest(prepared)==before and (table['row_count'],table['column_count'])==(rows,cols)
    assert table['structure_supplied']==(number in [40,41])
    if number in [40,41]:
        assert len(table['rows'])==rows and all(len(row)==cols for row in table['rows'])
        assert 'original_detector_grid' not in result['table_hints'][0]
        assert not result['painted_table_geometry']['text_complete_certified']
        assert result['source_regions']==prepared['source_regions']


@pytest.mark.parametrize('number',[2,17,19,22,28,30,40,41,44])
def test_actual_source_only_reviews_bind_to_revised_preparation(number):
    root=ROOT/'outputs/2026-10-20_sentence_scope_source-v5'
    if not root.exists():pytest.skip('Local reviewed source fixture is unavailable')
    p=json.loads((root/f'pdf/pages/{number:05d}.json').read_text())
    e=validated_audit_review(p)
    assert e['pdf_page_number']==number and not e['human_reviewed']
    if number in [19,22,28]:
        assert not p['table_detection_candidates']
        assert p['source_machine_review']['changes'][0]['kind']=='native_quote_portrait_panel'
    broken=deepcopy(p);broken['source_machine_review']['evidence_sha256']='0'*64
    with pytest.raises(ValueError):validated_audit_review(broken)


def test_standalone_source_glyph_is_not_duplicated_in_prose():
    page,p,e,t=quote_case()
    page['blocks'].append({'block_id':'existing','block_type':'other','text':'“','source_region_ids':['V1']})
    fixed,changes=repair_quote_glyphs(page,p,e,t)
    assert not fixed['blocks'][0]['text'].startswith('“')
    assert all(c['region_id']!='V1' for c in changes)
