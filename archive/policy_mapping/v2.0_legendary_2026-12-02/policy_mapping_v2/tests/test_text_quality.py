from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace

import pymupdf as fitz
import pytest

from policy_mapping_v2.extraction import docling_stage as ds
from policy_mapping_v2.workflow.errors import WorkflowBudgetReached, WorkflowStopped
from policy_mapping_v2.workflow.storage import read_json
from policy_mapping_v2.extraction.text_quality import (
    TextPatches,
    TextRepairer,
    apply_patches,
    assess,
    normalize_repair,
    ocr_page,
    region_images,
    retention,
    vision_callback,
)


def page(text='The Authority shall regulate animal feed production and sale.', number=20):
    raw = {'body': {'children': [{'$ref': '#/texts/0'}]}, 'texts': [{
        'self_ref': '#/texts/0', 'label': 'text', 'text': text,
        'prov': [{'page_no': 1, 'bbox': {'l': 20, 't': 30, 'r': 280, 'b': 60}}]}]}
    return ds.assemble_page(raw, number, 300, 400)


def line(text, *, y=30, confidence=.99):
    return {'text': text, 'polygon': [[20,y],[280,y],[280,y+30],[20,y+30]], 'confidence': confidence}


def damaged():
    return page('The Authority shall ^ conipel the fhta uctiOn ^ of ta y fOrtta perfota ahCepf ta .fu^ dons;. ^ ^')


class Engine:
    def __init__(self, lines): self.lines, self.calls, self.snapshot = lines, 0, {'engine': 'scripted-local'}
    def recognize(self, path):
        self.calls += 1
        assert Path(path).is_file()
        return self.lines


@pytest.mark.parametrize('kind', ['picture', 'chart'])
def test_retained_visual_alone_does_not_make_readable_page_partial(kind):
    raw = {'pictures': [{'self_ref':'#/pictures/0', 'label':kind,
        'prov':[{'page_no':1,'bbox':{'l':10,'t':10,'r':80,'b':80}}]}]}
    result = ds.assemble_page(raw, 34, 300, 400)
    assert result['status'] == 'complete'
    assert result['blocks'][0]['source_image_ref'] == 'pdf/images/page-00034.png'
    assert 'retained' in result['blocks'][0]['uncertainty_notes'][0]


@pytest.mark.parametrize('text', [
    'K EN YA GA Z E TTE SUPPL EMEN T',
    '(f) provide market intelligence using data collection and other so u r c e s ;',
    'L’autorité réglemente la production et la vente des aliments pour animaux.',
    'መንግሥት የእንስሳት ምርትን ያበረታታል።',
    '(m)register and license dealers in livestock inputs and livestock products;',
])
def test_typography_clause_spacing_and_non_english_text_do_not_trigger_paid_repair(text):
    assert not assess(page(text))['needs_repair']


def test_real_body_damage_and_same_column_order_failure_are_routed():
    assert assess(damaged())['needs_repair']
    result = page()
    first = result['blocks'][0]
    first['bbox'].update(y0=200, y1=230)
    second = deepcopy(first)
    second.update(block_id='P00020-B00002', reading_order=1, bbox=dict(x0=20,y0=50,x1=280,y1=80))
    result['blocks'].append(second)
    assert 'backwards' in assess(result)['reasons'][0]
    second['bbox'].update(x0=300,x1=560)
    assert not assess(result)['needs_repair']


def test_full_page_scan_without_transcription_is_not_mislabeled_complete():
    raw={'pictures':[{'self_ref':'#/pictures/0','label':'picture',
        'prov':[{'page_no':1,'bbox':{'l':0,'t':0,'r':595,'b':842}}]}]}
    result=ds.assemble_page(raw,1,595,842)
    assert result['status']=='partial'
    assert assess(result)['needs_repair']


def test_cleaner_shorter_response_cannot_drop_readable_paragraphs():
    before = page('Regulate animal feed. Register breeding animals. Establish testing laboratories. Publish inspection standards.')
    after = page('Regulate animal feed.')
    assert not retention(before, after)['passed']
    assert retention(page('The l ivestock identification system requires animal registration.'),
                     page('The livestock identification system requires animal registration.'))['passed']


