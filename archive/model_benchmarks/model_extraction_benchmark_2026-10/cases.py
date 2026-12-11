"""Identify repeated model configurations without conflating their results."""


def case_identity(result):
    # Older saved runs used the model ID as their only identity.
    return result.get("case_id", result["model_id"])


def case_label(result):
    effort = result.get("configuration", {}).get("parameters", {}).get("reasoning_effort") or "API default"
    label = f"{result['model_id']} · {effort}"
    return f"{label} · {result['case_id']}" if result.get("case_id") else label
