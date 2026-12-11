from pathlib import Path
import importlib.util
import json
from types import SimpleNamespace
from threading import Barrier

import pymupdf
import pytest

from policy_mapping_v2.evidence.evidence_repair import numeric_signature
from policy_mapping_v2.evidence.prose_evidence import (
    _transcribed_clause,
    action_quote_without_clause_label,
    legislative_quantity_signature,
    unique_source_span,
)


@pytest.mark.parametrize('text, expected', [
    ('An introduction. The Authority shall reg ister breeding animals. End.',
     'The Authority shall reg ister breeding animals.'),
    ('The Authority shall reg ister breeding animals. The Authority shall register breeding animals.', None),
    ('BeforeThe Authority shall register breeding animals. End.', None),
    ('The Authority may register breeding animals.', None),
])
def test_spacing_recovery_requires_one_contiguous_unchanged_passage(text, expected):
    assert unique_source_span('The Authority shall register breeding animals.', text) == expected


@pytest.mark.parametrize('quote, locator, quantities', [
    ('(3) The authority shall inspect 15 sites within 30 days.', '(3)', '15 sites within 30 days'),
    ('Part VIII creates the Authority. Clause 59 provides for 15% coverage.', 'Clause 59', '15%'),
    ('59. The Authority shall inspect 59 sites.', '59(2)', '59 sites'),
    ('59.5% of inspected sites must pass.', '59', '59.5%'),
    ('(3) percent of inspected sites must pass.', '(3)', '3 percent'),
    ('(4) The authority shall inspect 15 sites.', '(3)', '4 and 15'),
    ('Clause 59.5 provides for 15 sites.', 'Clause 59', '59.5 and 15'),
    ('Clause 59 provides for 17.7% coverage.', 'Clause 59', '17.7%'),
    ('82. (1) The Cabinet Secretary may prescribe standards for 12 centres.', '82(1)', '12 centres'),
    ('(2) Despite subsection (1), the Board may provide assistance.', '13(2)(b)', ''),
    ('82. (2) A county may act under subsection (1) within 60 days.', '82(2)', '60 days'),
    ('(2) A person shall apply to change a label within 14 days.', '94(2)', '14 days'),
    ('(2) percent of animals must be registered.', '94(2)', '2 percent'),
    ('(4) The board may act under subsection (1) within 60 days.', '13(2)(b)', '4 and 60 days'),
    ('94. (2) A seller must respond within 17 days.', '94.', '17 days'),
    ('37. (1) There is established an institute.', '37. (1)', ''),
    ('(2) A person shall respond within 20 days.', '94. (2)', '20 days'),
    ('(2) Percent of animals must be registered.', '94. (2)', '2 percent'),
    ('Clause 34 stipulates supply of 12,000 doses.', '34', '12,000 doses'),
])
def test_prose_quote_labels_leave_substantive_quantities_in_the_guard(quote, locator, quantities):
    assert numeric_signature(action_quote_without_clause_label(quote, locator)) == numeric_signature(quantities)


@pytest.mark.parametrize('quote, locator, quantities', [
    ('(4) The Authority shall decide within 30 days.', None, '30'),
    ('(4) The officer may order 5 samples.', '4', '5'),
    ('(4) The officer may order 5 samples.', '16(5)', '4 5'),
    ('13. (1) The Board shall meet within 10 days. (2) Despite subsection (1), the Board may compel production.', '13(2)(c)', '10'),
    ('(4) percent of herds must be covered by 2030.', None, '4 2030'),
])
def test_legislative_quote_guard_preserves_substantive_numbers(quote, locator, quantities):
    assert legislative_quantity_signature(quote, locator) == numeric_signature(quantities)


def test_legislative_action_wording_ignores_only_legal_cross_references():
    phrase = 'The Authority may impose conditions under subsection (1) in 2030 on 17.7% of sites.'
    assert legislative_quantity_signature(phrase, None, wording=True) == numeric_signature('2030 17.7%')
    assert legislative_quantity_signature(phrase.replace('17.7', '177'), None, wording=True) != legislative_quantity_signature(phrase, None, wording=True)


