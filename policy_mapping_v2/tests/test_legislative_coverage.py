import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pymupdf
import pytest

from policy_mapping_v2.workflow.bridge import WorkflowPipeline, runtime_from_document
from policy_mapping_v2.workflow.controller import normalize_settings
from policy_mapping_v2.evidence.legislative_context import clause_contexts
from policy_mapping_v2.evidence.legislative_coverage import (
    ReportingDutyReview,
    inspection_assistance_draft,
    memorandum_duplicates,
)
from policy_mapping_v2.evidence import legislative_gaps
from policy_mapping_v2.workflow.logbook import DurableAuditLogger
from policy_mapping_v2.rules.profiles import LATEST_PROFILE, load_profile
from policy_mapping_v2.workflow.storage import file_digest, read_json, saved_records
from policy_mapping_v2.evidence.table_routing import AnchoredProseEvidenceAudit, visual_proof
from policy_mapping_v2.workflow.transport import AgentFactory
from policy_mapping_v2.evidence.prose_evidence import ProseQuoteRecovery
from policy_mapping_v2.core.schemas import PolicyActionCandidate


QUOTE = 'A livestock breeder shall file such returns on animal identity, pedigree and performance as may be prescribed in regulations.'
ACTION = 'Require livestock breeders to file returns on animal identity, pedigree and performance.'


def test_numbered_coverage_requires_the_specific_measure_on_an_owned_body_page(monkeypatch):
    approve = ('Where feedstuff meets the requirements, the Authority shall declare the feedstuff to be approved '
               'animal feed and assign a serial number.')
    assign = 'The ownership of a registered animal identification or the right to use it may be assigned.'
    lines = ['AN ACT of Parliament\n13. The Authority may act.', '14. ' + approve, '15. ' + assign,
             'MEMORANDUM OF OBJECTS AND REASONS\n16. ' + approve]
    units = [SimpleNamespace(unit_id=f'P{n}', page_number=n, text=line, unreadable=False, metadata={})
             for n, line in enumerate(lines, 1)]
    runtime = SimpleNamespace(snapshot=SimpleNamespace(units=units))
    monkeypatch.setattr(legislative_gaps, '_native_pages', lambda _: lines)
    ownership = {'P2': 'C1', 'P4': 'C2'}
    broad = SimpleNamespace(source_unit_ids=['P2'], policy_action='Require a valid feed licence.', evidence_quote=approve)
    gaps = legislative_gaps.gaps_by_page(runtime, [broad], ownership)
    assert list(gaps) == ['P2'] and list(gaps['P2']) == ['approve_feed_and_assign_serial_number']
    assert gaps['P2']['approve_feed_and_assign_serial_number']['preceding_printed_heading']['section'] == '13'
    complete = SimpleNamespace(source_unit_ids=['P2'], policy_action='Declare the feedstuff approved and assign a serial number.',
                               evidence_quote=approve)
    assert not legislative_gaps.gaps_by_page(runtime, [complete], ownership)
    assert not legislative_gaps.quote_matches_cue('approve_feed_and_assign_serial_number', assign)


def test_inspection_assistance_is_separate_from_providing_information():
    quote = ('(3) The owner of a place to be inspected shall accord the compliance officer or inspector all reasonable '
             'assistance to enable the officer to carry out the necessary duties under this Act and shall furnish the '
             'inspector with any information reasonably required.')
    report = SimpleNamespace(evidence_quote=quote, source_unit_ids=['P1', 'P2'], domain='Livestock',
                             instrument_type='Regulation', policy_action='Require the owner to furnish information.')
    assistance = inspection_assistance_draft(report, [report])
    assert assistance.evidence_quote == quote
    assert assistance.policy_action.startswith('The owner of a place to be inspected shall accord')
    assert 'all reasonable assistance' in assistance.policy_action and 'shall furnish' not in assistance.policy_action
    existing = SimpleNamespace(evidence_quote=quote, source_unit_ids=['P1'], policy_action='Give reasonable assistance.')
    assert inspection_assistance_draft(report, [report, existing]) is None
    report.evidence_quote = QUOTE
    assert inspection_assistance_draft(report, [report]) is None


