"""plan-robustness-1: failure patterns from the Kenya Vision 2030 runs of 25–26 Nov 2026.

Fixtures are real Stage 5 page text and Stage 6 decisions from those runs
(docs/validation/kenya-vision-2030-review-2026-11-26/failure-analysis-2026-11-26.md).
"""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from policy_mapping_v2.core.schemas import (
    ActionMatchDecision, ErrorCode, MappingValidationDecision, MatchOutcome, PolicyActionCandidate,
    PolicyTargetCandidate, ReviewDecision, TargetContext, TargetMatchDecision,
)
from policy_mapping_v2.matching import plan_robustness as pr
from policy_mapping_v2.matching import recall_balance as rb


FIXTURES = Path(__file__).parent / 'fixtures'
PAGES = json.loads((FIXTURES / 'kenya_vision_2030_plan_pages.json').read_text(encoding='utf-8'))
DECISIONS = json.loads((FIXTURES / 'kenya_vision_2030_stage6_decisions.json').read_text(encoding='utf-8'))


@pytest.fixture(scope='module')
def catalog():
    from policy_mapping_v2.rules.profiles import load_profile
    return {row['roadmap_action_number']: row for row in load_profile('contextual_v2_8_recall_balance')['roadmap']}


def load(row):
    data = row['candidate']
    target = 'target_description' in data
    candidate = (PolicyTargetCandidate if target else PolicyActionCandidate).model_validate(data)
    match = (TargetMatchDecision if target else ActionMatchDecision).model_validate(row['match']) if row['match'] else None
    return candidate, match, MappingValidationDecision.model_validate(row['validation'])


class Log:
    def __init__(self):
        self.events = []

    def log_event(self, **kwargs):
        self.events.append(kwargs)


# --- P4: quote completion -----------------------------------------------------------------------------

@pytest.mark.parametrize('page,quote,expected_start,expected_end', [
    # Governing words of a coordinated list ("The policy will facilitate …") reach the matcher.
    ('D001-P00013', 'the computerisation of land registries', 'The policy will facilitate', 'land disputes.'),
    # A bulleted flagship item takes its adjacent lead-in, which carries the deadline.
    ('D001-P00018', 'Building of at least 10', 'The flagship projects for 2012 are:', 'Athi River).'),
    ('D001-P00022', 'Construct 2 multi-purpose dams', 'The flagship projects for 2012 are to:', 'Nzoia and Nyando;'),
    # A later item stands alone: a quote never takes in another list item.
    ('D001-P00023', 'This calls for rehabilitating of the 5 water towers', 'The Water Catchment Management Initiative',
     'Mt. Elgon);'),
    ('D001-P00017', 'Development of an Agriculture Land Use Master Plan.', 'Development of an Agriculture', 'Master Plan.'),
    ('D001-P00023', 'the commissioning of public-private partnerships (PPPs)', 'and the commissioning', 'delivery.'),
    # The first inline item keeps its introduction.
    ('D001-P00023', 'to increase forest cover from less than 3% at present to 4%', 'The goals for 2012 are:', 'to 4%;'),
    ('D001-P00017', 'transforming key institutions in agriculture', 'Specific strategies will involve', 'agricultural growth;'),
])
def test_quotes_complete_to_sentence_item_and_lead_in(page, quote, expected_start, expected_end):
    text = PAGES[page]['text']
    start, end = pr.completed_span(text, quote)
    completed = text[start:end]
    assert completed.startswith(expected_start) and completed.endswith(expected_end)
    assert len(completed) <= pr.MAX_QUOTE_CHARACTERS


def test_absent_or_repeated_quote_is_left_alone():
    text = PAGES['D001-P00013']['text']
    assert pr.completed_span(text, 'a sentence that is not on this page at all') is None
    assert pr.completed_span(text + '\n\n' + text, 'the computerisation of land registries') is None


