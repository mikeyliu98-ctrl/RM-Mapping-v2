"""Orchestrator-controlled same-document and versioned terminology support."""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path

from policy_mapping_v2.core.config import TERMINOLOGY_CACHE_DIRECTORY, TERMINOLOGY_SERVICE_MODE
from policy_mapping_v2.core.document_processing.readers import DocumentUnit


@lru_cache(maxsize=1)
def _controlled_records() -> list[dict]:
    records: list[dict] = []
    if not TERMINOLOGY_CACHE_DIRECTORY.exists():
        return records
    for path in sorted(TERMINOLOGY_CACHE_DIRECTORY.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        items = payload if isinstance(payload, list) else payload.get("records", [])
        for item in items:
            if isinstance(item, dict):
                records.append({"snapshot_file": path.name, **item})
    return records


class TerminologyService:
    """Resolve context without granting agents unrestricted web access.

    The current policy source remains authoritative.  Returned controlled
    records are semantic support only and never become policy evidence.
    """

    mode = TERMINOLOGY_SERVICE_MODE

    def resolve(
        self,
        *,
        source_term: str,
        page_ids: list[str],
        unit_lookup: dict[str, DocumentUnit],
    ) -> dict:
        term = source_term.strip()
        occurrences = []
        if term:
            folded = term.casefold()
            for page_id, unit in unit_lookup.items():
                if folded in unit.text.casefold():
                    occurrences.append(
                        {
                            "page_id": page_id,
                            "locator": unit.locator,
                            "context_excerpt": self._excerpt(unit.text, term),
                        }
                    )

        requested = [page_id for page_id in page_ids if page_id in unit_lookup]
        controlled_matches = []
        if term:
            folded = term.casefold()
            for record in _controlled_records():
                labels = [
                    str(record.get("preferred_label", "")),
                    *[str(value) for value in record.get("alternative_labels", [])],
                ]
                if any(folded == label.casefold().strip() for label in labels if label.strip()):
                    controlled_matches.append(record)

        return {
            "service_mode": self.mode,
            "source_term": term,
            "requested_context_page_ids": requested,
            "same_document_occurrences": occurrences,
            "controlled_records": controlled_matches,
            "authority_note": (
                "The current policy document is authoritative. Controlled records "
                "support interpretation only and are not policy evidence."
            ),
        }

    @staticmethod
    def _excerpt(text: str, term: str, radius: int = 280) -> str:
        index = text.casefold().find(term.casefold())
        if index < 0:
            return ""
        start = max(0, index - radius)
        end = min(len(text), index + len(term) + radius)
        return text[start:end].strip()

