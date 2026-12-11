"""Offline regressions for the recall-balance profile (fixes 1-7 of the 2026-11-24 review)."""
import json
from types import SimpleNamespace

import pymupdf
import pytest

from policy_mapping_v2.core.schemas import (
    ExtractedPolicyActionDraft,
    MappingValidationDecision,
    PolicyActionCandidate,
)
from policy_mapping_v2.evidence import legislative_context as lc
from policy_mapping_v2.evidence.legislative_gaps import gaps_by_page, quote_matches_cue
from policy_mapping_v2.evidence.legislative_repairs import split_bound_actions
from policy_mapping_v2.matching import recall_balance
from policy_mapping_v2.matching.automatic_review import VERSION as REVIEW_VERSION, PositionVote, resolve_conflicts
from policy_mapping_v2.matching.exclusion_recovery import instrument_ticket, plan_recovery
from policy_mapping_v2.matching.mapping_recovery import ExclusionReview
from policy_mapping_v2.rules.profiles import (
    AUTOMATIC_REVIEW_PROFILES,
    CLAUSE_COVERAGE_PROFILE,
    LATEST_PROFILE,
    RECALL_PROFILE,
    load_profile,
)
from policy_mapping_v2.workflow.storage import file_digest


# ---------------------------------------------------------------- helpers

class Log:
    def __init__(self):
        self.events = []

    def log_event(self, **values):
        self.events.append(values)

    log_candidate_transition = log_event


@pytest.fixture(scope='module')
def catalogue():
    return load_profile('contextual_v2_8')['roadmap']


def pipeline(reply, catalogue, *, recall=True):
    log = Log()
    profile = {'automatic_review_version': REVIEW_VERSION}
    if recall:
        profile['recall_balance_version'] = recall_balance.VERSION
    obj = SimpleNamespace(_workflow_context={'roadmap_snapshot': catalogue}, api_key='offline',
                          agent_factory=SimpleNamespace(profile=profile),
                          models=SimpleNamespace(agent_5_model='test-model', agent_5_reasoning='high'))
    obj._audit = lambda: log
    obj._new_agent = lambda *a, **kw: SimpleNamespace(structured_call=reply)
    return obj, log


def item(catalogue, *, wording='Conserve animal genetic resources in collaboration with county governments.',
         match='EXCLUDE', code=None, options=('1A', '1J')):
    rows = [row for row in catalogue if row['roadmap_action_number'] in options]
    return dict(candidate_id='A1', candidate_type='policy_action', source_id='D1', source_unit_ids=['P1'],
                policy_action=wording, evidence_quote='undertake conservation of animal genetic resources;',
                initial_match_decision=dict(candidate_id='A1', outcome=match, roadmap_action_number=code,
                                            explanation='Original Agent 3 judgment.'),
                roadmap_options=rows, roadmap_shortlist_control={})


def excluded(*codes):
    return MappingValidationDecision(candidate_id='A1', candidate_type='policy_action', decision='REJECT',
        validated_outcome='EXCLUDE', error_codes=list(codes), failed_gates=['G11'],
        explanation='No qualifying outcome is stated for this function.')


def review(body, selected=None):
    """A complete ExclusionReview that includes ``selected`` or confirms the exclusion."""
    if selected:
        decision = MappingValidationDecision(candidate_id=body['candidate_id'], candidate_type=body['candidate_type'],
            decision='APPROVE', validated_outcome='Medium', roadmap_action_number=selected,
            explanation='The governing mandate states the conservation outcome.')
    else:
        decision = excluded('WRONG_OUTCOME')
    return ExclusionReview(decision=decision, criteria_assessments=[dict(
        roadmap_action_number=row['roadmap_action_number'], passes=row['roadmap_action_number'] == selected,
        explanation='Complete source-bound criterion checked.',
        component_assessment=dict(roadmap_action_number=selected, intervention_match=True, object_match=True,
            outcome_match=True, actor_or_beneficiary_match=True, scale_match=True, mechanism_match=True,
            mandatory_qualifiers_match=True, disqualifier_triggered=False, stronger_candidate_exists=False,
            failure_codes=[], assessment='Every required component is supported by the supplied source.')
        if row['roadmap_action_number'] == selected else None) for row in body['roadmap_options']],
        corrected_instrument_type=None, instrument_basis_quote='')


# ---------------------------------------------------------------- profile

def test_latest_profile_adds_recall_balance_and_keeps_clause_coverage_unchanged():
    from policy_mapping_v2.rules.profiles import GENERAL_PROFILE
    assert LATEST_PROFILE == GENERAL_PROFILE
    from policy_mapping_v2.rules.profiles import CACHE_PROFILE
    assert AUTOMATIC_REVIEW_PROFILES == {CLAUSE_COVERAGE_PROFILE, RECALL_PROFILE, GENERAL_PROFILE, CACHE_PROFILE}
    latest, previous = load_profile(RECALL_PROFILE), load_profile(CLAUSE_COVERAGE_PROFILE)
    assert latest['recall_balance_version'] == recall_balance.VERSION
    assert 'recall_balance_version' not in previous
    assert 'matching/recall_balance.py' in latest['files'] and 'matching/recall_balance.py' not in previous['files']
    assert latest['automatic_review_version'] == previous['automatic_review_version']
    rows = {row['roadmap_action_number']: row for row in latest['roadmap']}
    assert recall_balance.VERSION in rows['9O']['minimum_match_rule']
    assert recall_balance.VERSION not in {row['roadmap_action_number']: row for row in previous['roadmap']}['9O'][
        'minimum_match_rule']
    assert 'Governing mandate' in latest['instructions']['mapping_validation']
    assert 'Governing mandate' not in previous['instructions']['mapping_validation']
    assert latest['sha256'] != previous['sha256']


# ---------------------------------------------------------------- fix 1

