from copy import deepcopy
import json
from types import SimpleNamespace

import pymupdf as fitz
import pytest

from policy_mapping_v2.workflow import controller
from policy_mapping_v2.extraction.docling_stage import assemble_page
from policy_mapping_v2.extraction.importer import import_documents
from policy_mapping_v2.workflow.storage import atomic_record, digest, read_json
from policy_mapping_v2.extraction.text_quality import (
    TextPatch,
    TextPatches,
    TextRepairer,
    apply_patches,
    assess,
    confirmed_artifact,
    ocr_page,
)


def source_page():
    raw={'body':{'children':[{'$ref':'#/texts/0'},{'$ref':'#/texts/1'},{'$ref':'#/texts/2'}]},
         'texts':[{'self_ref':f'#/texts/{i}','label':'text','text':text,
             'prov':[{'page_no':1,'bbox':dict(l=20,t=y,r=280,b=y+12)}]}
             for i,(text,y) in enumerate([
                 ('implied or written warranty concerning animal feedstuff;',80),
                 ('ynibuluni odoea dooiasvi',100),
                 ('the methods for sterilization of bones and other substances;',120)])]}
    page=assemble_page(raw,1,300,400)
    page['blocks'][1]['uncertainty_notes']=['Low-confidence local OCR line requires source-image repair.']
    page['status']='partial'
    page['uncertainty_notes']=['Text quality: unresolved text retained with source image.']
    return page


def artifact_patch(page,**updates):
    return TextPatches(repairs=[TextPatch(**{'block_id':page['blocks'][1]['block_id'], 'text':'', 'unreadable':False,
        'explanation':'Incidental mirrored show-through between intact foreground clauses.',
        'content_assessment':'scan_artifact','classification_confidence':.99,'foreground_text_present':False,
        'surrounding_content_complete':True,
        'visual_evidence':'Faint mirrored marks between intact foreground lines; no foreground letters overlap the target.',
        **updates})])


def test_confirmed_artifact_preserves_source_and_original_ocr_but_not_as_missing_text():
    page=source_page(); original=deepcopy(page['blocks'][1])
    result,pending=apply_patches(page,[original['block_id']],artifact_patch(page))
    block=result['blocks'][1]
    assert not pending and block['text']=='' and block['block_type']=='other'
    assert block['bbox']==original['bbox'] and block['source_image_ref']==original['source_image_ref']
    assert block['source_region_ids']==original['source_region_ids']
    receipt=confirmed_artifact(block)
    assert receipt['original_ocr_text']==original['text']
    assert receipt['decision']['content_assessment']=='scan_artifact'
    assert result['blocks'][0]==page['blocks'][0] and result['blocks'][2]==page['blocks'][2]
    assert not assess(result)['needs_repair']


@pytest.mark.parametrize('updates',[
    {'classification_confidence':.89}, {'foreground_text_present':True}, {'foreground_text_present':None},
    {'surrounding_content_complete':False}, {'visual_evidence':''}, {'text':'17.7'}, {'unreadable':True},
])
def test_artifact_exclusion_requires_all_affirmative_evidence(updates):
    page=source_page();result,pending=apply_patches(page,[page['blocks'][1]['block_id']],artifact_patch(page,**updates))
    assert pending and result['status']=='partial'
    assert result['blocks'][1]['text']==page['blocks'][1]['text']
    assert confirmed_artifact(result['blocks'][1]) is None


@pytest.mark.parametrize('kind',['heading','title','list','footnote','caption','header','footer','page_label'])
def test_labeled_foreground_content_cannot_be_discarded_as_irrelevant(kind):
    page=source_page();page['blocks'][1]['block_type']=kind
    result,pending=apply_patches(page,[page['blocks'][1]['block_id']],artifact_patch(page))
    assert pending and result['blocks'][1]['text']==page['blocks'][1]['text']


def test_ordinary_readable_text_and_large_paragraph_cannot_be_excluded():
    page=source_page();target=page['blocks'][1]
    target.update(text='Firew Tegegne / President, Bahir Dar University.',uncertainty_notes=[])
    result,pending=apply_patches(page,[target['block_id']],artifact_patch(page))
    assert pending and result['blocks'][1]['text']==target['text']
    page=source_page();page['blocks'][1]['bbox']['y1']=160
    result,pending=apply_patches(page,[page['blocks'][1]['block_id']],artifact_patch(page))
    assert pending and result['blocks'][1]['text']==page['blocks'][1]['text']


