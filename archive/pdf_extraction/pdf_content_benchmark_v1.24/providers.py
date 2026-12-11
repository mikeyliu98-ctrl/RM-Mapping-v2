"""Native Claude Messages transport, isolated from the OpenAI benchmark.

The logical page input remains identical. Provider-specific schema simplification
and the exact wire request are recorded separately; original Pydantic validation
still enforces every constraint after the reply.
"""

from copy import deepcopy
import json
import re
from types import SimpleNamespace

import httpx

API_VERSION = "2026-10-21"
API_ROOT = "https://api.anthropic.com/v1/"
LEGACY_TRANSPORT_VERSION = "claude-messages-v1"
TRANSPORT_VERSION = "claude-messages-v2"
COMPACT_ENVELOPE = "canonical-json-string-v1"
AUDIT_SCHEMA_NAMES = {"AuditCorrection", "PageVerification", "PagePatchAudit"}
COMPACT_SCHEMA = {"type":"object", "properties":{"response_json":{"type":"string",
    "description":"JSON-encoded response object matching the canonical schema in the system instructions"}},
    "required":["response_json"], "additionalProperties":False}


def provider_for_model(model_id):
    return "claude" if model_id.startswith("claude-") else "openai"


def claude_schema(schema):
    """Match the documented schema transformation; validate the original locally."""
    removed = {"minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf",
        "minLength", "maxLength", "maxItems", "uniqueItems"}
    formats = {"date-time", "time", "date", "duration", "email", "hostname", "uri", "ipv4", "ipv6", "uuid"}
    def convert(node):
        if not isinstance(node, dict):
            return deepcopy(node)
        result, constraints = {}, {}
        for key, value in node.items():
            if key in removed or (key == "minItems" and value not in {0, 1}) or (key == "format" and value not in formats):
                constraints[key] = value
            elif key in {"properties", "$defs", "definitions"}:
                result[key] = {name:convert(child) for name,child in value.items()}
            elif key in {"items", "additionalProperties"} and isinstance(value, dict):
                result[key] = convert(value)
            elif key in {"anyOf", "oneOf", "allOf", "prefixItems"}:
                result[key] = [convert(child) for child in value]
            else:
                result[key] = deepcopy(value)
        if result.get("type") == "object" or "properties" in result:
            result["additionalProperties"] = False
        if constraints:
            import json
            result["description"] = (result.get("description", "") + " Local validation constraints: " +
                json.dumps(constraints, sort_keys=True)).strip()
        return result
    return convert(schema)


def _source(value, media_type):
    match = re.fullmatch(r"data:([^;,]+);base64,([A-Za-z0-9+/=\s]+)", value)
    if not match or not match[1].startswith(media_type):
        raise ValueError("Claude input must use the prepared inline base64 source")
    return {"type":"base64", "media_type":match[1], "data":match[2]}


def claude_request(logical, *, compact_audits=True):
    """Translate shared text/images/PDFs without changing page content or order."""
    if not logical["model"].startswith("claude-"):
        raise ValueError("Claude transport requires a Claude model ID")
    if logical.get("temperature") is not None or logical.get("extra_body"):
        raise ValueError("OpenAI sampling/cache parameters cannot be sent to Claude")
    messages = []
    for message in logical["input"]:
        if message["role"] not in {"user", "assistant"}:
            raise ValueError("Claude uses a separate system prompt")
        content = []
        for item in message["content"]:
            if item["type"] == "input_text":
                content.append({"type":"text", "text":item["text"]})
            elif item["type"] == "input_image":
                content.append({"type":"image", "source":_source(item["image_url"], "image/")})
            elif item["type"] == "input_file":
                source = _source(item["file_data"], "application/pdf")
                content.append({"type":"document", "source":source, "title":item.get("filename", "source.pdf")})
            else:
                raise ValueError("Unsupported prepared input type for Claude")
        messages.append({"role":message["role"], "content":content})
    body = {"model":logical["model"], "max_tokens":logical["max_output_tokens"],
        "system":logical["instructions"], "messages":messages, "service_tier":"standard_only",
        "output_config":{"format":{"type":"json_schema", "schema":claude_schema(logical["text"]["format"]["schema"])}}}
    if logical.get("reasoning") is not None:
        body["output_config"]["effort"] = logical["reasoning"]["effort"]
    if compact_audits and logical["text"]["format"]["name"] in AUDIT_SCHEMA_NAMES:
        body["output_config"]["format"]["schema"] = deepcopy(COMPACT_SCHEMA)
        body["system"] += ("\n\nTransport encoding only: return exactly one response_json string. "
            "Its value must be a JSON-encoded object matching the canonical response schema below. "
            "This wrapper changes no source, content rules or allowed corrections. "
            "Python decodes it and enforces every original field and constraint. "
            "Do not place an extra wrapper inside response_json. Canonical response schema:\n" +
            json.dumps(logical["text"]["format"]["schema"], ensure_ascii=False, separators=(",",":")))
    # Model-specific thinking defaults remain the API default. Effort support is
    # discovered independently; older models need not accept adaptive thinking.
    return body


