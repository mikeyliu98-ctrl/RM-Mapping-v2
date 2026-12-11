"""Offline regressions for majority decisions, lossless merges and completed status."""
from copy import deepcopy
import json
from threading import Barrier
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from policy_mapping_v2.core.document_processing.readers import DocumentUnit
from policy_mapping_v2.core.schemas import ErrorCode, MappingValidationDecision, MatchOutcome, PolicyActionCandidate, PolicyActionRow
from policy_mapping_v2.matching.automatic_review import (
    PositionVote,
    CompletedReview,
    resolve_conflicts,
    recover_decision,
    settle_mapping,
)
from policy_mapping_v2.matching.mapping_recovery import ExclusionReview
from policy_mapping_v2.workflow.storage import digest
from policy_mapping_v2.matching.measure_reconciliation import (
    MeasureGroup,
    MeasureGroups,
    reconcile_measures,
    deduplicate_before_matching,
    similar_pairs,
    validate_groups,
    review_ids,
    bound_groups_model,
)


class Log:
    def __init__(self): self.events = []
    def log_event(self, **values): self.events.append(values)


def pipeline(reply, **context):
    logger = Log()
    obj = SimpleNamespace(_workflow_context=context, api_key='offline',
        models=SimpleNamespace(agent_5_model='test-model',agent_5_reasoning='high'))
    obj._audit = lambda: logger
    obj._new_agent = lambda *a,**kw:SimpleNamespace(structured_call=reply)
    return obj,logger


def first(candidate='A1'):
    return MappingValidationDecision(candidate_id=candidate,candidate_type='policy_action',decision='REJECT',
        validated_outcome='EXCLUDE',error_codes=['NON_VERBATIM_QUOTE'],explanation='Capital Value instead of value.')


def item(candidate='A1'):
    return dict(candidate_id=candidate,candidate_type='policy_action',source_unit_ids=['P1'],
        policy_action='Provide for pedigree, performance testing and estimation of breeding value.',
        evidence_quote='pedigree, performance testing and estimation of breeding Value;',
        initial_match_decision=dict(candidate_id=candidate,outcome='Medium',roadmap_action_number='1A',
            explanation='Source-supported pedigree and genetic improvement regulation.'),
        roadmap_options=[{'roadmap_action_number':'1A'}],roadmap_shortlist_control={})


@pytest.mark.parametrize('votes,expected,count', [(['REVIEW'],'EXCLUDE',1),
    (['MATCH','MATCH'],'Medium',2),(['MATCH','REVIEW'],'EXCLUDE',2)])
def test_majority_uses_third_agent5_review_only_after_disagreement(votes,expected,count):
    calls = []
    def reply(**values):
        calls.append(values)
        return PositionVote(selected_position=votes[len(calls)-1],explanation='Independent source-grounded decision.')
    p,log = pipeline(reply)
    result = resolve_conflicts(p,source_id='D1',mapping_payload=[item()],mapping_validations=[first()],unit_lookup={})
    assert result[0].validated_outcome.value == expected
    assert len(calls) == count
    assert log.events[-1]['payload']['winner'] == votes[-1]
    assert len(log.events[-1]['payload']['ballots']) == count+1
    # Reviewer input contains positions, never the preceding ballot choices.
    assert all('ballots' not in json.dumps(call['input_items']) for call in calls)
    if len(calls)==2:
        assert calls[0]['input_items']!=calls[1]['input_items'], 'Independent votes must not reuse a cached answer'
    assert 'HUMAN_REVIEW_REQUIRED' not in [code.value for code in result[0].error_codes]


def test_agreed_decisions_need_no_additional_model_calls():
    p,_ = pipeline(lambda **kw:pytest.fail('Agreed candidate must not be reviewed again'))
    decision=MappingValidationDecision(candidate_id='A1',candidate_type='policy_action',decision='APPROVE',
        validated_outcome='Medium',roadmap_action_number='1A',explanation='Confirmed complete source match.')
    assert resolve_conflicts(p,source_id='D1',mapping_payload=[item()],mapping_validations=[decision],unit_lookup={})==[decision]


