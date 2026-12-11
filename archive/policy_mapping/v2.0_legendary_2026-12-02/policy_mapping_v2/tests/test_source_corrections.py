from copy import deepcopy
from types import SimpleNamespace
import threading

import pymupdf
import pytest

from policy_mapping_v2.core.document_processing.readers import DocumentUnit
from policy_mapping_v2.core.orchestrator import DocumentExtractionResult, DocumentMappingResult
from policy_mapping_v2.core.schemas import PolicyActionCandidate, PolicyActionRow, MappingValidationDecision
from policy_mapping_v2.matching.source_corrections import (
    SourceCorrection,
    SourceAwareOutput,
    adapt_response,
    verify_patch,
    resolve_corrections,
    apply_source_overrides,
    conditional_source_approval,
)
from policy_mapping_v2.workflow.storage import file_digest


FIRST = 'An agency shall keep proper books and records of income and expenditure.'
SECOND = 'The agency shall prepare and report accounts under the Public Audit Act.'


def setup(tmp_path):
    path = tmp_path/'source.pdf'
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((40,60),'79. (1) '+FIRST+'\n(2) '+SECOND,fontsize=10)
        pdf.save(path)
    with pymupdf.open(path) as pdf: quote = pdf[0].get_text().strip()
    unit = DocumentUnit(unit_id='D1-P00001',locator='PDF p. 1',text=quote,page_number=1)
    runtime = SimpleNamespace(snapshot=SimpleNamespace(authoritative_pdf_path=path),
        record=SimpleNamespace(source_id='D1',authoritative_pdf_sha256=file_digest(path)),
        unit_lookup={unit.unit_id:unit})
    c = PolicyActionCandidate(candidate_id='A1',source_id='D1',domain='Data',
        policy_action='Keep accounting records and prepare and report public audit accounts.',
        instrument_type='Regulation',evidence_quote=FIRST,page_or_section='PDF p. 1; §79(1)',
        source_unit_ids=[unit.unit_id],atomic_measure='Keep and report accounts.',origin_chunk_id='C1',
        policy_document='Synthetic Bill')
    patch = SourceCorrection(evidence_quote=quote,source_unit_ids=c.source_unit_ids,
        source_clauses=['79(1)','79(2)'],supports_unchanged_description=True,
        explanation='Both duties occur in consecutive subsections of the same source.')
    d = MappingValidationDecision(candidate_id='A1',candidate_type='policy_action',decision='REVISE',
        validated_outcome='Medium',roadmap_action_number='0L',
        explanation='Revise the evidence quote and locator to cover both duties.')
    factory = SimpleNamespace(_lock=threading.RLock())
    events = []
    pipeline = SimpleNamespace(agent_factory=factory,_audit=lambda:SimpleNamespace(log_event=lambda **e:events.append(e)))
    return pipeline,runtime,c,patch,d,events


def test_verified_patch_updates_final_row_and_preserves_original_candidate(tmp_path):
    from policy_mapping_v2.closure.omission_additions import merge_mapping_decisions
    from policy_mapping_v2.matching.source_corrections import retain_source_overrides

    p,rt,c,patch,d,events=setup(tmp_path)
    before=c.model_dump(mode='json')
    response=SourceAwareOutput.model_validate({'decisions':[{**d.model_dump(mode='json'),
        'source_correction':patch.model_dump(mode='json')}]})
    cleaned=adapt_response(p.agent_factory,response,{'source_id':'D1','state_before':[before]})
    assert 'source_correction' not in cleaned.decisions[0].model_dump()
    ex=DocumentExtractionResult(runtime=rt,actions=[c])
    assert resolve_corrections(p,rt,[],cleaned.decisions,ex)==cleaned.decisions
    row=PolicyActionRow(country='Kenya',domain='Data',links_to_which_Roadmap_Action='Data Other',
        links_to_which_Roadmap_Action_number='0L',policy_action=c.policy_action,
        instrument_type=c.instrument_type,evidence_quote=c.evidence_quote,page_or_section=c.page_or_section,
        policy_document='Synthetic Bill',alignment_with_roadmap='Medium',explanation=d.explanation)
    m=DocumentMappingResult(extraction=ex,action_rows=[row],mapping_validations=cleaned.decisions)
    apply_source_overrides(p,m)
    assert SECOND in m.action_rows[0].evidence_quote
    assert m.action_rows[0].page_or_section=='PDF p. 1; §79(1); §79(2)'
    assert c.model_dump(mode='json')==before
    assert {e['event_type'] for e in events}=={'SOURCE_CORRECTION_VERIFIED','SOURCE_CORRECTION_APPLIED'}
    prior = DocumentMappingResult(extraction=DocumentExtractionResult(runtime=rt))
    merged = merge_mapping_decisions(prior, m, ex, {c.candidate_id})
    assert merged.mapping_validations == m.mapping_validations
    assert merged.action_rows == m.action_rows
    assert merged.action_rows[0] is not m.action_rows[0]
    del p._source_field_overrides
    retain_source_overrides(p, merged, {c.candidate_id: d})
    assert resolve_corrections(p, rt, [], [d], ex) == [d]
    assert p._source_field_overrides[rt.record.source_id, c.candidate_id]['fields']['evidence_quote'] == row.evidence_quote


