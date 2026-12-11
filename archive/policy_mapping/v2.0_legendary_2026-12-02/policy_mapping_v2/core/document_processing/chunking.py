"""Deterministic controlled chunking with primary-unit coverage assertions."""

from __future__ import annotations

from dataclasses import dataclass

from policy_mapping_v2.core.config import (
    CHUNK_CONTEXT_UNITS_AFTER,
    CHUNK_CONTEXT_UNITS_BEFORE,
    CHUNK_MAX_CHARACTERS,
    CHUNK_MAX_PRIMARY_UNITS,
    CHUNK_TARGET_CHARACTERS,
)
from policy_mapping_v2.core.document_processing.readers import DocumentUnit


@dataclass(slots=True)
class DocumentChunk:
    chunk_id: str
    source_id: str
    primary_units: list[DocumentUnit]
    context_before: list[DocumentUnit]
    context_after: list[DocumentUnit]
    split_depth: int = 0

    @property
    def primary_unit_ids(self) -> list[str]:
        return [unit.unit_id for unit in self.primary_units]

    @property
    def context_unit_ids(self) -> list[str]:
        return [unit.unit_id for unit in self.context_before + self.context_after]

    @property
    def all_units(self) -> list[DocumentUnit]:
        return self.context_before + self.primary_units + self.context_after

    @property
    def character_count(self) -> int:
        return sum(unit.char_count for unit in self.all_units)


def build_chunks(source_id: str, units: list[DocumentUnit]) -> list[DocumentChunk]:
    if not units:
        return []

    primary_groups: list[list[DocumentUnit]] = []
    current: list[DocumentUnit] = []
    current_chars = 0
    for unit in units:
        would_exceed = (
            current
            and (
                current_chars + unit.char_count > CHUNK_TARGET_CHARACTERS
                or len(current) >= CHUNK_MAX_PRIMARY_UNITS
            )
        )
        hard_exceed = current and current_chars + unit.char_count > CHUNK_MAX_CHARACTERS
        if would_exceed or hard_exceed:
            primary_groups.append(current)
            current = []
            current_chars = 0
        current.append(unit)
        current_chars += unit.char_count
    if current:
        primary_groups.append(current)

    index_by_id = {unit.unit_id: index for index, unit in enumerate(units)}
    chunks: list[DocumentChunk] = []
    for chunk_index, group in enumerate(primary_groups, start=1):
        first_index = index_by_id[group[0].unit_id]
        last_index = index_by_id[group[-1].unit_id]
        before = units[max(0, first_index - CHUNK_CONTEXT_UNITS_BEFORE):first_index]
        after = units[last_index + 1:last_index + 1 + CHUNK_CONTEXT_UNITS_AFTER]
        chunks.append(
            DocumentChunk(
                chunk_id=f"{source_id}-C{chunk_index:04d}",
                source_id=source_id,
                primary_units=group,
                context_before=before,
                context_after=after,
            )
        )
    assert_primary_coverage(units, chunks)
    return chunks


def split_chunk(chunk: DocumentChunk) -> list[DocumentChunk]:
    if len(chunk.primary_units) <= 1:
        return [chunk]
    midpoint = len(chunk.primary_units) // 2
    left_primary = chunk.primary_units[:midpoint]
    right_primary = chunk.primary_units[midpoint:]
    left = DocumentChunk(
        chunk_id=f"{chunk.chunk_id}-L",
        source_id=chunk.source_id,
        primary_units=left_primary,
        context_before=chunk.context_before,
        context_after=right_primary[:1],
        split_depth=chunk.split_depth + 1,
    )
    right = DocumentChunk(
        chunk_id=f"{chunk.chunk_id}-R",
        source_id=chunk.source_id,
        primary_units=right_primary,
        context_before=left_primary[-1:],
        context_after=chunk.context_after,
        split_depth=chunk.split_depth + 1,
    )
    return [left, right]


def assert_primary_coverage(units: list[DocumentUnit], chunks: list[DocumentChunk]) -> None:
    expected = [unit.unit_id for unit in units]
    actual = [unit_id for chunk in chunks for unit_id in chunk.primary_unit_ids]
    if actual != expected:
        raise RuntimeError(
            "Chunk coverage failure: every document unit must be assigned exactly once as primary."
        )
