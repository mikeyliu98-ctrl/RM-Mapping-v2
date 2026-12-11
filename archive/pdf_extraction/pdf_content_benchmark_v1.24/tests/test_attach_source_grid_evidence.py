"""Supplemental measured geometry is review metadata, never an acceptance."""
from copy import deepcopy
import json
from pathlib import Path

import pymupdf as fitz
import pytest

from pdf_content_benchmark.storage import digest
from pdf_content_benchmark.validation.full_document_autorun import attach_source_grid_evidence
from pdf_content_benchmark.validation.source_painted_table_grid import analyze_pdf, verify_against_pdf


@pytest.fixture
def source_run(tmp_path):
    directory=tmp_path/'run';directory.mkdir()
    pdf=fitz.open();p=pdf.new_page(width=260,height=180)
    for row in range(3):
        for column in range(2):
            if row==1 and column:
                continue
            x,y=20+column*100,20+row*40
            p.draw_rect(fitz.Rect(x,y,x+(200 if row==1 else 100),y+40),color=None,fill=(.9,.9,.9))
    p.insert_text((25,40),'Cofee break',fontsize=10)
    p.insert_text((25,80),'Organizers',fontsize=10)
    # A vector glyph/mark overlaps the top source cell and must remain explicit.
    p.draw_circle(fitz.Point(150,40),5,fill=(0,0,0))
    pdf.new_page(width=260,height=180).insert_text((30,40),'No measured grid on this page.')
    source=directory/'source.pdf';pdf.save(source);pdf.close()
    evidence=analyze_pdf(source)
    path=tmp_path/'source-evidence.json';path.write_text(json.dumps(evidence,indent=2)+'\n')
    raw={'document':{'pdf_sha256':digest(source.read_bytes())},'models':[{'case_id':'A','raw':'immutable A'},{'case_id':'B','raw':'immutable B'}]}
    for name in ('run.json','C0001.json','C0002.json'):
        (directory/name).write_text(json.dumps(raw,sort_keys=True))
    run={**deepcopy(raw),'directory':str(directory),'workflow':{
        'raw_case_ids':['A','B'],'candidates':{'A':{'raw':'a'},'B':{'raw':'b'}},
        'selections':{'1':{'candidate_id':'A','accepted':False},'2':{'candidate_id':'B','accepted':True}},
        'verifications':[{'verification_id':'SAVED','status':'unresolved'}],
        'comparison':[{'pdf_page_number':1,'agrees':False,'flags':['unresolved_compact_visual_region']},
            {'pdf_page_number':2,'agrees':True,'flags':[]}]}}
    return run,path,evidence


def strip_supplemental(run):
    copied=deepcopy(run)
    copied['workflow'].pop('verification_source_geometry',None)
    for row in copied['workflow']['comparison']:
        row.pop('supplemental_source_table_geometry',None)
    return copied


def test_valid_attachment_is_exact_frozen_copy_with_hashed_metadata_and_no_raw_or_acceptance_mutation(source_run):
    run,path,evidence=source_run;directory=Path(run['directory'])
    before=deepcopy(run)
    source_bytes=path.read_bytes()
    original_files={p.name:p.read_bytes() for p in directory.iterdir() if p.is_file()}
    metadata=attach_source_grid_evidence(run,path)
    target=directory/metadata['file']
    assert target.read_bytes()==source_bytes
    assert path.read_bytes()==source_bytes
    assert metadata['file_sha256']==digest(source_bytes)
    assert metadata['source_pdf_sha256']==run['document']['pdf_sha256']==evidence['source_pdf_sha256']
    assert metadata['evidence_sha256']==evidence['evidence_sha256']
    assert not metadata['human_reviewed'] and not metadata['fidelity_certified'] and not metadata['acceptance_guards_waived']
    assert strip_supplemental(run)==before
    assert {name:(directory/name).read_bytes() for name in original_files}==original_files
    hint=run['workflow']['comparison'][0]['supplemental_source_table_geometry']
    assert not hint['human_reviewed'] and not hint['fidelity_certified'] and not hint['table_semantics_certified']
    grid=hint['candidates'][0]
    assert (grid['row_count'],grid['column_count'])==(3,2)
    assert next(c for c in grid['cells'] if c['row']==1)['column_span']==2
    assert next(c for c in grid['cells'] if (c['row'],c['column'])==(0,0))['native_text']=='Cofee break'
    assert any(c['vector_intersections'] for c in grid['cells'])
    assert all(not c['empty_text_certified'] for c in grid['cells'])
    assert 'supplemental_source_table_geometry' not in run['workflow']['comparison'][1]


