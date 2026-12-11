"""A live canary can reuse frozen source evidence without previous model answers."""
from copy import deepcopy
import pytest
from pdf_content_benchmark.validation.live_two_pass_smoke import source_catalog


def test_pristine_prepared_source_keeps_exact_luna_and_pricing():
    source = {"models": [], "requested_models": [
        {"catalog": {"model_id": "gpt-6-luna", "case_id": "C0001", "pricing": {"status": "verified", "input": .2}}}]}
    before = deepcopy(source)
    result = source_catalog(source)
    assert result == {"model_id": "gpt-6-luna", "pricing": {"status": "verified", "input": .2}}
    assert source == before


def test_another_model_cannot_substitute_for_the_frozen_luna_entry():
    with pytest.raises(ValueError, match="exact Luna"):
        source_catalog({"models": [], "requested_models": [{"catalog": {"model_id": "different-model"}}]})
