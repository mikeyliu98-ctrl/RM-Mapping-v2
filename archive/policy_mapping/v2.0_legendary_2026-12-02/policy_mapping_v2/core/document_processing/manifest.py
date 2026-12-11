"""Pre-extraction corpus lock and no-drop document state machine."""

from __future__ import annotations

from pathlib import Path
import hashlib

from policy_mapping_v2.core.schemas import (
    AccessibilityStatus,
    DocumentState,
    FinalDisposition,
    SourceManifestRecord,
    StateTransition,
)


_ALLOWED_TRANSITIONS: dict[DocumentState, set[DocumentState]] = {
    DocumentState.QUEUED: {
        DocumentState.EXTRACTION_COMPLETE,
        DocumentState.FINAL_DISPOSITION,
    },
    DocumentState.EXTRACTION_COMPLETE: {
        DocumentState.MATCHING_COMPLETE,
        DocumentState.FINAL_DISPOSITION,
    },
    DocumentState.MATCHING_COMPLETE: {
        DocumentState.VALIDATION_COMPLETE,
        DocumentState.FINAL_DISPOSITION,
    },
    DocumentState.VALIDATION_COMPLETE: {
        DocumentState.OMISSION_AUDIT_PENDING,
        DocumentState.FINAL_DISPOSITION,
    },
    DocumentState.OMISSION_AUDIT_PENDING: {
        DocumentState.MATCHING_COMPLETE,
        DocumentState.ZERO_ROW_CHALLENGE_PENDING,
        DocumentState.FINAL_DISPOSITION,
    },
    DocumentState.ZERO_ROW_CHALLENGE_PENDING: {
        DocumentState.MATCHING_COMPLETE,
        DocumentState.FINAL_DISPOSITION,
    },
    DocumentState.FINAL_DISPOSITION: set(),
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def lock_source_manifest(
    paths: list[Path],
    *,
    country: str,
) -> list[SourceManifestRecord]:
    """Enumerate every in-scope file before substantive review."""

    if not paths:
        raise ValueError("At least one in-scope policy document is required.")

    records: list[SourceManifestRecord] = []
    for index, path in enumerate(paths, start=1):
        if not path.exists() or not path.is_file():
            raise FileNotFoundError(path)
        records.append(
            SourceManifestRecord(
                source_id=f"D{index:03d}",
                exact_uploaded_filename=path.name,
                file_identifier=str(path.resolve()),
                country=country.strip(),
                file_sha256=sha256_file(path),
                accessibility_status=AccessibilityStatus.ACCESSIBLE,
                current_review_state=DocumentState.QUEUED,
            )
        )

    if len(records) != len(paths):
        raise RuntimeError("SOURCE_MANIFEST_INCOMPLETE")
    if len({record.source_id for record in records}) != len(records):
        raise RuntimeError("Manifest source_id values are not unique.")
    return records


def detect_exact_duplicate_files(records: list[SourceManifestRecord]) -> None:
    """Disposition only byte-identical duplicate manifestations."""

    first_by_hash: dict[str, SourceManifestRecord] = {}
    for record in records:
        previous = first_by_hash.get(record.file_sha256)
        if previous is None:
            first_by_hash[record.file_sha256] = record
            continue
        record.duplicate_of_source_id = previous.source_id
        record.final_disposition = FinalDisposition.DUPLICATE
        transition_state(
            record,
            DocumentState.FINAL_DISPOSITION,
            f"Byte-identical duplicate of {previous.source_id}.",
        )


def transition_state(
    record: SourceManifestRecord,
    to_state: DocumentState,
    reason: str,
) -> None:
    current = record.current_review_state
    if to_state not in _ALLOWED_TRANSITIONS[current]:
        raise RuntimeError(
            f"Invalid state transition for {record.source_id}: "
            f"{current.value} -> {to_state.value}"
        )
    record.state_history.append(
        StateTransition(
            from_state=current.value,
            to_state=to_state.value,
            reason=reason,
        )
    )
    record.current_review_state = to_state


def set_final_disposition(
    record: SourceManifestRecord,
    disposition: FinalDisposition,
    reason: str,
) -> None:
    record.final_disposition = disposition
    if record.current_review_state != DocumentState.FINAL_DISPOSITION:
        transition_state(record, DocumentState.FINAL_DISPOSITION, reason)


def assert_manifest_conservation(records: list[SourceManifestRecord], n_corpus: int) -> None:
    if len(records) != n_corpus:
        raise RuntimeError("DOCUMENT_DROPPED_FROM_QUEUE")
    if len({record.source_id for record in records}) != n_corpus:
        raise RuntimeError("DOCUMENT_DROPPED_FROM_QUEUE")
    active_or_final = sum(
        1
        for record in records
        if record.current_review_state in set(DocumentState)
    )
    if active_or_final != n_corpus:
        raise RuntimeError("DOCUMENT_DROPPED_FROM_QUEUE")