def test_completion_never_crosses_into_a_heading_line():
    # Native single-newline text (test_policy_export_integration): the quote is already the whole line.
    text = ('SYNTHETIC TEST DATA. Not an official policy.\nSynthetic Emissions Measurement Plan\n'
            '2026; Synthetic Ministry\nThe Ministry shall establish farm-level emissions measurement.\n'
            'Increase measurement coverage to 30 percent by 2030.')
    for quote in ('The Ministry shall establish farm-level emissions measurement.', 'establish farm-level emissions'):
        start, end = pr.completed_span(text, quote)
        assert text[start:end] == 'The Ministry shall establish farm-level emissions measurement.'


def runtime_for(*pages, legal_status=''):
    units = {page: SimpleNamespace(unit_id=page, text=PAGES[page]['text'], layout_sensitive=PAGES[page]['layout_sensitive'],
                                   metadata=dict(PAGES[page]['metadata'])) for page in pages}
    return SimpleNamespace(unit_lookup=units, record=SimpleNamespace(source_id='D001', legal_status=legal_status))


def test_complete_quotes_rewrites_verbatim_and_logs():
    candidate = SimpleNamespace(candidate_id='D001-A00016', source_unit_ids=['D001-P00013'],
                                evidence_quote='the computerisation of land registries')
    table = SimpleNamespace(candidate_id='D001-A00099', source_unit_ids=['D001-P00013'],
                            evidence_quote='the computerisation of land registries')
    runtime = runtime_for('D001-P00013')
    log = Log()
    assert pr.complete_quotes(runtime, [candidate], log) == ['D001-A00016']
    assert candidate.evidence_quote.startswith('The policy will facilitate')
    assert log.events[0]['event_type'] == 'PLAN_QUOTE_COMPLETED'
    runtime.unit_lookup['D001-P00013'].metadata['table_image_primary'] = 'true'
    assert pr.complete_quotes(runtime, [table], log) == []


def test_less_than_baseline_becomes_a_qualifier():
    target = SimpleNamespace(candidate_id='D001-T00051', source_unit_ids=['D001-P00023'], baseline_value=3.0,
        target_context=TargetContext.RELATIVE_INCREASE_BASELINE, audit_notes='',
        evidence_quote='The goals for 2012 are: (i) to increase forest cover from less than 3% at present to 4%;',
        model_dump=lambda mode=None: {})
    exact = SimpleNamespace(candidate_id='D001-T00010', source_unit_ids=['D001-P00022'], baseline_value=140000.0,
        target_context=TargetContext.ABSOLUTE_INCREASE_BASELINE, audit_notes='',
        evidence_quote='the area under irrigation and drainage will increase from 140,000 to 300,000 hectares',
        model_dump=lambda mode=None: {})
    changed = pr.normalize_baseline_qualifiers(runtime_for('D001-P00023'), [target, exact], Log())
    assert changed == ['D001-T00051']
    assert target.baseline_value is None and target.target_context == TargetContext.ABSOLUTE_INCREASE_TARGET
    assert 'less than 3' in target.audit_notes
    assert exact.baseline_value == 140000.0


def test_a_million_is_written_with_digits():
    from policy_mapping_v2.workflow.response_normalization import normalize_number_words
    node = {'target_description': 'Utilise currently uncultivated land',
            'target': 'Utilise a million hectares of currently uncultivated land', 'target_numeric_value': 1000000}
    changes = []
    normalize_number_words(node, changes)
    assert node['target'] == 'Utilise 1 million hectares of currently uncultivated land' and changes


# --- P4: a correctable field defect never excludes a correct linkage -----------------------------------

@pytest.mark.parametrize('row', DECISIONS['field_defect'], ids=lambda r: r['candidate']['candidate_id'])
def test_field_only_exclusions_are_recognised(row):
    _, match, decision = load(row)
    assert pr.field_only_exclusion(decision, match)


@pytest.mark.parametrize('row', DECISIONS['roadmap_fit'], ids=lambda r: r['candidate']['candidate_id'])
def test_roadmap_fit_exclusions_are_not_field_defects(row):
    _, match, decision = load(row)
    assert not pr.field_only_exclusion(decision, match)


