"""An invalid Agent 5 recovery reply must not fail a whole document (run 2026-11-26_11-06-13).

The reply skipped or repeated a supplied Roadmap option; validate_review raised ValueError out of
recover_decision and Stage 6 failed for all 83 Livestock Bill pages.
"""
from types import SimpleNamespace

import pytest

from policy_mapping_v2.core.schemas import ErrorCode, MappingValidationDecision, MatchOutcome
from policy_mapping_v2.matching import automatic_review, mapping_recovery


ITEM = {'candidate_id': 'D001-A00001', 'candidate_type': 'policy_action', 'source_id': 'D001',
        'source_unit_ids': ['D001-P00010'], 'roadmap_options': [], 'initial_match_decision': {}}


def decision(code='1J'):
    return MappingValidationDecision(candidate_id='D001-A00001', candidate_type='policy_action', decision='APPROVE',
                                     validated_outcome='Medium', roadmap_action_number=code, explanation='ok')


class Reply:
    corrected_instrument_type = None
    def model_dump(self, mode=None):
        return {}


def run(monkeypatch, outcomes):
    """``outcomes``: per review number, a decision or an exception to raise."""
    events, numbers = [], []
    class Log:
        def log_event(self, **kwargs): events.append(kwargs)
    class Agent:
        def structured_call(self, input_items, output_model, audit_context):
            numbers.append(audit_context['review_number'])
            return Reply()
    pipeline = SimpleNamespace(_workflow_context={'roadmap_snapshot': [{'roadmap_action_number': '1J'}]},
        _new_agent=lambda *a, **k: Agent(), _audit=lambda: Log(), api_key='k',
        models=SimpleNamespace(agent_5_model='m', agent_5_reasoning='high'), agent_factory=None)
    def validate(reply, ticket, catalog, **_):
        outcome = outcomes[numbers[-1]]
        if isinstance(outcome, Exception):
            raise outcome
        return SimpleNamespace(decision=outcome)
    monkeypatch.setattr(mapping_recovery, 'validate_review', validate)
    monkeypatch.setattr(mapping_recovery, 'ExclusionReview', SimpleNamespace(model_validate=lambda value: Reply()))
    monkeypatch.setattr(mapping_recovery, 'independent_instrument_enabled', lambda pipeline: False)
    monkeypatch.setattr(automatic_review, 'build_candidate_context', lambda **kw: [])
    return automatic_review.recover_decision(pipeline, dict(ITEM), {}), numbers, events


BAD = ValueError('Focused review must assess every supplied criterion exactly once')


def test_invalid_first_reply_is_retried_and_agreement_stands(monkeypatch):
    result, numbers, events = run(monkeypatch, {1: BAD, 3: decision(), 2: decision()})
    assert numbers == [1, 3, 2] and result.roadmap_action_number == '1J'
    assert any(e['event_type'] == 'AUTOMATIC_RECOVERY_REPLY_INVALID' for e in events)


def test_one_valid_review_decides_when_the_other_stays_invalid(monkeypatch):
    result, numbers, _ = run(monkeypatch, {1: decision('1C'), 2: BAD, 4: BAD})
    assert numbers == [1, 2, 4] and result.roadmap_action_number == '1C'


def test_all_invalid_marks_one_candidate_unresolved_instead_of_raising(monkeypatch):
    result, numbers, _ = run(monkeypatch, {1: BAD, 3: BAD, 2: BAD, 4: BAD})
    assert numbers == [1, 3, 2, 4]
    assert result.validated_outcome == MatchOutcome.EXCLUDE
    assert ErrorCode.HUMAN_REVIEW_REQUIRED in result.error_codes
    assert 'exactly once' in result.explanation
