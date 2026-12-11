"""Prompt-cache-friendly request layout (prompt-cache-v1, pilot profile only).

Provider prompt caches reuse the longest identical *start* of a request. Before
this layout, almost every Stage 6 matching call began differently, because the
response schema listed the candidate's own option numbers and the criteria
block depended on each candidate's option set. This module keeps the criteria
each candidate receives exactly as before and only changes how a request is
packaged:

* a single response schema for every matching call (Python still checks that
  every assigned option was assessed exactly once);
* a shared first message per Roadmap domain: the fixed task text plus the
  criteria of the candidate's own domain family, which every candidate of that
  domain is given anyway; the candidate's other options follow in a second
  message, in a stable order;
* a warm-up gate: the first Stage 6 request with a given prefix is sent alone,
  and requests sharing that prefix wait for it (bounded), so the parallel burst
  can read the cache instead of all writing it at once;
* a ``prompt_cache_key`` for OpenAI requests, so requests sharing a prefix are
  routed to the same cache.

None of this changes the criteria, rules or candidates that the agents see.
"""
from __future__ import annotations

import json
import threading
import time

from policy_mapping_v2.workflow.storage import digest

VERSION = "prompt-cache-v1"
CRITERIA_MARKER = "\nShared complete Roadmap criteria:\n"
DEFAULT_WARMUP_SECONDS = 120

# No braces or brackets: saved requests are decoded by scanning for JSON.
MATCHING_TASK = (
    "Review ONE policy candidate, named in a later message, against its supplied Roadmap options. "
    "The candidate's own Roadmap domain criteria follow below; any further supplied options follow "
    "in a separate message. Assess ONLY the numbers listed for the candidate in "
    "required_specific_action_numbers and domain_other_action_numbers. "
    "specific_tests must contain exactly one entry for every required_specific_action_numbers entry and "
    "no other Action. Give each entry a source-grounded survives flag and reason, including a brief "
    "exclusion for an irrelevant supplied alternative. Every surviving specific option must include its "
    "complete component_assessment; a rejected one may set component_assessment to null. Never place a "
    "domain Other in specific_tests. If any specific Action survives, select the strongest and set "
    "other_tests to null. If none survives, give other_tests exactly one entry for EVERY "
    "domain_other_action_numbers entry, each with its complete component_assessment, including rejected "
    "alternatives. Select the strongest source-supported surviving Other; do not prefer the initial "
    "candidate domain merely because it names the document sector. If no Other survives, exclude. "
    "Candidate validity is separate from the specificity of a Roadmap link. Unresolved numeric or source "
    "evidence cannot be hidden as Low. Use the complete same-source page images and controlling "
    "activity and KPI context. Select primary and secondary links only from the supported options. "
    "Leave second_Roadmap_Action_linkage null unless a second Action has nearly the same degree of "
    "relevance and direct source support as the primary match. Python assembles the canonical "
    "comparison. Do not return a candidate list or introduce any other Action number."
)
FURTHER_CRITERIA = "Further supplied Roadmap options for the candidate named in the next message."


def apply_profile(profile):
    """Freeze the prompt-cache layout into a profile (pilot profile only)."""
    profile["prompt_cache_version"] = VERSION
    profile["prompt_cache_warmup"] = True
    profile["prompt_cache_key"] = True


def enabled(profile) -> bool:
    return bool(profile and profile.get("prompt_cache_version") == VERSION)


def criteria_blocks(options, domain):
    """Split a candidate's options into its own domain family and the rest.

    Both parts are ordered by Action number, so candidates of one domain share the
    first block exactly and often share the start of the second.
    """
    own = {row["roadmap_action_number"]: row for row in sorted(options, key=lambda r: r["roadmap_action_number"])
           if row.get("domain") == domain}
    rest = {row["roadmap_action_number"]: row for row in sorted(options, key=lambda r: r["roadmap_action_number"])
            if row.get("domain") != domain}
    return own, rest


def matching_messages(options, domain):
    """Shared criteria messages that open a cache-layout matching request."""
    own, rest = criteria_blocks(options, domain)
    compact = dict(ensure_ascii=False, separators=(",", ":"))
    messages = [{"role": "user", "content": [{"type": "input_text", "text":
        MATCHING_TASK + CRITERIA_MARKER + json.dumps(own, **compact)}]}]
    if rest:
        messages.append({"role": "user", "content": [{"type": "input_text", "text":
            FURTHER_CRITERIA + CRITERIA_MARKER + json.dumps(rest, **compact)}]})
    return messages


def prefix_identity(wire, provider) -> str:
    """Digest of the request start that a provider cache could reuse.

    It covers the model, instructions, response schema and the first message when
    that message is a shared criteria block. Other first messages are left out,
    so requests that share only instructions and schema still group together.
    """
    if provider == "claude":
        first = (wire.get("messages") or [None])[0]
        shared = {"model": wire.get("model"), "system": wire.get("system"),
                  "format": wire.get("output_config")}
    else:
        first = (wire.get("input") or [None])[0]
        shared = {"model": wire.get("model"), "instructions": wire.get("instructions"),
                  "format": wire.get("text")}
    text = json.dumps(first, ensure_ascii=False) if first is not None else ""
    if CRITERIA_MARKER.strip() in text:
        shared["first"] = first
    return digest(shared)


def cache_key(identity: str) -> str:
    return "pm-" + identity[:24]


class WarmupGate:
    """Let the first request with a prefix go alone; others wait for it, with a time limit."""

    def __init__(self):
        self._lock = threading.Lock()
        self._events = {}

    def enter(self, identity, *, timeout=DEFAULT_WARMUP_SECONDS, check_cancel=None, clock=time.monotonic):
        """Return ``(role, event, waited_seconds)``; the leader must call ``event.set()``."""
        with self._lock:
            event = self._events.get(identity)
            if event is None:
                event = self._events[identity] = threading.Event()
                return "leader", event, 0.0
        started = clock()
        while not event.is_set() and clock() - started < timeout:
            event.wait(1.0)
            if check_cancel is not None:
                check_cancel()
        return ("follower" if event.is_set() else "timed_out"), None, clock() - started
