"""Offline Stage 6 recovery: no SDK or provider credentials are used."""
from copy import deepcopy
from dataclasses import replace
import json
from types import SimpleNamespace

import pytest

from policy_mapping_v2.core.orchestrator import DocumentExtractionResult, DocumentMappingResult
from policy_mapping_v2.core.document_processing.readers import DocumentUnit
from policy_mapping_v2.core.schemas import MappingValidationDecision, PolicyActionCandidate, PolicyActionRow
from policy_mapping_v2.matching.exclusion_recovery import plan_recovery
from policy_mapping_v2.matching.mapping_recovery import (
    ExclusionReview,
    apply_instrument_overrides,
    review_exclusions,
    validate_review,
)
from policy_mapping_v2.workflow.storage import atomic_record, digest, read_json


QUOTE = 'The Centre shall provide training in genetic improvement of livestock.'
OPTIONS = [dict(roadmap_action_number='1A', domain='Livestock',
                roadmap_action_in_brief='Improve genetic efficiency', domain_other_action=False),
           dict(roadmap_action_number='1J', domain='Livestock',
                roadmap_action_in_brief='Other', domain_other_action=True)]


class Log:
    def __init__(self): self.events = []
    def log_event(self, **values): self.events.append(values)


def setup(tmp_path, *, number=1, responder=None, bad_quote=False):
    unit = DocumentUnit(unit_id='P1', text=QUOTE, locator='PDF p. 1', page_number=1)
    runtime = SimpleNamespace(record=SimpleNamespace(source_id='D001', authoritative_pdf_sha256='hash'),
                              unit_lookup={'P1': unit})
    actions = [PolicyActionCandidate(candidate_id=f'D001-A{i}', source_id='D001', domain='Livestock',
        policy_action='Provide training in genetic improvement of livestock.', instrument_type='Regulation',
        evidence_quote='This invented sentence is absent.' if bad_quote else QUOTE,
        page_or_section='PDF p. 1', source_unit_ids=['P1'], atomic_measure='Provide genetic training.',
        extraction_explanation='Explicit duty in the original source.',
        policy_document='Synthetic Bill', origin_chunk_id='C1') for i in range(1, number+1)]
    extraction = DocumentExtractionResult(runtime=runtime, actions=actions)
    payload = [{**c.model_dump(mode='json'), 'candidate_type':'policy_action', 'roadmap_options':deepcopy(OPTIONS),
        'initial_match_decision':dict(candidate_id=c.candidate_id, outcome='Medium', roadmap_action_number='1A'),
        'roadmap_shortlist_control':{'criteria_evaluated_numbers':['1A']}} for c in actions]
    decisions = [MappingValidationDecision(candidate_id=c.candidate_id, candidate_type='policy_action',
        decision='REJECT', validated_outcome='EXCLUDE', error_codes=['WRONG_INSTRUMENT'],
        explanation='The provisional regulation classification is not supported.') for c in actions]
    log, calls = Log(), []
    def reply(**kwargs):
        calls.append(kwargs)
        cid = kwargs['audit_context']['candidate_ids'][0]
        result = responder(cid) if responder else response(cid)
        # Exercise the same on-disk request/response linkage as the real transport.
        request = {'logical':{'model':'test-model','reasoning':{'effort':'high'},'input':kwargs['input_items']}}
        body = result.model_dump(mode='json')
        response_bytes = {'status':'completed', 'output_text':json.dumps(body)}
        request_path = tmp_path / 'requests' / (cid+'.md')
        atomic_record(request_path, request)
        call = dict(request_id=cid+'-RPC', schema_name='ExclusionReview', status='succeeded', source_id='D001',
            provider='openai', input_file=str(request_path.relative_to(tmp_path)), input_sha256=digest(request),
            parameters={'model':'test-model','reasoning_effort':'high'},
            response=response_bytes, parsed_response=body)
        call_path = tmp_path / 'calls' / (cid+'.md')
        atomic_record(call_path, call)
        kwargs['receipt'].update(request_id=call['request_id'], call_file=str(call_path),
            input_sha256=call['input_sha256'], response_sha256=digest(response_bytes))
        return result
    pipeline = SimpleNamespace(_workflow_context={'roadmap_snapshot':deepcopy(OPTIONS), 'run_dir':tmp_path},
        api_key='offline', models=SimpleNamespace(agent_5_model='test-model', agent_5_reasoning='high'))
    pipeline._audit = lambda:log
    pipeline._new_agent = lambda *a, **k:SimpleNamespace(structured_call=reply)
    return pipeline, extraction, payload, decisions, calls, log


