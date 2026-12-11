from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pymupdf as fitz
import pytest
from policy_mapping_v2.workflow import controller
from policy_mapping_v2.extraction import docling_stage as ds
from policy_mapping_v2.workflow.errors import WorkflowStopped
from policy_mapping_v2.extraction.importer import discover_sources, import_documents, stage_one_paths
from policy_mapping_v2.extraction.pdf_stage import verify_artifacts
from policy_mapping_v2.workflow.storage import digest, read_json, atomic_json

FIXTURE = Path(__file__).parent/'fixtures/docling-page40.json'


def raw_page(text='Increase milk output to 100 litres by 2030', number=1):
    return {'body':{'children':[{'$ref':'#/texts/0'}]},'texts':[{
        'self_ref':'#/texts/0','label':'text','text':text,'children':[],
        'prov':[{'page_no':number,'bbox':{'l':10,'t':80,'r':280,'b':60,'coord_origin':'BOTTOMLEFT'}}]}]}


class Converter:
    def __init__(self, *, fail=None):
        self.calls=[]
        self.fail=fail
    def convert(self,path,*,page_range):
        self.calls.append(page_range)
        number=page_range[0]
        if number==self.fail:raise RuntimeError('scripted extraction failure')
        raw=raw_page(number=number)
        return SimpleNamespace(status='success',document=SimpleNamespace(
            export_to_dict=lambda:raw,export_to_markdown=lambda:'native source text'))


class EmptyConverter(Converter):
    def convert(self,path,*,page_range):
        self.calls.append(page_range)
        return SimpleNamespace(status='success',document=SimpleNamespace(
            export_to_dict=lambda:{'body':{'children':[]}, 'texts':[]}, export_to_markdown=lambda:''))


class Logger:
    def __init__(self):self.events=[]
    def log_event(self,**event):self.events.append(event)
    def log_error(self,**event):self.events.append(event)


def upload(tmp_path,pages=2):
    path=tmp_path/'original.pdf'
    with fitz.open() as pdf:
        for number in range(pages):
            p=pdf.new_page(width=300,height=100)
            p.insert_text((10,30),f'Policy {number+1}: milk output 100 litres by 2030')
        pdf.save(path)
    return {'source_id':'D001','filename':'policy.pdf','pdf_sha256':digest(path.read_bytes()),
        'total_pdf_pages':pages,'source_pdf_path':str(path)}


def options():return ds.normalize_docling({'local_llm':{'enabled':False},'ocr':False})


def test_optional_local_organizer_is_disabled_by_default_and_explicit_opt_in_survives():
    assert ds.normalize_docling()['local_llm']['enabled'] is False
    assert ds.normalize_docling({'local_llm':{'model':'configured-local'}})['local_llm']['enabled'] is False
    assert ds.normalize_docling({'local_llm':{'enabled':True}})['local_llm']['enabled'] is True


def test_default_docling_extraction_never_initializes_optional_local_client(tmp_path):
    doc=upload(tmp_path)
    converter=Converter()
    content,manifest=ds.extract_document(doc,tmp_path/'extract-default',{'ocr':False},
        check_cancel=lambda:None,progress=lambda *a:None,converter=converter,
        client_factory=lambda *a,**k:pytest.fail('The optional prose organizer was not enabled'))
    assert len(content['pages'])==2 and converter.calls==[(1,1),(2,2)]
    assert manifest['local_generation_calls']==0
    assert all(page['blocks'][0]['text'].startswith('Increase milk output') for page in content['pages'])


