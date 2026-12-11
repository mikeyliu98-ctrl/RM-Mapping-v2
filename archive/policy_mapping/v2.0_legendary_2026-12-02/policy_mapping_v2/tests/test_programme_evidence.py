from types import SimpleNamespace
import textwrap

import pymupdf
import pytest

from policy_mapping_v2.core.document_processing.readers import DocumentUnit
from policy_mapping_v2.core.schemas import ErrorCode, MappingValidationDecision, PolicyActionCandidate
from policy_mapping_v2.evidence.plan_commitments import recover_commitments, source_contexts
from policy_mapping_v2.evidence.programme_evidence import VERSION, verify_programme_patch
from policy_mapping_v2.matching.exclusion_recovery import plan_recovery
from policy_mapping_v2.matching.source_corrections import SourceCorrection, resolve_corrections
from policy_mapping_v2.rules.profiles import LATEST_PROFILE, load_profile
from policy_mapping_v2.workflow.storage import file_digest


PAGE = 'D001-P00001'
CHUNK = 'D001-C0001'
ORIGINS = {'actions': {CHUNK: {PAGE}}, 'targets': {CHUNK: {PAGE}}}
MARKET = "Building of at least 10 'Tier 1' retail markets (starting with a pilot project in Athi River)."
MARKET_SCOPE = ('At producer level, the plan aims to establish "Producer Business Groups" (PBGs), which will '
                'in turn feed large wholesale hubs principally in rural areas. These hubs will be "Tier 1" '
                'retail markets that will provide the primary producer with better value.')
MARKET_HEAD = 'Flagship Projects for Wholesale and Retail'
MARKET_DATE = 'The flagship projects for 2012 are:'
UNRELATED = 'The neighbouring programme will also attract retailers to metropolitan areas.'
LAND = (
    'Land property rights are an important driver of economic transformation. This transformation is dependent '
    'on a national land use policy, which, therefore, needs to be completed as a matter of urgency. The policy '
    'will facilitate the process of land administration, the computerisation of land registries, the establishment '
    'of national spatial data infrastructure in order to track land use patterns, and the introduction of an '
    'enhanced legal framework for faster resolution of land disputes.'
)
INVENTORY = 'The Land Cover and Land Use Mapping Initiative: - comprehensively mapping land use patterns in Kenya.'
PROCESSING = (
    'The planning and implementation of 4-5 Disease Free Zones and livestock processing facilities to enable '
    'Kenyan meat, hides and skins to meet international marketing standards. There will be more domestic '
    'processing of these products for regional and international markets.'
)


def runtime(tmp_path, locked, native=None, *, metadata=None):
    path = tmp_path / 'source.pdf'
    pdf = pymupdf.open()
    page = pdf.new_page()
    text = locked if native is None else native
    page.insert_text((40, 50), '\n'.join(line for para in text.split('\n\n') for line in
                                        [*textwrap.wrap(para, width=95), '']), fontsize=8)
    pdf.save(path)
    pdf.close()
    unit = DocumentUnit(PAGE, 'PDF p. 1', locked, 1, layout_sensitive=True, metadata=metadata or {})
    record = SimpleNamespace(source_id='D001', legal_status='', authoritative_pdf_sha256=file_digest(path),
                             complete_official_title='Development plan', exact_uploaded_filename='source.pdf',
                             year='2007', publisher='Government')
    return SimpleNamespace(record=record, unit_lookup={PAGE: unit},
                           snapshot=SimpleNamespace(units=[unit], authoritative_pdf_path=path))


def action(wording, quote, *, domain='Data'):
    return PolicyActionCandidate(candidate_id='D001-A00001', source_id='D001', origin_chunk_id=CHUNK,
        source_unit_ids=[PAGE], page_or_section='PDF p. 1', domain=domain,
        instrument_type='Vision', atomic_measure=wording, policy_action=wording, evidence_quote=quote)


def proposals(row, quoted):
    patch = SourceCorrection(evidence_quote=quoted, source_unit_ids=[PAGE], source_clauses=['3.7'],
        supports_unchanged_description=True, explanation='Exact source evidence for the same action.')
    return patch, {('D001', row.candidate_id): {
        'candidate': row.model_dump(mode='json'), 'patch': patch.model_dump(mode='json')}}


def proof(r, row):
    return source_contexts(r, [row], structural=True, origins=ORIGINS)[row.candidate_id]


def test_bound_governing_sentence_verifies_registry_correction_on_a_layout_sensitive_page(tmp_path):
    r = runtime(tmp_path, LAND)
    row = action('Facilitate the computerisation of land registries.', 'the computerisation of land registries')
    context = proof(r, row)
    assert context['verified_prose_evidence']['linked'][0]['text'].startswith('The policy will facilitate')
    _, corrections = proposals(row, LAND)
    events = []
    logger = SimpleNamespace(log_event=lambda **event: events.append(event))
    pipeline = SimpleNamespace(_programme_evidence=True, _audit=lambda: logger,
                              agent_factory=SimpleNamespace(_source_correction_proposals=corrections))
    recorded = MappingValidationDecision(candidate_id=row.candidate_id, candidate_type='policy_action',
        decision='REVISE', validated_outcome='Low', roadmap_action_number='0H',
        explanation='Use the source-supported contextual quote.')
    completed = resolve_corrections(pipeline, r, [{'candidate_id': row.candidate_id, 'source_clause_context': context}],
                                   [recorded], SimpleNamespace(runtime=r, actions=[row], targets=[]))
    assert completed[0].roadmap_action_number == '0H'
    assert pipeline._source_field_overrides[('D001', row.candidate_id)]['fields'] == {
        'evidence_quote': LAND, 'page_or_section': row.page_or_section}
    assert 'Verified linked source' in completed[0].explanation
    assert events[0]['event_type'] == 'SOURCE_CORRECTION_VERIFIED'


