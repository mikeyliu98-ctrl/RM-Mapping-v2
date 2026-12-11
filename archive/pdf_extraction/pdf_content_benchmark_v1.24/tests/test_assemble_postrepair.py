"""Postrepair is exact whole-page delivery, not a fresh benchmark or approval."""
from copy import deepcopy
from io import BytesIO
import json
import zipfile

from PIL import Image
import pymupdf as fitz
import pytest

from pdf_content_benchmark.assembly import assemble_document
from pdf_content_benchmark.prompts import instructions,prompt_version
from pdf_content_benchmark.schemas import schema_snapshot
from pdf_content_benchmark.storage import atomic_json,digest
from pdf_content_benchmark.validation.assemble_postrepair import assemble_postrepair,file_hashes
from .conftest import block,page


def png(color):
    data=BytesIO();Image.new('RGB',(4,4),color).save(data,format='PNG');return data.getvalue()


def rebind(directory):
    run=json.loads((directory/'run.json').read_text());state=json.loads((directory/'workflow.json').read_text())
    state['raw_run_sha256']=digest((directory/'run.json').read_bytes());atomic_json(directory/'workflow.json',state)
    receipt_path=directory/('smoke-report.json' if (directory/'smoke-report.json').exists() else 'autorun-report.json')
    receipt=json.loads(receipt_path.read_text());receipt['raw_run_sha256']=state['raw_run_sha256'];atomic_json(receipt_path,receipt)
    return run,state


@pytest.fixture
def sources(tmp_path):
    pdf=fitz.open()
    for _ in range(44):pdf.new_page(width=100,height=100)
    pdf_bytes=pdf.tobytes();pdf.close()
    metadata={'schema_version':'pdf-content-v1','document_id':'DOC-offline','filename':'fixture.pdf',
        'pdf_sha256':digest(pdf_bytes),'total_pdf_pages':44,'bbox_coordinate_system':'PDF points'}
    paths={}
    for origin in ['base','repair']:
        directory=tmp_path/origin;directory.mkdir();paths[origin]=directory;(directory/'source.pdf').write_bytes(pdf_bytes)
        image=directory/'pdf/images/shared.png';image.parent.mkdir(parents=True);image.write_bytes(png('blue'))
        pages=[page(number=n,blocks=[block(f'{origin} original wording page {n}',n,f'P{n:05d}')]) for n in range(1,45)]
        if origin=='base':pages[1]['blocks'][0]['source_image_ref']='pdf/images/shared.png'
        else:
            pages[0]=page(number=1,status='partial',uncertainty_notes=['Preserve this page note exactly'],blocks=[
                block('',1,'P00001-table',block_type='table',source_image_ref='pdf/images/shared.png',
                    uncertainty_notes=['Preserve block note'],table={'row_count':2,'column_count':2,
                        'uncertainty_notes':['Original grid note'],'cells':[
                            {'row':0,'column':0,'row_span':1,'column_span':2,'text':'Cofee break','is_header':True,'bbox':None,'uncertainty_notes':['Literal source spelling']},
                            {'row':1,'column':0,'row_span':1,'column_span':1,'text':'12.50%','is_header':False,'bbox':None,'uncertainty_notes':[]},
                            {'row':1,'column':1,'row_span':1,'column_span':1,'text':'café\nsource','is_header':False,'bbox':None,'uncertainty_notes':[]}]})])
        document={**metadata,'pages':pages}
        scope=list(range(1,45)) if origin=='base' else [1,3,5,6]
        selections={n:{'candidate_id':'C0001','accepted':n in (range(7,27) if origin=='base' else [1,3,6]),
            'reason':f'{origin} original decision {n}','verification':'original recorded decision'} for n in scope}
        schema=schema_snapshot();schema['sha256']=digest(schema)
        prompt=instructions(False,'text_and_chart_tables',4)
        manifests=[]
        for n in scope:
            prepared={'pdf_page_number':n,'content_rules_version':4,
                'picture_scope_preparation':{'version':f'measured-picture-scope-inventory-v{1 if origin=="base" else 2}'},
                'source_images':[{'ref':'pdf/images/shared.png','sha256':digest(image.read_bytes())}]
                    if (origin=='repair' and n==1) or (origin=='base' and n==2) else []}
            prepared['prepared_page_sha256']=digest(prepared);atomic_json(directory/'pdf/pages'/f'{n:05d}.json',prepared)
            shared={'instructions':prompt,'input':[{'role':'user','content':[{'type':'input_text','text':f'actual page {n}'}]}],
                'schema':{'type':'json_schema','name':'PageExtraction','schema':schema['response_schema'],'strict':True}}
            fingerprint=digest(shared);relative=f'inputs/{fingerprint}.json';atomic_json(directory/relative,shared)
            manifests.append({'pdf_page_number':n,'input_file':relative,'input_sha256':fingerprint,
                'prepared_page_sha256':prepared['prepared_page_sha256'],'input_kinds':{'native_text':True}})
        run={'run_id':origin,'directory':str(directory),'status':'partial','document':{k:v for k,v in metadata.items() if k!='schema_version'},
            'schema':schema,'prompt':{'version':prompt_version('text_and_chart_tables',4),'text':prompt,'sha256':digest(prompt.encode())},
            'preparation_configuration':{'content_rules_version':4,'visual_content_policy':'text_and_chart_tables'},
            'validation':{'scope_pdf_pages':scope},'input_manifest':manifests,'reference':None,'pricing_snapshot':{},
            'models':[{'case_id':'C0001','model_id':'offline','status':'partial','configuration':{'parameters':{'reasoning_effort':'low'}},'document':document}]}
        atomic_json(directory/'run.json',run)
        assembly=assemble_document(metadata,{'C0001':document},selections)
        state={'raw_run_sha256':digest((directory/'run.json').read_bytes()),'raw_case_ids':['C0001'],
            'candidates':{'C0001':document},'selections':{str(k):v for k,v in selections.items()},'verifications':[],'assembly':assembly}
        atomic_json(directory/'workflow.json',state);atomic_json(directory/'assembled.json',assembly['document']);atomic_json(directory/'assembly-manifest.json',assembly['manifest'])
        receipt={'raw_run_sha256':state['raw_run_sha256'],'raw_run_unchanged':True,'completed_at':'2026-10-20T00:00:00Z',
            'source_artifacts_unchanged':True,'scope_pdf_pages':scope}
        atomic_json(directory/('autorun-report.json' if origin=='base' else 'smoke-report.json'),receipt)
        if origin=='base':atomic_json(directory/'phases/verify.finished.json',{'finished_at':'recorded'})
    return paths['base'],paths['repair'],tmp_path/'postrepair'