def test_empty_docling_output_recovers_exact_measured_native_text_without_model_calls(tmp_path):
    doc=upload(tmp_path)
    content,_=ds.extract_document(doc,tmp_path/'native-empty',{'ocr':False},
        check_cancel=lambda:None,progress=lambda *a:None,converter=EmptyConverter(),
        retain_all_page_images=False,
        client_factory=lambda *a,**k:pytest.fail('Native text needs no local model call'))
    with fitz.open(doc['source_pdf_path']) as source:
        for number,page in enumerate(content['pages']):
            expected=source[number].get_text('blocks')[0]
            assert page['status']=='complete'
            assert page['blocks'][0]['text']==expected[4].strip()
            assert page['blocks'][0]['extraction_method']=='native_text'
            assert page['blocks'][0]['bbox']==dict(zip(('x0','y0','x1','y1'), expected[:4]))
            assert page['blocks'][0]['source_image_ref'] is None
            assert any(note.startswith('Native text fallback:') for note in page['uncertainty_notes'])


def test_empty_fallback_keeps_small_faint_native_text_without_thumbnail_filtering(tmp_path,monkeypatch):
    source_path=tmp_path/'small-text.pdf'
    wording='Preserve this small source text.'
    with fitz.open() as source:
        page=source.new_page(width=600,height=800)
        page.insert_text((40,40),wording,fontsize=3,color=(.995,.995,.995))
        source.save(source_path)
    document={'source_id':'D001','filename':source_path.name,'pdf_sha256':digest(source_path.read_bytes()),
        'total_pdf_pages':1,'source_pdf_path':str(source_path)}
    monkeypatch.setattr(fitz.Page,'get_pixmap',lambda *a,**k:pytest.fail('Native fallback needs no thumbnail filter'))
    content,_=ds.extract_document(document,tmp_path/'small-native',{'ocr':False},check_cancel=lambda:None,
        progress=lambda *a:None,converter=EmptyConverter(),retain_all_page_images=False)
    assert content['pages'][0]['status']=='complete'
    assert content['pages'][0]['blocks'][0]['text']==wording


def test_empty_source_fallback_error_still_preserves_original_image(tmp_path,monkeypatch):
    doc=upload(tmp_path)
    def unavailable(*args):raise RuntimeError('Scripted native fallback failure')
    monkeypatch.setattr(ds,'_empty_source_fallback',unavailable)
    output=tmp_path/'empty-fallback-error'
    content,_=ds.extract_document(doc,output,{'ocr':False},check_cancel=lambda:None,
        progress=lambda *a:None,converter=EmptyConverter(),retain_all_page_images=False)
    assert all(page['status']=='partial' for page in content['pages'])
    assert all((output/page['blocks'][0]['source_image_ref']).is_file() for page in content['pages'])


@pytest.mark.parametrize('source_kind', ['scan', 'scan-with-native-header', 'vector', 'blank'])
def test_empty_docling_source_visuals_survive_lean_mode_and_blank_is_verified(tmp_path, source_kind):
    source_path=tmp_path/'empty-source.pdf'
    with fitz.open() as source:
        original=source.new_page(width=600,height=800)
        if source_kind.startswith('scan'):
            with fitz.open() as raster:
                page=raster.new_page(width=600,height=800)
                page.insert_text((40,150),'The Ministry shall provide livestock services.',fontsize=14)
                png=page.get_pixmap().tobytes('png')
            original.insert_image(original.rect,stream=png)
            if source_kind=='scan-with-native-header':
                original.insert_text((40,30),'Services policy')
        elif source_kind=='vector':
            original.draw_rect(fitz.Rect(100,100,300,300),color=(0,0,0),fill=(0,0,0))
        source.save(source_path)
    document={'source_id':'D001','filename':source_path.name,'pdf_sha256':digest(source_path.read_bytes()),
        'total_pdf_pages':1,'source_pdf_path':str(source_path)}
    output=tmp_path/'extraction'
    content,_=ds.extract_document(document,output,{'ocr':False},check_cancel=lambda:None,
        progress=lambda *a:None,converter=EmptyConverter(),retain_all_page_images=False)
    page=content['pages'][0]
    if source_kind=='blank':
        assert page['status']=='complete' and page['blocks']==[]
        assert any(note.startswith('Verified blank original page:') for note in page['uncertainty_notes'])
        assert not (output/'pdf/images/page-00001.png').is_file()
    else:
        assert page['status']=='partial'
        image=next(b for b in page['blocks'] if b['block_type']=='image')
        assert (output/image['source_image_ref']).is_file()
        assert image['extraction_method']=='unavailable' and image['text']==''
        assert any('transcription remains unresolved' in note for note in page['uncertainty_notes'])
        if source_kind=='scan-with-native-header':
            assert any(b['text']=='Services policy' for b in page['blocks'])


