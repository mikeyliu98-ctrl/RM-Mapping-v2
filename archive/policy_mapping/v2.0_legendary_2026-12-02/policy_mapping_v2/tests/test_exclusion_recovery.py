"""Offline regressions for bounded review selection, not automatic inclusion."""

from copy import deepcopy

import pytest

from policy_mapping_v2.core.schemas import MappingValidationDecision
from policy_mapping_v2.matching.exclusion_recovery import plan_recovery, recovery_fingerprint


def payload(cid='A1', *, match='EXCLUDE', code=None):
    return dict(candidate_id=cid, candidate_type='policy_action', source_id='D1',
        source_unit_ids=['D1-P46'], policy_action='Operate the genotyping reference laboratory.',
        evidence_quote='operate a reference laboratory for genotyping;',
        page_or_section='PDF p. 46; §52(d)', instrument_type='Public investment',
        initial_match_decision=dict(candidate_id=cid, outcome=match, roadmap_action_number=code,
                                    explanation='Original source-controlled matching judgment.'),
        roadmap_options=[{'roadmap_action_number':'1A','required_object':['Livestock genetics']}],
        source_clause_context=dict(kind='legislative_clause',page_id='D1-P46',
            source_pdf_sha256='source-hash',governing_text='The functions of the Centre shall be to',
            clause='52(d)'))


def excluded(cid='A1', *codes):
    return dict(candidate_id=cid,candidate_type='policy_action',decision='REJECT',
        validated_outcome='EXCLUDE',roadmap_action_number=None,
        error_codes=list(codes or ['WRONG_OUTCOME']),explanation='No qualifying outcome established.')


def plan(items, decisions=None, **kwargs):
    return plan_recovery(items, decisions or [excluded(p['candidate_id'])for p in items],
        source_id='D1',verified_source_ids={p['candidate_id']for p in items},
        source_pdf_sha256='source-hash',**kwargs)


def test_high_genetics_match_rejected_by_validation_gets_one_focused_review():
    item=payload(match='High',code='1A'); validation=MappingValidationDecision.model_validate(excluded())
    before=deepcopy(item)
    result=plan([item],[validation])
    assert len(result.tickets)==1
    ticket=result.tickets[0]
    assert ticket.triggers==('MATCHER_INCLUDED_VALIDATOR_EXCLUDED',)
    assert ticket.original_match['roadmap_action_number']=='1A'
    assert ticket.original_validation['validated_outcome']=='EXCLUDE'
    assert ticket.original_candidate['evidence_quote']==item['evidence_quote']
    assert item==before,'Selection must not rewrite the original candidate or decide inclusion'
    assert result.to_dict()['tickets'][0]['candidate_id']=='A1'


def test_plain_agreed_exclusion_is_not_retried_merely_because_it_is_missing():
    result=plan([payload()])
    assert not result.tickets and result.eligible_count==0
    assert result.diagnostics[0]['reason']=='NO_TARGETED_RECOVERY_REASON'


def test_verified_genetics_mechanism_gets_priority_without_automatic_inclusion():
    ordinary = payload('A1', match='High', code='1A')
    lab = payload('A2')
    lab['source_clause_context']['operative_mechanisms'] = [{
        'kind': 'genetics_service_in_genetic_resources_mandate',
        'comparison_action_numbers': ['1A'],
        'excerpts': [{'page_id': 'D1-P46', 'text': lab['evidence_quote']}],
    }]
    result = plan([ordinary, lab], [excluded('A1'), excluded('A2', 'WRONG_INSTRUMENT', 'WRONG_OUTCOME')],
                  max_candidates=1)
    assert result.tickets[0].candidate_id == 'A2'
    assert 'GOVERNED_MECHANISM_REVIEW' in result.tickets[0].triggers
    assert result.tickets[0].allow_instrument_repair
    assert result.tickets[0].original_validation['validated_outcome'] == 'EXCLUDE'
    assert result.deferred_candidate_ids == ('A1',)
    lab['source_clause_context']['operative_mechanisms'][0]['excerpts'][0]['page_id'] = 'D2-P46'
    assert not plan([lab], [excluded('A2')]).tickets


