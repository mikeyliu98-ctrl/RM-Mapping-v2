"""Policy-free copy of the shared Responses transport and progress machinery.

Derived from model_extraction_benchmark.adapters without its production imports
or agent factory. Kept local so the existing benchmark behavior is untouched.
"""

from email.utils import parsedate_to_datetime
import time



class BenchmarkCallError(RuntimeError):
    def __init__(self, message, category="api_error"):
        super().__init__(message)
        self.category = category


def classify_error(exc):
    if isinstance(exc, BenchmarkCallError):
        return exc.category
    from policy_mapping_v2.pdf_content.schema_gate import SchemaCompatibilityBlocked
    if isinstance(exc, SchemaCompatibilityBlocked):
        return exc.category
    code = getattr(exc, "status_code", None)
    message = str(exc).lower()
    if code == 401:
        return "authentication"
    if code in {403, 404}:
        return "model_access"
    if code == 429:
        return "rate_limit"
    if "context" in message and ("length" in message or "window" in message):
        return "context_limit"
    if code == 400:
        from policy_mapping_v2.pdf_content.schema_gate import is_schema_rejection
        return "schema_incompatible" if is_schema_rejection(exc) else "unsupported_request"
    if "timeout" in type(exc).__name__.lower():
        return "timeout"
    if code and code >= 500:
        return "server_error"
    return "api_error"


def usage_snapshot(response):
    usage = getattr(response, "usage", None)
    if usage is None:
        return None
    data = usage.model_dump() if hasattr(usage, "model_dump") else dict(usage)
    details = data.get("input_tokens_details") or {}
    return {"input_tokens": data.get("input_tokens", 0),
        "cached_input_tokens": details.get("cached_tokens", 0),
        "cache_write_tokens": details.get("cache_write_tokens", details.get("cache_creation_tokens", 0)),
        "output_tokens": data.get("output_tokens", 0), "total_tokens": data.get("total_tokens", 0),
        "reasoning_tokens": (data.get("output_tokens_details") or {}).get("reasoning_tokens", 0),
        "raw_usage": data}


def retry_wait_seconds(exc, attempt):
    """Honor server retry hints; otherwise keep bounded exponential backoff."""
    headers = getattr(getattr(exc, "response", None), "headers", {}) or {}
    for name, divisor in (("retry-after-ms", 1000), ("retry-after", 1)):
        raw = headers.get(name)
        if raw is None:
            continue
        try:
            delay = float(raw) / divisor
            if 0 <= delay < float("inf"):
                return delay
        except (TypeError, ValueError):
            if name == "retry-after":
                try:
                    return max(0, parsedate_to_datetime(raw).timestamp() - time.time())
                except (TypeError, ValueError, OverflowError):
                    pass
    return min(2 ** attempt, 8)