def transport_snapshot(logical, parameters, *, version=TRANSPORT_VERSION):
    if version not in {LEGACY_TRANSPORT_VERSION, TRANSPORT_VERSION}:
        raise ValueError("Unsupported Claude transport version")
    compact = version == TRANSPORT_VERSION and logical["text"]["format"]["name"] in AUDIT_SCHEMA_NAMES
    result = {"version":version, "provider":"claude", "api_version":API_VERSION,
        "endpoint":API_ROOT+"messages", "body":claude_request(logical, compact_audits=compact),
        "image_detail_handling":"Shared prepared pixels retained; OpenAI detail hint has no Claude equivalent",
        "schema_handling":"Unsupported wire constraints moved into descriptions; original schema validated locally"}
    if compact:
        result["response_envelope"] = COMPACT_ENVELOPE
        result["schema_handling"] = "Flat JSON-string envelope; full canonical schema in instructions and enforced locally"
    if parameters.claude_workspace_id:
        result["workspace_id"] = parameters.claude_workspace_id
    return result


def canonical_output_text(call):
    """Decode transport data only; no model-generated IDs/hashes are accepted."""
    raw = call.get("output_text", "")
    if call.get("response_envelope") is None:
        if "canonical_output_text" in call:
            raise ValueError("Unbound canonical response text")
        return raw
    if call.get("provider") != "claude" or call["response_envelope"] != COMPACT_ENVELOPE:
        raise ValueError("Unknown audit response envelope")
    wrapper = json.loads(raw)
    if not isinstance(wrapper, dict) or set(wrapper) != {"response_json"} or not isinstance(wrapper["response_json"], str):
        raise ValueError("Claude audit requires one JSON-encoded response_json string")
    canonical = wrapper["response_json"]
    if "canonical_output_text" in call and call["canonical_output_text"] != canonical:
        raise ValueError("Canonical audit content differs from its native response envelope")
    return canonical


def verify_transport(saved_input, call):
    """Bind the actual Claude request to the common source reviewed by the audit."""
    transport = saved_input.get("provider_transport")
    if transport is None:
        if call.get("parameters", {}).get("provider") == "claude":
            raise ValueError("Claude audit lacks its actual transport snapshot")
        return
    from .batch import _parameters
    from .storage import digest
    params = _parameters(call["parameters"])
    logical = {"model":call["model_id_requested"], "instructions":saved_input["instructions"],
        "input":saved_input["input"], "text":{"format":saved_input["schema"]},
        "max_output_tokens":params.max_output_tokens}
    if params.reasoning_effort is not None:
        logical["reasoning"] = {"effort":params.reasoning_effort}
    if (params.provider != "claude" or transport != transport_snapshot(logical, params, version=transport.get("version")) or
            call.get("transport_sha256") != digest(transport)):
        raise ValueError("Claude wire transport differs from its bound logical request")
    if call.get("response_envelope") != transport.get("response_envelope"):
        raise ValueError("Claude audit response encoding differs from its bound request")
    native = (call.get("response") or {}).get("provider_response")
    if native is not None:
        normalized = normalize_claude_response(native)
        if normalized.output_text != call.get("output_text") or normalized.model_dump() != call["response"]:
            raise ValueError("Claude content differs from its original native response")
    canonical_output_text(call)