def test_measured_ocr_maps_pixels_to_actual_pdf_page_and_retains_visuals():
    source = page()
    visual = deepcopy(source['blocks'][0])
    visual.update(block_type='image', text='', block_id='P00020-B00002', reading_order=1)
    source['blocks'].append(visual)
    with fitz.open() as pdf:
        original = pdf.new_page(width=300,height=400)
        result, pending, _ = ocr_page(source, original, [line('Authority shall register breeding animals.')], 2, 2)
    prose = next(b for b in result['blocks'] if b['extraction_method'] == 'ocr')
    assert prose['pdf_page_number'] == 20
    assert prose['bbox'] == dict(x0=10.,y0=15.,x1=140.,y1=30.)
    assert any(b['block_type']=='image' for b in result['blocks'])
    assert not pending


def test_table_fallback_keeps_its_image_routing_and_cells_during_prose_repair():
    source=page()
    fallback=deepcopy(source['blocks'][0])
    fallback.update(block_id='P00020-B00002',reading_order=1,block_type='other',text='Row | 17.7 | Partner',
        bbox=dict(x0=20,y0=200,x1=280,y1=300),
        uncertainty_notes=['Docling table fallback: unsupported cell topology'],
        visual_extraction_notes='Docling table fallback; original image required for row relationships.')
    source['blocks'].append(fallback)
    with fitz.open() as pdf:
        result,_,_=ocr_page(source,pdf.new_page(width=300,height=400),
            [line('The Authority shall regulate feed production.'),line('Flattened table row',y=230)],1,1)
    retained=next(b for b in result['blocks'] if b['block_type']=='other')
    assert retained['text']==fallback['text']
    assert retained['visual_extraction_notes']==fallback['visual_extraction_notes']
    assert all(b['text']!='Flattened table row' for b in result['blocks'])


def test_patches_cannot_drop_or_edit_unassigned_blocks_or_invent_geometry():
    source = damaged()
    second = deepcopy(source['blocks'][0])
    second.update(block_id='P00020-B00002', reading_order=1, text='Keep the original neighboring clause.')
    source['blocks'].append(second)
    assigned = [source['blocks'][0]['block_id']]
    wording = 'compel the production of any information required for the performance of its functions;'
    result, pending = apply_patches(source, assigned, TextPatches(repairs=[dict(
        block_id=assigned[0],text=wording,unreadable=False,explanation='Visible in source region.')]))
    assert result['blocks'][1] == source['blocks'][1]
    assert result['blocks'][0]['bbox'] == source['blocks'][0]['bbox']
    assert result['blocks'][0]['extraction_method'] == 'vision'
    assert not pending and source['blocks'][0]['text'] != wording
    for repairs in ([], [dict(block_id='invented', text=wording, unreadable=False, explanation='')]):
        with pytest.raises(ValueError, match='block IDs'):
            apply_patches(source, assigned, TextPatches(repairs=repairs))


def test_local_failure_then_unavailable_vision_preserves_partial_text_and_audit(tmp_path):
    class Broken:
        def recognize(self, path): raise RuntimeError('offline models unavailable')
    source = damaged()
    with fitz.open() as pdf:
        result, receipt = TextRepairer({},engine=Broken()).repair(source,pdf.new_page(width=300,height=400),tmp_path)
    assert result['status'] == 'partial'
    assert result['blocks'][0]['text'] == source['blocks'][0]['text']
    assert receipt['status'] == 'unresolved'
    assert read_json(tmp_path/'quality/page-00020.md')['before'] == source


def test_successful_local_repair_clears_only_its_own_warning(tmp_path):
    wording = 'The Authority shall compel the production of any information required for the performance of its functions.'
    source = damaged()
    with fitz.open() as pdf:
        result, receipt = TextRepairer({},engine=Engine([line(wording)])).repair(source,
            pdf.new_page(width=300,height=400),tmp_path)
    assert result['status'] == 'complete' and receipt['status'] == 'repaired'
    assert result['blocks'][0]['extraction_method'] == 'ocr'
    source['uncertainty_notes'].append('Docling reported partial conversion.')
    with fitz.open() as pdf:
        result, _ = TextRepairer({},engine=Engine([line(wording)])).repair(source,
            pdf.new_page(width=300,height=400),tmp_path/'second')
    assert result['status'] == 'partial'


