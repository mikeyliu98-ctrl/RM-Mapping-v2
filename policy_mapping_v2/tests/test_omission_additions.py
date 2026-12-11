from copy import deepcopy
import importlib.util
from pathlib import Path
import pytest

from policy_mapping_v2.workflow.controller import create_run, execute_run
from policy_mapping_v2.matching.matching_checkpoints import request_candidates
from policy_mapping_v2.closure.omission_additions import DiscoveryInventory, duplicate_candidate
from policy_mapping_v2.rules.profiles import LATEST_PROFILE
from policy_mapping_v2.workflow.storage import read_json
from policy_mapping_v2.core.schemas import ExtractedPolicyActionDraft, ExtractedPolicyTargetDraft


def load_fixture(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize('exclude_existing_action,zero_row_recovery', [(False, False), (True, False), (True, True)])
def test_stage7_preserves_existing_decisions_and_maps_only_one_new_target(
        tmp_path, monkeypatch, exclude_existing_action, zero_row_recovery):
    fixture = load_fixture('test_policy_export_integration')
    replies = load_fixture('test_live_failure_repairs')
    extra = 'Extend measurement coverage to 45 percent by 2035.'
    paths = fixture.synthetic_sources(tmp_path/'sources', extra_policy_text='\n' + extra)[:1]
    original = fixture.scripted_output
    closure = False
    audits = 0
    added_id = 'D001-T00001' if zero_row_recovery else 'D001-T00002'

    def scripted(request):
        nonlocal audits
        name = request['text']['format']['name']
        if name == 'PositionVote':
            from policy_mapping_v2.matching.automatic_review import PositionVote
            assert not closure, 'Existing matches must not be arbitrated again'
            return PositionVote(selected_position='REVIEW', explanation='Synthetic independent review confirms exclusion.')
        if name.startswith(('SingleActionMatching_', 'SingleTargetMatching_')):
            candidate, options = request_candidates({'logical': request})[0]
            if closure:
                assert candidate['candidate_id'] == added_id
            return replies.single_response(candidate, options, name.startswith('SingleTargetMatching_'))
        if name == 'MappingValidationOutput' and closure:
            rows = fixture._json_payload(request, 'candidates')['candidates']
            assert [row['candidate_id'] for row in rows] == [added_id]
        if name == 'MappingConflictArbitrationOutput' and closure:
            raise AssertionError('Existing matches must not be arbitrated again')
        if name == 'MappingConflictArbitrationOutput' and exclude_existing_action:
            from policy_mapping_v2.core.schemas import MappingConflictArbitrationOutput
            return MappingConflictArbitrationOutput(decision=dict(candidate_id='D001-A00001', candidate_type='policy_action',
                selected_position='AGENT_5', validated_outcome='EXCLUDE', roadmap_action_number=None,
                second_roadmap_action_number=None, explanation='Synthetic adjudicated exclusion.'))
        result = original(request)
        if name == 'ChunkTargetExtractionOutput' and zero_row_recovery:
            result.targets = []
        if name == 'MappingValidationOutput' and exclude_existing_action and not closure:
            for index, decision in enumerate(result.decisions):
                if decision.candidate_id == 'D001-A00001':
                    from policy_mapping_v2.core.schemas import ErrorCode, MatchOutcome, ReviewDecision
                    result.decisions[index] = decision.model_copy(update={'error_codes': [ErrorCode.WRONG_OUTCOME],
                        'validated_outcome': MatchOutcome.EXCLUDE, 'roadmap_action_number': None,
                        'decision': ReviewDecision.REJECT})
        if name == 'OmissionAuditOutput':
            audits += 1
            assert closure and audits == 1
            result.missed_actions = [ExtractedPolicyActionDraft(domain='Data',
                policy_action='Establish farm-level emissions measurement.', instrument_type='Regulation',
                evidence_quote=fixture.ACTION, page_or_section='PDF p. 1', source_unit_ids=['D001-P00001'],
                atomic_measure='same measure with different punctuation and instrument')]
        if name == ('ZeroRowChallengeOutput' if zero_row_recovery else 'OmissionAuditOutput'):
            result.missed_targets = [ExtractedPolicyTargetDraft(domain='Data', target_description='Extend measurement coverage',
                target='Extend measurement coverage to 45 percent', target_numeric_value=45, units='percent',
                by_when='2035', evidence_quote=extra, page_or_section='PDF p. 1', source_unit_ids=['D001-P00001'],
                atomic_measure='New measurement coverage endpoint in 2035')]
        return result

    monkeypatch.setattr(fixture, 'scripted_output', scripted)
    run = create_run(paths, 'Synthetic Country', settings={'profile': LATEST_PROFILE, 'policy_page_workers': 1},
                     output_root=tmp_path/'runs')
    recorder = fixture._recorder()
    factory = fixture.offline_factory(recorder)
    before = execute_run(run, {'openai': fixture.OFFLINE_KEY}, stop_after='mapping', client_factory=factory)
    mapping = read_json(before['stages']['mapping']['output_path'])['documents'][0]['mapping']
    if zero_row_recovery:
        assert not mapping['action_rows'] and not mapping['target_rows']
    original_bytes = Path(before['stages']['mapping']['output_path']).read_bytes()
    closure = True
    after = execute_run(run, {'openai': fixture.OFFLINE_KEY}, stages=['closure','export'], client_factory=factory)
    assert after['stages']['closure']['status'] == 'completed'
    assert after['stages']['export']['status'] == 'completed'
    result = read_json(after['stages']['closure']['output_path'])['documents'][0]
    assert len(result['omission_audits']) == 1
    assert result['mapping']['extraction']['runtime']['record']['omission_audit_complete']
    for key in ('action_matches', 'target_matches', 'mapping_validations', 'action_rows', 'target_rows'):
        assert result['mapping'][key][:len(mapping[key])] == mapping[key]
    assert len(result['mapping']['target_rows']) == len(mapping['target_rows']) + 1
    if zero_row_recovery:
        assert result['mapping']['extraction']['runtime']['record']['zero_row_challenge_complete']
    assert Path(before['stages']['mapping']['output_path']).read_bytes() == original_bytes

    # A continuation from the older repeated-remapping workflow must restore the
    # original decisions while retaining additions that were already adjudicated.
    from policy_mapping_v2.closure.omission_additions import migrate_omission_checkpoint
    checkpoint = {'mapping': deepcopy(result['mapping']), 'complete': False,
        'omission_audits': result['omission_audits'], 'chunk_audit': result['chunk_audit'],
        'page_scopes': [result['omission_audits'][0]['processed_page_ids']], 'pass_number': 1}
    decision = checkpoint['mapping']['mapping_validations'][0]
    decision.update(decision='REJECT',validated_outcome='EXCLUDE',roadmap_action_number=None,error_codes=['WRONG_OUTCOME'])
    checkpoint['mapping']['action_rows'] = []
    migrated = migrate_omission_checkpoint(mapping, checkpoint)
    assert migrated['complete']
    for key in ('action_matches','target_matches','mapping_validations','action_rows','target_rows'):
        assert migrated['mapping'][key][:len(mapping[key])] == mapping[key]


def test_unverified_action_and_numeric_target_survive_pause_and_workbook(tmp_path, monkeypatch):
    from openpyxl import load_workbook
    from policy_mapping_v2.core.schemas import CandidateType, ErrorCode, PolicyActionRow

    fixture = load_fixture('test_policy_export_integration')
    replies = load_fixture('test_live_failure_repairs')
    original = fixture.scripted_output
    paths = fixture.synthetic_sources(tmp_path/'sources')[:1]

    def scripted(request):
        name = request['text']['format']['name']
        if name.startswith(('SingleActionMatching_', 'SingleTargetMatching_')):
            candidate, options = request_candidates({'logical': request})[0]
            return replies.single_response(candidate, options, name.startswith('SingleTargetMatching_'))
        assert name not in {'ExclusionReview', 'PositionVote'}
        result = original(request)
        if name == 'MappingValidationOutput':
            for decision in result.decisions:
                if decision.candidate_type == CandidateType.ACTION:
                    decision.error_codes = [ErrorCode.WRONG_INSTRUMENT]
                    decision.failed_gates = ['G6']
        return result

    monkeypatch.setattr(fixture, 'scripted_output', scripted)
    run = create_run(paths, 'Synthetic Country', settings={'profile': LATEST_PROFILE, 'policy_page_workers': 1},
                     output_root=tmp_path/'runs')
    recorder = fixture._recorder()
    factory = fixture.offline_factory(recorder)
    before = execute_run(run, {'openai': fixture.OFFLINE_KEY}, stop_after='mapping', client_factory=factory)
    mapping = read_json(before['stages']['mapping']['output_path'])['documents'][0]['mapping']
    assert mapping['action_rows'][0]['instrument_type'] == 'Unverified'
    assert mapping['extraction']['actions'][0]['instrument_type'] == 'Data system'
    with pytest.raises(ValueError):
        PolicyActionRow.model_validate(mapping['action_rows'][0])

    after = execute_run(run, {'openai': fixture.OFFLINE_KEY}, stages=['closure', 'export'], client_factory=factory)
    assert after['stages']['closure']['status'] == after['stages']['export']['status'] == 'completed'
    report = read_json(after['stages']['export']['output_path'])
    assert report['complete_export']
    workbook = load_workbook(report['artifacts']['workbook'], read_only=True)
    try:
        assert workbook.sheetnames == ['Policy Actions', 'Policy Targets']
        headers, action = workbook['Policy Actions'].values
        assert dict(zip(headers, action))['instrument_type'] == 'Unverified'
        headers, raw_target = workbook['Policy Targets'].values
        target = dict(zip(headers, raw_target))
        assert (target['target_numeric_value'], target['units'], target['by_when']) == (30, 'percent', '2030')
    finally:
        workbook.close()


def test_discovery_inventory_retains_all_candidates_with_only_relevant_full_quotes():
    rows = [dict(candidate_id='A1',candidate_type='policy_action',page_ids=['P1'],wording='Establish laboratories.',
                 evidence_quote='The Authority may establish laboratories.',atomic_measure='Establish laboratories',
                 source_details={},match={'roadmap_action_number':'1C'},validation={'validated_outcome':'EXCLUDE'}),
            dict(candidate_id='A2',candidate_type='policy_action',page_ids=['P8'],wording='Analyse submitted samples.',
                 evidence_quote='The analyst must analyse each submitted sample.',atomic_measure='Analyse samples',
                 source_details={},match={},validation={})]
    untouched = deepcopy(rows)
    from types import SimpleNamespace
    inventory = DiscoveryInventory(rows).for_chunk(SimpleNamespace(primary_unit_ids=['P1'],context_unit_ids=[]))
    assert inventory[0]['candidate_count'] == 2 and len(inventory) == 2
    assert [row[0] for row in inventory[0]['rows']] == ['A1','A2']
    assert 'match' not in inventory[1] and 'validation' not in inventory[1]
    assert inventory[1]['evidence_quote'] == rows[0]['evidence_quote']
    assert rows == untouched


def test_zero_row_follow_up_reuses_only_confirmed_batches():
    from types import SimpleNamespace
    from policy_mapping_v2.core.document_processing.chunking import DocumentChunk
    from policy_mapping_v2.core.document_processing.readers import DocumentUnit
    from policy_mapping_v2.core.orchestrator import DocumentRuntime
    from policy_mapping_v2.workflow.bridge import WorkflowPipeline
    from policy_mapping_v2.core.schemas import ZeroRowChallengeOutput

    units = [DocumentUnit(f'D001-P{page:05d}', f'PDF p. {page}', 'Synthetic text.', page)
             for page in range(1, 4)]
    chunks = [DocumentChunk(f'D001-C{page}', 'D001', [unit], [], [])
              for page, unit in enumerate(units, 1)]
    record = SimpleNamespace(source_id='D001', country='Synthetic Country', exact_uploaded_filename='synthetic.pdf')
    runtime = DocumentRuntime(record, None, None, None, chunks, {unit.unit_id: unit for unit in units})
    seen, events = [], []
    pipeline = object.__new__(WorkflowPipeline)
    pipeline._workflow_context = {}
    pipeline._zero_row_confirmed_pages = set()
    pipeline._audit = lambda: SimpleNamespace(log_event=lambda **values: events.append(values))

    def challenge(*, chunk, **kwargs):
        seen.append(chunk.chunk_id)
        first = len(seen) <= len(chunks)
        has_new_candidate = first and chunk is chunks[1]
        return ZeroRowChallengeOutput(completion={
            'chunk_id': chunk.chunk_id, 'assigned_page_ids': chunk.primary_unit_ids,
            'processed_page_ids': chunk.primary_unit_ids, 'failed_or_unresolved_page_ids': [],
            'completion_status': 'COMPLETE'},
            challenge_complete=True, zero_row_closeable=not (first and chunk is chunks[2]),
            audit_explanation='Reviewed exact assigned pages.', missed_actions=[ExtractedPolicyActionDraft(
                domain='Data', policy_action='Publish synthetic measurements.', instrument_type='Regulation',
                evidence_quote='Synthetic text.', page_or_section='PDF p. 2',
                source_unit_ids=chunk.primary_unit_ids, atomic_measure='Publish measurements')]
                if has_new_candidate else [])

    validator = SimpleNamespace(zero_row_challenge=challenge)
    for number in (1, 2):
        pipeline._run_zero_row_page_batches(runtime=runtime, validator=validator, pass_number=number, coverage_evidence={})
    assert seen == ['D001-C1', 'D001-C2', 'D001-C3', 'D001-C2', 'D001-C3']
    assert len(events) == 1 and events[0]['event_type'] == 'ZERO_ROW_COVERAGE_RETAINED'
    assert events[0]['payload']['retained_page_ids'] == ['D001-P00001']
    assert events[0]['payload']['assigned_page_ids'] == ['D001-P00002', 'D001-P00003']
    assert pipeline._zero_row_confirmed_pages == {unit.unit_id for unit in units}


def test_duplicate_filter_preserves_distinct_conditions_in_a_shared_action_label():
    original = ExtractedPolicyActionDraft(domain='Livestock', policy_action='Require inspection of feed mills.',
        instrument_type='Regulation', evidence_quote='The Authority shall inspect licensed feed mills annually.',
        page_or_section='PDF p. 3', source_unit_ids=['P3'], atomic_measure='Inspect licensed feed mills annually')
    variant = original.model_copy(update={'evidence_quote': 'The Authority shall inspect unlicensed feed mills upon a complaint.'})
    assert duplicate_candidate(variant, [original]) is None
    same = original.model_copy(update={'policy_action': 'Require inspection of feed mills', 'instrument_type': 'Data system'})
    assert duplicate_candidate(same, [original]) == original
    same = same.model_copy(update={'domain': 'Data'})
    assert duplicate_candidate(same, [original]) == original
    elsewhere = same.model_copy(update={'source_unit_ids': ['P4']})
    assert duplicate_candidate(elsewhere, [original]) is None


def test_legislative_checklist_separates_seats_from_the_appointment_safeguard():
    import json
    from policy_mapping_v2.core.document_processing.chunking import DocumentChunk
    from policy_mapping_v2.core.document_processing.readers import DocumentUnit
    from policy_mapping_v2.evidence.legislative_discovery import (
        discovery_checklist,
        with_extraction_checklist,
    )

    # A continuation can lose its board heading and split letters in OCR.
    before = DocumentUnit('D001-P00040', 'PDF p. 40', '44. ( 1) The Counci l shal l consist of -\n'
        '(e) one veterinary surgeon nominated by registered professionals;', 40)
    producers = 'one person nominated by a producer association'
    processors = 'one person nominated by a private sector processors association'
    safeguard = 'observe the principles of gender and regional balance in appointments'
    page_text = (f'( f) {producers};\n(g) {processors};\n'
                 f'The appointing authority shall appoint members as follows:\n(a) {safeguard}.\n'
                 '45. The Council shall perform the duty mentioned below.\n(a) publish a quarterly compliance report.')
    page = DocumentUnit('D001-P00041', 'PDF p. 41', page_text, 41)
    chunk = DocumentChunk('D001-C1', 'D001', [page], [before], [])
    sent = with_extraction_checklist(lambda **kw: kw['input_items'], chunk)(input_items=[])
    checklist = json.loads(sent[0]['content'][0]['text'])
    cues = checklist['assigned_source_cues']
    assert [(c['marker'], c['kind']) for c in cues] == [
        ('(f)', 'stakeholder_seat'), ('(g)', 'stakeholder_seat'),
        ('(a)', 'appointment_safeguard'), ('(a)', 'lettered_duty')]
    assert all(c['page_id'] == page.unit_id for c in cues)
    assert 'context' in checklist['scope_note'] or 'primary' in checklist['instructions']

    # Even one long quote that contains both seats only covers the mechanism
    # actually described in the candidate wording. Excluded items still count
    # as reviewed, so a change of linkage cannot become a new omission.
    ledger = [dict(candidate_id='A1', candidate_type='policy_action', page_ids=[page.unit_id],
                   wording='Reserve representation for producers on the Council.', evidence_quote=page_text,
                   validation={'validated_outcome': 'EXCLUDE'}),
              dict(candidate_id='A2', candidate_type='policy_action', page_ids=[page.unit_id],
                   wording='Require gender and regional balance in appointments.', evidence_quote=safeguard)]
    header, *rows = DiscoveryInventory(ledger, legislative_checklist=True).for_chunk(chunk)
    pending = header['legislative_discovery_checklist']['assigned_source_cues']
    assert [cue['marker'] for cue in pending] == ['(g)', '(a)']
    assert all(cue['same_page_action_ids'] == ['A1', 'A2'] for cue in pending)
    assert all('validation' not in row for row in rows)
    assert discovery_checklist(DocumentChunk('D001-C2','D001', [], [before], [page])) is None


def test_legislative_checklist_respects_frozen_profile_version():
    from types import SimpleNamespace
    from policy_mapping_v2.workflow.bridge import WorkflowPipeline
    from policy_mapping_v2.evidence.legislative_context import PROPOSED_BILL
    from policy_mapping_v2.evidence.legislative_discovery import VERSION

    pipeline = SimpleNamespace(_automatic_review=True, agent_factory=SimpleNamespace(profile={}))
    runtime = SimpleNamespace(record=SimpleNamespace(legal_status=PROPOSED_BILL))
    assert not WorkflowPipeline._legislative_discovery_enabled(pipeline, runtime)
    pipeline.agent_factory.profile['legislative_discovery_version'] = VERSION
    assert WorkflowPipeline._legislative_discovery_enabled(pipeline, runtime)
    runtime.record.legal_status = ''
    assert not WorkflowPipeline._legislative_discovery_enabled(pipeline, runtime)