def verify_saved_audit_call(directory, call):
    """Check a compact two-pass reply's durable request and native response."""
    from pathlib import Path
    from .storage import digest
    directory = Path(directory).resolve()
    identity = call["call_id"]
    if not re.fullmatch(r"[A-Za-z0-9-]+", identity):
        raise ValueError("Invalid audit call identity")
    saved = directory/"calls"/digest(call["case_id"])[:16]/f"{identity}.json"
    if not saved.is_file() or json.loads(saved.read_text()) != call:
        raise ValueError("Compact audit response differs from its saved call record")
    source = (directory/call["input_file"]).resolve()
    if directory not in source.parents or not source.is_file():
        raise ValueError("Compact audit request is unavailable")
    shared = json.loads(source.read_text())
    if digest(shared) != call["input_sha256"]:
        raise ValueError("Compact audit request changed")
    verify_transport(shared,call)


class ClaudeAPIError(RuntimeError):
    def __init__(self, response):
        self.status_code = response.status_code
        # Preserve retry hints but never persist request headers/credentials.
        self.response = SimpleNamespace(headers=dict(response.headers))
        try:
            message = response.json().get("error", {}).get("message", "Claude request failed")
        except ValueError:
            message = "Claude request failed"
        super().__init__(f"Claude HTTP {response.status_code}: {message}")


class ClaudeClient:
    """Small native HTTP client; the common adapter owns retries and progress."""
    def __init__(self, api_key, parameters, *, transport=None):
        headers = {"Authorization":"Bearer "+api_key.strip(), "anthropic-version":API_VERSION}
        if parameters.claude_workspace_id:
            headers["anthropic-workspace-id"] = parameters.claude_workspace_id
        self._http = httpx.Client(base_url=API_ROOT, headers=headers, follow_redirects=False,
            timeout=httpx.Timeout(parameters.timeout_seconds, connect=min(
                getattr(parameters, "connect_timeout_seconds", 10), parameters.timeout_seconds)), transport=transport)
        self.messages = SimpleNamespace(create=self.create_message)
        self.models = SimpleNamespace(list=self.list_models)

    def create_message(self, **body):
        response = self._http.post("messages", json=body)
        if not response.is_success:
            raise ClaudeAPIError(response)
        return response.json()

    def list_models(self):
        models, cursor, seen = [], None, set()
        while True:
            response = self._http.get("models", params={"limit":100, **({"after_id":cursor} if cursor else {})})
            if not response.is_success:
                raise ClaudeAPIError(response)
            page = response.json(); models.extend(page["data"])
            if not page.get("has_more"):
                return models
            cursor = page.get("last_id")
            if not cursor or cursor in seen:
                raise ValueError("Claude model discovery returned an invalid pagination cursor")
            seen.add(cursor)

    def close(self):
        self._http.close()


def normalize_claude_response(raw):
    """Keep raw response and native usage while exposing the shared result API."""
    text = "".join(item["text"] for item in raw.get("content", []) if item.get("type") == "text")
    usage = raw.get("usage")
    normalized_usage = None
    if usage is not None:
        reads, writes = usage.get("cache_read_input_tokens", 0), usage.get("cache_creation_input_tokens", 0)
        total_input = usage["input_tokens"] + reads + writes
        normalized_usage = {"input_tokens":total_input, "input_tokens_details":{"cached_tokens":reads, "cache_write_tokens":writes},
            "output_tokens":usage["output_tokens"], "total_tokens":total_input+usage["output_tokens"],
            "output_tokens_details":{"reasoning_tokens":(usage.get("output_tokens_details") or {}).get("thinking_tokens", 0)},
            "provider_raw_usage":deepcopy(usage)}
    stop = raw.get("stop_reason")
    status = "completed" if stop == "end_turn" else "incomplete"
    reason = "max_output_tokens" if stop == "max_tokens" else stop
    tier = (usage or {}).get("service_tier")
    # Cost logic uses 'default' for the native standard tier, with raw tier kept.
    result = {"id":raw.get("id"), "model":raw.get("model"), "output_text":text, "status":status,
        "incomplete_details":None if status == "completed" else {"reason":reason},
        "usage":normalized_usage, "service_tier":"default" if tier in {None,"standard"} else tier,
        "provider_response":deepcopy(raw)}
    return SimpleNamespace(**{**result, "model_dump":lambda **_:deepcopy(result)})
