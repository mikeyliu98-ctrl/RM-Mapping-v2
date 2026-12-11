from copy import deepcopy
from types import SimpleNamespace

import pytest

from policy_mapping_v2.core.document_processing.readers import DocumentUnit
from policy_mapping_v2.core.schemas import (
    Domain, MappingValidationDecision, OmissionAuditOutput, PolicyActionCandidate, PolicyTargetCandidate,
)
from policy_mapping_v2.closure.omission_additions import filter_additions
from policy_mapping_v2.closure.omission_repairs import include_local_repairs, plan_source_repairs
from policy_mapping_v2.evidence.legislative_context import PROPOSED_BILL
from policy_mapping_v2.evidence.plan_commitments import REPAIR_VERSION, VERSION, recover_commitments, source_contexts
from policy_mapping_v2.matching.exclusion_recovery import plan_recovery
from policy_mapping_v2.matching.measure_reconciliation import collapse_capacity_duplicates
from policy_mapping_v2.matching.recall_balance import plan_water_scope_gate, scope_failure
from policy_mapping_v2.rules.profiles import CLAUSE_COVERAGE_PROFILE, LATEST_PROFILE, load_profile


PAGE = 'D001-P00013'
CHUNK = 'D001-C0003'
SOURCE_HASH = 'a' * 64
ORIGINS = {'actions': {CHUNK: {PAGE}}, 'targets': {CHUNK: {PAGE}}}
LAND = (
    'This transformation is dependent on a national land use policy, which, therefore, needs to be completed. '
    'The policy will facilitate the process of land administration, the computerisation of land registries, '
    'the establishment of national spatial data infrastructure in order to track land use patterns, and '
    'the introduction of an enhanced legal framework for faster resolution of land disputes.'
)
ZONES = ('The planning and implementation of 4-5 Disease Free Zones and livestock processing facilities '
         'to enable Kenyan meat to meet international marketing standards.')
SCHOOL = ('Build at least one boarding primary school in each constituency in the pastoral districts '
          'to ensure uninterrupted learning;')
EQUITY = ('Another initiative aims to expand access across different social and political dimensions, including: '
          'increasing school enrolment; and attaining gender parity and fairness in the delivery of justice.')
MARKET = "Building of at least 10 'Tier 1' retail markets (starting with a pilot project in Athi River)."
WHOLESALE = ('Producer Business Groups (PBGs), which will in turn feed large wholesale hubs principally in rural areas. '
             'These hubs will be "Tier 1" retail markets that will provide the primary producer with better value.')
MARKET_LIST = ('\n\nFlagship Projects for Wholesale and Retail\n\nThe flagship projects for 2012 are:\n\nsquare6 ')
HUBS = 'Creation of at least 10 wholesale hubs and 1,000-1,500 Producer Business Groups.'
DAMS = ('Construct 22 medium-sized multi-purpose dams with a total capacity of 2 billion m3 '
        'to supply water for domestic, livestock and irrigation use in the arid and semi-arid areas;')


class Log:
    def __init__(self):
        self.events = []

    def log_event(self, **event):
        self.events.append(event)


def runtime(text, *, legal_status='', metadata=None):
    unit = DocumentUnit(PAGE, 'PDF p. 13', text, 13, metadata=metadata or {})
    record = SimpleNamespace(source_id='D001', legal_status=legal_status, complete_official_title='A plan',
        exact_uploaded_filename='plan.pdf', year='2008', publisher='Government', authoritative_pdf_sha256=SOURCE_HASH)
    return SimpleNamespace(record=record, unit_lookup={PAGE: unit}, snapshot=SimpleNamespace(units=[unit]))


def action(words, quote, *, number=1, domain=Domain.SOIL_WATER):
    return PolicyActionCandidate(candidate_id=f'D001-A{number:05}', source_id='D001', origin_chunk_id=CHUNK,
        policy_action=words, atomic_measure=words, evidence_quote=quote, source_unit_ids=[PAGE],
        page_or_section='PDF p. 13', domain=domain, instrument_type='Public investment')


