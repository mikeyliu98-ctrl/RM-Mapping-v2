"""Policy-free copy of the shared Responses transport and progress machinery.

Derived from model_extraction_benchmark.adapters without its production imports
or agent factory. Kept local so the existing benchmark behavior is untouched.
"""

from contextlib import contextmanager
from email.utils import parsedate_to_datetime
from threading import Event, Thread
import time

from .storage import atomic_json, digest, error_message, utc_now


class BenchmarkCallError(RuntimeError):
    def __init__(self, message, category="api_error"):
        super().__init__(message)
        self.category = category


def classify_error(exc):
    if isinstance(exc, BenchmarkCallError):
        return exc.category
    from .schema_gate import SchemaCompatibilityBlocked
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
        from .schema_gate import is_schema_rejection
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


class ContentResponsesAdapter:
    def __init__(self, *, client, model_id, parameters, run_directory, calls, errors, progress=None, sleeper=time.sleep, case_id=None, heartbeat_interval=5.0, call_namespace=None, retry_timeouts=True, schema_gate=None):
        self.client = client
        self.model_id = model_id
        self.case_id = case_id or model_id
        self.parameters = parameters
        self.run_directory = run_directory
        self.calls = calls
        self.errors = errors
        self.progress = progress or (lambda event: None)
        self.sleeper = sleeper
        self.heartbeat_interval = heartbeat_interval
        if call_namespace is not None and (not isinstance(call_namespace, str) or not call_namespace.isalnum()):
            raise ValueError("Call namespace must be alphanumeric")
        self.call_namespace = call_namespace
        self.retry_timeouts = retry_timeouts
        self.schema_gate = schema_gate

    def notify(self, call, phase, message, *, status="running", elapsed_seconds=0):
        prefix = f"{call['stage']} · {', '.join(call['page_ids'])} · attempt {call['attempt']}/{self.parameters.attempts}"
        self.progress({"model_id": self.model_id, "case_id": self.case_id, "call_id": call["call_id"],
            "status": status, "phase": phase, "stage": call["stage"], "page_ids": call["page_ids"],
            "attempt": call["attempt"], "elapsed_seconds": elapsed_seconds,
            "timeout_seconds": self.parameters.timeout_seconds, "message": f"{prefix} · {message}"})

    @contextmanager
    def waiting_for_api(self, call, started):
        # This thread only reports waiting time; it makes no API requests and
        # never calls Streamlit. The UI consumes events on its script thread.
        stopped = Event()

        def heartbeat():
            while not stopped.wait(self.heartbeat_interval):
                elapsed = time.perf_counter() - started
                self.notify(call, "waiting", f"waiting for API: {elapsed:.0f}s elapsed (timeout {self.parameters.timeout_seconds:g}s)",
                    elapsed_seconds=elapsed)

        worker = Thread(target=heartbeat, name="benchmark-api-progress", daemon=True)
        worker.start()
        try:
            yield
        finally:
            stopped.set()
            worker.join()

    def call(self, *, input_items, output_model, instructions, audit_context=None, bind_request=None):
        # The SDK uses this same strict-schema conversion for responses.parse.
        # Create + local validation lets us capture usage even on invalid responses.
        from openai.lib._pydantic import to_strict_json_schema
        params = self.parameters
        from .providers import provider_for_model
        if getattr(params, "provider", "openai") != provider_for_model(self.model_id):
            raise BenchmarkCallError("Selected API provider does not match the model ID", "unsupported_request")
        payload = {"model": self.model_id, "instructions": instructions, "input": input_items,
            "text": {"format": {"type": "json_schema", "name": output_model.__name__,
                "schema": to_strict_json_schema(output_model), "strict": True}},
            "max_output_tokens": params.max_output_tokens, "store": False, "service_tier": "default"}
        if params.reasoning_effort is not None:
            payload["reasoning"] = {"effort": params.reasoning_effort}
        if params.temperature is not None:
            payload["temperature"] = params.temperature
        if getattr(params, "cache_strategy", "implicit") == "shared_prefix":
            from .cost_optimization import supports_explicit_cache
            if not supports_explicit_cache(self.model_id):
                raise BenchmarkCallError("Explicit prompt caching is not verified for this model", "unsupported_request")
            payload.pop("instructions")
            payload["input"] = [{"role": "developer", "content": [{"type": "input_text", "text": instructions,
                "prompt_cache_breakpoint": {"mode": "explicit"}}]}] + input_items
            # extra_body works with SDK versions predating the cache option.
            payload["extra_body"] = {"prompt_cache_options": {"mode": "explicit", "ttl": "30m"}}
        shared_input = {"instructions": payload.get("instructions"), "input": payload["input"], "schema": payload["text"]["format"]}
        if "extra_body" in payload:
            shared_input["prompt_cache_options"] = payload["extra_body"]["prompt_cache_options"]
        provider = getattr(params, "provider", "openai")
        wire = None
        if provider == "claude":
            from .providers import transport_snapshot
            wire = transport_snapshot(payload, params)
            shared_input["provider_transport"] = wire
        def execute(lease=None):
            input_hash = digest(shared_input)
            input_path = self.run_directory / "inputs" / f"{input_hash}.json"
            if not input_path.exists():
                atomic_json(input_path, shared_input)
            # Optional local receipt. It is persisted before any API attempt and is
            # never supplied as model-generated data or sent as an API parameter.
            request_binding = bind_request(input_hash) if bind_request is not None else None
            context = audit_context or {}
            last_error = None
            for attempt in range(1, params.attempts + 1):
                started = time.perf_counter()
                prefix = digest(self.case_id)[:8] + (f"-{self.call_namespace}" if self.call_namespace else "")
                call = {"call_id": f"{prefix}-{len(self.calls)+1:05d}", "case_id": self.case_id,
                    "model_id_requested": self.model_id, "attempt": attempt, "timestamp": utc_now(),
                    "stage": context.get("pipeline_stage"), "page_ids": context.get("page_ids", []),
                    "input_sha256": input_hash, "input_file": str(input_path.relative_to(self.run_directory)),
                    "instructions_sha256": digest(instructions.encode()), "schema_name": output_model.__name__,
                    "parameters": params.snapshot(), "status": "running", "schema_valid": False, "usage": None}
                call["retry_timeouts"] = self.retry_timeouts
                if lease is not None:
                    call["schema_compatibility"] = lease.evidence()
                if wire is not None:
                    call.update(provider=provider, endpoint=wire["endpoint"], api_version=wire["api_version"],
                        transport_sha256=digest(wire))
                    if wire.get("response_envelope"):
                        call["response_envelope"] = wire["response_envelope"]
                if request_binding is not None:
                    call["request_binding"] = dict(request_binding)
                if "extra_body" in payload:
                    call["cache_policy"] = {"version": "shared-instructions-cache-v1", "strategy": "shared_prefix",
                        "options": payload["extra_body"]["prompt_cache_options"],
                        "breakpoint": "developer_instructions", "unique_page_payload_cached": False}
                self.calls.append(call)
                call_path = self.run_directory / "calls" / digest(self.case_id)[:16] / f"{call['call_id']}.json"
                atomic_json(call_path, call)
                retry_delay = None
                try:
                    if lease is not None and lease.probe:
                        self.notify(call, "audit_schema_check", "checking audit schema before releasing parallel requests")
                    self.notify(call, "request_started", f"waiting for API (timeout {params.timeout_seconds:g}s)")
                    with self.waiting_for_api(call, started):
                        if wire is None:
                            response = self.client.responses.create(**payload)
                        else:
                            from .providers import normalize_claude_response
                            native_response = self.client.messages.create(**wire["body"])
                            if lease is not None:
                                lease.compatible()
                            response = normalize_claude_response(native_response)
                    raw = response.model_dump(mode="json") if hasattr(response, "model_dump") else vars(response)
                    call.update({"usage": usage_snapshot(response), "model_id_returned": getattr(response, "model", None),
                        "response_id": getattr(response, "id", None), "response": raw,
                        "output_text": getattr(response, "output_text", ""),
                        "service_tier_returned": getattr(response, "service_tier", None)})
                    if wire is not None:
                        native_usage = (raw.get("provider_response") or {}).get("usage") or {}
                        call["regional_processing"] = native_usage.get("inference_geo") not in {None, "global"}
                    if getattr(response, "status", None) not in {None, "completed"}:
                        details = getattr(response, "incomplete_details", None)
                        reason = details.get("reason") if isinstance(details, dict) else getattr(details, "reason", None)
                        call["incomplete_reason"] = reason
                        if reason == "max_output_tokens":
                            usage = call.get("usage")
                            message = f"Reached the {params.max_output_tokens:,}-token output limit, including reasoning; the response is unfinished."
                            if usage is not None:
                                message += f" Generated {usage['output_tokens']:,} tokens, including {usage['reasoning_tokens']:,} reasoning tokens."
                            raise BenchmarkCallError(message, "incomplete_output")
                        raise BenchmarkCallError(f"Response {response.status}: {getattr(response, 'incomplete_details', None)}", "incomplete_output")
                    output_text = getattr(response, "output_text", "")
                    try:
                        if call.get("response_envelope"):
                            from .providers import canonical_output_text
                            output_text = canonical_output_text(call)
                            call["canonical_output_text"] = output_text
                        parsed = output_model.model_validate_json(output_text)
                    except Exception as exc:
                        raise BenchmarkCallError(f"Invalid {output_model.__name__}: {exc}", "invalid_response") from exc
                    call.update({"schema_valid": True, "status": "succeeded", "parsed_response": parsed.model_dump(mode="json")})
                    return parsed
                except Exception as exc:
                    last_error = exc
                    if lease is not None:
                        lease.reject(exc)
                    category = classify_error(exc)
                    call.update({"status": "failed", "error_category": category, "error": error_message(exc)})
                    self.errors.append({"model_id": self.model_id, "case_id": self.case_id, "call_id": call["call_id"],
                        "stage": call["stage"], "page_ids": call["page_ids"], "timestamp": utc_now(),
                        "category": category, "message": error_message(exc)})
                    if category == "timeout" and not self.retry_timeouts:
                        call["retry_stopped_reason"] = "Timed-out audit request is not repeated; retain available extraction"
                        break
                    if category not in {"rate_limit", "timeout", "server_error", "invalid_response", "api_error"} or attempt == params.attempts:
                        break
                    retry_delay = retry_wait_seconds(exc, attempt)
                    call["retry_delay_seconds"] = retry_delay
                finally:
                    call["duration_seconds"] = time.perf_counter() - started
                    atomic_json(call_path, call)
                    if call["status"] == "succeeded":
                        self.notify(call, "request_succeeded", f"API response received in {call['duration_seconds']:.0f}s",
                            elapsed_seconds=call["duration_seconds"])
                    elif call["status"] == "failed":
                        self.notify(call, "request_failed", f"{call['error_category']} after {call['duration_seconds']:.0f}s: {call['error']}",
                            elapsed_seconds=call["duration_seconds"])
                if retry_delay is not None:
                    self.notify(call, "retry_scheduled", f"retrying attempt {attempt+1}/{params.attempts} in {retry_delay}s", status="retrying")
                    self.sleeper(retry_delay)
            raise BenchmarkCallError(error_message(last_error), classify_error(last_error)) from last_error

        if wire is not None and wire.get("response_envelope"):
            from .schema_gate import SchemaCompatibilityGate
            gate = self.schema_gate if self.schema_gate is not None else SchemaCompatibilityGate()
            with gate.guard(wire) as lease:
                return execute(lease)
        return execute()
