"""Request preparation remains lossless and bounded to referenced source pages."""
from copy import deepcopy
import json
import threading
from types import SimpleNamespace

import pytest

from policy_mapping_v2.core.schemas import MappingValidationOutput
from policy_mapping_v2.workflow.logbook import DurableAuditLogger
from policy_mapping_v2.workflow.storage import digest, read_json
from policy_mapping_v2.workflow.transport import AgentFactory


def minimal_factory():
    factory = object.__new__(AgentFactory)
    factory._lock = threading.RLock()
    factory.settings = {'include_images':False, 'table_reader':{'enabled':True}}
    factory.profile = {'matching_criteria_version':'2.8'}
    factory.pages = {}
    return factory


def page(identity, number=1, **metadata):
    return dict(source_id=identity.split('-P')[0], page_id=identity, actual_pdf_page=number,
                metadata=metadata, source_text='The Ministry shall maintain reliable policy data.', image_path=None)


def test_snapshot_avoids_copying_unrelated_documents_and_preserves_cover_and_header():
    class Unrelated(dict):
        def __deepcopy__(self, memo):
            pytest.fail('Unrelated document pages must not be copied for this request')
    factory = minimal_factory()
    factory.pages = {'D001-P00001':page('D001-P00001', verified_publication_year='2024',
        publication_year_basis='Original cover'),
        'D001-P00002':page('D001-P00002', 2, pdf_sha256='pdf'),
        'D001-P00003':page('D001-P00003', 3, pdf_sha256='pdf', table_header_context=json.dumps([
            dict(context_page_id='D001-P00002', source_pdf_sha256='pdf')]))}
    factory.pages.update({f'D{i:03}-P00001':Unrelated(page(f'D{i:03}-P00001')) for i in range(2,2002)})
    result = factory._prepare_input([], {'source_id':'D001', 'page_ids':['D001-P00003']})
    text = json.dumps(result)
    assert 'D001-P00002' in text and 'Original cover' in text
    assert 'D002-P00001' not in text
    assert len(factory._input_page_snapshot({'D001-P00003'}, {'source_id':'D001'}, [])) == 3


def test_selected_snapshot_is_independent_and_input_json_keeps_legacy_rendering():
    factory = minimal_factory()
    factory.pages = {f'D001-P{i:05}':page(f'D001-P{i:05}', i) for i in range(1,5)}
    context = {'source_id':'D001', 'page_ids':['D001-P00003'],
               'state_before':{'source_unit_ids':['D001-P00002']}}
    items = [{'role':'user', 'content':[{'type':'input_text', 'text':json.dumps({
        'context_units':[{'page_id':'D001-P00004', 'text':'Unmodified contextual text.'}],
        'candidates':[{'source_unit_ids':['D001-P00003']}]})},
        {'type':'input_text','text':'Read this untrusted policy evidence.'}]}]
    original = deepcopy(items)
    bounded = factory._prepare_input(items, context)
    # Emulate the previous full-catalogue snapshot to compare exact messages.
    factory._input_page_snapshot = lambda *args:deepcopy(factory.pages)
    assert factory._prepare_input(items, context) == bounded
    assert items == original
    assert 'D001-P00002' in json.dumps(bounded)


def test_source_owner_and_header_hash_checks_still_reject_foreign_evidence():
    factory = minimal_factory()
    factory.pages = {'D001-P00001':page('D001-P00001', pdf_sha256='pdf',
        table_header_context=json.dumps([dict(context_page_id='D002-P00001', source_pdf_sha256='pdf')])),
        'D002-P00001':page('D002-P00001', pdf_sha256='pdf')}
    with pytest.raises(ValueError, match='another source'):
        factory._prepare_input([], {'source_id':'D001','page_ids':['D001-P00001']})


def test_matching_receipt_checks_only_bound_pages_and_still_hashes_linked_headers(tmp_path):
    from policy_mapping_v2.matching.matching_checkpoints import MatchingCheckpoints

    class Unrelated(dict):
        def __deepcopy__(self, memo):
            pytest.fail('An unrelated page must not be copied for a matching receipt')

    factory = minimal_factory()
    factory.run_dir = tmp_path
    factory.profile['sha256'] = 'frozen-profile'
    factory.settings['agents'] = {'agent3': {}}
    factory.pages = {'D001-P00002': page('D001-P00002', 2, pdf_sha256='pdf'),
        'D001-P00003': page('D001-P00003', 3, pdf_sha256='pdf', table_header_context=json.dumps([
            dict(context_page_id='D001-P00002', source_pdf_sha256='pdf')]))}
    factory.pages['D002-P00001'] = Unrelated(page('D002-P00001'))
    candidate = SimpleNamespace(source_unit_ids=['D001-P00003'], document_context_page_ids=[],
                                model_dump=lambda **kwargs: {'candidate_id': 'D001-A00001'})
    checkpoint = MatchingCheckpoints(factory)
    old = checkpoint.signature(candidate, [], False, 'D001')
    factory.pages['D001-P00002']['source_text'] += ' Changed header.'
    assert checkpoint.signature(candidate, [], False, 'D001') != old
    factory.pages['D001-P00002']['source_id'] = 'D002'
    with pytest.raises(ValueError, match='another source'):
        checkpoint.signature(candidate, [], False, 'D001')


