"""Reuse verified discovery/pricing, but keep content caches separate."""

from copy import deepcopy
import json
import math
import re
from pathlib import Path
from threading import Lock
from policy_mapping_v2.model_catalog.catalog import sorted_model_ids, unknown_model as shared_unknown_model
from policy_mapping_v2.model_catalog import catalog as shared

from policy_mapping_v2.pdf_content.config import CACHE
from policy_mapping_v2.pdf_content.storage import atomic_json, digest

PRICING_PARSER_VERSION = "content-official-metric-pricing-v2"
COST_VERSION = "content-cache-partition-cost-v1"


def _observed(entry):
    """Use exact recorded API support only when documentation leaves it unknown."""
    entry = deepcopy(entry)
    evidence = json.loads((Path(__file__).with_name("observed_capabilities.json")).read_text())
    observed = evidence.get(entry["model_id"])
    if observed and not entry.get("reasoning_efforts"):
        entry["reasoning_efforts"] = list(observed["reasoning_efforts"])
        entry["reasoning_support_basis"] = observed
    return entry


def unknown_model(model_id):
    return _observed(shared_unknown_model(model_id))


def _catalog(catalog):
    catalog = deepcopy(catalog)
    catalog["models"] = [_observed(entry) for entry in catalog.get("models", [])]
    return catalog


def load_catalog(path=None):
    return _catalog(shared.load_catalog(path or CACHE / "catalog.json"))


def parse_model_document(model_id, source, url, refreshed_at):
    """Extend the shared parser with one unambiguous Metric/Price/Unit table."""
    entry = shared.parse_model_document(model_id, source, url, refreshed_at)
    text = shared.visible_text(source)
    section = re.search(r"Text tokens\s+(.*?)(?:\n(?:Modalities|Endpoints|Supported features|Features|Snapshots|Rate limits)\b|$)", text, re.S | re.I)
    if not section:
        return entry
    tables, recognized_rows = [], set()
    lines = section[1].splitlines()
    labels = {"input": "input", "cached input": "cached_input", "cache writes": "cache_write", "output": "output"}
    for index, line in enumerate(lines):
        cells = [cell.strip().casefold() for cell in line.strip().strip("|").split("|")]
        if cells != ["metric", "price", "unit"]:
            continue
        rates, invalid = {}, False
        for row_index, row in enumerate(lines[index+1:], start=index+1):
            if not row.strip() or "|" not in row:
                break
            values = [cell.strip() for cell in row.strip().strip("|").split("|")]
            if len(values) != 3 or all(re.fullmatch(r":?-+:?", v) for v in values):
                continue
            key = labels.get(values[0].casefold())
            if key is None:
                invalid = True
                continue
            recognized_rows.add(row_index)
            valid_rate = re.fullmatch(r"\$(\d+(?:\.\d+)?)", values[1])
            if key in rates or not valid_rate or values[2].casefold() not in {"1m tokens", "1 million tokens"}:
                invalid = True
                continue
            rates[key] = float(valid_rate[1])
        tables.append((rates, invalid))
    if not tables:
        return entry
    # A price-shaped row outside the single recognized table can be a second
    # context/tier rate or a broken table. Do not silently choose the first rate.
    orphan_price_rows = any(index not in recognized_rows and "|" in line and
        line.strip().strip("|").split("|")[0].strip().casefold() in labels
        for index, line in enumerate(lines))
    invalid = len(tables) != 1 or tables[0][1] or orphan_price_rows
    rates = tables[0][0]
    previous = entry["pricing"]
    conflict = previous.get("status") == "verified" and any(previous.get(k) is not None and
        previous[k] != v for k, v in rates.items() if k != "cache_write")
    if invalid or conflict or not {"input", "output"}.issubset(rates):
        entry["pricing"] = {**previous, "status": shared.UNAVAILABLE,
            "input": None, "cached_input": None, "cache_write": None, "output": None,
            "reason": "Ambiguous or invalid model Metric/Price/Unit pricing table",
            "parser_version": PRICING_PARSER_VERSION}
        return entry
    # Cache writes alone are a separate verified token partition, not an unknown
    # conditional billing mode. Other conditional/long-context rules stay guarded.
    conditional = bool(re.search(r"long.context|prompts with|regional processing", text, re.I))
    entry["pricing"] = {**previous, **rates, "status": "verified", "conditional_pricing": conditional,
        "scope": "Standard short-context token rates, including separately priced cache writes; regional premiums and other service tiers excluded",
        "parser_version": PRICING_PARSER_VERSION, "documentation_sha256": digest(source.encode()),
        "cache_write_accounting": "Input tokens partition into uncached input, cached reads, and cache writes; writes are not additive",
        "cache_write_accounting_source_url": "https://developers.openai.com/api/docs/guides/prompt-caching"}
    return entry


