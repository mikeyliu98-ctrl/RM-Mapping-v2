"""Regression for the saved Livestock-board 9O retrieval failure; no API calls."""
from copy import deepcopy
import json

import pytest
from pydantic import ValidationError

from policy_mapping_v2.core.schemas import ActionMatchDecision, TargetMatchDecision, RoadmapOptionAssessment
from policy_mapping_v2.rules.profiles import LATEST_PROFILE, PROPOSAL_PROFILE, load_profile
from policy_mapping_v2.matching.matching_v28 import (
    CROSS_DOMAIN_ROUTING_VERSION,
    DomainCriteria,
    MECHANISM_REVIEW,
    SpecificTest,
    ActionReview,
    as_review,
    check_review,
    cross_domain_options,
    mechanism_options,
    single_review_model,
    uses_cross_domain_routing,
)
from policy_mapping_v2.matching.matching_checkpoints import canonical_review


def criteria():
    return DomainCriteria(load_profile('contextual_v2_8')['roadmap'])


def component(supported=True):
    return dict(intervention_match=supported,object_match=supported,outcome_match=supported,
                actor_or_beneficiary_match=True,scale_match=True,mechanism_match=True,
                mandatory_qualifiers_match=True,disqualifier_triggered=False,
                stronger_candidate_exists=False,failure_codes=[],
                assessment='Source-bound policy mechanism evaluated against this exact criterion.')


def response(options, selected='9O', *, target=False, specific=False):
    model=single_review_model('D001-A00291',options,target,revision=6)
    decision_type=TargetMatchDecision if target else ActionMatchDecision
    comp=RoadmapOptionAssessment(roadmap_action_number=selected or '1J',**component(bool(selected)))
    decision=decision_type(candidate_id='D001-A00291',outcome='Medium' if selected else 'EXCLUDE',
        roadmap_action_number=selected,evaluated_options=[comp],explanation='Exact source supports the stated stakeholder participation mechanism.')
    specifics={r['roadmap_action_number']:dict(survives=specific and r['roadmap_action_number']==selected,
        reason='This specific intervention is supported.' if specific and r['roadmap_action_number']==selected else 'The defining specific pathway is not established.')
        for r in options if not r.get('domain_other_action')}
    for v in specifics.values():
        if v['survives']:v['component_assessment']=component()
    others=None if specific else {r['roadmap_action_number']:dict(survives=r['roadmap_action_number']==selected,
        reason='Direct stakeholder participation.' if r['roadmap_action_number']==selected else 'This is not the source intervention/object.',
        component_assessment=component(r['roadmap_action_number']==selected))for r in options if r.get('domain_other_action')}
    raw=dict(decision=decision.model_dump(mode='json',exclude={'evaluated_options'}),specific_tests=specifics,other_tests=others)
    return model,raw


def test_saved_board_roster_can_reach_inclusion_instead_of_only_livestock_other():
    # The original A00291 request offered 1J but omitted 9O entirely.
    options=criteria().options(candidate_domain='Livestock',candidate_text=
        'Provide for representation of livestock marketers, traders, producers, '
        'livestock-based cooperatives and processors on the Marketing Board.')
    numbers={r['roadmap_action_number']for r in options}
    assert {'9O','1J'}<=numbers
    assert {f'9{letter}'for letter in 'ABCDEFGHIJKLMN'}<=numbers
    assert {f'1{letter}'for letter in 'ABCDEFGHI'}<=numbers
    assert options[-1]['roadmap_action_number']=='1J'
    model,raw=response(options)
    review=as_review(model.model_validate(raw));check_review(review,options)
    assert review.decision.roadmap_action_number=='9O'
    assert len(review.other_tests)>=2
    assert canonical_review(review.model_dump(mode='json'),options)==review


@pytest.mark.parametrize('text,number',[
    ('Maintain and disseminate a livestock provider database and statistics','0L'),
    ('Access, harvest and store water for livestock','6O'),
    ('Protect intellectual-property ownership and rights of livestock breeders','9O'),
    ('Manage wetlands and restore forest habitat','5N'),
    ('Prevent food waste using cold storage and post-harvest handling','7E'),
])
def test_other_routing_is_intervention_based_and_not_limited_to_one_bill(text,number):
    options=criteria().options(candidate_text=text,candidate_domain='Livestock')
    assert number in {r['roadmap_action_number']for r in options}
    assert sum(bool(r.get('domain_other_action'))for r in options)<=3
    assert len(options)<55


def test_generic_board_or_sector_mentions_do_not_open_inclusive_other():
    options=criteria().options(candidate_domain='Livestock',candidate_text='The board administers its office supplies in the sector.')
    assert '9O'not in {r['roadmap_action_number']for r in options}


