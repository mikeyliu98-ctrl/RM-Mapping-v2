"""Strip leaked status notices and editorial prefixes from exported descriptions.

Workflow status notices (such as ``Proposal only. Adoption or commencement is
unverified.``) belong strictly in the ``explanation`` column, never in
``policy_action``, ``target_description``, or ``target``. This module cleans
exported descriptions deterministically before workbook generation and logs
every change for full auditability.
"""

from __future__ import annotations

import re

from policy_mapping_v2.rules.proposal_status import (
    PLANNED_NOTICE,
    PROPOSAL_NOTICE,
    UNVERIFIED_NOTICE,
)

VERSION = "description-cleanup-v1"

_EXACT_NOTICES = (
    PROPOSAL_NOTICE,
    PLANNED_NOTICE,
    UNVERIFIED_NOTICE,
)

_PREFIX_PATTERNS = (
    re.compile(r"^\s*\[?\s*status\s*:\s*proposal\s+only\.?\s*\]?\s*", re.I),
    re.compile(
        r"^\s*[\[(]?\s*proposal\s+only\.?\s*"
        r"(?:adoption\s+or\s+commencement\s+is\s+unverified\.?)?\s*[\])]?\s*[:\-–—]?\s*",
        re.I,
    ),
    re.compile(
        r"^\s*[\[(]?\s*approved\s+measure\.?\s*implementation\s+is\s+planned\s+or\s+pending\.?\s*[\])]?\s*[:\-–—]?\s*",
        re.I,
    ),
    re.compile(
        r"^\s*[\[(]?\s*implementation\s+status\s+unverified\.?\s*[\])]?\s*[:\-–—]?\s*",
        re.I,
    ),
    re.compile(
        r"^\s*[\[(]?\s*(?:proposed(?:\s+(?:measure|action|target|bill|provision))?|"
        r"draft(?:\s+(?:proposal|measure|action|target))?)\s*[\])]?\s*:\s*",
        re.I,
    ),
    re.compile(r"^\s*[\[(]\s*proposed\s*[\])]\s+", re.I),
)


def clean_description(text: str) -> str:
    """Remove leading status notices or editorial labels without altering policy meaning."""
    if not text or not isinstance(text, str):
        return text
    original = text
    current = text.strip()
    changed = True
    while changed:
        changed = False
        for notice in _EXACT_NOTICES:
            if current.casefold().startswith(notice.casefold()):
                candidate = current[len(notice):].lstrip(" :-–—\t\n")
                if len(candidate) >= 4:
                    current = candidate
                    changed = True
                    break
        if changed:
            continue
        for pattern in _PREFIX_PATTERNS:
            match = pattern.match(current)
            if match:
                candidate = current[match.end():].lstrip()
                if len(candidate) >= 4:
                    current = candidate
                    changed = True
                    break
    if current == original.strip():
        return original
    if current and current[0].islower():
        current = current[0].upper() + current[1:]
    return current


def clean_row_descriptions(rows, *, fields, logger=None, source_id=""):
    """Clean description fields in-place on exported action or target rows."""
    cleaned = 0
    for row in rows:
        for field in fields:
            before = getattr(row, field, None)
            if not isinstance(before, str):
                continue
            after = clean_description(before)
            if after != before:
                setattr(row, field, after)
                cleaned += 1
                if logger is not None:
                    logger.log_event(
                        pipeline_stage="export",
                        event_type="DESCRIPTION_ARTIFACT_CLEANED",
                        status="NORMALIZED",
                        source_id=source_id,
                        summary=f"Stripped leaked status prefix from exported {field}.",
                        payload={"field": field, "before": before, "after": after},
                    )
    return cleaned


def clean_export_descriptions(logger, mappings):
    """Clean exported action and target descriptions across all document mappings."""
    total = 0
    for mapping in mappings:
        source_id = mapping.extraction.runtime.record.source_id
        total += clean_row_descriptions(
            mapping.action_rows, fields=("policy_action",), logger=logger, source_id=source_id
        )
        total += clean_row_descriptions(
            mapping.target_rows, fields=("target_description", "target"), logger=logger, source_id=source_id
        )
    return total
