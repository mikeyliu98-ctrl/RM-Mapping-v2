"""Incremental journal for the existing complete analytical audit logger.

Every completed public mutation flushes all new specialized rows, not just the
event row. A crash during an API call therefore leaves its request receipt and
all earlier candidate/coverage histories on disk. Full snapshots are checkpoints;
the hash-chained journal remains the append-only source of truth.
"""

from functools import wraps
import gzip
import json
import os
from pathlib import Path
import threading

from policy_mapping_v2.core.audit_logging import PipelineAuditLogger, sanitize_for_audit
from policy_mapping_v2.workflow.retention import (
    JOURNAL_SNAPSHOT,
    compact_audit_result,
    journal_prefix,
    write_journal_snapshot,
)
from policy_mapping_v2.workflow.storage import (
    atomic_record,
    canonical,
    digest,
    read_json,
    saved_path,
    utc_now,
)


PAYLOAD_INLINE_BYTES = 2048

TABLES = {
    "events": "_events", "agent_io": "_agent_io",
    "candidate_history": "_candidate_history", "field_changes": "_field_changes",
    "page_coverage": "_page_coverage", "agent5_audit": "_agent5_audit",
    "terminology_log": "_terminology_log", "errors_retries": "_errors_retries",
    "reconciliation": "_reconciliation",
}


def journal_path(directory):
    directory = Path(directory)
    legacy = directory / 'logbook.jsonl'
    markdown = directory / 'logbook.md'
    packed = directory / 'logbook.md.gz'  # a finished run's verified gzip copy
    if not markdown.is_file() and not legacy.is_file() and packed.is_file():
        return packed
    return markdown if markdown.is_file() or not legacy.is_file() else legacy


def _markdown_row(row):
    encoded = canonical(row).replace('`', r'\u0060')
    return f"- {row['journal_sequence']} · {row['family']} · `{encoded}`\n"


def iter_journal(path):
    path = Path(path)
    if not path.is_file() and path.name in {'logbook.md', 'logbook.jsonl'}:
        path = journal_path(path.parent)
    if not path.exists():
        return
    previous = ""
    packed = path.name.endswith('.gz')
    with (gzip.open(path, 'rt', encoding='utf-8') if packed else path.open(encoding="utf-8")) as handle:
        markdown = path.name.endswith(('.md', '.md.gz'))
        if markdown and (next(handle, '') != '# Workflow logbook\n' or next(handle, '') != '\n'):
            raise ValueError('Invalid Markdown logbook header')
        for line_number, line in enumerate(handle, 1):
            try:
                if markdown:
                    label, sep, record = line.partition(' · `')
                    if not label.startswith('- ') or not sep or not record.endswith('`\n'):
                        raise ValueError('Invalid Markdown journal entry')
                    row = json.loads(record[:-2])
                    if label != f"- {row['journal_sequence']} · {row['family']}":
                        raise ValueError('Journal entry label changed')
                else:
                    row = json.loads(line)
                checksum = row.pop("sha256")
                if row["previous_sha256"] != previous or digest(row) != checksum:
                    raise ValueError("Journal hash chain changed")
                if row["journal_sequence"] != line_number:
                    raise ValueError("Journal sequence changed")
                row["sha256"] = checksum
                previous = checksum
                yield row
            except (ValueError, KeyError) as exc:
                raise ValueError(f"Logbook integrity failure at line {line_number}") from exc


def read_journal(path):
    return list(iter_journal(path))


def snapshot_from_journal(path, *, run_id, started_at_utc=None, reference=None):
    snapshot = {"run_id": run_id, "started_at_utc": started_at_utc or utc_now(),
                "run_summary": {}, "logging_errors": [], **{key: [] for key in TABLES}}
    for row in journal_prefix(iter_journal(path), reference):
        family, payload = row["family"], row["payload"]
        if family in TABLES:
            snapshot[family].append(payload)
        elif family == "run_summary":
            snapshot["run_summary"] = {key: read_audit_payload(Path(path).parent, value)
                if isinstance(value, dict) and "audit_payload_file" in value else value
                for key, value in payload.items()}
        elif family == "logging_errors":
            snapshot["logging_errors"] = payload
    return snapshot


