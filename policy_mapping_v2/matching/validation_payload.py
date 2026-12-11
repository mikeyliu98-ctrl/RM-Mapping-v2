"""Share identical Roadmap criteria within an Agent 5 validation request."""

from copy import deepcopy
import json

from policy_mapping_v2.workflow.storage import digest


INSTRUCTIONS = (
    "Roadmap options and shortlist records use references into shared_roadmap_criteria. "
    "Resolve each reference to its full criteria record before adjudicating. "
    "A candidate may use only the options assigned to it, even when the shared criteria contain other options."
)
SHORTLIST_FIELDS = ("original_python_shortlist", "agents_3_4_supplied_roadmap_options")


def compact_validation_input(input_items, *, shared_first=False):
    """Preserve each full criterion and the ordered references for each candidate."""
    items = deepcopy(input_items)
    for message in items:
        for part in message.get("content", []):
            if part.get("type") != "input_text":
                continue
            try:
                payload = json.loads(part["text"])
            except ValueError:
                continue
            if not isinstance(payload, dict) or not payload.get("candidates") or "evidence_pages" not in payload:
                continue
            shared = {}

            def references(criteria):
                result = []
                for criterion in criteria:
                    number = criterion["roadmap_action_number"]
                    key = number if shared.get(number, criterion) == criterion else f"{number}@{digest(criterion)}"
                    shared[key] = criterion
                    result.append(key)
                return result

            for candidate in payload["candidates"]:
                candidate["roadmap_options"] = references(candidate["roadmap_options"])
                control = candidate.get("roadmap_shortlist_control") or {}
                for field in SHORTLIST_FIELDS:
                    if field in control:
                        control[field] = references(control[field])
            if shared_first:
                # general-v1+: sorted shared Roadmap criteria come before candidate-specific
                # fields so repeated validation/vote calls reuse the provider prompt cache.
                ordered = {"shared_roadmap_criteria": dict(sorted(shared.items()))}
                if "document_isolation" in payload:
                    ordered["document_isolation"] = payload["document_isolation"]
                for key, value in payload.items():
                    if key not in ordered:
                        ordered[key] = value
            else:
                ordered = {**payload, "shared_roadmap_criteria": shared}
            part["text"] = json.dumps(ordered, ensure_ascii=False, separators=(",", ":"))
            return items
    return input_items