def test_quote_of_a_different_measure_is_not_a_field_defect():
    decision = MappingValidationDecision(candidate_id='D002-A00039', candidate_type='policy_action', decision='REJECT',
        validated_outcome='EXCLUDE', error_codes=['INCOMPLETE_EVIDENCE'],
        failed_gates=['G7 (evidence supports a different measure)', 'G10 (object)'],
        explanation='The row describes conserving wildlife corridors, but its evidence quote is the separate Water '
                    'Catchment Management Initiative commitment. Correcting the evidence quote would require a '
                    'source-field change.')
    _, match, _ = load(DECISIONS['field_defect'][0])
    decision = decision.model_copy(update={'candidate_id': match.candidate_id})
    assert not pr.field_only_exclusion(decision, match)


def test_memorandum_evidence_is_not_a_field_defect():
    decision = MappingValidationDecision(candidate_id='D001-A00311', candidate_type='policy_action', decision='REJECT',
        validated_outcome='EXCLUDE', error_codes=['INCOMPLETE_EVIDENCE'],
        explanation='The supplied provenance identifies the page as an explanatory memorandum. The controlling Bill '
                    'provision is not supplied. Reroute for operative-provision evidence.')
    _, match, _ = load(DECISIONS['field_defect'][0])
    assert not pr.field_only_exclusion(decision.model_copy(update={'candidate_id': match.candidate_id}), match)


def test_agent5_named_linkage_is_used(catalog):
    _, match, decision = load(DECISIONS['field_defect'][0])
    towers = decision.model_copy(update={'explanation': 'The strongest potential linkage is 6F: the controlling '
        '"Water Catchment Management Initiative" governs rehabilitation. The assigned quote omits the controlling '
        'heading; reject because approval requires a longer exact evidence quote.'})
    assert pr.suggested_code(towers, match, catalog) == '6F'
    assert pr.suggested_code(decision, match, catalog) == match.roadmap_action_number


# --- P3: expected results of adopted interventions are targets (user ruling) ---------------------------

def test_expected_result_targets_are_retained():
    candidate, match, decision = load(DECISIONS['expected_result'][0])
    assert pr.expected_result_exclusion(decision, match, candidate)
    scenario = candidate.model_copy(update={'evidence_quote': 'Under the baseline scenario, output is projected to '
                                                              'generate a 4% increase in yields.'})
    assert not pr.expected_result_exclusion(decision, match, scenario)


# --- P7: final agrifood-nexus gate ---------------------------------------------------------------------

@pytest.mark.parametrize('row', DECISIONS['breach'], ids=lambda r: r['candidate']['candidate_id'])
def test_general_public_services_are_gated(row, catalog):
    candidate, _, decision = load(row)
    after, reason = pr.gate_decision(decision, candidate.model_dump(mode='json'), catalog)
    assert reason and after.validated_outcome == MatchOutcome.EXCLUDE
    assert ErrorCode.MISSING_QUALIFIER in after.error_codes


@pytest.mark.parametrize('row', DECISIONS['keep'], ids=lambda r: r['candidate']['candidate_id'])
def test_benchmark_measures_pass_the_gate(row, catalog):
    candidate, _, decision = load(row)
    after, reason = pr.gate_decision(decision, candidate.model_dump(mode='json'), catalog)
    assert reason is None and after is decision


def item(text):
    return {'policy_action': text, 'evidence_quote': text, 'policy_document': 'Vision 2030'}


@pytest.mark.parametrize('code,text', [
    ('6O', 'Rehabilitate and expand urban water supply and sanitation in specified satellite towns.'),
    ('6O', 'Rehabilitate and expand the Mzima pipeline to supply water to coastal towns.'),
    ('6O', 'Construct water and sanitation facilities to support industries and a growing urban population.'),
    ('9J', 'Introduce credit referencing.'),
    ('9A', 'Strengthen laws on non-discrimination to promote inclusion of women in electoral processes.'),
    ('8R', 'Develop geothermal, coal and renewable energy sources and regional interconnection.'),
])
def test_gate_rejects_general_sector_measures(code, text, catalog):
    assert pr.nexus_failure(code, item(text), catalog)