class DurableAuditLogger(PipelineAuditLogger):
    def _payload_reference(self, value):
        """Keep full sanitized payloads once; readable logs contain verified links."""
        safe = sanitize_for_audit(value)
        encoded = canonical(safe).encode("utf-8")
        if len(encoded) <= PAYLOAD_INLINE_BYTES:
            return safe
        checksum = digest(encoded)
        external = self._external_payloads.pop(checksum, None)
        if external is not None:
            # Identical bytes already live in a call receipt: link, verified by hash on read.
            return {"audit_payload_file": external[0], "audit_payload_field": external[1],
                    "canonical_sha256": checksum, "canonical_bytes": len(encoded),
                    'storage': 'call-receipt'}
        relative = Path('audit-payloads') / (checksum + '.md.gz')
        target = self.directory / relative
        if not target.exists():
            atomic_record(target, safe, sanitize=False)
        return {"audit_payload_file": relative.as_posix(),
                "canonical_sha256": checksum, "canonical_bytes": len(encoded),
                'storage': 'gzip-markdown', 'stored_bytes': target.stat().st_size}

    def register_external_payload(self, value, path, field, *, root=None):
        """Let the next identical payload point to ``field`` of a saved record instead of a copy."""
        safe = sanitize_for_audit(value)
        encoded = canonical(safe).encode("utf-8")
        if len(encoded) <= PAYLOAD_INLINE_BYTES:
            return
        try:
            relative = Path(path).resolve().relative_to(self.directory.resolve())
            stored = read_json(path)
        except (OSError, ValueError):
            return
        if not isinstance(stored, dict) or digest(stored.get(field)) != digest(encoded):
            return
        self._external_payloads[digest(encoded)] = (relative.as_posix(), field)

    def _append_event(self, **kwargs):
        if "payload" in kwargs:
            kwargs["payload"] = self._payload_reference(kwargs["payload"])
        return super()._append_event(**kwargs)

    def log_agent_call(self, **kwargs):
        for key in ("instructions", "structured_input", "raw_response", "parsed_response",
                    "validation_result", "state_before", "state_after"):
            if key in kwargs:
                kwargs[key] = self._payload_reference(kwargs[key])
        return super().log_agent_call(**kwargs)

    def __init__(self, *, run_id, directory, started_at_utc=None):
        super().__init__(run_id=run_id, started_at_utc=started_at_utc)
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        if (self.directory / 'logbook.md.gz').is_file():
            # Writing resumes on a finished run: restore its plain journal first.
            from policy_mapping_v2.workflow.retention import expand_finished_run
            expand_finished_run(self.directory)
        self.journal_path = journal_path(self.directory)
        self._persist_lock = threading.RLock()
        self._mutation_depth = 0
        self._counts = {key: 0 for key in TABLES}
        self._summary_hash = ""
        self._errors_hash = ""
        self._journal_sequence = 0
        self._journal_hash = ""
        self._external_payloads = {}

    @classmethod
    def open(cls, directory, *, run_id, started_at_utc=None):
        logger = cls(run_id=run_id, directory=directory, started_at_utc=started_at_utc)
        rows = read_journal(logger.journal_path)
        if rows:
            restored = PipelineAuditLogger.from_snapshot(snapshot_from_journal(
                logger.journal_path, run_id=run_id, started_at_utc=started_at_utc))
            for attribute in list(TABLES.values()) + [
                "_sequence", "_run_summary", "_logging_errors", "_candidate_latest_json"]:
                setattr(logger, attribute, getattr(restored, attribute))
            logger._counts = {key: len(getattr(logger, attr)) for key, attr in TABLES.items()}
            logger._summary_hash = digest(logger._run_summary)
            logger._errors_hash = digest(logger._logging_errors)
            logger._journal_sequence = rows[-1]["journal_sequence"]
            logger._journal_hash = rows[-1]["sha256"]
            logger._restore_candidate_payloads()
        return logger

    def _flush_deltas(self):
        records = []
        with self._lock:
            for family, attribute in TABLES.items():
                values = getattr(self, attribute)
                for index in range(self._counts[family], len(values)):
                    item = values[index]
                    updates = {}
                    for key, value in item.model_dump(mode="json").items():
                        if key.endswith("_json") and isinstance(value, str) and len(value.encode("utf-8")) > PAYLOAD_INLINE_BYTES:
                            updates[key] = canonical(self._payload_reference(json.loads(value)))
                    if updates:
                        values[index] = item.model_copy(update=updates)
                records.extend((value.event_sequence, family, value.model_dump(mode="json"))
                               for value in values[self._counts[family]:])
            records.sort(key=lambda item: (item[0], item[1]))
            if digest(self._run_summary) != self._summary_hash:
                records.append((self._sequence, "run_summary", {
                    key: self._payload_reference(value) for key, value in self._run_summary.items()}))
            if digest(self._logging_errors) != self._errors_hash:
                records.append((self._sequence, "logging_errors", list(self._logging_errors)))
            if not records:
                return
            sequence, previous = self._journal_sequence, self._journal_hash
            lines = []
            for _, family, payload in records:
                sequence += 1
                row = {"journal_sequence": sequence, "previous_sha256": previous,
                       "timestamp_utc": utc_now(), "family": family, "payload": payload}
                row["sha256"] = digest(row)
                previous = row["sha256"]
                if self.journal_path.suffix == '.md':
                    lines.append(_markdown_row(row))
                else:
                    lines.append(canonical(row) + '\n')
            with self.journal_path.open("a", encoding="utf-8") as handle:
                if self.journal_path.suffix == '.md' and handle.tell() == 0:
                    handle.write('# Workflow logbook\n\n')
                handle.write("".join(lines))
                handle.flush()
                os.fsync(handle.fileno())
            self._journal_sequence, self._journal_hash = sequence, previous
            self._counts = {key: len(getattr(self, attr)) for key, attr in TABLES.items()}
            self._summary_hash = digest(self._run_summary)
            self._errors_hash = digest(self._logging_errors)

    def _restore_candidate_payloads(self):
        for key, value in self._candidate_latest_json.items():
            decoded = json.loads(value)
            if isinstance(decoded, dict) and "audit_payload_file" in decoded:
                self._candidate_latest_json[key] = canonical(read_audit_payload(self.directory, decoded))

    def checkpoint(self, *, journal_only=False):
        with self._persist_lock:
            self._flush_deltas()
            if journal_only:
                write_journal_snapshot(self, writer=atomic_record)
                saved_path(self.directory / 'audit-snapshot.json.gz').unlink(missing_ok=True)
                return
            # All model fields were sanitized when recorded. Avoid rescanning
            # the entire history at every stage boundary.
            snapshot = self.snapshot()
            atomic_record(self.directory / 'audit-snapshot.md.gz', snapshot, sanitize=False)
            atomic_record(self.directory / 'audit-snapshot.md', {
                "schema_version": "policy-audit-snapshot-ref-v1", "run_id": self.run_id,
                'snapshot_file': 'audit-snapshot.md.gz', 'canonical_sha256': digest(snapshot),
                "journal": self.audit_reference(),
                "counts": {key: len(getattr(self, attribute)) for key, attribute in TABLES.items()},
            }, sanitize=False)

    def audit_reference(self):
        return {"schema_version": "policy-audit-journal-ref-v1", "run_id": self.run_id,
                'journal_file': self.journal_path.name, 'journal_sequence': self._journal_sequence,
                "journal_tail_sha256": self._journal_hash,
                "paths_relative_to": "workflow_directory"}

    def adopt_export_snapshot(self, snapshot):
        """Import only the exporter's strictly appended audit records."""
        with self._persist_lock:
            restored = PipelineAuditLogger.from_snapshot(snapshot)
            for family, attribute in TABLES.items():
                before, after = getattr(self, attribute), getattr(restored, attribute)
                if len(after) < len(before) or after[:len(before)] != before:
                    raise ValueError(f"Exporter rewrote prior {family} records")
            for attribute in list(TABLES.values()) + [
                "_sequence", "_run_summary", "_logging_errors", "_candidate_latest_json"]:
                setattr(self, attribute, getattr(restored, attribute))
            self._restore_candidate_payloads()
            self._flush_deltas()


