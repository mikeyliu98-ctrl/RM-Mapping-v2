from types import SimpleNamespace

import pytest

from policy_mapping_v2.core.document_processing.readers import DocumentUnit
from policy_mapping_v2.core.schemas import MappingValidationDecision, PolicyTargetCandidate
from policy_mapping_v2.evidence.target_ranges import (
    complete_target_ranges,
    protect_range_endpoints,
    range_review_payload,
    verified_range_pairs,
)


PAGE = 'D001-P00018'
CHUNK = 'D001-C0003'
QUOTE = 'Create 1,000–1,500 Producer Business Groups as a flagship project by 2012.'
ORIGINS = {CHUNK: {PAGE}}


def runtime(text, *, metadata=None):
    return SimpleNamespace(
        unit_lookup={PAGE: DocumentUnit(PAGE, 'PDF p. 18', text, 18, metadata=metadata or {})},
        snapshot=SimpleNamespace(authoritative_pdf_path=None),
        record=SimpleNamespace(source_id='D001', authoritative_pdf_sha256='a' * 64),
    )


def target(number=1, value=1000, bound=None, *, text=None, quote=QUOTE,
           units='Producer Business Groups', by_when='2012', coverage='Maragua pilot'):
    return PolicyTargetCandidate(
        candidate_id=f'D001-T{number:05}', source_id='D001', origin_chunk_id=CHUNK,
        domain='Crops', target_description='Create Producer Business Groups' + (f' ({bound} bound)' if bound else ''),
        target=text or f'Create {value:,} {units}' + (f' (range {bound} bound)' if bound else ''),
        target_numeric_value=value, units=units, by_when=by_when, beneficiary_or_coverage=coverage,
        baseline_value=None, target_context='Absolute increase target value',
        source_unit_ids=[PAGE], evidence_quote=quote, page_or_section='PDF p. 18',
        atomic_measure='Create Producer Business Groups',
    )


class Log:
    def __init__(self):
        self.events = []

    def log_event(self, **event):
        self.events.append(event)


@pytest.mark.parametrize('value,expected', [(1000, 1500), (1500, 1000)])
def test_complete_a_source_owned_range_even_if_only_one_bound_was_extracted(value, expected):
    r, logger = runtime(QUOTE), Log()
    rows = [target(value=value)]
    assert complete_target_ranges(r, rows, ORIGINS, logger) == {'D001-T00001', 'D001-T00002'}
    assert [r.target_numeric_value for r in rows] == [value, expected]
    assert {r.target.rsplit(' (range ', 1)[-1] for r in rows} == {'lower bound)', 'upper bound)'}
    assert all(r.units == 'Producer Business Groups' and r.by_when == '2012'
               and r.evidence_quote == QUOTE and r.beneficiary_or_coverage == 'Maragua pilot' for r in rows)
    assert not complete_target_ranges(r, rows, ORIGINS, logger)
    assert len(verified_range_pairs(r, rows, ORIGINS)) == 1


@pytest.mark.parametrize('source,units,first,second', [
    ('Raise coverage to between 12.5% and 17.7% of eligible farms.', '%', 12.5, 17.7),
    ('Build 4 to 5 Disease Free Zones during the programme period.', 'Disease Free Zones', 4, 5),
    ('Bring 1–2 million hectares into the programme by 2030.', 'million hectares', 1, 2),
    ('Bring 1–2 million hectares into the programme by 2030.', 'hectares', 1_000_000, 2_000_000),
])
def test_native_range_forms_and_scale_are_preserved(source, units, first, second):
    rows = [target(quote=source, value=first, units=units)]
    complete_target_ranges(runtime(source), rows, ORIGINS, Log())
    assert [r.target_numeric_value for r in rows] == [first, second]
    assert {r.units for r in rows} == {units}


@pytest.mark.parametrize('source,units,value', [
    ('Increase the area from 140,000 to 300,000 hectares.', 'hectares', 300_000),
    ('At least 10 Producer Business Groups will be formed.', 'Producer Business Groups', 10),
    ('Provide at least 4–5 Disease Free Zones if the budget allows.', 'Disease Free Zones', 4),
    ('During 2008–2012, the programme will form Producer Business Groups.', 'Producer Business Groups', 2012),
    ('Create 1,000–1,500 Producer Business Groups in the pilot programme.', 'schools', 1000),
    ('Recruit 4–5 trainees from every district to supply teachers in rural schools.', 'schools', 4),
    ('Build 4–5 facilities in one district and 4–6 facilities in another district.', 'facilities', 4),
])
def test_do_not_make_a_pair_from_implicitly_related_or_ambiguous_numbers(source, units, value):
    rows = [target(quote=source, value=value, units=units)]
    assert not complete_target_ranges(runtime(source), rows, ORIGINS, Log())
    assert len(rows) == 1


def test_ownership_and_unique_source_occurrence_are_required():
    row = target()
    for text, origin in [(QUOTE, {CHUNK: set()}), (QUOTE + '\n\n' + QUOTE, ORIGINS), ('Another source.', ORIGINS)]:
        rows = [row]
        assert not complete_target_ranges(runtime(text), rows, origin, Log())