def context(tmp_path):
    run=tmp_path/'run'
    return {'run_dir':run,'stage_dir':run/'stages/pdf/attempt-1/artifacts',
        'settings':{'pdf_extraction':{'backend':'docling','docling':options()}},
        'check_cancel':lambda:None,'logger':Logger()}


@pytest.mark.parametrize(('system', 'offline', 'pdfium'), [
    ('Windows', True, True),
    ('Windows', False, False),
    ('Darwin', True, False),
])
def test_docling_uses_pdfium_for_the_windows_offline_workflow(monkeypatch, system, offline, pdfium):
    from docling.backend.pypdfium2_backend import PyPdfiumDocumentBackend
    from docling.datamodel.base_models import InputFormat
    from docling.document_converter import PdfFormatOption

    monkeypatch.setattr(ds, 'operating_system', lambda: system)
    converter = ds.converter_for(ds.normalize_docling({'offline': offline}))
    pdf = converter.format_to_options[InputFormat.PDF]
    expected_backend = PyPdfiumDocumentBackend if pdfium else PdfFormatOption().backend
    assert pdf.backend is expected_backend
    assert pdf.pipeline_options.do_ocr and pdf.pipeline_options.do_table_structure


def test_real_supplied_docling_table_and_page_provenance():
    raw=json.loads(FIXTURE.read_text())
    page=ds.assemble_page(raw,40,595.3,841.9)
    assert page['pdf_page_number']==40
    tables=[b['table'] for b in page['blocks'] if b['table']]
    assert tables
    cells=tables[0]['cells']
    assert cells[0]['column_span']==4
    assert cells[0]['text']=='Day Saturday, 24 December 2022'
    assert any('2022' in cell['text'] for cell in cells)
    assert page['blocks'][0]['bbox']['y0']==pytest.approx(40.2273)
    assert all(b['source_image_ref']=='pdf/images/page-00040.png' for b in page['blocks'])


def test_local_proposals_cannot_change_text_numbers_order_or_tables():
    page=ds.assemble_page(raw_page(),1,300,100)
    blocks=page['blocks']
    valid={'groups':[{'kind':'heading','ids':[blocks[0]['block_id']],'cells':[]}]}
    out=ds.apply_groups(blocks,valid)
    assert out[0]['text']==blocks[0]['text']
    for invalid in [ {'groups':[]}, {'groups':[{'kind':'paragraph','ids':['invented'],'cells':[]}]},
        {'groups':[{'kind':'table','ids':[blocks[0]['block_id']],'cells':[]}]} ]:
        with pytest.raises(ValueError):ds.apply_groups(blocks,invalid)


@pytest.mark.parametrize("status", ["complete", "partial"])
def test_rejected_grouping_keeps_source_content_and_inherited_status(status):
    page = ds.assemble_page(raw_page(), 1, 300, 100)
    page["status"] = status
    source = deepcopy(page["blocks"])
    client = SimpleNamespace(groups=lambda *_: {"groups": []})
    with patch.object(ds, "bounded_batches", lambda atoms, _: [atoms]):
        result = ds.structure_page(page, client, lambda: None)
    assert result["blocks"] == source
    assert result["status"] == status
    assert any("exact Docling content retained" in note for note in result["uncertainty_notes"])