def test_feed_licensing_review_requires_its_bound_comparison_option():
    licence = payload()
    context = licence['source_clause_context']
    context['operative_mechanisms'] = [{
        'kind': 'conditional_livestock_input_licensing',
        'comparison_action_numbers': ['1J'],
        'excerpts': [{'page_id': 'D1-P46', 'text': 'Issue a licence when the applicant complies.'}],
    }]
    assert not plan([licence]).tickets
    licence['roadmap_options'].append({'roadmap_action_number': '1J'})
    assert plan([licence]).tickets[0].triggers == ('GOVERNED_MECHANISM_REVIEW',)
    assert not plan_recovery([licence], [excluded()], source_id='D1',
                             source_pdf_sha256='source-hash', verified_source_ids=[]).tickets


@pytest.mark.parametrize('target', [False, True])
def test_broad_match_gets_a_bounded_comparison_for_its_own_explicit_mechanism(target):
    item = payload(match='Medium', code='1J')
    item['roadmap_options'] = [{'roadmap_action_number': code, 'domain_other_action': True}
                               for code in ('1J', '4K')]
    wording = 'County abattoirs providing food-safety services for animal-source foods'
    if target:
        item.update(candidate_type='policy_target', target_description=wording, target='80% by 2030',
                    target_numeric_value=80, units='%', by_when='2030')
        item.pop('policy_action')
    else:
        item['policy_action'] = wording
    decision = {**excluded(), 'validated_outcome': 'Medium', 'decision': 'APPROVE',
                'roadmap_action_number': '1J', 'error_codes': []}
    assert not plan([item], [decision]).tickets
    ticket, = plan([item], [decision], compare_pathways=True).tickets
    assert ticket.triggers == ('COMPETING_ROADMAP_PATHWAY',)
    assert ticket.comparison_action_numbers == ('4K',)
    assert not ticket.allow_instrument_repair
    assert ticket.original_candidate.get('target_numeric_value') == (80 if target else None)
    item['evidence_quote'] = wording
    item['target_description' if target else 'policy_action'] = 'County abattoirs constructed and maintained'
    assert not plan([item], [decision], compare_pathways=True).tickets


def test_instrument_only_exclusion_beats_ordinary_label_review_under_same_cap():
    ordinary = payload('A1')
    decisive = payload('A2')
    decisions = [excluded('A1', 'WRONG_INSTRUMENT', 'WRONG_OUTCOME'), excluded('A2', 'WRONG_INSTRUMENT')]
    result = plan([ordinary, decisive], decisions, compare_pathways=True, max_candidates=1)
    assert result.tickets[0].candidate_id == 'A2'
    assert 'DECISIVE_INSTRUMENT_CORRECTION' in result.tickets[0].triggers
    assert result.deferred_candidate_ids == ('A1',)


def test_changed_review_budget_retains_source_backed_code_disputes_and_omissions():
    omitted = [payload(f'M{i}') for i in range(13)]
    for item in omitted:
        item['source_clause_context']['operative_mechanisms'] = [{
            'kind': 'genetics_service_in_genetic_resources_mandate', 'comparison_action_numbers': ['1A'],
            'excerpts': [{'page_id': 'D1-P46', 'text': item['evidence_quote']}] }]
    accepted = []
    decisions = [excluded(item['candidate_id'], 'WRONG_INSTRUMENT', 'WRONG_OUTCOME') for item in omitted]
    for cid, existing, alternative, kind in (
            ('G1', '1J', '9O', 'cross_level_livestock_coordination'),
            ('G2', '1C', '1J', 'animal_disease_programme_governance')):
        item = payload(cid, match='High', code=existing)
        item['roadmap_options'] = [{'roadmap_action_number': code, 'domain_other_action': code in {'1J', '9O'}}
                                   for code in (existing, alternative)]
        item['source_clause_context']['operative_mechanisms'] = [{
            'kind': kind, 'comparison_action_numbers': [alternative],
            'excerpts': [{'page_id': 'D1-P46', 'text': item['evidence_quote']}] }]
        accepted.append(item)
        decisions.append({**excluded(cid), 'decision': 'APPROVE', 'validated_outcome': 'High',
                          'roadmap_action_number': existing, 'error_codes': []})
    result = plan([*omitted, *accepted], decisions, compare_pathways=True, prefer_roadmap=True, max_candidates=12)
    assert {t.candidate_id for t in result.tickets[:2]} == {'G1', 'G2'}
    assert len(result.tickets) == 12 and all(t.candidate_id.startswith('M') for t in result.tickets[2:])
    accepted[0]['source_clause_context']['source_pdf_sha256'] = 'wrong-pdf'
    result = plan([*omitted, *accepted], decisions, compare_pathways=True, prefer_roadmap=True, max_candidates=12)
    assert all(t.candidate_id != 'G1' for t in result.tickets)


