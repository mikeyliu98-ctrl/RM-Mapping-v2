"""recall-balance-v5: Kenya Vision 2030 review (docs/validation/kenya-vision-2030-review-2026-11-26)."""
import pytest

from policy_mapping_v2.core.schemas import (
    CandidateType, ErrorCode, MappingValidationDecision, MatchOutcome, ReviewDecision,
)
from policy_mapping_v2.matching import recall_balance as rb
from policy_mapping_v2.workflow.response_normalization import normalize_policy_response
from policy_mapping_v2.core.schemas import ChunkTargetExtractionOutput


def item(text, quote=None):
    return {'policy_action': text, 'evidence_quote': quote or text, 'source_unit_ids': ['D001-P00010']}


# Rows the Kenya run exported that the benchmark excludes (run 2026-11-25_23-57-38).
@pytest.mark.parametrize('code,text', [
    ('9A', 'Continue to intensify the anti-corruption programme through better investigation and prosecution.'),
    ('9A', 'Inculcate a culture of compliance with laws and decent human behaviour.'),
    ('9A', 'Streamline the functional capacity of legal and judicial institutions to enhance inter-agency cooperation.'),
    ('9O', 'Strengthen informal trade through infrastructure investment, training and links to wider markets'),
    ('9O', 'Simplify business registration and trade licensing to create a more enabling business environment.'),
    ('9O', 'Rehabilitate or build one youth empowerment centre in each constituency.'),
    ('9O', 'Increase annual productivity of adequate housing, emphasizing equitable access beginning with low-income housing.'),
    ('9N', 'Build a non-partisan professional research centre to enrich Parliamentary law-making.'),
    ('9O', 'Continue institutional reforms in the energy sector, including a strong regulatory framework.'),
    ('9O', 'Establish a secondary mortgage finance corporation and a national housing fund.'),
    ('9O', 'Streamline informal finance, Savings and Credit Co-operative Organisations, and micro-finance institutions.'),
    ('9O', "Increase women's participation in economic, social and political decision-making."),
    ('9O', 'Scale up training for people with disabilities and special needs.'),
])
def test_scope_gate_excludes_general_governance(code, text):
    assert rb.scope_failure(code, item(text))


# Measures the benchmark includes, or Livestock Bill measures, that must stay.
@pytest.mark.parametrize('code,text', [
    ('9A', 'Attain gender parity and fairness in the delivery of justice.'),
    ('9A', 'Introduce an enhanced legal framework for faster resolution of land disputes'),
    ('9O', 'Target investment to arid and semi-arid (ASAL) districts and communities with high poverty'),
    ('9O', 'Establish Producer Business Groups that feed large wholesale hubs principally in rural areas'),
    ('9O', 'Provide representation of livestock farmers and breeders on the Board'),
    ('9N', 'Advise the Cabinet Secretary on livestock research priorities'),
    ('0L', 'Rehabilitate the hydro-meteorological data gathering network'),
    ('0L', 'Maintain a livestock data repository for research and policy formulation'),
    ('1J', 'Anything under a sector Other is not gated'),
    ('9D', 'Establish a consolidated social protection fund'),
    # 9O inclusive-finance and social-protection mechanisms (benchmark reference 1.2.1, user decision)
    ('9O', 'Establish a consolidated social protection fund.'),
    ('9O', 'Deploy devolved funds more efficiently and transparently to correct economic and social inequalities'),
    ('9O', 'Increase the volumes of specific devolved funds allocated to local communities'),
    ('9O', 'Increase the youth enterprise fund and ensure efficient and productive use of funds allocated to youth groups.'),
])
def test_scope_gate_keeps_agrifood_measures(code, text):
    assert rb.scope_failure(code, item(text)) is None


def test_heading_context_cannot_supply_the_link():
    measure = {**item('Rehabilitate or build one youth empowerment centre in each constituency.'),
               'source_clause_context': 'Flagship projects for Gender, Youth and Vulnerable groups; agriculture'}
    assert rb.scope_failure('9O', measure)


def decision(code, outcome='Medium'):
    return MappingValidationDecision(candidate_id='D001-A00003', candidate_type=CandidateType.ACTION,
        decision=ReviewDecision.REVISE, validated_outcome=outcome, roadmap_action_number=code,
        explanation='Matched.')


def test_scope_gate_turns_inclusion_into_logged_exclusion():
    events = []
    class Log:
        def log_event(self, **kwargs): events.append(kwargs)
    pipeline = type('P', (), {'_audit': lambda self: Log(), '_workflow_context': {'workflow_stage': 'mapping'}})()
    out = rb.scope_gate(pipeline, decision('9A'), item('Undertake judicial and legal reform.'), source_id='D001')
    assert out.validated_outcome == MatchOutcome.EXCLUDE and out.roadmap_action_number is None
    assert ErrorCode.MISSING_QUALIFIER in out.error_codes and 'Previously 9A' in out.explanation
    assert events[0]['event_type'] == 'SCOPE_GATE_EXCLUDED'
    kept = rb.scope_gate(pipeline, decision('3L'), item('Undertake judicial and legal reform.'), source_id='D001')
    assert kept.roadmap_action_number == '3L'


@pytest.mark.parametrize('text,expected', [
    ('Build at least 10 Tier 1 retail markets that provide the primary producer with better value', {'3L', '3N'}),
    ('Establish Producer Business Groups to supply wholesale hubs', {'3L'}),
    ('Improve the value gained in the supply chain through branding Kenyan farm products', {'3L'}),
    ('Develop an Agriculture Land Use Master Plan', {'6O', '0H', '6M'}),
    ('Complete a national land use policy', {'6O'}),
    ('Increase value addition by additional processing of local agriculture products', {'3N'}),
])
def test_routes_offer_market_and_land_homes(text, expected):
    assert expected <= set(rb.recall_routes(text))