def test_extract_import_resume_and_asset_tamper(tmp_path):
    doc=upload(tmp_path)
    dest=tmp_path/'extract'
    converter=Converter()
    content,manifest=ds.extract_document(doc,dest,options(),check_cancel=lambda:None,progress=lambda *a:None,converter=converter)
    assert converter.calls==[(1,1),(2,2)]
    assert content['pages'][1]['pdf_page_number']==2
    assert manifest['api_cost_usd']==0 and manifest['local_generation_calls']==0
    imported=import_documents([dest/'assembled.md'],tmp_path/'imported')
    assert len(imported['documents'][0]['units'])==2
    assert imported['documents'][0]['units'][0]['image_path']
    converter.calls.clear()
    ds.extract_document(doc,dest,options(),check_cancel=lambda:None,progress=lambda *a:None,converter=converter)
    assert converter.calls==[]
    (dest/'pdf/images/page-00002.png').write_bytes(b'tampered')
    with pytest.raises(ValueError,match='assets changed'):
        ds.extract_document(doc,dest,options(),check_cancel=lambda:None,progress=lambda *a:None,converter=converter)


def test_resume_after_stop_reuses_completed_pages(tmp_path):
    doc=upload(tmp_path)
    ctx=context(tmp_path)
    converter=Converter()
    def cancel_after_page_one():
        if (ctx['stage_dir']/'D001/docling-local/pages/page-00001.receipt.md').is_file():
            raise WorkflowStopped('user stopped')
    ctx['check_cancel']=cancel_after_page_one
    with pytest.raises(WorkflowStopped):ds.run_docling([doc],ctx,converter=converter)
    ctx['check_cancel']=lambda:None
    ctx['stage_dir']=ctx['run_dir']/'stages/pdf/attempt-2/artifacts'
    converter.calls.clear()
    result=ds.run_docling([doc],ctx,converter=converter)
    assert converter.calls==[(2,2)]
    assert result['documents'][0]['status']=='completed'
    verify_artifacts(ctx['run_dir'],result)


def test_failed_page_explicit_and_retried_on_resume(tmp_path):
    doc=upload(tmp_path)
    ctx=context(tmp_path)
    result=ds.run_docling([doc],ctx,converter=Converter(fail=2))
    assert result['partial'] and result['documents'][0]['failed_pages']==[2]
    assert result['source_paths']
    converter=Converter()
    ctx['stage_dir']=ctx['run_dir']/'stages/pdf/attempt-2/artifacts'
    result=ds.run_docling([doc],ctx,converter=converter)
    assert converter.calls==[(2,2)]
    assert not result['partial']


def test_all_pages_failed_has_no_usable_source(tmp_path):
    doc=upload(tmp_path,pages=1)
    ctx=context(tmp_path)
    result=ds.run_docling([doc],ctx,converter=Converter(fail=1))
    assert result['summary']['failed']==1 and result['source_paths']==[]


def test_local_server_failure_keeps_exact_source(tmp_path):
    class Unavailable:
        def __init__(self,*a,**k):pass
        def fits(self,atoms):raise RuntimeError('server offline')
        def close(self):pass
    doc=upload(tmp_path,pages=1)
    settings=options()
    settings['local_llm']['enabled']=True
    content,_=ds.extract_document(doc,tmp_path/'extract',settings,check_cancel=lambda:None,progress=lambda *a:None,
        converter=Converter(),client_factory=Unavailable)
    assert content['pages'][0]['status']=='partial'
    assert '100 litres by 2030' in content['pages'][0]['blocks'][0]['text']
    assert 'server offline' in content['pages'][0]['uncertainty_notes'][0]