def test_local_subsection_marker_does_not_become_a_section_citation():
    quote = '(4) The inspector may order production of the records.'
    assert _transcribed_clause('4', quote) is None
    assert _transcribed_clause('15(4)', quote) == '15(4)'


def test_independent_prose_reviews_can_overlap_on_the_shared_scheduler(tmp_path):
    from policy_mapping_v2.evidence.prose_evidence import ProseQuoteRecovery, repair_prose_quotes
    from policy_mapping_v2.workflow.scheduling import PageScheduler
    from policy_mapping_v2.workflow.storage import file_digest
    from policy_mapping_v2.core.schemas import PolicyActionCandidate

    path = tmp_path / 'source.pdf'
    with pymupdf.open() as pdf:
        for n in range(2):
            pdf.new_page().insert_text((20, 40), f'Page {n+1}')
        pdf.save(path)
    units = {}
    for n in (1, 2):
        identity = f'D001-P{n:05d}'
        image = tmp_path / f'page-{n}.png'
        image.write_bytes(f'fixture image {n}'.encode())
        units[identity] = SimpleNamespace(unit_id=identity, page_number=n, metadata={}, text='Garbled source text.',
                                           unreadable=False, image_path=image)
    runtime = SimpleNamespace(unit_lookup=units, snapshot=SimpleNamespace(authoritative_pdf_path=path),
        record=SimpleNamespace(source_id='D001', authoritative_pdf_sha256=file_digest(path)))
    actions = [PolicyActionCandidate(candidate_id=f'A{n}', source_id='D001', origin_chunk_id='C1',
        source_unit_ids=[identity], page_or_section=f'PDF p. {n}', domain='Livestock', instrument_type='Regulation',
        evidence_quote='The Authority shall register all breeding operations.', policy_action='Register breeding operations.',
        atomic_measure='Registration of breeding operations.') for n, identity in enumerate(units, 1)]
    barrier = Barrier(2, timeout=5)

    def call(**request):
        barrier.wait()
        return ProseQuoteRecovery(decisions=[{'candidate_id': request['audit_context']['candidate_ids'][0],
            'quote': None, 'printed_clause': None, 'corrected_policy_action': None, 'corrected_atomic_measure': None,
            'explanation': 'Scripted quote unavailable.'}])

    factory = SimpleNamespace(call=call, settings={'agents': {'agent5': {}}})
    logger = SimpleNamespace(log_event=lambda **_: None)
    scheduler = PageScheduler(2)
    try:
        repair_prose_quotes(runtime, [(actions, {'C1': set(units)})], logger, factory,
                            prepare_images=lambda _: None, scheduler=scheduler)
        assert scheduler.peak_pages == 2
    finally:
        scheduler.close()


def test_text_only_matching_discards_optional_probe_hash_but_checks_required_image(tmp_path):
    from policy_mapping_v2.workflow.bridge import _prepare_analytical_runtime
    from policy_mapping_v2.workflow.storage import file_digest

    path = tmp_path / 'source.png'
    path.write_bytes(b'original pixels')
    original_hash = file_digest(path)
    probe = SimpleNamespace(unit_id='D001-P00001', page_number=1, image_path=path,
        metadata={'policy_image_sha256': original_hash})
    verified = SimpleNamespace(unit_id='D001-P00002', page_number=2, image_path=path,
        metadata={'policy_image_sha256': original_hash, 'verified_prose_image': 'true'})
    runtime = SimpleNamespace(snapshot=SimpleNamespace(units=[probe, verified]))
    registered = []
    context = {'include_images': False, 'agent_factory': SimpleNamespace(register_runtime=registered.append)}

    _prepare_analytical_runtime(runtime, context)
    assert probe.image_path is None
    assert 'policy_image_sha256' not in probe.metadata
    assert verified.image_path == path and verified.metadata['policy_image_sha256'] == original_hash
    assert path.read_bytes() == b'original pixels'
    assert registered == [runtime]

    path.write_bytes(b'changed pixels')
    with pytest.raises(ValueError, match='source pixels changed or are unavailable on PDF page 2'):
        _prepare_analytical_runtime(runtime, context)
    assert len(registered) == 1