def test_completed_majority_is_not_overridden_by_an_unchanged_extra_ballot():
    item=payload(match='High',code='1A')
    item['roadmap_shortlist_control']={'automatic_majority_resolved':True}
    assert not plan([item]).tickets
    # A concrete instrument correction is a new analytical task, not a repeat vote.
    result=plan([item],[excluded('A1','WRONG_INSTRUMENT')])
    assert result.tickets[0].allow_instrument_repair


def test_provisional_instrument_issue_can_be_repaired_without_source_rewriting():
    result=plan([payload()],[excluded('A1','WRONG_INSTRUMENT','WRONG_OUTCOME')])
    assert result.tickets[0].allow_instrument_repair
    assert result.tickets[0].triggers==('PROVISIONAL_INSTRUMENT_REPAIR',)
    assert result.tickets[0].original_candidate['instrument_type']=='Public investment'


def test_target_review_never_authorizes_an_action_instrument_override():
    item=payload(match='High',code='1A')
    item.update(candidate_type='policy_target',target_description='Supply approved breeding material by 2030',
                target_numeric_value=100,units='units',by_when='2030')
    item.pop('instrument_type');item.pop('policy_action')
    validation=excluded('A1','WRONG_INSTRUMENT');validation['candidate_type']='policy_target'
    result=plan([item],[validation])
    assert len(result.tickets)==1 and not result.tickets[0].allow_instrument_repair
    assert result.tickets[0].original_candidate['target_numeric_value']==100


@pytest.mark.parametrize('code',['NON_VERBATIM_QUOTE','DUPLICATE_SAME_SOURCE','SUPERSEDED_TEXT',
    'NOT_POLICY_ACTION','BACKGROUND_ONLY','DISQUALIFIER_TRIGGERED'])
def test_actual_source_or_eligibility_failures_are_not_reopened(code):
    result=plan([payload(match='High',code='1A')],[excluded('A1',code,'WRONG_INSTRUMENT')])
    assert not result.tickets


def test_extraction_source_rejection_takes_precedence_over_positive_matching():
    source_failure=dict(candidate_id='A1',decision='REJECT',error_codes=['LOCATOR_MISMATCH'])
    result=plan([payload(match='High',code='1A')],extraction_decisions=[source_failure])
    assert not result.tickets
    assert result.diagnostics[0]['reason']=='EXTRACTION_REJECTED'


def test_false_memorandum_locator_objection_requires_independent_verified_conflict():
    item=payload(match='High',code='1A')
    assert not plan([item],[excluded('A1','LOCATOR_MISMATCH')]).tickets
    item['exclusion_recovery_evidence']={'verified_locator_conflict':True}
    recovered=plan([item],[excluded('A1','LOCATOR_MISMATCH')])
    assert 'VERIFIED_LOCATOR_CONFLICT'in recovered.tickets[0].triggers
    # Even that controller assertion cannot waive a real extraction/source error.
    blocked=plan([item],[excluded('A1','LOCATOR_MISMATCH')],extraction_decisions=[
        dict(candidate_id='A1',decision='REJECT',error_codes=['LOCATOR_MISMATCH'])])
    assert not blocked.tickets


def test_formerly_unavailable_cross_domain_other_option_creates_a_targeted_reason():
    item=payload()
    item['roadmap_options'] += [{'roadmap_action_number':'9O','domain_other_action':True}]
    item['exclusion_recovery_evidence']={'prior_roadmap_options':[{'roadmap_action_number':'1A'}]}
    result=plan([item])
    assert result.tickets[0].triggers==('ROADMAP_OPTIONS_EXPANDED',)
    assert result.tickets[0].original_match['outcome']=='EXCLUDE'