def test_vision_page_cap_prevents_unbounded_fallback(tmp_path):
    class Broken:
        def recognize(self, path): raise RuntimeError('failed local OCR')
    calls = []
    def vision(source, original, identities):
        calls.append(identities)
        return TextPatches(repairs=[dict(block_id=identity,
            text='The Authority shall compel the production of required information.', unreadable=False, explanation='Source image.')
            for identity in identities])
    repairer = TextRepairer({'max_vision_pages':1},engine=Broken(),vision=vision)
    with fitz.open() as pdf:
        original = pdf.new_page(width=300,height=400)
        first, _ = repairer.repair(damaged(),original,tmp_path/'first')
        second, _ = repairer.repair(damaged(),original,tmp_path/'second')
    assert first['status']=='complete' and second['status']=='partial' and len(calls)==1


@pytest.mark.parametrize('exception', [WorkflowStopped, WorkflowBudgetReached])
def test_cancellation_and_budget_limits_are_not_swallowed(tmp_path, exception):
    def cancel(): raise exception('stop')
    with fitz.open() as pdf, pytest.raises(exception):
        TextRepairer({},engine=Engine([]),check_cancel=cancel).repair(damaged(),pdf.new_page(),tmp_path)


def test_repair_settings_reject_unbounded_or_credential_fields():
    for invalid in ({'dpi':1000}, {'max_vision_pages':101}, {'api_key':'secret'}, {'enabled':1}):
        with pytest.raises(ValueError): normalize_repair(invalid)


def test_credentials_availability_does_not_change_source_checkpoint_identity():
    parameters={'provider':'openai','model':'gpt-6-luna','reasoning_effort':'high'}
    before=TextRepairer({},engine=Engine([]),vision_parameters=parameters)
    after=TextRepairer({},engine=Engine([]),vision=lambda *_:None,vision_parameters=parameters)
    assert before.snapshot()==after.snapshot()


def test_selected_reader_transport_logs_and_counts_the_repair_request(tmp_path):
    from policy_mapping_v2.workflow.controller import normalize_settings
    class Logger:
        run_id = 'text-repair-test'
        def __init__(self): self.events, self.calls = [], []
        def log_event(self, **event): self.events.append(event)
        def log_agent_call(self, **call): self.calls.append(call); return 'event-1'
    logger, requests, claims = Logger(), [], []
    def respond(**body):
        requests.append(body)
        payload = json.loads(body['input'][0]['content'][0]['text'])
        repairs = [dict(block_id=b['block_id'],text='The Authority shall compel the production of required information.',
                        unreadable=False,explanation='Visible in the original region.') for b in payload['regions_to_repair']]
        values = dict(status='completed',model=body['model'],output_text=json.dumps({'repairs':repairs}),
                      usage={'input_tokens':100,'output_tokens':40,'total_tokens':140})
        return SimpleNamespace(**values,model_dump=lambda **_: values)
    callback, close = vision_callback({'settings':normalize_settings(), 'run_dir':tmp_path,
        'logger':logger,'before_call':lambda **call:claims.append(call),'check_cancel':lambda:None,
        'repair_source_id':'D001'}, {'openai':'fake-test-key'},
        client_factory=lambda *_:SimpleNamespace(responses=SimpleNamespace(create=respond),close=lambda:None))
    try:
        with fitz.open() as pdf:
            original=pdf.new_page(width=300,height=400)
            result=callback(damaged(),original,['P00020-B00001'])
    finally:
        close()
    assert result.repairs and len(requests)==len(claims)==len(logger.calls)==1
    assert requests[0]['model']=='gpt-6-luna'
    assert logger.calls[0]['pipeline_stage']=='pdf'
    assert logger.calls[0]['agent_name']=='pdf_text_repair'
    assert list((tmp_path/'calls').glob('*.md'))
    images=[part for part in requests[0]['input'][0]['content'] if part['type']=='input_image']
    assert len(images)==2
    assert 'target_crop' in requests[0]['input'][0]['content'][1]['text']
    assert callback.parameters['attempts']==1