@pytest.mark.parametrize('change',['bbox','span','native_wording','candidate_hash','source_hash','blank_certification','page'])
def test_tampered_source_proof_is_rejected_before_any_write_or_state_change(source_run,change):
    run,path,evidence=source_run;before=deepcopy(run);directory=Path(run['directory'])
    if change=='bbox':evidence['pages'][0]['candidates'][0]['cells'][0]['bbox']['x1']+=5
    elif change=='span':evidence['pages'][0]['candidates'][0]['cells'][0]['column_span']=2
    elif change=='native_wording':evidence['pages'][0]['candidates'][0]['cells'][0]['native_text']='Coffee break'
    elif change=='candidate_hash':evidence['pages'][0]['candidates'][0]['evidence_sha256']='0'*64
    elif change=='source_hash':evidence['source_pdf_sha256']='0'*64
    elif change=='blank_certification':evidence['pages'][0]['candidates'][0]['cells'][0]['empty_text_certified']=True
    else:evidence['pages'][0]['actual_pdf_page_number']=2
    # Rehashing the altered report must not make forged source geometry valid.
    evidence['evidence_sha256']=digest({k:v for k,v in evidence.items() if k!='evidence_sha256'})
    path.write_text(json.dumps(evidence))
    with pytest.raises(ValueError,match='differs from its source PDF'):
        attach_source_grid_evidence(run,path)
    assert run==before
    assert not (directory/'source-review-evidence').exists()


def test_source_document_binding_must_match_the_run_and_actual_pdf(source_run):
    run,path,evidence=source_run
    run['document']['pdf_sha256']='f'*64
    before=deepcopy(run)
    with pytest.raises(ValueError,match='differs from its source PDF'):
        attach_source_grid_evidence(run,path)
    assert run==before
    assert not (Path(run['directory'])/'source-review-evidence').exists()


def test_already_frozen_evidence_cannot_be_overwritten_or_rebound(source_run):
    run,path,_=source_run
    metadata=attach_source_grid_evidence(run,path)
    before=deepcopy(run);target=Path(run['directory'])/metadata['file'];frozen=target.read_bytes()
    with pytest.raises(ValueError,match='already frozen'):
        attach_source_grid_evidence(run,path)
    assert run==before and target.read_bytes()==frozen


def test_source_pdf_tampering_invalidates_even_unchanged_report_before_write(source_run):
    run,path,_=source_run;directory=Path(run['directory']);before=deepcopy(run)
    source=directory/'source.pdf';pdf=fitz.open(source);pdf[0].insert_text((25,160),'A changed source')
    replacement=directory/'changed.pdf';pdf.save(replacement);pdf.close();source.write_bytes(replacement.read_bytes())
    with pytest.raises(ValueError,match='differs from its source PDF'):
        attach_source_grid_evidence(run,path)
    assert run==before and not (directory/'source-review-evidence').exists()


def test_actual_saved_page40_source_proof_keeps_merged_cell_literal_spelling_and_vector_warning():
    root=Path(__file__).resolve().parents[1]
    pdf=root/'outputs/2026-10-20_sentence_scope_source-v2/source.pdf'
    if not pdf.exists():
        pytest.skip('Optional local source PDF is not distributed with portable tests')
    evidence=analyze_pdf(pdf,pages=[40])
    assert verify_against_pdf(evidence,pdf)
    grid=evidence['pages'][0]['candidates'][0]
    assert (grid['row_count'],grid['column_count'])==(18,4)
    organizers=next(c for c in grid['cells'] if c['native_text']=='Organizers')
    assert (organizers['row'],organizers['column'],organizers['column_span'])==(2,2,2)
    assert not any((c['row'],c['column'])==(2,3) for c in grid['cells'])
    coffee=next(c for c in grid['cells'] if c['native_text']=='Cofee break')
    assert (coffee['row'],coffee['column'],coffee['column_span'])==(15,1,3)
    banner=grid['cells'][0]
    assert banner['column_span']==4
    assert any(v['bbox']['y0']<banner['bbox']['y0'] for v in banner['vector_intersections'])
    assert not banner['empty_text_certified'] and not grid['native_text_complete_certified']
