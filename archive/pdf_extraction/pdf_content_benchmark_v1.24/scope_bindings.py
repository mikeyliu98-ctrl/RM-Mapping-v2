"""Bind opaque source metadata in Python for newly prepared picture inventories.

This changes no model wording or classification. Legacy inventories continue to
require the hash literally returned by the model. A region, page, image reference
or pixel-supply mismatch remains an error with the new binding protocol.
"""
from .storage import digest

VERSION = "python-picture-source-hash-v1"
INVENTORY_VERSION = "measured-picture-scope-inventory-v3"


def binding_available(prepared):
    receipt = prepared.get("picture_scope_preparation") or {}
    candidates = prepared.get("picture_scope_candidates")
    return (prepared.get("content_rules_version", 1) >= 4 and isinstance(candidates, list)
        and receipt.get("version") == INVENTORY_VERSION
        and receipt.get("source_hash_binding") == VERSION
        and receipt.get("inventory_sha256") == digest(candidates))


def source_context(prepared, context):
    value = dict(context)
    if binding_available(prepared):
        value["source_hash_binding"] = VERSION
    return value


def binding_enabled(prepared, context):
    return binding_available(prepared) and context.get("source_hash_binding") == VERSION