def test_agreed_exclusion_gets_one_independent_challenge_and_can_be_confirmed(catalogue):
    calls = []

    def reply(**values):
        calls.append(values)
        body = json.loads(values['input_items'][0]['content'][1]['text'])['candidates'][0]
        return review(body)

    p, log = pipeline(reply, catalogue)
    candidate = item(catalogue)
    result, = resolve_conflicts(p, source_id='D1', mapping_payload=[candidate],
                                mapping_validations=[excluded('WRONG_OUTCOME')], unit_lookup={})
    assert result.validated_outcome.value == 'EXCLUDE' and len(calls) == 1
    sent = json.loads(calls[0]['input_items'][0]['content'][1]['text'])['candidates'][0]
    assert 'initial_match_decision' not in sent, 'Earlier judgments are withheld from the challenge'
    assert candidate['roadmap_shortlist_control']['inclusion_challenge'] == 'EXCLUSION_CONFIRMED'
    assert log.events[-1]['event_type'] == 'INCLUSION_CHALLENGE_CONFIRMED'


@pytest.mark.parametrize('vote,expected', [('MATCH', '1A'), ('REVIEW', None)])
def test_proposed_inclusion_needs_the_blind_third_ballot(catalogue, vote, expected):
    calls = []

    def reply(**values):
        calls.append(values)
        if values['output_model'] is PositionVote:
            return PositionVote(selected_position=vote, explanation='Independent source-grounded ballot.')
        body = json.loads(values['input_items'][0]['content'][1]['text'])['candidates'][0]
        return review(body, '1A')

    p, log = pipeline(reply, catalogue)
    candidate = item(catalogue)
    result, = resolve_conflicts(p, source_id='D1', mapping_payload=[candidate],
                                mapping_validations=[excluded('WRONG_OUTCOME')], unit_lookup={})
    assert len(calls) == 2
    assert result.roadmap_action_number == expected
    assert log.events[-1]['payload']['winner'] == vote
    assert [b['selected_position'] for b in log.events[-1]['payload']['ballots']][:2] == ['REVIEW', 'MATCH']


def test_invalid_challenge_keeps_the_agreed_exclusion(catalogue):
    def reply(**values):
        body = json.loads(values['input_items'][0]['content'][1]['text'])['candidates'][0]
        answer = review(body, '1A')
        answer.criteria_assessments = []  # Incomplete criteria cannot include a measure.
        return answer

    p, log = pipeline(reply, catalogue)
    first = excluded('WRONG_OUTCOME')
    assert resolve_conflicts(p, source_id='D1', mapping_payload=[item(catalogue)],
                             mapping_validations=[first], unit_lookup={}) == [first]
    assert log.events[-1]['event_type'] == 'INCLUSION_CHALLENGE_FAILED'


@pytest.mark.parametrize('codes,wording', [
    (('NOT_POLICY_ACTION',), 'Conserve animal genetic resources.'),
    (('COMPOSITE_ACTION',), 'Conserve animal genetic resources.'),
    (('WRONG_OUTCOME', 'NON_VERBATIM_QUOTE'), 'Conserve animal genetic resources.'),
    (('WRONG_OUTCOME',), 'Open bank accounts for the funds of the Centre.'),
])
def test_source_failures_composites_and_administration_are_not_challenged(catalogue, codes, wording):
    p, _ = pipeline(lambda **kw: pytest.fail('This exclusion must not be reopened'), catalogue)
    first = excluded(*codes)
    assert resolve_conflicts(p, source_id='D1', mapping_payload=[item(catalogue, wording=wording)],
                             mapping_validations=[first], unit_lookup={}) == [first]


def test_earlier_profiles_never_run_the_challenge(catalogue):
    p, _ = pipeline(lambda **kw: pytest.fail('Only the recall-balance profile challenges exclusions'),
                    catalogue, recall=False)
    first = excluded('WRONG_OUTCOME')
    assert resolve_conflicts(p, source_id='D1', mapping_payload=[item(catalogue)],
                             mapping_validations=[first], unit_lookup={}) == [first]


# ---------------------------------------------------------------- fix 2

def test_instrument_only_exclusion_keeps_agent3_linkage_without_a_model_call(catalogue):
    p, log = pipeline(lambda **kw: pytest.fail('No vote is needed to keep the linkage'), catalogue)
    candidate = item(catalogue, match='Medium', code='1A')
    result, = resolve_conflicts(p, source_id='D1', mapping_payload=[candidate],
                                mapping_validations=[excluded('WRONG_INSTRUMENT')], unit_lookup={})
    assert result.roadmap_action_number == '1A' and result.decision.value == 'REVISE'
    assert [code.value for code in result.error_codes] == ['WRONG_INSTRUMENT'] and result.failed_gates == ['G6']
    assert candidate['roadmap_shortlist_control']['instrument_objection'] is True
    assert log.events[-1]['event_type'] == 'INSTRUMENT_ONLY_EXCLUSION_REVERSED'


def _plan_item(cid, match='EXCLUDE', code=None):
    return dict(candidate_id=cid, candidate_type='policy_action', source_id='D1', source_unit_ids=['D1-P46'],
        policy_action='Operate the genotyping reference laboratory.', evidence_quote='operate a reference laboratory;',
        page_or_section='PDF p. 46', instrument_type='Public investment',
        initial_match_decision=dict(candidate_id=cid, outcome=match, roadmap_action_number=code, explanation='Earlier.'),
        roadmap_options=[{'roadmap_action_number': '1A'}])


def test_instrument_only_reviews_do_not_use_the_review_cap():
    items = [_plan_item('A1', 'High', '1A'), _plan_item('A2'), _plan_item('A3')]
    decisions = [excluded('WRONG_OUTCOME').model_copy(update={'candidate_id': cid}) for cid in ('A1',)] + [
        excluded('WRONG_INSTRUMENT').model_copy(update={'candidate_id': cid}) for cid in ('A2', 'A3')]

    def plan(**kwargs):
        return plan_recovery(items, decisions, source_id='D1', verified_source_ids={'A1', 'A2', 'A3'},
                             source_pdf_sha256='hash', max_candidates=1, **kwargs)

    capped, uncapped = plan(), plan(uncapped_instrument=True)
    assert len(capped.tickets) == 1 and len(capped.deferred_candidate_ids) == 2
    assert {t.candidate_id for t in uncapped.tickets} == {'A1', 'A2', 'A3'} and not uncapped.deferred_candidate_ids
    assert sum(not instrument_ticket(t) for t in uncapped.tickets) == 1