def test_bound_label_alone_does_not_prove_the_displayed_number():
    lower = target(bound='lower', text='Create 1,500 Producer Business Groups (range lower bound)')
    upper = target(2, value=1500, bound='upper')
    rows = [lower, upper]
    source = runtime(QUOTE)
    assert not verified_range_pairs(source, rows, ORIGINS)
    assert complete_target_ranges(source, rows, ORIGINS, Log()) == {lower.candidate_id}
    assert '1,000' in rows[0].target
    assert verified_range_pairs(source, rows, ORIGINS)


def test_verified_target_cell_can_supply_both_endpoints(monkeypatch):
    from policy_mapping_v2.extraction import table_context

    quote = 'Producer Business Groups | 1,000–1,500'
    r = runtime(quote, metadata={'tables': [{'id': 'geometry'}]})
    def contexts(_, rows):
        return {row.candidate_id: {'target': '1,000–1,500', 'indicator': 'Number of Producer Business Groups',
            'source_pdf_sha256': 'a' * 64, 'pdf_page_number': 18, 'commitment_id': 'verified-row'} for row in rows}
    monkeypatch.setattr(table_context, 'table_commitment_contexts', contexts)
    rows = [target(quote=quote)]
    complete_target_ranges(r, rows, ORIGINS, Log())
    assert [row.target_numeric_value for row in rows] == [1000, 1500]
    assert verified_range_pairs(r, rows, ORIGINS)[0][0][1].receipt()['source_kind'] == 'target_cell'
    wrong_unit = [target(quote=quote, units='schools')]
    assert not complete_target_ranges(r, wrong_unit, ORIGINS, Log())


def test_omission_preparation_reuses_existing_counterpart_and_leaves_it_unchanged():
    prior = target(value=1000, bound='lower')
    recovered = [target(8, value=1500)]
    changed = complete_target_ranges(runtime(QUOTE), recovered, ORIGINS, Log(), prior_targets=[prior])
    assert changed == {'D001-T00008'} and len(recovered) == 1
    assert recovered[0].target.endswith('(range upper bound)')
    assert prior.target.endswith('(range lower bound)')


def decisions(lower, upper):
    reject = MappingValidationDecision(candidate_id=lower.candidate_id, candidate_type='policy_target',
        decision='REJECT', validated_outcome='EXCLUDE', failed_gates=['G18'],
        error_codes=['INCOMPLETE_EVIDENCE', 'DUPLICATE_SAME_SOURCE'],
        explanation=f'Consolidate this range endpoint with {upper.candidate_id}.')
    accept = MappingValidationDecision(candidate_id=upper.candidate_id, candidate_type='policy_target',
        decision='APPROVE', validated_outcome='Medium', roadmap_action_number='3L', explanation='Verified 3L linkage.')
    return [reject, accept]


def payload(lower, upper):
    return [{'candidate_id': row.candidate_id, 'initial_match_decision': {
        'roadmap_action_number': '3L', 'second_roadmap_action_number': None,
        'outcome': 'Low' if row is lower else 'Medium'}} for row in (lower, upper)]


def test_validation_preserves_the_distinct_lower_bound_with_its_own_mapping():
    lower, upper = target(bound='lower'), target(2, value=1500, bound='upper')
    pair = verified_range_pairs(runtime(QUOTE), [lower, upper], ORIGINS)
    requests = range_review_payload(pair, payload(lower, upper))
    assert requests[0]['source_target_range'] == {'source_range': '1,000–1,500', 'lower': '1000',
        'upper': '1500', 'endpoint': 'lower', 'source_kind': 'page_text', 'companion_candidate_id': upper.candidate_id}
    initial, logger = decisions(lower, upper), Log()
    repaired = protect_range_endpoints(pair, requests, initial, logger)
    assert (repaired[0].decision, repaired[0].validated_outcome, repaired[0].roadmap_action_number) == ('REVISE', 'Low', '3L')
    assert repaired[1] is initial[1]
    assert logger.events[0]['event_type'] == 'TARGET_RANGE_ENDPOINT_RETAINED'


@pytest.mark.parametrize('objection', ['wrong_code', 'failed_gate', 'different_scope', 'other_duplicate', 'no_approval'])
def test_range_sharing_does_not_waive_scope_source_or_a_genuine_duplicate(objection):
    lower, upper = target(bound='lower'), target(2, value=1500, bound='upper')
    if objection == 'different_scope':
        upper = upper.model_copy(update={'by_when': '2030'})
    pair = verified_range_pairs(runtime(QUOTE), [lower, upper], ORIGINS)
    initial, requests = decisions(lower, upper), payload(lower, upper)
    if objection == 'wrong_code':
        requests[0]['initial_match_decision']['roadmap_action_number'] = '6O'
    elif objection == 'failed_gate':
        initial[0] = initial[0].model_copy(update={'failed_gates': ['G13', 'G18']})
    elif objection == 'other_duplicate':
        initial[0] = initial[0].model_copy(update={'explanation': 'The same endpoint also appears on page 22.'})
    elif objection == 'no_approval':
        initial[1] = initial[0].model_copy(update={'candidate_id': upper.candidate_id})
    assert protect_range_endpoints(pair, requests, initial, Log()) == initial
