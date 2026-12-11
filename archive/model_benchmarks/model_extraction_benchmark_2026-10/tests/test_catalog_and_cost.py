import json
from types import SimpleNamespace

import pytest

from model_extraction_benchmark.catalog import UNAVAILABLE, estimate_cost, load_catalog, parse_model_document, refresh_catalog, sorted_model_ids

CARD = """# Account Model Model
account-model
Use the Responses API for tool calling.
reasoning.effort supports `low`, `medium` (default), and `high`.
Pricing
Text tokens
Per 1M tokens
Input
$2.00
Cached input
$0.20
Output
$8.00
Modalities
Text
Input and output
Image
Input only
Audio
Not supported
Features
Structured outputs
Supported
"""


def test_official_card_rates_and_capabilities():
    entry = parse_model_document("account-model", CARD, "https://developers.openai.com/api/docs/models/account-model", "2026-10-06")
    assert entry["pricing"]["status"] == "verified"
    assert entry["pricing"]["input"] == 2
    assert entry["benchmark_supported"] is True
    assert entry["reasoning_efforts"] == ["low", "medium", "high"]


def test_ambiguous_prices_are_never_guessed():
    ambiguous = CARD.replace("Output\n$8.00", "Output\n$8.00\nOutput\n$16.00")
    assert parse_model_document("account-model", ambiguous, "official", "now")["pricing"]["status"] == UNAVAILABLE


def test_merely_listing_responses_endpoint_is_unverified():
    card = CARD.replace("Use the Responses API for tool calling.", "Endpoints\nv1/responses")
    assert parse_model_document("account-model", card, "official", "now")["benchmark_supported"] is None


def test_unsupported_vision_is_reported():
    card = CARD.replace("Image\nInput only", "Image\nNot supported")
    assert parse_model_document("account-model", card, "official", "now")["benchmark_supported"] is False


def test_cached_token_cost_is_not_double_counted():
    price = {"status": "verified", "input": 2, "cached_input": 0.2, "output": 8}
    calls = [{"usage": {"input_tokens": 1000, "cached_input_tokens": 250, "output_tokens": 100}}]
    cost = estimate_cost(price, calls, 2, 4)
    assert cost["input_cost"] == pytest.approx(750 * 2 / 1e6)
    assert cost["cached_input_cost"] == pytest.approx(250 * 0.2 / 1e6)
    assert cost["total_estimated_cost"] == pytest.approx(0.00235)
    assert cost["cost_per_page"] == pytest.approx(0.00235 / 2)
    assert cost["cost_per_record"] == pytest.approx(0.00235 / 4)


@pytest.mark.parametrize("price,calls", [
    ({"status": UNAVAILABLE}, []),
    ({"status": "verified", "input": 2, "output": 8}, [{"usage": None}]),
    ({"status": "verified", "input": 2, "output": 8}, [{"usage": {"input_tokens": 100, "cached_input_tokens": 20, "output_tokens": 10}}]),
    ({"status": "verified", "input": 2, "output": 8, "base_tier_max_input_tokens": 50}, [{"usage": {"input_tokens": 100, "output_tokens": 10}}]),
])
def test_unverified_totals_stay_unavailable(price, calls):
    assert estimate_cost(price, calls, 1, 0)["total_estimated_cost"] is None


def test_cache_survives_account_authentication_failure(tmp_path):
    path = tmp_path / "catalog.json"
    client = SimpleNamespace(models=SimpleNamespace(list=lambda: [SimpleNamespace(id="account-model")]))
    first = refresh_catalog(client, path, fetcher=lambda url: CARD, include_documentation=True)
    assert first["models"][0]["pricing"]["status"] == "verified"
    def failing():
        raise RuntimeError("API authentication failed")
    result = refresh_catalog(SimpleNamespace(models=SimpleNamespace(list=failing)), path)
    assert result["cached"] is True
    assert result["models"] == first["models"]
    assert load_catalog(path)["models"] == first["models"]


def test_documentation_failure_preserves_last_good_prices(tmp_path):
    path = tmp_path / "catalog.json"
    client = SimpleNamespace(models=SimpleNamespace(list=lambda: [SimpleNamespace(id="account-model")]))
    first = refresh_catalog(client, path, fetcher=lambda url: CARD, include_documentation=True)
    def unavailable(url):
        raise RuntimeError("Documentation offline")
    second = refresh_catalog(client, path, fetcher=unavailable, include_documentation=True)
    assert second["models"][0]["pricing"] == first["models"][0]["pricing"]
    assert second["models"][0]["documentation_cached"]