@pytest.mark.parametrize('text,number', [
    ('Advise the national and county governments on policy matters relating to livestock research.', '9N'),
    ('Direct strategic research and policy and prioritize the livestock research agenda.', '9N'),
    ('Be recognized as creators of breeds and custodians of local animal genetic resources.', '9O'),
    ('Conserve the watershed and sustainably manage rangelands.', '6O'),
])
def test_mechanism_route_supplies_explicit_comparison_with_canonical_criteria(text, number):
    plan = criteria()
    assert number in mechanism_options(text)
    options = {row['roadmap_action_number']: row for row in plan.options(
        candidate_text=text, candidate_domain='Livestock')}
    assert options[number] == plan.catalog[number]


def test_generic_research_operations_do_not_trigger_policy_advice_route():
    assert not mechanism_options('Advise the minister on procurement for a livestock research institute.')
    assert not mechanism_options('Grant licences for business operations and acquire property.')


@pytest.mark.parametrize('text,initial_domain,expected', [
    ('Implement quarantine, disease prevention measures and disease-free zones.',
     'Soil and Water', {'1C'}),
    ('Ensure control of animal disease, including county livestock movement.',
     'Inclusive Policies', {'1C'}),
    ('Ensuring control of animal disease including county l i vestock m o v em en t.',
     'Livestock', {'1C'}),
    ('Develop and maintain county abattoirs and provide food safety services.',
     'Livestock', {'4K'}),
    ('By 2030 provide food-safety services in 90 percent of county abattoirs.',
     'Livestock', {'4K'}),
    ('Publish sex-disaggregated data on participation of aquaculture producers.',
     'Fisheries and Aquaculture', {'0F'}),
    ('Protect farmers’ ownership and consent rights for farmer-generated data.',
     'Inclusive Policies', {'0K'}),
    ('Support precision feeding to improve feed conversion in livestock and adopt novel proteins in animal feed.',
     'Food Loss and Waste', {'1B', '1D'}),
    ('Protect customary fishing access and extend social protection to fish workers.',
     'Inclusive Policies', {'2D', '2E'}),
    ('By 2030 increase crop nutrient-use efficiency per kilogram of fertilizer applied.',
     'Clean Energy', {'3D'}),
    ('Provide nutrition information with labelling for consumers at point of purchase.',
     'Crops', {'4C'}),
    ('Restore forest landscapes through agroforestry and protect customary tenure rights.',
     'Crops', {'5H', '5L'}),
    ('By 2030 convert 100 irrigation pumps to solar power and improve water-use efficiency.',
     'Clean Energy', {'6G', '6J'}),
    ('Reduce food loss in cold chain storage and compost food waste.',
     'Clean Energy', {'7A', '7I'}),
    ('Capture methane as biogas on 100 livestock farms by 2030.',
     'Livestock', {'8K'}),
    ('Cut fertilizer manufacturing emissions per tonne by 2030.',
     'Crops', {'8P'}),
    ('Guarantee reserved seats for farmer representatives on the irrigation board.',
     'Soil and Water', {'9O'}),
])
def test_explicit_cross_domain_comparisons_use_full_canonical_criteria(text, initial_domain, expected):
    plan = criteria()
    assert expected <= set(cross_domain_options(text))
    supplied = {r['roadmap_action_number']: r for r in plan.options(
        candidate_text=text, candidate_domain=initial_domain)}
    assert all(supplied[number] == plan.catalog[number] for number in expected)
    assert sum(bool(r.get('domain_other_action')) for r in supplied.values()) <= 3


@pytest.mark.parametrize('text,absent', [
    ('Enforce standards for tsetse and trypanosomiasis eradication.', '1C'),
    ('Regulate livestock movement to new markets.', '1C'),
    ('Provide staff for the quarantine administration.', '1C'),
    ('Build and rehabilitate county abattoirs.', '4K'),
    ('Labelling and approval for altering labels on animal-feed containers.', '4C'),
    ('Increase approved animal-feed production and licensing by 20 percent.', '1B'),
    ('Increase fishing output by 8 percent.', '2E'),
    ('Distribute fertilizer to farms at 60 percent coverage.', '3D'),
    ('Establish 50 additional irrigation sites.', '6G'),
    ('Build 20 cold stores by 2030.', '7A'),
    ('Increase fertilizer production capacity by 2028.', '8P'),
    ('Establish the livestock research board and open accounts.', '9O'),
])
def test_themes_or_counts_alone_do_not_trigger_cross_domain_comparisons(text, absent):
    assert absent not in cross_domain_options(text)


def test_version_3_does_not_apply_version_4_comparisons():
    assert not uses_cross_domain_routing({'matching_routing_version': 3})
    assert uses_cross_domain_routing({'matching_routing_version': CROSS_DOMAIN_ROUTING_VERSION})
    rows = load_profile(LATEST_PROFILE)['roadmap']
    # A valid old profile continues to expose the same version 3 criteria.
    plan = DomainCriteria(rows, cross_domain_routing=False)
    assert plan.mechanism_routing and not plan.cross_domain_routing
    old = plan.options(candidate_text='Direct strategic research and policy and prioritize the livestock research agenda.',
                       candidate_domain='Livestock')
    assert any(r['roadmap_action_number'] == '9N' for r in old)