def test_market_proof_places_noncontiguous_excerpts_in_separate_receipts(tmp_path):
    locked = f'{UNRELATED} {MARKET_SCOPE} Government will continue to support cooperatives.\n\n' + (
        f'{MARKET_HEAD}\n\n{MARKET_DATE}\n\nsquare6 {MARKET}')
    r = runtime(tmp_path, locked, locked.replace('square6 ', ''))
    row = action('Build at least 10 Tier 1 retail markets.', MARKET, domain='Crops')
    context = proof(r, row)
    bundle = context['verified_prose_evidence']
    assert bundle['linked'][0]['text'] == MARKET_SCOPE
    quote = '\n\n'.join((MARKET_SCOPE, MARKET_HEAD, MARKET_DATE, MARKET))
    patch, _ = proposals(row, quote)
    fields, excerpts = verify_programme_patch(row, patch, r, bundle)
    assert [excerpt['text'] for excerpt in excerpts] == [MARKET_SCOPE, MARKET_HEAD, MARKET_DATE, MARKET]
    assert fields == {'evidence_quote': MARKET, 'page_or_section': row.page_or_section}
    for unrelated in (f'{UNRELATED} {quote}', quote.replace('10', '20'), f'{MARKET}\n\n{MARKET_SCOPE}', MARKET):
        with pytest.raises(ValueError):
            verify_programme_patch(row, patch.model_copy(update={'evidence_quote': unrelated}), r, bundle)


def test_linked_evidence_requires_original_pdf_and_an_owned_prose_page(tmp_path):
    r = runtime(tmp_path, LAND, LAND.replace('computerisation', 'incorrect transcription'))
    row = action('Facilitate the computerisation of land registries.', 'the computerisation of land registries')
    assert 'verified_prose_evidence' not in proof(r, row)
    assert not source_contexts(r, [row], structural=True, origins={'actions': {CHUNK: set()}, 'targets': {}})


def test_split_processing_action_retains_products_purpose_and_a_separate_instrument(tmp_path):
    r = runtime(tmp_path, PROCESSING)
    combined = action('Plan and implement disease-free zones and livestock processing facilities.', PROCESSING,
                      domain='Livestock')
    actions = [combined]
    logger = SimpleNamespace(log_event=lambda **_: None)
    recover_commitments(r, actions, [], ORIGINS, logger, structural=True)
    assert len(actions) == 2
    zone, processing = actions
    assert zone.policy_action == 'Plan and implement livestock disease-free zones.'
    assert processing.instrument_type.value == 'Vision'
    assert 'Kenyan meat, hides and skins' in processing.policy_action
    assert 'more domestic processing' in processing.policy_action
    assert zone.numeric_target_present and not processing.numeric_target_present


def test_bound_land_inventory_fallback_reopens_one_criterion_without_accepting_it(tmp_path):
    r = runtime(tmp_path, INVENTORY)
    row = action('Comprehensively map land-use patterns in Kenya.',
                 INVENTORY.replace(': -', ': –'))
    context = proof(r, row)
    assert context['verified_fallback'] == {'specific': '0H', 'alternative': '0L'}
    catalogue = {item['roadmap_action_number']: item for item in load_profile(LATEST_PROFILE)['roadmap']}
    item = {**row.model_dump(mode='json'), 'candidate_type': 'policy_action',
            'source_clause_context': context, 'initial_match_decision': {'outcome': 'Medium', 'roadmap_action_number': '0H'},
            'roadmap_options': [catalogue['0H'], catalogue['0L']]}
    decision = MappingValidationDecision(candidate_id=row.candidate_id, candidate_type='policy_action',
        decision='REJECT', validated_outcome='EXCLUDE',
        error_codes=['DISQUALIFIER_TRIGGERED', 'WRONG_OUTCOME'], explanation='A one-off inventory fails 0H.')

    def plan(request, value=decision):
        return plan_recovery([request], [value], source_id='D001', verified_source_ids=[row.candidate_id],
                             source_pdf_sha256=r.record.authoritative_pdf_sha256, compare_pathways=True)

    assert plan(item).tickets[0].comparison_action_numbers == ('0L',)
    assert not plan({**item, 'policy_action': 'Catalogue a generic inventory.'}).tickets
    assert not plan({**item, 'source_clause_context': {'kind': 'prose_programme'}}).tickets
    assert not plan(item, decision.model_copy(update={
        'error_codes': [ErrorCode.DISQUALIFIER_TRIGGERED, ErrorCode.BACKGROUND_ONLY]})).tickets


@pytest.mark.parametrize('source,eligible', [
    ('The programme will map land-use patterns in the affected districts.', True),
    ('The programme will map land-use patterns in the affected districts if funds permit.', False),
    ('The programme will map candidate locations for new retail outlets.', False),
])
def test_inventory_fallback_requires_an_explicit_land_data_product(tmp_path, source, eligible):
    r = runtime(tmp_path, source)
    row = action(source.removeprefix('The programme will '), source)
    found = source_contexts(r, [row], structural=True, origins=ORIGINS)
    assert bool(found) is eligible


def test_programme_profile_clarifies_only_the_two_reviewed_roadmap_pathways():
    programme = {row['roadmap_action_number'] for row in load_profile(LATEST_PROFILE)['roadmap']
                 if VERSION in row['minimum_match_rule']}
    assert programme == {'0L', '1J'}
