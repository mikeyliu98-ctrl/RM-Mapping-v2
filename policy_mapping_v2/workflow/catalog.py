"""Reuse discovery and verified pricing with workflow-local caches."""

from pathlib import Path
from tempfile import TemporaryDirectory

from policy_mapping_v2.workflow.storage import atomic_json, atomic_record, read_json, saved_path, utc_now

from policy_mapping_v2.paths import CACHE


def load_catalog(provider="openai"):
    if provider == "claude":
        from policy_mapping_v2.pdf_content.claude_catalog import load_catalog as load
        local = saved_path(CACHE / 'claude-catalog.json')
        fallback = CACHE / "pdf_content/claude-catalog.json"
    else:
        from policy_mapping_v2.pdf_content.catalog import load_catalog as load
        local = saved_path(CACHE / 'catalog.json')
        fallback = CACHE / "pdf_content/catalog.json"
    if local.suffix == '.md' and local.is_file():
        result = read_json(local)
        if result.get('version') != 1 or not isinstance(result.get('models'), list):
            raise ValueError('Invalid Markdown model catalog')
        if provider == 'openai':
            from policy_mapping_v2.pdf_content.catalog import _catalog
            return _catalog(result)
        return result
    return load(local if local.is_file() else fallback)


def pricing_snapshot(settings):
    if settings["agents"]["agent5"]["provider"] == "local":
        return {"frozen_at": utc_now(), "models": {}, "catalogs": {}, "local_only": True}
    catalogs = {provider: load_catalog(provider) for provider in ("openai", "claude")}
    entries = {}
    models = list(settings["agents"].values())
    models.extend(parameters for overrides in settings.get("stage_models", {}).values()
                  for parameters in overrides.values())
    if settings.get("table_reader", {}).get("enabled"):
        models.append(settings["table_reader"])
    extraction = settings.get("pdf_extraction") or {}
    # Docling/local inference has no provider-priced extractor or auditor.
    if extraction and extraction.get("backend", "cloud") == "cloud":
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
    name = 'claude-catalog.json' if provider == 'claude' else 'catalog.json'
    with TemporaryDirectory(prefix='policy-catalog-') as temporary:
        root = Path(temporary)
        exchange = root / name
        atomic_json(exchange, load_catalog(provider))
        if provider == 'claude':
            from policy_mapping_v2.pdf_content.providers import ClaudeClient
            from policy_mapping_v2.pdf_content.config import ModelParameters
            from policy_mapping_v2.pdf_content.claude_catalog import refresh_catalog as refresh
            client = ClaudeClient(api_key, ModelParameters(provider='claude'))
            try:
                result = refresh(client, verify_pricing=verify_pricing, path=exchange)
            finally:
                client.close()
        else:
            from openai import OpenAI
            from policy_mapping_v2.pdf_content.catalog import refresh_catalog as refresh
            with OpenAI(api_key=api_key, max_retries=0, timeout=30) as client:
                result = refresh(client, verify_pricing=verify_pricing, path=exchange)
        if not result.get('cached'):
            from policy_mapping_v2.workflow.storage import atomic_bytes
            for path in root.rglob('*'):
                if not path.is_file() or path == exchange:
                    continue
                target = CACHE / path.relative_to(root)
                if path.suffix == '.json':
                    atomic_record(target, read_json(path))
                else:
                    atomic_bytes(target, path.read_bytes())
            atomic_record(CACHE / name, result)
        return result


def cost_summary(calls, snapshot, *, live=False):
    # Compression/checkpoint races can retain a running snapshot alongside its
    # terminal receipt. Charge each physical call once, preferring the terminal.
    unique = {}
    for index, call in enumerate(calls):
        key = call.get('call_id') or ('anonymous', index)
        previous = unique.get(key)
        rank = lambda row: (row.get('usage') is not None, row.get('status') != 'running',
                            row.get('completed_at') or '')
        if previous is None or rank(call) > rank(previous):
            unique[key] = call
    calls = list(unique.values())
    # A request still waiting for its response has no usage yet. It is counted
    # as an attempt and reported as in flight, never priced as zero and never
    # allowed to hide the charges of requests that have already finished.
    # Only an active run may have requests in flight; after a run ends a leftover
    # "running" receipt is an unreported charge and keeps the total unverified.
    in_flight = sum(c.get("status") == "running" and c.get("usage") is None for c in calls) if live else 0
    attempt_count = len(calls)
    if in_flight:
        calls = [c for c in calls if not (c.get("status") == "running" and c.get("usage") is None)]
    if snapshot.get("local_only"):
        return {"status": "Local inference", "total_estimated_cost": 0.0, "known_estimated_cost": 0.0,
                "usage_complete": all(c.get("usage") is not None for c in calls),
                "api_calls": attempt_count, "in_flight": in_flight, "by_model": {},
                "input_tokens": sum((c.get("usage") or {}).get("input_tokens", 0) for c in calls),
                "output_tokens": sum((c.get("usage") or {}).get("output_tokens", 0) for c in calls)}
    from policy_mapping_v2.pdf_content.catalog import estimate_cost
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
            "api_calls": attempt_count, "in_flight": in_flight, "by_model": by_model,
            "input_tokens": sum((c.get("usage") or {}).get("input_tokens", 0) for c in calls),
            "output_tokens": sum((c.get("usage") or {}).get("output_tokens", 0) for c in calls)}