def response(cid='D001-A1', *, selected='1A', correction='Capacity building'):
    decision = dict(candidate_id=cid, candidate_type='policy_action', decision='REVISE' if selected else 'REJECT',
        validated_outcome='Medium' if selected else 'EXCLUDE', roadmap_action_number=selected,
        error_codes=[] if selected else ['WRONG_OUTCOME'], explanation='Reviewed complete source and criteria.')
    components = dict(roadmap_action_number=selected or '1A', intervention_match=True, object_match=True,
        outcome_match=True, actor_or_beneficiary_match=True, scale_match=True, mechanism_match=True,
        mandatory_qualifiers_match=True, disqualifier_triggered=False, stronger_candidate_exists=False,
        failure_codes=[], assessment='The source supports every mandatory component.')
    return ExclusionReview.model_validate(dict(decision=decision, criteria_assessments=[
        dict(roadmap_action_number=o['roadmap_action_number'], passes=o['roadmap_action_number']==selected,
            explanation='Source-specific criterion assessment.',
            component_assessment=components if o['roadmap_action_number']==selected else None) for o in OPTIONS],
        corrected_instrument_type=correction, instrument_basis_quote='provide training' if correction else ''))


def test_recovery_corrects_output_classification_without_mutating_source_and_reuses_receipt(tmp_path):
    p, extraction, payload, decisions, calls, log = setup(tmp_path)
    before = extraction.actions[0].model_dump(mode='json')
    reviewed = review_exclusions(p, extraction.runtime, payload, decisions, extraction)
    assert reviewed[0].roadmap_action_number == '1A'
    assert extraction.actions[0].model_dump(mode='json') == before
    row = PolicyActionRow(country='Kenya', domain='Livestock', links_to_which_Roadmap_Action='Improve genetic efficiency',
        links_to_which_Roadmap_Action_number='1A', policy_action=before['policy_action'],
        policy_document='Synthetic Bill', page_or_section='PDF p. 1', instrument_type='Regulation',
        evidence_quote=QUOTE, alignment_with_roadmap='Medium', explanation='Source-supported measure.')
    mapping = DocumentMappingResult(extraction=extraction, mapping_validations=reviewed, action_rows=[row])
    apply_instrument_overrides(p, mapping)
    assert mapping.action_rows[0].instrument_type.value == 'Capacity building'
    assert extraction.actions[0].instrument_type.value == 'Regulation'
    assert review_exclusions(p, extraction.runtime, payload, decisions, extraction) == reviewed
    assert len(calls) == 1
    assert 'EXCLUSION_REVIEW_REUSED' in {e['event_type'] for e in log.events}


@pytest.mark.parametrize('tamper', ['candidate', 'code', 'missing', 'component', 'basis', 'investment'])
def test_invalid_review_cannot_replace_exclusion(tmp_path, tamper):
    p, ex, payload, decisions, calls, log = setup(tmp_path)
    ticket = plan_recovery(payload, decisions, source_id='D001', verified_source_ids=['D001-A1']).tickets[0]
    reply = response()
    if tamper == 'candidate': reply.decision.candidate_id = 'D002-A1'
    if tamper == 'code': reply.decision.roadmap_action_number = '9O'
    if tamper == 'missing': reply.criteria_assessments.pop()
    if tamper == 'component': reply.criteria_assessments[0].component_assessment.outcome_match = False
    if tamper == 'basis': reply.instrument_basis_quote = 'invented financing claim'
    if tamper == 'investment': reply.corrected_instrument_type = 'Public investment'
    # Reparse enum fields as the transport does.
    reply = ExclusionReview.model_validate(reply.model_dump(mode='json'))
    with pytest.raises(ValueError): validate_review(reply, ticket, {r['roadmap_action_number']:r for r in OPTIONS})