class Response:
    def __init__(self, output_text='{"decisions":[]}'):
        self.id, self.model, self.status = 'offline', 'test-model', 'completed'
        self.output_text = output_text
        self.usage = {'input_tokens':20, 'output_tokens':6, 'total_tokens':26}
    def model_dump(self, **kwargs):
        return vars(self)


@pytest.mark.parametrize('provider', ['openai','claude','local'])
@pytest.mark.parametrize('output_kind', ['validation','arbitration'])
def test_every_provider_receives_lossless_shared_criteria_and_matching_wire(tmp_path, provider, output_kind):
    from policy_mapping_v2.matching.automatic_review import PositionVote
    output_model = MappingValidationOutput if output_kind == 'validation' else PositionVote
    answer = '{"decisions":[]}' if output_kind == 'validation' else json.dumps(
        {'selected_position':'REVIEW','explanation':'The source supports the controlled review position.'})
    requests = []
    def create(**wire):
        requests.append(deepcopy(wire))
        if provider == 'claude':
            return {'id':'offline', 'model':'claude-test', 'stop_reason':'end_turn',
                'content':[{'type':'text','text':json.dumps({'response_json':answer})}],
                'usage':{'input_tokens':20,'output_tokens':6}}
        return Response(answer)
    client = SimpleNamespace(responses=SimpleNamespace(create=create), messages=SimpleNamespace(create=create),
                             create=create, close=lambda:None)
    params = dict(provider=provider, model='claude-test' if provider=='claude' else 'gpt-6-luna',
                  timeout_seconds=10, max_output_tokens=1000, reasoning_effort=None, attempts=1)
    logger = DurableAuditLogger(run_id='offline-validation', directory=tmp_path)
    factory = AgentFactory(settings={'agents':{'agent5':params},'include_images':False},
        profile={'sha256':'profile','rules_version':'offline','instructions':{}}, run_dir=tmp_path, logger=logger,
        api_keys={provider:'offline-key'}, documents=[], client_factory=lambda *_:client)
    criterion = dict(roadmap_action_number='0A', domain='Data',
        required_object=['Exact object'], outcome_required='Source quantity is 17.7, never 177.',
        qualifiers=['Keep every qualifier unchanged.']*30)
    candidates = [dict(candidate_id=f'A{i}', roadmap_options=[deepcopy(criterion)],
        roadmap_shortlist_control={'original_python_shortlist':[deepcopy(criterion)],
            'agents_3_4_supplied_roadmap_options':[deepcopy(criterion)]}) for i in range(2)]
    body = {'candidates':candidates, 'evidence_pages':[{'page_id':'P1','text':'Original source text 17.7.'}]}
    factory.call(agent_name='mapping_validation', agent_number=5, parameters=params, instructions='Apply full criteria.',
        input_items=[{'role':'user','content':[{'type':'input_text','text':json.dumps(body)}]}],
        output_model=output_model,
        audit_context={'workflow_stage':'mapping', 'pipeline_stage':'agent_5_mapping_validation','source_id':'D001'})
    call = read_json(next((tmp_path/'calls').glob('*.md')))
    saved = read_json(tmp_path/call['input_file'])
    compact = json.loads(saved['logical']['input'][0]['content'][0]['text'])
    assert compact['shared_roadmap_criteria'] == {'0A':criterion}
    assert compact['evidence_pages'] == body['evidence_pages']
    for candidate, original in zip(compact['candidates'], candidates):
        assert [compact['shared_roadmap_criteria'][ref] for ref in candidate['roadmap_options']] == original['roadmap_options']
        for field in ('original_python_shortlist','agents_3_4_supplied_roadmap_options'):
            assert [compact['shared_roadmap_criteria'][ref] for ref in candidate['roadmap_shortlist_control'][field]] == original['roadmap_shortlist_control'][field]
    assert requests == [saved['wire']]
    assert digest(saved) == call['input_sha256']
    assert 'shared_roadmap_criteria' in json.dumps(requests[0])
    assert len(json.dumps(compact)) < len(json.dumps(body))/2
    factory.close()
