"""One real compatibility request before parallel Claude audits, per run/batch."""

from contextlib import contextmanager
from threading import Condition

from .storage import digest, error_message

VERSION = "audit-schema-compatibility-v1"


def is_schema_rejection(exc):
    if getattr(exc, "status_code", None) != 400:
        return False
    text = str(exc).lower()
    return ("compiled grammar" in text or "schema is too complex" in text or
        "schema complexity" in text or ("schema" in text and "compilation" in text) or
        ("too many" in text and ("union" in text or "optional parameter" in text)) or
        ("strict" in text and ("union" in text or "optional parameter" in text)))


class SchemaCompatibilityBlocked(RuntimeError):
    category = "schema_compatibility_blocked"

    def __init__(self, key, reason):
        self.schema_key = key
        super().__init__("Audit skipped without an API request: the shared Claude schema was rejected. " + reason)


class SchemaCompatibilityGate:
    """A batch owns this object; compatible results never leak into a later run."""
    def __init__(self):
        self._condition = Condition()
        self._states = {}

    @staticmethod
    def key(wire):
        body = wire["body"]
        return digest({"provider":wire["provider"], "api_version":wire["api_version"],
            "model":body["model"], "format":body["output_config"]["format"],
            "effort":body["output_config"].get("effort"), "workspace":wire.get("workspace_id")})

    @contextmanager
    def guard(self, wire):
        key = self.key(wire)
        with self._condition:
            while self._states.get(key, {}).get("status") == "checking":
                self._condition.wait()
            state = self._states.get(key, {})
            if state.get("status") == "blocked":
                raise SchemaCompatibilityBlocked(key, state["reason"])
            probe = state.get("status") != "compatible"
            if probe:
                self._states[key] = {"status":"checking", "model_id":wire["body"]["model"]}
        lease = _Lease(self, key, probe)
        try:
            yield lease
        finally:
            with self._condition:
                # A transient request failure does not condemn the schema. Allow
                # one waiting page to probe next; never release the whole queue.
                if probe and self._states[key]["status"] == "checking":
                    self._states[key]["status"] = "unchecked"
                    self._condition.notify_all()

    def snapshot(self):
        with self._condition:
            return {"version":VERSION, "schemas":{key:dict(value) for key,value in self._states.items()}}


class _Lease:
    def __init__(self, gate, key, probe):
        self.gate, self.key, self.probe = gate, key, probe

    def compatible(self):
        with self.gate._condition:
            # A later schema rejection cannot be undone by another in-flight reply.
            state = self.gate._states[self.key]
            if state["status"] != "blocked":
                state["status"] = "compatible"
            self.gate._condition.notify_all()

    def reject(self, exc):
        if is_schema_rejection(exc):
            with self.gate._condition:
                state = self.gate._states[self.key]
                state.update(status="blocked", reason=error_message(exc))
                self.gate._condition.notify_all()

    def evidence(self):
        return {"version":VERSION, "schema_key":self.key,
            "request_role":"compatibility_probe" if self.probe else "parallel_after_compatibility"}