@pytest.mark.parametrize('code,text', [
    ('6O', 'Construct medium-sized dams to supply water for domestic, livestock and irrigation use.'),
    ('6O', 'Conserve water sources and develop new ways of harvesting and using rain and underground water.'),
    ('6O', 'Rehabilitate the five water towers.'),
    ('1J', 'Plan and implement livestock processing facilities.'),
    ('9A', 'Minimise vulnerabilities through prohibition of retrogressive practices, including female genital '
           'mutilation and child labour.'),
    ('9J', 'Institutionalize the Women Enterprise Fund and increase its overall amounts.'),
    ('9B', 'A specific Action is not gated: provide anything.'),
])
def test_gate_keeps_agrifood_measures(code, text, catalog):
    assert pr.nexus_failure(code, item(text), catalog) is None


def test_sector_law_title_supplies_the_link(catalog):
    measure = {**item('Encourage public access to information and data.'), 'policy_document': 'The Livestock Bill, 2024'}
    assert pr.nexus_failure('0L', measure, catalog) is None


def test_second_linkage_is_promoted_when_only_the_first_fails(catalog):
    _, _, decision = load(DECISIONS['keep'][7])  # irrigable areas, 6O
    dual = decision.model_copy(update={'roadmap_action_number': '9J', 'second_roadmap_action_number': '6O'})
    after, reason = pr.gate_decision(dual, item('Develop irrigable areas in arid lands for crops.'), catalog)
    assert reason is None or after.roadmap_action_number == '6O'


def test_existing_scope_gate_examples_agree(catalog):
    for text in ('Rehabilitate or build one youth empowerment centre in each constituency.',
                 'Scale up training for people with disabilities and special needs.',
                 'Simplify business registration and trade licensing to create a more enabling business environment.'):
        assert rb.scope_failure('9O', item(text)) and pr.nexus_failure('9O', item(text), catalog)
    for text in ('Increase the volumes of specific devolved funds allocated to local communities',
                 'Establish a consolidated social protection fund.'):
        assert pr.nexus_failure('9O', item(text), catalog) is None


# --- P6: both range endpoints rejected for representation ----------------------------------------------

def test_both_rejected_endpoints_are_restored():
    rows = DECISIONS['range']
    loaded = [load(row) for row in rows]
    proof = SimpleNamespace(excerpt='1,000-1,500 Producer Business Groups')
    pairs = [[(loaded[0][0], proof), (loaded[1][0], proof)]]
    decisions = {c.candidate_id: v for c, _, v in loaded}
    matches = {c.candidate_id: m for c, m, _ in loaded}
    restored = pr.rescue_range_pairs(pairs, decisions, matches)
    assert set(restored) == set(decisions)
    assert {d.roadmap_action_number for d in restored.values()} == {'3L'}
    assert all(d.validated_outcome != MatchOutcome.EXCLUDE and not d.error_codes for d in restored.values())
    wrong = {cid: d.model_copy(update={'error_codes': [ErrorCode.WRONG_OBJECT]}) for cid, d in decisions.items()}
    assert pr.rescue_range_pairs(pairs, wrong, matches) == {}


# --- finalize_mapping end to end -----------------------------------------------------------------------

