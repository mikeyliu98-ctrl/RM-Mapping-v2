from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pymupdf

from policy_mapping_v2.core.document_processing.chunking import DocumentChunk
from policy_mapping_v2.core.document_processing.readers import DocumentUnit
from policy_mapping_v2.core.orchestrator import DocumentExtractionResult, DocumentMappingResult
from policy_mapping_v2.evidence.legislative_context import PROPOSED_BILL
from policy_mapping_v2.closure.omission_additions import DiscoveryInventory
from policy_mapping_v2.closure.omission_repairs import (
    add_repair_context,
    include_local_repairs,
    plan_source_repairs,
    record_repair_routes,
    source_tickets,
)
from policy_mapping_v2.matching.source_corrections import resolve_corrections
from policy_mapping_v2.workflow.storage import file_digest
from policy_mapping_v2.core.schemas import (
    MappingValidationDecision,
    OmissionAuditOutput,
    PolicyActionCandidate,
)


RIGHTS = ('A livestock breeder has the right to\n(a) own any intellectual property that may arise from his breeding activities; '
          'and\n(b) be recognized as a creator of breeds and custodian of his genetic resources.')
TECHNOLOGY = ('(e) in collaboration with other institutions, research on, develop, adopt and promote '
              'reproductive technologies for animal reproduction;')


def action(identity, wording, quote, *, page='D001-P00001'):
    return PolicyActionCandidate(candidate_id=identity, source_id='D001', origin_chunk_id='C1', domain='Livestock',
        policy_action=wording, evidence_quote=quote, page_or_section='PDF p. 1', source_unit_ids=[page],
        atomic_measure=wording, instrument_type='Regulation')


def decision(candidate, *codes):
    return MappingValidationDecision(candidate_id=candidate.candidate_id, candidate_type='policy_action',
        decision='REJECT', validated_outcome='EXCLUDE', error_codes=list(codes), explanation='Synthetic saved decision.')


def saved_mapping(tmp_path):
    source = Path(tmp_path) / 'bill.pdf'
    text = f'86. {RIGHTS}\n52. The functions shall include:\n{TECHNOLOGY}\n'
    with pymupdf.open() as pdf:
        pdf.new_page().insert_textbox(pymupdf.Rect(34, 34, 520, 800), text, fontsize=10)
        pdf.save(source)
    unit = DocumentUnit('D001-P00001', 'PDF p. 1', text, 1)
    runtime = SimpleNamespace(record=SimpleNamespace(source_id='D001', legal_status=PROPOSED_BILL,
              authoritative_pdf_sha256=file_digest(source)), unit_lookup={unit.unit_id: unit},
              snapshot=SimpleNamespace(authoritative_pdf_path=source, total_pdf_pages=1, units=[unit]))
    rights = action('A1', 'Give livestock breeders intellectual-property and recognition rights.', RIGHTS)
    first = action('A2', 'Research on and develop reproductive technologies for animal reproduction.', TECHNOLOGY)
    second = action('A3', 'Adopt and promote reproductive technologies for animal reproduction.', TECHNOLOGY)
    closed = action('A4', 'Consider a different Roadmap code.', TECHNOLOGY)
    return DocumentMappingResult(DocumentExtractionResult(runtime, actions=[rights, first, second, closed],
        action_origin_pages={'C1': {unit.unit_id}}), mapping_validations=[
            decision(rights, 'COMPOSITE_ACTION', 'WRONG_INSTRUMENT'), decision(first, 'COMPOSITE_ACTION'),
            decision(second, 'COMPOSITE_ACTION'), decision(closed, 'WRONG_OUTCOME', 'INCOMPLETE_EVIDENCE')])


