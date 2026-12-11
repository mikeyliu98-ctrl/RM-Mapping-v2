from pathlib import Path
from io import BytesIO
import json
import zipfile

from artifacts import create_export_artifacts
from audit_logging import SYSTEM_LOG_SHEETS, validate_system_log_workbook
from export_validator import validate_exported_workbook
from openpyxl import load_workbook
from schemas import (
    Alignment,
    DocumentReviewRecord,
    DocumentState,
    Domain,
    FinalDisposition,
    InstrumentType,
    PipelineAuditReport,
    PolicyActionRow,
    PolicyMappingResult,
    SourceManifestRecord,
)


def result_fixture():
    record = SourceManifestRecord(
        source_id="D001",
        exact_uploaded_filename="plan.pdf",
        country="Brazil",
        file_sha256="b" * 64,
        current_review_state=DocumentState.FINAL_DISPOSITION,
        final_disposition=FinalDisposition.INCLUDED_ORIGINAL,
        complete_official_title="Plan A",
        total_pdf_pages=1,
        expected_page_ids=["D001-P001"],
        action_processed_page_ids=["D001-P001"],
        target_processed_page_ids=["D001-P001"],
        action_coverage_complete=True,
        target_coverage_complete=True,
        candidate_search_complete=True,
        candidate_adjudication_complete=True,
        omission_audit_complete=True,
        actions_accepted=1,
    )
    review = DocumentReviewRecord(
        source_id="D001",
        exact_filename="plan.pdf",
        current_review_state=DocumentState.FINAL_DISPOSITION,
        complete_official_title="Plan A",
        total_pdf_pages=1,
        expected_page_ids=["D001-P001"],
        action_processed_page_ids=["D001-P001"],
        target_processed_page_ids=["D001-P001"],
        final_document_disposition=FinalDisposition.INCLUDED_ORIGINAL,
    )
    audit = PipelineAuditReport(
        run_id="test-run",
        country="Brazil",
        rules_version="2.6",
        methodology_version="2.1",
        model_configuration={"agent_1_model": "test"},
        terminology_service_mode="test",
        started_at_utc="2026-07-01T00:00:00+00:00",
        completed_at_utc="2026-07-01T00:01:00+00:00",
        authoritative_in_scope_file_count=1,
        n_corpus=1,
        manifest_locked=True,
        complete_export=True,
        manifest=[record],
        document_reviews=[review],
    )
    action = PolicyActionRow(
        country="Brazil",
        domain=Domain.DATA,
        links_to_which_Roadmap_Action="Improve emissions measurement",
        links_to_which_Roadmap_Action_number="0A",
        policy_action="Plan A 2026 establishes farm-level emissions measurement",
        year="2026",
        policy_document="Plan A",
        page_or_section="PDF p. 1",
        publisher="Government",
        instrument_type=InstrumentType.DATA_SYSTEM,
        evidence_quote="Government establishes farm-level emissions measurement.",
        alignment_with_roadmap=Alignment.HIGH,
        explanation="Full criteria are explicit.",
    )
    return PolicyMappingResult(policy_actions=[action], policy_targets=[], audit_report=audit)


def test_physical_workbook_has_exact_two_sheets_and_headers(tmp_path: Path):
    artifacts = create_export_artifacts(result_fixture(), output_directory=tmp_path, version=1)
    workbook = tmp_path / artifacts.workbook_filename
    counts = validate_exported_workbook(workbook)
    assert counts == {"policy_actions_rows": 1, "policy_targets_rows": 0}
    assert artifacts.package_filename.endswith("_delivery.zip")
    system_log = tmp_path / artifacts.system_log_filename
    assert system_log.name == "policy_mapping_system_log_test-run.xlsx"
    assert validate_system_log_workbook(system_log)["events"] >= 3
    audit_workbook = load_workbook(system_log, read_only=True, data_only=False)
    try:
        assert audit_workbook.sheetnames == SYSTEM_LOG_SHEETS
        summary = {
            row[0]: row[1]
            for row in audit_workbook["Run_Summary"].iter_rows(
                min_row=2,
                values_only=True,
            )
        }
        embedded_validation = json.loads(summary["system_log_validation"])
        assert embedded_validation == validate_system_log_workbook(system_log)
    finally:
        audit_workbook.close()
    with zipfile.ZipFile(BytesIO(artifacts.package_bytes)) as archive:
        assert artifacts.system_log_filename in archive.namelist()
        assert artifacts.workbook_filename in archive.namelist()


def test_immutable_version_prevents_overwrite(tmp_path: Path):
    create_export_artifacts(result_fixture(), output_directory=tmp_path, version=1)
    try:
        create_export_artifacts(result_fixture(), output_directory=tmp_path, version=1)
    except FileExistsError:
        pass
    else:
        raise AssertionError("Versioned export overwrote an existing file")
