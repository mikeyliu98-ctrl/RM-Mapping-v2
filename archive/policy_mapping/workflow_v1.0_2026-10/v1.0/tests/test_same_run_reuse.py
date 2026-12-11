import json

import pytest

from policy_mapping_workflow.errors import WorkflowStopped
from policy_mapping_workflow.storage import atomic_json, read_json
from policy_mapping_workflow.tests.test_transport import make_factory, call, FakeResponse
from schemas import ChunkActionExtractionOutput


def test_identical_successful_calls_do_not_consume_a_second_request_or_budget(tmp_path):
    count = 0
    def guard(**_):
        nonlocal count
        count += 1
        if count > 1:
            raise WorkflowStopped('Request limit')
    factory, client, _, params = make_factory(tmp_path, [FakeResponse()], before_call=guard)
    assert call(factory, params).text == call(factory, params).text
    assert len(client.requests) == count == 1
    # A changed model setting is a new experiment and must still hit the guard.
    with pytest.raises(WorkflowStopped):
        call(factory, {**params, 'reasoning_effort': 'low'})
    assert len(client.requests) == 1


def test_same_run_incomplete_coverage_is_retried(tmp_path):
    payload = {'completion': {'chunk_id': 'CHUNK', 'assigned_page_ids': ['D001-P00001'],
        'processed_page_ids': [], 'failed_or_unresolved_page_ids': ['D001-P00001'],
        'completion_status': 'INCOMPLETE'}, 'actions': [], 'rejected_candidates': []}
    complete = json.loads(json.dumps(payload))
    complete['completion'].update(processed_page_ids=['D001-P00001'],
        failed_or_unresolved_page_ids=[], completion_status='COMPLETE')
    factory, client, _, params = make_factory(tmp_path,
        [FakeResponse(json.dumps(payload)), FakeResponse(json.dumps(complete))])
    call(factory, params, output_model=ChunkActionExtractionOutput)
    assert call(factory, params, output_model=ChunkActionExtractionOutput).completion.completion_status.value == 'COMPLETE'
    assert len(client.requests) == 2


def test_same_run_modified_receipt_is_rejected_before_another_call(tmp_path):
    factory, client, _, params = make_factory(tmp_path, [FakeResponse()])
    call(factory, params)
    path = next((tmp_path/'calls').glob('*.json')); data = read_json(path)
    data['parsed_response']['text'] = 'Changed'
    atomic_json(path, data)
    with pytest.raises(ValueError, match='changed after indexing'):
        call(factory, params)
    assert len(client.requests) == 1


def test_explicit_new_execution_does_not_silently_reuse_earlier_root_calls(tmp_path):
    first, _, _, params = make_factory(tmp_path, [FakeResponse()])
    call(first, params)
    second, client, _, params = make_factory(tmp_path, [FakeResponse('{"text":"new execution"}')])
    assert call(second, params).text == 'new execution' and len(client.requests) == 1
