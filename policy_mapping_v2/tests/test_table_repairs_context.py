from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
import threading

import pymupdf as fitz
import pytest

from policy_mapping_v2.extraction.docling_stage import assemble_page
from policy_mapping_v2.extraction.table_context import build_header_context
from policy_mapping_v2.evidence.table_routing import build_policy_chunks, verify_visual_sources, visual_proof
from policy_mapping_v2.workflow.storage import digest, read_json
from policy_mapping_v2.workflow.transport import AgentFactory
from policy_mapping_v2.workflow.controller import normalize_settings
from policy_mapping_v2.workflow.logbook import DurableAuditLogger

FIXTURE=json.loads((Path(__file__).parent/'fixtures/nutrition-tables.json').read_text())


def source_page(n):
    record=FIXTURE[str(n)]
    tables=[SimpleNamespace(**grid) for grid in record['grids']]
    return SimpleNamespace(find_tables=lambda:SimpleNamespace(tables=tables))


def assembled(n,geometry=True):
    record=FIXTURE[str(n)]
    return assemble_page(record['raw'],n,record['width'],record['height'],
        source_page=source_page(n) if geometry else None)


@pytest.mark.parametrize('n',[4,7])
def test_real_failed_pages_repaired_only_with_confirming_source_grid(n):
    record=FIXTURE[str(n)]
    page=assembled(n)
    assert page['status']=='complete'
    table=next(b['table'] for b in page['blocks'] if b['table'])
    text='\n'.join(c['text'] for c in table['cells'])
    assert all(c['text'] in text for c in record['raw']['tables'][0]['data']['table_cells'])
    assert any('reconciled' in note for note in table['uncertainty_notes'])


@pytest.mark.parametrize('n',[4,7])
def test_ambiguous_overlap_retains_all_text_and_required_original_image(n):
    page=assembled(n,geometry=False)
    assert page['status']=='partial'
    assert page['blocks'] and all(b['block_type']!='unreadable' for b in page['blocks'])
    block=next(b for b in page['blocks'] if b['visual_extraction_notes'].startswith('Docling table fallback;'))
    assert block['table'] is None
    assert block['source_image_ref'].endswith(f'page-{n:05d}.png')
    assert all(c['text'] in block['text'] for c in FIXTURE[str(n)]['raw']['tables'][0]['data']['table_cells'])


def test_malformed_table_does_not_discard_other_source_blocks():
    record=deepcopy(FIXTURE['4'])
    record['raw']['tables'][0]['data']['table_cells'][0].pop('end_row_offset_idx')
    page=assemble_page(record['raw'],4,record['width'],record['height'])
    assert page['status']=='partial' and page['blocks']
    assert 'Improve production' in page['blocks'][0]['text']


def document_with_context(tmp_path,monkeypatch):
    from policy_mapping_v2.extraction import table_context
    pdf=tmp_path/'source.pdf'
    with fitz.open() as f:
        for _ in range(9):f.new_page(width=FIXTURE['3']['width'],height=FIXTURE['3']['height'])
        f.save(pdf)
    pages=[assembled(n) for n in range(3,9)]
    document={'pdf_sha256':digest(pdf.read_bytes()),'pages':pages}
    original=table_context._signature
    def signature(page,block,cache):
        table=next((g for g in FIXTURE[str(page.number+1)]['grids'] if
            (fitz.Rect(g['bbox'])&fitz.Rect(*[block['bbox'][k] for k in ['x0','y0','x1','y1']])).get_area() /
            fitz.Rect(*[block['bbox'][k] for k in ['x0','y0','x1','y1']]).get_area()>=.8),None)
        edges=sorted({x for cell in table['cells'] for x in [cell[0],cell[2]]})
        merged=[]
        for x in edges:
            if not merged or x-merged[-1]>.8:merged.append(x)
        return [x/page.rect.width for x in merged]
    monkeypatch.setattr(table_context,'_signature',signature)
    return document,pdf


def test_continuation_headers_survive_footer_and_change_at_new_section(tmp_path,monkeypatch):
    document,pdf=document_with_context(tmp_path,monkeypatch)
    links=build_header_context(document,pdf,'D001')
    assert {n:[entry['context_page_id'] for entry in value] for n,value in links.items()}=={
        4:['D001-P00003'],5:['D001-P00003'],6:['D001-P00003'],7:['D001-P00006'],8:['D001-P00006']}
    assert all('Target (2030)' in entry['headers'] for value in links.values() for entry in value)


