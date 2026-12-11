"""Responses adapter; invokes production Agent 1/2 run methods unchanged."""

from contextlib import contextmanager
from threading import Event, Thread
import time

from agents.action_extraction_agent import PolicyActionExtractionAgent
from agents.target_extraction_agent import PolicyTargetExtractionAgent
from knowledge_loader import build_instructions
from .storage import atomic_json, digest, error_message, utc_now


class BenchmarkCallError(RuntimeError):
    def __init__(self, message, category="api_error"):
        super().__init__(message)
        self.category = category


def classify_error(exc):
    if isinstance(exc, BenchmarkCallError):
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
        return "unsupported_request"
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


class ResponsesAdapter:
    def __init__(self, *, client, model_id, parameters, run_directory, calls, errors, progress=None, sleeper=time.sleep, case_id=None, heartbeat_interval=5.0):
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

    def call(self, *, input_items, output_model, instructions, audit_context=None):
        # The SDK uses this same strict-schema conversion for responses.parse.
        # Create + local validation lets us capture usage even on invalid responses.
        from openai.lib._pydantic import to_strict_json_schema
        params = self.parameters
        payload = {"model": self.model_id, "instructions": instructions, "input": input_items,
            "text": {"format": {"type": "json_schema", "name": output_model.__name__,
                "schema": to_strict_json_schema(output_model), "strict": True}},
            "max_output_tokens": params.max_output_tokens, "store": False, "service_tier": "default"}
        if params.reasoning_effort is not None:
            payload["reasoning"] = {"effort": params.reasoning_effort}
        if params.temperature is not None:
            payload["temperature"] = params.temperature
        shared_input = {"instructions": instructions, "input": input_items, "schema": payload["text"]["format"]}
        input_hash = digest(shared_input)
        input_path = self.run_directory / "inputs" / f"{input_hash}.json"
        if not input_path.exists():
            atomic_json(input_path, shared_input)
        context = audit_context or {}
        last_error = None
        for attempt in range(1, params.attempts + 1):
            started = time.perf_counter()
            call = {"call_id": f"{digest(self.case_id)[:8]}-{len(self.calls)+1:05d}", "case_id": self.case_id,
                "model_id_requested": self.model_id, "attempt": attempt, "timestamp": utc_now(),
                "stage": context.get("pipeline_stage"), "page_ids": context.get("page_ids", []),
                "input_sha256": input_hash, "input_file": str(input_path.relative_to(self.run_directory)),
                "instructions_sha256": digest(instructions.encode()), "schema_name": output_model.__name__,
                "parameters": params.snapshot(), "status": "running", "schema_valid": False, "usage": None}
            self.calls.append(call)
            call_path = self.run_directory / "calls" / digest(self.case_id)[:16] / f"{call['call_id']}.json"
            atomic_json(call_path, call)
            retry_delay = None
            try:
                self.notify(call, "request_started", f"waiting for API (timeout {params.timeout_seconds:g}s)")
                with self.waiting_for_api(call, started):
                    response = self.client.responses.create(**payload)
                raw = response.model_dump(mode="json") if hasattr(response, "model_dump") else vars(response)
                call.update({"usage": usage_snapshot(response), "model_id_returned": getattr(response, "model", None),
                    "response_id": getattr(response, "id", None), "response": raw,
                    "service_tier_returned": getattr(response, "service_tier", None)})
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
                    parsed = output_model.model_validate_json(output_text)
                except Exception as exc:
                    raise BenchmarkCallError(f"Invalid {output_model.__name__}: {exc}", "invalid_response") from exc
                call.update({"schema_valid": True, "status": "succeeded", "parsed_response": parsed.model_dump(mode="json")})
                return parsed
            except Exception as exc:
                last_error = exc
                category = classify_error(exc)
                call.update({"status": "failed", "error_category": category, "error": error_message(exc)})
                self.errors.append({"model_id": self.model_id, "case_id": self.case_id, "call_id": call["call_id"],
                    "stage": call["stage"], "page_ids": call["page_ids"], "timestamp": utc_now(),
                    "category": category, "message": error_message(exc)})
                if category not in {"rate_limit", "timeout", "server_error", "invalid_response", "api_error"} or attempt == params.attempts:
                    break
                retry_delay = min(2 ** attempt, 8)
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

    def agent(self, kind):
        agent_class = PolicyActionExtractionAgent if kind == "action" else PolicyTargetExtractionAgent
        agent = object.__new__(agent_class)
        instructions = build_instructions("action_extraction" if kind == "action" else "target_extraction")
        # No production constructor, SDK retries, pipeline orchestration, or logger.
        # The original run method builds the exact production task/payload/schema.
        agent.structured_call = lambda **kwargs: self.call(instructions=instructions, **kwargs)
        return agent
