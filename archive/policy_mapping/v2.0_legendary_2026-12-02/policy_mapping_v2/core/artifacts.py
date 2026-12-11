"""Versioned workbook, audit-log, coverage-report, and ZIP artifact creation."""

from __future__ import annotations

from contextlib import nullcontext
from dataclasses import dataclass
from datetime import date
from io import BytesIO
from pathlib import Path
import re
from hashlib import sha256
import tempfile
import threading
import zipfile

from policy_mapping_v2.core.document_processing.audit import audit_json_bytes, coverage_csv_bytes
from policy_mapping_v2.core.audit_logging import PipelineAuditLogger, validate_system_log_workbook
from policy_mapping_v2.core.excel_writer import build_policy_mapping_workbook
from policy_mapping_v2.core.export_validator import validate_exported_workbook
from policy_mapping_v2.core.schemas import PolicyMappingResult


_EXPORT_LOCK = threading.Lock()


@dataclass(slots=True)
class ExportArtifacts:
    workbook_filename: str
    workbook_bytes: bytes
    audit_filename: str
    audit_bytes: bytes
    coverage_filename: str
    coverage_bytes: bytes
    system_log_filename: str
    system_log_bytes: bytes
    package_filename: str
    package_bytes: bytes
    validated_counts: dict[str, int]


def safe_country_name(country: str) -> str:
    value = re.sub(r"[^A-Za-z0-9._-]+", "_", country.strip())
    value = re.sub(r"_+", "_", value).strip("_.")
    return value or "Country"


def next_version(output_directory: Path, *, country: str) -> int:
    output_directory.mkdir(parents=True, exist_ok=True)
    safe = re.escape(safe_country_name(country))
    pattern = re.compile(
        rf"^Policy_Mapping_{safe}_v(\d{{3}})_\d{{4}}-\d{{2}}-\d{{2}}(?:_PARTIAL)?\.xlsx$"
    )
    versions = []
    for path in output_directory.glob("Policy_Mapping_*.xlsx"):
        match = pattern.match(path.name)
        if match:
            versions.append(int(match.group(1)))
    return max(versions, default=0) + 1