def test_fine_tuned_or_undocumented_id_has_unavailable_prices(tmp_path):
    client = SimpleNamespace(models=SimpleNamespace(list=lambda: [SimpleNamespace(id="ft:account:model")]))
    catalog = refresh_catalog(client, tmp_path / "catalog.json", fetcher=lambda url: CARD, include_documentation=True)
    assert catalog["models"][0]["pricing"]["status"] == UNAVAILABLE


def test_corrupt_cache_is_safe(tmp_path):
    path = tmp_path / "catalog.json"
    path.write_text("bad JSON")
    assert load_catalog(path)["models"] == []


def test_markdown_price_table_is_header_driven():
    table = CARD.replace("Input\n$2.00\nCached input\n$0.20\nOutput\n$8.00", "| Input | Cached input | Output |\n| --- | --- | --- |\n| $2.00 | $0.20 | $8.00 |\n")
    result = parse_model_document("account-model", table, "official", "now")
    assert result["pricing"]["status"] == "verified"
    assert result["pricing"]["output"] == 8.0


def test_html_fallback_when_markdown_source_fails(tmp_path):
    client = SimpleNamespace(models=SimpleNamespace(list=lambda: [SimpleNamespace(id="account-model")]))
    def fetch(url):
        if url.endswith(".md"):
            raise RuntimeError("Markdown endpoint unavailable")
        return CARD
    result = refresh_catalog(client, tmp_path / "catalog.json", fetcher=fetch, include_documentation=True)
    assert result["models"][0]["pricing"]["status"] == "verified"


def test_api_keys_are_redacted_from_authentication_logs(tmp_path):
    def failing():
        raise RuntimeError("Invalid API key sk-test-secret-123456789")
    client = SimpleNamespace(models=SimpleNamespace(list=failing))
    result = refresh_catalog(client, tmp_path / "catalog.json")
    assert "sk-test" not in result["errors"][0]["error"]
    assert "redacted" in result["errors"][0]["error"]


def test_parsed_non_object_cache_is_safe(tmp_path):
    path = tmp_path / "catalog.json"
    path.write_text("[]")
    assert load_catalog(path)["models"] == []


def test_model_names_refresh_never_fetches_pricing_or_documentation(tmp_path):
    client = SimpleNamespace(models=SimpleNamespace(list=lambda: [SimpleNamespace(id=m) for m in [
        "gpt-5.6-sol", "gpt-6-luna", "gpt-6.1-sol", "gpt-4.1", "gpt-6.1-sol"]]))
    def no_documentation(url):
        pytest.fail("Names-only refresh fetched documentation or pricing")
    catalog = refresh_catalog(client, tmp_path / "catalog.json", fetcher=no_documentation)
    assert [m["name"] for m in catalog["models"]] == ["gpt-6.1-sol", "gpt-6-luna", "gpt-5.6-sol", "gpt-4.1"]
    assert catalog["refresh_scope"] == "model_names_only"
    assert len(catalog["sources"]) == 1
    assert all(m["pricing"]["status"] == UNAVAILABLE for m in catalog["models"])


def test_version_sort_is_numeric_and_accepts_future_versions():
    values = ["gpt-6.2-sol", "gpt-5.9", "gpt-6.1-sol", "gpt-6.10-sol", "gpt-5.10", "gpt-6-luna", "o3", "o4-mini", "text-embedding-3-small"]
    ordered = sorted_model_ids(values)
    assert ordered[:6] == ["gpt-6.10-sol", "gpt-6.2-sol", "gpt-6.1-sol", "gpt-6-luna", "gpt-5.10", "gpt-5.9"]
    assert ordered.index("o4-mini") < ordered.index("o3")


def test_names_refresh_preserves_existing_price_snapshot_without_refreshing_it(tmp_path):
    path = tmp_path / "catalog.json"
    client = SimpleNamespace(models=SimpleNamespace(list=lambda: [SimpleNamespace(id="account-model")]))
    previous = refresh_catalog(client, path, fetcher=lambda url: CARD, include_documentation=True)
    current = refresh_catalog(client, path, fetcher=lambda url: pytest.fail("Unexpected docs request"))
    assert current["models"][0]["pricing"] == previous["models"][0]["pricing"]
    assert current["models"][0]["name"] == "account-model"