def test_v2_freeze_controller_then_extract_and_lock_without_api_keys(tmp_path,monkeypatch):
    doc=upload(tmp_path)
    converter = Converter()
    monkeypatch.setattr(ds,'converter_for',lambda settings:converter)
    directory=controller.create_pdf_run([{'filename':'policy.pdf','pdf_bytes':Path(doc['source_pdf_path']).read_bytes()}],
        'Ethiopia',{'pdf_extraction':{'docling':options()}},output_root=tmp_path/'runs')
    result=controller.execute_run(directory,{},stages=['pdf','import'])
    assert result['stages']['pdf']['status']=='completed',result['stages']['pdf']
    assert result['stages']['import']['status']=='completed',result['stages']['import']
    assert result['api_calls']==0
    assert result['stages']['actions']['status']=='pending'
    frozen=read_json(directory/'configuration.json')
    assert any(path.endswith('extraction/docling_stage.py') for path in frozen['code']['files'])
    catalog = discover_sources(tmp_path / 'benchmark', workflow_paths=stage_one_paths(tmp_path / 'runs'))
    assert len(catalog) == 1 and directory.name in catalog[0]['label']
    assert not list(Path(catalog[0]['path']).parent.glob('pdf/images/*.png'))
    repeat = controller.create_run([catalog[0]['path']], 'Ethiopia', output_root=tmp_path / 'runs')
    repeated = controller.load_run(repeat)
    assert repeated['stages']['pdf']['reused_saved_extraction'] and repeated['stages']['actions']['status'] == 'pending'
    assert repeated['documents'][0]['content_sha256'] == result['documents'][0]['content_sha256']
    assert converter.calls == [(1, 1), (2, 2)]


def test_settings_are_local_and_reject_cloud_servers():
    settings = controller.normalize_settings()
    assert settings['pdf_extraction']['backend'] == 'docling'
    docling = settings['pdf_extraction']['docling']
    assert docling['ocr'] and not docling['local_llm']['enabled']
    assert settings['table_reader']['model'] == 'gpt-6-luna'
    with pytest.raises(ValueError):ds.normalize_docling({'local_llm':{'server':'https://external.example'}})
    with pytest.raises(ValueError):ds.normalize_docling({'ocr':False,'force_full_page_ocr':True})


def test_default_stage_one_assembles_every_page_without_local_inference(tmp_path):
    doc = upload(tmp_path)
    converter = Converter()
    settings = controller.normalize_settings()['pdf_extraction']['docling']
    content, record = ds.extract_document(doc, tmp_path/'extract', settings,
        check_cancel=lambda: None, progress=lambda *args: None, converter=converter,
        client_factory=lambda *args, **kwargs: pytest.fail('The optional organizer is off by default'))
    assert converter.calls == [(1, 1), (2, 2)]
    assert [page['blocks'][0]['text'] for page in content['pages']] == [
        'Increase milk output to 100 litres by 2030'] * 2
    assert record['local_generation_calls'] == 0


@pytest.mark.parametrize('table_enabled', [False, True])
def test_real_pricing_snapshot_includes_policy_models_without_cloud_extractor(table_enabled):
    settings=controller.normalize_settings({'table_reader':{'enabled':table_enabled}})
    snapshot=controller.pricing_snapshot(settings)
    expected={agent['model'] for agent in settings['agents'].values()}
    if table_enabled:
        expected.add(settings['table_reader']['model'])
    assert set(snapshot['models'])==expected
    assert snapshot['frozen_at']
    assert set(snapshot['catalogs'])=={'openai','claude'}


@pytest.mark.parametrize('local_llm_enabled', [False, True])
def test_create_pdf_run_with_real_pricing_and_no_extraction(tmp_path,monkeypatch,local_llm_enabled):
    doc=upload(tmp_path,pages=1)
    settings=options()
    settings['local_llm']['enabled']=local_llm_enabled
    monkeypatch.setattr(ds,'converter_for',lambda *a:pytest.fail('Creation must not run extraction'))
    directory=controller.create_pdf_run([{'filename':'policy.pdf','pdf_bytes':Path(doc['source_pdf_path']).read_bytes()}],
        'Ethiopia',{'pdf_extraction':{'docling':settings}},output_root=tmp_path/'runs')
    frozen=read_json(directory/'configuration.json')
    assert frozen['settings']['pdf_extraction']['backend']=='docling'
    assert frozen['pricing']['models']
    manifest=read_json(directory/'manifest.json')
    assert manifest['stages']['pdf']['status']=='pending'
    assert not list((directory/'calls').glob('*.md'))