def test_focused_review_keeps_verified_link_when_instrument_quote_is_unsupported(tmp_path):
    from policy_mapping_v2.matching.automatic_review import VERSION
    from policy_mapping_v2.matching.mapping_recovery import INSTRUMENT_REVIEW_VERSION

    def responder(cid):
        reply = response(cid)
        reply.instrument_basis_quote = 'This invented financing commitment is absent from the source.'
        return reply

    p, ex, payload, decisions, calls, log = setup(tmp_path, responder=responder)
    p.agent_factory = SimpleNamespace(profile={'automatic_review_version': VERSION,
                                              'instrument_review_version': INSTRUMENT_REVIEW_VERSION})
    reviewed = review_exclusions(p, ex.runtime, payload, decisions, ex)
    assert reviewed[0].roadmap_action_number == '1A'
    override = p._mapping_instrument_overrides['D001', 'D001-A1']
    assert override['instrument_type'] == 'Unverified'
    assert override['original_instrument_type'] == 'Regulation'
    assert 'source-bound basis' in override['classification_reason']
    assert ex.actions[0].instrument_type.value == 'Regulation'
    assert review_exclusions(p, ex.runtime, payload, decisions, ex) == reviewed
    assert len(calls) == 1

    ticket = plan_recovery(payload, decisions, source_id='D001', verified_source_ids=['D001-A1']).tickets[0]
    reply = responder('D001-A1')
    reply.criteria_assessments[0].component_assessment.mechanism_match = False
    with pytest.raises(ValueError, match='full component'):
        validate_review(reply, ticket, {r['roadmap_action_number']:r for r in OPTIONS}, separate_instrument=True)


def test_keyed_focused_review_preserves_valid_exclusion_and_reuses_receipt(tmp_path):
    from policy_mapping_v2.matching.mapping_recovery import (
        FOCUSED_SCHEMA_VERSION,
        canonical_focused_response,
        focused_output_model,
    )

    p, ex, payload, decisions, calls, _ = setup(tmp_path)
    ticket = plan_recovery(payload, decisions, source_id='D001', verified_source_ids=['D001-A1']).tickets[0]
    model = focused_output_model(ticket, FOCUSED_SCHEMA_VERSION)
    raw = response(selected=None, correction=None).model_dump(mode='json')
    raw['decision']['decision'] = 'APPROVE'
    raw['criteria_assessments'] = {f'rm_{r["roadmap_action_number"]}': {
        key: value for key, value in r.items() if key != 'roadmap_action_number'} for r in raw['criteria_assessments']}
    reply = model.model_validate(raw)
    assert canonical_focused_response(reply).decision.decision.value == 'REJECT'
    missing = deepcopy(raw)
    del missing['criteria_assessments']['rm_1J']
    with pytest.raises(ValueError, match='rm_1J'):
        model.model_validate(missing)
    contradiction = deepcopy(raw)
    contradiction['criteria_assessments']['rm_1A']['passes'] = True
    with pytest.raises(ValueError, match='must be rejected'):
        canonical_focused_response(model.model_validate(contradiction))

    p, ex, payload, decisions, calls, _ = setup(tmp_path, responder=lambda _cid: reply)
    p.agent_factory = SimpleNamespace(profile={'focused_schema_version': FOCUSED_SCHEMA_VERSION})
    first = review_exclusions(p, ex.runtime, payload, decisions, ex)
    assert first[0].error_codes[0].value == 'WRONG_OUTCOME'
    assert review_exclusions(p, ex.runtime, payload, decisions, ex) == first
    assert len(calls) == 1


def test_other_cannot_displace_passing_specific(tmp_path):
    p, ex, payload, decisions, *_ = setup(tmp_path)
    ticket = plan_recovery(payload, decisions, source_id='D001', verified_source_ids=['D001-A1']).tickets[0]
    reply = response(selected='1J')
    part = response().criteria_assessments[0]
    reply.criteria_assessments[0] = part
    with pytest.raises(ValueError, match='passing specific'):
        validate_review(reply, ticket, {r['roadmap_action_number']:r for r in OPTIONS})


def test_competing_pathway_requires_affirmative_mechanism_evidence(tmp_path):
    _, _, payload, decisions, *_ = setup(tmp_path)
    ticket = plan_recovery(payload, decisions, source_id='D001', verified_source_ids=['D001-A1']).tickets[0]
    ticket = replace(ticket, comparison_action_numbers=('1A',))
    reply = response(correction=None)
    reply.criteria_assessments[0].component_assessment.mechanism_match = 'not_applicable'
    with pytest.raises(ValueError, match='competing pathway requires'):
        validate_review(reply, ticket, {r['roadmap_action_number']: r for r in OPTIONS})