def test_instrument_only_objection_bypasses_binary_vote_for_structured_correction():
    from policy_mapping_v2.matching.automatic_review import VERSION
    p, _ = pipeline(lambda **kw: pytest.fail('A binary vote cannot correct a disputed classification'))
    p.agent_factory = SimpleNamespace(profile={'automatic_review_version': VERSION})
    candidate = item()
    decision = first().model_copy(update={'error_codes': ['WRONG_INSTRUMENT']})
    result = resolve_conflicts(p, source_id='D1', mapping_payload=[candidate], mapping_validations=[decision], unit_lookup={})
    assert result == [decision]
    assert candidate['roadmap_shortlist_control']['instrument_objection'] is True


def test_accepted_match_does_not_inherit_an_alternative_failure_code():
    candidate = item()
    candidate['initial_match_decision']['evaluated_options'] = [
        {'roadmap_action_number': '4K', 'failure_codes': ['WRONG_OBJECT']}]
    p, _ = pipeline(lambda **kw: PositionVote(selected_position='MATCH', explanation='The quoted duty supports the match.'))
    decision, = resolve_conflicts(p, source_id='D1', mapping_payload=[candidate], mapping_validations=[first()], unit_lookup={})
    assert decision.roadmap_action_number == '1A'
    assert not decision.error_codes


def test_conflicts_are_parallel_but_return_in_original_order():
    barrier=Barrier(2)
    def reply(**values):
        barrier.wait(timeout=3)
        return PositionVote(selected_position='REVIEW',explanation='Confirm original Agent 5 decision.')
    p,_=pipeline(reply)
    results=resolve_conflicts(p,source_id='D1',mapping_payload=[item('A1'),item('A2')],
        mapping_validations=[first('A1'),first('A2')],unit_lookup={})
    assert [v.candidate_id for v in results]==['A1','A2']


def test_third_linkage_and_human_review_are_not_valid_vote_responses():
    with pytest.raises(ValidationError):
        PositionVote(selected_position='NEITHER',explanation='Request a third linkage.')
    with pytest.raises(ValidationError):
        CompletedReview(decision=first().model_copy(update={'error_codes':['HUMAN_REVIEW_REQUIRED']}))


def candidate(cid, wording, page=1):
    return PolicyActionCandidate(candidate_id=cid,source_id='D1',domain='Livestock',policy_action=wording,
        instrument_type='Research and development',evidence_quote='The Council shall '+wording.lower(),
        page_or_section=f'PDF p. {page}',source_unit_ids=[f'P{page}'],atomic_measure=wording,
        extraction_explanation='Source-grounded livestock measure.',policy_document='Test Bill',origin_chunk_id='C1')


def group():
    return MeasureGroup(member_ids=['0','1'],representative_id='0',same_actor_scope_and_commitment=True,
        explanation='Same Council obligation, summarized again in the explanatory memorandum.')


def runtime():
    pages=[DocumentUnit(unit_id=f'P{i}',locator=f'PDF p. {i}',page_number=i,
        text='The Council shall develop improved livestock production technologies and establish feedback systems.')for i in (1,2)]
    return SimpleNamespace(record=SimpleNamespace(source_id='D1'),snapshot=SimpleNamespace(units=pages),
        unit_lookup={p.unit_id:p for p in pages})


def strict_review(body, selected='1A'):
    return ExclusionReview(decision=MappingValidationDecision(candidate_id=body['candidate_id'],
        candidate_type=body['candidate_type'],decision='APPROVE',validated_outcome='Medium',
        roadmap_action_number=selected,explanation='Source-supported complete contextual criterion.'),
        criteria_assessments=[dict(roadmap_action_number=row['roadmap_action_number'],
            passes=row['roadmap_action_number']==selected,explanation='Complete source-bound criterion checked.',
            component_assessment=dict(roadmap_action_number=selected,intervention_match=True,object_match=True,
                outcome_match=True,actor_or_beneficiary_match=True,scale_match=True,mechanism_match=True,
                mandatory_qualifiers_match=True,disqualifier_triggered=False,stronger_candidate_exists=False,
                failure_codes=[],assessment='Every required component is supported by the supplied source.')
                if row['roadmap_action_number']==selected else None) for row in body['roadmap_options']],
        corrected_instrument_type=None,instrument_basis_quote='')


