"""Stage 3/4 extraction must not lose a page because one candidate fails a format rule.

Regression for Kenya Vision 2030 run 2026-11-25_23-33-15: PDF p. 18 failed Agent 2 eight
times on "Build Tier 1 retail markets" (a name, not a target value) and "Build one free
trade port" (a number word). Every valid target on the page was discarded each time.
"""
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from policy_mapping_v2.core.schemas import (
    ChunkTargetExtractionOutput,
    ExtractedPolicyTargetDraft,
    numeric_values_outside_designations,
)
from policy_mapping_v2.workflow.response_normalization import (
    normalize_policy_response,
    quarantine_invalid_items,
)

FIXTURE = Path(__file__).parent / 'fixtures' / 'kenya_vision_2030_p18_target_response.json'


def p18():
    return json.loads(FIXTURE.read_text())


@pytest.mark.parametrize('text', ['Build Tier 1 retail markets', 'Complete Phase 2 of the irrigation scheme',
                                  'Implement Kenya Vision 2030 flagships', 'Report on SDG 2 indicators',
                                  'Vaccinate against COVID-19', 'Apply Schedule 3 standards'])
def test_named_designations_are_not_target_values(text):
    assert numeric_values_outside_designations(text) == []


@pytest.mark.parametrize('text', ['Build 10 retail markets', 'Increase forest cover by 2030',
                                  'Plan 5 new markets', 'Raise share to 15%', 'Build Tier 1 markets in 3 towns'])
def test_real_numbers_in_descriptions_are_still_rejected(text):
    assert numeric_values_outside_designations(text)


def test_number_word_is_written_as_digits_only_when_it_equals_the_numeric_value():
    raw = {'targets': [
        {'proposed_target_description': 'Build a free trade port', 'target': 'Build one free trade port',
         'target_numeric_value': 1},
        {'proposed_target_description': 'Attract international hotels', 'target': 'Attract five hotels',
         'target_numeric_value': 4},
        {'proposed_target_description': 'Build ports', 'target': 'Build one or two ports', 'target_numeric_value': 1},
    ]}
    values, changes = normalize_policy_response(raw, ChunkTargetExtractionOutput)
    assert values['targets'][0]['target'] == 'Build 1 free trade port'
    assert values['targets'][1]['target'] == 'Attract five hotels'     # mismatch: unchanged
    assert values['targets'][2]['target'] == 'Build one or two ports'  # ambiguous: unchanged
    assert [c['reason_code'] for c in changes if 'NUMBER_WORD' in c['reason_code']] == ['TARGET_NUMBER_WORD_NORMALIZED']


def test_real_p18_response_now_validates_with_all_sixteen_targets():
    values, _ = normalize_policy_response(p18(), ChunkTargetExtractionOutput, scale_baselines=True)
    parsed = ChunkTargetExtractionOutput.model_validate(values)
    assert len(parsed.targets) == 16
    assert parsed.targets[0].target_description == 'Build Tier 1 retail markets'
    assert parsed.targets[4].target == 'Build 1 free trade port'


def test_invalid_item_is_quarantined_and_siblings_are_kept():
    raw = p18()
    raw['targets'][1]['proposed_target_description'] = 'Create 10 wholesale hubs'  # genuine rule breach
    values, _ = normalize_policy_response(raw, ChunkTargetExtractionOutput, scale_baselines=True)
    with pytest.raises(ValidationError) as error:
        ChunkTargetExtractionOutput.model_validate(values)
    repaired, changes = quarantine_invalid_items(values, ChunkTargetExtractionOutput, error.value)
    parsed = ChunkTargetExtractionOutput.model_validate(repaired)
    assert len(parsed.targets) == 15
    rejection = parsed.rejected_candidates[-1]
    assert rejection.rejection_code.value == 'HUMAN_REVIEW_REQUIRED'
    assert 'Create 10 wholesale hubs' in rejection.explanation and 'numeric' in rejection.explanation
    assert rejection.evidence_quote and rejection.source_unit_ids == ['D001-P00018']
    assert parsed.completion.processed_page_ids == ['D001-P00018']
    assert changes[0]['reason_code'] == 'INVALID_CANDIDATE_QUARANTINED'


def test_completion_errors_are_never_quarantined():
    raw = p18()
    raw['completion'] = {'chunk_id': 'x'}
    values, _ = normalize_policy_response(raw, ChunkTargetExtractionOutput)
    with pytest.raises(ValidationError) as error:
        ChunkTargetExtractionOutput.model_validate(values)
    assert quarantine_invalid_items(values, ChunkTargetExtractionOutput, error.value) is None


def test_non_extraction_outputs_are_never_quarantined():
    with pytest.raises(ValidationError) as error:
        ExtractedPolicyTargetDraft.model_validate({})
    assert quarantine_invalid_items({}, ExtractedPolicyTargetDraft, error.value) is None
