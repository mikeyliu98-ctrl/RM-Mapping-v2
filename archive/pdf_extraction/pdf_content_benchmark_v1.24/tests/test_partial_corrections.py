"""Content corrections survive unproven cleanup; source guards remain mandatory."""

from copy import deepcopy
import json
from pathlib import Path

import pytest

from pdf_content_benchmark import two_pass
from pdf_content_benchmark.efficient import apply_patch, run_efficient, PYTHON_BOUND_PATCH_VERSION
from pdf_content_benchmark.cost_optimization import native_page, OptimizationConfiguration
from pdf_content_benchmark.pdf_processing import prepare_pdf
from pdf_content_benchmark.storage import atomic_json
from .conftest import block, page, FakeClient, FakeResponse
from .test_cost_optimization import plain_pdf, config, proposal, response_proposal, metadata


@pytest.fixture
def case(tmp_path):
    path=tmp_path/'source.pdf';path.write_bytes(plain_pdf());prepared=prepare_pdf(path,tmp_path,config())[0][0]
    base=native_page(prepared,config())[0]
    target=base['blocks'][1];original=target['text'];target.update(block_type='table',text='',table={
        'row_count':1,'column_count':1,'cells':[{'row':0,'column':0,'text':original.replace('75%','750%'),
        'row_span':1,'column_span':1,'is_header':False,'bbox':None,'uncertainty_notes':[]}],'uncertainty_notes':[]})
    base['blocks'].append(block('Retain this unique extra wording',block_id='extra',order=len(base['blocks'])))
    correction={'operation':'replace_cell','target_block_id':target['block_id'],'replacement':None,
        'row':0,'column':0,'text':original,'source_region_ids':[prepared['source_regions'][1]['region_id']],'uncertainty_notes':[]}
    deletion={'operation':'delete_duplicate','target_block_id':'extra','replacement':None,'row':None,'column':None,
        'text':None,'source_region_ids':[prepared['source_regions'][0]['region_id']],'uncertainty_notes':[]}
    return base,prepared,{'pdf_page_number':1,'input_kinds':{'native_text':True,'ocr_text':False,'page_images':False,'original_pdf':False}},correction,deletion


def test_number_correction_survives_unproven_deletion(case):
    base,prepared,manifest,correction,deletion=case;before=deepcopy(base)
    fixed,evidence=apply_patch(base,proposal(base,changes=[deletion,correction]),prepared,manifest,config())
    assert base==before
    assert fixed['blocks'][1]['table']['cells'][0]['text']==correction['text']
    assert fixed['blocks'][-1]==base['blocks'][-1]
    applied=evidence['patch_application']
    assert applied['applied_change_indices']==[1] and applied['deferred_changes'][0]['change_index']==0
    with pytest.raises(ValueError,match='Deletion lacks proof'):
        apply_patch(base,proposal(base,changes=[correction,deletion]),prepared,manifest,config(),version=PYTHON_BOUND_PATCH_VERSION)


def test_invalid_content_group_is_rejected_without_mutating_base(case):
    base,prepared,manifest,correction,deletion=case;before=deepcopy(base)
    correction['text']='Missing almost all original source words'
    with pytest.raises(ValueError,match='omit additional native'):
        apply_patch(base,proposal(base,changes=[correction,deletion]),prepared,manifest,config())
    assert base==before


def test_safe_duplicate_is_deleted_after_content_correction(case):
    base,prepared,manifest,correction,deletion=case
    duplicate=deepcopy(base['blocks'][0]);duplicate.update(block_id='extra',reading_order=len(base['blocks'])-1)
    base['blocks'][-1]=duplicate;deletion['source_region_ids']=duplicate['source_region_ids']
    fixed,evidence=apply_patch(base,proposal(base,changes=[deletion,correction]),prepared,manifest,config())
    assert not any(b['block_id']=='extra' for b in fixed['blocks'])
    assert evidence['patch_application']['applied_change_indices']==[1,0]
    assert not evidence['patch_application']['deferred_changes']


