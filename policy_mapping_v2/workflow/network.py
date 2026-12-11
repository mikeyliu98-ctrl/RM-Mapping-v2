"""Shared provider clients, explicit connection timeouts and safe diagnostics."""

from contextlib import contextmanager
from types import SimpleNamespace
import threading
import re
import json

from policy_mapping_v2.workflow.storage import digest

POLICY = {"version": "workflow-network-v1", "connect_timeout_seconds": 30,
          "max_connections": 100, "max_keepalive_connections": 100,
          "keepalive_expiry_seconds": 30, "sdk_retries": 0,
          "retries": "Every API attempt is controlled and logged by the workflow/content adapter"}

TRANSIENT_TRANSPORT_ERRORS = {"connection_error", "connect_timeout", "read_timeout", "pool_timeout"}
MAX_INFLIGHT_WIRE_BYTES = 16 * 1024 * 1024


class WireCapacity:
    """Share a byte budget across concurrent requests with text and images."""

    def __init__(self, limit=MAX_INFLIGHT_WIRE_BYTES, *, request_limit=None, check_cancel=None):
        self.limit = limit
        self.active = 0
        self.request_limit = request_limit
        self.active_requests = 0
        self.peak_requests = 0
        self.check_cancel = check_cancel or (lambda: None)
        self.condition = threading.Condition()

    @contextmanager
    def reserve(self, size, *, check_cancel=None):
        weight = min(size, self.limit)
        check = check_cancel or (lambda: None)
        with self.condition:
            while (self.active + weight > self.limit or self.request_limit is not None
                   and self.active_requests >= self.request_limit):
                self.check_cancel()
                check()
                self.condition.wait(timeout=0.2)
            self.check_cancel()
            check()
            self.active += weight
            self.active_requests += 1
            self.peak_requests = max(self.peak_requests, self.active_requests)
        try:
            yield
        finally:
            with self.condition:
                self.active -= weight
                self.active_requests -= 1
                self.condition.notify_all()


def rate_limit_delay(exc, attempt):
    from policy_mapping_v2.pdf_content.adapters import retry_wait_seconds
    delay = retry_wait_seconds(exc, attempt)
    match = re.search(r'try again in\s+([0-9.]+)\s*(ms|s|m)',str(exc),re.I)
    if match:
        delay=max(delay,float(match[1])*({'ms':.001,'s':1,'m':60}[match[2].lower()]))
    return delay


def validation_context_capacity(values, settings):
    reserve=max(32768,settings.get('agents',{}).get('agent5',{}).get('max_output_tokens',0))
    estimated=len(json.dumps(values,ensure_ascii=False).encode('utf-8'))//2+reserve
    workers=max(1,min(settings.get('policy_page_workers',100),100,2_000_000//max(1,estimated)))
    return workers,estimated


def create_provider_client(provider, key, parameters):
    if provider == "local":
        from policy_mapping_v2.local_llm.client import LocalPolicyClient
        return LocalPolicyClient(parameters)
    if provider == "claude":
        from policy_mapping_v2.pdf_content.providers import ClaudeClient
        return ClaudeClient(key, SimpleNamespace(**{
            **parameters, "claude_workspace_id": parameters.get("claude_workspace_id"),
            "connect_timeout_seconds": min(30, parameters["timeout_seconds"])}))
    import httpx
    from openai import OpenAI
    timeout = httpx.Timeout(parameters["timeout_seconds"], connect=min(30, parameters["timeout_seconds"]))
    transport = httpx.Client(timeout=timeout, limits=httpx.Limits(
        max_connections=100, max_keepalive_connections=100, keepalive_expiry=30))
    try:
        return OpenAI(api_key=key.strip(), max_retries=0, timeout=timeout, http_client=transport)
    except BaseException:
        transport.close()
        raise


def failure_details(exc):
    """Retain SDK/HTTPX causes so a connection failure has an actionable cause."""
    chain, seen = [], set()
    current = exc
    while current is not None and id(current) not in seen and len(chain) < 8:
        seen.add(id(current))
        chain.append({"type": type(current).__name__, "message": str(current)})
        current = current.__cause__ or current.__context__
    names = {row["type"] for row in chain}
    category = ("connect_timeout" if "ConnectTimeout" in names else "read_timeout" if "ReadTimeout" in names else
                "pool_timeout" if "PoolTimeout" in names else "proxy_error" if "ProxyError" in names else
                "connection_error" if names & {"ConnectError", "APIConnectionError", "ConnectionError",
                                                 "ConnectionResetError", "BrokenPipeError"} else "provider_error")
    return {"category": category, "causes": chain,
            "request_id": getattr(exc, "request_id", None), "http_status": getattr(exc, "status_code", None)}


class ClientPool:
    """Page workers borrow thread-safe clients; only the coordinator closes them."""
    def __init__(self, keys, factory=None):
        self.keys, self.factory = dict(keys), factory or create_provider_client
        self.clients, self.lock = {}, threading.RLock()

    def borrow(self, parameters):
        provider = parameters.provider
        values = parameters.snapshot()
        identity = (provider, digest(values))
        with self.lock:
            if identity not in self.clients:
                key = self.keys.get(provider, "").strip()
                if not key:
                    raise ValueError(f"A {provider} API key is required for PDF extraction")
                self.clients[identity] = self.factory(provider, key, values)
            client = self.clients[identity]
        # A page adapter closes its lease, not the shared connection pool.
        return SimpleNamespace(responses=getattr(client, "responses", None),
                               messages=getattr(client, "messages", None), close=lambda: None)

    def close(self):
        with self.lock:
            try:
                for client in self.clients.values():
                    client.close()
            finally:
                self.clients.clear()
                self.keys.clear()