def create_export_artifacts(
    result: PolicyMappingResult,
    *,
    output_directory: Path | None = None,
    version: int | None = None,
    audit_markdown=None,
) -> ExportArtifacts:
    output_directory = Path(output_directory) if output_directory is not None else None
    lock = _EXPORT_LOCK if output_directory is not None else nullcontext()
    with lock:
        country = safe_country_name(result.audit_report.country)
        today = date.today().isoformat()
        if output_directory is not None:
            output_directory.mkdir(parents=True, exist_ok=True)
            version = version or next_version(
                output_directory,
                country=result.audit_report.country,
            )
        else:
            version = version or 1
        suffix = "" if result.audit_report.complete_export else "_PARTIAL"
        stem = f"Policy_Mapping_{country}_v{version:03d}_{today}{suffix}"
        workbook_filename = f"{stem}.xlsx"
        audit_filename = f"{stem}_audit.md" if audit_markdown else f"{stem}_audit.json"
        coverage_filename = f"{stem}_coverage.csv"
        safe_run_id = re.sub(r"[^A-Za-z0-9._-]+", "_", result.audit_report.run_id)
        system_log_filename = f"policy_mapping_system_log_{safe_run_id}.xlsx"
        package_filename = f"{stem}_delivery.zip"

        logger = PipelineAuditLogger.from_snapshot(
            result.system_audit_log
            or {
                "run_id": result.audit_report.run_id,
                "started_at_utc": result.audit_report.started_at_utc,
                "run_summary": {
                    "country": result.audit_report.country,
                    "rules_version": result.audit_report.rules_version,
                    "methodology_version": result.audit_report.methodology_version,
                },
            }
        )
        logger.log_event(
            pipeline_stage="artifact_export",
            event_type="ARTIFACT_EXPORT_STARTED",
            component="Python artifact exporter",
            summary="Started immutable analytical and system-log artifact creation.",
            payload={
                "normal_workbook_filename": workbook_filename,
                "system_log_filename": system_log_filename,
                "audit_filename": audit_filename,
                "coverage_filename": coverage_filename,
            },
        )

        # Initial runs count all final rows as added. Incremental callers may set
        # these values before artifact creation after comparing with a prior run.
        result.audit_report.counts.setdefault("actions_added", len(result.policy_actions))
        result.audit_report.counts.setdefault("actions_modified", 0)
        result.audit_report.counts.setdefault("actions_removed", 0)
        result.audit_report.counts.setdefault("targets_added", len(result.policy_targets))
        result.audit_report.counts.setdefault("targets_modified", 0)
        result.audit_report.counts.setdefault("targets_removed", 0)

        workbook_bytes = build_policy_mapping_workbook(result)
        audit_bytes = audit_markdown(result.audit_report) if audit_markdown else audit_json_bytes(result.audit_report)
        coverage_bytes = coverage_csv_bytes(result.audit_report)

        # Reopen and validate the exact physical workbook that will be delivered.
        with tempfile.TemporaryDirectory(prefix="policy-mapping-export-") as temporary:
            path = Path(temporary) / workbook_filename
            path.write_bytes(workbook_bytes)
            validated_counts = validate_exported_workbook(path)
            if validated_counts["policy_actions_rows"] != len(result.policy_actions):
                raise RuntimeError("Post-export Policy Actions row-count mismatch.")
            if validated_counts["policy_targets_rows"] != len(result.policy_targets):
                raise RuntimeError("Post-export Policy Targets row-count mismatch.")
            logger.log_event(
                pipeline_stage="artifact_export",
                event_type="ANALYTICAL_WORKBOOK_VALIDATED",
                status="PASSED",
                component="Python workbook validator",
                summary="Reopened and validated the unchanged two-sheet analytical workbook.",
                payload={
                    "filename": workbook_filename,
                    "sha256": sha256(workbook_bytes).hexdigest(),
                    "validated_counts": validated_counts,
                    "sheet_contract": ["Policy Actions", "Policy Targets"],
                },
            )
            logger.update_run_summary(
                normal_workbook_filename=workbook_filename,
                normal_workbook_sha256=sha256(workbook_bytes).hexdigest(),
                normal_workbook_validated_counts=validated_counts,
                system_log_filename=system_log_filename,
            )
            logger.log_event(
                pipeline_stage="artifact_export",
                event_type="SYSTEM_LOG_FINAL_VALIDATION_PLANNED",
                component="PipelineAuditLogger",
                summary="The final system-log workbook will be reopened and payload hashes verified.",
                payload={"filename": system_log_filename},
            )
            system_log_bytes = logger.export_excel()
            system_log_path = Path(temporary) / system_log_filename
            system_log_path.write_bytes(system_log_bytes)
            system_log_validation = validate_system_log_workbook(system_log_path)
            # Stabilize the embedded validation counts without adding another
            # event: adding a RUN_SUMMARY_UPDATED event would make the workbook's
            # own event count stale by one. Payload-part counts normally converge
            # on the first pass and are bounded to three passes defensively.
            for _ in range(3):
                logger.update_run_summary(
                    emit_event=False,
                    system_log_validation=system_log_validation,
                    system_log_validation_status="PASSED",
                )
                system_log_bytes = logger.export_excel()
                system_log_path.write_bytes(system_log_bytes)
                final_validation = validate_system_log_workbook(system_log_path)
                if final_validation == system_log_validation:
                    system_log_validation = final_validation
                    break
                system_log_validation = final_validation
            else:
                raise RuntimeError("System-log validation counts did not stabilize.")
            result.system_audit_log = logger.snapshot()

        package_buffer = BytesIO()
        with zipfile.ZipFile(package_buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(workbook_filename, workbook_bytes)
            archive.writestr(audit_filename, audit_bytes)
            archive.writestr(coverage_filename, coverage_bytes)
            archive.writestr(system_log_filename, system_log_bytes)
            archive.writestr(
                "DELIVERY_STATUS.txt",
                (
                    f"Run ID: {result.audit_report.run_id}\n"
                    f"Complete export: {result.audit_report.complete_export}\n"
                    f"Partial reason: {result.audit_report.partial_reason}\n"
                    f"Policy Actions rows: {len(result.policy_actions)}\n"
                    f"Policy Targets rows: {len(result.policy_targets)}\n"
                    f"System log workbook: {system_log_filename}\n"
                    f"System log events: {system_log_validation['events']}\n"
                ),
            )
        package_bytes = package_buffer.getvalue()

        if output_directory is not None:
            destinations = [
                (output_directory / workbook_filename, workbook_bytes),
                (output_directory / audit_filename, audit_bytes),
                (output_directory / coverage_filename, coverage_bytes),
                (output_directory / system_log_filename, system_log_bytes),
                (output_directory / package_filename, package_bytes),
            ]
            existing = [str(path) for path, _ in destinations if path.exists()]
            if existing:
                raise FileExistsError(
                    "Immutable-version rule: refusing to overwrite " + ", ".join(existing)
                )
            for destination, content in destinations:
                destination.write_bytes(content)

        return ExportArtifacts(
            workbook_filename=workbook_filename,
            workbook_bytes=workbook_bytes,
            audit_filename=audit_filename,
            audit_bytes=audit_bytes,
            coverage_filename=coverage_filename,
            coverage_bytes=coverage_bytes,
            system_log_filename=system_log_filename,
            system_log_bytes=system_log_bytes,
            package_filename=package_filename,
            package_bytes=package_bytes,
            validated_counts=validated_counts,
        )
