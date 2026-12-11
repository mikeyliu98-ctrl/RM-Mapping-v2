"""Local source decisions close specific checks without changing frozen content."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from pdf_content_benchmark.config import PreparationConfiguration
from pdf_content_benchmark.evidence import build_evidence_allowlist, resolve_source_evidence
from pdf_content_benchmark.storage import digest
from pdf_content_benchmark.two_pass import record_source_region_resolution, run_two_pass, verification_queue_decision
from .conftest import FakeClient, page
from .test_visual_policy_integration import source_pdf
from .conftest import document


@pytest.mark.parametrize('flag', ['unresolved_compact_visual_region','reading_order_structure_unresolved','reading_order_alignment_incomplete'])
def test_static_source_checks_defer_paid_verification_without_accepting(flag):
    row = {'agrees':True,'flags':[flag],'differences':[]}
    decision = verification_queue_decision(row,[page(),page()],content_rules_version=2)
    assert not decision['automatic_verification_required']
    assert decision['local_source_review_required'] and decision['deferral_is_acceptance'] is False
    assert verification_queue_decision(row,[page(),page()],content_rules_version=1)['automatic_verification_required']


@pytest.mark.parametrize('flag', ['native_text_disagreement','column_order_disagreement','visual_text_location_disagreement','new_unknown_check'])
def test_real_or_unknown_discrepancies_still_require_source_verification(flag):
    row = {'agrees':True,'flags':[flag],'differences':[]}
    assert verification_queue_decision(row,[page(),page()],content_rules_version=2)['automatic_verification_required']


def test_structure_only_deferral_requires_equal_order_labels_lists_and_tables():
    keys=('ordered_text_equal','token_occurrences_equal','table_structure_equal','list_structure_equal','printed_page_label_equal')
    row={'agrees':False,'flags':[],'differences':['content_structure'],'details':{k:True for k in keys}}
    assert not verification_queue_decision(row,[page(),page()],content_rules_version=2)['automatic_verification_required']
    for key in keys:
        changed=deepcopy(row);changed['details'][key]=False
        assert verification_queue_decision(changed,[page(),page()],content_rules_version=2)['automatic_verification_required']
    row['differences']=['text_content']
    assert verification_queue_decision(row,[page(),page()],content_rules_version=2)['automatic_verification_required']


def test_record_source_review_preserves_raw_run_and_does_not_accept_page(tmp_path,entry,monkeypatch):
    from pdf_content_benchmark import pdf_processing
    def visual(page_value,prepared,directory,config,readiness):
        full=next(i for i in prepared['source_images'] if i['kind']=='page')
        return {'version':'fixture-source-region','status':'ready','regions':[{'region_id':'VR0001',
            'kind':'compact_vector_mark','bbox':{'x0':40.,'y0':80.,'x1':100.,'y1':160.},
            'ref':full['ref'],'sha256':full['sha256'],'requires_source_review':True,'status':'unrecognized_image_fallback'}],
            'occurrences':[],'errors':[]}
    monkeypatch.setattr(pdf_processing,'prepare_visual_coverage',visual)
    run=run_two_pass(pdf_bytes=source_pdf(),filename='source.pdf',entry=entry,
        pdf_configuration=PreparationConfiguration(ocr=False),output_root=tmp_path,
        auto_verify=False,client_factory=lambda *args:FakeClient())
    root=Path(run['directory']);raw=(root/'run.json').read_bytes()
    before=deepcopy(run['workflow']['candidates']);calls=run['workflow']['reported_usage']['api_calls']
    record_source_region_resolution(run,1,region_id='VR0001',state='non_text_artwork',
        source_image_ref='pdf/images/page-00001.png',reviewer='Fixture reviewer',reason='Checked source rectangle: no text')
    assert (root/'run.json').read_bytes()==raw and run['workflow']['candidates']==before
    assert run['workflow']['reported_usage']['api_calls']==calls
    assert not run['workflow']['selections']['1']['accepted']
    assert not run['workflow']['human_reviewed']
    assert 'unresolved_compact_visual_region' not in run['workflow']['current_source_audits']['1']['flags']
    state=json.loads((root/'workflow.json').read_text())
    assert state['source_region_resolutions']['1'][0]['human_reviewed'] is True
    assert len(state['source_region_resolution_history'])==1
    # A subsequent decision must replace, not duplicate or silently erase history.
    record_source_region_resolution(run,1,region_id='VR0001',state='unreadable_text',
        source_image_ref='pdf/images/page-00001.png',reviewer='Fixture reviewer',reason='Uncertain after another source check')
    assert len(run['workflow']['source_region_resolutions']['1'])==1
    assert len(run['workflow']['source_region_resolution_history'])==2
    assert 'unresolved_compact_visual_region' in run['workflow']['current_source_audits']['1']['flags']


def test_new_visual_region_citations_map_to_measured_transmitted_source():
    box={'x0':0.,'y0':0.,'x1':100.,'y1':100.}
    crop={'ref':'pdf/images/page-00001-visual-VR0001.png','kind':'visual_coverage_crop','bbox':box,'region_id':'VR0001','sha256':'a'*64}
    prepared={'pdf_page_number':1,'content_rules_version':2,'source_regions':[
        {'region_id':'VR0001','kind':'visual_region','bbox':box},
        {'region_id':'VL-measured','kind':'visual_ocr_location','bbox':{'x0':10.,'y0':10.,'x1':20.,'y1':20.}}],
        'source_images':[crop]}
    manifest={'pdf_page_number':1,'input_kinds':{'native_text':True,'page_images':True,'original_pdf':False},'transmitted_images':[deepcopy(crop)]}
    allow=build_evidence_allowlist(prepared,manifest)
    result=resolve_source_evidence(['VR0001','VL-measured'],allow)
    assert result['status']=='resolved' and result['normalized_references']==[crop['ref']]
    assert result['fidelity_established'] is False
    assert all(row['alias']['relationship']=='measured_region_covered_by_transmitted_view' for row in result['resolutions'])
    prepared['content_rules_version']=1
    assert resolve_source_evidence(['VR0001'],build_evidence_allowlist(prepared,manifest))['status']=='rejected'


def test_image_only_evidence_does_not_advertise_unavailable_native_region_ids():
    box={'x0':0.,'y0':0.,'x1':100.,'y1':100.}
    image={'ref':'pdf/images/page-00001.png','kind':'page','bbox':box,'sha256':'a'*64}
    prepared={'pdf_page_number':1,'content_rules_version':2,'source_regions':[
        {'region_id':'N00001','kind':'native_line','bbox':box},
        {'region_id':'I0001','kind':'embedded_image','bbox':box},
        {'region_id':'VR0001','kind':'visual_region','bbox':box}], 'source_images':[image]}
    manifest={'pdf_page_number':1,'input_kinds':{'native_text':False,'page_images':True,'original_pdf':False},'transmitted_images':[deepcopy(image)]}
    allow=build_evidence_allowlist(prepared,manifest)
    assert resolve_source_evidence(['VR0001'],allow)['status']=='resolved'
    assert resolve_source_evidence(['N00001'],allow)['status']=='rejected'
    assert resolve_source_evidence(['I0001'],allow)['status']=='rejected'


def test_frozen_v4_prompt_hashes_are_preserved():
    from pdf_content_benchmark.prompts import instructions
    from pdf_content_benchmark.two_pass import verification_instructions
    source=Path(__file__).resolve().parents[1]/'outputs/2026-10-20_10-19-04_gpt-6-luna'
    old=json.loads((source/'run.json').read_text());workflow=json.loads((source/'workflow.json').read_text())
    prompt=instructions(False,'text_and_chart_tables',1)
    assert digest(prompt.encode())==old['prompt']['sha256']
    assert digest(verification_instructions(prompt,'text_and_chart_tables',1).encode())==workflow['configuration']['verification_prompt_sha256']


@pytest.mark.parametrize('reference_rules',[None,1,True,'2'])
def test_scoped_reference_rules_must_match_before_any_calls(tmp_path,entry,reference_rules):
    from pdf_content_benchmark.runner import run_benchmark
    data=source_pdf();reference_doc=document([page()]);reference_doc['pdf_sha256']=digest(data)
    metadata={'human_reviewed':True,'visual_content_policy':'text_and_chart_tables'}
    if reference_rules is not None:metadata['content_rules_version']=reference_rules
    reference={'document':reference_doc,'reviewed_pages':[1],'metadata':metadata}
    with pytest.raises(ValueError,match='Reference content rules version'):
        run_benchmark(pdf_bytes=data,filename='source.pdf',entries=[entry],output_root=tmp_path,
            reference=reference,client_factory=lambda *args:pytest.fail('Mismatched task must not call API'))
    assert not list(tmp_path.glob('*/run.json'))


def test_source_metric_requirements_preserve_qualified_counts_without_parsing_estimates():
    from pdf_content_benchmark.source_contract import derive_source_contract
    def region(identity,text,y):
        return {'region_id':identity,'kind':'native_line','text':text,'bbox':{'x0':10.,'y0':y,'x1':190.,'y1':y+10}}
    data={'content_rules_version':2,'native_reliable':True,'visual_content_policy':'text_and_chart_tables',
        'source_regions':[region('N1','Box 4: Scaling diagram',10),region('N2','More than 3,000 sires',40),
            region('N3','to units—more than 100 villages',60)]}
    rules=derive_source_contract(data,[{'x0':0.,'y0':0.,'x1':200.,'y1':100.}])
    assert rules['visual_requirements'][0]['printed_metrics']==[{'value':'More than 3,000'},{'value':'more than 100'}]
    assert data['source_regions'][0].get('role') is None
    data['source_regions'][1]['text']='Step 3,000'
    data['source_regions'][2]['text']='December 2022'
    assert derive_source_contract(data,[{'x0':0.,'y0':0.,'x1':200.,'y1':100.}])['visual_requirements']==[]