def target(label, quote, value, units, *, number=1, by_when='2012'):
    return PolicyTargetCandidate(candidate_id=f'D001-T{number:05}', source_id='D001', origin_chunk_id=CHUNK,
        target_description=label, target=f'{value} {units}', target_numeric_value=value, units=units,
        evidence_quote=quote, source_unit_ids=[PAGE], page_or_section='PDF p. 13', atomic_measure=label,
        domain=Domain.SOIL_WATER, by_when=by_when, target_context='Absolute increase target value')


def test_split_preserves_force_and_keeps_independent_existing_processing():
    combined = action('Complete land policy, computerise land registries, establish spatial data and resolve land disputes.', LAND)
    zones = action('Plan and implement disease free zones and livestock processing facilities.', ZONES, number=2)
    facility = action('Plan and implement livestock processing facilities.', ZONES, number=4)
    actions = [combined, zones, facility]
    source, log = runtime(f'{LAND}\n\n{ZONES}'), Log()
    ids = recover_commitments(source, actions, [], ORIGINS, log)
    assert len(actions) == 6
    assert actions[0].candidate_id == combined.candidate_id and 'national land use policy' in actions[0].policy_action
    assert actions[1].policy_action == 'Plan and implement livestock disease-free zones.'
    assert actions[2] is facility
    assert all(a.policy_action.startswith('Facilitate') for a in actions[3:])
    assert all(a.evidence_quote in source.unit_lookup[PAGE].text for a in actions)
    assert len(set(a.candidate_id for a in actions)) == 6 and facility.candidate_id not in ids
    assert log.events[0]['payload']['repairs'][0]['before']['policy_action'] == combined.policy_action
    contexts = source_contexts(source, actions)
    assert contexts[actions[3].candidate_id]['comparison_action_numbers'] == ['0H']
    assert contexts[actions[4].candidate_id]['comparison_action_numbers'] == ['0H']
    assert contexts[actions[5].candidate_id]['comparison_action_numbers'] == ['9A']
    assert not recover_commitments(source, actions, [], ORIGINS, log)


def test_per_unit_and_inline_equity_recovery():
    source = runtime('The flagship education and training projects for 2012 are to:\n\n'
                     f'square6 Establish a teacher recruitment programme.\n\nsquare6 {SCHOOL}\n\n{EQUITY}')
    actions = [action('Build boarding primary schools in pastoral districts.', SCHOOL, domain=Domain.HEALTHY_DIETS)]
    targets = []
    assert len(recover_commitments(source, actions, targets, ORIGINS, Log())) == 2
    assert actions[-1].policy_action == 'Attain gender parity and fairness in the delivery of justice'
    assert len(targets) == 1
    target = targets[0]
    assert target.target == 'At least 1 boarding primary school per constituency in pastoral districts'
    assert target.domain == Domain.INCLUSIVE_POLICIES
    assert target.by_when == '2012' and target.evidence_quote == SCHOOL
    assert not recover_commitments(source, actions, targets, ORIGINS, Log())
    assert source_contexts(source, actions)[actions[-1].candidate_id]['comparison_action_numbers'] == ['9A']


@pytest.mark.parametrize('text,origin,legal,metadata', [
    ('Historically, they counted at least one boarding primary school in each constituency.', ORIGINS, '', None),
    (SCHOOL, {**ORIGINS, 'targets': {CHUNK: set()}}, '', None),
    (SCHOOL, ORIGINS, PROPOSED_BILL, None),
    (SCHOOL, ORIGINS, '', {'tables': [{'table_id': 'table'}]}),
    (f'{SCHOOL}\n\n{SCHOOL}', ORIGINS, '', None),
])
def test_no_recovery_without_verified_plan_prose(text, origin, legal, metadata):
    actions = [action('Build boarding primary schools in pastoral districts.', SCHOOL)]
    targets = []
    assert not recover_commitments(runtime(text, legal_status=legal, metadata=metadata),
                                   actions, targets, origin, Log())
    assert len(actions) == 1 and targets == []


def test_list_date_does_not_cross_an_intervening_section():
    source = runtime('The flagship projects for 2012 are:\n\nsquare6 Support teachers.\n\n'
                     f'Separate projects\n\nsquare6 {SCHOOL}')
    targets = []
    recover_commitments(source, [action('Build boarding primary schools.', SCHOOL)], targets, ORIGINS, Log())
    assert len(targets) == 1 and targets[0].by_when is None