def test_no_cloud_callback_without_key_or_in_local_edition(tmp_path):
    from policy_mapping_v2.workflow.controller import normalize_settings
    context={'settings':normalize_settings()}
    assert vision_callback(context,{})[0] is None
    context['settings']['table_reader']['provider']='local'
    assert vision_callback(context,{'local':'unused'})[0] is None


def registration_page():
    result=page(number=60)
    template=result['blocks'][0]
    entries=[('85.(1) Every livestock breeder shall identify and',100),
             ('(4) The Authority may, in accordance with the',250),
             ('ion tton n on on esonn tosrn',280),
             ('renewal of registration of an animal identification under',310)]
    result['blocks']=[]
    for index,(text,y) in enumerate(entries):
        block=deepcopy(template)
        block.update(block_id=f'P00060-B{index+1:05d}',reading_order=index,text=text,
                     bbox=dict(x0=20,y0=y,x1=280,y1=y+20))
        result['blocks'].append(block)
    return result


def test_wrong_line_from_other_clause_cannot_be_marked_complete():
    source=registration_page()
    target=source['blocks'][2]['block_id']
    response=TextPatches(repairs=[dict(block_id=target,
        text='85. (1) Every livestock breeder shall identify and',unreadable=False,explanation='Wrong visible line.')])
    result,pending=apply_patches(source,[target],response)
    assert pending==[target] and result['status']=='partial'
    assert result['blocks'][2]['text']==source['blocks'][2]['text']
    assert 'another source region' in result['blocks'][2]['uncertainty_notes'][0]
    assert assess(result)['needs_repair']


def test_correct_registration_line_survives_guard_with_neighbors_unchanged():
    source=registration_page()
    target=source['blocks'][2]['block_id']
    response=TextPatches(repairs=[dict(block_id=target,
        text='regulations, impose conditions on the registration or',unreadable=False,explanation='Verified target crop.')])
    result,pending=apply_patches(source,[target],response)
    assert not pending
    assert result['blocks'][0:2]==source['blocks'][0:2]
    assert result['blocks'][3]==source['blocks'][3]


def test_rejected_region_does_not_discard_valid_sibling_patch():
    source=registration_page()
    assigned=[b['block_id'] for b in source['blocks'][1:3]]
    response=TextPatches(repairs=[
        dict(block_id=assigned[0],text=source['blocks'][1]['text'],unreadable=False,explanation='Valid line.'),
        dict(block_id=assigned[1],text=source['blocks'][0]['text'],unreadable=False,explanation='Copied wrong clause.')])
    result,pending=apply_patches(source,assigned,response)
    assert pending==[assigned[1]]
    assert result['blocks'][1]['extraction_method']=='vision'
    assert result['blocks'][2]['text']==source['blocks'][2]['text']


def test_image_repair_contains_exact_crop_and_adjacent_context_only(tmp_path):
    from PIL import Image
    source=registration_page()
    with fitz.open() as pdf:
        original=pdf.new_page(width=300,height=400)
        # Place visibly separate source lines so the image bounds are testable.
        for block in source['blocks']:
            original.insert_text((25,block['bbox']['y0']+12),block['text'],fontsize=8)
        target=source['blocks'][2]
        regions=region_images(source,original,[target['block_id']],tmp_path)
    region=regions[0]
    assert region['neighboring_lines']['before']['block_id']==source['blocks'][1]['block_id']
    assert region['neighboring_lines']['after']['block_id']==source['blocks'][3]['block_id']
    assert region['target_clip'][1]>270 and region['target_clip'][3]<305
    assert region['context_clip'][1]>240 # Unrelated clause at y=100 excluded.
    with Image.open(region['paths']['target']) as target_image, Image.open(region['paths']['context']) as context_image:
        assert target_image.height<context_image.height<600


