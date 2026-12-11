"""Kenya Vision 2030 run 2026-11-26_09-25-31: PARTIAL exports and compound targets.

Stage 1 left PDF p. 9 (a full-page photo, no text) and p. 17 (two columns, clean text read out of
order) unresolved forever, which marked every export PARTIAL. Agent 2 kept ranges and count+capacity
pairs in one row although its rules require separate candidates.
"""
from types import SimpleNamespace

import pytest

from policy_mapping_v2.core.schemas import ChunkTargetExtractionOutput
from policy_mapping_v2.extraction import text_quality as tq
from policy_mapping_v2.workflow.response_normalization import normalize_policy_response


def block(identity, kind, x0, y0, x1, y1, text='', order=0):
    return {'block_id': identity, 'pdf_page_number': 9, 'block_type': kind, 'reading_order': order, 'text': text,
            'heading_level': None, 'list_items': [], 'bbox': dict(x0=x0, y0=y0, x1=x1, y1=y1),
            'source_region_ids': ['r'], 'extraction_method': 'mixed', 'uncertainty_notes': [],
            'source_image_ref': None, 'visual_extraction_notes': '', 'estimated_chart_values': [], 'table': None}


def page(blocks, notes=(), status='partial', number=9):
    for b in blocks: b['pdf_page_number'] = number
    return {'schema_version': 'pdf-content-v1', 'pdf_page_number': number, 'printed_page_label': None,
            'status': status, 'blocks': blocks, 'uncertainty_notes': list(notes)}


class Pixmap:
    width, height = 2000, 2800
    def save(self, path): open(path, 'wb').write(b'')


ORIGINAL = SimpleNamespace(rect=SimpleNamespace(width=500.0, height=708.0), get_pixmap=lambda **_: Pixmap())


def repairer(lines):
    engine = SimpleNamespace(recognize=lambda path: lines, snapshot={'engine': 'fake'})
    r = object.__new__(tq.TextRepairer)
    r.settings = {'enabled': True, 'dpi': 300, 'vision_fallback': False, 'max_vision_pages': 0}
    r.engine, r.vision, r.vision_pages, r.check_cancel = engine, None, 0, lambda: None
    return r


def photo_page():
    image = block('P00009-B00001', 'image', 0, 0, 498, 708)
    image['uncertainty_notes'] = ['Empty Docling conversion; visual source content remains unresolved.']
    return page([image], ['Empty Docling conversion: original visual content retained; transcription remains unresolved.'])


def test_photo_page_with_no_detected_text_is_verified_image_only(tmp_path):
    fixed, record = repairer([]).repair(photo_page(), ORIGINAL, tmp_path)
    assert fixed['status'] == 'complete' and record['status'] == 'repaired'
    assert any(n.startswith('Verified image-only page') for n in fixed['uncertainty_notes'])
    assert fixed['blocks'][0]['visual_extraction_notes'].startswith('Verified image-only')
    assert not tq.assess(fixed)['needs_repair']
    assert record['attempts'][0]['outcome'] == 'verified_image_only'


def test_image_page_where_ocr_detects_text_is_not_waved_through(tmp_path):
    lines = [{'polygon': [[10, 10], [900, 10], [900, 60], [10, 60]], 'text': 'Scanned policy text', 'confidence': .4}]
    fixed, record = repairer(lines).repair(photo_page(), ORIGINAL, tmp_path)
    assert not any(n.startswith('Verified image-only page') for n in fixed['uncertainty_notes'])
    assert all(a.get('outcome') != 'verified_image_only' for a in record['attempts'])


def two_column_page():
    text = 'Flagship project text that is long enough to count as body prose for the order check.'
    return page([block('B1', 'list', 42, 68, 241, 110, text + ' one', 0),
                 block('B2', 'list', 42, 200, 241, 260, text + ' three', 1),
                 block('B3', 'list', 42, 120, 241, 190, text + ' two', 2),
                 block('B4', 'paragraph', 257, 60, 455, 200, text + ' right', 3)], number=17)


def test_column_order_is_a_pure_permutation_that_fixes_reading_order(tmp_path):
    source = two_column_page()
    assert tq.ORDER_REASON in tq.assess(source)['reasons']
    fixed, record = repairer([]).repair(source, ORIGINAL, tmp_path)
    assert [b['block_id'] for b in fixed['blocks']] == ['B1', 'B3', 'B2', 'B4']
    assert sorted(b['text'] for b in fixed['blocks']) == sorted(b['text'] for b in source['blocks'])
    assert fixed['status'] == 'complete' and record['attempts'][0]['method'] == 'column_reading_order'
    assert len(record['attempts']) == 1  # no OCR replacement needed


def target(description, text, value, units, **extra):
    return {'proposed_target_description': description, 'target': text, 'target_numeric_value': value,
            'units': units, 'proposed_target_context': 'Absolute increase target value', 'proposed_domain': 'Livestock',
            'evidence_span': 'The planning and implementation of 4-5 Disease Free Zones.', 'locator': 'PDF p. 17',
            'page_ids': ['D002-P00017'], 'atomic_measure': 'Disease Free Zones', **extra}


def output(*targets):
    return {'completion': {'chunk_id': 'c', 'assigned_page_ids': ['D002-P00017'], 'processed_page_ids': ['D002-P00017'],
                           'failed_or_unresolved_page_ids': [], 'completion_status': 'COMPLETE'},
            'targets': list(targets), 'rejected_candidates': []}


def split(*targets):
    values, changes = normalize_policy_response(output(*targets), ChunkTargetExtractionOutput, target_context=True)
    return ChunkTargetExtractionOutput.model_validate(values).targets, changes


def test_range_becomes_two_valid_bound_candidates():
    rows, changes = split(target('Plan and implement Disease Free Zones', 'planning and implementation of 4–5 Disease Free Zones',
                                 4, 'Disease Free Zones; range 4–5'))
    assert [(r.target_numeric_value, r.units) for r in rows] == [(4, 'Disease Free Zones'), (5, 'Disease Free Zones')]
    assert rows[0].target.endswith('(range lower bound)') and rows[1].target_description.endswith('(upper bound)')
    assert [c['reason_code'] for c in changes if 'SPLIT' in c['reason_code']] == ['TARGET_RANGE_SPLIT']


def test_count_and_capacity_become_two_valid_candidates():
    rows, _ = split(target('Construct medium-sized multi-purpose dams', 'to 22 dams with a total capacity of 2 billion m³',
                           22, 'dams; total capacity 2 billion m³'))
    assert [(r.target, r.target_numeric_value, r.units) for r in rows] == [
        ('to 22 dams', 22, 'dams'), ('2 billion m³ total capacity', 2e9, 'm³')]
    assert rows[1].target_description == 'Construct medium-sized multi-purpose dams: total capacity'


@pytest.mark.parametrize('text,value,baseline', [
    ('Increase from 140,000 to 300,000 hectares', 300000, 140000),   # baseline change, not a range
    ('Implement during 2008-2012', 1, None),                         # years
    ('create at least 10 wholesale hubs', 10, None),
    ('Build 3-5 markets', 4, None),                                   # value is neither bound: leave for review
])
def test_other_targets_are_left_alone(text, value, baseline):
    rows, changes = split(target('Create things', text, value, 'units', baseline_value=baseline))
    assert len(rows) == 1 and not [c for c in changes if 'SPLIT' in c['reason_code']]


def test_split_runs_only_on_v5_profiles():
    values, _ = normalize_policy_response(output(target('Plan zones', '4–5 zones', 4, 'zones')), ChunkTargetExtractionOutput)
    assert len(values['targets']) == 1