def test_before_matching_merges_only_model_confirmed_repetitions_and_keeps_longer():
    a=candidate('A1','Develop improved livestock production technologies.')
    b=candidate('A2','Develop improved livestock production technologies and establish feedback systems.',2)
    p,log=pipeline(lambda **kw:MeasureGroups(groups=[group()]))
    actions,targets,decisions=deduplicate_before_matching(p,runtime(),[a,b],[])
    assert [a.candidate_id for a in actions]==['A2'] and targets==[]
    assert actions[0].source_unit_ids==['P2']
    assert actions[0].page_or_section=='PDF p. 2'
    assert decisions[0].duplicate_of_candidate_id=='A2'
    assert len(log.events[0]['payload']['originals'])==2
    assert [v['source_unit_ids'] for v in log.events[0]['payload']['repeated_occurrences']]==[['P1'],['P2']]


def test_operative_provision_outweighs_a_longer_memorandum():
    provision = candidate('A1', 'Designate laboratories for respective tests.')
    summary = candidate('A2', 'Designate laboratories for respective tests and appoint analysts to operate them.', 2)
    rt = runtime()
    rt.unit_lookup['P2'].metadata['legislative_page_role'] = 'explanatory_memorandum'
    p, log = pipeline(lambda **kw: MeasureGroups(groups=[group()]))
    kept, _, decisions = deduplicate_before_matching(p, rt, [provision, summary], [])
    assert kept == [provision]
    assert decisions[0].duplicate_of_candidate_id == provision.candidate_id
    assert log.events[0]['payload']['retained'] == provision.model_dump(mode='json')


def test_equal_values_do_not_make_different_target_populations_duplicates():
    common = dict(target_description='Livestock vaccination coverage', target_context=None,
                  target_numeric_value=50, units='percent', by_when='2030', source_id='D1')
    items = [SimpleNamespace(candidate_id='T1', beneficiary_or_coverage='Dairy cattle', **common),
             SimpleNamespace(candidate_id='T2', beneficiary_or_coverage='All herds', **common)]
    assert similar_pairs(items) == []
    with pytest.raises(ValueError, match='scope'):
        validate_groups([group()], items)


def test_duplicate_consolidation_keeps_the_representatives_visual_proof_fingerprint():
    a=candidate('A1','Develop improved livestock production technologies.')
    b=candidate('A2','Develop improved livestock production technologies and establish feedback systems.',2)
    rt=runtime(); original=b.model_dump(mode='json')
    proof={'candidate_id':'A2','candidate_sha256':digest(original),'evidence_page_ids':['P2']}
    rt.unit_lookup['P2'].metadata['visual_evidence_proofs']=json.dumps([proof])
    p,_=pipeline(lambda **kw:MeasureGroups(groups=[group()]))
    actions,_,_=deduplicate_before_matching(p,rt,[a,b],[])
    assert actions[0].model_dump(mode='json')==original
    assert digest(actions[0].model_dump(mode='json'))==proof['candidate_sha256']
    assert json.loads(rt.unit_lookup['P2'].metadata['visual_evidence_proofs'])==[proof]


