"""Related legislative context never transfers source ownership or target facts."""
from types import SimpleNamespace

from policy_mapping_v2.core.document_processing.readers import DocumentUnit
from policy_mapping_v2.core.schemas import PolicyActionCandidate, PolicyTargetCandidate

from policy_mapping_v2.evidence.legislative_context import PROPOSED_BILL
from policy_mapping_v2.evidence.linked_provisions import linked_provisions


LICENCE = ('A person shall not engage in commercial livestock breeding unless that person '
           'is registered under this Act and holds a valid licence.')
RETURNS = 'A livestock breeder shall file returns on animal identity, pedigree and performance.'


def setup(text):
    page = DocumentUnit(unit_id='D001-P00001', locator='PDF p. 1', page_number=1,
                        text=text, metadata={'pdf_sha256': 'verified-source'})
    runtime = SimpleNamespace(record=SimpleNamespace(legal_status=PROPOSED_BILL,
                              source_id='D001', authoritative_pdf_sha256='verified-source'),
                              unit_lookup={page.unit_id: page})
    return runtime


def action(identity, quote):
    return PolicyActionCandidate(candidate_id=identity, source_id='D001', origin_chunk_id='C1',
        domain='Livestock', policy_action=quote, instrument_type='Regulation', evidence_quote=quote,
        page_or_section='PDF p. 1', source_unit_ids=['D001-P00001'], atomic_measure=quote)


def test_sections_link_duties_without_changing_candidate_evidence():
    runtime = setup(f'11. (1) {LICENCE}\n(3) {RETURNS}')
    licence, returns = action('D001-A1', LICENCE), action('D001-A2', RETURNS)
    before = [item.model_dump() for item in (licence, returns)]
    results = linked_provisions(runtime, (licence, returns), {})
    assert set(results) == {'D001-A1', 'D001-A2'}
    assert results['D001-A1']['clause'] == '11(1)'
    assert results['D001-A2']['clause'] == '11(3)'
    for key, quote in ((licence.candidate_id, LICENCE), (returns.candidate_id, RETURNS)):
        item = results[key]
        assert item['activity'] == quote and item['context_only']
        assert 'locator_verification' not in item
        assert [e['text'] for e in item['operative_mechanisms'][0]['excerpts']] == [LICENCE, RETURNS]
    assert [item.model_dump() for item in (licence, returns)] == before


def test_unrelated_section_memo_and_metric_cannot_be_linked():
    runtime = setup(f'11. (1) {LICENCE}\n(3) {RETURNS}')
    licence, returns = action('D001-A1', LICENCE), action('D001-A2', RETURNS)
    target = PolicyTargetCandidate(candidate_id='D001-T1', source_id='D001', origin_chunk_id='C1',
        domain='Livestock', target_description='Breeding reporting coverage', target='50 percent',
        target_numeric_value=50, units='percent', evidence_quote=RETURNS, page_or_section='PDF p. 1',
        source_unit_ids=['D001-P00001'], atomic_measure='Breeding reporting coverage')
    # Even an exactly matching phrase from this source may not transfer a
    # qualitative duty or related comparison code to a quantitative target.
    assert linked_provisions(runtime, (licence, target), {}) == {}
    assert linked_provisions(runtime, (licence, returns.model_copy(update={'source_id': 'D002'})), {}) == {}
    assert linked_provisions(runtime, (licence, returns.model_copy(update={'evidence_quote': RETURNS + ' Extra condition.'})), {}) == {}
    different = setup(f'11. (1) {LICENCE}\n12. (1) {RETURNS}')
    assert linked_provisions(different, (licence, returns), {}) == {}
    runtime.unit_lookup['D001-P00001'].metadata['legislative_page_role'] = 'explanatory_memorandum'
    assert linked_provisions(runtime, (licence, returns), {}) == {}