def test_target_secondary_cannot_repeat_the_primary_code(tmp_path):
    _, _, payload, decisions, *_ = setup(tmp_path)
    ticket = plan_recovery(payload, decisions, source_id='D001', verified_source_ids=['D001-A1']).tickets[0]
    ticket = replace(ticket, candidate_type='policy_target', allow_instrument_repair=False)
    value = response(correction=None).model_dump(mode='json')
    value['decision'].update(candidate_type='policy_target', second_roadmap_action_number='1A')
    with pytest.raises(ValueError, match='distinct specific Action'):
        validate_review(ExclusionReview.model_validate(value), ticket,
                        {r['roadmap_action_number']: r for r in OPTIONS})


def test_supported_other_can_be_reclassified_and_corrected_in_one_receipted_review(tmp_path):
    from policy_mapping_v2.matching.automatic_review import VERSION

    quote = 'The county shall provide food-safety services in public abattoirs.'
    options = [dict(roadmap_action_number=code, domain=domain, domain_other_action=True)
               for code, domain in [('1J', 'Livestock'), ('4K', 'Enabling Healthy Diets for All')]]

    def responder(cid):
        value = response(cid, correction=None).model_dump(mode='json')
        assessed = value['criteria_assessments']
        assessed[0]['roadmap_action_number'] = '4K'
        assessed[0]['component_assessment']['roadmap_action_number'] = '4K'
        value['decision']['roadmap_action_number'] = '4K'
        value.update(corrected_instrument_type='Regulation', instrument_basis_quote='shall provide food-safety services')
        return ExclusionReview.model_validate(value)

    p, extraction, payload, _, calls, _ = setup(tmp_path, responder=responder)
    p.agent_factory = SimpleNamespace(profile={'automatic_review_version': VERSION})
    p._workflow_context['roadmap_snapshot'] = options
    action = extraction.actions[0].model_copy(update={
        'policy_action': 'Provide food-safety services in public abattoirs.', 'evidence_quote': quote,
        'instrument_type': 'Public investment'})
    extraction.actions = [PolicyActionCandidate.model_validate(action.model_dump(mode='json'))]
    extraction.runtime.unit_lookup['P1'].text = quote
    payload[0].update(extraction.actions[0].model_dump(mode='json'), roadmap_options=options)
    payload[0]['roadmap_shortlist_control'] = {'instrument_objection': True}
    first = MappingValidationDecision(candidate_id=action.candidate_id, candidate_type='policy_action',
        decision='APPROVE', validated_outcome='Medium', roadmap_action_number='1J',
        explanation='The existing row was included under Livestock Other.')
    reviewed = review_exclusions(p, extraction.runtime, payload, [first], extraction)
    assert reviewed[0].roadmap_action_number == '4K'
    assert len(calls) == 1
    assert p._mapping_instrument_overrides[('D001', action.candidate_id)]['instrument_type'] == 'Regulation'
    again = review_exclusions(p, extraction.runtime, payload, [first], extraction)
    assert again == reviewed and len(calls) == 1


@pytest.mark.parametrize('selected',['1A',None])
def test_unused_instrument_basis_preserves_inclusion_and_exclusion(tmp_path,selected):
    p,ex,payload,decisions,*_=setup(tmp_path)
    ticket=plan_recovery(payload,decisions,source_id='D001',verified_source_ids=['D001-A1']).tickets[0]
    reply=response(selected=selected,correction=None)
    reply.instrument_basis_quote='An unused explanatory quote, not a classification change.'
    assert validate_review(reply,ticket,{r['roadmap_action_number']:r for r in OPTIONS}) is reply
    assert reply.instrument_basis_quote.startswith('An unused'), 'Raw explanatory metadata remains auditable'


def test_laboratory_cannot_keep_unsupported_public_investment_after_focused_review(tmp_path):
    _, _, payload, decisions, _, _ = setup(tmp_path)
    payload[0]['instrument_type'] = 'Public investment'
    ticket = plan_recovery(payload, decisions, source_id='D001', verified_source_ids=['D001-A1']).tickets[0]
    catalog = {r['roadmap_action_number']: r for r in OPTIONS}
    with pytest.raises(ValueError, match='flagged Public investment'):
        validate_review(response(correction=None), ticket, catalog)
    assert validate_review(response(), ticket, catalog).corrected_instrument_type.value == 'Capacity building'


