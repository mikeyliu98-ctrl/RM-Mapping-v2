"""Whole-document source review exports stay distinct from benchmark scores."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import pytest

from pdf_content_benchmark.reviewed_output import load_reviewed_output,source_image_path
from pdf_content_benchmark.storage import atomic_json,digest
from pdf_content_benchmark.validation.source_review_repairs import comparison_copy
from pdf_content_benchmark.source_refinement import validated_audit_review,verified_plan

ROOT=Path(__file__).resolve().parents[1]
OUTPUT=ROOT/'outputs/2026-10-20_source_reviewed_Yelemat_Tirufat'


@pytest.fixture(scope='module')
def loaded():
    if not OUTPUT.exists():pytest.skip('Local assembled source fixture is unavailable')
    return load_reviewed_output(OUTPUT)


def test_export_preserves_all_pages_and_keeps_nine_pending(loaded):
    assert len(loaded['document']['pages'])==44
    assert len(loaded['receipt']['accepted_pages'])==35
    assert loaded['receipt']['unresolved_pages']==[19,21,25,30,32,33,36,37,41]
    assert not loaded['receipt']['human_reviewed'] and not loaded['receipt']['fidelity_certified']
    assert loaded['receipt']['new_api_calls']==0
    for n in range(1,45):assert source_image_path(loaded,n).is_file()


def test_reference_and_checklist_are_explicitly_unreviewed(loaded):
    reference=json.loads((OUTPUT/'reference-draft.json').read_text());checklist=json.loads((OUTPUT/'human-review-checklist.json').read_text())
    assert reference['reviewed_pages']==[] and not reference['metadata']['human_reviewed']
    assert not reference['metadata']['independent_of_model_outputs']
    assert checklist['reviewer'] is None and not checklist['human_reviewed'] and len(checklist['pages'])==44
    assert all(p['text_fidelity']=='Unreviewed' for p in checklist['pages'])


@pytest.mark.parametrize('mutation',['document','decisions','candidates','manifest'])
def test_export_metadata_tampering_is_rejected(loaded,tmp_path,mutation):
    names=['assembled.json','assembly-manifest.json','source-repair-lineage.json','source-review-decisions.json','derived-candidates.json']
    for name in names:shutil.copyfile(OUTPUT/name,tmp_path/name)
    target={'document':'assembled.json','decisions':'source-review-decisions.json','candidates':'derived-candidates.json','manifest':'assembly-manifest.json'}[mutation]
    value=json.loads((tmp_path/target).read_text())
    if mutation=='document':value['pages'][0]['blocks'][0]['text']+='INVENTED'
    else:value['tampered']=True
    atomic_json(tmp_path/target,value)
    with pytest.raises(ValueError):load_reviewed_output(tmp_path)


def test_footer_comparison_does_not_classify_body_attribution_by_y_alone():
    prepared=json.loads((ROOT/'outputs/2026-10-20_sentence_scope_source-v5/pdf/pages/00036.json').read_text())
    state=json.loads((ROOT/'outputs/2026-10-20_full_gpt-6-luna_rules-v4_1/workflow.json').read_text())
    page=next(p for p in state['candidates']['C0002']['pages'] if p['pdf_page_number']==36)
    evidence=validated_audit_review(prepared);targets=verified_plan(prepared['source_machine_review']['directory'])['pages']['36']['targets']
    view,notes=comparison_copy(page,prepared,evidence,targets)
    attribution=[b for b in view['blocks'] if b['text'] in ['Firew Tegegne','President, Bahir Dar University.']]
    assert len(attribution)==2 and all(b['block_type']=='paragraph' for b in attribution)
    assert not any(x['comparison_type']=='footer' for x in notes['comparison_only_type_changes'] if x['block_id'] in [b['block_id'] for b in attribution])


def test_literal_source_table_typo_remains_in_final_output(loaded):
    page=next(p for p in loaded['document']['pages'] if p['pdf_page_number']==40)
    text=' '.join(c['text'] for b in page['blocks'] if b['table'] for c in b['table']['cells'])
    assert 'Cofee break' in text and 'Day 1 Saturday, 24 December 2022' in text
    assert 40 in loaded['receipt']['accepted_pages']


def test_ui_can_inspect_historical_assembled_draft_with_separate_downloads(loaded,monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.delenv('OPENAI_API_KEY',raising=False)
    app=AppTest.from_file(str(ROOT/'app.py')).run(timeout=20)
    assert not app.exception,[e.message for e in app.exception]
    next(s for s in app.selectbox if s.label=='Saved assembled draft').select(OUTPUT).run(timeout=20)
    assert any('35/44' in m.value and '9 pending' in m.value for m in app.markdown)
    chooser=next(s for s in app.selectbox if s.label=='Inspect actual PDF page')
    chooser.select(40).run(timeout=20)
    assert not app.exception
    assert any('Day 1 Saturday' in str(frame.value.values.tolist()) and 'Cofee' in str(frame.value.values.tolist()) for frame in app.dataframe)
    assert not any('![Source for' in m.value for m in app.markdown)
    assert any(d.label=='Download human-pending reference draft' for d in app.get('download_button'))