# ---------------------------------------------------------------- fixes 3 and 5

def _runtime(tmp_path, texts):
    path = tmp_path / 'bill.pdf'
    with pymupdf.open() as pdf:
        for text in texts:
            page = pdf.new_page(width=600, height=800)
            page.insert_textbox(pymupdf.Rect(30, 50, 570, 750), text, fontsize=10)
        pdf.save(path)
    units = [SimpleNamespace(unit_id=f'D001-P{i + 1:05d}', locator=f'PDF p. {i + 1}', page_number=i + 1, text=text,
                             metadata={}, unreadable=False, image_path=None) for i, text in enumerate(texts)]
    return SimpleNamespace(snapshot=SimpleNamespace(authoritative_pdf_path=path, units=units, total_pdf_pages=len(units)),
        record=SimpleNamespace(source_id='D001', authoritative_pdf_sha256=file_digest(path),
                               legal_status=lc.PROPOSED_BILL), unit_lookup={u.unit_id: u for u in units})


BILL = [
    'AN ACT of Parliament\n1. The guiding principles of this Act are to maintain livestock biodiversity.\n'
    '2. In this Act,\nCentre means the National Animal Genetic Centre established under section 40;',
    'PART VII - THE NATIONAL ANIMAL GENETIC CENTRE\n'
    '40. There is established the National Animal Genetic Centre, a body corporate with perpetual succession.\n'
    '41. The functions of the Centre shall be to -\n(a) conserve animal genetic resources;\n'
    '(b) establish and manage an animal genetic resources gene bank;\n(c) open bank accounts for the funds of the Centre;',
    '(d) serve as a reference laboratory for genotyping and testing semen.\n42. The board may acquire land.',
    'MEMORANDUM OF OBJECTS AND REASONS\n42. The Centre operates a laboratory.']


def _candidate(quote, page, identity):
    return SimpleNamespace(candidate_id=identity, evidence_quote=quote, source_id='D001', policy_action=quote,
                           source_unit_ids=[f'D001-P{page:05d}'], page_or_section=f'PDF p. {page}')


def test_substantive_function_gets_its_institutions_mandate_and_corporate_status_does_not(tmp_path):
    rt = _runtime(tmp_path, BILL)
    lab = _candidate('serve as a reference laboratory for genotyping and testing semen.', 3, 'A1')
    corporate = _candidate('a body corporate with perpetual succession.', 2, 'A2')
    lc.bind_clause_context(rt, [lab, corporate], Log())
    assert all('governing_mandate' not in context for context in lc.clause_contexts(rt, [lab, corporate]).values())
    lc.bind_clause_context(rt, [lab, corporate], Log(), governing_mandate=True)
    bound = lc.clause_contexts(rt, [lab, corporate])
    mandate = bound['A1']['governing_mandate']
    assert mandate['clause'] == '41(a)' and mandate['role'] == lc.MANDATE_ROLE
    assert 'conserve animal genetic resources' in mandate['text'] and 'gene bank' not in mandate['text']
    assert 'governing_mandate' not in bound.get('A2', {})


def test_every_uncovered_lettered_function_becomes_one_review_cue(tmp_path):
    rt = _runtime(tmp_path, BILL)
    covered = _candidate('conserve animal genetic resources;', 2, 'A1')
    owners = {unit.unit_id: 'C1' for unit in rt.snapshot.units}
    assert not gaps_by_page(rt, [covered], owners)
    cues = gaps_by_page(rt, [covered], owners, lettered=True)
    names = {name for page in cues.values() for name in page}
    assert names == {'lettered:41(b)', 'lettered:41(d)'}, 'Covered (a) and administrative (c) are not cues'
    cue = cues['D001-P00002']['lettered:41(b)']
    assert quote_matches_cue('lettered:41(b)', 'establish and manage an animal genetic resources gene bank;', cue)
    assert not quote_matches_cue('lettered:41(b)', 'conserve animal genetic resources;', cue)


# ---------------------------------------------------------------- fix 4

def _extraction(quote):
    lookup = {f'D001-P{n:05d}': SimpleNamespace(unit_id=f'D001-P{n:05d}', page_number=n, locator=f'PDF p. {n}',
              text=quote if n == 2 else 'Unrelated original text.', metadata={}, layout_sensitive=False,
              unreadable=False) for n in (1, 2)}
    action = PolicyActionCandidate(candidate_id='D001-A00001', source_id='D001', origin_chunk_id='C1',
        source_unit_ids=['D001-P00002'], page_or_section='PDF p. 2', domain='Livestock', instrument_type='Regulation',
        evidence_quote=quote, policy_action='Centre functions.', atomic_measure='Centre functions.')
    runtime = SimpleNamespace(unit_lookup=lookup, record=SimpleNamespace(source_id='D001',
        legal_status=lc.PROPOSED_BILL, authoritative_pdf_sha256='source-checksum'))
    return SimpleNamespace(runtime=runtime, actions=[action], action_origin_pages={'C1': {'D001-P00002'}},
                           next_action_sequence=2)


def test_function_bundle_is_split_into_source_bound_children_only_under_recall_balance():
    quote = ('41. The functions of the Centre shall be to -\n(a) conserve animal genetic resources;\n'
             '(b) establish and manage an animal genetic resources gene bank;')
    extraction = _extraction(quote)
    split_bound_actions(extraction, Log(), ['Unrelated text.', quote])
    assert [a.candidate_id for a in extraction.actions] == ['D001-A00001']
    split_bound_actions(extraction, Log(), ['Unrelated text.', quote], lettered=True)
    assert [a.page_or_section for a in extraction.actions] == ['PDF p. 2; §41(a)', 'PDF p. 2; §41(b)']
    assert extraction.actions[0].policy_action == ('The functions of the Centre shall be to conserve '
                                                   'animal genetic resources.')
    assert all(a.evidence_quote in quote for a in extraction.actions)


@pytest.mark.parametrize('quote', [
    'A person shall not breed livestock commercially unless that person -\n(a) is registered under this Act; and\n'
    '(b) holds a valid licence issued under this Act.',
    'The board shall consist of -\n(a) one person nominated by farmer organisations;\n'
    '(b) two persons appointed by the Cabinet Secretary.',
])
def test_conditions_and_membership_lists_stay_whole(quote):
    extraction = _extraction(quote)
    split_bound_actions(extraction, Log(), ['Unrelated text.', quote], lettered=True)
    assert [a.candidate_id for a in extraction.actions] == ['D001-A00001']


