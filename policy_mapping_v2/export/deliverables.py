"""Verified, discoverable workbook copies; immutable attempt artifacts stay put."""
from pathlib import Path
import re

from policy_mapping_v2.workflow.storage import (
    saved_path,
    atomic_bytes,
    atomic_record,
    digest,
    read_json,
    utc_now,
)


def write_lean_export(result, directory, logger):
    """Deliver a validated workbook and audit report alongside the durable run journal."""
    from datetime import date
    from tempfile import TemporaryDirectory

    from policy_mapping_v2.core.artifacts import next_version, safe_country_name
    from policy_mapping_v2.core.document_processing.audit import coverage_csv_bytes
    from policy_mapping_v2.core.excel_writer import build_policy_mapping_workbook
    from policy_mapping_v2.core.export_validator import validate_exported_workbook

    country = safe_country_name(result.audit_report.country)
    version = next_version(directory, country=country)
    suffix = '' if result.audit_report.complete_export else '_PARTIAL'
    stem = f'Policy_Mapping_{country}_v{version:03d}_{date.today().isoformat()}{suffix}'
    paths = {'workbook': directory / f'{stem}.xlsx', 'audit': directory / f'{stem}_audit.md',
             'coverage': directory / f'{stem}_coverage.csv'}
    if any(path.exists() for path in paths.values()):
        raise FileExistsError('Refusing to overwrite a prior workflow export')
    for kind, rows in (('actions', result.policy_actions), ('targets', result.policy_targets)):
        result.audit_report.counts.setdefault(kind + '_added', len(rows))
        result.audit_report.counts.setdefault(kind + '_modified', 0)
        result.audit_report.counts.setdefault(kind + '_removed', 0)
    workbook = build_policy_mapping_workbook(result)
    with TemporaryDirectory(prefix='policy-lean-export-') as temp:
        candidate = Path(temp) / paths['workbook'].name
        candidate.write_bytes(workbook)
        counts = validate_exported_workbook(candidate)
    if (counts['policy_actions_rows'], counts['policy_targets_rows']) != (len(result.policy_actions), len(result.policy_targets)):
        raise RuntimeError('Post-export analytical workbook row count mismatch')
    atomic_bytes(paths['workbook'], workbook)
    atomic_record(paths['audit'], result.audit_report.model_dump(mode='json'), body='# Policy mapping audit')
    atomic_bytes(paths['coverage'], coverage_csv_bytes(result.audit_report))
    identity = {'filename': paths['workbook'].name, 'sha256': digest(workbook), 'validated_counts': counts}
    logger.update_run_summary(normal_workbook_filename=identity['filename'], normal_workbook_sha256=identity['sha256'],
                              normal_workbook_validated_counts=counts)
    logger.log_event(pipeline_stage='artifact_export', event_type='ANALYTICAL_WORKBOOK_VALIDATED', status='PASSED',
        summary='Reopened and validated the delivered analytical workbook.', payload=identity)
    return {key: path.name for key, path in paths.items()}


def publish_result_workbook(run_dir, output):
    root=Path(run_dir).resolve()
    source=Path(output.get('artifacts',{}).get('workbook','')).resolve()
    if not source.is_file() or root not in source.parents or source.suffix!='.xlsx':
        raise ValueError('The current export has no verified in-run analytical workbook')
    data=source.read_bytes(); sha=digest(data)
    receipt=saved_path(root/'result-workbook.json')
    previous=read_json(receipt) if receipt.is_file() else {}
    visible=root/source.name
    safe_run=re.sub(r'[^A-Za-z0-9_.+-]','_',root.name)
    top=root.parent/(source.stem+'__'+safe_run+'.xlsx')
    for destination in (visible,top):
        if destination.exists() and digest(destination.read_bytes())!=sha:
            owned=previous.get('sha256')==digest(destination.read_bytes()) and str(destination) in (
                previous.get('run_copy'),previous.get('outputs_copy'))
            if not owned:
                raise FileExistsError('Refusing to replace an unrelated workbook: '+str(destination))
        atomic_bytes(destination,data)
        if digest(destination.read_bytes())!=sha:
            raise ValueError('Visible workbook copy failed verification')
    result={'version':'visible-workbook-v1','created_at':utc_now(),'source':str(source),
            'run_copy':str(visible),'outputs_copy':str(top),'sha256':sha,
            'complete_export':bool(output.get('complete_export')),
            'run_id':root.name}
    atomic_record(receipt,result)
    return result


def current_workbook(run_dir, source):
    root=Path(run_dir).resolve(); source=Path(source).resolve()
    path=saved_path(root/'result-workbook.json')
    if not path.is_file():return source
    receipt=read_json(path)
    visible=Path(receipt.get('run_copy','')).resolve()
    if receipt.get('source')!=str(source) or visible.parent!=root or not visible.is_file():
        return source
    if digest(source.read_bytes())!=receipt.get('sha256') or digest(visible.read_bytes())!=receipt['sha256']:
        return source
    return visible