def test_original_image_receipt_survives_both_duplicate_consolidation_stages(tmp_path):
    import importlib.util
    from pathlib import Path
    from policy_mapping_v2.evidence.table_routing import verify_visual_sources, visual_proof
    spec=importlib.util.spec_from_file_location('merge_visual_fixture',
        Path(__file__).with_name('test_table_repairs_context.py'))
    fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)
    factory,rt,_,source_logger=fixture.factory_and_runtime(tmp_path)
    first=PolicyActionCandidate(candidate_id='T1',source_id='D001',domain='Crops',
        policy_action='Establish nursery sites for community nutrition programmes.',
        instrument_type='Public investment',evidence_quote='Nursery sites | 200 | 300',
        page_or_section='PDF p. 5',source_unit_ids=['D001-P00005'],
        document_context_page_ids=['D001-P00003'],atomic_measure='Establish nursery sites.',
        policy_document='Synthetic plan',origin_chunk_id='C1')
    repeated=first.model_copy(update={'candidate_id':'T2','source_unit_ids':['D001-P00003'],
        'page_or_section':'PDF p. 3','policy_action':'Establish nursery sites.'})
    original=first.model_dump(mode='json')
    try:
        verify_visual_sources(factory,rt,[first],source_logger,page_ids={'D001-P00005'})
        assert visual_proof(first,rt.unit_lookup) is True
        p,_=pipeline(lambda **kw:MeasureGroups(groups=[group()]))
        kept,_,_=deduplicate_before_matching(p,rt,[first,repeated],[])
        assert kept==[first] and first.model_dump(mode='json')==original
        assert visual_proof(first,rt.unit_lookup) is True
        def row(c):
            return PolicyActionRow(country='Kenya',domain='Crops',links_to_which_Roadmap_Action='Other',
                links_to_which_Roadmap_Action_number='3N',policy_action=c.policy_action,
                policy_document=c.policy_document,page_or_section=c.page_or_section,
                instrument_type=c.instrument_type,evidence_quote=c.evidence_quote,
                alignment_with_roadmap='Medium',explanation='Synthetic source-supported nursery programme.')
        mapping=SimpleNamespace(extraction=SimpleNamespace(runtime=rt,actions=[first,repeated],targets=[]),
            action_rows=[row(first),row(repeated)],target_rows=[],mapping_validations=[
                MappingValidationDecision(candidate_id=c.candidate_id,candidate_type='policy_action',
                    decision='APPROVE',validated_outcome='Medium',roadmap_action_number='3N',
                    explanation='Synthetic source-supported nursery programme.') for c in (first,repeated)])
        reconcile_measures(p,mapping)
        assert first.model_dump(mode='json')==original and visual_proof(first,rt.unit_lookup) is True
        assert len(mapping.action_rows)==1 and mapping.action_rows[0].page_or_section=='PDF p. 5'
    finally:
        factory.close()


def test_similar_words_without_semantic_confirmation_never_delete_a_measure():
    a=candidate('A1','Require inspection of licensed feed mills annually.')
    b=candidate('A2','Require inspection of unlicensed feed mills upon complaint.',2)
    p,_=pipeline(lambda **kw:MeasureGroups(groups=[]))
    kept,_,decisions=deduplicate_before_matching(p,runtime(),[a,b],[])
    assert kept==[a,b]and decisions==[]


def test_duplicate_groups_cannot_invent_ids_overlap_or_merge_different_quantities():
    items=[candidate('A1','Set livestock coverage to 30 percent.'),candidate('A2','Set livestock coverage to 40 percent.',2)]
    assert similar_pairs(items)==[]
    with pytest.raises(ValueError,match='quantities'):validate_groups([group()],items)
    with pytest.raises(ValueError,match='invalid IDs'):
        validate_groups([group().model_copy(update={'member_ids':['0','99']})],items)