def test_material_verified_context_change_is_a_reason_but_same_context_is_not():
    item=payload(); prior=deepcopy(item['source_clause_context'])
    item['exclusion_recovery_evidence']={'prior_source_context':prior}
    assert not plan([item]).tickets
    item['source_clause_context']['governing_provisions']=[dict(page_id='D1-P14',
        text='The guiding principles include sustenance of biodiversity and genetic diversity.')]
    assert plan([item]).tickets[0].triggers==('SOURCE_CONTEXT_EXPANDED',)


def test_context_version_and_instruction_changes_alone_do_not_reopen_exclusion():
    item=payload(); prior=deepcopy(item['source_clause_context'])
    first=recovery_fingerprint(item,source_id='D1')
    item['exclusion_recovery_evidence']={'prior_source_context':prior}
    item['source_clause_context'].update(context_version=2,
        interpretation_instructions='Check governing scope carefully.', source_precedence='operative first')
    assert not plan([item]).tickets
    assert recovery_fingerprint(item,source_id='D1')==first


def test_rewording_a_review_or_different_prior_snapshot_does_not_authorize_repeat_request():
    item=payload(match='High',code='1A'); first=plan([item]).tickets[0]
    item['initial_match_decision']['explanation']='A rephrased justification of exactly the same position.'
    item['exclusion_recovery_evidence']={'prior_roadmap_options':[]}
    validation=excluded();validation['explanation']='A rephrased exclusion.'
    result=plan([item],[validation],attempted_fingerprints=[first.fingerprint])
    assert not result.tickets
    assert result.diagnostics[0]['status']=='ALREADY_ATTEMPTED'
    # Genuinely new source/context/criteria has a different reproducibility key.
    item['roadmap_options'][0]['required_object'].append('Updated source-controlled criteria')
    assert recovery_fingerprint(item,source_id='D1')!=first.fingerprint


@pytest.mark.parametrize('change',[
    lambda p:p.update(source_id='D2'),
    lambda p:p.update(source_unit_ids=['D2-P46']),
    lambda p:p['source_clause_context'].update(source_pdf_sha256='other-pdf'),
    lambda p:p['source_clause_context'].update(governing_page_id='D2-P14'),
])
def test_cross_document_context_or_candidate_is_not_recovered(change):
    item=payload(match='High',code='1A');change(item)
    result=plan([item])
    assert not result.tickets and result.diagnostics[0]['reason']=='SOURCE_OWNERSHIP_CONFLICT'


def test_unverified_source_and_unresolved_transport_do_not_trigger_analytical_retries():
    item=payload(match='High',code='1A')
    result=plan_recovery([item],[excluded()],source_id='D1',verified_source_ids=[])
    assert result.diagnostics[0]['reason']=='SOURCE_NOT_VERIFIED'
    item['exclusion_recovery_evidence']={'transport_failed':True}
    assert plan([item]).diagnostics[0]['reason']=='TRANSPORT_OR_UNRESOLVED_REVIEW'
    item.pop('exclusion_recovery_evidence')
    assert not plan([item],[excluded('A1','HUMAN_REVIEW_REQUIRED')]).tickets


def test_recovery_budget_prioritizes_contradictions_and_preserves_deferred_diagnostics():
    a=payload('A1');b=payload('A2',match='High',code='1A')
    result=plan([a,b],[excluded('A1','WRONG_INSTRUMENT'),excluded('A2')],max_candidates=1)
    assert result.eligible_count==2
    assert [t.candidate_id for t in result.tickets]==['A2']
    assert result.deferred_candidate_ids==('A1',)
    assert any(d['status']=='LIMIT_DEFERRED'for d in result.diagnostics)
    disabled=plan([b],max_candidates=0)
    assert not disabled.tickets and disabled.deferred_candidate_ids==('A2',)


def test_included_records_are_never_reopened_and_duplicate_ownership_is_rejected():
    included=dict(candidate_id='A1',validated_outcome='Medium',decision='APPROVE')
    assert plan([payload()],[included]).diagnostics[0]['reason']=='NOT_EXCLUDED'
    with pytest.raises(ValueError,match='unique candidate IDs'):
        plan([payload(),payload()])
    with pytest.raises(ValueError,match='unique candidate IDs'):
        plan([payload()],[excluded(),excluded()])


@pytest.mark.parametrize('limit',[-1,True,1.5])
def test_invalid_limits_are_not_silently_coerced(limit):
    with pytest.raises(ValueError,match='nonnegative integer'):
        plan([payload()],max_candidates=limit)
