from types import SimpleNamespace

from policy_mapping_workflow.bridge import WorkflowPipeline


def test_omission_ledger_preserves_amounts_original_quotes_and_target_periods():
    action = SimpleNamespace(candidate_id='D001-A00001', source_unit_ids=['D001-P00016'],
        atomic_measure='Invest in the programme', policy_action='Invest in the programme',
        model_dump=lambda **_: {'evidence_quote': 'investing a total of USD 5.26 billion',
            'instrument_type': 'Public investment', 'publisher': 'Ministry', 'year': '2022'})
    target = SimpleNamespace(candidate_id='D001-T00001', source_unit_ids=['D001-P00016'],
        atomic_measure='Coverage', target_description='Coverage', target='Reach 17.7 percent',
        model_dump=lambda **_: {'evidence_quote': 'Reach 17.7 percent by 2025/2026',
            'target_numeric_value': 17.7, 'units': 'percent', 'by_when': '2025/2026',
            'baseline_value': 0, 'baseline_year': '2021/2022'})
    mapping = SimpleNamespace(extraction=SimpleNamespace(actions=[action], targets=[target]),
        action_matches=[], target_matches=[], mapping_validations=[])
    ledger = WorkflowPipeline._ledger_summary(mapping)
    assert ledger[0]['wording'] == 'Invest in the programme'
    assert ledger[0]['evidence_quote'] == 'investing a total of USD 5.26 billion'
    assert ledger[0]['source_details']['instrument_type'] == 'Public investment'
    assert ledger[1]['source_details']['target_numeric_value'] == 17.7
    assert ledger[1]['source_details']['baseline_value'] == 0
    assert ledger[1]['source_details']['by_when'] == '2025/2026'
    assert ledger[1]['page_ids'] == ['D001-P00016']


def test_compact_ledger_removes_analysis_but_preserves_source_facts(monkeypatch):
    from copy import deepcopy
    from orchestrator import FiveAgentPolicyMappingPipeline
    raw=[{'candidate_id':'A1','page_ids':['P1'],'wording':'Fund irrigation','atomic_measure':'Fund irrigation',
        'match':{'outcome':'EXCLUDE','evaluated_options':[{'criteria':'x'*10000}],'explanation':'Long analysis'},
        'validation':{'decision':'REJECT','error_codes':['SOURCE'],'failed_gates':['G1'],'explanation':'Long reasoning'}}]
    monkeypatch.setattr(FiveAgentPolicyMappingPipeline,'_ledger_summary',staticmethod(lambda _:deepcopy(raw)))
    candidate=SimpleNamespace(candidate_id='A1',model_dump=lambda **_: {'evidence_quote':'Invest USD 5.26 billion',
        'target_numeric_value':17.7,'by_when':'2024/2030'})
    mapping=SimpleNamespace(extraction=SimpleNamespace(actions=[candidate],targets=[]))
    result=WorkflowPipeline._ledger_summary(mapping)
    assert result[0]['match']=={'outcome':'EXCLUDE'}
    assert result[0]['validation']['error_codes']==['SOURCE']
    assert result[0]['evidence_quote']=='Invest USD 5.26 billion'
    assert result[0]['source_details']['target_numeric_value']==17.7
    assert result[0]['source_details']['by_when']=='2024/2030'
    assert 'evaluated_options' in raw[0]['match']