def test_no_context_inheritance_across_non_table_gap(tmp_path,monkeypatch):
    document,pdf=document_with_context(tmp_path,monkeypatch)
    document['pages'][1]['blocks']=[]
    links=build_header_context(document,pdf,'D001')
    assert 5 not in links and 6 not in links
    assert links[7][0]['context_page_id']=='D001-P00006'


def test_table_header_context_counts_as_context_not_primary_scope():
    units=[SimpleNamespace(unit_id=f'D001-P{n:05d}',page_number=n,metadata={'tables':'[{}]',
        'table_header_context':json.dumps([{'context_page_id':'D001-P00003'}]) if n==5 else '[]'}) for n in range(3,7)]
    chunk=next(c for c in build_policy_chunks('D001',units) if c.primary_unit_ids==['D001-P00005'])
    assert 'D001-P00003' in chunk.context_unit_ids
    assert chunk.primary_unit_ids==['D001-P00005']


def factory_and_runtime(tmp_path):
    source='a'*64
    link={'context_page_id':'D001-P00003','pdf_page_number':3,'table_block_id':'B5',
        'header_block_id':'B3','headers':['Baseline (2023)','Target (2030)'],'source_pdf_sha256':source}
    header=SimpleNamespace(unit_id='D001-P00003',page_number=3,image_path=tmp_path/'header.png',text='header',
        metadata={'pdf_sha256':source,'tables':'[{}]','table_header_context':'[]','table_image_primary':'true'})
    page=SimpleNamespace(unit_id='D001-P00005',page_number=5,image_path=tmp_path/'page.png',text='row',
        metadata={'pdf_sha256':source,'tables':'[{}]','table_header_context':json.dumps([link]),'table_image_primary':'true'})
    header.image_path.write_bytes(b'header-pixels');page.image_path.write_bytes(b'primary-pixels')
    runtime=SimpleNamespace(snapshot=SimpleNamespace(units=[header,page]),unit_lookup={header.unit_id:header,page.unit_id:page},
        record=SimpleNamespace(source_id='D001',authoritative_pdf_sha256=source))
    logger=DurableAuditLogger(run_id='test',directory=tmp_path/'run')
    settings=normalize_settings({'include_images':False,'agents':{'agent5':{'attempts':1}}})
    profile={'sha256':'b'*64,'rules_version':'2.7','instructions':{'adversarial_validation':'Source audit rules'}}
    candidate=SimpleNamespace(candidate_id='T1',source_unit_ids=[page.unit_id],evidence_quote='Nursery sites | 200 | 300')
    candidate.model_dump=lambda **kwargs:{'candidate_id':'T1','source_unit_ids':[page.unit_id],
        'evidence_quote':candidate.evidence_quote,'document_context_page_ids':[header.unit_id]}
    class Response:
        id='OFFLINE';status='completed';model='gpt-6-luna'
        usage={'input_tokens':1,'output_tokens':1,'total_tokens':2}
        output_text=json.dumps({'decisions':[{'candidate_id':'T1','confirmed':True,'exact_quote_visible':True,
            'same_table_row_and_headings':True,'values_units_and_full_period_confirmed':True,'explanation':'Test fixture'}]})
        def model_dump(self,**kwargs):return {'id':self.id,'status':self.status,'output_text':self.output_text,
            'usage':{'input_tokens':1,'output_tokens':1,'total_tokens':2}}
    class Client:
        responses=SimpleNamespace(create=lambda **kwargs:Response())
        def close(self):pass
    factory=AgentFactory(settings=settings,profile=profile,run_dir=tmp_path/'run',logger=logger,
        api_keys={'openai':'offline-placeholder'},documents=[{'units':[{'unit_id':u.unit_id,'page_number':u.page_number,
            'metadata':u.metadata,'image_path':str(u.image_path)} for u in [header,page]]}],
        client_factory=lambda *args:Client())
    return factory,runtime,candidate,logger


def test_reader_receives_both_source_images_and_header_period(tmp_path):
    factory,runtime,candidate,logger=factory_and_runtime(tmp_path)
    request=factory._prepare_input([],{'page_ids':['D001-P00005']})
    parts=[p for message in request for p in message['content']]
    assert len([p for p in parts if p['type']=='input_image'])==2
    assert 'Baseline (2023)' in json.dumps(request) and 'Target (2030)' in json.dumps(request)
    factory.close()


