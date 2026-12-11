"""Replay saved matching inputs against the original PDF, without model calls.

Run from the project root with POLICY_WORKFLOW_VERSION=v2.0 and the workflow
Python environment. --run points to an existing completed workflow directory.
Only --report is written; historical inputs and results remain unchanged.
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import statistics
import sys
from types import SimpleNamespace

PROJECT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(PROJECT))

from policy_mapping_v2.core.deterministic_validator import evidence_is_verbatim, validate_candidate_source
from policy_mapping_v2.matching.automatic_review import _from_match, position
from policy_mapping_v2.workflow.bridge import WorkflowPipeline, load_extraction, load_mapping, load_runtime
from policy_mapping_v2.matching.exclusion_recovery import plan_recovery
from policy_mapping_v2.evidence.legislative_context import bind_clause_context, clause_contexts
from policy_mapping_v2.evidence.legislative_discovery import discovery_checklist
from policy_mapping_v2.evidence.legislative_repairs import (
    prepare_mapping_evidence,
    retain_verified_locator_repairs,
)
from policy_mapping_v2.workflow.logbook import iter_journal, read_audit_payload
from policy_mapping_v2.matching.matching_v28 import DomainCriteria
from policy_mapping_v2.matching.mapping_recovery import _source_verified
from policy_mapping_v2.closure.omission_additions import DiscoveryInventory
from policy_mapping_v2.rules.profiles import LATEST_PROFILE, load_profile
from policy_mapping_v2.matching.source_corrections import SourceCorrection, verify_patch
from policy_mapping_v2.workflow.storage import atomic_record, digest, read_json


class Log:
    def __init__(self, *, collect=False):
        self.events = [] if collect else None

    def log_event(self, **event):
        if self.events is not None and event.get('event_type') != 'LEGISLATIVE_CONTEXT_BOUND':
            self.events.append(event)

    def log_candidate_transition(self, **event):
        self.log_event(**event)


def replay(run, report):
    stage = next((run/'stages/closure').glob('attempt-*/output.md'))
    saved = read_json(stage)
    mapping = load_mapping(saved['documents'][0]['mapping'])
    extraction, runtime = mapping.extraction, mapping.extraction.runtime
    source = run/'inputs/documents'/runtime.record.source_id/'source.pdf'
    runtime.snapshot.authoritative_pdf_path = source
    profile = load_profile(LATEST_PROFILE)
    old_profile = read_json(run/'profile/profile.md')
    assert digest(profile['roadmap']) == digest(old_profile['roadmap']), 'Authoritative criteria changed'
    originals = {p: digest(p.read_bytes()) for p in (stage, source, run/'profile/profile.md')}
    candidates = [*extraction.actions, *extraction.targets]
    before_candidates = [c.model_dump(mode='json') for c in candidates]
    old_contexts = deepcopy(clause_contexts(runtime, candidates))
    bind_clause_context(runtime, candidates, Log())
    contexts = clause_contexts(runtime, candidates)
    criteria = DomainCriteria(profile['roadmap'])
    sizes, payload = [], []
    matches = {m.candidate_id:m for m in [*mapping.action_matches, *mapping.target_matches]}
    for candidate in candidates:
        evidence = contexts.get(candidate.candidate_id, {})
        text = evidence.get('activity') or getattr(candidate, 'policy_action',
                                                  getattr(candidate, 'target_description', ''))
        options = criteria.options(candidate_text=text, candidate_domain=candidate.domain.value,
                                   preferred_action_numbers=evidence.get('comparison_action_numbers', ()))
        sizes.append(len(options))
        item = {**candidate.model_dump(mode='json'), 'candidate_type':
            'policy_action' if hasattr(candidate, 'policy_action') else 'policy_target',
            'initial_match_decision':matches[candidate.candidate_id].model_dump(mode='json'),
            'roadmap_options':options}
        if evidence:
            item['source_clause_context'] = evidence
            item['exclusion_recovery_evidence'] = {'prior_source_context':old_contexts.get(candidate.candidate_id, {})}
        payload.append(item)
    by_id = {p['candidate_id']:p for p in payload}
    board = by_id['D001-A00291']
    assert '9O' in {r['roadmap_action_number'] for r in board['roadmap_options']}
    genetics = by_id['D001-A00105']['source_clause_context']
    assert genetics['clause'] == '52(d)'
    assert [z['page_id'] for z in genetics['related_provision']['excerpts']] == ['D001-P00045','D001-P00046']
    assert genetics['controlling_provisions'] and genetics['institution_heading']
    assert 'not_automatic_outcomes' in genetics['related_provision']['role']
    verified = {c.candidate_id for c in candidates if not validate_candidate_source(c, runtime.unit_lookup)}
    plan = plan_recovery(payload, mapping.mapping_validations, source_id=runtime.record.source_id,
        verified_source_ids=verified, extraction_decisions=extraction.extraction_decisions,
        source_pdf_sha256=runtime.record.authoritative_pdf_sha256)
    assert len(plan.tickets) <= 12
    assert before_candidates == [c.model_dump(mode='json') for c in candidates]
    assert all(digest(p.read_bytes()) == value for p,value in originals.items())
    sorted_sizes = sorted(sizes)
    data = {'source_run':run.name, 'source_pdf_sha256':runtime.record.authoritative_pdf_sha256,
        'paid_requests':0, 'models_rerun':False, 'candidate_count':len(candidates),
        'criteria_unchanged':True, 'historical_files_unchanged':True, 'candidate_fields_unchanged':True,
        'options':{'median':statistics.median(sizes), 'mean':round(statistics.mean(sizes),2),
            'p95':sorted_sizes[int(.95*(len(sizes)-1))], 'maximum':max(sizes)},
        'marketing_board_options':[r['roadmap_action_number'] for r in board['roadmap_options']],
        'genetics_context':genetics, 'focused_recovery_plan':{
            'eligible_count':plan.eligible_count,
            'tickets':[{'candidate_id':t.candidate_id, 'triggers':t.triggers, 'fingerprint':t.fingerprint}
                       for t in plan.tickets], 'diagnostics':plan.diagnostics,
            'deferred_candidate_ids':plan.deferred_candidate_ids},
        'limitation':'Tests input preparation and recovery selection, not fresh model judgments or an accuracy percentage.'}
    body = f'''# Saved Livestock Bill gap replay

Replayed **{len(candidates)} saved candidates** against the unchanged original PDF and the same 129 Roadmap criteria.
New API requests: **0**. Historical run files and source candidate fields remain unchanged.

- The Marketing Board representation candidate now receives **9O** and its complete specific family, alongside Livestock options.
- The genotyping candidate is bound to actual **§52(d)**, with its related provision across PDF pages **45–46** and explicitly labelled Act-wide principles. Sibling functions do not automatically establish its outcome.
- Supplied option counts: median **{statistics.median(sizes):g}**, p95 **{data['options']['p95']}**, maximum **{max(sizes)}**.
- Focused review planning selects **{len(plan.tickets)}** cases under the 12-review document limit. Planning does not approve these measures.

This local replay verifies the corrected inputs and safety checks. It does not re-score live model accuracy, semantic coverage or repeatability. Older workbooks remain historical results.
'''
    atomic_record(report, data, body=body)
    print(f"Saved replay: {len(candidates)} candidates; 9O available; original 52(d) verified; zero API calls. Report: {report}")


def replay_gap_audit(run, report):
    """Regression cases from the 24 November gap audit of the saved Livestock Bill."""
    inputs = {}

    def checkpoint(name):
        stage = next((run / 'stages' / name).glob('attempt-*/output.md'))
        inputs[stage] = digest(stage.read_bytes())
        return read_json(stage)['documents'][0]

    log = Log(collect=True)
    screening = checkpoint('actions')
    mapping = load_mapping(checkpoint('mapping')['mapping'])
    closure = load_mapping(checkpoint('closure')['mapping'])
    extraction = load_extraction(checkpoint('evidence')['extraction'])
    frozen_profile = run / 'profile/profile.md'
    profile = load_profile(LATEST_PROFILE)
    assert digest(profile['roadmap']) == digest(read_json(frozen_profile)['roadmap'])
    inputs[frozen_profile] = digest(frozen_profile.read_bytes())
    source = run / 'inputs/documents/D001/source.pdf'
    inputs[source] = digest(source.read_bytes())
    criteria = DomainCriteria(profile['roadmap'])
    payload_by_id = {}
    for saved in (mapping, closure):
        runtime = saved.extraction.runtime
        runtime.snapshot.authoritative_pdf_path = source
        candidates = [*saved.extraction.actions, *saved.extraction.targets]
        bind_clause_context(runtime, candidates, log)
        contexts = clause_contexts(runtime, candidates)
        matches = {m.candidate_id: m for m in [*saved.action_matches, *saved.target_matches]}
        payload = []
        for candidate in candidates:
            candidate_id = candidate.candidate_id
            if candidate_id not in matches:
                continue
            context = contexts.get(candidate_id, {})
            action = hasattr(candidate, 'policy_action')
            wording = candidate.policy_action if action else candidate.target_description
            options = criteria.options(candidate_text=context.get('activity') or wording,
                candidate_domain=candidate.domain.value, preferred_action_numbers=context.get('comparison_action_numbers', ()))
            item = {**candidate.model_dump(mode='json'), 'candidate_type': 'policy_action' if action else 'policy_target',
                    'initial_match_decision': matches[candidate_id].model_dump(mode='json'),
                    'roadmap_options': options, 'source_clause_context': context}
            payload.append(item)
            payload_by_id[candidate_id] = item
        if saved is mapping:
            verified = {c.candidate_id for c in candidates if not validate_candidate_source(c, runtime.unit_lookup)}
            plan = plan_recovery(payload, saved.mapping_validations, source_id=runtime.record.source_id,
                verified_source_ids=verified, extraction_decisions=saved.extraction.extraction_decisions,
                source_pdf_sha256=runtime.record.authoritative_pdf_sha256)
    routes = {'D001-A00022': ['6O'], 'D001-A00127': ['1C', '1J'], 'D001-A00143': ['1A'],
              'D001-A00185': ['1J'], 'D001-A00207': ['1J', '9O'], 'D001-A00322': ['9N'],
              'D001-A00325': ['9N'], 'D001-A00378': ['9O']}
    catalog = {row['roadmap_action_number']: row for row in profile['roadmap']}
    for candidate_id, numbers in routes.items():
        options = {row['roadmap_action_number']: row for row in payload_by_id[candidate_id]['roadmap_options']}
        assert all(options[number] == catalog[number] for number in numbers), candidate_id
    linked_provisions = {'D001-A00174': '82(1)', 'D001-A00175': '82(2)', 'D001-A00186': '93(3)'}
    for candidate_id, clause in linked_provisions.items():
        context = payload_by_id[candidate_id]['source_clause_context']
        assert (context.get('clause') or context.get('related_clause')) == clause
        assert context['operative_mechanisms']
        if context.get('context_only'):
            assert 'locator_verification' not in context
    selected = {ticket.candidate_id: ticket.triggers for ticket in plan.tickets}
    assert len(selected) <= 12
    governed_cases = ('D001-A00119', 'D001-A00143', 'D001-A00185')
    for candidate_id in governed_cases:
        assert 'GOVERNED_MECHANISM_REVIEW' in selected[candidate_id], candidate_id

    stage3_runtime = load_runtime(screening['runtime'])
    inventory = DiscoveryInventory(WorkflowPipeline._ledger_summary(mapping), legislative_checklist=True)
    stages = {'Stage 3': {}, 'Stage 7': {}}
    expected_seats = {18: {'(f)', '(g)'}, 37: {'(f)', '(g)', '(h)', '(i)'},
                      41: {'(g)', '(h)', '(i)'}, 45: {'(e)', '(i)', '(ii)', '(iii)'}}
    for chunk in stage3_runtime.chunks:
        checklists = (discovery_checklist(chunk), inventory.for_chunk(chunk)[0].get('legislative_discovery_checklist'))
        for found, checklist in zip(stages.values(), checklists):
            for cue in (checklist or {}).get('assigned_source_cues', []):
                if cue['kind'] == 'stakeholder_seat':
                    found.setdefault(cue['pdf_page_number'], set()).add(cue['marker'])
    for name, found in stages.items():
        assert all(markers <= found.get(page, set()) for page, markers in expected_seats.items()), name
        assert not set(range(1, 11)) & found.keys(), name

    extraction.runtime.snapshot.authoritative_pdf_path = source
    prepare_mapping_evidence(extraction, screening, log)
    runtime = extraction.runtime
    retain_verified_locator_repairs(runtime, extraction.actions,
        lambda: bind_clause_context(runtime, extraction.actions, log))
    repaired = {action.candidate_id: action for action in extraction.actions}
    # Rebuild the prepared cases with their real repaired quotes and contexts.
    # A successful locator repair must not remove the basis for focused review.
    contexts = clause_contexts(runtime, extraction.actions)
    prepared = []
    for candidate_id in governed_cases:
        action = repaired[candidate_id]
        context = contexts[candidate_id]
        item = {**payload_by_id[candidate_id], **action.model_dump(mode='json'), 'source_clause_context': context}
        item['roadmap_options'] = criteria.options(candidate_text=context['activity'],
            candidate_domain=action.domain.value, preferred_action_numbers=context.get('comparison_action_numbers', ()))
        prepared.append(item)
    prepared_plan = plan_recovery(prepared, mapping.mapping_validations, source_id=runtime.record.source_id,
        verified_source_ids={c for c in governed_cases if not validate_candidate_source(repaired[c], runtime.unit_lookup)},
        extraction_decisions=extraction.extraction_decisions, source_pdf_sha256=runtime.record.authoritative_pdf_sha256)
    assert {ticket.candidate_id for ticket in prepared_plan.tickets if 'GOVERNED_MECHANISM_REVIEW' in ticket.triggers} == set(governed_cases)
    assert 'data base' in repaired['D001-A00132'].evidence_quote
    assert '§18(2)' in repaired['D001-A00075'].page_or_section
    assert '§41(e)' in repaired['D001-A00119'].page_or_section
    assert '§99(2)(o)' in repaired['D001-A00207'].page_or_section
    assert any(event.get('event_type') == 'LEGISLATIVE_REJECTED_ACTION_RESTORED'
               and 'D001-A00183' in event['candidate_ids'] for event in log.events)
    splits = {event['candidate_ids'][0]: event['candidate_ids'][1:] for event in log.events
              if event.get('event_type') == 'LEGISLATIVE_COMPOSITE_SPLIT'}
    for parent in ('D001-A00048', 'D001-A00176', 'D001-A00183'):
        assert len(splits[parent]) >= 2
        assert all(not validate_candidate_source(repaired[child], extraction.runtime.unit_lookup)
                   for child in splits[parent]), parent
    for child in splits['D001-A00183']:
        assert repaired[child].source_unit_ids == ['D001-P00062']
        assert not evidence_is_verbatim(repaired[child].evidence_quote,
                                        extraction.runtime.unit_lookup['D001-P00061'].text)
    changes = {action.candidate_id: action for action in extraction.actions if action.candidate_id in
               {'D001-A00075', 'D001-A00119', 'D001-A00132', 'D001-A00207'}}
    assert all(digest(path.read_bytes()) == value for path, value in inputs.items()), 'Saved inputs changed'
    data = {'source_run': run.name, 'source_pdf_sha256': inputs[source], 'paid_requests': 0,
            'routes': routes, 'linked_provisions': linked_provisions, 'focused_reviews': selected,
            'seat_pages': {name: sorted(expected_seats.keys() & found.keys()) for name, found in stages.items()},
            'locator_results': {candidate_id: action.page_or_section for candidate_id, action in changes.items()},
            'source_events': [event for event in log.events if event.get('event_type', '').startswith('LEGISLATIVE_')]}
    body = f'''# Livestock Bill gap audit replay

Run `{run.name}`. Reused the original PDF, saved screening, evidence, matching and closure. Verified the 129 Roadmap criteria and saved inputs by hash. New API requests **0**.

- All {len(routes)} checked candidates receive the expected canonical comparison codes. Comparison does not select a code.
- Linked the statutory training-centre and feed-licensing provisions. Page ownership and the distinction between quote proof and comparison context were preserved.
- The vaccine reserve, genetics lab and feed licence enter the focused queue. The replay selected **{len(selected)}** within the 12-review limit.
- Stage 3 and Stage 7 both surface the expected seat clauses on actual PDF pages **18, 37, 41 and 45**. No seat cues were generated on pages 1–10.
- Repaired the clause references on pp. 25, 39 and 66 and the database quote on p. 42. Restored the p. 61–62 evidence and separated independently assessable duties on pp. 19 and 59.

The recorded audit package includes the tested routes, source repair events and resulting locators. It verifies preparation and recovery selection. No model judgments, final rows, accuracy percentages or repeatability rates were recomputed.
'''
    atomic_record(report, data, body=body)
    print(f'Gap audit replay passed; zero API calls. Report: {report}')


def replay_mapping_safeguards(run, report):
    """Replay the latest audit cases, using prior outputs as test inputs only."""
    inputs = {}

    def read(path):
        inputs[path] = digest(path.read_bytes())
        return read_json(path)

    def checkpoint(name):
        return read(next((run / 'stages' / name).glob('attempt-*/output.md')))['documents'][0]

    profile = load_profile(LATEST_PROFILE)
    assert digest(profile['roadmap']) == digest(read(run / 'profile/profile.md')['roadmap'])
    log = Log(collect=True)
    prior = load_mapping(checkpoint('mapping')['mapping'])
    extraction = load_extraction(checkpoint('evidence')['extraction'])
    screening = checkpoint('actions')
    source = run / 'inputs/documents/D001/source.pdf'
    inputs[source] = digest(source.read_bytes())
    prior.extraction.runtime.snapshot.authoritative_pdf_path = source
    extraction.runtime.snapshot.authoritative_pdf_path = source

    # This is the actual, previously refused structured Agent 5 correction.
    seats = next(a for a in prior.extraction.actions if a.candidate_id == 'D001-A00122')
    call = read(next((run / 'calls').glob('*28de01fd31ba-1.md')))
    seat_decision = next(d for d in call['parsed_response']['decisions'] if d['candidate_id'] == seats.candidate_id)
    corrected = verify_patch(seats, SourceCorrection.model_validate(seat_decision['source_correction']),
                             prior.extraction.runtime)
    assert all(f'§44(1)({letter})' in corrected['page_or_section'] for letter in 'ghi')
    assert seats.source_unit_ids == ['D001-P00041']
    assert ''.join(corrected['evidence_quote'].split()) == ''.join(seats.evidence_quote.split())

    prepare_mapping_evidence(extraction, screening, log)
    pipeline = WorkflowPipeline({'logger': log, 'settings': {'profile': LATEST_PROFILE},
        'agent_factory': SimpleNamespace(profile=profile), 'roadmap_snapshot': profile['roadmap']})
    contexts = pipeline._roadmap_source_context(extraction)
    jurisdiction = contexts['D001-A00199']
    assert jurisdiction['governing_page_id'] == 'D001-P00065'
    assert 'cabinet secretary may make regulations' in jurisdiction['governing_text'].casefold()
    assert 'inspectors' not in jurisdiction['governing_text'].casefold()
    complaint = next(a for a in extraction.actions if a.candidate_id == 'D001-A00201')
    assert complaint.source_unit_ids == ['D001-P00066'] and _source_verified(complaint, extraction.runtime)

    criteria = DomainCriteria(profile['roadmap'])
    initial = {m.candidate_id: m for m in prior.action_matches}
    payload, verified = [], set()
    for candidate in extraction.actions:
        candidate_id = candidate.candidate_id
        if candidate_id not in initial:
            continue
        context = contexts.get(candidate_id, {})
        options = criteria.options(candidate_text=' '.join((candidate.policy_action, context.get('activity', ''))),
            candidate_domain=candidate.domain.value, preferred_action_numbers=context.get('comparison_action_numbers', ()))
        payload.append({**candidate.model_dump(mode='json'), 'candidate_type': 'policy_action',
            'initial_match_decision': initial[candidate_id].model_dump(mode='json'),
            'roadmap_options': options, 'source_clause_context': context})
        if _source_verified(candidate, extraction.runtime):
            verified.add(candidate_id)
    # The old binary MATCH winner copied failure codes from rejected options.
    # Rebuild that synthetic input with the current projection and the saved
    # ballot, so the replay checks the new path without weakening hard gates.
    abattoir = 'D001-A00222'
    audit = run / 'logbook.md'
    inputs[audit] = digest(audit.read_bytes())
    event = next(row['payload'] for row in iter_journal(audit) if row['family'] == 'events'
                 and row['payload'].get('event_type') == 'AUTOMATIC_MAPPING_MAJORITY'
                 and abattoir in json.loads(row['payload']['candidate_ids_json']))
    vote = json.loads(event['payload_json'])
    if 'audit_payload_file' in vote:
        vote = read_audit_payload(run, vote)
    assert vote['winner'] == 'MATCH'
    abattoir_input = next(item for item in payload if item['candidate_id'] == abattoir)
    projected = _from_match(abattoir_input)
    assert position(projected) == position(vote['final_decision'])
    assert 'WRONG_INSTRUMENT' in vote['positions']['REVIEW']['error_codes']
    abattoir_input['roadmap_shortlist_control'] = {'instrument_objection': True}
    validations = [projected if value.candidate_id == abattoir else value for value in prior.mapping_validations]
    plan = plan_recovery(payload, validations, source_id=extraction.runtime.record.source_id,
        verified_source_ids=verified, extraction_decisions=extraction.extraction_decisions,
        source_pdf_sha256=inputs[source], compare_pathways=True)
    expected = {'D001-A00102': '1C', 'D001-A00223': '1C', 'D001-A00222': '4K'}
    eligible = {d['candidate_id']: d for d in plan.diagnostics if d['status'] in {'SELECTED', 'LIMIT_DEFERRED'}}
    for candidate_id, number in expected.items():
        assert number in eligible[candidate_id]['comparison_action_numbers'], candidate_id
    linked = ('D001-A00089', 'D001-A00171', 'D001-A00172', 'D001-A00190', 'D001-A00191')
    for candidate_id in linked:
        assert 'GOVERNED_MECHANISM_REVIEW' in eligible[candidate_id]['triggers'], candidate_id
    assert len(plan.tickets) <= 12
    assert all(digest(p.read_bytes()) == h for p, h in inputs.items())

    data = {'source_run': run.name, 'paid_requests': 0, 'canonical_criteria_count': len(profile['roadmap']),
            'seat_citation': corrected['page_or_section'], 'complaints_page_ids': complaint.source_unit_ids,
            'coordination_governing_page': jurisdiction['governing_page_id'],
            'comparisons': {key: eligible[key] for key in expected},
            'linked_duties': {key: eligible[key] for key in linked},
            'selected_reviews': len(plan.tickets), 'eligible_reviews': plan.eligible_count}
    body = f'''# Roadmap mapping safeguards replay

Replayed `{run.name}`. The original PDF, saved inputs and 129 canonical criteria passed hash checks.

- Verified the original p. 41 seat evidence and its lettered §44(1) citations.
- Verified the p. 66 complaint evidence and corrected the governing rulemaking context for national–county coordination to p. 65.
- All three saved 1J decisions became eligible for a comparison against the expected alternatives: 1C for quarantine and disease-directed movement control, and 4K for abattoir food-safety services.
- Verified linked contexts also brought five previously excluded duties into consideration: research priorities, breeder licensing and returns, and both approved-feed label controls.
- Selected **{len(plan.tickets)}** focused reviews under the 12-review document limit. Paid requests **0**.

This replay checks evidence and routing. A new model run is required to measure final mapping accuracy or repeatability.
'''
    atomic_record(report, data, body=body)
    print(f'Mapping safeguards replay passed. Report: {report}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--gap-audit', action='store_true', help='Replay the first 24 November gap audit cases')
    mode.add_argument('--mapping-safeguards', action='store_true', help='Replay the latest mapping safeguards')
    args = parser.parse_args()
    driver = replay_mapping_safeguards if args.mapping_safeguards else replay_gap_audit if args.gap_audit else replay
    driver(args.run.resolve(), args.report.resolve())