def test_create_saved_extraction_run_with_real_pricing(tmp_path):
    doc=upload(tmp_path,pages=1)
    output=tmp_path/'extraction'
    ds.extract_document(doc,output,options(),check_cancel=lambda:None,progress=lambda *a:None,converter=Converter())
    directory=controller.create_run([output/'assembled.md'],'Ethiopia',output_root=tmp_path/'runs')
    frozen=read_json(directory/'configuration.json')
    assert frozen['settings']['pdf_extraction']['backend']=='docling'
    assert frozen['pricing']['models']
    assert read_json(directory/'manifest.json')['input_kind']=='saved_extractions'


def test_repair_uses_logged_reader_then_freezes_reusable_stage_two(tmp_path,monkeypatch):
    import json
    from policy_mapping_v2.extraction.local_ocr import ocr
    class BrokenOcr:
        def inventory(self): return {'engine':'scripted-offline-failure'}
        def recognize(self, path): raise RuntimeError('scripted local OCR failure')
    class DamagedConverter(Converter):
        def convert(self,path,*,page_range):
            self.calls.append(page_range)
            raw=raw_page('The Authority shall ^ conipel the fhta uctiOn ^ of ta y fOrtta perfota ahCepf ta .fu^ dons;. ^ ^')
            return SimpleNamespace(status='success',document=SimpleNamespace(
                export_to_dict=lambda:raw,export_to_markdown=lambda:'Damaged source text'))
    observed=[]
    def respond(**body):
        observed.append(body)
        payload=json.loads(body['input'][0]['content'][0]['text'])
        result={'repairs':[{'block_id':block['block_id'],
            'text':'The Authority shall compel the production of any information required for the performance of its functions;',
            'unreadable':False,'explanation':'Scripted source-image transcription.'} for block in payload['regions_to_repair']]}
        values={'status':'completed','model':body['model'],'output_text':json.dumps(result),
                'usage':{'input_tokens':100,'output_tokens':40,'total_tokens':140}}
        return SimpleNamespace(**values,model_dump=lambda **_:values)
    converter=DamagedConverter()
    monkeypatch.setattr(ds,'converter_for',lambda _:converter)
    monkeypatch.setattr(ocr,'RapidEngine',BrokenOcr)
    doc=upload(tmp_path,pages=1)
    settings=options()
    settings['ocr']=True
    directory=controller.create_pdf_run([{'filename':'policy.pdf','pdf_bytes':Path(doc['source_pdf_path']).read_bytes()}],
        'Kenya',{'pdf_extraction':{'docling':settings},'max_api_calls':1},output_root=tmp_path/'runs')
    result=controller.execute_run(directory,{'openai':'fake-test-key'},stages=['pdf','import'],
        client_factory=lambda *_:SimpleNamespace(responses=SimpleNamespace(create=respond),close=lambda:None))
    assert result['stages']['pdf']['status']=='completed',result['stages']['pdf']
    assert result['stages']['import']['status']=='completed'
    assert result['api_calls']==1 and len(observed)==1
    assembled=next((directory/'stages/pdf').glob('attempt-*/artifacts/D001/docling-local/assembled.md'))
    content=read_json(assembled)
    assert 'production of any information' in content['pages'][0]['blocks'][0]['text']
    report=read_json(assembled.parent/'quality/page-00001.md')
    assert report['status']=='repaired'
    receipt=read_json(assembled.parent/'pages/page-00001.receipt.md')
    assert 'quality/page-00001.md' in receipt['assets']
    repeated=controller.create_run([assembled],'Kenya',output_root=tmp_path/'runs')
    frozen=controller.load_run(repeated)
    assert frozen['stages']['pdf']['reused_saved_extraction']
    assert frozen['documents'][0]['content_sha256']==result['documents'][0]['content_sha256']
    assert len(observed)==1