# ---------------------------------------------------------------- fix 7

def _draft(quote, wording='Require inspection of feed mills.', page='P3'):
    return ExtractedPolicyActionDraft(domain='Livestock', policy_action=wording, instrument_type='Regulation',
        evidence_quote=quote, page_or_section='PDF p. 3', source_unit_ids=[page], atomic_measure=wording)


def test_stage7_drops_a_restated_clause_but_keeps_a_lettered_child():
    existing = _draft('The Authority shall inspect licensed feed mills and premises annually; and')
    restated = _draft('The Authority shall inspect licensed feed mills and premises annually',
                      wording='Inspect feed mills every year.')
    assert recall_balance.near_duplicate(restated, [existing]) is existing
    parent = _draft('The functions of the Authority shall be to (a) inspect licensed feed mills annually; '
                    '(b) approve animal feed formulations; (c) register feed manufacturers.')
    child = _draft('(b) approve animal feed formulations;', wording='Approve animal feed formulations.')
    assert recall_balance.near_duplicate(child, [parent]) is None
    elsewhere = restated.model_copy(update={'source_unit_ids': ['P4']})
    assert recall_balance.near_duplicate(elsewhere, [existing]) is None


# ---------------------------------------------------------------- scoring tool

def test_benchmark_labels_match_shortened_adjudications_and_never_guess():
    from policy_mapping_v2.tools.benchmark_score import PREFIX, _labels, lookup, norm

    assert _labels('R-02 Full, S1-A20 Partial') == [('R-02', 'F'), ('S1-A20', 'P')]
    assert _labels('S1-A03 (Full)') == [('S1-A03', 'F')]
    assert _labels('none (context; excluded or unscored)') == []
    labels = {norm('Maintain a national database for livestock value chain actors, including') + PREFIX: [('S1-A29', 'F')],
              norm('Set standards for livestock development.'): []}
    assert lookup(labels, norm('Maintain a national database for livestock value chain actors, including breeders.')) == [
        ('S1-A29', 'F')]
    assert lookup(labels, norm('Set standards for livestock development')) == []
    assert lookup(labels, norm('An unseen description')) is None


# ---------------------------------------------------------------- version 2 (22:51 run review)

def _ticket(body, *, instrument='Regulation'):
    from policy_mapping_v2.matching.exclusion_recovery import RecoveryTicket
    candidate = {**body, 'instrument_type': instrument}
    return RecoveryTicket(candidate_id=body['candidate_id'], candidate_type=body['candidate_type'], source_id='D1',
        source_unit_ids=('P1',), triggers=('DECISIVE_INSTRUMENT_CORRECTION',), fingerprint='f',
        original_candidate=candidate, original_match={}, original_validation={}, original_payload=candidate,
        allow_instrument_repair=True, priority=0)


def test_a_labelled_instrument_gate_never_fails_a_review_under_recall_balance(catalogue):
    from policy_mapping_v2.matching.mapping_recovery import gate_ids, validate_review
    body = item(catalogue)
    reply = review(body, '1A')
    reply.decision = reply.decision.model_copy(update={'decision': 'REVISE', 'error_codes': ['WRONG_INSTRUMENT'],
                                                       'failed_gates': ['G6 (Instrument type)']})
    assert gate_ids(['G6 (Instrument type)', 'G11: no outcome', 'G9']) == {'G6', 'G11', 'G9'}
    catalog = {row['roadmap_action_number']: row for row in catalogue}
    with pytest.raises(ValueError, match='cannot waive'):
        validate_review(reply, _ticket(body), catalog, separate_instrument=True)
    assert validate_review(reply, _ticket(body), catalog, separate_instrument=True, lenient_instrument=True) is reply
    # An unsupported label correction is dropped instead of failing the review.
    from policy_mapping_v2.core.schemas import InstrumentType
    reply.corrected_instrument_type = InstrumentType.PUBLIC_INVESTMENT
    reply.instrument_basis_quote = 'not in the source'
    assert validate_review(reply, _ticket(body), catalog, separate_instrument=True, lenient_instrument=True) is reply


def test_accepted_linkage_carries_no_instrument_failure_and_a_confirmed_label_is_kept(catalogue):
    from policy_mapping_v2.matching.mapping_recovery import _accept
    body = item(catalogue)
    reply = review(body, '1A')
    reply.decision = reply.decision.model_copy(update={'decision': 'REVISE', 'error_codes': ['WRONG_INSTRUMENT'],
                                                       'failed_gates': ['G6: label unsupported']})
    replacements, corrections = {}, {}
    _accept(reply, _ticket(body), {'A1': body}, replacements, corrections, separate_instrument=True, lenient=True)
    assert replacements['A1'].error_codes == [] and replacements['A1'].failed_gates == []
    assert corrections[('D1', 'A1')]['instrument_type'] == 'Unverified'
    confirmed = review(body, '1A')
    from policy_mapping_v2.core.schemas import InstrumentType
    confirmed.corrected_instrument_type = InstrumentType.REGULATION
    corrections.clear()
    _accept(confirmed, _ticket(body), {'A1': body}, {}, corrections, separate_instrument=True, lenient=True)
    assert not corrections, 'A reviewer that confirms the original label leaves it unchanged'


def test_challenge_is_spent_only_on_near_misses(catalogue):
    p, _ = pipeline(lambda **kw: pytest.fail('Agent 3 matched no intervention or object; no challenge'), catalogue)
    candidate = item(catalogue)
    candidate['initial_match_decision']['evaluated_options'] = [
        {'roadmap_action_number': '1J', 'intervention_match': False, 'object_match': True}]
    first = excluded('WRONG_OUTCOME')
    assert resolve_conflicts(p, source_id='D1', mapping_payload=[candidate],
                             mapping_validations=[first], unit_lookup={}) == [first]
    candidate['initial_match_decision']['evaluated_options'][0]['intervention_match'] = True
    assert recall_balance.challenge_eligible(first, first, candidate)