def test_finalize_mapping_rebuilds_rows(catalog):
    from policy_mapping_v2.core.orchestrator import DocumentMappingResult
    groups = DECISIONS['field_defect'][:1] + DECISIONS['breach'][:1] + DECISIONS['keep'][:2]
    loaded = [load(row) for row in groups]
    actions = [c for c, _, _ in loaded if isinstance(c, PolicyActionCandidate)]
    extraction = SimpleNamespace(actions=actions, targets=[], target_origin_pages={},
        runtime=SimpleNamespace(record=SimpleNamespace(source_id='D001', country='Kenya')))
    mapping = DocumentMappingResult(extraction=extraction, action_matches=[m for _, m, _ in loaded],
                                    mapping_validations=[v for _, _, v in loaded])
    log = Log()
    pipeline = SimpleNamespace(_workflow_context={'roadmap_snapshot': list(catalog.values()), 'workflow_stage': 'mapping'},
                               _audit=lambda: log, _target_ranges=False)
    result = pr.finalize_mapping(pipeline, mapping)
    final = {v.candidate_id: v for v in result.mapping_validations}
    restored = final[loaded[0][0].candidate_id]
    assert restored.validated_outcome != MatchOutcome.EXCLUDE and restored.roadmap_action_number == '0H'
    assert final[loaded[1][0].candidate_id].validated_outcome == MatchOutcome.EXCLUDE
    exported = {row.policy_action for row in result.action_rows}
    assert loaded[0][0].policy_action in exported and loaded[1][0].policy_action not in exported
    assert {e['event_type'] for e in log.events} >= {'FIELD_ONLY_EXCLUSION_REVERSED', 'FINAL_NEXUS_GATE_APPLIED',
                                                     'PLAN_ROBUSTNESS_FINALIZED'}


# --- prompts and profile --------------------------------------------------------------------------------

def test_profile_freezes_rules_and_version():
    from policy_mapping_v2.rules.profiles import load_profile
    profile = load_profile('contextual_v2_8_recall_balance')
    assert profile['plan_robustness_version'] == pr.VERSION and profile['rules_version'].endswith('+plan-robustness-1')
    assert 'Burden of proof' in profile['instructions']['mapping_validation']
    assert 'Expected results are targets' in profile['instructions']['target_extraction']
    assert 'matching/plan_robustness.py' in profile['files'] and 'evidence/plan_coverage.py' in profile['files']
    older = {'agent_factory': SimpleNamespace(profile={'plan_robustness_version': None})}
    assert not pr.enabled(older) and pr.enabled({'agent_factory': SimpleNamespace(profile=profile)})


# --- P1: plan coverage aids ------------------------------------------------------------------------------

def unit(page_id, number, text):
    return SimpleNamespace(unit_id=page_id, page_number=number, text=text, char_count=len(text))


def test_plan_chunks_split_to_three_pages():
    from policy_mapping_v2.core.document_processing.chunking import DocumentChunk
    from policy_mapping_v2.evidence.plan_coverage import split_plan_chunks
    units = [unit(f'D001-P{n:05d}', n, 'x' * 3000) for n in range(1, 9)]
    runtime = SimpleNamespace(snapshot=SimpleNamespace(units=units), record=SimpleNamespace(source_id='D001'),
        chunks=[DocumentChunk('D001-C0001', 'D001', units[:6], [], units[6:7]),
                DocumentChunk('D001-C0002', 'D001', units[6:], units[5:6], [])])
    assert split_plan_chunks(runtime)
    assert [len(chunk.primary_units) for chunk in runtime.chunks] == [3, 3, 2]
    assert [chunk.chunk_id for chunk in runtime.chunks] == ['D001-C0001', 'D001-C0002', 'D001-C0003']
    assert runtime.chunks[1].context_before[0].unit_id == 'D001-P00003'
    assert [u.unit_id for chunk in runtime.chunks for u in chunk.primary_units] == [u.unit_id for u in units]
    assert not split_plan_chunks(runtime)


def chunk_for(*pages):
    from policy_mapping_v2.core.document_processing.chunking import DocumentChunk
    units = [unit(page, int(page[-5:]), PAGES[page]['text']) for page in pages]
    return DocumentChunk('D001-C0001', 'D001', units, [], [])


def test_cues_list_flagship_items_and_commitments():
    from policy_mapping_v2.evidence.plan_coverage import source_cues
    cues = source_cues(chunk_for('D001-P00018', 'D001-P00022'))
    texts = [cue['source_cue'] for cue in cues]
    assert any(text.startswith("Building of at least 10 'Tier 1' retail markets") for text in texts)
    assert any('Construct 22 medium-sized multi-purpose dams' in text for text in texts)
    assert any(cue['kind'] == 'commitment_sentence' for cue in cues)
    targets = source_cues(chunk_for('D001-P00018'), kind='target')
    assert targets and all(any(ch.isdigit() for ch in cue['source_cue']) or 'million' in cue['source_cue']
                           for cue in targets)


