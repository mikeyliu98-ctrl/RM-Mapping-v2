import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from pdf_content_benchmark.validation.difficult_pages_pilot import (
    PAGES, PilotBudget, model_entry_from_document,
)


def payload(number, name="PageExtraction"):
    return {"input": [{"content": [{"text": json.dumps({"assigned_pdf_page_number": number})}]}],
        "text": {"format": {"name": name}}}


def test_budget_checks_page_and_schema_before_reservation():
    budget = PilotBudget()
    for bad in [payload(1), payload(2, "PolicyExtraction")]:
        with pytest.raises(ValueError): budget.reserve(bad)
    assert sum(budget.counts.values()) == 0


def test_exact_eighteen_request_bound_and_page_caps():
    budget = PilotBudget()
    for number in PAGES:
        budget.reserve(payload(number))
        budget.reserve(payload(number))
        with pytest.raises(ValueError): budget.reserve(payload(number))
    for number in PAGES:
        budget.reserve(payload(number, "PageVerification"))
        with pytest.raises(ValueError): budget.reserve(payload(number, "PageVerification"))
    assert budget.counts == {"primary": 12, "verification": 6}


def test_concurrent_reservations_cannot_exceed_page_cap():
    budget = PilotBudget()
    def reserve(_):
        try: budget.reserve(payload(2, "PageVerification")); return True
        except ValueError: return False
    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(reserve, range(20))) == 1


def test_verification_phase_seeded_from_prior_paid_calls():
    budget = PilotBudget(primary=12)
    with pytest.raises(ValueError): budget.reserve(payload(2))
    for number in PAGES: budget.reserve(payload(number, "PageVerification"))
    assert sum(budget.counts.values()) == 18


def test_authorized_subset_refuses_deferred_pages_and_has_smaller_budget():
    budget = PilotBudget(pages=[2, 7, 13, 40])
    for number in [24, 34]:
        with pytest.raises(ValueError): budget.reserve(payload(number))
    for number in [2, 7, 13, 40]:
        budget.reserve(payload(number)); budget.reserve(payload(number))
        budget.reserve(payload(number, "PageVerification"))
    assert sum(budget.counts.values()) == 12


DOC = """# GPT-6 Luna Model
reasoning.effort supports low, medium.
### Text tokens
| Metric | Price | Unit |
| --- | ---: | --- |
| Input | $0.1 | 1M tokens |
| Cached input | $0.01 | 1M tokens |
| Cache writes | $0.125 | 1M tokens |
| Output | $0.5 | 1M tokens |
Prompts with more than 272K input tokens are priced differently.
## Endpoints
Use the Responses API.
"""
URL = "https://developers.openai.com/api/docs/models/gpt-6-luna"


def test_current_official_table_is_exact_model_verified_snapshot():
    pricing = model_entry_from_document(DOC, URL, "2026-10-09")["pricing"]
    assert pricing["status"] == "verified"
    assert (pricing["input"], pricing["cached_input"], pricing["output"]) == (.1, .01, .5)
    assert pricing["cache_write"] == .125
    assert pricing["base_tier_max_input_tokens"] == 272000
    assert pricing["documentation_sha256"]


@pytest.mark.parametrize("document", [DOC.replace("1M tokens", "1K tokens"), DOC.replace(
    "| Output | $0.5 | 1M tokens |", ""), DOC.replace("## Endpoints", "| Input | $0.2 | 1M tokens |\n## Endpoints")])
def test_ambiguous_or_wrong_unit_prices_stay_unverified(document):
    assert model_entry_from_document(document, URL, "2026-10-09")["pricing"]["status"] != "verified"


def test_nonofficial_model_url_rejected():
    with pytest.raises(ValueError): model_entry_from_document(DOC, "https://example.org", "2026-10-09")