def test_accepted_only_replacement_preserves_all44_pages_cells_notes_and_source_files(sources):
    base,repair,target=sources;before={str(p):file_hashes(p) for p in (base,repair)}
    value=assemble_postrepair(base,repair,target);lineage=value['repair_lineage'];assembly=value['assembly']
    assert lineage['replaced_pages']==[1,3,6]
    assert len(assembly['manifest']['accepted_pages'])==23 and len(assembly['unresolved_pages'])==21
    assert [p['pdf_page_number'] for p in assembly['document']['pages']]==list(range(1,45))
    a=json.loads((base/'assembled.json').read_text());b=json.loads((repair/'assembled.json').read_text())
    for number,page_value in enumerate(assembly['document']['pages'],1):
        assert page_value==(b if number in [1,3,6] else a)['pages'][number-1]
    assert assembly['document']['pages'][4]==a['pages'][4] # Unaccepted repair5 must not replace base5.
    assert assembly['document']['pages'][0]['blocks'][0]['table']['cells'][0]['column_span']==2
    assert assembly['document']['pages'][0]['uncertainty_notes']==['Preserve this page note exactly']
    assert set(assembly['manifest']['candidate_document_sha256'])=={'base::C0001','repair::C0001'}
    assert lineage['pages'][0]['preparation_inventory_version'].endswith('v2')
    assert lineage['pages'][1]['preparation_inventory_version'].endswith('v1')
    assert all(row['input_sha256'] and row['prepared_page_sha256'] and row['selected_candidate_settings'] for row in lineage['pages'])
    assert lineage['not_a_new_full_document_benchmark'] and lineage['new_model_api_calls']==0 and not lineage['human_reviewed'] and not lineage['fidelity_certified']
    assert {str(p):file_hashes(p) for p in (base,repair)}==before
    assert 'Mixed-preparation postrepair draft' in (target/'assembled.md').read_text()
    with zipfile.ZipFile(target/'assembled-sources.zip') as archive:
        assert archive.read('pdf/images/shared.png')==(repair/'pdf/images/shared.png').read_bytes()
        assert json.loads(archive.read('assembled.json'))==assembly['document']


@pytest.mark.parametrize('change',['missing_receipt','running_verifier','running_model','unfinished_phase'])
def test_active_or_incomplete_repair_is_rejected_before_output_creation(sources,change):
    base,repair,target=sources
    if change=='missing_receipt':(repair/'smoke-report.json').unlink()
    elif change=='running_verifier':
        state=json.loads((repair/'workflow.json').read_text());state['verifications']=[{'status':'running'}];atomic_json(repair/'workflow.json',state)
    elif change=='running_model':
        run=json.loads((repair/'run.json').read_text());run['models'][0]['status']='running';atomic_json(repair/'run.json',run);rebind(repair)
    else:atomic_json(repair/'phases/verify.started.json',{'phase':'verify'})
    with pytest.raises(ValueError,match='active/incomplete|unfinished phase'):
        assemble_postrepair(base,repair,target)
    assert not target.exists()