def test_omission_checklist_lists_uncovered_cues_and_unpaired_delivery_targets():
    from policy_mapping_v2.evidence.plan_coverage import plan_checklist
    chunk = chunk_for('D001-P00018')
    ledger = [
        {'candidate_id': 'D001-A00039', 'candidate_type': 'policy_action', 'page_ids': ['D001-P00018'],
         'wording': 'Establish Producer Business Groups to feed large wholesale hubs principally in rural areas.',
         'evidence_quote': 'At producer level, the plan aims to establish "Producer Business Groups" (PBGs), which '
                           'will in turn feed large wholesale hubs principally in rural areas.'},
        {'candidate_id': 'D001-T00021', 'candidate_type': 'policy_target', 'page_ids': ['D001-P00018'],
         'wording': 'Build Tier 1 retail markets: Build at least 10 Tier 1 retail markets',
         'evidence_quote': "Building of at least 10 'Tier 1' retail markets (starting with a pilot project in Athi River)."},
    ]
    checklist = plan_checklist(chunk, ledger=ledger)
    kinds = {cue['kind'] for cue in checklist['assigned_source_cues']}
    assert 'quantified_delivery_without_action' in kinds
    assert not any('Producer Business Groups" (PBGs), which will in turn' in cue['source_cue']
                   for cue in checklist['assigned_source_cues'] if cue['kind'] != 'quantified_delivery_without_action')
    paired = [*ledger, {'candidate_id': 'D001-A00042', 'candidate_type': 'policy_action', 'page_ids': ['D001-P00018'],
                        'wording': 'Build at least 10 Tier 1 retail markets.', 'evidence_quote': 'Building of at least 10'}]
    assert 'quantified_delivery_without_action' not in {
        cue['kind'] for cue in plan_checklist(chunk, ledger=paired)['assigned_source_cues']}


def test_extraction_checklist_is_appended_as_a_message():
    from policy_mapping_v2.evidence.plan_coverage import with_plan_checklist
    calls = []
    checked = with_plan_checklist(lambda **request: calls.append(request), chunk_for('D001-P00022'))
    checked(input_items=['page'], output_model=None)
    assert calls[0]['input_items'][0] == 'page' and 'plan-robustness-1' in calls[0]['input_items'][1]['content'][0]['text']


def test_omission_inventory_carries_the_plan_checklist():
    from policy_mapping_v2.closure.omission_additions import DiscoveryInventory
    rows = [{'candidate_id': 'D001-T00021', 'candidate_type': 'policy_target', 'page_ids': ['D001-P00018'],
             'atomic_measure': 'x', 'wording': 'Build Tier 1 retail markets: at least 10',
             'evidence_quote': 'Building of at least 10', 'source_details': {}}]
    header = DiscoveryInventory(rows, plan_checklist=True).for_chunk(chunk_for('D001-P00018'))[0]
    assert header['plan_commitment_checklist']['assigned_source_cues']
    assert 'plan_commitment_checklist' not in DiscoveryInventory(rows).for_chunk(chunk_for('D001-P00018'))[0]


# --- process: stale loaded code ---------------------------------------------------------------------------

def test_stale_loaded_module_blocks_new_runs(monkeypatch):
    from policy_mapping_v2.workflow import code_freshness
    module = Path(pr.__file__).resolve()
    monkeypatch.setitem(code_freshness.STARTUP, str(module), module.stat().st_mtime_ns - 1)
    assert 'policy_mapping_v2.matching.plan_robustness' in code_freshness.stale_modules()
    with pytest.raises(ValueError, match='launch it again'):
        code_freshness.require_fresh_code()
    monkeypatch.setitem(code_freshness.STARTUP, str(module), module.stat().st_mtime_ns)
    assert 'policy_mapping_v2.matching.plan_robustness' not in code_freshness.stale_modules()