def test_failure_keeps_prior_decision_and_does_not_stop_other_candidate_or_retry(tmp_path):
    def responder(cid):
        if cid == 'D001-A1': raise RuntimeError('Scripted transport outage')
        return response(cid)
    p, ex, payload, decisions, calls, log = setup(tmp_path, number=2, responder=responder)
    results = review_exclusions(p, ex.runtime, payload, decisions, ex)
    assert [d.validated_outcome.value for d in results] == ['EXCLUDE', 'Medium']
    again = review_exclusions(p, ex.runtime, payload, decisions, ex)
    assert again == results and len(calls) == 2
    assert any(e['event_type']=='EXCLUSION_REVIEW_FAILED' for e in log.events)


def test_source_failure_and_ordinary_agreed_exclusion_spend_no_requests(tmp_path):
    p, ex, payload, decisions, calls, _ = setup(tmp_path, bad_quote=True)
    assert review_exclusions(p, ex.runtime, payload, decisions, ex) == decisions
    assert not calls
    p, ex, payload, decisions, calls, log = setup(tmp_path / 'agreed')
    payload[0]['initial_match_decision'] = {'candidate_id':'D001-A1', 'outcome':'EXCLUDE'}
    decisions[0].error_codes = ['WRONG_OUTCOME']
    assert review_exclusions(p, ex.runtime, payload, decisions, ex) == decisions
    assert not calls
    plan = next(event for event in log.events if event['event_type'] == 'EXCLUSION_RECOVERY_PLAN')
    assert plan['payload']['diagnostics'][0]['reason'] == 'NO_TARGETED_RECOVERY_REASON'


def test_document_cap_and_started_attempts_prevent_repeated_requests(tmp_path, monkeypatch):
    from policy_mapping_v2.matching import mapping_recovery as module
    monkeypatch.setattr(module, 'MAX_REVIEWS_PER_DOCUMENT', 1)
    p, ex, payload, decisions, calls, log = setup(tmp_path, number=2)
    result = review_exclusions(p, ex.runtime, payload, decisions, ex)
    assert len(calls) == 1 and result[1] == decisions[1]
    assert any(e['event_type']=='EXCLUSION_RECOVERY_PLAN' and e['status']=='WARNING' for e in log.events)
    checkpoint = next((tmp_path/'checkpoints/exclusion-recovery').glob('*.md'))
    state = read_json(checkpoint)
    next(iter(state['attempts'].values()))['status'] = 'STARTED'
    atomic_record(checkpoint, state)
    assert review_exclusions(p, ex.runtime, payload, decisions, ex) == decisions
    assert len(calls) == 1


def test_tampered_provider_receipt_is_not_reused_or_retried(tmp_path):
    p, ex, payload, decisions, calls, _ = setup(tmp_path)
    review_exclusions(p, ex.runtime, payload, decisions, ex)
    call_path = next((tmp_path/'calls').glob('*.md'))
    record = read_json(call_path)
    record['response']['output_text'] = '{}'
    atomic_record(call_path, record)
    assert review_exclusions(p, ex.runtime, payload, decisions, ex) == decisions
    assert len(calls) == 1


@pytest.mark.parametrize('changed', ['candidate', 'criteria', 'context', 'binding', 'logical_model', 'parameters'])
def test_valid_receipt_for_different_inputs_cannot_be_attached_to_current_ticket(tmp_path, changed):
    p, ex, payload, decisions, calls, log = setup(tmp_path)
    review_exclusions(p, ex.runtime, payload, decisions, ex)
    checkpoint = next((tmp_path/'checkpoints/exclusion-recovery').glob('*.md'))
    state = read_json(checkpoint)
    attempt = next(iter(state['attempts'].values()))
    receipt = attempt['receipt']
    call_path = next((tmp_path/'calls').glob('*.md'))
    call = read_json(call_path)
    request_path = tmp_path/call['input_file']
    request = read_json(request_path)
    part = request['logical']['input'][0]['content'][1]
    body = json.loads(part['text'])
    candidate = body['candidates'][0]
    if changed == 'candidate': candidate['policy_action'] = 'Create an unrelated national database.'
    if changed == 'criteria': candidate['roadmap_options'][0]['roadmap_action_in_brief'] = 'Changed criterion'
    if changed == 'context': candidate['source_clause_context'] = {'governing_text':'A different mandate.'}
    if changed == 'binding': candidate['focused_review_binding']['source_pdf_sha256'] = 'different-pdf'
    if changed == 'logical_model': request['logical']['model'] = 'different-model'
    if changed == 'parameters': call['parameters']['reasoning_effort'] = 'low'
    part['text'] = json.dumps(body)
    # Simulate a valid internally consistent receipt attached to the wrong task;
    # checking only request/response hashes would incorrectly accept all cases.
    atomic_record(request_path, request)
    call['input_sha256'] = receipt['input_sha256'] = digest(request)
    atomic_record(call_path, call)
    atomic_record(checkpoint, state)
    assert review_exclusions(p, ex.runtime, payload, decisions, ex) == decisions
    assert len(calls) == 1
    assert any(e['event_type']=='EXCLUSION_REVIEW_REUSE_REJECTED' for e in log.events)