def test_only_unproven_deletion_retains_exact_page_status_and_notes(case):
    base,prepared,manifest,_,deletion=case;base['status']='partial';base['uncertainty_notes']=['Keep source uncertainty']
    fixed,evidence=apply_patch(base,proposal(base,changes=[deletion]),prepared,manifest,config())
    assert fixed==base and not evidence['patch_application']['applied_change_indices']


def test_dependent_content_insertions_are_validated_as_a_complete_group(case):
    base,prepared,manifest,_,deletion=case
    original=base['blocks'][0];words=original['text'].split();cut=len(words)//2
    first=deepcopy(original);first['text']=' '.join(words[:cut])
    last=deepcopy(original);last.update(block_id='split-tail',text=' '.join(words[cut:]))
    replace={'operation':'replace_block','target_block_id':original['block_id'],'replacement':first,
        'row':None,'column':None,'text':None,'source_region_ids':original['source_region_ids'],'uncertainty_notes':[]}
    insert={**replace,'operation':'insert_after','replacement':last}
    fixed,evidence=apply_patch(base,proposal(base,changes=[replace,insert,deletion]),prepared,manifest,config())
    assert fixed['blocks'][0]['text']+' '+fixed['blocks'][1]['text']==original['text']
    assert evidence['patch_application']['applied_change_indices']==[0,1]


def test_live_partial_correction_exports_replays_and_detects_provenance_tampering(tmp_path,entry):
    class Client(FakeClient):
        def __init__(self,effort):super().__init__();self.effort=effort
        def create(self,**payload):
            data=metadata(payload);n=data['assigned_pdf_page_number']
            if self.effort=='low':
                table=block('',number=n,block_id='table',block_type='table',table={'row_count':1,'column_count':1,
                    'cells':[{'row':0,'column':0,'text':data['native_text'].replace('%','0%'),'row_span':1,'column_span':1,
                    'is_header':False,'bbox':None,'uncertainty_notes':[]}],'uncertainty_notes':[]})
                return FakeResponse(page(number=n,blocks=[table,block('Keep this original extra note',number=n,block_id='extra',order=1)]),payload['model'])
            review=json.loads(payload['input'][-1]['content'][0]['text'].split('\n',1)[1]);base=review['candidate']
            table=next(b for b in base['blocks'] if b.get('table'));extra=next(b for b in base['blocks'] if b['text']=='Keep this original extra note')
            source=next(r['region_id'] for r in data['known_regions'] if r['kind']=='native_line')
            changes=[{'operation':'replace_cell','target_block_id':table['block_id'],'replacement':None,'row':0,'column':0,
                'text':data['native_text'],'source_region_ids':[source],'uncertainty_notes':[]},
                {'operation':'delete_duplicate','target_block_id':extra['block_id'],'replacement':None,'row':None,'column':None,
                'text':None,'source_region_ids':[source],'uncertainty_notes':[]}]
            return FakeResponse(response_proposal(base,changes=changes),payload['model'])
    run=run_efficient(pdf_bytes=plain_pdf(),filename='partial.pdf',entry=entry,pdf_configuration=config(),
        optimization=OptimizationConfiguration(native_first=False),native_text_priority=False,output_root=tmp_path,
        page_workers=2,client_factory=lambda _,p:Client(p.reasoning_effort))
    state=run['workflow'];assert all(v['status']!='failed' for v in state['verifications'])
    assert all(v['patch_application']['deferred_changes'] for v in state['verifications'])
    assert all('Keep this original extra note' in str(p) for p in state['assembly']['document']['pages'])
    assert two_pass.load_workflow(run['directory'])['workflow']['assembly']['document']==state['assembly']['document']
    record=state['verifications'][0];record['patch_application']['applied_change_indices']=[]
    atomic_json(Path(run['directory'])/'verification'/f"{record['verification_id']}.json",record)
    with pytest.raises(ValueError,match='operation provenance'):
        two_pass.save_workflow(run)
