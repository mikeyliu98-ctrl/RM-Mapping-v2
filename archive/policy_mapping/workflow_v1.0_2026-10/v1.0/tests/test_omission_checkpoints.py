from copy import deepcopy
from pathlib import Path

import pytest

from orchestrator import DocumentExtractionResult, DocumentMappingResult
from schemas import OmissionAuditRecord, DocumentState
from policy_mapping_workflow import controller
from policy_mapping_workflow.bridge import WorkflowPipeline, dump_mapping, runtime_from_document
from policy_mapping_workflow.logbook import DurableAuditLogger
from policy_mapping_workflow.omission_checkpoints import bound_omission_checkpoints
from policy_mapping_workflow.storage import atomic_json, digest, read_json
from policy_mapping_workflow.tests.test_controller import PRICING
from policy_mapping_workflow.tests.test_importer_profiles import document, write_source
from policy_mapping_workflow.tests.test_policy_resume import AnalysisBranches


def make_audit(number):
    return OmissionAuditRecord(source_id='D001', pass_number=number,
        processed_page_ids=['D001-P00001'], challenge_complete=True,
        new_actions_found=0, new_targets_found=0, audit_explanation='Complete page check.')


def payload(doc):
    runtime = runtime_from_document(doc, 'Ethiopia');record = runtime.record
    record.action_processed_page_ids = record.target_processed_page_ids = record.expected_page_ids[:]
    record.action_coverage_complete = record.target_coverage_complete = record.candidate_search_complete = True
    record.omission_audit_passes = 1
    record.omission_audit_complete = True
    record.current_review_state = DocumentState.VALIDATION_COMPLETE
    return {'mapping': dump_mapping(DocumentMappingResult(extraction=DocumentExtractionResult(runtime=runtime))),
        'complete': True, 'pass_number': 1, 'omission_audits': [make_audit(1).model_dump(mode='json')], 'chunk_audit': []}


def save_bound(directory, logger, data):
    path = directory/'stages/closure/attempt-0001/artifacts/omission-checkpoints/D001/pass-01.json'
    atomic_json(path, data)
    logger.log_event(pipeline_stage='closure', event_type='OMISSION_PASS_CHECKPOINT_SAVED', status='SAVED',
        source_id='D001', payload={'checkpoint': str(path.relative_to(directory)),
            'sha256': digest(path.read_bytes()), 'pass_number': 1})
    return path


@pytest.mark.parametrize('defect', ['tamper', 'coverage', 'unadjudicated', 'audit_page_gap'])
def test_checkpoint_requires_journal_integrity_full_coverage_and_adjudication(tmp_path, defect):
    from policy_mapping_workflow.importer import import_documents
    source = write_source(tmp_path/'source', document(), handoff=False)
    doc = import_documents([source], tmp_path/'inputs')['documents'][0]
    data = payload(doc)
    if defect == 'coverage':
        data['mapping']['extraction']['runtime']['record']['target_coverage_complete'] = False
    if defect == 'unadjudicated':
        data['mapping']['mapping_validations'] = [{'candidate_id': 'D001-A99999', 'candidate_type': 'policy_action',
            'decision': 'REJECT', 'validated_outcome': 'EXCLUDE', 'error_codes': ['BACKGROUND_ONLY'], 'explanation': 'Background.'}]
    if defect == 'audit_page_gap':
        data['omission_audits'][0]['processed_page_ids'] = []
    logger = DurableAuditLogger(run_id='offline-test', directory=tmp_path)
    path = save_bound(tmp_path, logger, data)
    if defect == 'tamper':
        changed = read_json(path);changed['complete'] = False;atomic_json(path, changed)
    with pytest.raises(ValueError):
        bound_omission_checkpoints(tmp_path, {'D001': doc})


def test_recovery_retains_bound_round_and_runs_a_fresh_stability_pass(tmp_path, monkeypatch):
    monkeypatch.setattr(controller, 'pricing_snapshot', lambda _: deepcopy(PRICING))
    source = write_source(tmp_path/'source', document(), handoff=False)
    parent = controller.create_run([source], 'Ethiopia', {'include_images': True}, output_root=tmp_path/'parent')
    controller.execute_run(parent, bridge=AnalysisBranches(), stop_after='mapping')
    state = controller.load_run(parent);doc = state['documents'][0];data = payload(doc)
    logger = DurableAuditLogger.open(parent, run_id=state['run_id'], started_at_utc=state['created_at'])
    save_bound(parent, logger, data)
    child = controller.create_policy_recovery_run(parent, output_root=tmp_path/'child', reuse_completed_analysis=True)
    frozen = controller._verify_frozen(child, controller.load_run(child))
    resume = frozen['policy_recovery']['analysis_reuse']['omission_resume']
    assert resume['D001']['pass_number'] == 1 and Path(resume['D001']['checkpoint']).is_file()
    from policy_mapping_workflow.bridge import load_mapping
    child_state = controller.load_run(child)
    mapping = load_mapping(read_json(child_state['stages']['mapping']['output_path'])['documents'][0]['mapping'])
    pipeline = object.__new__(WorkflowPipeline)
    pipeline._workflow_context = {'settings': {'omission_audit_max_passes': 3}, 'omission_resume': resume}
    seen = []
    def one(current, *, pass_number):
        seen.append(pass_number);return current, make_audit(pass_number), [], True
    pipeline._run_omission_audit_pass = one
    _, audits, _ = pipeline._complete_omission_audit(mapping)
    assert seen == [2] and [item.pass_number for item in audits] == [1, 2]
