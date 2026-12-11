"""Validation-only geometry prototype; fixtures are generated offline PDFs."""
from copy import deepcopy
from io import BytesIO

from PIL import Image
import pymupdf as fitz
import pytest

from pdf_content_benchmark.validation.source_painted_table_grid import (
    analyze_pdf, source_cell_receipt, verify_against_pdf, verify_cell_receipt_against_pdf)


def fixture(tmp_path, *, gap=False, overlap=False, panels=False, jitter=False, vectors=False, images=False, native=True):
    pdf=fitz.open();p=pdf.new_page(width=260,height=180)
    rectangles=[]
    for row in range(3):
        for column in range(2):
            # The middle row is one measured two-column source cell.
            if row == 1 and column:
                continue
            x,y=20+column*100,20+row*40
            width=200 if row == 1 else 100
            if panels:
                x+=5;y+=5;width-=10
            if gap and row == 2 and column == 1:
                continue
            if jitter and row == 2:
                y+=.02
            r=fitz.Rect(x,y,x+width,y+40-(10 if panels else 0))
            p.draw_rect(r,color=None,fill=(.8,.9,.95))
            rectangles.append(r)
    if overlap:
        p.draw_rect(fitz.Rect(30,30,70,45),color=None,fill=(.2,.3,.4))
    if native:
        p.insert_text((25,40),'Cofee break',fontsize=10)
        p.insert_text((25,80),'Measured merged field',fontsize=10)
        p.insert_text((125,120),'literal repeated field',fontsize=10)
    if vectors:
        p.draw_circle(fitz.Point(150,40),5,color=(0,0,0),fill=(0,0,0))
    if images:
        data=BytesIO();Image.new('RGB',(8,8),'red').save(data,format='PNG')
        p.insert_image(fitz.Rect(180,105,205,125),stream=data.getvalue())
    path=tmp_path/'source.pdf';pdf.save(path);pdf.close()
    return path


def single(report):
    candidates=report['pages'][0]['candidates']
    assert len(candidates)==1
    return candidates[0]


def test_exact_painted_tiling_preserves_measured_merge_and_literal_native_spelling(tmp_path):
    path=fixture(tmp_path)
    report=analyze_pdf(path)
    grid=single(report)
    assert (grid['row_count'],grid['column_count'])==(3,2)
    assert len(grid['cells'])==5
    merged=next(c for c in grid['cells'] if c['row']==1)
    assert (merged['column'],merged['column_span'],merged['row_span'])==(0,2,1)
    assert merged['native_text']=='Measured merged field'
    assert next(c for c in grid['cells'] if (c['row'],c['column'])==(0,0))['native_text']=='Cofee break'
    assert 'Coffee' not in str(report)
    assert verify_against_pdf(report,path)
    assert not report['output_text_changed'] and not report['human_reviewed'] and not report['fidelity_certified']


@pytest.mark.parametrize('kind',['gap','overlap','panels'])
def test_gaps_overlapping_paints_and_separated_prose_panels_are_not_a_proven_grid(tmp_path,kind):
    report=analyze_pdf(fixture(tmp_path,**{kind:True}))
    assert not report['pages'][0]['candidates']
    assert report['pages'][0]['rejections']


def test_background_under_grid_is_overlap_not_a_second_table_layer(tmp_path):
    path=fixture(tmp_path)
    doc=fitz.open(path);p=doc[0]
    p.draw_rect(fitz.Rect(20,20,220,140),color=None,fill=(1,.9,.8))
    alternate=tmp_path/'layered.pdf';doc.save(alternate);doc.close()
    report=analyze_pdf(alternate)
    assert not report['pages'][0]['candidates']
    assert report['pages'][0]['rejections'][0]['reason']=='gap_or_overlapping_paint_cells'


def test_bounded_coordinate_clustering_is_recorded_not_claimed_exact_original_geometry(tmp_path):
    grid=single(analyze_pdf(fixture(tmp_path,jitter=True)))
    assert grid['snapped_grid_exact_once']
    assert grid['coordinate_snapping_changes_original_geometry']
    assert 0 < grid['maximum_coordinate_adjustment_points'] <= .05