@pytest.mark.parametrize('confirmed, failures_before_success, rejected_draft, reported_clause', [
    (True, 0, False, '83(3)'), (False, 0, False, '83(3)'), (False, 2, False, '83(3)'),
    (True, 1, False, QUOTE), (True, 0, True, '83(3)'), (True, 0, False, '82(3)'),
])
@pytest.mark.parametrize('continues', [False, True])
def test_missing_scanned_duty_needs_an_exact_independent_clause_confirmation(
        tmp_path, confirmed, failures_before_success, rejected_draft, reported_clause, continues):
    spec = importlib.util.spec_from_file_location('reporting_transport_fixture',
        Path(__file__).with_name('test_policy_export_integration.py'))
    fixture = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fixture)
    source = tmp_path / 'Bill.pdf'
    lines = [
        'Bill for Introduction into the National Assembly',
        'AN ACT of Parliament\n83. (1) This provision has no reporting duty.\n(3) ' + QUOTE,
        'MEMORANDUM OF OBJECTS AND REASONS\n84. (1) A breeder shall submit a duplicate report.',
    ]
    if continues:
        start, end = lines[1].split(' animal identity')
        lines[1:2] = [start, 'animal identity' + end]
    with pymupdf.open() as pdf:
        for text in lines:
            pdf.new_page().insert_textbox(pymupdf.Rect(24, 30, 560, 750), text, fontsize=10)
        pdf.save(source)
    frozen_text = '83. (3) A livestock breeder shall file s0ch ret urns. Identity ? pedigree, and perf ormance.'
    content = [lines[0], frozen_text, *lines[2:]]
    expected_ids = ['D001-P00002', 'D001-P00003'] if continues else ['D001-P00002']
    doc = {'source_id': 'D001', 'filename': source.name, 'source_pdf_path': str(source),
           'pdf_sha256': file_digest(source), 'total_pdf_pages': len(lines), 'units': [
        {'unit_id': f'D001-P{n:05d}', 'page_number': n, 'locator': f'PDF p. {n}', 'text': text,
         'metadata': {'pdf_sha256': file_digest(source)}, 'image_path': None,
         'layout_sensitive': False, 'unreadable': False}
        for n, text in enumerate(content, 1)]}
    runtime = runtime_from_document(doc, 'Kenya', include_images=False)
    logger = DurableAuditLogger(run_id='reporting-test', directory=tmp_path)
    profile = load_profile(LATEST_PROFILE)
    settings = normalize_settings({'include_images': False, 'table_reader': {'enabled': False},
                                   'agents': {'agent5': {'attempts': 2}}})
    recorder = fixture._recorder()
    verification_attempts = 0

    def scripted(request):
        nonlocal verification_attempts
        images = [part for message in request['input'] for part in message['content'] if part['type'] == 'input_image']
        assert len(images) == len(expected_ids)
        name = request['text']['format']['name']
        payload = fixture._json_payload(request, 'anchors' if name == 'ReportingDutyReview' else 'candidates')
        assert payload.get('evidence_page_ids', [payload['page_id']]) == expected_ids
        if name == 'ProseQuoteRecovery':
            assert rejected_draft and payload['candidates'][0]['candidate_id'] == 'D001-A00001'
            return ProseQuoteRecovery(decisions=[{'candidate_id': 'D001-A00001', 'quote': None,
                'printed_clause': None, 'corrected_policy_action': None, 'corrected_atomic_measure': None,
                'explanation': 'The draft has an unsupported quote.'}])
        if name == 'ReportingDutyReview':
            assert [item['anchor_id'] for item in payload['anchors']] == ['D001-P00002-S83(3)']
            assert payload['existing_actions'] == []
            return ReportingDutyReview(decisions=[{'anchor_id': 'D001-P00002-S83(3)', 'printed_clause': reported_clause,
                'draft': {'policy_action': ACTION, 'atomic_measure': ACTION, 'evidence_quote': QUOTE,
                          'domain': 'Livestock', 'instrument_type': 'Regulation'},
                'explanation': 'Scripted transcription of the assigned clause.'}])
        assert name == 'AnchoredProseEvidenceAudit'
        candidate = payload['candidates'][0]
        assert candidate['original_draft']['printed_clause'] == '83(3)'
        verification_attempts += 1
        if verification_attempts <= failures_before_success:
            raise ConnectionError('Offline fixture simulates failed original-page verification.')
        return AnchoredProseEvidenceAudit(decisions=[{'candidate_id': candidate['candidate_id'], 'confirmed': True,
            'exact_quote_visible': True, 'same_table_row_and_headings': True,
            'values_units_and_full_period_confirmed': True, 'clause_anchor_matches': confirmed,
            'explanation': 'Offline scripted verification.'}])

    fixture.scripted_output = scripted
    factory = AgentFactory(settings=settings, profile=profile, run_dir=tmp_path, logger=logger,
        api_keys={'openai': fixture.OFFLINE_KEY}, documents=[doc], client_factory=fixture.offline_factory(recorder),
        sleeper=lambda _: None)
    factory.active_stage = 'evidence'
    try:
        pipeline = WorkflowPipeline({'run_dir': tmp_path, 'stage_dir': tmp_path/'stage', 'logger': logger,
            'settings': settings, 'roadmap_snapshot': profile['roadmap'], 'agent_factory': factory})
        reviews, failures = [], []
        drafts = []
        if rejected_draft:
            drafts.append(PolicyActionCandidate(candidate_id='D001-A00001', source_id='D001', origin_chunk_id='C1',
                source_unit_ids=expected_ids, page_or_section='PDF p. 2', domain='Livestock', instrument_type='Regulation',
                evidence_quote='A livestock breeder shall file false claims about the number of markets.',
                policy_action='Require livestock breeders to file false claims about market numbers.',
                atomic_measure='File claims about market numbers.'))
        actions, targets, rejected = pipeline._source_gate_candidates(runtime=runtime, actions=drafts, targets=[],
            action_origin_pages={'C1': set(runtime.unit_lookup)}, target_origin_pages={},
            explanation_prefix='Test', coverage_reviews=reviews, prose_failures=failures)
        conflicting = reported_clause == '82(3)'
        exhausted = failures_before_success == 2
        assert len(recorder['requests']) == (1 if exhausted or conflicting else 2) + rejected_draft
        assert not targets
        assert [r.candidate_id for r in rejected] == (['D001-A00001'] if rejected_draft else [])
        assert runtime.unit_lookup['D001-P00002'].text == frozen_text
        if failures_before_success:
            attempts = [read_json(p) for p in saved_records(tmp_path / 'calls')]
            checks = sorted((call for call in attempts if call['schema_name'] == 'AnchoredProseEvidenceAudit'),
                            key=lambda call: call['attempt'])
            assert len(checks) == 2 and 'isolated_retry_connection' not in checks[0]['network_policy']
            assert checks[1]['network_policy']['isolated_retry_connection'] is True
            assert len(recorder['clients']) == 2 and recorder['clients'][1].closed
        if exhausted:
            assert not actions
            assert reviews[0]['status'] == 'review_unavailable'
            assert [f['page_id'] for f in failures] == expected_ids
        elif conflicting:
            assert not actions
            assert reviews[0]['status'] == 'proposed_clause_mismatch'
        elif confirmed:
            assert len(actions) == 1 and actions[0].policy_action == ACTION
            assert actions[0].source_unit_ids == expected_ids
            assert visual_proof(actions[0], runtime.unit_lookup, prose_only=True) is True
            assert reviews[0]['status'] == 'recovered_and_image_verified'
            assert actions[0].candidate_id == ('D001-A00002' if rejected_draft else 'D001-A00001')
            assert not failures
        else:
            assert not actions
            assert reviews[0]['status'] == 'no_verified_recovery'
    finally:
        factory.close()