def test_conditional_commitment_is_left_for_normal_target_extraction():
    quote = 'Build at least one boarding primary school in each constituency, subject to appropriation.'
    actions = [action('Build boarding primary schools, subject to appropriation.', quote)]
    targets = []
    assert not recover_commitments(runtime(quote), actions, targets, ORIGINS, Log())
    assert targets == []


@pytest.mark.parametrize('beneficiaries,expected', [
    ('girls and children from nomadic or rural communities', ['9B']),
    ('children at urban schools', None),
    ('all children nationwide', None),
])
def test_inclusion_programme_binds_only_named_rural_school_access(beneficiaries, expected):
    item = f'increasing school enrolment for {beneficiaries}'
    source = runtime(EQUITY.replace('increasing school enrolment', item))
    row = action(f'Increase school enrolment for {beneficiaries}.', item + ';')
    ctx = source_contexts(source, [row]).get(row.candidate_id, {})
    assert ctx.get('comparison_action_numbers') == expected


@pytest.mark.parametrize('programme', [
    WHOLESALE.replace('Tier 1', 'Tier 2'),
    WHOLESALE.replace('with better value', 'with no better value'),
    WHOLESALE.replace('These hubs', 'The unrelated markets'),
    WHOLESALE.replace('feed large wholesale hubs principally in rural areas', 'sell to consumers'),
    WHOLESALE + '\n\nSection break and separate urban retail programme',
])
def test_scope_is_not_borrowed_from_unrelated_programmes(programme):
    assert not source_contexts(runtime(programme + MARKET_LIST + MARKET), [action('Build Tier 1 retail markets.', MARKET)])


def test_market_context_routes_action_and_target_through_scoped_recheck():
    source = runtime(WHOLESALE + MARKET_LIST + MARKET)
    candidate = action('Build Tier 1 retail markets.', MARKET)
    target = PolicyTargetCandidate(candidate_id='D001-T00001', source_id='D001', origin_chunk_id=CHUNK,
        target_description='Tier 1 retail markets', target='At least 10 Tier 1 retail markets',
        target_numeric_value=10, units='markets', evidence_quote=MARKET, source_unit_ids=[PAGE],
        page_or_section='PDF p. 13', atomic_measure='Build Tier 1 retail markets', domain=Domain.CROPS)
    contexts = source_contexts(source, [candidate, target])
    for row in (candidate, target):
        ctx = contexts[row.candidate_id]
        assert ctx['comparison_action_numbers'] == ['3L'] and ctx['indicator'] == WHOLESALE
        payload = {**row.model_dump(mode='json'), 'source_clause_context': ctx,
                   'roadmap_options': [{'roadmap_action_number': '3L'}]}
        validation = {'candidate_id': row.candidate_id, 'validated_outcome': 'EXCLUDE',
                      'error_codes': ['MISSING_QUALIFIER']}
        def plan(item):
            return plan_recovery([item], [validation], source_id='D001',
                verified_source_ids=[row.candidate_id], source_pdf_sha256=SOURCE_HASH, compare_pathways=True)
        tickets = plan(payload).tickets
        assert len(tickets) == 1 and tickets[0].comparison_action_numbers == ('3L',)
        foreign = deepcopy(payload)
        foreign['source_clause_context']['source_pdf_sha256'] = 'b' * 64
        assert not plan(foreign).tickets
        generic_trade = {'policy_action': 'Expand urban shopping centres for consumers.'}
        assert scope_failure('9O', {**generic_trade, 'source_clause_context': ctx})