@pytest.mark.parametrize('proposed, reported, valid, verified_clause', [
    ('12(a)', '12(a)', True, '12(a)'),
    (None, '(a) register breeding animals and undertake performance recording;', True, None),
    (None, '99(a)', True, None),
    ('12(a)', '(a) register breeding animals and undertake performance recording;', True, None),
    ('12(a)', '99(a)', False, None),
])
@pytest.mark.parametrize('continues', [False, True])
def test_prose_image_proof_binds_quote_and_optional_citation(tmp_path, proposed, reported, valid, verified_clause,
                                                            continues):
    from policy_mapping_v2.evidence.legislative_context import PROPOSED_BILL, bind_legal_status
    from policy_mapping_v2.evidence.prose_evidence import ProseQuoteRecovery, repair_prose_quotes
    from policy_mapping_v2.evidence.table_routing import ProseEvidenceAudit, visual_proof
    from policy_mapping_v2.workflow.transport import AgentFactory
    from policy_mapping_v2.workflow.bridge import _prepare_runtime_images, runtime_from_document
    from policy_mapping_v2.workflow.controller import normalize_settings
    from policy_mapping_v2.workflow.logbook import DurableAuditLogger
    from policy_mapping_v2.rules.profiles import LATEST_PROFILE, load_profile
    from policy_mapping_v2.workflow.storage import file_digest
    from policy_mapping_v2.core.schemas import PolicyActionCandidate

    spec = importlib.util.spec_from_file_location('prose_offline_fixture',
        Path(__file__).with_name('test_policy_export_integration.py'))
    fixture = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fixture)

    pdf_path = tmp_path / 'source.pdf'
    cover = 'A Bill for Introduction into the National Assembly'
    quote = '(a) register breeding animals and undertake performance recording;'
    excerpts = [quote]
    if continues:
        first, second = quote.split(' and ')
        excerpts = [first + ' and', second]
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((40, 40), cover)
        for excerpt in excerpts:
            pdf.new_page().insert_text((40, 40), excerpt)
        pdf.save(pdf_path)
    doc = {'source_id': 'D001', 'filename': 'Synthetic Bill.pdf', 'source_pdf_path': str(pdf_path),
           'pdf_sha256': file_digest(pdf_path), 'total_pdf_pages': len(excerpts) + 1, 'units': []}
    texts = [cover, 'OCR damaged: register, breeding animls and undertake perfomance recording.']
    if continues:
        texts.append('OCR damaged: u ndertake performance recording.')
    for number, text in enumerate(texts, 1):
        doc['units'].append({'unit_id': f'D001-P{number:05}', 'page_number': number, 'locator': f'PDF p. {number}',
            'text': text, 'metadata': {'pdf_sha256': doc['pdf_sha256']}, 'image_path': None,
            'layout_sensitive': False, 'unreadable': False})
    runtime = runtime_from_document(doc, 'Synthetic country', include_images=False)
    page = runtime.snapshot.units[1]
    evidence_pages = [unit.unit_id for unit in runtime.snapshot.units[1:]]
    candidate = PolicyActionCandidate(candidate_id='A1', source_id='D001', origin_chunk_id='C1',
        source_unit_ids=evidence_pages, page_or_section=page.locator, domain='Livestock',
        instrument_type='Regulation', evidence_quote=quote.replace('register breeding', 'register, breeding'),
        policy_action='Register and breed animals and record their performance.',
        atomic_measure='Registration, breeding and performance recording')
    logger = DurableAuditLogger(run_id='prose-test', directory=tmp_path)
    bind_legal_status(runtime, logger)
    assert runtime.record.legal_status == PROPOSED_BILL
    profile = load_profile(LATEST_PROFILE)
    settings = normalize_settings({'include_images': False, 'table_reader': {'enabled': False}})
    recorder = fixture._recorder()
    approve = False

    def scripted(request):
        payload = fixture._json_payload(request, 'candidates')
        assert len([p for m in request['input'] for p in m['content'] if p['type'] == 'input_image']) == len(evidence_pages)
        assert payload.get('evidence_page_ids', [payload['page_id']]) == evidence_pages
        if request['text']['format']['name'] == 'ProseQuoteRecovery':
            return ProseQuoteRecovery(decisions=[{'candidate_id': 'A1', 'quote': quote, 'printed_clause': proposed,
                'corrected_policy_action': 'Register breeding animals and record their performance.',
                'corrected_atomic_measure': 'Registration of breeding animals and performance recording',
                'explanation': 'Scripted transcription'}])
        assert payload['candidates'][0]['original_draft']['printed_clause'] == proposed
        return ProseEvidenceAudit(decisions=[{'candidate_id': 'A1', 'confirmed': approve,
            'exact_quote_visible': approve, 'same_table_row_and_headings': True,
            'values_units_and_full_period_confirmed': True, 'confirmed_clause': reported if approve else None,
            'explanation': 'Scripted independent visual check'}])

    fixture.scripted_output = scripted
    factory = AgentFactory(settings=settings, profile=profile, run_dir=tmp_path, logger=logger,
        api_keys={'openai': fixture.OFFLINE_KEY}, documents=[doc], client_factory=fixture.offline_factory(recorder))
    original = candidate.model_copy(deep=True)

    def prepare(ids):
        _prepare_runtime_images(runtime, doc, {'include_images': True, 'focused_page_image_ids': ids,
            'run_dir': tmp_path, 'logger': logger})
        factory.register_runtime(runtime)

    try:
        groups = [([candidate], {'C1': set(evidence_pages)})]
        if continues:
            repair_prose_quotes(runtime, [([candidate], {'C1': {page.unit_id}})], logger, factory,
                                prepare_images=prepare, allow_continuations=True)
            assert not recorder['requests']
        repair_prose_quotes(runtime, groups, logger, factory, prepare_images=prepare, allow_continuations=continues)
        assert candidate == original
        assert visual_proof(candidate, runtime.unit_lookup, prose_only=True) is False
        approve = True
        # Change the diagnostic request so the prior negative receipt cannot be reused.
        page.text += ' Additional frozen context for the second scenario.'
        frozen_text = page.text
        repair_prose_quotes(runtime, groups, logger, factory, prepare_images=prepare, allow_continuations=continues)
        assert visual_proof(candidate, runtime.unit_lookup, prose_only=True) is valid
        stored = page.metadata['visual_evidence_proofs']
        proofs = json.loads(stored)
        assert proofs[0]['decision']['confirmed_clause'] == reported
        assert proofs[0]['printed_clause'] == verified_clause
        if not valid:
            assert candidate == original
            return
        assert candidate.evidence_quote == quote
        assert page.text == frozen_text
        proofs[0]['printed_clause'] = '99(a)'
        page.metadata['visual_evidence_proofs'] = json.dumps(proofs)
        assert visual_proof(candidate, runtime.unit_lookup, prose_only=True) is False
        page.metadata['visual_evidence_proofs'] = stored
        changed = candidate.model_copy(update={'atomic_measure': 'Unrelated measure'})
        assert visual_proof(changed, runtime.unit_lookup, prose_only=True) is False
        if continues:
            second = runtime.snapshot.units[-1]
            second_proof = second.metadata.pop('visual_evidence_proofs')
            assert visual_proof(candidate, runtime.unit_lookup, prose_only=True) is False
            second.metadata['visual_evidence_proofs'] = second_proof
        runtime.snapshot.units[-1].image_path.write_bytes(b'different pixels')
        assert visual_proof(candidate, runtime.unit_lookup, prose_only=True) is False
    finally:
        factory.close()