def test_memorandum_summary_preserves_distinct_measure_and_prefers_numbered_provision():
    quote = 'establish an animal genetic resources gene bank;'
    binding = {'A1': {'activity': quote, 'page_id': 'P1', 'source_pdf_sha256': 'hash'}}
    units = {'P1': SimpleNamespace(unit_id='P1', metadata={'legislative_candidate_contexts': json.dumps(binding)}),
             'P2': SimpleNamespace(unit_id='P2', metadata={'legislative_page_role': 'explanatory_memorandum'})}
    runtime = SimpleNamespace(unit_lookup=units, record=SimpleNamespace(authoritative_pdf_sha256='hash'))
    law = SimpleNamespace(candidate_id='A1', source_unit_ids=['P1'], evidence_quote=quote,
                          policy_action='Establish an animal genetic resources gene bank.')
    memo = SimpleNamespace(candidate_id='A2', source_unit_ids=['P2'], evidence_quote=quote,
                           policy_action='Establish an animal genetic-resources gene bank.')
    distinct = SimpleNamespace(candidate_id='A3', source_unit_ids=['P2'], evidence_quote=quote,
                               policy_action='Finance a regional animal genetic resources gene bank.')
    assert memorandum_duplicates(runtime, [law, memo, distinct]) == [(memo, law)]