@pytest.mark.parametrize(("provider", "agent_number", "table_reader"), [
    ("local", 1, True),
    ("local", 1, False),
    ("local", 2, True),
    ("local", 2, False),
    ("openai", 1, True),
    ("openai", 2, True),
])
def test_local_screening_rules_are_scoped_to_each_agent_and_route(
        tmp_path, provider, agent_number, table_reader):
    from policy_mapping_v2.workflow.transport import (
        LOCAL_ACTION_TABLE_RULES,
        LOCAL_TARGET_RULES,
        LOCAL_TARGET_TABLE_RULES,
    )
    from policy_mapping_v2.core.schemas import ChunkActionExtractionOutput, ChunkTargetExtractionOutput

    factory, _, _, _ = factory_and_runtime(tmp_path)
    agent_name, output_model = (
        ("action_extraction", ChunkActionExtractionOutput) if agent_number == 1
        else ("target_extraction", ChunkTargetExtractionOutput)
    )
    parameters = dict(factory.settings["agents"][f"agent{agent_number}"], provider=provider)
    if provider == "local":
        parameters.update(model="policy-local", reasoning_effort="none")
    factory.settings["table_reader"] = dict(parameters, enabled=table_reader)

    def stop_before_inference(**_):
        raise RuntimeError("Request captured")

    factory.before_call = stop_before_inference
    try:
        with pytest.raises(RuntimeError, match="Request captured"):
            factory.call(agent_name=agent_name, agent_number=agent_number, parameters=parameters,
                         instructions="Frozen rules", input_items=[], output_model=output_model,
                         audit_context={"page_ids": ["D001-P00005"]})
        request = read_json(next((factory.run_dir / 'requests').glob('*.md*')))
        instructions = request["logical"]["instructions"]
        local = provider == "local"
        assert (LOCAL_ACTION_TABLE_RULES in instructions) is (local and agent_number == 1 and table_reader)
        assert (LOCAL_TARGET_RULES in instructions) is (local and agent_number == 2)
        assert (LOCAL_TARGET_TABLE_RULES in instructions) is (local and agent_number == 2 and table_reader)
        if local:
            messages = request["wire"]["messages"]
            assert messages[0]["content"] == instructions
            assert any(part["type"] == "image_url" for message in messages[1:]
                       for part in message["content"]) is table_reader
    finally:
        factory.close()


def test_visual_proof_binds_primary_and_context_pixels_and_rejects_tamper(tmp_path):
    factory,runtime,candidate,logger=factory_and_runtime(tmp_path)
    verify_visual_sources(factory,runtime,[candidate],logger,page_ids={'D001-P00005'})
    assert visual_proof(candidate,runtime.unit_lookup) is True
    runtime.unit_lookup['D001-P00003'].image_path.write_bytes(b'changed-context')
    assert visual_proof(candidate,runtime.unit_lookup) is False
    factory.close()


def test_clipped_ipm_activity_is_repaired_before_independent_source_gate(tmp_path, monkeypatch):
    from policy_mapping_v2.workflow import bridge
    from policy_mapping_v2.evidence.evidence_repair import _repair_clipped_activity
    from policy_mapping_v2.rules.profiles import load_profile
    from policy_mapping_v2.core.schemas import PolicyTargetCandidate

    factory, runtime, _, logger = factory_and_runtime(tmp_path)
    runtime.record.exact_uploaded_filename = "synthetic-table.pdf"
    unit = runtime.unit_lookup["D001-P00005"]
    unit.locator = "PDF p. 5"
    unit.layout_sensitive = True
    quote = ("Promote integrated pest management in nutrient-dense crops | "
             "# of beneficiaries of GAPs & IPM introduced | 578,165 | 70% increment")
    candidate = PolicyTargetCandidate(candidate_id="T1", source_id="D001", origin_chunk_id="C1",
        domain="Crops", target_description="Expand IPM beneficiary reach", target="Increase by 70%",
        target_numeric_value=70, baseline_value=578165, units="percent", by_when="2030",
        evidence_quote=quote, page_or_section=unit.locator, source_unit_ids=[unit.unit_id],
        atomic_measure="Increase IPM beneficiary reach")
    context = {
        "commitment_id": "verified-row", "pdf_page_number": 5,
        "source_pdf_sha256": runtime.record.authoritative_pdf_sha256,
        "activity": "Promote integrated pest management\nin nutrient-\ndense crops\nproduction",
        "indicator": "# of beneficiaries of\nGAPs & IPM introduced", "baseline": "578,165",
        "target": "70%\nincrement",
    }
    for part, wrong in [("578,165", "577,165"), ("70%", "90%"), ("GAPs & IPM", "GAPs"),
                        ("pest management", "crop management")]:
        changed = candidate.model_copy(update={"evidence_quote": quote.replace(part, wrong)})
        assert _repair_clipped_activity(changed, context) is None
    assert bridge.table_evidence_has_one_row(candidate, runtime.unit_lookup) is False
    monkeypatch.setattr(bridge, "repair_table_fields", lambda *args: {"T1": context})
    pipeline = object.__new__(bridge.WorkflowPipeline)
    pipeline.agent_factory, pipeline.audit_logger = factory, logger
    pipeline._workflow_context = {
        "stage_dir": tmp_path / "run" / "evidence",
        "roadmap_snapshot": load_profile("contextual_v2_8")["roadmap"],
    }
    try:
        _, targets, decisions = pipeline._source_gate_candidates(runtime=runtime, actions=[], targets=[candidate],
            action_origin_pages={}, target_origin_pages={"C1": {unit.unit_id}}, explanation_prefix="Fixture")
        assert targets == [candidate] and not decisions
        assert candidate.evidence_quote == quote.replace("crops |", "crops production |")
        assert (candidate.baseline_value, candidate.target_numeric_value) == (578165, 70)
        assert visual_proof(candidate, runtime.unit_lookup) is True
    finally:
        factory.close()