def test_unknown_geometry_cannot_send_a_guessed_region(tmp_path):
    source=registration_page()
    source['blocks'][2]['bbox']=None
    with fitz.open() as pdf,pytest.raises(ValueError,match='measured text region'):
        region_images(source,pdf.new_page(),[source['blocks'][2]['block_id']],tmp_path)


def test_reviewed_recovery_changes_only_the_exact_source_region():
    from policy_mapping_v2.extraction.text_recovery import restore_reviewed_regions
    source={'schema_version':'pdf-content-v1','document_id':'PDF-test','filename':'test.pdf',
        'pdf_sha256':'a'*64,'total_pdf_pages':60,'bbox_coordinate_system':'PDF points; top-left origin',
        'pages':[registration_page()]}
    source['pages'][0]['blocks'][2]['text']='85. (1) Every livestock breeder shall identify and'
    reference=deepcopy(source)
    reference['pages'][0]['blocks'][2]['text']='regulations, impose conditions on the registration or'
    target=source['pages'][0]['blocks'][2]['block_id']
    result,changes=restore_reviewed_regions(source,reference,60,[target])
    assert changes[0]['after']==reference['pages'][0]['blocks'][2]['text']
    assert result['pages'][0]['blocks'][:2]==source['pages'][0]['blocks'][:2]
    assert result['pages'][0]['blocks'][3:]==source['pages'][0]['blocks'][3:]
    assert source['pages'][0]['blocks'][2]['text'].startswith('85.')
    reference['pdf_sha256']='b'*64
    with pytest.raises(ValueError,match='another original PDF'):
        restore_reviewed_regions(source,reference,60,[target])
    reference['pdf_sha256']='a'*64
    reference['pages'][0]['blocks'][2]['bbox']['y0']+=1
    with pytest.raises(ValueError,match='same measured source region'):
        restore_reviewed_regions(source,reference,60,[target])


def test_reviewed_recovery_freezes_a_new_workflow_without_api_requests(tmp_path):
    from policy_mapping_v2.extraction.text_recovery import create_reviewed_recovery
    from policy_mapping_v2.workflow import controller
    from policy_mapping_v2.workflow.storage import atomic_record, digest, file_digest, saved_records
    current,reference=tmp_path/'current',tmp_path/'reference'
    current.mkdir();reference.mkdir()
    with fitz.open() as pdf:
        pdf.new_page(width=300,height=400)
        data=pdf.tobytes()
    for folder in (current,reference): (folder/'source.pdf').write_bytes(data)
    p=registration_page();p['pdf_page_number']=1
    for i,b in enumerate(p['blocks'],1):
        b.update(pdf_page_number=1,block_id=f'P00001-B{i:05d}',source_image_ref=None)
    p['blocks'][2]['text']=p['blocks'][0]['text']
    source={'schema_version':'pdf-content-v1','document_id':'PDF-test','filename':'test.pdf',
        'pdf_sha256':digest(data),'total_pdf_pages':1,'bbox_coordinate_system':'PDF points; top-left origin','pages':[p]}
    prior=deepcopy(source)
    prior['pages'][0]['blocks'][2]['text']='regulations, impose conditions on the registration or'
    atomic_record(current/'assembled.md',source)
    atomic_record(reference/'assembled.md',prior)
    parent_hash=file_digest(current/'assembled.md')
    run=create_reviewed_recovery(current/'assembled.md',reference/'assembled.md',1,['P00001-B00003'],
        country='Kenya',settings=controller.normalize_settings(),output_root=tmp_path/'runs')
    assert not saved_records(run/'calls')
    assert file_digest(current/'assembled.md')==parent_hash
    manifest=controller.load_run(run)
    assert manifest['stages']['import']['status'] in controller.SUCCESS
    assert manifest['stages']['actions']['status']=='pending'
    restored=read_json(run/'inputs/documents/D001/assembled.md')
    assert restored['pages'][0]['blocks'][2]['text']==prior['pages'][0]['blocks'][2]['text']
    assert (run/'inputs/text-repair-recovery.md').is_file()
