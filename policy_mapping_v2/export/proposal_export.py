"""Create a supplemental workbook from already saved, status-only exclusions."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from policy_mapping_v2.core.deterministic_validator import finalize_rows
from policy_mapping_v2.core.excel_writer import build_policy_mapping_rows_workbook
from policy_mapping_v2.core.export_validator import validate_exported_workbook
from policy_mapping_v2.core.schemas import ErrorCode, MatchOutcome, PolicyTargetRow, ReviewDecision

from policy_mapping_v2.workflow.bridge import load_mapping
from policy_mapping_v2.workflow.controller import (
    SUCCESS,
    _lease,
    _manifest_path,
    _previous_outputs,
    _verify_frozen,
)
from policy_mapping_v2.export.export_schema import WorkflowPolicyActionRow
from policy_mapping_v2.evidence.legislative_context import is_proposal
from policy_mapping_v2.rules.proposal_status import RULE_VERSION, status_explanation
from policy_mapping_v2.workflow.storage import atomic_bytes, atomic_record, file_digest, read_json


PROPOSAL_EXPORT_FOLDER = 'proposal-export'


def _workbook_name(complete):
    return 'Policy_Mapping_with_Proposals' + ('' if complete else '_PARTIAL') + '.xlsx'


def saved_proposal_workbook(run_dir, run):
    """Return the supplemental artifact only while its source checkpoints match."""
    root = Path(run_dir).resolve()
    folder = (root / PROPOSAL_EXPORT_FOLDER).resolve()
    if root not in folder.parents or not (receipt := folder / 'export-audit.md').is_file():
        return None
    try:
        data = read_json(receipt)
        path = folder / _workbook_name(data['original_export_complete'])
        stages = run['stages']
        if (data['source_run_id'] == run['run_id']
                and data['source_mapping_sha256'] == stages['mapping']['output_sha256']
                and data['source_export_sha256'] == stages['export']['output_sha256']
                and path.is_file() and file_digest(path) == data['workbook_sha256']):
            return path
    except (KeyError, OSError, ValueError):
        return None
    return None


def _restored_rows(mapping, catalogue):
    extraction = mapping.extraction
    record = extraction.runtime.record
    if not is_proposal(record) or not record.candidate_adjudication_complete:
        return [], [], []
    initial = {match.candidate_id: match for match in [*mapping.action_matches, *mapping.target_matches]}
    decisions = []
    for decision in mapping.mapping_validations:
        if (decision.decision != ReviewDecision.REJECT or decision.failed_gates != ['G2']
                or decision.error_codes != [ErrorCode.OPERATIVE_STATUS_UNVERIFIED]):
            continue
        match = initial.get(decision.candidate_id)
        if not match or match.outcome == MatchOutcome.EXCLUDE or match.roadmap_action_number not in catalogue:
            continue
        decisions.append(decision.model_copy(update={
            'decision': ReviewDecision.APPROVE,
            'validated_outcome': match.outcome,
            'roadmap_action_number': match.roadmap_action_number,
            'second_roadmap_action_number': getattr(match, 'second_roadmap_action_number', None),
            'failed_gates': [],
            'error_codes': [],
            'explanation': status_explanation(match.explanation, proposal=True),
        }))
    actions, targets = finalize_rows(country=record.country, actions=extraction.actions, targets=extraction.targets,
        action_matches=mapping.action_matches, target_matches=mapping.target_matches,
        mapping_validations=decisions, roadmap=catalogue)
    if len(actions) + len(targets) != len(decisions):
        raise ValueError('Restored proposal rows do not reconcile with their saved candidate IDs.')
    return actions, targets, decisions


def export_saved_proposals(run_dir, output_dir):
    """Keep the original run output and use only its verified source and matches."""
    root, destination = Path(run_dir).resolve(), Path(output_dir).resolve()
    lease = _lease(root)
    try:
        manifest = read_json(_manifest_path(root))
        _verify_frozen(root, manifest, check_code=False)
        previous = _previous_outputs(root, manifest)
        if not all(manifest['stages'][stage]['status'] in SUCCESS for stage in ('mapping', 'export')):
            raise ValueError('A completed saved mapping and export are required.')
        profile = read_json(root / 'profile/profile.json')
        catalogue = {row['roadmap_action_number']: row for row in profile['roadmap']}
        result = previous['export']['result']
        actions = [WorkflowPolicyActionRow.model_validate(row) for row in result['policy_actions']]
        targets = [PolicyTargetRow.model_validate(row) for row in result['policy_targets']]
        restored = []
        n_actions = n_targets = 0
        for entry in previous['mapping']['documents']:
            if entry.get('mapping'):
                new_actions, new_targets, decisions = _restored_rows(load_mapping(entry['mapping']), catalogue)
                actions.extend(new_actions)
                targets.extend(new_targets)
                restored.extend(decision.model_dump(mode='json') for decision in decisions)
                n_actions += len(new_actions)
                n_targets += len(new_targets)
        if not restored:
            raise ValueError('The saved mapping has no supported Roadmap matches excluded solely by the old status rule.')
        workbook = build_policy_mapping_rows_workbook(actions, targets)
        with TemporaryDirectory() as temporary:
            check = Path(temporary) / 'results.xlsx'
            check.write_bytes(workbook)
            counts = validate_exported_workbook(check)
        if counts != {'policy_actions_rows': len(actions), 'policy_targets_rows': len(targets)}:
            raise ValueError('The saved workbook did not retain the expected proposal rows.')
        destination.mkdir(parents=True, exist_ok=False)
        path = destination / _workbook_name(previous['export']['complete_export'])
        receipt = destination / 'export-audit.md'
        audit = {
            'source_run_id': manifest['run_id'],
            'source_mapping_sha256': manifest['stages']['mapping']['output_sha256'],
            'source_export_sha256': manifest['stages']['export']['output_sha256'],
            'rule_version': RULE_VERSION,
            'new_api_calls': 0,
            'independent_precision_validation_rerun': False,
            'original_export_complete': previous['export']['complete_export'],
            'original_partial_reason': result['audit_report']['partial_reason'],
            'restored_action_count': n_actions, 'restored_target_count': n_targets,
            'workbook_counts': counts, 'restored_decisions': restored,
        }
        try:
            atomic_bytes(path, workbook)
            audit['workbook_sha256'] = file_digest(path)
            atomic_record(receipt, audit, body=f'''# Saved proposal export

Rebuilt from the verified matching checkpoint for **{manifest['run_id']}**.
Restored **{n_actions} proposed actions** and **{n_targets} proposed targets** that the
previous workflow excluded solely because of source status. Each restored row has
a proposal notice in its explanation.

This supplemental workbook carries the original coverage limits. It uses the
saved Roadmap reviews. No new model requests, independent precision reviews,
or omission passes were made.

[Open the workbook]({path.name})''')
        except BaseException:
            path.unlink(missing_ok=True)
            receipt.unlink(missing_ok=True)
            destination.rmdir()
            raise
        return path
    finally:
        lease.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run_dir', type=Path)
    parser.add_argument('output_dir', type=Path)
    options = parser.parse_args()
    print(export_saved_proposals(options.run_dir, options.output_dir))