@pytest.mark.parametrize('assistance_confirmed', [True, False])
def test_combined_inspection_row_is_replaced_only_after_both_duties_pass(tmp_path, assistance_confirmed):
    spec = importlib.util.spec_from_file_location('inspection_transport_fixture',
        Path(__file__).with_name('test_policy_export_integration.py'))
    fixture = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fixture)
    first_half = ('The owner of a place to be inspected shall accord the compliance officer all reasonable '
                  'assistance and shall furnish the officer with')
    continuation = 'any information reasonably required for an inspection.'
    pages = ['Bill for Introduction into the National Assembly', 'AN ACT of Parliament\n15. (1) An inspector may enter.\n(f) Seize goods.',
             '(f) Seize goods.\n(3) ' + first_half, continuation]
    source = tmp_path/'Bill.pdf'
    with pymupdf.open() as pdf:
        for text in pages:
            pdf.new_page().insert_textbox(pymupdf.Rect(24, 30, 560, 750), text, fontsize=10)
        pdf.save(source)
    checksum = file_digest(source)
    ids = [f'D001-P{number:05d}' for number in range(1, 5)]
    doc = {'source_id': 'D001', 'filename': source.name, 'source_pdf_path': str(source), 'pdf_sha256': checksum,
           'total_pdf_pages': 4, 'units': [dict(unit_id=identity, page_number=number, locator=f'PDF p. {number}',
               text=text, metadata={'pdf_sha256': checksum}, image_path=None, layout_sensitive=False, unreadable=False)
               for number, (identity, text) in enumerate(zip(ids, pages), 1)]}
    runtime = runtime_from_document(doc, 'Kenya', include_images=False)
    logger = DurableAuditLogger(run_id='inspection-test', directory=tmp_path)
    profile = load_profile(LATEST_PROFILE)
    settings = normalize_settings({'include_images': False, 'table_reader': {'enabled': False}})

    def scripted(request):
        name = request['text']['format']['name']
        body = fixture._json_payload(request, 'anchors' if name == 'ReportingDutyReview' else 'candidates')
        assert body['evidence_page_ids'] == ids[2:]
        if name == 'ReportingDutyReview':
            anchor, = body['anchors']
            assert body['combined_inspection_anchors_to_repair'] == [anchor['anchor_id']]
            assert not body['existing_actions']
            wording = 'Require owners to furnish information reasonably required for an inspection.'
            return ReportingDutyReview(decisions=[dict(anchor_id=anchor['anchor_id'], printed_clause='15. (3)',
                draft=dict(policy_action=wording, atomic_measure=wording, evidence_quote=first_half+' '+continuation,
                    domain='Livestock', instrument_type='Regulation'), explanation='Transcribed both pages.')])
        assert name == 'AnchoredProseEvidenceAudit'
        item, = body['candidates']
        assert item['original_draft']['printed_clause'] == '15(3)'
        confirmed = assistance_confirmed or 'shall accord' not in item['candidate']['policy_action']
        return AnchoredProseEvidenceAudit(decisions=[dict(candidate_id=item['candidate_id'], confirmed=confirmed,
            exact_quote_visible=True, same_table_row_and_headings=True, values_units_and_full_period_confirmed=True,
            clause_anchor_matches=True, explanation='Independently reviewed both pages.')])

    fixture.scripted_output = scripted
    factory = AgentFactory(settings=settings, profile=profile, run_dir=tmp_path, logger=logger,
        api_keys={'openai': fixture.OFFLINE_KEY}, documents=[doc], client_factory=fixture.offline_factory(fixture._recorder()))
    factory.active_stage = 'evidence'
    combined = PolicyActionCandidate(candidate_id='D001-A00001', source_id='D001', origin_chunk_id='C1',
        source_unit_ids=ids[2:3], page_or_section='PDF p. 3', domain='Livestock', instrument_type='Regulation',
        evidence_quote=first_half, policy_action='Require owners to assist compliance officers and provide information.',
        atomic_measure='Assist compliance officers and provide information.')
    reviews = []
    try:
        pipeline = WorkflowPipeline({'run_dir': tmp_path, 'stage_dir': tmp_path/'stage', 'logger': logger,
            'settings': settings, 'roadmap_snapshot': profile['roadmap'], 'agent_factory': factory})
        actions, _, rejected = pipeline._source_gate_candidates(runtime=runtime, actions=[combined], targets=[],
            action_origin_pages={'C1': set(ids)}, target_origin_pages={}, explanation_prefix='Test',
            coverage_reviews=reviews, prose_failures=[])
        if assistance_confirmed:
            assert len(actions) == 2 and all(action.source_unit_ids == ids[2:] for action in actions)
            assert rejected[0].candidate_id == combined.candidate_id
            assert reviews[0]['combined_action_status'] == 'superseded_by_verified_duties'
            assert all(action.page_or_section.endswith('§15(3)') for action in actions)
            assert {context['clause'] for context in clause_contexts(runtime, actions).values()} == {'15(3)'}
        else:
            assert actions == [combined] and combined.page_or_section.endswith('§15(3)')
            assert rejected[0].candidate_id != combined.candidate_id
            assert reviews[0]['combined_action_status'] == 'retained_pending_complete_verification'
    finally:
        factory.close()
