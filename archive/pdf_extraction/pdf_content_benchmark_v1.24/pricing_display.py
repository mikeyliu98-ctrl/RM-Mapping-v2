"""Readable frozen-price displays; no pricing refresh or billing calculations."""

from datetime import datetime, timezone
from decimal import Decimal
import math


UNAVAILABLE = "Unavailable"


def rate_label(value):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        return UNAVAILABLE
    # Keep sub-cent rates, including cache writes, without rounding them to zero.
    amount = format(Decimal(str(value)), "f")
    whole, _, fraction = amount.partition(".")
    fraction = fraction.rstrip("0").ljust(2, "0")
    return f"${int(whole):,}.{fraction}"


def cost_label(value):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        return UNAVAILABLE
    return "<$0.01" if 0 < value < .01 else f"${value:,.2f}"


def checked_label(value):
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            return UNAVAILABLE
        return stamp.astimezone(timezone.utc).strftime("%d %b %Y, %H:%M UTC")
    except (AttributeError, TypeError, ValueError):
        return UNAVAILABLE


def batch_pricing_tables(plan):
    """Keep numeric rates/workload visible; separate long provenance fields."""
    config = plan["configuration"]
    entries = {e["model_id"]: e for e in config["entries"]}
    if config["two_pass"] and config["auto_verify"]:
        entry = config["verification_entry"]
        entries.setdefault(entry["model_id"], entry)
    prices, details = [], []
    for model, entry in entries.items():
        pricing = entry.get("pricing", {})
        verified = (pricing.get("status") == "verified" and pricing.get("currency", "USD") == "USD"
            and pricing.get("unit", "per_million_tokens") == "per_million_tokens"
            and pricing.get("service_tier", "default") == "default")
        prices.append({"Model": model,
            **{label: rate_label(pricing.get(key)) if verified else UNAVAILABLE for key, label in
                (("input", "Input"), ("cached_input", "Cached input"),
                 ("cache_write", "Cache writes"), ("output", "Output"))}})
        details.append({"model": model, "status": pricing.get("status", "Unavailable / Not verified"),
            "checked": checked_label(pricing.get("refreshed_at") or entry.get("refreshed_at")),
            "source_url": pricing.get("source_url") or entry.get("documentation_url"),
            "scope": pricing.get("scope"), "conditional": bool(pricing.get("conditional_pricing")),
            "cached": bool(pricing.get("cached") or entry.get("cached")),
            "reason": pricing.get("reason")})
    workload = [{"Stage": row["stage"], "Model / reasoning": row["model"] + " · " + row["reasoning_effort"],
        "Max attempts": f"{row['maximum_request_attempts']:,}",
        "Tokens / attempt": f"{row['max_output_tokens_per_request']:,}",
        "Output-only USD": cost_label(row.get("output_only_scenario_usd"))}
        for row in plan["cost_preview"]["scenarios"]]
    return {"prices": prices, "workload": workload, "details": details}