def test_only_latest_profile_changes_affected_comparisons():
    from policy_mapping_v2.rules.profiles import RECALL_PROFILE
    previous = load_profile(CLAUSE_COVERAGE_PROFILE)
    current = load_profile(RECALL_PROFILE)
    assert current['plan_commitments_version'] == VERSION
    assert current['plan_commitment_repairs_version'] == REPAIR_VERSION
    assert 'plan_commitments_version' not in previous
    assert 'plan_commitments_version' not in load_profile(LATEST_PROFILE)
    changed = {row['roadmap_action_number'] for row in current['roadmap'] if VERSION in row['minimum_match_rule']}
    assert changed == {'0H', '1C', '3L', '9A', '9B'}
    assert [row['roadmap_action_number'] for row in current['roadmap']
            if REPAIR_VERSION in row['minimum_match_rule']] == ['6O']
    for row in current['roadmap']:
        older = next(option for option in previous['roadmap']
                     if option['roadmap_action_number'] == row['roadmap_action_number'])
        assert row['disqualifiers'] == older['disqualifiers']


def test_already_split_land_commitments_keep_ids_and_governing_verb():
    wording = ['Computerise land registries.', 'Establish national spatial data infrastructure to track land-use patterns.',
               'Introduce an enhanced legal framework for faster resolution of land disputes.']
    quote = LAND[LAND.index('The policy will'):]
    actions = [action(text, quote, number=i) for i, text in enumerate(wording, 1)]
    source = runtime(LAND)
    assert not recover_commitments(source, actions, [], ORIGINS, Log())
    ids = recover_commitments(source, actions, [], ORIGINS, Log(), followups=True)
    assert ids == {f'D001-A{i:05}' for i in (1, 2, 3)}
    assert all(item.policy_action.startswith('Facilitate ') and item.evidence_quote in LAND for item in actions)
    assert [ctx['comparison_action_numbers'] for ctx in source_contexts(source, actions).values()] == [
        ['0H'], ['0H'], ['9A']]
    assert not recover_commitments(source, actions, [], ORIGINS, Log(), followups=True)


def test_omission_source_ticket_can_repair_same_quote_with_verified_governing_verb():
    quote = 'the establishment of national spatial data infrastructure in order to track land use patterns'
    row = action('Establish national spatial data infrastructure to track land-use patterns.', quote)
    source = runtime(LAND)
    rejected = MappingValidationDecision(candidate_id=row.candidate_id, candidate_type='policy_action',
        decision='REJECT', validated_outcome='EXCLUDE', error_codes=['INCOMPLETE_EVIDENCE'],
        explanation='Source states an enabling role.')
    extraction = SimpleNamespace(runtime=source, actions=[row], targets=[], action_origin_pages=ORIGINS['actions'])
    mapping = SimpleNamespace(extraction=extraction, mapping_validations=[rejected])
    assert not plan_source_repairs(mapping).repairs
    plan = plan_source_repairs(mapping, plan_followups=True)
    assert plan.issues[row.candidate_id] == rejected.explanation
    chunk = SimpleNamespace(primary_unit_ids=[PAGE])
    output = OmissionAuditOutput(completion={'chunk_id': CHUNK, 'assigned_page_ids': [PAGE],
        'processed_page_ids': [PAGE], 'completion_status': 'COMPLETE'}, challenge_complete=True,
        audit_explanation='Same-page review of the existing, rejected wording.')
    outputs, repairs = include_local_repairs([(chunk, output)], plan, source, Log())
    assert not filter_additions(extraction, outputs, Log(), near_duplicates=True)[0][1].missed_actions
    filtered = filter_additions(extraction, outputs, Log(), near_duplicates=True, source_repairs=repairs)
    assert [draft.policy_action for draft in filtered[0][1].missed_actions] == [
        f'Facilitate {quote}.']


def test_delivery_recovery_uses_owned_targets_once_and_keeps_the_existing_hub_id():
    text = (WHOLESALE + MARKET_LIST + MARKET + f'\n\nsquare6 {HUBS}\n\n'
            f'The flagship water projects for 2012 are to:\n\nsquare6 {DAMS}')
    group = action('Establish Producer Business Groups to feed large wholesale hubs.', WHOLESALE.split(' These hubs')[0])
    actions = [group]
    targets = [target('Tier 1 retail markets', MARKET, 10, 'markets'),
               target('Wholesale hubs', HUBS, 10, 'hubs', number=2),
               target('Medium-sized dams', DAMS, 22, 'dams', number=3),
               target('Total capacity', DAMS, 2, 'billion m3', number=4)]
    source = runtime(text)
    repairs = recover_commitments(source, actions, targets, ORIGINS, Log(), followups=True)
    assert len(repairs) == len(actions) == 3 and len(targets) == 4
    assert actions[0].candidate_id == group.candidate_id and 'create the wholesale hubs' in actions[0].policy_action
    assert actions[1].policy_action.startswith('Build at least 10')
    assert actions[2].policy_action.startswith('Construct 22') and 'arid and semi-arid' in actions[2].policy_action
    assert not recover_commitments(source, actions, targets, ORIGINS, Log(), followups=True)
    contexts = source_contexts(source, [*actions, *targets], followups=True)
    assert contexts[actions[0].candidate_id]['comparison_action_numbers'] == ['3L']
    assert targets[1].candidate_id not in contexts


