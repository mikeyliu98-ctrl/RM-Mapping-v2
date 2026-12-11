from copy import deepcopy
import json
import shutil

import pytest

from schemas import MappingShortlistRevalidationOutput
from policy_mapping_workflow.response_normalization import normalize_policy_response
from policy_mapping_workflow.storage import atomic_json, read_json
from policy_mapping_workflow.tests.test_transport import make_factory, call, FakeResponse


def rejection():
    return {'evaluated_roadmap_action_numbers': ['1A'], 'decision': {
        'candidate_id': 'D001-A00008', 'candidate_type': 'policy_action',
        'decision': 'REJECT', 'validated_outcome': 'EXCLUDE',
        'roadmap_action_number': '1A', 'second_roadmap_action_number': '1C',
        'failed_gates': ['G9'], 'error_codes': ['WRONG_MECHANISM'],
        'explanation': 'The source does not establish a genetic-improvement measure.'}}


def test_explicit_exclusion_keeps_decision_and_explanation_and_raw_input():
    raw = rejection(); before = deepcopy(raw)
    normalized, changes = normalize_policy_response(raw, MappingShortlistRevalidationOutput)
    parsed = MappingShortlistRevalidationOutput.model_validate(normalized)
    assert raw == before
    assert parsed.decision.roadmap_action_number is None
    assert parsed.decision.second_roadmap_action_number is None
    assert parsed.decision.explanation == raw['decision']['explanation']
    assert len(changes) == 2 and all(c['reason_code'] == 'EXCLUDED_LINKAGE_CLEARED' for c in changes)


def test_inclusion_or_conflicting_approve_is_not_reinterpreted():
    raw = rejection();raw['decision'].update(decision='APPROVE', validated_outcome='Medium', error_codes=[])
    assert normalize_policy_response(raw, MappingShortlistRevalidationOutput) == (raw, [])
    raw['decision']['validated_outcome'] = 'EXCLUDE'
    value, changes = normalize_policy_response(raw, MappingShortlistRevalidationOutput)
    assert value == raw and not changes
    with pytest.raises(ValueError):
        MappingShortlistRevalidationOutput.model_validate(value)


def test_live_transport_preserves_raw_response_and_logs_mechanical_repair(tmp_path):
    raw = rejection()
    factory, client, _, params = make_factory(tmp_path, [FakeResponse(json.dumps(raw))])
    parsed = call(factory, params, output_model=MappingShortlistRevalidationOutput)
    assert parsed.decision.roadmap_action_number is None and len(client.requests) == 1
    saved = read_json(next((tmp_path/'calls').glob('*.json')))
    assert json.loads(saved['response']['output_text']) == raw
    assert saved['status'] == 'succeeded' and len(saved['field_normalizations']) == 2


@pytest.mark.parametrize('defect', ['missing_reason', 'invalid_json'])
def test_completed_legacy_rejection_recovers_locally_but_other_schema_failures_do_not(tmp_path, defect):
    parent = tmp_path/'parent'; raw = rejection()
    factory, _, _, params = make_factory(parent, [FakeResponse(json.dumps(raw))])
    call(factory, params, output_model=MappingShortlistRevalidationOutput)
    source = next((parent/'calls').glob('*.json')); saved = read_json(source)
    saved.update(status='failed', parsed_response=None, field_normalizations=[], error='Legacy schema validation error')
    atomic_json(source, saved); original = source.read_bytes()
    child = tmp_path/'child'; seed = child/'inputs/policy-recovery';seed.mkdir(parents=True)
    shutil.copytree(parent/'calls', seed/'calls');shutil.copytree(parent/'requests', seed/'requests')
    atomic_json(child/'configuration.json', {'policy_recovery': {'parent_run': str(parent)}})
    resumed, client, _, params = make_factory(child)
    parsed = call(resumed, params, output_model=MappingShortlistRevalidationOutput)
    assert parsed.decision.roadmap_action_number is None and not client.requests
    assert source.read_bytes() == original and not list((child/'calls').glob('*.json'))
    # A missing rejection reason is substantive and cannot be repaired locally.
    saved['response']['output_text'] = (json.dumps({**raw, 'decision': {**raw['decision'], 'error_codes': []}})
                                       if defect == 'missing_reason' else '{invalid JSON')
    atomic_json(next((seed/'calls').glob('*.json')), saved)
    valid = rejection();valid['decision'].update(roadmap_action_number=None, second_roadmap_action_number=None)
    retry, retry_client, _, params = make_factory(child, [FakeResponse(json.dumps(valid))])
    assert call(retry, params, output_model=MappingShortlistRevalidationOutput).decision.roadmap_action_number is None
    assert len(retry_client.requests) == 1
