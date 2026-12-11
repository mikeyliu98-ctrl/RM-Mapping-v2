"""Read-only parent audit and local, source-verified recovery. No model API calls.

Run from the project root with .venv/bin/python and this file's path.
The --prepare flag creates one new continuation; omitting it audits only.
"""
import argparse
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import sys
import time

PROJECT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT))

from policy_mapping_workflow import controller
from policy_mapping_workflow.bridge import WorkflowPipeline, _runtime_for_document
from policy_mapping_workflow.logbook import DurableAuditLogger
from policy_mapping_workflow.policy_cache import parse_saved_response
from policy_mapping_workflow.storage import atomic_json, digest, read_json
from policy_mapping_workflow.transport import AgentFactory
from policy_mapping_workflow.visual_reuse import restore_visual_sources
from deterministic_validator import remove_exact_same_source_duplicates
from orchestrator import _draft_to_action_candidate, _draft_to_target_candidate
from schemas import ChunkActionExtractionOutput, ChunkTargetExtractionOutput


def inventory(state):
    result = {}
    for stage in ('actions', 'targets'):
        row = read_json(state['stages'][stage]['output_path'])['documents'][0]
        result[stage] = {'processed': len(row['processed_page_ids']), 'total': len(row['expected_page_ids']),
            'missing': [page for page in row['expected_page_ids'] if page not in row['processed_page_ids']],
            'drafts': sum(len(item['output'][stage]) for item in row['outputs'])}
    return result