@pytest.mark.parametrize('preserve_ids', [(), ('A1',)])
def test_final_stage7_merge_preserves_evidence_and_updates_duplicate_decision(preserve_ids):
    a=candidate('A1','Assign the Council the lead-agency role for eradication.')
    b=candidate('A2','Assign the Tsetse and Trypanosomiasis Eradication Council the lead-agency role for eradication in Kenya.',2)
    def row(c):
        return PolicyActionRow(country='Kenya',domain='Livestock',links_to_which_Roadmap_Action='Livestock Other',
            links_to_which_Roadmap_Action_number='1J',policy_action=c.policy_action,policy_document='Test Bill',
            page_or_section=c.page_or_section,instrument_type=c.instrument_type,evidence_quote=c.evidence_quote,
            alignment_with_roadmap='Medium',explanation='Proposal only. Supported institutional eradication responsibility.')
    mapping=SimpleNamespace(extraction=SimpleNamespace(runtime=runtime(),actions=[a,b],targets=[]),
        action_rows=[row(a),row(b)],target_rows=[],mapping_validations=[first('A1'),first('A2')])
    mapping.mapping_validations=[MappingValidationDecision(candidate_id=c.candidate_id,candidate_type='policy_action',
        decision='APPROVE',validated_outcome='Medium',roadmap_action_number='1J',explanation='Supported livestock measure.')for c in (a,b)]
    mapping.action_rows[0].page_or_section += '; §14(2)'
    p,log=pipeline(lambda **kw:MeasureGroups(groups=[group()]))
    original=[c.model_dump(mode='json') for c in (a,b)]
    original_first_row = mapping.action_rows[0].model_dump(mode='json')
    original_first_decision = mapping.mapping_validations[0].model_dump(mode='json')
    assert reconcile_measures(p, mapping, preserve_ids={'A1', 'A2'}) is mapping
    assert len(mapping.action_rows) == 2 and not log.events
    result=reconcile_measures(p,mapping,preserve_ids=preserve_ids)
    assert len(result.action_rows)==1
    if preserve_ids:
        assert result.action_rows[0].model_dump(mode='json') == original_first_row
        assert result.mapping_validations[0].model_dump(mode='json') == original_first_decision
        assert result.mapping_validations[1].error_codes[0].value == 'DUPLICATE_SAME_SOURCE'
    else:
        assert result.action_rows[0].policy_action == b.policy_action
        assert result.action_rows[0].page_or_section == 'PDF p. 2'
        assert result.mapping_validations[0].error_codes[0].value == 'DUPLICATE_SAME_SOURCE'
        assert result.mapping_validations[1].roadmap_action_number == '1J'
    assert len(log.events[-1]['payload']['original_rows'])==2
    assert log.events[-1]['payload']['original_rows'][0]['page_or_section'].endswith('§14(2)')
    assert a.evidence_quote in [r['evidence_quote']for r in log.events[-1]['payload']['original_rows']]
    assert [c.model_dump(mode='json') for c in (a,b)]==original


def test_cost_aggregation_ignores_stale_snapshots_of_one_physical_call():
    from policy_mapping_v2.workflow.catalog import cost_summary
    running=dict(call_id='same-call',model='test',status='running',usage=None)
    complete={**running,'status':'succeeded','completed_at':'2026-11-20','usage':{'input_tokens':4,'output_tokens':2}}
    result=cost_summary([complete,running],{'local_only':True})
    assert result['api_calls']==1 and result['usage_complete']
    assert result['input_tokens']==4


def test_late_unresolved_case_is_automatically_recovered_and_exportable():
    from policy_mapping_v2.core.schemas import ActionMatchDecision
    from policy_mapping_v2.rules.profiles import load_profile
    c=candidate('A1','Provide for pedigree, performance testing and estimation of breeding value.')
    rt=runtime();rt.record.country='Kenya';rt.record.candidate_adjudication_complete=False
    rt.record.failure_reason='Incomplete Roadmap reviews: A1'
    mapping=SimpleNamespace(extraction=SimpleNamespace(runtime=rt,actions=[c],targets=[]),
        action_matches=[ActionMatchDecision(candidate_id='A1',outcome='EXCLUDE',evaluated_options=[dict(
            roadmap_action_number='1A',intervention_match=True,object_match=True,outcome_match=False,
            actor_or_beneficiary_match=True,scale_match=True,mechanism_match=True,mandatory_qualifiers_match=True,
            disqualifier_triggered=False,stronger_candidate_exists=False,assessment='Earlier incomplete review.')],
            explanation='Earlier invalid response.')],
        target_matches=[],action_rows=[],target_rows=[],
        mapping_validations=[first().model_copy(update={'error_codes':['HUMAN_REVIEW_REQUIRED']})])
    requests=[]
    def reply(**values):
        requests.append(values)
        body=json.loads(values['input_items'][0]['content'][1]['text'])['candidates'][0]
        return strict_review(body)
    p,_=pipeline(reply,roadmap_snapshot=load_profile('contextual_v2_8')['roadmap'])
    governing={'kind':'legislative_clause','activity':c.evidence_quote,
               'governing_text':'The Council shall conserve animal genetic resources.'}
    p._roadmap_source_context=lambda extraction:{'A1':governing}
    p._source_context_payload=lambda evidence:{'source_clause_context':evidence}
    original=c.model_dump(mode='json')
    result=settle_mapping(p,mapping)
    assert len(requests)==2 and requests[0]['input_items']!=requests[1]['input_items']
    assert len(result.action_rows)==1 and result.action_rows[0].links_to_which_Roadmap_Action_number=='1A'
    assert rt.record.candidate_adjudication_complete and not rt.record.failure_reason
    assert all('HUMAN_REVIEW_REQUIRED' not in v.error_codes for v in result.mapping_validations)
    assert c.model_dump(mode='json')==original
    assert all(json.loads(call['input_items'][0]['content'][1]['text'])['candidates'][0][
        'source_clause_context']==governing for call in requests)