def test_frozen_legacy_profiles_keep_old_routing_and_latest_agent_five_has_new_guidance():
    from policy_mapping_v2.matching.recall_balance import CALIBRATION
    from policy_mapping_v2.rules.profiles import CLAUSE_COVERAGE_PROFILE
    old, latest = load_profile(PROPOSAL_PROFILE), load_profile(LATEST_PROFILE)
    assert old['roadmap'] == load_profile(CLAUSE_COVERAGE_PROFILE)['roadmap']
    # The latest profile changes only the reviewed recall and plan comparisons.
    changed = {a['roadmap_action_number'] for a, b in zip(old['roadmap'], latest['roadmap']) if a != b}
    assert changed == set(CALIBRATION) | {'3L', '9B'}
    assert MECHANISM_REVIEW not in old['instructions']['mapping_validation']
    for prompt in ('action_matching', 'target_matching', 'mapping_validation'):
        assert MECHANISM_REVIEW in latest['instructions'][prompt]
    text = 'Direct strategic research and policy and prioritize the livestock research agenda.'
    old_options = DomainCriteria(old['roadmap'], mechanism_routing=False).options(
        candidate_text=text, candidate_domain='Livestock')
    new_options = DomainCriteria(latest['roadmap']).options(candidate_text=text, candidate_domain='Livestock')
    assert '9N' not in {row['roadmap_action_number'] for row in old_options}
    assert '9N' in {row['roadmap_action_number'] for row in new_options}


def test_multi_other_is_bound_to_all_required_fields_and_specifics_come_first():
    options=criteria().options(candidate_domain='Livestock',candidate_text='Representation and rights of livestock farmers')
    model,raw=response(options)
    missing=deepcopy(raw);missing['other_tests'].pop('1J')
    with pytest.raises(ValidationError):model.model_validate(missing)
    raw['other_tests']['9O']['component_assessment']['outcome_match']=False
    with pytest.raises(ValueError,match='component assessment'):as_review(model.model_validate(raw))
    model,raw=response(options,selected='9N',specific=True)
    review=as_review(model.model_validate(raw));check_review(review,options)
    assert not review.other_tests
    review.other_tests=[SpecificTest(roadmap_action_number='9O',survives=True,reason='Competing Other.')]
    with pytest.raises(ValueError,match='supersede'):check_review(review,options)


def test_exclusion_requires_explicit_failed_tests_for_every_supplied_other():
    options=criteria().options(candidate_domain='Livestock',candidate_text='Representation and rights of livestock farmers')
    model,raw=response(options,selected=None)
    review=as_review(model.model_validate(raw));check_review(review,options)
    assert review.decision.roadmap_action_number is None
    review.other_tests.pop()
    with pytest.raises(ValueError,match='every assigned'):check_review(review,options)


def test_target_schema_can_select_cross_domain_other_without_secondary_other():
    options=criteria().options(candidate_domain='Livestock',candidate_text='Livestock producer representation and equal participation')
    model,raw=response(options,target=True)
    review=as_review(model.model_validate(raw),target=True);check_review(review,options)
    assert review.decision.roadmap_action_number=='9O'
    assert review.decision.second_roadmap_action_number is None


@pytest.mark.parametrize('revision',[2,3,4,5])
def test_legacy_one_other_receipts_still_parse_without_inventing_new_assessments(revision):
    options=[{'roadmap_action_number':'1A'},{'roadmap_action_number':'1J','domain_other_action':True}]
    model=single_review_model('A1',options,revision=revision)
    detail=RoadmapOptionAssessment(roadmap_action_number='1J',**component()).model_dump(mode='json')
    d=ActionMatchDecision(candidate_id='A1',outcome='Medium',roadmap_action_number='1J',evaluated_options=[RoadmapOptionAssessment.model_validate(detail)],explanation='Explicit livestock programme.')
    other=dict(roadmap_action_number='1J',survives=True,reason='Residual livestock programme.')
    if revision>=3:other['component_assessment']=component()if revision>=5 else detail
    raw=dict(decision=d.model_dump(mode='json',exclude={'evaluated_options'}if revision>=5 else set()),
             specific_tests={'1A':dict(survives=False,reason='No genetic intervention.')},other_test=other)
    if revision==4:raw['decision']['evaluated_options']=[RoadmapOptionAssessment(roadmap_action_number='1A',**component(False)).model_dump(mode='json')]
    review=as_review(model.model_validate(raw));check_review(review,options)
    expanded=[*options,{'roadmap_action_number':'9O','domain_other_action':True}]
    with pytest.raises(ValueError,match='every assigned'):check_review(review,expanded)


def test_schema_exposes_all_other_assessments_and_has_unique_candidate_bound_name():
    options=criteria().options(candidate_domain='Livestock',candidate_text='Livestock database and producer representation')
    a=single_review_model('A1',options,revision=6);b=single_review_model('A2',options,revision=6)
    assert a.__name__!=b.__name__
    schema=a.model_json_schema(by_alias=True)
    text=json.dumps(schema)
    assert 'other_tests'in schema['properties'] and 'other_test'not in schema['properties']
    assert all(n in text for n in ['9O','0L','1J'])