def refresh_catalog(client, *, verify_pricing=False, path=None, **kwargs):
    path = Path(path or CACHE / "catalog.json")
    fetcher = kwargs.pop("fetcher", shared.fetch_official)
    documents, lock = {}, Lock()

    def capture(url):
        source = fetcher(url)
        with lock:
            documents[url.removesuffix(".md")] = source
        return source

    catalog = shared.refresh_catalog(client, path=path, fetcher=capture,
        include_documentation=verify_pricing, **kwargs)
    if verify_pricing and not catalog.get("cached", False):
        for index, entry in enumerate(catalog.get("models", [])):
            source = documents.get(entry.get("documentation_url"))
            if source and entry["model_id"] in source and not entry.get("refresh_error"):
                parsed = parse_model_document(entry["model_id"], source, entry["documentation_url"],
                                              entry["refreshed_at"])
                if parsed["pricing"].get("parser_version") == PRICING_PARSER_VERSION:
                    if parsed["pricing"]["status"] == "verified":
                        catalog["models"][index] = {**entry, "pricing": parsed["pricing"]}
                    elif not (entry["pricing"].get("status") == "verified" and entry["pricing"].get("cached")):
                        catalog["models"][index] = {**entry, "pricing": parsed["pricing"]}
        catalog["content_pricing_parser_version"] = PRICING_PARSER_VERSION
        atomic_json(path, catalog)
    return _catalog(catalog)


def estimate_cost(pricing, calls, pages, records):
    """Price disjoint reported token partitions; refuse ambiguous billing."""
    unavailable = {"status": shared.UNAVAILABLE, "input_cost": None, "cached_input_cost": None,
        "cache_write_cost": None, "output_cost": None, "total_estimated_cost": None,
        "cost_per_page": None, "cost_per_record": None, "version": COST_VERSION}

    def reject(reason):
        return {**unavailable, "reason": reason}

    def rate(value):
        return type(value) in {int, float} and math.isfinite(value) and value >= 0

    if pricing.get("status") != "verified":
        return reject("No verified pricing snapshot.")
    if pricing.get("currency", "USD") != "USD" or pricing.get("unit", "per_million_tokens") != "per_million_tokens":
        return reject("Pricing currency/unit is unsupported.")
    if pricing.get("service_tier", "default") != "default":
        return reject("Only the default service tier is supported.")
    if not all(rate(pricing.get(k)) for k in ("input", "output")):
        return reject("Input/output rates are invalid or unavailable.")
    totals = {"input_cost": 0.0, "cached_input_cost": 0.0, "cache_write_cost": 0.0, "output_cost": 0.0}
    for call in calls:
        usage = call.get("usage")
        if usage is None:
            return reject("At least one API attempt has unreported usage; total cannot be verified.")
        if call.get("service_tier_returned") not in {None, "default"} or call.get("regional_processing"):
            return reject("Non-default service tier or regional processing requires separate verified pricing.")
        counts = {k: usage.get(k, 0) for k in ("input_tokens", "cached_input_tokens", "cache_write_tokens", "output_tokens")}
        if "input_tokens" not in usage or "output_tokens" not in usage or any(type(v) is not int or v < 0 for v in counts.values()):
            return reject("Invalid or missing token accounting.")
        tokens, cached, writes, output = (counts[k] for k in ("input_tokens", "cached_input_tokens", "cache_write_tokens", "output_tokens"))
        if cached + writes > tokens:
            return reject("Invalid token partition: cached reads plus cache writes exceed total input.")
        threshold = pricing.get("base_tier_max_input_tokens")
        if threshold is not None and (type(threshold) is not int or threshold < 1):
            return reject("Invalid base-tier input threshold.")
        if (threshold is not None and tokens > threshold) or (pricing.get("conditional_pricing") and threshold is None):
            return reject("Conditional/long-context pricing cannot be verified for these requests.")
        if cached and not rate(pricing.get("cached_input")):
            return reject("Cached input rate unavailable.")
        if writes and not rate(pricing.get("cache_write")):
            return reject("Cache-write charges require a separate verified rate.")
        totals["input_cost"] += (tokens-cached-writes)*pricing["input"]/1e6
        totals["cached_input_cost"] += cached*(pricing.get("cached_input") or 0)/1e6
        totals["cache_write_cost"] += writes*(pricing.get("cache_write") or 0)/1e6
        totals["output_cost"] += output*pricing["output"]/1e6
    total = sum(totals.values())
    return {"status": "Estimated USD", **totals, "total_estimated_cost": total,
        "cost_per_page": total/pages if pages else None, "cost_per_record": total/records if records else None,
        "scope": pricing.get("scope", "Standard token charges"), "version": COST_VERSION,
        "cache_write_accounting": "Disjoint input partition; no additive double counting"}