@pytest.mark.parametrize('bad',['invented','page','clause','omitted_original','unsupported','image','hash'])
def test_unsafe_corrections_fail_closed(tmp_path,bad):
    p,rt,c,patch,d,_=setup(tmp_path)
    if bad=='invented':patch.evidence_quote+=' Invented financing commitment.'
    if bad=='page':patch.source_unit_ids=['D1-P00002']
    if bad=='clause':patch.source_clauses=['80(1)']
    if bad=='omitted_original':patch.source_clauses=['79(2)']
    if bad=='unsupported':patch.supports_unchanged_description=False
    if bad=='image':rt.unit_lookup[c.source_unit_ids[0]].layout_sensitive=True
    if bad=='hash':rt.record.authoritative_pdf_sha256='changed'
    with pytest.raises(ValueError):verify_patch(c,patch,rt)


def test_lettered_citation_verifies_parent_on_preceding_page(tmp_path):
    path = tmp_path / 'bill.pdf'
    previous = '44. ( 1) The Council shall consist of the following members:\n(f) a trade union representative;'
    text = ('(g) A person nominated by a producers association;\n'
            '(h) A person nominated by communities in the affected area;\n'
            '(2) The Council shall report to the county.\n'
            '(g) An unrelated appointed member shall be appointed annually;')
    with pymupdf.open() as pdf:
        for body in (previous, text):
            pdf.new_page().insert_text((40, 60), body, fontsize=10)
        pdf.save(path)
    unit = DocumentUnit(unit_id='D1-P00002', locator='PDF p. 2', text=text, page_number=2)
    runtime = SimpleNamespace(snapshot=SimpleNamespace(authoritative_pdf_path=path),
        record=SimpleNamespace(source_id='D1', authoritative_pdf_sha256=file_digest(path)),
        unit_lookup={unit.unit_id: unit})
    quote = '\n'.join(text.splitlines()[:2])
    c = SimpleNamespace(evidence_quote=quote, page_or_section='PDF p. 2; §44(g)',
                        source_unit_ids=[unit.unit_id])
    patch = SourceCorrection(evidence_quote=quote, source_unit_ids=c.source_unit_ids,
        source_clauses=['44(g)', '44(1)(h)'], supports_unchanged_description=True,
        explanation='Both letters occur under subsection one.')
    assert verify_patch(c, patch, runtime) == {'evidence_quote': quote,
        'page_or_section': 'PDF p. 2; §44(1)(g); §44(1)(h)'}
    with pytest.raises(ValueError, match='absent'):
        verify_patch(c, patch.model_copy(update={'source_clauses': ['44(g)', '44(2)(g)']}), runtime)
    with pytest.raises(ValueError, match='absent'):
        verify_patch(c, patch.model_copy(update={'evidence_quote': text}), runtime)


def test_quote_repair_uses_the_same_ocr_letter_sequence_as_mapping():
    from policy_mapping_v2.matching.source_corrections import _verified_quote_clauses

    body = ('6. (2) The Authority shall perform these functions:\n(k) Maintain facilities;\n'
            '(1) Publish national survey and census results;\n(m) Provide technical support.')
    start = body.index('(1)')
    end = body.index('(m)')
    section, clauses = _verified_quote_clauses(body, start, end)
    assert section == '6' and clauses['6(2)(l)'] == '6(2)(l)'


def test_prose_only_conditional_approval_is_never_exported_as_repaired(tmp_path):
    p,rt,c,patch,d,events=setup(tmp_path)
    result=resolve_corrections(p,rt,[],[d],DocumentExtractionResult(runtime=rt,actions=[c]))
    assert result[0].validated_outcome.value=='EXCLUDE'
    assert result[0].error_codes[0].value=='INCOMPLETE_EVIDENCE'
    assert events[-1]['event_type']=='SOURCE_CORRECTION_UNRESOLVED'


def test_nonconditional_supported_decision_is_unchanged(tmp_path):
    p,rt,c,patch,d,events=setup(tmp_path)
    d.explanation='The unchanged source and citation support this measure.'
    assert resolve_corrections(p,rt,[],[d],DocumentExtractionResult(runtime=rt,actions=[c]))==[d]
    assert not events


def test_patch_from_another_candidate_payload_is_not_applied(tmp_path):
    p,rt,c,patch,d,events=setup(tmp_path)
    body=c.model_dump(mode='json');body['policy_action']='A different source measure.'
    p.agent_factory._source_correction_proposals={('D1','A1'):{'candidate':body,'patch':patch.model_dump(mode='json')}}
    result=resolve_corrections(p,rt,[],[d],DocumentExtractionResult(runtime=rt,actions=[c]))
    assert result[0].validated_outcome.value=='EXCLUDE'
