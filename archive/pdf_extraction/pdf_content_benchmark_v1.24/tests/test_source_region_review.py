"""Source-only isolation, evidence binding, durable limits and fail-closed agreement."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
from threading import Lock

import pymupdf as fitz
import pytest

from pdf_content_benchmark import source_review as review
from pdf_content_benchmark.storage import atomic_json,digest
from pdf_content_benchmark.validation import review_source_regions as tool


def source(tmp_path):
    root=tmp_path/'source';root.mkdir();pdf=fitz.open();page=pdf.new_page(width=240,height=200)
    page.draw_rect((10,10,230,160),color=None,fill=(.9,.8,.5))
    page.draw_polyline([(50,40),(60,40),(60,55),(55,62),(50,60)],closePath=True,fill=(0,0,0))
    page.insert_text((70,55),'NATIVE_WORDS_NOT_SENT_AS_TEXT',fontsize=6)
    bitmap=fitz.Pixmap(fitz.csRGB,fitz.IRect(0,0,30,30),False);bitmap.clear_with(150)
    page.insert_image((20,80,60,120),pixmap=bitmap)
    pdf.save(root/'source.pdf');pdf.close()
    with fitz.open(root/'source.pdf') as doc:
        bbox=review.box(doc[0].get_drawings()[1]['rect']);ib=review.box(doc[0].get_image_info()[0]['bbox'])
    prepared={'pdf_page_number':1,'source_regions':[{'region_id':'I0001','kind':'embedded_image','bbox':ib}],
        'table_detection_candidates':[{'table_id':'T0001','bbox':review.box(fitz.Rect(10,10,230,160)),
            'row_count':2,'column_count':2,'structure_supplied':False}],
        'visual_coverage':{'regions':[{'region_id':'VR0001','kind':'compact_vector_mark','source_drawing_index':1,'source_bbox':bbox}]},
        'picture_scope_candidates':[{'picture_region_id':'I0001','bbox':ib,'candidate_kind':'picture','source_image_ref':'pdf/images/original.png'}]}
    prepared['prepared_page_sha256']=digest(prepared);atomic_json(root/'pdf/pages/00001.json',prepared)
    atomic_json(root/'run.json',{'document':{'pdf_sha256':digest((root/'source.pdf').read_bytes())},'pricing_snapshot':{'models':[]}})
    # These values must never appear in the source-review request.
    atomic_json(root/'model-results.json',{'text':'PRIOR_MODEL_ANSWER_SECRET'})
    return root,prepared


@pytest.fixture
def prepared(tmp_path):
    root,page=source(tmp_path);directory=tmp_path/'review';plan=tool.prepare(directory,root,[1])
    return directory,plan,page


def output():
    return {'pdf_page_number':1,'visual_findings':[{'region_id':'VR0001','classification':'quotation_mark',
        'text':'“','certainty':'clear','uncertainty_notes':[]}],
        'table_findings':[{'table_id':'T0001','classification':'native_text_panel','reason':'Portrait and prose',
            'certainty':'clear','uncertainty_notes':[]}],
        'image_findings':[{'picture_region_id':'I0001','classification':'document_background','picture_scope':'no_text',
            'readable_text':'','sentence_quotes':[],'certainty':'clear','uncertainty_notes':[]}]}


def factory(values,sent,check=None):
    lock=Lock();counter=[0]
    def build(key,parameters):
        with lock:counter[0]+=1;identity=counter[0]
        def create(**request):
            if check:check()
            with lock:
                sent.append(deepcopy(request));value=values.pop(0)
            if isinstance(value,Exception):raise value
            raw={'model':tool.MODEL,'id':f'offline-{identity}','status':'completed',
                'output_text':json.dumps(value),'usage':None}
            return SimpleNamespace(**raw,model_dump=lambda **_:raw)
        return SimpleNamespace(responses=SimpleNamespace(create=create),close=lambda:None)
    return build


def test_source_input_contains_only_pdf_pixels_geometry_and_target_ids(prepared):
    directory,plan,page=prepared;tool.validate(directory)
    shared=tool.read(directory/plan['pages']['1']['input_file'])
    text=json.dumps(shared)
    assert 'PRIOR_MODEL_ANSWER_SECRET' not in text
    assert 'NATIVE_WORDS_NOT_SENT_AS_TEXT' not in text
    assert 'reference_answers' not in text
    target=plan['pages']['1']['targets']['image_targets'][0]
    assert target['raw_bitmap_xref']>0 and target['raw_bitmap_sha256']
    assert all(not plan[k] for k in ('human_reviewed','fidelity_certified','automatic_resume'))
    assert plan['input_kinds']['source_geometry'] and not plan['input_kinds']['native_text']


def test_exact_source_region_agreement_is_not_human_approval(prepared):
    _,plan,_=prepared;targets=plan['pages']['1']['targets']
    result=review.consensus([output(),output()],targets,1)
    assert not result['issues'] and result['visual']['VR0001']['text']=='“'
    assert not result['human_reviewed'] and not result['fidelity_certified'] and not result['text_absence_certified']


@pytest.mark.parametrize('mutation',['uncertain','notes','unknown','different_text','nontext_with_text',
    'no_bitmap','different_scope','unquoted_sentence','invented_quote'])
def test_uncertainty_conflicts_and_semantic_contradictions_remain_unresolved(prepared,mutation):
    _,plan,_=prepared;targets=deepcopy(plan['pages']['1']['targets']);a=output();b=output()
    if mutation=='uncertain':b['visual_findings'][0]['certainty']='uncertain'
    if mutation=='notes':b['visual_findings'][0]['uncertainty_notes']=['ambiguous']
    if mutation=='unknown':b['visual_findings'][0]['classification']='unknown'
    if mutation=='different_text':b['visual_findings'][0]['text']='”'
    if mutation=='nontext_with_text':
        for x in (a,b):x['visual_findings'][0]['classification']='nontext_shape'
    if mutation=='no_bitmap':targets['image_targets'][0].pop('raw_bitmap_ref')
    if mutation=='different_scope':b['image_findings'][0]['picture_scope']='incidental_text'
    if mutation in ('unquoted_sentence','invented_quote'):
        for x in (a,b):x['image_findings'][0].update(classification='picture',picture_scope='sentence_text',
            readable_text='Visible sentence.',sentence_quotes=[] if mutation=='unquoted_sentence' else ['Invented sentence.'])
    assert review.consensus([a,b],targets,1)['issues']


@pytest.mark.parametrize('mutation',['wrong_page','duplicate','missing','unknown_id'])
def test_page_and_inventory_identity_are_exact(prepared,mutation):
    _,plan,_=prepared;a=output();b=output()
    if mutation=='wrong_page':b['pdf_page_number']=2
    if mutation=='duplicate':b['visual_findings']*=2
    if mutation=='missing':b['visual_findings']=[]
    if mutation=='unknown_id':b['visual_findings'][0]['region_id']='VR9999'
    with pytest.raises(ValueError):review.consensus([a,b],plan['pages']['1']['targets'],1)


def test_two_calls_reserve_before_http_and_freeze_identical_inputs(prepared):
    directory,plan,page=prepared;sent=[]
    def check():assert tool.read(directory/'request-budget.json')['reservations']
    result=tool.extract(directory,api_key='offline',client_factory=factory([output(),output()],sent,check),progress=lambda _:None)
    assert len(sent)==2 and sent[0]==sent[1] and result['api_requests_reserved']==2
    assert not result['page_acceptance_changed']
    evidence=review.load_review(directory,page,directory/'source.pdf')
    assert evidence['response_ids'] and not evidence['issues']
    with pytest.raises(ValueError,match='already attempted'):tool.extract(directory,api_key='offline')


def test_failed_call_consumes_slot_and_other_reading_is_preserved(prepared):
    directory,_,_=prepared;sent=[]
    result=tool.extract(directory,api_key='offline',client_factory=factory([RuntimeError('offline failure'),output()],sent),progress=lambda _:None)
    assert len(sent)==2 and result['api_requests_reserved']==2
    records=[tool.read(p) for p in (directory/'results').glob('*.json')]
    assert sorted(r['status'] for r in records)==['failed','succeeded']
    assert all(r['refunded_on_failure'] is False for r in tool.read(directory/'request-budget.json')['reservations'])


@pytest.mark.parametrize('mutation',['pixels','request','prepared','code','pdf','budget'])
def test_frozen_evidence_tampering_blocks_http(prepared,mutation):
    directory,plan,_=prepared
    if mutation=='pixels':path=directory/next(iter(plan['pages']['1']['assets']));path.write_bytes(b'bad')
    if mutation=='request':
        path=directory/plan['pages']['1']['input_file'];value=tool.read(path);value['instructions']='tampered';atomic_json(path,value)
    if mutation=='prepared':
        path=directory/plan['pages']['1']['prepared_file'];value=tool.read(path);value['pdf_page_number']=2;atomic_json(path,value)
    if mutation=='code':(directory/'code'/next(iter(plan['code']['files']))).write_text('tampered')
    if mutation=='pdf':(directory/'source.pdf').write_bytes(b'tampered')
    if mutation=='budget':
        value=tool.read(directory/'request-budget.json');value['maximum']=3;atomic_json(directory/'request-budget.json',value)
    with pytest.raises(ValueError):tool.validate(directory)


def test_completed_response_tamper_rejected(prepared):
    directory,_,page=prepared
    tool.extract(directory,api_key='offline',client_factory=factory([output(),output()],[]),progress=lambda _:None)
    path=directory/'results/00001-source-a.json';value=tool.read(path);value['output']['visual_findings'][0]['text']='Z';atomic_json(path,value)
    with pytest.raises(ValueError):review.load_review(directory,page,directory/'source.pdf')


def test_nested_path_primitives_have_stable_json_serialization():
    drawing={'rect':fitz.Rect(1,2,3,4),'type':'f','fill':(0,0,0),
        'items':[('qu',fitz.Rect(1,2,3,4).quad),('re',fitz.Rect(1,2,3,4),1)]}
    assert digest(review._drawing(drawing))==digest(review._drawing(drawing))
