"""Build model inputs containing only one document's controlled chunk."""

from __future__ import annotations

import base64
import json
from pathlib import Path

from policy_mapping_v2.core.config import MAX_IMAGES_PER_REQUEST
from policy_mapping_v2.core.document_processing.chunking import DocumentChunk
from policy_mapping_v2.core.document_processing.readers import DocumentUnit


def _image_data_uri(path: Path) -> str:
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def serialize_units(units: list[DocumentUnit], *, role: str) -> list[dict]:
    return [
        {
            "page_id": unit.unit_id,
            "locator": unit.locator,
            "role": role,
            "pdf_page_number": unit.page_number,
            "text": unit.text,
            "layout_sensitive": unit.layout_sensitive,
            "unreadable": unit.unreadable,
        }
        for unit in units
    ]


def build_chunk_input(
    *,
    chunk: DocumentChunk,
    task_text: str,
    include_images: bool = True,
) -> list[dict]:
    payload = {
        "document_isolation": {
            "source_id": chunk.source_id,
            "chunk_id": chunk.chunk_id,
            "assigned_page_ids": chunk.primary_unit_ids,
            "context_page_ids": chunk.context_unit_ids,
            "instruction": (
                "Extract or decide only from assigned primary PDF pages. Context pages are supplied "
                "only to preserve meaning and must not create candidates or satisfy page coverage."
            ),
        },
        "context_before": serialize_units(chunk.context_before, role="context_before"),
        "primary_units": serialize_units(chunk.primary_units, role="primary"),
        "context_after": serialize_units(chunk.context_after, role="context_after"),
    }
    content: list[dict] = [
        {"type": "input_text", "text": task_text},
        {"type": "input_text", "text": json.dumps(payload, ensure_ascii=False)},
    ]
    if include_images:
        seen: set[Path] = set()
        for unit in chunk.primary_units:
            path = unit.image_path
            if path is None or path in seen or not path.exists():
                continue
            if not unit.layout_sensitive and unit.text.strip():
                continue
            seen.add(path)
            content.append(
                {
                    "type": "input_text",
                    "text": f"Rendered authoritative source page for {unit.locator} ({unit.unit_id}).",
                }
            )
            content.append(
                {
                    "type": "input_image",
                    "image_url": _image_data_uri(path),
                    "detail": "high",
                }
            )
            if len(seen) >= MAX_IMAGES_PER_REQUEST:
                break
    return [{"role": "user", "content": content}]


def build_candidate_context(
    *,
    source_id: str,
    candidates: list[dict],
    unit_lookup: dict[str, DocumentUnit],
    task_text: str,
) -> list[dict]:
    unit_ids: list[str] = []
    for candidate in candidates:
        for unit_id in candidate.get("source_unit_ids", []):
            if unit_id not in unit_ids:
                unit_ids.append(unit_id)
    units = [unit_lookup[unit_id] for unit_id in unit_ids if unit_id in unit_lookup]
    payload = {
        "document_isolation": {
            "source_id": source_id,
            "instruction": "All candidates and evidence pages belong to this one source document.",
        },
        "candidates": candidates,
        "evidence_pages": serialize_units(units, role="evidence"),
    }
    content: list[dict] = [
        {"type": "input_text", "text": task_text},
        {"type": "input_text", "text": json.dumps(payload, ensure_ascii=False)},
    ]
    seen: set[Path] = set()
    for unit in units:
        if unit.image_path and unit.layout_sensitive and unit.image_path.exists() and unit.image_path not in seen:
            seen.add(unit.image_path)
            content.append(
                {
                    "type": "input_text",
                    "text": f"Rendered source page for {unit.locator} ({unit.unit_id}).",
                }
            )
            content.append(
                {
                    "type": "input_image",
                    "image_url": _image_data_uri(unit.image_path),
                    "detail": "high",
                }
            )
            if len(seen) >= MAX_IMAGES_PER_REQUEST:
                break
    return [{"role": "user", "content": content}]