def test_infrastructure_link_requires_the_same_named_construction_object():
    monitoring = 'Monitor compliance with standards on the design and construction of animal structures within the county.'
    standards = 'Set standards for livestock infrastructure, including the design and construction of livestock structures.'
    runtime = setup(f'5. (1) {monitoring}')
    page_two = DocumentUnit(unit_id='D001-P00004', locator='PDF p. 4', page_number=4,
                            text=f'8. (1) {standards}', metadata={'pdf_sha256': 'verified-source'})
    runtime.unit_lookup[page_two.unit_id] = page_two
    county = action('D001-A1', monitoring)
    national = action('D001-A2', standards).model_copy(update={
        'source_unit_ids': [page_two.unit_id], 'page_or_section': page_two.locator})
    result = linked_provisions(runtime, [county, national], {})
    assert result[county.candidate_id]['evidence_page_ids'] == county.source_unit_ids
    assert result[county.candidate_id]['operative_mechanisms'][0]['excerpts'] == [
        {'pdf_page': 4, 'page_id': 'D001-P00004', 'text': standards}]
    unrelated = standards.replace('livestock structures', 'administrative offices')
    page_two.text = f'8. (1) {unrelated}'
    assert linked_provisions(runtime, [county, national.model_copy(update={'evidence_quote': unrelated})], {}) == {}


def test_certification_links_to_designation_in_the_same_numbered_provision():
    designation = 'The Authority may, by notice in the Gazette, designate laboratories for respective tests.'
    certification = ('Where samples are submitted to a designated laboratory, the analyst shall '
                     'analyse the sample and issue a certificate of analysis specifying the result.')
    tested = action('D001-A1', designation)
    result = action('D001-A2', certification)
    runtime = setup(f'11. (1) {designation}\n(2) {certification}')
    contexts = linked_provisions(runtime, [tested, result], {})
    assert all(data['operative_mechanisms'][0]['kind'] == 'linked_compliance_testing' for data in contexts.values())
    assert set(contexts) == {tested.candidate_id, result.candidate_id}
    runtime.unit_lookup['D001-P00001'].text = f'11. (1) {designation}\n12. (1) {certification}'
    assert linked_provisions(runtime, [tested, result], {}) == {}


def test_governance_comparison_preserves_direct_disease_service_route():
    from policy_mapping_v2.matching.exclusion_recovery import _competing_options

    wording = 'In consultation with the county, coordinate and plan tsetse eradication programmes.'
    direct = ('Provide advisory and technical services to farmers in the implementation '
              'of tsetse eradication programmes.')
    runtime = setup(f'11. (1) {wording}\n(2) {direct}')
    planning, delivery = action('D001-A1', wording), action('D001-A2', direct)
    contexts = linked_provisions(runtime, [planning, delivery], {})
    options = [{'roadmap_action_number': '1C'}, {'roadmap_action_number': '1J', 'domain_other_action': True}]
    for item, expected in ((planning, ('1J',)), (delivery, ())):
        payload = {'roadmap_options': options, 'source_clause_context': contexts[item.candidate_id]}
        assert _competing_options(payload, item.model_dump(mode='json'), {'roadmap_action_number': '1C'}) == expected


def test_feed_label_context_can_reach_previous_page_but_cannot_transfer_ownership():
    controls = ('A person shall not import, manufacture or sell approved animal feedstuff '
                'unless it conforms to the standards or specifications prescribed.')
    label = 'Every container in which approved animal feedstuff is sold shall display the prescribed label.'
    runtime = setup(f'11. (1) {controls}')
    page_two = DocumentUnit(unit_id='D001-P00002', locator='PDF p. 2', page_number=2,
                            text=f'12. (1) {label}', metadata={'pdf_sha256': 'verified-source'})
    runtime.unit_lookup[page_two.unit_id] = page_two
    first = action('D001-A1', controls)
    second = action('D001-A2', label).model_copy(update={'source_unit_ids': [page_two.unit_id],
                                                        'page_or_section': page_two.locator})
    context = linked_provisions(runtime, [first, second], {})[second.candidate_id]
    assert context['evidence_page_ids'] == [page_two.unit_id] and context['activity'] == label
    assert context['operative_mechanisms'][0]['excerpts'][0]['page_id'] == first.source_unit_ids[0]
    runtime.unit_lookup[first.source_unit_ids[0]].metadata['pdf_sha256'] = 'other-pdf'
    assert linked_provisions(runtime, [first, second], {}) == {}