def candidate_inventory(runtime, outputs, pipeline):
    groups, fallback_titles = [], set()
    for stage, model, converter in (
        ('actions', ChunkActionExtractionOutput, _draft_to_action_candidate),
        ('targets', ChunkTargetExtractionOutput, _draft_to_target_candidate)):
        candidates = []
        for item in outputs[stage]['documents'][0]['outputs']:
            output = model.model_validate(item['output'])
            for draft in getattr(output, stage):
                candidate = converter(draft, record=runtime.record,
                    chunk_id=item['chunk']['chunk_id'], sequence=len(candidates) + 1)
                if not draft.policy_document:
                    fallback_titles.add(candidate.candidate_id)
                candidates.append(candidate)
        groups.append(candidates)
    actions, targets = groups
    pipeline._update_metadata_from_candidates(runtime, actions, targets)
    for candidate in actions + targets:
        if (candidate.candidate_id in fallback_titles
                and candidate.policy_document == runtime.record.exact_uploaded_filename
                and runtime.record.complete_official_title != runtime.record.exact_uploaded_filename):
            candidate.policy_document = runtime.record.complete_official_title
    return remove_exact_same_source_duplicates(actions, targets)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare', action='store_true')
    parser.add_argument('--child', type=Path, help='Audit an already prepared child without creating another')
    args = parser.parse_args()
    started = time.perf_counter()
    parent = PROJECT/'policy_mapping_workflow/outputs/2026-10-26_15-54-41_gpt-6-luna'
    destination = Path(__file__).parent
    manifest_before = (parent/'manifest.json').read_bytes()
    state = read_json(parent/'manifest.json')
    calls = [(path, read_json(path)) for path in (parent/'calls').glob('*.json')]
    receipt_hashes = {str(path.relative_to(parent)): digest(path.read_bytes()) for path, _ in calls}
    errors, schemas, failures, reparsed = Counter(), Counter(), [], 0
    models = {'ChunkActionExtractionOutput': ChunkActionExtractionOutput,
              'ChunkTargetExtractionOutput': ChunkTargetExtractionOutput}
    visual = Counter()
    for path, call in calls:
        schemas[f"{call.get('schema_name') or 'PDF content'}:{call['status']}"] += 1
        if call['status'] == 'failed':
            errors['year_format' if 'year must be YYYY' in call.get('error', '') else 'other'] += 1
            if parse_saved_response(call, models[call['schema_name']]) is not None:
                reparsed += 1
            else:
                failures.append({'call': str(path.relative_to(parent)), 'page_ids': call['page_ids'],
                    'reason': 'Full response still fails schema or explicit coverage validation after narrow date repair'})
        if call.get('schema_name') == 'TableEvidenceAudit' and call['status'] == 'succeeded':
            for decision in call['parsed_response']['decisions']:
                visual['confirmed' if all(decision[key] for key in ('confirmed', 'exact_quote_visible',
                    'same_table_row_and_headings', 'values_units_and_full_period_confirmed')) else 'rejected'] += 1
    report = {'parent': str(parent), 'parent_status': state['status'], 'before': inventory(state),
        'historical_calls': len(calls), 'call_schemas': dict(schemas), 'failure_categories': dict(errors),
        'mechanically_reparseable_failed_receipts': reparsed, 'unrecoverable_receipts': failures,
        'historical_visual_decisions': dict(visual), 'new_api_calls': 0, 'new_api_cost': 0,
        'final_policy_mapping_complete': False,
        'last_pages': {'105': 'Original PDF visually inspected: blank',
            '106': 'Original PDF visually inspected: Ministry logo/contact back cover; no native text',
            'coverage': 'Both still require explicit image-aware model completion; no receipt fabricated'}}
    child = args.child
    if args.prepare:
        child = controller.create_policy_recovery_run(parent, reuse_completed_analysis=None)
        print(json.dumps({'prepared_child': str(child)}), flush=True)
    if child:
        child = child.resolve()
        current = read_json(child/'manifest.json')
        configuration = controller._verify_frozen(child, current)
        before_calls = list((child/'calls').glob('*.json'))
        if before_calls:
            raise ValueError('This local-only audit expects a child that has not started paid work')
        outputs = controller._previous_outputs(child, current)
        documents = outputs['import']['documents']
        profile = read_json(child/'profile/profile.json')
        logger = DurableAuditLogger.open(child, run_id=child.name)
        def forbid_api(**kwargs):
            raise AssertionError('Local recovery audit attempted a paid request')
        factory = AgentFactory(settings=current['settings'], profile=profile, run_dir=child,
            logger=logger, api_keys={}, documents=documents, before_call=forbid_api,
            client_factory=lambda *_: forbid_api())
        context = {'run_id': child.name, 'run_dir': child, 'country': current['country'],
            'include_images': current['settings']['include_images'], 'settings': current['settings'],
            'agent_factory': factory, 'logger': logger,
            'focused_page_image_ids': configuration['policy_recovery']['focused_page_image_ids'],
            'models': controller._model_configuration(current['settings'])}
        runtime = _runtime_for_document(documents[0], context)
        actions, targets, duplicates = candidate_inventory(runtime, outputs, WorkflowPipeline(context))
        restored = restore_visual_sources(factory, runtime, actions + targets, logger)
        proofs = [proof for unit in runtime.snapshot.units
                  for proof in json.loads(unit.metadata.get('visual_evidence_proofs', '[]'))]
        atomic_json(destination/'reused-table-decisions.json', proofs)
        report.update(child=str(child), after=inventory(current),
            recovered_page_responses=len(configuration['policy_recovery'].get('screening_response_repairs', [])),
            restored_visual_decisions=restored,
            restored_visual_confirmed=sum(proof['confirmed'] for proof in proofs),
            restored_visual_rejected=sum(not proof['confirmed'] for proof in proofs),
            remaining_focused_page_ids=configuration['policy_recovery']['focused_page_image_ids'],
            essential_page_images=[unit.unit_id for unit in runtime.snapshot.units
                if unit.metadata.get('policy_image_required') and unit.image_path and unit.image_path.is_file()],
            candidate_counts_before_evidence_gates={'actions': len(actions), 'targets': len(targets)},
            exact_duplicates_removed=len(duplicates), source_pdf_sha256=runtime.record.authoritative_pdf_sha256)
        logger.log_event(pipeline_stage='workflow', event_type='LOCAL_RECOVERY_AUDITED', status='RECORDED',
            summary='Recovered screening and checked reusable visual receipts locally; no model API calls.',
            payload=report)
        logger.checkpoint()
        factory.close()
        assert not list((child/'calls').glob('*.json'))
    assert (parent/'manifest.json').read_bytes() == manifest_before
    assert receipt_hashes == {str(path.relative_to(parent)): digest(path.read_bytes()) for path, _ in calls}
    report.update(parent_manifest_and_calls_unchanged=True, elapsed_seconds=time.perf_counter()-started)
    atomic_json(destination/'audit.json', report)
    print(json.dumps(report, indent=2), flush=True)


if __name__ == '__main__':
    main()
