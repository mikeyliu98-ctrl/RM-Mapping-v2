"""Lossless cleanup of workflow-owned files after a completed export."""

import gzip
from hashlib import sha256
import os
from pathlib import Path
import shutil
import tempfile

from policy_mapping_v2.workflow.storage import atomic_json, file_digest


JOURNAL_SNAPSHOT = "policy-audit-journal-snapshot-v1"


def compact_stage_inputs(directory, manifest):
    """Keep exact audit inputs in gzip and remove verified plain copies."""
    directory = Path(directory).resolve()
    frozen_files = manifest.get("frozen_files", {})
    report = {"files_compacted": 0, "bytes_saved": 0, "warnings": []}
    for stage_id, stage in manifest["stages"].items():
        for attempt in stage.get("attempts", []):
            folder = directory / 'stages' / stage_id / f"attempt-{attempt['attempt']:04d}"
            path = folder / 'input.md' if (folder / 'input.md').is_file() else folder / 'input.json'
            if path.parent != Path(attempt["directory"]) or path.resolve() != path or not path.is_file():
                continue
            relative = path.relative_to(directory).as_posix()
            if relative in frozen_files or not attempt.get("input_sha256"):
                continue
            try:
                saved = _compress_verified(path, attempt["input_sha256"])
            except (OSError, ValueError) as exc:
                report["warnings"].append({"file": relative, "error": str(exc)})
                continue
            if saved:
                report["files_compacted"] += 1
                report["bytes_saved"] += saved
    return report


def _compress_verified(path, expected_hash):
    target = path.with_suffix(path.suffix + '.gz')
    if target.is_symlink():
        raise ValueError("Compressed stage input is a symbolic link")
    original_size = path.stat().st_size
    fd, name = tempfile.mkstemp(prefix=".writing-", dir=path.parent)
    temporary_path = Path(name)
    try:
        with os.fdopen(fd, "wb") as temporary:
            with path.open("rb") as source, gzip.GzipFile(
                filename="", fileobj=temporary, mode="wb", compresslevel=3, mtime=0
            ) as compressed:
                shutil.copyfileobj(source, compressed)
            temporary.flush()
            os.fsync(temporary.fileno())
        checksum = sha256()
        with gzip.open(temporary_path, "rb") as restored:
            for chunk in iter(lambda: restored.read(1024 * 1024), b""):
                checksum.update(chunk)
        if checksum.hexdigest() != expected_hash:
            raise ValueError("Stage input differs from its recorded checksum")
        saved = original_size - temporary_path.stat().st_size
        if saved <= 0:
            return 0
        if target.exists():
            # A retry may find a copy already published. Keep the original if
            # the existing file differs from the verified deterministic gzip.
            if file_digest(target) != file_digest(temporary_path):
                raise ValueError("Existing compressed stage input differs")
        else:
            temporary_path.replace(target)
        path.unlink()
        return saved
    finally:
        temporary_path.unlink(missing_ok=True)


def write_journal_snapshot(logger, *, writer=atomic_json):
    """Replace a derived snapshot with a reference to its journal prefix."""
    writer(logger.directory / 'audit-snapshot.json', {
        "schema_version": JOURNAL_SNAPSHOT,
        "run_id": logger.run_id,
        "started_at_utc": logger.started_at_utc,
        "journal": logger.audit_reference(),
    }, sanitize=False)


def journal_prefix(rows, reference):
    """Replay exactly the prefix the snapshot was bound to, even after resume."""
    if reference is None:
        yield from rows
        return
    length = reference["journal_sequence"]
    tail = reference["journal_tail_sha256"]
    if length == 0 and tail == "":
        return
    for row in rows:
        yield row
        if row["journal_sequence"] == length:
            if row["sha256"] == tail:
                return
            break
    raise ValueError("Audit snapshot journal prefix changed or is missing")


def compact_audit_result(value, reference):
    """Replace embedded audit histories with a reference to the journal."""
    result = dict(value)
    if result.pop("system_audit_log", None) is not None:
        result["system_audit_log_ref"] = dict(reference)
    if isinstance(result.get("result"), dict):
        result["result"] = compact_audit_result(result["result"], reference)
    return result


# run-storage-2: after a run has finished and its export succeeded, the resume
# state in ``checkpoints/`` and the plain-text journal ``logbook.md`` are only
# read again if someone resumes the run. Keep each as a verified gzip copy and
# restore the plain file before any work starts on the run again.
FINISHED_RUN_STORAGE = "finished-run-gzip-v1"


def _finished_run_files(directory):
    directory = Path(directory)
    files = []
    checkpoints = directory / 'checkpoints'
    if checkpoints.is_dir():
        files.extend(path for path in sorted(checkpoints.rglob('*.md'))
                     if path.is_file() and not path.is_symlink())
    journal = directory / 'logbook.md'
    if journal.is_file() and not journal.is_symlink():
        files.append(journal)
    return files


def compact_finished_run(directory):
    """Gzip resume checkpoints and the journal of a finished run, verified byte for byte."""
    directory = Path(directory).resolve()
    report = {"storage": FINISHED_RUN_STORAGE, "files_compacted": 0, "bytes_before": 0,
              "bytes_after": 0, "warnings": []}
    for path in _finished_run_files(directory):
        try:
            expected = file_digest(path)
            size = path.stat().st_size
            if not _compress_verified(path, expected):
                continue
        except (OSError, ValueError) as exc:
            report["warnings"].append({"file": path.relative_to(directory).as_posix(), "error": str(exc)})
            continue
        report["files_compacted"] += 1
        report["bytes_before"] += size
        report["bytes_after"] += path.with_name(path.name + '.gz').stat().st_size
    return report


def expand_finished_run(directory):
    """Restore plain checkpoints and journal before a finished run is worked on again."""
    directory = Path(directory).resolve()
    restored = 0
    candidates = []
    checkpoints = directory / 'checkpoints'
    if checkpoints.is_dir():
        candidates.extend(sorted(checkpoints.rglob('*.md.gz')))
    candidates.append(directory / 'logbook.md.gz')
    for packed in candidates:
        if not packed.is_file() or packed.is_symlink():
            continue
        plain = packed.with_name(packed.name.removesuffix('.gz'))
        if plain.exists():
            # A newer plain copy was written after compaction; it supersedes the gzip.
            packed.unlink()
            continue
        fd, name = tempfile.mkstemp(prefix=".writing-", dir=packed.parent)
        temporary = Path(name)
        try:
            with os.fdopen(fd, "wb") as handle, gzip.open(packed, "rb") as source:
                shutil.copyfileobj(source, handle)
                handle.flush()
                os.fsync(handle.fileno())
            temporary.replace(plain)
            packed.unlink()
            restored += 1
        finally:
            temporary.unlink(missing_ok=True)
    return restored
