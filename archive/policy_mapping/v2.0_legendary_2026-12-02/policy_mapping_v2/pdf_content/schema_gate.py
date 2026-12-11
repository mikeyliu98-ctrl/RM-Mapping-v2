"""One real compatibility request before parallel Claude audits, per run/batch."""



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


