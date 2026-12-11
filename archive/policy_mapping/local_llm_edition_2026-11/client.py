"""Loopback llama.cpp transport for the shared five-agent policy workflow."""

from copy import deepcopy
from hashlib import sha256
import ipaddress
import re
from types import SimpleNamespace
from urllib.parse import urlsplit

import httpx

DEFAULT_SERVER = "http://127.0.0.1:8081"
DEFAULT_MODEL = "policy-local"
MIN_CONTEXT = 16384


def normalize_server(value):
    parsed = urlsplit(value.strip())
    host = parsed.hostname
    try:
        address = ipaddress.ip_address("127.0.0.1" if host == "localhost" else host)
    except ValueError:
        raise ValueError("Use an HTTP loopback llama.cpp server, for example " + DEFAULT_SERVER) from None
    port = parsed.port
    if (parsed.scheme != "http" or not address.is_loopback or not port or parsed.username is not None
            or parsed.password is not None or parsed.query or parsed.fragment or "%" in parsed.netloc
            or parsed.path.rstrip("/") not in {"", "/v1"}):
        raise ValueError("Use an HTTP loopback llama.cpp server, for example " + DEFAULT_SERVER)
    address = f"[{address}]" if address.version == 6 else str(address)
    return f"http://{address}:{port}"


def _generation_schema(schema):
    """Avoid large repeated character rules in llama.cpp's decoding grammar."""
    result = deepcopy(schema)

    def visit(node):
        if node.get("maxLength", 0) > 256:
            # The original output model still enforces this bound after decoding.
            del node["maxLength"]
        for keyword in ("properties", "$defs"):
            for child in node.get(keyword, {}).values():
                visit(child)
        for keyword in ("anyOf", "allOf", "oneOf"):
            for child in node.get(keyword, []):
                visit(child)
        if isinstance(node.get("items"), dict):
            visit(node["items"])

    visit(result)
    return result


def chat_request(payload):
    """Keep every policy instruction, source part and schema in the local request."""
    messages = [{"role": "system", "content": payload["instructions"]}]
    for item in payload["input"]:
        parts = []
        for part in item["content"]:
            if part["type"] == "input_text":
                parts.append({"type": "text", "text": part["text"]})
            elif part["type"] == "input_image":
                url = part["image_url"]
                if not re.fullmatch(r"data:image/(?:png|jpeg|webp);base64,[A-Za-z0-9+/]+={0,2}", url):
                    raise ValueError("Local policy images must be embedded source images")
                parts.append({"type": "image_url", "image_url": {"url": url}})
            else:
                raise ValueError(f"Unsupported local policy input type: {part['type']}")
        messages.append({"role": item["role"], "content": parts})
    output_format = payload["text"]["format"]
    request = {
        "model": payload["model"],
        "messages": messages,
        "response_format": {"type": "json_schema", "json_schema": {
            **output_format, "schema": _generation_schema(output_format["schema"])}},
        "max_tokens": payload["max_output_tokens"],
        "temperature": 0,
        "stream": False,
        "cache_prompt": False,
    }
    if payload.get("reasoning", {}).get("effort") == "none":
        request["chat_template_kwargs"] = {"enable_thinking": False}
        request["reasoning_effort"] = "none"
    return request


class LocalResponse(SimpleNamespace):
    def model_dump(self, **_):
        return vars(self)


class LocalPolicyClient:
    def __init__(self, parameters, *, transport=None):
        self.server = normalize_server(parameters["server"])
        self.model = parameters["model"]
        self.expected_runtime = parameters.get("local_runtime")
        self.runtime = None
        timeout = parameters.get("timeout_seconds", 900)
        self.http = httpx.Client(base_url=self.server, timeout=httpx.Timeout(timeout, connect=min(timeout, 10)),
                                 trust_env=False, follow_redirects=False, transport=transport)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        self.http.close()

    def request(self, method, path, **kwargs):
        response = self.http.request(method, path, **kwargs)
        if not response.is_success:
            try:
                error = response.json().get("error", {})
                message = error.get("message", "") if isinstance(error, dict) else str(error)
            except (ValueError, AttributeError):
                message = ""
            failure = RuntimeError(f"llama.cpp HTTP {response.status_code}: {message or response.reason_phrase}")
            failure.status_code, failure.response = response.status_code, response
            raise failure
        return response.json()

    def preflight(self):
        if self.request("GET", "/health").get("status") != "ok":
            raise ValueError("The local llama.cpp server is still loading")
        models = self.request("GET", "/v1/models").get("data", [])
        if len(models) != 1 or models[0].get("id") != self.model:
            raise ValueError(f"Start a dedicated llama.cpp server with exactly one model aliased {self.model!r}")
        props = self.request("GET", "/props")
        if (props.get("modalities") or {}).get("vision") is not True:
            raise ValueError("Load a vision-capable GGUF and its matching mmproj to review original evidence images")
        context = (props.get("default_generation_settings") or {}).get("n_ctx")
        if type(context) is not int or context < MIN_CONTEXT:
            raise ValueError(f"Start llama.cpp with at least {MIN_CONTEXT:,} context tokens per slot (65,536 suggested)")
        runtime = {
            "model_path": props.get("model_path"),
            "build_info": props.get("build_info"),
            "template_sha256": sha256(str(props.get("chat_template") or "").encode("utf-8")).hexdigest(),
            "context_tokens": context,
            "vision": True,
            "model_metadata": models[0].get("meta"),
        }
        if self.expected_runtime is not None and runtime != self.expected_runtime:
            raise ValueError("Local model or server configuration changed since this workflow was frozen")
        self.runtime = runtime
        return runtime

    def create(self, **wire):
        runtime = self.runtime or self.preflight()
        raw = self.request("POST", "/v1/chat/completions", json=wire)
        choices = raw.get("choices") or []
        choice = choices[0] if len(choices) == 1 else {}
        message = choice.get("message") or {}
        content = message.get("content")
        usage = raw.get("usage")
        total = (usage or {}).get("total_tokens")
        problem = None
        if raw.get("model") != self.model:
            problem = "The server returned a different model ID"
        elif choice.get("finish_reason") != "stop" or raw.get("truncated") or choice.get("truncated"):
            problem = "Generation stopped before a complete response (check output and context limits)"
        elif not isinstance(content, str) or not content.strip() or message.get("refusal"):
            problem = "The local model returned no usable response"
        elif type(total) is int and total >= runtime["context_tokens"]:
            problem = "The response exhausted the local context window"
        mapped_usage = None
        if usage:
            mapped_usage = {
                "input_tokens": usage.get("prompt_tokens", 0),
                "output_tokens": usage.get("completion_tokens", 0),
                "total_tokens": usage.get("total_tokens", 0),
                "input_tokens_details": usage.get("prompt_tokens_details"),
                "output_tokens_details": usage.get("completion_tokens_details"),
            }
        return LocalResponse(model=raw.get("model"), status="incomplete" if problem else "completed",
                             incomplete_details=problem, output_text=content, usage=mapped_usage,
                             raw_response=raw, local_runtime=runtime)


def inspect_server(server, model):
    with LocalPolicyClient({"server": server, "model": model, "timeout_seconds": 15}) as client:
        return client.preflight()
