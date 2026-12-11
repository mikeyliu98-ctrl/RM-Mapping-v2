"""Reuse discovery and verified pricing with workflow-local caches."""

from pathlib import Path

from .storage import atomic_json, utc_now

ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = ROOT.parent.parent
CACHE = ROOT / "cache"


def load_catalog(provider="openai"):
    if provider == "claude":
        from pdf_content_benchmark.claude_catalog import load_catalog as load
        local = CACHE / "claude-catalog.json"
        fallback = PROJECT_ROOT / "pdf_content_benchmark/cache/claude-catalog.json"
    else:
        from pdf_content_benchmark.catalog import load_catalog as load
        local = CACHE / "catalog.json"
        fallback = PROJECT_ROOT / "pdf_content_benchmark/cache/catalog.json"
    return load(local if local.exists() else fallback)


def pricing_snapshot(settings):
    catalogs = {provider: load_catalog(provider) for provider in ("openai", "claude")}
    entries = {}
    models = list(settings["agents"].values())
    if settings.get("table_reader", {}).get("enabled"):
        models.append(settings["table_reader"])
    extraction = settings.get("pdf_extraction")
    if extraction and extraction.get("backend") != "local":
        models.extend(extraction[key] for key in ("extractor", "auditor"))
    for agent in models:
        provider, model = agent["provider"], agent["model"]
        entries[model] = next((item for item in catalogs[provider].get("models", [])
                               if item["model_id"] == model),
                              {"model_id": model, "provider": provider,
                               "pricing": {"status": "Unavailable / Not verified"}})
    return {"frozen_at": utc_now(), "models": entries, "catalogs": catalogs}


def refresh_catalog(provider, api_key, *, verify_pricing=True):
    if not api_key.strip():
        raise ValueError("Enter the selected provider API key")
    CACHE.mkdir(parents=True, exist_ok=True)
    if provider == "claude":
        from pdf_content_benchmark.providers import ClaudeClient
        from pdf_content_benchmark.config import ModelParameters
        from pdf_content_benchmark.claude_catalog import refresh_catalog as refresh
        client = ClaudeClient(api_key, ModelParameters(provider="claude"))
        try:
            return refresh(client, verify_pricing=verify_pricing, path=CACHE / "claude-catalog.json")
        finally:
            client.close()
    from openai import OpenAI
    from pdf_content_benchmark.catalog import refresh_catalog as refresh
    with OpenAI(api_key=api_key, max_retries=0, timeout=30) as client:
        return refresh(client, verify_pricing=verify_pricing, path=CACHE / "catalog.json")


def cost_summary(calls, snapshot):
    from pdf_content_benchmark.catalog import estimate_cost
    groups = {}
    for call in calls:
        groups.setdefault(call["model"], []).append(call)
    by_model, known = {}, 0.0
    complete = True
    for model, attempts in groups.items():
        pricing = snapshot.get("models", {}).get(model, {}).get("pricing", {})
        cost = estimate_cost(pricing, attempts, 0, 0)
        by_model[model] = cost
        if cost.get("total_estimated_cost") is None:
            complete = False
            # A failed request can have unknown charges. Keep reported charges
            # useful without presenting them as the whole bill.
            for attempt in attempts:
                portion = estimate_cost(pricing, [attempt], 0, 0).get("total_estimated_cost")
                if portion is not None:
                    known += portion
        else:
            known += cost["total_estimated_cost"]
    return {"status": "Estimated USD" if complete else "Incomplete / unavailable charges",
            "total_estimated_cost": known if complete else None,
            "known_estimated_cost": known, "usage_complete": complete,
            "api_calls": len(calls), "by_model": by_model,
            "input_tokens": sum((c.get("usage") or {}).get("input_tokens", 0) for c in calls),
            "output_tokens": sum((c.get("usage") or {}).get("output_tokens", 0) for c in calls)}
