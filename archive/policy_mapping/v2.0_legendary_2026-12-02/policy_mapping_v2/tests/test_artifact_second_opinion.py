"""Reverse-side show-through on Livestock Bill p. 64 (block P00064-B00042).

Threshold 0.90 (lowered from 0.95 on 26 Nov); a second opinion covers 0.85-0.90.

The 20 Nov source-content assessment classifies it as a scan artifact. In 12 runs the model reported
0.96-0.98 confidence and the page was complete; in two runs it reported 0.90 / 0.93 with the same
verdict and the hard 0.95 cut left the page partial, so the export was PARTIAL. Between 0.85 and 0.95 an
independent second classification must now agree. Fixture: the real page and the 0.93 decision from
run 2026-11-26_09-25-31.
"""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from policy_mapping_v2.extraction import text_quality as tq

FIXTURE = Path(__file__).parent / 'fixtures' / 'livestock_p64_show_through.json'
BLOCK = 'P00064-B00042'


@pytest.fixture(autouse=True)
def measured_rectangles(monkeypatch):
    if type(tq.fitz).__name__ == 'MagicMock':  # environments without PyMuPDF
        monkeypatch.setattr(tq, 'rectangle', lambda b: SimpleNamespace(height=b['y1'] - b['y0']))


def load():
    data = json.loads(FIXTURE.read_text())
    return data['page'], tq.TextPatches.model_validate(data['response'])


def block(page):
    return next(b for b in page['blocks'] if b['block_id'] == BLOCK)


def test_real_decision_at_093_is_accepted_on_its_own():
    page, response = load()
    decision = response.repairs[0]
    assert decision.classification_confidence == pytest.approx(.93)
    assert not tq.needs_second_opinion(page, decision)
    fixed, unresolved = tq.apply_patches(page, [BLOCK], response)
    assert unresolved == [] and tq.confirmed_artifact(block(fixed))
    assert 'corroborating_decision' not in tq.confirmed_artifact(block(fixed))


def at(response, confidence):
    return response.model_copy(update={'repairs': [response.repairs[0].model_copy(
        update={'classification_confidence': confidence})]})


def test_decision_between_085_and_090_needs_a_second_opinion():
    page, response = load()
    low = at(response, .87)
    assert tq.needs_second_opinion(page, low.repairs[0])
    assert tq.artifact_rejection(block(page), low.repairs[0], page)


def test_agreeing_second_opinion_confirms_the_artifact():
    page, response = load()[0], at(load()[1], .87)
    second = response.repairs[0].model_copy(update={'classification_confidence': .90})
    fixed, unresolved = tq.apply_patches(page, [BLOCK], response, {BLOCK: second})
    artifact = block(fixed)
    receipt = tq.confirmed_artifact(artifact)
    assert unresolved == [] and artifact['text'] == '' and receipt
    assert receipt['corroborating_decision']['classification_confidence'] == pytest.approx(.90)
    assert not tq.assess(fixed)['needs_repair']


@pytest.mark.parametrize('update', [
    {'content_assessment': 'uncertain'},
    {'foreground_text_present': True},
    {'classification_confidence': .80},
    {'surrounding_content_complete': False},
])
def test_disagreeing_or_weak_second_opinion_keeps_the_text(update):
    page, response = load()[0], at(load()[1], .87)
    second = response.repairs[0].model_copy(update=update)
    fixed, unresolved = tq.apply_patches(page, [BLOCK], response, {BLOCK: second})
    assert unresolved == [BLOCK] and block(fixed)['text']


def test_low_first_confidence_is_never_rescued():
    page, response = load()
    weak = response.model_copy(update={'repairs': [response.repairs[0].model_copy(update={'classification_confidence': .80})]})
    assert not tq.needs_second_opinion(page, weak.repairs[0])
    fixed, unresolved = tq.apply_patches(page, [BLOCK], weak, {BLOCK: response.repairs[0]})
    assert unresolved == [BLOCK]


def test_receipt_without_second_opinion_below_090_is_not_a_confirmed_artifact():
    page, response = load()[0], at(load()[1], .87)
    second = response.repairs[0].model_copy(update={'classification_confidence': .90})
    fixed, _ = tq.apply_patches(page, [BLOCK], response, {BLOCK: second})
    artifact = block(fixed)
    marker = tq.ARTIFACT_MARKER
    receipt = json.loads(artifact['visual_extraction_notes'][len(marker):])
    receipt.pop('corroborating_decision')
    artifact['visual_extraction_notes'] = marker + json.dumps(receipt)
    assert tq.confirmed_artifact(artifact) is None


def test_repair_asks_once_more_with_a_distinct_request(tmp_path):
    page, response = load()
    calls = []
    response = at(response, .87)
    def vision(current, original, identities, review=1):
        calls.append((list(identities), review))
        if review == 1:
            return response
        return tq.TextPatches(repairs=[response.repairs[0].model_copy(update={'classification_confidence': .91})])
    def no_ocr(path):
        raise RuntimeError('local OCR unavailable in this test')
    repairer = object.__new__(tq.TextRepairer)
    repairer.settings = {'enabled': True, 'dpi': 300, 'vision_fallback': True, 'max_vision_pages': 5}
    repairer.engine = SimpleNamespace(recognize=no_ocr, snapshot={})
    repairer.vision, repairer.vision_pages, repairer.check_cancel = vision, 0, lambda: None
    class Pixmap:
        width, height = 2000, 2800
        def save(self, path): Path(path).write_bytes(b'')
    original = SimpleNamespace(rect=SimpleNamespace(width=595.0, height=842.0), get_pixmap=lambda **_: Pixmap())
    page['status'] = 'partial'
    fixed, record = repairer.repair(page, original, tmp_path)
    assert calls == [([BLOCK], 1), ([BLOCK], 2)]
    assert any(a['method'] == 'source_image_second_opinion' for a in record['attempts'])
    assert tq.confirmed_artifact(block(fixed))
