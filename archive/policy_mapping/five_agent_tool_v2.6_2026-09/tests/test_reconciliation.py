from reconciliation import run_reconciliation
from schemas import (
    Alignment,
    DocumentReviewRecord,
    DocumentState,
    Domain,
    FinalDisposition,
    InstrumentType,
    PolicyActionRow,
    SourceManifestRecord,
)


def test_complete_reconciliation_requires_manifest_workbook_identity():
    record = SourceManifestRecord(
        source_id="D001",
        exact_uploaded_filename="plan.pdf",
        country="Brazil",
        file_sha256="a" * 64,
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
        actions_found=1,
        actions_accepted=1,
    )
    review = DocumentReviewRecord(
        source_id="D001",
        exact_filename="plan.pdf",
        current_review_state=DocumentState.FINAL_DISPOSITION,
        complete_official_title="Plan A",
        final_document_disposition=FinalDisposition.INCLUDED_ORIGINAL,
        total_pdf_pages=1,
        expected_page_ids=["D001-P001"],
        action_processed_page_ids=["D001-P001"],
        target_processed_page_ids=["D001-P001"],
    )
    row = PolicyActionRow(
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
    assertions, coverage, complete = run_reconciliation(
        manifest=[record],
        authoritative_count=1,
        action_rows=[row],
        target_rows=[],
        document_reviews=[review],
        relationships={},
    )
    assert complete
    assert all(item.passed for item in assertions)
    assert coverage[0].policy_document == "Plan A"