def test_vector_image_and_no_native_text_are_explicitly_not_proof_of_blank_cells(tmp_path):
    grid=single(analyze_pdf(fixture(tmp_path,vectors=True,images=True,native=False)))
    assert all(c['native_text']=='' and not c['empty_text_certified'] for c in grid['cells'])
    assert any(c['vector_intersections'] for c in grid['cells'])
    assert any(c['image_intersections'] for c in grid['cells'])
    assert not grid['empty_cells_certified'] and not grid['native_text_complete_certified']
    assert not grid['table_semantics_certified']


@pytest.mark.parametrize('field',['geometry','span','native_text','source_hash','candidate_hash','page'])
def test_regeneration_rejects_geometry_text_provenance_and_hash_tampering(tmp_path,field):
    path=fixture(tmp_path);report=analyze_pdf(path);modified=deepcopy(report)
    c=modified['pages'][0]['candidates'][0]['cells'][0]
    if field=='geometry':c['bbox']['x1']+=1
    elif field=='span':c['column_span']=2
    elif field=='native_text':c['native_text']='Coffee break'
    elif field=='source_hash':modified['source_pdf_sha256']='0'*64
    elif field=='candidate_hash':modified['pages'][0]['candidates'][0]['evidence_sha256']='0'*64
    else:modified['actual_pdf_pages']=[0]
    assert not verify_against_pdf(modified,path)


def test_a_different_source_document_cannot_substitute_for_frozen_evidence(tmp_path):
    path=fixture(tmp_path);report=analyze_pdf(path)
    original=path.read_bytes();fixture(tmp_path,native=False)
    assert path.read_bytes()!=original and not verify_against_pdf(report,path)


def test_less_than_three_rows_or_two_columns_never_becomes_a_table_candidate(tmp_path):
    doc=fitz.open();p=doc.new_page()
    for row in range(4):p.draw_rect(fitz.Rect(20,20+row*30,100,50+row*30),color=None,fill=(.9,.9,.9))
    path=tmp_path/'one-column.pdf';doc.save(path);doc.close()
    assert not analyze_pdf(path)['pages'][0]['candidates']


def test_boundary_word_center_remains_unassigned_instead_of_choosing_a_cell(tmp_path):
    path=fixture(tmp_path,native=False);doc=fitz.open(path);p=doc[0]
    word='EDGE';length=fitz.get_text_length(word,fontsize=10)
    p.insert_text((120-length/2,40),word,fontsize=10)
    alternate=tmp_path/'boundary.pdf';doc.save(alternate);doc.close()
    grid=single(analyze_pdf(alternate))
    assert not any(c['native_words'] for c in grid['cells'])
    assert grid['unassigned_native_words'][0]['text']=='EDGE'


def test_whole_cell_receipt_is_native_text_free_and_recomputed_from_source(tmp_path):
    path=fixture(tmp_path,jitter=True);report=analyze_pdf(path);grid=single(report)
    receipt=source_cell_receipt(report,1,grid['candidate_id'],1,0)
    assert receipt['column_span']==2 and verify_cell_receipt_against_pdf(receipt,path)
    assert 'Cofee' not in str(receipt) and 'Measured merged field' not in str(receipt)
    assert receipt['bbox']==dict(zip(('x0','y0','x1','y1'),receipt['source_rectangles'][0]['rect']))
    assert not receipt['expected_text_supplied'] and not receipt['contains_all_nearby_glyphs_certified']
    receipt['bbox']['y0']-=10
    assert not verify_cell_receipt_against_pdf(receipt,path)


def test_a_logical_slot_inside_a_merged_cell_is_not_an_independent_physical_source_cell(tmp_path):
    report=analyze_pdf(fixture(tmp_path));grid=single(report)
    with pytest.raises(ValueError,match='physical source cell'):
        source_cell_receipt(report,1,grid['candidate_id'],1,1)