@pytest.mark.parametrize('bad', ['missing_criteria','failed_component','wrong_criteria'])
def test_automatic_late_recovery_cannot_bypass_the_full_criteria_gate(bad):
    from policy_mapping_v2.rules.profiles import load_profile
    from policy_mapping_v2.matching.matching_v28 import DomainCriteria
    c=candidate('A1','Provide for pedigree and performance testing of livestock.')
    options=DomainCriteria(load_profile('contextual_v2_8')['roadmap']).options(
        candidate_text=c.policy_action,candidate_domain='Livestock')
    body={**c.model_dump(mode='json'),'candidate_type':'policy_action','roadmap_options':options}
    requests=[]
    def reply(**values):
        requests.append(values)
        output=strict_review(body)
        passing=next(a for a in output.criteria_assessments if a.passes)
        if bad=='missing_criteria': output.criteria_assessments=[]
        if bad=='failed_component': passing.component_assessment.outcome_match=False
        if bad=='wrong_criteria': body['roadmap_options'][0]['required_object']=['Changed supplied criterion']
        return output
    p,_=pipeline(reply,roadmap_snapshot=load_profile('contextual_v2_8')['roadmap'])
    # An invalid reply still cannot pass the gate. Since run 2026-11-26_11-06-13 it no longer raises out
    # of the document: each review is retried once, then the candidate is left unresolved for export.
    result=recover_decision(p,body,runtime().unit_lookup)
    assert result.validated_outcome==MatchOutcome.EXCLUDE and result.roadmap_action_number is None
    assert ErrorCode.HUMAN_REVIEW_REQUIRED in result.error_codes
    assert len(requests)==4


def test_strict_automatic_recovery_uses_a_third_vote_only_after_two_valid_reviews_conflict():
    from policy_mapping_v2.rules.profiles import load_profile
    catalogue=load_profile('contextual_v2_8')['roadmap']
    c=candidate('A1','Develop livestock production technology and genetic resources.')
    body={**c.model_dump(mode='json'),'candidate_type':'policy_action',
          'roadmap_options':[row for row in catalogue if row['roadmap_action_number'] in {'1A','1J'}]}
    requests=[]
    def reply(**values):
        requests.append(values)
        if values['output_model'] is PositionVote:
            return PositionVote(selected_position='REVIEW',explanation='Select the better source-supported position.')
        return strict_review(body,'1A' if len(requests)==1 else '1J')
    p,_=pipeline(reply,roadmap_snapshot=catalogue)
    result=recover_decision(p,body,runtime().unit_lookup)
    assert result.roadmap_action_number=='1J' and len(requests)==3


def test_failed_automatic_recovery_cannot_claim_resolution():
    c=candidate('A1','Provide for pedigree, performance testing and estimation of breeding value.')
    rt=runtime();rt.record.country='Kenya';rt.record.candidate_adjudication_complete=False
    mapping=SimpleNamespace(extraction=SimpleNamespace(runtime=rt,actions=[c],targets=[]),
        mapping_validations=[first().model_copy(update={'error_codes':['HUMAN_REVIEW_REQUIRED']})])
    def fail(**values): raise TimeoutError('Offline simulated API outage')
    from policy_mapping_v2.rules.profiles import load_profile
    p,_=pipeline(fail,roadmap_snapshot=load_profile('contextual_v2_8')['roadmap'])
    with pytest.raises(TimeoutError):settle_mapping(p,mapping)
    assert not rt.record.candidate_adjudication_complete