def test_calibration_keeps_eradication_coordination_out_of_1c_and_board_seats_in_9o():
    text = recall_balance.CALIBRATION
    assert 'coordination' in text['1C'] and 'stay under 1J' in text['1C']
    assert 'seats' in text['9O'] and 'ex officio' in text['9O']
    assert 'hive' in text['1J'] and 'genetic evaluation' in text['1A']


def _fragments(body, specs):
    lookup = {'D001-P00001': SimpleNamespace(unit_id='D001-P00001', page_number=1, locator='PDF p. 1', text=body,
                                            metadata={}, layout_sensitive=False, unreadable=False)}
    actions = [PolicyActionCandidate(candidate_id=f'D001-A{i:05d}', source_id='D001', origin_chunk_id='C1',
                   source_unit_ids=['D001-P00001'], page_or_section=locator, domain='Livestock',
                   instrument_type='Regulation', evidence_quote=quote, policy_action=wording, atomic_measure=wording)
               for i, (quote, locator, wording) in enumerate(specs, start=1)]
    runtime = SimpleNamespace(unit_lookup=lookup, record=SimpleNamespace(source_id='D001',
        legal_status=lc.PROPOSED_BILL, authoritative_pdf_sha256='source-checksum'))
    return SimpleNamespace(runtime=runtime, actions=actions, action_origin_pages={'C1': {'D001-P00001'}},
                           next_action_sequence=len(specs) + 1)


def test_fragments_of_one_paragraph_and_one_boards_seats_are_joined():
    from policy_mapping_v2.evidence.legislative_repairs import merge_bound_fragments
    body = ('33. The functions of the Board shall be to -\n(a) advise the Cabinet Secretary on livestock marketing;\n'
            '(b) establish and implement standards and quality assurance, including industry standards for exports,\n'
            'prescribe and apply certifications in respect of livestock husbandry practices;\n'
            '(c) promote trade in livestock and livestock products from Kenya;\n'
            '9. (1) The board shall consist of -\n(b) the Principal Secretary responsible for matters of livestock;\n'
            '(f) three professionals with knowledge of animal sciences nominated by professional bodies;\n'
            '(g) one person, being a livestock producer, nominated by a farmers organisation;')
    extraction = _fragments(body, [
        ('establish and implement standards and quality assurance, including industry standards for exports,',
         'PDF p. 1; §33(b)', 'Establish and implement livestock standards and quality assurance.'),
        ('prescribe and apply certifications in respect of livestock husbandry practices;',
         'PDF p. 1; §33(b)', 'Prescribe and apply certifications for livestock husbandry.'),
        ('(c) promote trade in livestock and livestock products from Kenya;', 'PDF p. 1; §33(c)',
         'Promote trade in Kenyan livestock and livestock products.'),
        ('(b) the Principal Secretary responsible for matters of livestock;', 'PDF p. 1',
         'Provide a board seat for the Principal Secretary for livestock.'),
        ('(f) three professionals with knowledge of animal sciences nominated by professional bodies;', 'PDF p. 1',
         'Provide board representation for three animal-science professionals.'),
        ('(g) one person, being a livestock producer, nominated by a farmers organisation;', 'PDF p. 1',
         'Provide for one livestock producer to sit on the board.')])
    merge_bound_fragments(extraction, Log(), [body])
    quotes = [a.evidence_quote for a in extraction.actions]
    assert len(extraction.actions) == 4
    assert quotes[0].startswith('establish and implement') and quotes[0].endswith('husbandry practices;')
    assert extraction.actions[0].policy_action == ('Establish and implement livestock standards and quality '
                                                   'assurance; prescribe and apply certifications for livestock husbandry.')
    assert quotes[1].startswith('(c) promote trade'), 'A different lettered function stays separate'
    assert quotes[2].startswith('(b) the Principal Secretary'), 'An ex officio seat is not a stakeholder seat'
    assert quotes[3].startswith('(f) three professionals') and quotes[3].endswith('farmers organisation;')
    assert all(a.evidence_quote in body for a in extraction.actions)


# ---------------------------------------------------------------- version 3: every Roadmap domain

@pytest.fixture(scope='module')
def recall_roadmap():
    return load_profile(RECALL_PROFILE)['roadmap']


def test_crosswalk_names_only_real_actions_and_every_other_gets_the_sector_reading(recall_roadmap):
    rows = {row['roadmap_action_number']: row for row in recall_roadmap}
    assert set(recall_balance.CALIBRATION) <= set(rows)
    for codes in (recall_balance.recall_routes(text) for text in (
            'Reserve seats on the committee for fishers, forest communities and water users.',
            'Coordinate national and county water, fisheries and land use agencies.',
            'Maintain a database of fish, forest use and crop statistics with credit and insurance.')):
        assert set(codes) <= set(rows)
    for other in ('1J', '3N', '5N', '6O', '7J', '8R'):
        assert 'Sector-regulator reading' in rows[other]['minimum_match_rule'], other
    principles = dict(recall_balance.PRINCIPLES)
    assert '5F for forests' in principles['Participation and representation']
    assert '6M for land or water' in principles['Coordination across governments']


@pytest.mark.parametrize('text, domain, expected', [
    ('Reserve two seats on the County Forest Conservation Committee for community forest associations.',
     'Forests and Wetlands', {'5F', '9O'}),
    ('Establish a national and county coordination mechanism for water resources management.',
     'Soil and Water', {'6M', '9O'}),
    ('License fishing vessels and regulate fishing gear in the national fishery.',
     'Fisheries and Aquaculture', {'2C'}),
    ('Maintain a register of fish traders and a fish market information system.',
     'Fisheries and Aquaculture', {'2F', '0L'}),
    ('Provide capacity building on the production of leather products.', 'Inclusive Policies', {'1J'}),
    ('Provide for one livestock producer nominated by a farmers organisation to sit on the board.',
     'Livestock', {'9O'}),
    ('Provide credit guarantees to smallholder crop farmers.', 'Crops', {'9J', '3M'}),
    ('Ensure food safety of fish products sold to consumers.', 'Fisheries and Aquaculture', {'4K'}),
])
def test_each_mechanism_is_offered_its_sector_home_in_every_domain(recall_roadmap, text, domain, expected):
    from policy_mapping_v2.matching.matching_v28 import DomainCriteria
    offered = {row['roadmap_action_number'] for row in
               DomainCriteria(recall_roadmap).options(candidate_text=text, candidate_domain=domain)}
    assert expected <= offered, expected - offered