def test_shared_full_criteria_can_be_losslessly_resolved_for_receipt_reuse(tmp_path):
    from policy_mapping_v2.matching.validation_payload import compact_validation_input
    p, ex, payload, decisions, calls, _ = setup(tmp_path)
    first = review_exclusions(p, ex.runtime, payload, decisions, ex)
    checkpoint = next((tmp_path/'checkpoints/exclusion-recovery').glob('*.md'))
    state = read_json(checkpoint)
    receipt = next(iter(state['attempts'].values()))['receipt']
    call_path = next((tmp_path/'calls').glob('*.md'))
    call = read_json(call_path)
    request_path = tmp_path/call['input_file']
    request = read_json(request_path)
    request['logical']['input'] = compact_validation_input(request['logical']['input'])
    atomic_record(request_path, request)
    call['input_sha256'] = receipt['input_sha256'] = digest(request)
    atomic_record(call_path, call)
    atomic_record(checkpoint, state)
    assert review_exclusions(p, ex.runtime, payload, decisions, ex) == first
    assert len(calls) == 1


def test_no_recovery_eligibility_means_no_source_or_visual_proof_scan(tmp_path, monkeypatch):
    from policy_mapping_v2.matching import mapping_recovery as module
    p, ex, payload, decisions, calls, _ = setup(tmp_path)
    payload[0]['initial_match_decision'] = {'candidate_id':'D001-A1', 'outcome':'EXCLUDE'}
    decisions[0] = MappingValidationDecision(candidate_id='D001-A1', candidate_type='policy_action',
        decision='REJECT', validated_outcome='EXCLUDE', error_codes=['WRONG_OUTCOME'],
        explanation='An ordinary agreed substantive exclusion.')
    monkeypatch.setattr(module, '_source_verified', lambda *args:pytest.fail('Unnecessary source scan'))
    assert review_exclusions(p, ex.runtime, payload, decisions, ex) == decisions
    assert not calls


def test_only_potential_recovery_candidates_receive_source_verification(tmp_path, monkeypatch):
    from policy_mapping_v2.matching import mapping_recovery as module
    p, ex, payload, decisions, calls, _ = setup(tmp_path, number=4)
    for index in (0,1):
        decisions[index] = MappingValidationDecision(candidate_id=f'D001-A{index+1}', candidate_type='policy_action',
            decision='APPROVE', validated_outcome='Medium', roadmap_action_number='1A',
            explanation='Already included by the completed validation.')
    payload[2]['initial_match_decision'] = {'candidate_id':'D001-A3', 'outcome':'EXCLUDE'}
    decisions[2] = MappingValidationDecision(candidate_id='D001-A3', candidate_type='policy_action',
        decision='REJECT', validated_outcome='EXCLUDE', error_codes=['WRONG_OUTCOME'],
        explanation='An ordinary agreed substantive exclusion.')
    scans = []
    monkeypatch.setattr(module, '_source_verified', lambda c,rt:scans.append(c.candidate_id) or True)
    reviewed = review_exclusions(p, ex.runtime, payload, decisions, ex)
    assert scans == ['D001-A4'] and len(calls) == 1
    assert reviewed[:3] == decisions[:3] and reviewed[3].roadmap_action_number == '1A'


def test_cancel_stops_without_turning_into_exclusion_vote(tmp_path):
    from policy_mapping_v2.workflow.errors import WorkflowBudgetReached
    p, ex, payload, decisions, calls, _ = setup(tmp_path)
    def stop(): raise WorkflowBudgetReached('Run budget reached')
    p._workflow_context['check_cancel'] = stop
    with pytest.raises(WorkflowBudgetReached): review_exclusions(p, ex.runtime, payload, decisions, ex)
    assert not calls
