"""Audit-report serialization and coverage CSV generation."""

from __future__ import annotations

import csv
from io import StringIO
import json

from policy_mapping_v2.core.schemas import PipelineAuditReport


def audit_json_bytes(report: PipelineAuditReport) -> bytes:
    return json.dumps(
        report.model_dump(mode="json"),
        ensure_ascii=False,
        indent=2,
    ).encode("utf-8")


def coverage_csv_bytes(report: PipelineAuditReport) -> bytes:
    buffer = StringIO()
    writer = csv.DictWriter(
        buffer,
        fieldnames=[
            "source_id",
            "policy_document",
            "review_status",
            "expected_pages",
            "action_pages_processed",
            "target_pages_processed",
            "omission_audit_complete",
            "actions_accepted",
            "targets_accepted",
            "cross_document_relationship",
            "reason_when_zero",
        ],
    )
    writer.writeheader()
    for row in report.coverage:
        writer.writerow(row.model_dump(mode="json"))
    return buffer.getvalue().encode("utf-8-sig")