def test_routing_cues_follow_the_frozen_criteria_only(catalogue, recall_roadmap):
    from policy_mapping_v2.matching.matching_v28 import DomainCriteria
    assert recall_balance.calibrated(recall_roadmap) and not recall_balance.calibrated(catalogue)
    assert DomainCriteria(recall_roadmap).recall and not DomainCriteria(catalogue).recall


def test_seat_items_join_across_item_markers_in_any_sector():
    from policy_mapping_v2.evidence.legislative_repairs import merge_bound_fragments
    body = ('12. (1) The County Forest Conservation Committee shall consist of -\n'
            '(a) the county director of forests;\n'
            '(d) two persons representing community forest associations;\n'
            '(e) one woman nominated by women groups in the county; and\n'
            '(f) one person representing the youth;')
    extraction = _fragments(body, [
        ('the county director of forests;', 'PDF p. 1', 'Provide a committee seat for the county director of forests.'),
        ('two persons representing community forest associations;', 'PDF p. 1; §12(1)(d)',
         'Provide committee representation for community forest associations.'),
        ('one woman nominated by women groups in the county; and', 'PDF p. 1; §12(1)(e)',
         'Provide a committee seat for a woman nominated by women groups.'),
        ('one person representing the youth;', 'PDF p. 1; §12(1)(f)', 'Provide a committee seat representing the youth.')])
    merge_bound_fragments(extraction, Log(), [body])
    quotes = [a.evidence_quote for a in extraction.actions]
    assert len(quotes) == 2, quotes
    assert quotes[0] == 'the county director of forests;', 'An ex officio seat stays separate'
    assert quotes[1].startswith('two persons representing') and quotes[1].endswith('representing the youth;')
    assert quotes[1] in body


def test_operative_provision_supersedes_a_protected_memorandum_summary(monkeypatch):
    from policy_mapping_v2.closure import omission_additions
    from policy_mapping_v2.matching import measure_reconciliation as mr
    memo = SimpleNamespace(policy_action='Regulate livestock feeds (memorandum).', explanation='', role='memo')
    section = SimpleNamespace(policy_action='Regulate the manufacture and sale of livestock feeds.', explanation='',
                              role='operative')
    for row in (memo, section):
        row.model_dump = lambda mode=None, row=row: {'policy_action': row.policy_action}
    validations = [MappingValidationDecision(candidate_id=cid, candidate_type='policy_action', decision='APPROVE',
                       validated_outcome='Medium', roadmap_action_number='1J', explanation='Matched.')
                   for cid in ('A-memo', 'A-section')]
    group = SimpleNamespace(member_ids=['0', '1'], representative_id='1', explanation='Same feed regulation.',
                            model_dump=lambda mode=None: {'member_ids': ['0', '1']})

    def run(recall):
        mapping = SimpleNamespace(extraction=SimpleNamespace(runtime=SimpleNamespace(
                                      record=SimpleNamespace(source_id='D1'))),
                                  action_rows=[memo, section], target_rows=[], mapping_validations=list(validations))
        p, _ = pipeline(None, [], recall=recall)
        mr.reconcile_measures(p, mapping, preserve_ids={'A-memo'})
        return mapping

    monkeypatch.setattr(mr, 'review_groups', lambda *a, **kw: [group])
    monkeypatch.setattr(mr, 'validate_groups', lambda *a, **kw: None)
    monkeypatch.setattr(mr, '_source_priority', lambda runtime, row: (row.role == 'operative', True))
    monkeypatch.setattr(omission_additions, 'candidate_ids_by_row',
                        lambda mapping, name: ['A-memo', 'A-section'] if name == 'action_rows' else [])
    assert run(recall=True).action_rows == [section]
    assert run(recall=False).action_rows == [memo], 'Earlier profiles keep the protected row'


# ---------------------------------------------------------------- version 4

def test_v4_principles_fix_the_two_v3_regressions_and_add_faithful_wording(recall_roadmap):
    principles = dict(recall_balance.PRINCIPLES)
    assert 'is not such a mechanism' in principles['Coordination across governments']
    assert 'training institutes' in principles['Not a measure']
    assert 'administrative, regulatory or advisory body' in principles['Not a measure']
    profile = load_profile(RECALL_PROFILE)
    assert 'Faithful wording' in profile['instructions']['mapping_validation']
    assert 'force and role' in profile['instructions']['action_extraction']
    assert 'planned in consultation with counties is not' in {r['roadmap_action_number']: r for r in
                                                              recall_roadmap}['9O']['minimum_match_rule']


def test_programme_planned_with_counties_is_not_routed_as_a_coordination_mechanism():
    planning = ('In consultation with the County Executive Committee Members responsible for livestock, '
                'coordinate and plan tsetse and trypanosomiasis eradication programmes.')
    assert '9O' not in recall_balance.recall_routes(planning)
    assert {'6M', '9O'} <= set(recall_balance.recall_routes(
        'Establish a national and county coordination mechanism for water resources management.'))


def test_price_stabilisation_labelled_inclusive_is_offered_livestock_other(recall_roadmap):
    from policy_mapping_v2.matching.matching_v28 import DomainCriteria
    text = ('Establish mechanisms to stabilize prices of livestock and livestock products. '
            'establishing mechanisms for the stabil ization of the prices of l ivestock and l ivestock products;')
    offered = {row['roadmap_action_number'] for row in
               DomainCriteria(recall_roadmap).options(candidate_text=text, candidate_domain='Inclusive Policies')}
    assert '1J' in offered


def _wording_item(quote, words):
    return SimpleNamespace(evidence_quote=quote, policy_action=words)