@pytest.mark.parametrize('change',['pdf_hash','envelope','schema','prompt','rules','input_hash','prepared_hash','raw_candidate'])
def test_document_metadata_and_frozen_provenance_mismatch_is_rejected(sources,change):
    base,repair,target=sources;run=json.loads((repair/'run.json').read_text())
    if change=='pdf_hash':run['document']['pdf_sha256']='0'*64
    elif change=='envelope':run['document']['filename']='another.pdf'
    elif change=='schema':run['schema']['sha256']='0'*64
    elif change=='prompt':run['prompt']['text']+=' Changed';run['prompt']['sha256']=digest(run['prompt']['text'].encode())
    elif change=='rules':run['preparation_configuration']['content_rules_version']=3
    elif change=='input_hash':run['input_manifest'][0]['input_sha256']='0'*64
    elif change=='prepared_hash':run['input_manifest'][0]['prepared_page_sha256']='0'*64
    else:
        state=json.loads((repair/'workflow.json').read_text());state['candidates']['C0001']['pages'][0]['uncertainty_notes'].append('Changed after frozen raw response');atomic_json(repair/'workflow.json',state)
    atomic_json(repair/'run.json',run);rebind(repair)
    with pytest.raises(ValueError):assemble_postrepair(base,repair,target)
    assert not target.exists()


def test_tampered_source_image_bytes_are_rejected(sources):
    base,repair,target=sources;(repair/'pdf/images/shared.png').write_bytes(png('red'))
    with pytest.raises(ValueError,match='source image differs'):
        assemble_postrepair(base,repair,target)
    assert not target.exists()


def test_cross_origin_same_path_different_recorded_image_hashes_fail_without_rewriting_refs(sources):
    base,repair,target=sources;image=repair/'pdf/images/shared.png';image.write_bytes(png('red'))
    pp=repair/'pdf/pages/00001.json';prepared=json.loads(pp.read_text());prepared['source_images'][0]['sha256']=digest(image.read_bytes())
    prepared['prepared_page_sha256']=digest({k:v for k,v in prepared.items() if k!='prepared_page_sha256'});atomic_json(pp,prepared)
    run=json.loads((repair/'run.json').read_text());run['input_manifest'][0]['prepared_page_sha256']=prepared['prepared_page_sha256'];atomic_json(repair/'run.json',run);rebind(repair)
    with pytest.raises(ValueError,match='Cross-origin source image path/hash collision'):
        assemble_postrepair(base,repair,target)
    assert not target.exists()


def test_pending_pages_refuse_fully_accepted_export_and_existing_output_is_never_overwritten(sources):
    base,repair,target=sources
    with pytest.raises(ValueError,match='Fully accepted assembly requires resolution'):
        assemble_postrepair(base,repair,target,require_accepted=True)
    assert not target.exists()
    target.mkdir();(target/'sentinel').write_text('Preserve existing output')
    with pytest.raises(ValueError,match='refusing overwrite'):
        assemble_postrepair(base,repair,target)
    assert (target/'sentinel').read_text()=='Preserve existing output'


@pytest.mark.parametrize('change',['missing','workflow_hash','document_hash'])
def test_offline_rechecked_child_requires_its_own_completed_hash_bound_receipt(sources,change):
    base,repair,target=sources;smoke=json.loads((repair/'smoke-report.json').read_text())
    smoke['kind']='offline-source-rechecked-selected-page-smoke';atomic_json(repair/'smoke-report.json',smoke)
    state=json.loads((repair/'workflow.json').read_text())
    receipt={'version':'offline-corrected-source-recheck-v1','new_api_calls':0,
        'raw_run_sha256':digest((repair/'run.json').read_bytes()),
        'rechecked_workflow_sha256':digest((repair/'workflow.json').read_bytes()),
        'assembled_document_sha256':digest(state['assembly']['document'])}
    if change=='workflow_hash':receipt['rechecked_workflow_sha256']='0'*64
    if change=='document_hash':receipt['assembled_document_sha256']='0'*64
    if change!='missing':atomic_json(repair/'source-recheck.finished.json',receipt)
    with pytest.raises(ValueError,match='source-recheck|source-recheck receipt'):
        assemble_postrepair(base,repair,target)
    assert not target.exists()