def test_teacher_is_not_a_crop_term():
    assert 'Crops' not in rb.sectors('Employ 28,000 more teachers and build a team')


def test_profile_carries_v5_rules():
    from policy_mapping_v2.rules.profiles import RECALL_PROFILE, load_profile
    profile = load_profile(RECALL_PROFILE)
    rows = {row['roadmap_action_number']: row for row in profile['roadmap']}
    assert profile['recall_balance_version'] == 'recall-balance-v5'
    assert 'land-use master plans' in rows['6O']['minimum_match_rule']
    assert 'agricultural products generally' in rows['3N']['minimum_match_rule']
    assert 'outside the Roadmap' in rows['9A']['minimum_match_rule']
    assert 'Prose lists' in profile['instructions']['action_extraction']
    # Run 2026-11-26_09-25-31: "candidate or rejection" wording raised Kenya discovery WRONG_OBJECT
    # rejections from 10 to 43 (land registries, pastoral schools). Discovery must stay recall-first.
    assert 'Discovery stays recall-first' in profile['instructions']['action_extraction']
    assert 'candidate or rejection' not in profile['instructions']['action_extraction']
    assert '4-5 Disease Free Zones' in profile['instructions']['target_extraction']
    assert 'Agrifood nexus' in profile['instructions']['mapping_validation']


def targets(*rows):
    return {'completion': {'chunk_id': 'c', 'assigned_page_ids': ['P1'], 'processed_page_ids': ['P1'],
                           'failed_or_unresolved_page_ids': [], 'completion_status': 'COMPLETE'},
            'targets': list(rows), 'rejected_candidates': []}


def target(text, quote, context, baseline=None):
    return {'proposed_target_description': 'Construct dams', 'target': text, 'evidence_span': quote,
            'proposed_target_context': context, 'baseline_value': baseline, 'target_numeric_value': 1}


def test_target_context_endpoint_repair_only_without_baseline_or_added_amount():
    raw = targets(
        target('22 dams', 'Construct 22 medium-sized multi-purpose dams by 2012', 'Absolute increase from the baseline'),
        target('Utilise 1,000,000 hectares', 'utilisation of a million hectares of currently uncultivated land',
               'Absolute increase from the baseline'),
        target('Employ 28,000 more teachers', 'employ 28,000 more teachers', 'Absolute increase from the baseline'),
        target('Increase to 300,000 hectares', 'from 140,000 to 300,000 hectares',
               'Absolute increase from the baseline', baseline=140000))
    values, changes = normalize_policy_response(raw, ChunkTargetExtractionOutput, target_context=True)
    got = [row['proposed_target_context'] for row in values['targets']]
    assert got == ['Absolute increase target value', 'Absolute increase from the baseline',
                   'Absolute increase from the baseline', 'Absolute increase from the baseline']
    assert [c['reason_code'] for c in changes if 'CONTEXT' in c['reason_code']] == ['TARGET_CONTEXT_ENDPOINT_NORMALIZED']
    unchanged, _ = normalize_policy_response(targets(target('22 dams', 'Construct 22 dams',
        'Absolute increase from the baseline')), ChunkTargetExtractionOutput)
    assert unchanged['targets'][0]['proposed_target_context'] == 'Absolute increase from the baseline'


# Regression from run 2026-11-26_09-25-31: Livestock Bill appointment safeguards and an information
# duty were excluded because their quotes name only "the Board"; the governing clause names the
# livestock institution (S1-A23b, B05-E, B14-E, B20-E, B52).
SAFEGUARD = ('In appointing members of the Board, the appointing authority shall ensure gender and regional '
             'balance and have due regard to equal opportunities for persons with disabilities.')


def legislative(governing, quote=SAFEGUARD, kind='legislative_clause'):
    return {'policy_action': 'Apply gender, regional and disability safeguards to Board appointments',
            'evidence_quote': quote, 'source_unit_ids': ['D001-P00025'],
            'source_clause_context': {'kind': kind, 'governing_text': governing, 'clause': '18(2)',
                                      'institution_heading': {'text': 'Board of the Organisation'}}}


@pytest.mark.parametrize('code', ['9O', '0L'])
def test_verified_governing_clause_supplies_the_sector(code):
    measure = legislative('18. (1) There is established a Board of the Kenya Livestock Research Organisation.')
    assert rb.scope_failure(code, measure) is None


def test_unverified_or_prose_context_cannot_supply_the_sector():
    assert rb.scope_failure('9O', legislative('Livestock Research Organisation', kind='prose_section'))
    assert rb.scope_failure('9O', legislative('There is established a National Housing Board.'))


def test_ocr_spaced_institution_heading_supplies_the_sector():
    measure = legislative('')
    measure['source_clause_context']['institution_heading'] = {'text': 'PA RT V I - T H E K ENY A T SET SE COUN CI L'}
    assert rb.scope_failure('9O', measure) is None


def test_sector_named_law_supplies_the_sector_but_a_plan_title_does_not():
    info = {'policy_action': 'Allow any person to request information from the Board',
            'evidence_quote': 'Any person may request information from the Board.'}
    assert rb.scope_failure('0L', {**info, 'policy_document': 'The Livestock Bill, 2024'}) is None
    assert rb.scope_failure('0L', {**info, 'policy_document': 'VISION 2030'})
    housing = {'policy_action': 'Increase annual productivity of adequate housing', 'policy_document': 'Kenya Vision 2030'}
    assert rb.scope_failure('9O', housing)