@pytest.mark.parametrize('quote, words, stem_text, expected', [
    ('support the establishment and deployment of a livestock identification and traceability system;',
     'Establish and deploy a livestock identification and traceability system.', '', 'supporting role'),
    ('Any person may request for information from the Marketing Board and such request for information- '
     '(a) shall be addressed to the Chief Executive Officer; (b) may be subject to the payment of the prescribed fee;',
     'Permit any person to request information, addressed to the Chief Executive Officer and subject to the '
     'prescribed fee.', '', 'may be subject'),
    ('(b) ensure effective communication with stakeholders;', 'Require the Council to ensure effective communication '
     'with stakeholders.', '47. Without prejudice to section 46, the Council shall have the power to—\n(a) enter into '
     'association with other bodies;\n', 'power'),
    ('(d) genetic evaluation;', 'Permit regulations on genetic evaluation.',
     '91. (2) The Cabinet Secretary may make regulations prescribing-\n(a) pedigree;\n(b) breeding;\n(c) material;\n', None),
    ('(c) promote trade in livestock and livestock products from Kenya;',
     'Promote trade in Kenyan livestock and livestock products.', '', None),
])
def test_overstated_descriptions_are_flagged_and_faithful_ones_are_not(quote, words, stem_text, expected):
    from policy_mapping_v2.evidence import measure_wording as mw
    text = stem_text + quote
    reasons = mw.overstatement(_wording_item(quote, words), text, len(stem_text))
    if expected is None:
        assert reasons == []
    else:
        assert any(expected in reason for reason in reasons), reasons


def _regulation_extraction():
    body = ('91. (1) The Cabinet Secretary may make regulations for the better carrying out of this Part.\n'
            '(2) Without prejudice to subsection (1), the Cabinet Secretary may make regulations prescribing-\n'
            '(a) pedigree, performance testing and estimation of breeding value;\n'
            '(b) mechanisms for improved breeding;\n'
            '(c) the identification and multiplication of breeding material;\n'
            '(d) genetic evaluation;\n'
            '(e) the maintenance of herd-books and animal breeding registers;\n'
            '(k) marketing of animal genetic material.\n'
            '92. (1) A person shall not import any animal feedstuff other than approved animal feedstuff.')
    items = [('(a) pedigree, performance testing and estimation of breeding value;', 'a',
              'Permit regulations on pedigree, performance testing and breeding values.'),
             ('(b) mechanisms for improved breeding;', 'b', 'Permit regulations on improved breeding.'),
             ('(c) the identification and multiplication of breeding material;', 'c',
              'Permit regulations on breeding material.'),
             ('(d) genetic evaluation;', 'd', 'Permit regulations on genetic evaluation.'),
             ('(e) the maintenance of herd-books and animal breeding registers;', 'e',
              'Permit regulations on herd-books and breeding registers.'),
             ('(k) marketing of animal genetic material.', 'k', 'Permit regulations on marketing genetic material.')]
    extraction = _fragments(body, [(quote, f'PDF p. 1; §91(2)({letter})', words) for quote, letter, words in items])
    extraction.runtime.unit_lookup['D001-P00001'].metadata['legislative_page_role'] = 'operative'
    return body, extraction


def test_one_subject_regulation_items_are_joined_and_other_items_stay_separate():
    from policy_mapping_v2.evidence import measure_wording as mw
    body, extraction = _regulation_extraction()
    lists = mw.regulation_lists(extraction.actions, [body], extraction.runtime.unit_lookup)
    assert len(lists) == 1 and [item[2] for item in next(iter(lists.values()))] == ['a', 'b', 'c', 'd', 'e', 'k']
    ids = [a.candidate_id for a in extraction.actions]
    reply = SimpleNamespace(groups=[
        SimpleNamespace(member_ids=ids[:4], description='Permit regulations on breeding evaluation and improvement.',
                        reason='One breeding-evaluation measure.'),
        SimpleNamespace(member_ids=[ids[4], ids[5]], description='Permit regulations on registers and marketing.',
                        reason='Not adjacent in the source.')])
    mw._apply_groups(extraction, reply, lists, [body], Log())
    quotes = [a.evidence_quote for a in extraction.actions]
    assert len(quotes) == 3
    assert quotes[0].startswith('(a) pedigree') and quotes[0].endswith('(d) genetic evaluation;') and quotes[0] in body
    assert extraction.actions[0].page_or_section.endswith('§91(2)(a)–(d)')
    assert extraction.actions[0].policy_action == 'Permit regulations on breeding evaluation and improvement.'
    assert quotes[1].startswith('(e)') and quotes[2].startswith('(k)'), '(e) and (k) are not adjacent items'


def test_clause_citation_is_derived_only_when_the_next_section_confirms_it():
    from policy_mapping_v2.evidence import measure_wording as mw
    body, extraction = _regulation_extraction()
    for action in extraction.actions:
        action.page_or_section = 'PDF p. 1'
    assert mw.cite_clauses(extraction, [body], Log()) == 6
    assert extraction.actions[3].page_or_section == 'PDF p. 1; §91(2)(d)'
    _, missing = _regulation_extraction()
    gap = body.replace('92. (1) A person', '94. (1) A person')
    for action in missing.actions:
        action.page_or_section = 'PDF p. 1'
    assert mw.cite_clauses(missing, [gap], Log()) == 0, 'A lost section number is never guessed'


def test_a_late_seat_joins_its_boards_existing_seat_row():
    from policy_mapping_v2.evidence.legislative_repairs import extend_seat_draft
    body = ('31. (1) The Marketing Board shall consist of-\n'
            '(d) one County Executive Committee Member responsible for livestock nominated by the Council of Governors;\n'
            '(e) one person to represent livestock marketers and traders;\n'
            '(f) two persons representing livestock producers;')
    extraction = _fragments(body, [
        ('(e) one person to represent livestock marketers and traders;\n(f) two persons representing livestock producers;',
         'PDF p. 1; §31(1)(e)', 'Represent livestock marketers, traders and producers on the Marketing Board.')])
    draft = extraction.actions[0].model_copy(update={
        'candidate_id': 'DRAFT', 'page_or_section': 'PDF p. 1; §31(1)(d)',
        'evidence_quote': '(d) one County Executive Committee Member responsible for livestock nominated by the '
                          'Council of Governors;',
        'policy_action': 'Provide a Marketing Board seat for a county livestock member nominated by the Council of '
                         'Governors.'})
    joined, existing = extend_seat_draft(draft, extraction.actions, [body], extraction.runtime.unit_lookup)
    assert existing is extraction.actions[0]
    assert joined.evidence_quote.startswith('(d) one County') and joined.evidence_quote.endswith('livestock producers;')
    assert joined.evidence_quote in body


