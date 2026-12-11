"""No false omission passes, no repeated timeout audits, no paid API calls."""

from copy import deepcopy
import json

import pytest

from pdf_content_benchmark.audit import audit_page
from pdf_content_benchmark.config import ModelParameters, PreparationConfiguration
from pdf_content_benchmark.storage import digest
from .conftest import FakeClient, page
from .test_source_diagnostics import prepared, region
from .test_automatic_delivery import OmitNumber, run_auto
from .test_two_pass import paired


def source(texts, **overrides):
    return prepared([region(f"N{i}", text, 40, 100+12*i) for i, text in enumerate(texts)],
        source_comparison_version=2, **overrides)


@pytest.mark.parametrize("texts,output", [
    (["Safe food supports sus-", "tenance of life."], "Safe food supports sustenance of life."),
    (["Our deep-", "est gratitude."], "Our deepest gratitude."),
    (["Improve food safe-", "ty for 150 farmers."], "Improve food safety for 150 farmers."),
    (["A sus-", "tenance word and sus-", "tenance word."], "A sustenance word and sus-tenance word."),
    (["A sustenance word and sus-", "tenance word."], "A sustenance word and sus-tenance word."),
])
def test_supported_line_wraps_do_not_flag_missing_words_or_edit_outputs(texts, output):
    prep, extracted = source(texts), page(output)
    before = deepcopy((prep, extracted))
    audit = audit_page(extracted, prep)
    assert audit["native_text_agreement"]["missing_word_occurrences"] == 0
    assert audit["native_comparison"]["authoritative_text_changed"] is False
    assert (prep, extracted) == before


@pytest.mark.parametrize("output", [
    "Safe food supports sustenance of life for farmers.",  # Missing number.
    "Safe food supports sustenance for 150 farmers.",  # Missing words.
    "Safe food supports sustainance of life for 150 farmers.",  # Different spelling.
    "Safe food supports Sustenance of life for 150 farmers.",  # Different case.
])
def test_real_text_and_number_omissions_are_not_hidden(output):
    prep = source(["Safe food supports sus-", "tenance of life for 150 farmers."])
    assert audit_page(page(output), prep)["native_text_agreement"]["missing_word_occurrences"] > 0


def test_repeated_source_word_requires_repeated_output_occurrences():
    prep = source(["sus-", "tenance", "sus-", "tenance"])
    assert audit_page(page("sustenance"), prep)["native_text_agreement"]["missing_word_occurrences"] > 0
    assert audit_page(page("sustenance sustenance"), prep)["native_text_agreement"]["missing_word_occurrences"] == 0


@pytest.mark.parametrize("alter", ["column", "band", "far_apart", "no_geometry"])
def test_fragments_from_different_source_locations_cannot_be_joined(alter):
    prep = source(["sus-", "tenance"])
    rows = prep["source_regions"]
    if alter == "column": rows[0]["column"], rows[1]["column"] = 0, 1
    if alter == "band": rows[1]["band"] = 1
    if alter == "far_apart": rows[1]["bbox"].update(y0=300, y1=310)
    if alter == "no_geometry": rows[1]["bbox"] = None
    assert audit_page(page("sustenance"), prep)["native_text_agreement"]["missing_word_occurrences"] > 0


@pytest.mark.parametrize("texts,output", [(["CODE ABC-", "DEF"], "CODE ABCDEF"),
    (["Code AB1-", "CD2"], "Code AB1CD2"), (["Value 12-", "34"], "Value 1234")])
def test_codes_and_numbers_are_not_normalized(texts, output):
    assert audit_page(page(output), source(texts))["native_text_agreement"]["missing_word_occurrences"] > 0


def test_legacy_comparisons_keep_their_recorded_rules():
    prep = source(["sus-", "tenance"])
    prep.pop("source_comparison_version")
    assert audit_page(page("sustenance"), prep)["native_text_agreement"]["missing_word_occurrences"] == 2
    old = PreparationConfiguration().snapshot()
    old.pop("source_comparison_version")
    assert PreparationConfiguration.from_snapshot(old).source_comparison_version == 1


def test_timed_out_audit_does_not_repeat_attempts_or_rounds_and_delivers_native_fallback(tmp_path, pdf_bytes, entry):
    class TimeoutAudit(FakeClient):
        def create(self, **payload):
            self.requests.append(payload)
            raise TimeoutError("Offline page-100-style audit timeout")

    run, clients = run_auto(tmp_path, pdf_bytes, entry, OmitNumber, TimeoutAudit,
        native_text_priority=True, max_verification_rounds=3)
    state = run["workflow"]
    assert len(state["verifications"]) == 1
    assert len(state["verifications"][0]["calls"]) == 1
    call = state["verifications"][0]["calls"][0]
    assert call["error_category"] == "timeout" and call["retry_timeouts"] is False
    assert state["delivery"]["delivered_pages"] == [1, 2, 3]
    assert state["delivery"]["human_review_required"] is False
    assert state["delivery"]["pending_human_review_pages"] == []
    assert "10.5%" in str(state["assembly"]["document"]["pages"][0])
    assert sum(len(c.requests) for c in clients) == 7


def test_no_timeout_retry_even_if_more_api_attempts_were_explicitly_selected(paired):
    from pdf_content_benchmark.two_pass import verify_pages, automatic_verification_queue
    state = paired["workflow"]
    next(r for r in state["comparison"] if r["pdf_page_number"] == 2)["flags"] = ["native_text_disagreement"]
    state["configuration"]["verification_parameters"] = ModelParameters(reasoning_effort="medium", attempts=3).snapshot()
    class TimeoutAudit(FakeClient):
        def create(self, **payload):
            raise TimeoutError("Simulated audit timeout")
    verify_pages(paired, [2], client_factory=lambda *_: TimeoutAudit())
    assert len(state["verifications"][0]["calls"]) == 1
    assert 2 not in automatic_verification_queue(paired)
    state["configuration"].pop("retry_audit_timeouts")  # Legacy saved transport retains retry behavior.
    assert 2 in automatic_verification_queue(paired)