def test_uncertain_or_unreadable_source_content_remains_partial():
    page=source_page();identity=page['blocks'][1]['block_id']
    for assessment,wording,unreadable in [('uncertain','partly visible text',False),('source_content','[unreadable]',True)]:
        patch=TextPatches(repairs=[dict(block_id=identity,text=wording,unreadable=unreadable,
            explanation='Foreground may contain a footnote or numeric value.',content_assessment=assessment,
            classification_confidence=.6,foreground_text_present=True,surrounding_content_complete=False,
            visual_evidence='Faint foreground characters are visible.')])
        result,pending=apply_patches(page,[identity],patch)
        assert pending==[identity] and result['status']=='partial' and assess(result)['needs_repair']
        assert not confirmed_artifact(result['blocks'][1])


def test_legacy_response_never_authorizes_noise_exclusion_and_schema_has_no_defaults():
    patch=TextPatch(block_id='old',text='[unreadable]',unreadable=True,explanation='Old scan noise note.')
    assert patch.content_assessment=='source_content' and patch.classification_confidence==0
    from openai.lib._pydantic import to_strict_json_schema
    schema=to_strict_json_schema(TextPatches)
    properties=schema['$defs']['TextPatch']['properties']
    assert set(properties)==set(schema['$defs']['TextPatch']['required'])
    assert not any('default' in value for value in properties.values())


def test_artifact_receipt_survives_ocr_reading_order_and_keeps_source_region():
    page=source_page();clean,_=apply_patches(page,[page['blocks'][1]['block_id']],artifact_patch(page))
    with fitz.open() as pdf:
        original=pdf.new_page(width=300,height=400)
        line={'text':page['blocks'][0]['text'],'confidence':.99,'polygon':[[20,50],[280,50],[280,62],[20,62]]}
        result,_,_=ocr_page(clean,original,[line],1,1)
    artifacts=[b for b in result['blocks'] if confirmed_artifact(b)]
    assert len(artifacts)==1 and artifacts[0]['source_region_ids']==clean['blocks'][1]['source_region_ids']


def test_stage_one_artifact_then_stage_two_keeps_content_readable_without_api(tmp_path):
    class BrokenOcr:
        def recognize(self,path):raise RuntimeError('scripted unreadable local OCR')
    page=source_page()
    repairer=TextRepairer({},engine=BrokenOcr(),vision=lambda *args:artifact_patch(page))
    with fitz.open() as pdf:
        original=pdf.new_page(width=300,height=400)
        original.insert_text((20,90),page['blocks'][0]['text'],fontsize=8)
        original.insert_text((20,130),page['blocks'][2]['text'],fontsize=8)
        after,report=repairer.repair(page,original,tmp_path)
        data=pdf.tobytes()
    assert after['status']=='complete'
    assert report['region_assessments'][0]['outcome']=='incidental_artifact_retained'
    assert report['incidental_artifact_block_ids']==[page['blocks'][1]['block_id']]
    content={'schema_version':'pdf-content-v1','document_id':'PDF-test','filename':'sample.pdf',
        'pdf_sha256':digest(data),'total_pdf_pages':1,'bbox_coordinate_system':'PDF points; top-left origin','pages':[after]}
    (tmp_path/'source.pdf').write_bytes(data)
    atomic_record(tmp_path/'assembled.md',content)
    imported=import_documents([tmp_path/'assembled.md'],tmp_path/'imported',defer_reproducible_images=True)
    doc=imported['documents'][0];unit=doc['units'][0]
    assert doc['status']=='complete' and not imported['partial']
    assert '[unreadable]' not in unit['text'] and page['blocks'][1]['text'] not in unit['text']
    assert page['blocks'][0]['text'] in unit['text'] and page['blocks'][2]['text'] in unit['text']
    metadata=json.loads(unit['metadata']['incidental_scan_artifacts'])
    assert metadata[0]['blocks_readable_content_screening'] is False
    assert unit['metadata']['extraction_status']=='complete' and not unit['unreadable']
    assert not any('extraction status partial' in warning for warning in doc['warnings'])
    assert read_json(tmp_path/'quality/page-00001.md')['before']==page
    assert (tmp_path/'source.pdf').read_bytes()==data