def test_repairs_split_without_a_draft_section_number_merge_exact_quote_and_exclude_roadmap_dispute(tmp_path):
    mapping = saved_mapping(tmp_path)
    before = [item.model_dump() for item in mapping.extraction.actions]
    plan = plan_source_repairs(mapping)
    assert set(plan.tickets) == {'A1', 'A2', 'A3'}
    assert [r.verified_clause for r in plan.repairs] == ['86(a)', '86(b)', '']
    assert [r.parents for r in plan.repairs] == [('A1',), ('A1',), ('A2', 'A3')]
    assert 'research on, develop, adopt and promote' in plan.repairs[-1].draft.policy_action
    assert all(r.draft.source_unit_ids == ['D001-P00001'] for r in plan.repairs)
    assert [item.model_dump() for item in mapping.extraction.actions] == before

    e = mapping.extraction
    chunk = DocumentChunk('C1', 'D001', list(e.runtime.unit_lookup.values()), [], [])
    ledger = [{'candidate_id': candidate.candidate_id, 'candidate_type': 'policy_action',
               'page_ids': candidate.source_unit_ids, 'wording': candidate.policy_action, 'evidence_quote': candidate.evidence_quote}
              for candidate in e.actions]
    inventory = DiscoveryInventory(ledger, source_repair_plan=plan)
    header = inventory.for_chunk(chunk)[0]
    assert [v['candidate_id'] for v in header['source_repair_tickets']] == ['A1', 'A2', 'A3']
    assert len(header['verified_python_repairs']) == 3

    reply = OmissionAuditOutput(completion={'chunk_id': 'C1', 'assigned_page_ids': ['D001-P00001'],
        'processed_page_ids': ['D001-P00001'], 'completion_status': 'COMPLETE'}, challenge_complete=True,
        audit_explanation='All source pages checked offline.')
    events = []
    log = SimpleNamespace(log_event=lambda **item: events.append(item))
    outputs, used = include_local_repairs([(chunk, reply)], plan, e.runtime, log)
    assert list(used) == list(plan.repairs) and outputs[0][1].missed_actions == [r.draft for r in plan.repairs]
    assert reply.missed_actions == []
    outside = DocumentChunk('C2', 'D001', [], list(e.runtime.unit_lookup.values()), [])
    assert 'source_repair_tickets' not in inventory.for_chunk(outside)[0]
    assert include_local_repairs([(outside, reply)], plan, e.runtime, log)[1] == []


def test_stage7_locator_proof_cannot_satisfy_a_source_dependent_approval(tmp_path):
    mapping = saved_mapping(tmp_path)
    e = mapping.extraction
    repair = plan_source_repairs(mapping).repairs[0]
    child = PolicyActionCandidate(candidate_id='new-right', source_id='D001', origin_chunk_id='C1',
                                  **repair.draft.model_dump())
    e.actions.append(child)
    pipeline = SimpleNamespace(_audit=lambda: SimpleNamespace(log_event=lambda **_: None))
    record_repair_routes(pipeline, e, [child.candidate_id], [repair])
    proof = pipeline._omission_locator_proofs[(child.source_id, child.candidate_id)]
    assert proof['fields'] == {'page_or_section': 'PDF p. 1; §86(a)'}
    contexts = add_repair_context(pipeline, e.runtime, [child], {})
    assert contexts[child.candidate_id]['locator_verification']['clause'] == '86(a)'
    assert add_repair_context(pipeline, e.runtime, [child.model_copy(update={'policy_action': 'Changed'})], {}) == {}
    claim = MappingValidationDecision(candidate_id=child.candidate_id, candidate_type='policy_action', decision='REVISE',
        validated_outcome='Medium', roadmap_action_number='9O', explanation='Revise the evidence quote before approval.')
    assert resolve_corrections(pipeline, e.runtime, [], [claim], e)[0].validated_outcome.value == 'EXCLUDE'


def test_repair_plan_rejects_wrong_page_and_edited_or_changed_source(tmp_path):
    mapping = saved_mapping(tmp_path)
    wrong = deepcopy(mapping)
    wrong.extraction.action_origin_pages['C1'] = {'D001-P00002'}
    assert not plan_source_repairs(wrong).repairs
    edited = deepcopy(mapping)
    edited.extraction.actions[0].evidence_quote = RIGHTS.replace('own any', 'lease any')
    assert all(r.parents != ('A1',) for r in plan_source_repairs(edited).repairs)
    substantive = decision(mapping.extraction.actions[0], 'COMPOSITE_ACTION', 'DISQUALIFIER_TRIGGERED')
    mapping.mapping_validations[0] = substantive
    assert 'A1' not in source_tickets(mapping)