@pytest.mark.parametrize('source,quote,count,origins', [
    (MARKET_LIST + MARKET, MARKET, 10, ORIGINS),
    (WHOLESALE + MARKET_LIST + MARKET, MARKET, 11, ORIGINS),
    (WHOLESALE + MARKET_LIST + MARKET, MARKET, 10, {**ORIGINS, 'actions': {CHUNK: set()}}),
    (WHOLESALE + MARKET_LIST + 'Ten retail markets already exist.', 'Ten retail markets already exist.', 10, ORIGINS),
])
def test_recovery_requires_a_delivery_commitment_and_linked_primary_source(source, quote, count, origins):
    rows = [target('Tier 1 retail markets', quote, count, 'markets')]
    actions = []
    assert not recover_commitments(runtime(source), actions, rows, origins, Log(), followups=True)
    assert actions == []


def test_capacity_dedup_binds_number_to_source_and_preserves_distinct_deadlines_and_bounds():
    quote = 'Construct two multipurpose dams with storage capacity of 2.4 billion m3 along two named rivers.'
    other_quote = 'Provide storage capacity of 2.4 billion m3 for a second project in a different basin.'
    source = runtime(quote + '\n\n' + other_quote)
    exact = target('Storage capacity', quote, 2_400_000_000, 'm³')
    scaled = target('Dam storage capacity', quote, 2.4, 'billion m3', number=2)
    different_date = target('Storage capacity', quote, 2.4, 'billion m³', number=3, by_when='2020')
    other = target('Storage capacity', other_quote, 2.4, 'billion m³', number=4)
    bound = target('Maximum storage capacity', quote, 2.4, 'billion m³', number=5)
    log = Log()
    kept, rejections = collapse_capacity_duplicates(source, [scaled, exact, different_date, other, bound], log)
    assert kept == [exact, different_date, other, bound]
    assert rejections[0].candidate_id == scaled.candidate_id
    assert rejections[0].duplicate_of_candidate_id == exact.candidate_id
    assert log.events[0]['payload']['repeated']['units'] == 'billion m3'
    assert collapse_capacity_duplicates(source, [exact, scaled], Log(),
                                        protected_ids={scaled.candidate_id})[0] == [scaled]


@pytest.mark.parametrize('quote,include', [
    ('Commission public-private partnerships for improved efficiency in water and sanitation delivery.', False),
    ('Commission public-private partnerships for water and sanitation services, but not in rural districts.', False),
    ('Invest in irrigation. Commission public-private partnerships for improved efficiency in water and sanitation delivery.', False),
    ('Commission public-private partnerships for water and sanitation services in rural districts.', True),
    ('Use public-private partnerships for water and sanitation delivery for farmers.', True),
    ('Develop more irrigable areas in arid and semi-arid lands for crops and livestock.', True),
])
def test_water_service_scope_gate_requires_affirmative_scope_for_same_measure(quote, include):
    row = action(quote.split('. ')[-1], quote)
    review = MappingValidationDecision(candidate_id=row.candidate_id, candidate_type='policy_action',
        decision='APPROVE', validated_outcome='Medium', roadmap_action_number='6O',
        explanation='Matched for review.')
    logger = Log()
    pipeline = SimpleNamespace(_audit=lambda: logger)
    result = plan_water_scope_gate(pipeline, review, row.model_dump(mode='json'), source_id='D001')
    assert (result.roadmap_action_number == '6O') is include
    assert bool(logger.events) is not include