def test_fuller_row_supersedes_the_protected_row_it_contains(monkeypatch):
    from policy_mapping_v2.closure import omission_additions
    from policy_mapping_v2.matching import measure_reconciliation as mr
    short = SimpleNamespace(policy_action='Represent marketers on the Board.', explanation='',
                            evidence_quote='(e) one person to represent marketers;')
    full = SimpleNamespace(policy_action='Represent county members and marketers on the Board.', explanation='',
                           evidence_quote='(d) one county member;\n(e) one person to represent marketers;')
    for row in (short, full):
        row.model_dump = lambda mode=None, row=row: {'policy_action': row.policy_action}
    validations = [MappingValidationDecision(candidate_id=cid, candidate_type='policy_action', decision='APPROVE',
                       validated_outcome='Medium', roadmap_action_number='9O', explanation='Matched.')
                   for cid in ('A-short', 'A-full')]
    group = SimpleNamespace(member_ids=['0', '1'], representative_id='0', explanation='Same seat list.',
                            model_dump=lambda mode=None: {'member_ids': ['0', '1']})
    monkeypatch.setattr(mr, 'review_groups', lambda *a, **kw: [group])
    monkeypatch.setattr(mr, 'validate_groups', lambda *a, **kw: None)
    monkeypatch.setattr(mr, '_source_priority', lambda runtime, row: (True, True))
    monkeypatch.setattr(omission_additions, 'candidate_ids_by_row',
                        lambda mapping, name: ['A-short', 'A-full'] if name == 'action_rows' else [])
    mapping = SimpleNamespace(extraction=SimpleNamespace(runtime=SimpleNamespace(record=SimpleNamespace(source_id='D1'))),
                              action_rows=[short, full], target_rows=[], mapping_validations=list(validations))
    p, _ = pipeline(None, [], recall=True)
    mr.reconcile_measures(p, mapping, preserve_ids={'A-short'})
    assert mapping.action_rows == [full]


def test_memorandum_rows_are_paired_with_operative_rows_in_other_words():
    from policy_mapping_v2.matching.measure_reconciliation import similar_pairs
    rows = [SimpleNamespace(policy_action='License reproductive and genetics technology service centres.'),
            SimpleNamespace(policy_action='Require registration of a reproductive and genetics technology service '
                                          'centre with the Authority.'),
            SimpleNamespace(policy_action='Promote trade in livestock products.')]
    assert similar_pairs(rows) == []
    assert similar_pairs(rows, memo_indices={0}) == [(0, 1)]
    assert similar_pairs(rows, protected_indices={0, 1}, memo_indices={0}) == [(0, 1)]


def test_quote_without_its_paragraph_marker_is_restored_through_the_page_image():
    from policy_mapping_v2.evidence.legislative_repairs import _confirm_lettered_quote
    native = ('(q) the examination of livestock products;\n'
              '(r) the handling of complaints dh the quality of livestock products or inputs;\n'
              '(s) the fees payable under this Act;')
    quote = 'the handling of complaints on the quality of livestock products or inputs;'
    unit = SimpleNamespace(page_number=66)
    image = lambda page: native.replace(' dh ', ' on ')
    assert _confirm_lettered_quote(quote, native, unit, image) is None, 'Earlier profiles need the marker'
    found = _confirm_lettered_quote(quote, native, unit, image, unlabelled=True)
    assert found and found[0].startswith('the handling of complaints dh') and found[1] == quote


def test_wording_and_list_review_runs_end_to_end_and_resumes_from_its_cache(tmp_path, monkeypatch):
    from policy_mapping_v2.evidence import legislative_context
    from policy_mapping_v2.evidence import measure_wording as mw
    body, extraction = _regulation_extraction()
    extraction.actions[-1].policy_action = 'Market animal genetic material.'
    monkeypatch.setattr(legislative_context, '_source_pages', lambda runtime: ((), [body]))
    calls = []

    def reply(*, input_items, output_model, audit_context):
        request = json.loads(input_items[0]['content'][0]['text'].split('\n', mw.TASK.count('\n') + 1)[-1])
        calls.append(request)
        ids = [item['candidate_id'] for item in request['regulation_lists'][0]['items']]
        return output_model.model_validate({
            'wording': [{'candidate_id': entry['candidate_id'], 'changed': True, 'reason': 'Power, not duty.',
                         'description': 'Permit regulations on marketing animal genetic material.'}
                        for entry in request['flagged_wording']],
            'groups': [{'member_ids': ids[:4], 'reason': 'One breeding measure.',
                        'description': 'Permit regulations on breeding evaluation and improvement.'}]})

    log = Log()
    p = SimpleNamespace(_workflow_context={'stage_dir': str(tmp_path)}, api_key='offline', _audit=lambda: log,
                        models=SimpleNamespace(agent_5_model='m', agent_5_reasoning='high'),
                        _new_agent=lambda *a, **kw: SimpleNamespace(structured_call=reply))
    mw.revise_measures(p, extraction, log)
    assert [e['candidate_id'] for e in calls[0]['flagged_wording']] == [extraction.actions[-1].candidate_id]
    assert len(extraction.actions) == 3
    assert extraction.actions[0].policy_action == 'Permit regulations on breeding evaluation and improvement.'
    assert extraction.actions[-1].policy_action == 'Permit regulations on marketing animal genetic material.'
    assert all('§91(2)' in a.page_or_section for a in extraction.actions)
    # A resumed run reuses the saved answer and never calls the model again.
    _, again = _regulation_extraction()
    again.actions[-1].policy_action = 'Market animal genetic material.'
    p._new_agent = lambda *a, **kw: SimpleNamespace(structured_call=lambda **kw: pytest.fail('cached'))
    mw.revise_measures(p, again, Log())
    assert [a.policy_action for a in again.actions] == [a.policy_action for a in extraction.actions]