def test_real_candidate_ids_from_provider_are_mapped_to_the_exact_supplied_items():
    a=candidate('D001-A00057','Set standards for extension-service delivery.')
    b=candidate('D001-A00224','Set standards for extension-service delivery in collaboration with the counties.',2)
    reply=MeasureGroups(groups=[MeasureGroup(member_ids=['D001-A00057','D001-A00224'],
        representative_id='D001-A00057',same_actor_scope_and_commitment=True,
        explanation='Same extension-standards measure in a primary clause and its memorandum.')])
    p,log=pipeline(lambda **kw:reply)
    kept,_,decisions=deduplicate_before_matching(p,runtime(),[a,b],[])
    assert [c.candidate_id for c in kept]==['D001-A00224']
    assert decisions[0].duplicate_of_candidate_id=='D001-A00224'
    assert len(log.events)==1


def test_bound_id_schema_forbids_unknown_ids_and_temporary_positions():
    model=bound_groups_model(['D001-A00057','D001-A00224'])
    value=dict(member_ids=['D001-A00057','D001-A00224'],representative_id='D001-A00057',
        same_actor_scope_and_commitment=True,explanation='Confirmed primary and memorandum repetitions.')
    assert model.model_validate({'groups':[value]}).groups[0].representative_id=='D001-A00057'
    for bad in ('0','D001-A99999','P1'):
        with pytest.raises(ValidationError):
            model.model_validate({'groups':[{**value,'representative_id':bad}]})


def test_provider_input_has_one_candidate_id_namespace():
    a=candidate('D001-A00057','Set standards for extension-service delivery.')
    b=candidate('D001-A00224','Set standards for extension-service delivery in collaboration with the counties.',2)
    seen=[]
    def reply(**values):
        text=values['input_items'][0]['content'][0]['text']
        payload=json.loads(text[text.index('{"version"'):]);seen.append(payload)
        assert all(row['candidate_id']==row['candidate']['candidate_id']for row in payload['candidates'])
        assert payload['retrieved_pairs']==[['D001-A00057','D001-A00224']]
        return values['output_model'].model_validate({'groups':[]})
    p,_=pipeline(reply)
    kept,_,decisions=deduplicate_before_matching(p,runtime(),[a,b],[])
    assert kept==[a,b]and decisions==[]and len(seen)==1


def test_display_rows_have_explicit_review_ids_and_reused_members_fail():
    a=candidate('A1','Set standards for extension-service delivery.')
    b=candidate('A2','Set standards for extension-service delivery in collaboration with the counties.',2)
    rows=[SimpleNamespace(policy_action=c.policy_action,policy_document='Test Bill')for c in (a,b)]
    assert review_ids(rows)==['ROW-000000','ROW-000001']
    group=MeasureGroup(member_ids=['ROW-000000','ROW-000001'],representative_id='ROW-000000',
        same_actor_scope_and_commitment=True,explanation='Confirmed repetition within the same source.')
    validate_groups([group],rows)
    assert group.member_ids==['0','1']
    with pytest.raises(ValueError,match='invalid IDs'):validate_groups([group,deepcopy(group)],rows)


def test_real_ids_survive_parallel_review_batch_boundaries():
    items=[];requests=[]
    for n in range(30):
        items.extend([candidate(f'A{n}','Set livestock extension standards for programme '+str(n)+'.'),
            candidate(f'B{n}','Set livestock extension standards for programme '+str(n)+' with county collaboration.',2)])
    def reply(**values):
        text=values['input_items'][0]['content'][0]['text']
        body=json.loads(text[text.index('{"version"'):]);requests.append(body)
        assert len(body['candidates'])<=48
        groups=[dict(member_ids=pair,representative_id=pair[0],same_actor_scope_and_commitment=True,
            explanation='Scripted same-programme measure repeated in its memorandum summary.')for pair in body['retrieved_pairs']]
        return values['output_model'].model_validate({'groups':groups})
    p,_=pipeline(reply)
    kept,_,decisions=deduplicate_before_matching(p,runtime(),items,[])
    assert len(requests)==2 and len(kept)==len(decisions)==30
    assert {c.candidate_id for c in kept}=={f'B{n}'for n in range(30)}
    assert {v.duplicate_of_candidate_id for v in decisions}=={f'B{n}'for n in range(30)}