def _durable(method):
    @wraps(method)
    def wrapped(self, *args, **kwargs):
        with self._persist_lock:
            self._mutation_depth += 1
            try:
                return method(self, *args, **kwargs)
            finally:
                self._mutation_depth -= 1
                if self._mutation_depth == 0:
                    self._flush_deltas()
    return wrapped


for _name in ("log_event", "log_agent_call", "log_candidate_transition", "log_page_coverage",
              "log_agent5_audit", "log_terminology_call", "log_error", "log_reconciliation",
              "update_run_summary", "record_internal_logging_failure"):
    setattr(DurableAuditLogger, _name, _durable(getattr(DurableAuditLogger, _name)))


def read_audit_snapshot(path):
    """Read original full snapshots or the compact index + gzip snapshot format."""
    path = Path(path)
    value = read_json(path)
    if value.get("schema_version") == JOURNAL_SNAPSHOT:
        return _read_journal_snapshot(path, value)
    if value.get("schema_version") != "policy-audit-snapshot-ref-v1":
        return value
    target = (path.parent / value["snapshot_file"]).resolve()
    if path.parent.resolve() not in target.parents:
        raise ValueError("Audit snapshot reference escaped workflow directory")
    try:
        snapshot = read_json(target)
    except (OSError, EOFError, ValueError) as exc:
        raise ValueError("Audit snapshot changed or is corrupt") from exc
    if digest(snapshot) != value["canonical_sha256"]:
        raise ValueError("Audit snapshot changed")
    return snapshot


def read_audit_payload(directory, reference):
    """Resolve a full payload and verify its canonical hash (old JSON or gzip)."""
    directory = Path(directory).resolve()
    path = (directory / reference["audit_payload_file"]).resolve()
    if directory not in path.parents:
        raise ValueError("Audit payload escaped run directory")
    try:
        payload = read_json(path)
        if "audit_payload_field" in reference:
            payload = payload[reference["audit_payload_field"]]
    except (OSError, EOFError, ValueError, KeyError, TypeError) as exc:
        raise ValueError("Audit payload changed or is corrupt") from exc
    if digest(payload) != reference["canonical_sha256"]:
        raise ValueError("Audit payload changed")
    return payload


def _read_journal_snapshot(path, value):
    reference = value["journal"]
    journal = (path.parent / reference['journal_file']).resolve()
    if journal.parent != path.parent.resolve() or reference['journal_file'] not in {'logbook.jsonl', 'logbook.md'}:
        raise ValueError("Invalid audit snapshot journal path")
    snapshot = snapshot_from_journal(journal, run_id=value["run_id"],
        started_at_utc=value["started_at_utc"], reference=reference)
    return PipelineAuditLogger.from_snapshot(snapshot).snapshot()