def test_foreign_source_header_rejected_before_any_model_call(tmp_path):
    factory,runtime,candidate,logger=factory_and_runtime(tmp_path)
    factory.pages['D001-P00003']['metadata']['pdf_sha256']='f'*64
    with pytest.raises(ValueError,match='another source'):
        factory._prepare_input([],{'page_ids':['D001-P00005']})
    factory.close()



def test_partial_export_preserves_screened_counts_and_unvalidated_drafts(tmp_path):
    from policy_mapping_v2.tests.test_policy_export_integration import synthetic_sources
    from policy_mapping_v2.extraction.importer import import_documents
    from policy_mapping_v2.workflow.bridge import Bridge
    paths=synthetic_sources(tmp_path/'source',pages=9)
    imported=import_documents(paths[:1],tmp_path/'inputs')
    document=imported['documents'][0]
    processed=[u['unit_id'] for u in document['units'] if u['page_number'] not in {4,7}]
    previous={name:{'documents':[{'source_id':'D001','processed_page_ids':processed,
        'outputs':[{'output':{name:[{}]*count}}]}]} for name,count in [('actions',26),('targets',13)]}
    previous['evidence']={'documents':[{'source_id':'D001','status':'failed','error':'2 unresolved source pages'}]}
    previous['closure']={'documents':[{'source_id':'D001','status':'failed','error':'Blocked by mapping'}]}
    logger=DurableAuditLogger(run_id='test',directory=tmp_path/'run')
    context={'run_id':'test','run_dir':tmp_path/'run','stage_dir':tmp_path/'artifacts','country':'Testland','logger':logger}
    output=Bridge().run('export',{'documents':[document],'previous':previous},context)
    diagnostic=output['screening_diagnostics'][0]
    assert diagnostic['action_pages_screened']==diagnostic['target_pages_screened']==7
    assert diagnostic['action_drafts_found']==26 and diagnostic['target_drafts_found']==13
    assert diagnostic['unresolved_action_page_ids']==['D001-P00004','D001-P00007']
    assert output['result']['policy_actions']==output['result']['policy_targets']==[]
    assert not output['complete_export']
    assert output['result']['audit_report']['manifest'][0]['failure_reason']=='2 unresolved source pages'



def test_shared_scheduler_counts_injected_header_pages():
    from policy_mapping_v2.workflow.scheduling import PageScheduler
    scheduler=PageScheduler(1,page_limit=1,related_pages=lambda ids:['D001-P00003'])
    work=SimpleNamespace(primary_unit_ids=['D001-P00005'],context_unit_ids=[])
    try:
        with pytest.raises(ValueError,match='capacity'):
            scheduler.submit(work,lambda task:None).result()
    finally:scheduler.close()


def test_visual_proof_rejects_changed_header_association(tmp_path):
    factory,runtime,candidate,logger=factory_and_runtime(tmp_path)
    verify_visual_sources(factory,runtime,[candidate],logger,page_ids={'D001-P00005'})
    assert visual_proof(candidate,runtime.unit_lookup) is True
    unit=runtime.unit_lookup['D001-P00005']
    links=json.loads(unit.metadata['table_header_context'])
    links[0]['headers']=['Baseline (2023)','Target (2035)']
    unit.metadata['table_header_context']=json.dumps(links)
    assert visual_proof(candidate,runtime.unit_lookup) is False
    factory.close()
