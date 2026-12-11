"""Prove overlap, shared capacity, deterministic assembly and failure isolation."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import threading

import pytest

from audit_logging import PipelineAuditLogger
from document_processing.chunking import DocumentChunk
from policy_mapping_workflow import controller
from policy_mapping_workflow.bridge import WorkflowPipeline, runtime_from_document
from policy_mapping_workflow.errors import WorkflowStopped
from policy_mapping_workflow.page_runner import run_pages
from policy_mapping_workflow.scheduling import PageScheduler
from policy_mapping_workflow.tests.test_bridge import document, Validator
from policy_mapping_workflow.tests.test_controller import frozen_run, OfflineBridge, execute, manifest
from policy_mapping_workflow.tests.test_table_images_and_completion import output
from policy_mapping_workflow.storage import read_json


def single_chunks(runtime):
    return [DocumentChunk(chunk_id=f'{runtime.record.source_id}-C{unit.page_number}',
        source_id=runtime.record.source_id, primary_units=[unit], context_before=[], context_after=[])
        for unit in runtime.snapshot.units]


def test_both_branches_overlap_before_evidence_and_have_frozen_inputs(frozen_run):
    barrier = threading.Barrier(2)
    completed = set()
    class ConcurrentBridge(OfflineBridge):
        def run(self, stage, inputs, context):
            if stage in ('actions', 'targets'):
                barrier.wait(timeout=5)  # A serial controller cannot pass.
                assert set(inputs['previous']) == {'import'}
                completed.add(stage)
            elif stage == 'evidence':
                assert completed == {'actions', 'targets'}
            return super().run(stage, inputs, context)
    run = frozen_run()
    state = execute(run, ConcurrentBridge(), stop_after='evidence')
    assert all(state['stages'][key]['status'] == 'completed' for key in ('actions', 'targets', 'evidence'))


def test_failed_branch_keeps_successful_sibling_checkpoint(frozen_run):
    barrier = threading.Barrier(2)
    class FailingBridge(OfflineBridge):
        def run(self, stage, inputs, context):
            barrier.wait(timeout=5)
            if stage == 'actions':
                raise ValueError('Action failure only')
            return super().run(stage, inputs, context)
    run = frozen_run()
    with pytest.raises(ValueError, match='Action failure'):
        execute(run, FailingBridge(), stages=['actions', 'targets'])
    state = manifest(run)
    assert state['stages']['actions']['status'] == 'failed'
    assert state['stages']['targets']['status'] == 'completed'
    assert read_json(state['stages']['targets']['output_path'])['stage'] == 'targets'
    assert state['stages']['evidence']['status'] == 'pending'


def test_pause_after_actions_does_not_start_targets(frozen_run):
    bridge = OfflineBridge()
    state = execute(frozen_run(), bridge, stop_after='actions')
    assert bridge.stages == ['actions']
    assert state['stages']['targets']['status'] == 'pending'


def test_stop_retains_a_response_already_finished_in_flight(frozen_run):
    run = frozen_run()
    class FinishedBridge:
        def run(self, stage, inputs, context):
            controller.request_stop(run)
            return {'partial': False, 'summary': {}}
    with pytest.raises(WorkflowStopped):
        execute(run, FinishedBridge(), stages=['actions'])
    state = manifest(run)
    assert state['status'] == 'stopped'
    assert state['stages']['actions']['status'] == 'completed'
    assert read_json(state['stages']['actions']['output_path'])['partial'] is False


def test_shared_page_capacity_across_documents_and_roles():
    scheduler = PageScheduler(max_workers=8, page_limit=2)
    barrier, lock = threading.Barrier(2), threading.Lock()
    active, peak = 0, 0
    def runner(chunk):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        barrier.wait(timeout=5)
        with lock:
            active -= 1
        return output(chunk)
    def branch(source):
        runtime = runtime_from_document(document(source, pages=4), 'Ethiopia')
        runtime.chunks = single_chunks(runtime)
        return run_pages(runtime, runner, stage='test', logger=PipelineAuditLogger(run_id=source),
            serialize_chunk=lambda chunk: {'chunk_id': chunk.chunk_id}, scheduler=scheduler)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(branch, source) for source in ('D001', 'D002')]
            results = [future.result() for future in futures]
        assert peak == scheduler.peak_pages == 2
        assert results[0][1] == [f'D001-P{page:05d}' for page in range(1, 5)]
        assert results[1][1] == [f'D002-P{page:05d}' for page in range(1, 5)]
    finally:
        scheduler.close()


def test_out_of_order_pages_retry_only_failed_scope_and_assemble_in_order():
    runtime = runtime_from_document(document(pages=3), 'Ethiopia')
    runtime.chunks = single_chunks(runtime)
    barrier = threading.Barrier(3)
    calls = []
    def runner(chunk):
        calls.append(chunk.primary_unit_ids[0])
        if chunk.split_depth == 0:
            barrier.wait(timeout=5)
        if chunk.primary_unit_ids == ['D001-P00002']:
            raise ValueError('Unreadable response for page 2')
        return output(chunk)
    scheduler = PageScheduler(max_workers=3)
    try:
        saved, pages, errors, audits = run_pages(runtime, runner, stage='test',
            logger=PipelineAuditLogger(run_id='test'), scheduler=scheduler,
            serialize_chunk=lambda chunk: {'chunk_id': chunk.chunk_id})
        assert [row['chunk']['chunk_id'] for row in saved] == ['D001-C1', 'D001-C3']
        assert pages == ['D001-P00001', 'D001-P00003']
        assert [row['page_ids'] for row in errors] == [['D001-P00002']]
        assert calls.count('D001-P00002') == 2 and len(calls) == 4
        assert len(audits) == 4
    finally:
        scheduler.close()


def test_queued_page_requests_do_not_start_after_stop():
    stop, entered, release = threading.Event(), threading.Event(), threading.Event()
    def cancel():
        if stop.is_set():
            raise WorkflowStopped('Stopped')
    runtime = runtime_from_document(document(pages=2), 'Ethiopia')
    first, second = single_chunks(runtime)
    scheduler = PageScheduler(max_workers=2, page_limit=1, check_cancel=cancel)
    def runner(chunk):
        entered.set()
        assert release.wait(timeout=5)
        return output(chunk)
    try:
        a = scheduler.submit(first, runner)
        assert entered.wait(timeout=5)
        b = scheduler.submit(second, lambda _: pytest.fail('Queued request started after Stop'))
        stop.set()
        release.set()
        assert a.result().completion.processed_page_ids == first.primary_unit_ids
        with pytest.raises(WorkflowStopped):
            b.result()
    finally:
        scheduler.close()


def test_multiple_page_retries_are_assembled_by_source_position():
    runtime = runtime_from_document(document(pages=3), 'Ethiopia')
    runtime.chunks = single_chunks(runtime)
    barrier = threading.Barrier(3)
    def runner(chunk):
        if chunk.split_depth == 0:
            barrier.wait(timeout=5)
            if chunk.primary_unit_ids[0] != 'D001-P00003':
                raise ValueError('Retry this page only')
        return output(chunk)
    scheduler = PageScheduler(max_workers=3)
    try:
        saved, pages, errors, _ = run_pages(runtime, runner, stage='test', scheduler=scheduler,
            logger=PipelineAuditLogger(run_id='test'),
            serialize_chunk=lambda chunk: {'chunk_id': chunk.chunk_id})
        assert [row['output']['completion']['assigned_page_ids'] for row in saved] == [
            ['D001-P00001'], ['D001-P00002'], ['D001-P00003']]
        assert pages == runtime.record.expected_page_ids and not errors
    finally:
        scheduler.close()


@pytest.mark.parametrize('mode', ['omission_audit', 'zero_row_challenge'])
def test_validation_pages_overlap_use_independent_agents_and_keep_source_order(tmp_path, mode):
    runtime = runtime_from_document(document(pages=3), 'Ethiopia')
    runtime.chunks = single_chunks(runtime)
    barrier = threading.Barrier(3)
    instances = []
    class ParallelValidator(Validator):
        def omission_audit(self, *, chunk, **kwargs):
            barrier.wait(timeout=5)
            return super().omission_audit(chunk=chunk, **kwargs)
        def zero_row_challenge(self, *, chunk, **kwargs):
            barrier.wait(timeout=5)
            return super().zero_row_challenge(chunk=chunk, **kwargs)
    def factory(*_):
        agent = ParallelValidator()
        instances.append(agent)
        return agent
    scheduler = PageScheduler(max_workers=3)
    pipeline = WorkflowPipeline({'logger': PipelineAuditLogger(run_id='test'),
        'agent_factory': factory, 'page_scheduler': scheduler})
    try:
        values = {'runtime': runtime, 'validator': None, 'pass_number': 1, 'coverage_evidence': {}}
        if mode == 'omission_audit':
            values['ledger'] = []
        method = pipeline._run_omission_page_batches if mode == 'omission_audit' else pipeline._run_zero_row_page_batches
        outputs, audits = method(**values)
        assert len({id(agent) for agent in instances}) == 3
        assert [chunk.primary_unit_ids for chunk, _ in outputs] == [[page] for page in runtime.record.expected_page_ids]
        assert len(audits) == 3
    finally:
        scheduler.close()
