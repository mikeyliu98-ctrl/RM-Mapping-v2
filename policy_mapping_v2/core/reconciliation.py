"""Document-level D-gates and source-to-workbook hard assertions."""

from __future__ import annotations

from collections import Counter

from policy_mapping_v2.core.schemas import (
    AccessibilityStatus,
    CoverageRow,
    FinalDisposition,
    MatchOutcome,
    ReconciliationAssertion,
    ReviewDecision,
    SourceManifestRecord,
)


_INCLUDED = {
    FinalDisposition.INCLUDED_ORIGINAL,
    FinalDisposition.INCLUDED_REAFFIRMATION,
}
_NON_SUBSTANTIVE = {
    FinalDisposition.DUPLICATE,
    FinalDisposition.SUPERSEDED,
    FinalDisposition.INELIGIBLE,
}


def run_reconciliation(
    *,
    manifest: list[SourceManifestRecord],
    authoritative_count: int,
    action_rows,
    target_rows,
    document_reviews,
    relationships: dict[str, list[str]],
    extraction_validation_decisions=(),
    action_match_decisions=(),
    target_match_decisions=(),
    mapping_validation_decisions=(),
):
    """Execute the deterministic v2.6 source/page/ledger/workbook assertions.

    The audit remains available for partial runs, but ``complete`` is true only
    when every assertion passes and no source is unreadable or unresolved.
    """

    assertions: list[ReconciliationAssertion] = []

    def add(name: str, passed: bool, detail: str) -> None:
        assertions.append(
            ReconciliationAssertion(name=name, passed=passed, detail=detail)
        )

    manifest_ids = [record.source_id for record in manifest]
    review_ids = [review.source_id for review in document_reviews]
    action_rows = list(action_rows)
    target_rows = list(target_rows)
    all_rows = action_rows + target_rows

    add(
        "manifest_record_count == authoritative_in_scope_file_count",
        len(manifest) == authoritative_count,
        f"manifest={len(manifest)}, authoritative={authoritative_count}",
    )
    add(
        "every manifest entry has a unique source_id",
        len(set(manifest_ids)) == len(manifest_ids),
        f"source_ids={manifest_ids}",
    )
    add(
        "one document review record exists for every manifest entry",
        Counter(review_ids) == Counter(manifest_ids),
        f"manifest_ids={manifest_ids}, review_ids={review_ids}",
    )
    add(
        "no manifest entry was deleted or dropped from the active queue",
        len(manifest_ids) == authoritative_count and len(set(manifest_ids)) == authoritative_count,
        "D8 manifest conservation",
    )

    substantive = [
        record
        for record in manifest
        if record.final_disposition not in _NON_SUBSTANTIVE
        and record.accessibility_status == AccessibilityStatus.ACCESSIBLE
    ]
    add(
        "Agent 1 processed exactly 100% of every reviewable document's PDF pages",
        all(
            record.action_coverage_complete
            and record.action_processed_page_ids == record.expected_page_ids
            for record in substantive
        ),
        "independent Agent 1 page-coverage gate",
    )
    add(
        "Agent 2 processed exactly 100% of every reviewable document's PDF pages",
        all(
            record.target_coverage_complete
            and record.target_processed_page_ids == record.expected_page_ids
            for record in substantive
        ),
        "independent Agent 2 page-coverage gate",
    )
    add(
        "every substantively reviewable document completed candidate search",
        all(record.candidate_search_complete for record in substantive),
        "Agents 1 and 2 extraction barrier",
    )
    add(
        "every substantively reviewable document completed candidate adjudication",
        all(record.candidate_adjudication_complete for record in substantive),
        "D5",
    )
    add(
        "every substantively reviewable document completed the mandatory omission audit",
        all(record.omission_audit_complete for record in substantive),
        "Agent 5 omission challenge",
    )
    add(
        "candidate counts reconcile to accepted plus rejected counts",
        all(
            record.actions_found == record.actions_accepted + record.actions_rejected
            and record.targets_found == record.targets_accepted + record.targets_rejected
            for record in substantive
        ),
        "candidate count identities",
    )
    add(
        "every recorded rejected candidate has a candidate-specific rejection code",
        all(
            rejection.rejection_code is not None
            for review in document_reviews
            for rejection in review.rejection_records
        ),
        "D5 candidate-specific rejection reasons",
    )
    add(
        "every zero-row document completed zero-row challenge",
        all(
            record.zero_row_challenge_complete
            for record in substantive
            if record.actions_accepted + record.targets_accepted == 0
        ),
        "D6",
    )
    review_by_source = {review.source_id: review for review in document_reviews}
    add(
        "every reviewed zero-row document has a recorded second-audit reason",
        all(
            bool(review_by_source[record.source_id].zero_row_challenge_summary.strip())
            for record in substantive
            if record.actions_accepted + record.targets_accepted == 0
        ),
        "zero-row challenge summaries",
    )
    add(
        "every manifest entry has exactly one final disposition",
        all(record.final_disposition is not None for record in manifest),
        "D7",
    )
    pending = [record.source_id for record in manifest if record.final_disposition is None]
    add("pending_document_count == 0", not pending, f"pending={pending}")

    extraction_decisions = list(extraction_validation_decisions)
    add(
        "every rejected extraction validation has a specific error code",
        all(
            decision.error_codes
            for decision in extraction_decisions
            if decision.decision == ReviewDecision.REJECT
        ),
        "Agent 5 extraction audit",
    )
    matches = list(action_match_decisions) + list(target_match_decisions)
    mapping_validations = list(mapping_validation_decisions)
    add(
        "every Roadmap match decision has exactly one Agent 5 validation decision",
        all(record.candidate_adjudication_complete for record in substantive)
        and Counter(item.candidate_id for item in matches)
        == Counter(item.candidate_id for item in mapping_validations),
        (
            "Agents 3/4 to Agent 5 reconciliation; "
            f"candidate_adjudication_complete={all(record.candidate_adjudication_complete for record in substantive)}, "
            f"matches={len(matches)}, validations={len(mapping_validations)}"
        ),
    )
    add(
        "every rejected or excluded Roadmap validation has a specific error code",
        all(
            decision.error_codes
            for decision in mapping_validations
            if decision.decision == ReviewDecision.REJECT
            or decision.validated_outcome == MatchOutcome.EXCLUDE
        ),
        "G9-G17 mapping audit",
    )

    rows_by_title = Counter(row.policy_document for row in all_rows)
    included_records = [record for record in manifest if record.final_disposition in _INCLUDED]
    included_titles = {record.complete_official_title for record in included_records}
    workbook_titles = set(rows_by_title)
    add(
        "every Included source appears in at least one workbook policy_document cell",
        all(rows_by_title[record.complete_official_title] > 0 for record in included_records),
        f"included={[record.complete_official_title for record in included_records]}",
    )
    add(
        "included manifest titles reconcile exactly with workbook titles",
        included_titles == workbook_titles,
        f"manifest={sorted(included_titles)}, workbook={sorted(workbook_titles)}",
    )
    add(
        "every non-Included source contributes zero workbook rows",
        all(
            rows_by_title[record.complete_official_title] == 0
            for record in manifest
            if record.final_disposition not in _INCLUDED
            and record.complete_official_title
        ),
        "source-to-workbook disposition check",
    )
    disposition_sum = sum(
        1 for record in manifest if record.final_disposition is not None
    )
    add(
        "final-disposition category counts sum exactly to N_corpus",
        disposition_sum == authoritative_count,
        f"dispositions={disposition_sum}, corpus={authoritative_count}",
    )
    unresolved = [
        record.source_id
        for record in manifest
        if record.final_disposition == FinalDisposition.UNREADABLE
    ]
    add(
        "unreadable_or_unresolved == 0 for a complete export",
        not unresolved,
        f"unresolved={unresolved}",
    )

    complete = all(assertion.passed for assertion in assertions)
    coverage: list[CoverageRow] = []
    for record in manifest:
        review = review_by_source.get(record.source_id)
        relationship = "; ".join(
            sorted(set(relationships.get(record.complete_official_title, [])))
        )
        coverage.append(
            CoverageRow(
                source_id=record.source_id,
                policy_document=(
                    record.complete_official_title
                    or record.exact_uploaded_filename
                ),
                review_status=(
                    record.final_disposition.value
                    if record.final_disposition
                    else record.current_review_state.value
                ),
                expected_pages=len(record.expected_page_ids),
                action_pages_processed=len(record.action_processed_page_ids),
                target_pages_processed=len(record.target_processed_page_ids),
                omission_audit_complete=record.omission_audit_complete,
                actions_accepted=record.actions_accepted,
                targets_accepted=record.targets_accepted,
                cross_document_relationship=relationship,
                reason_when_zero=(
                    review.zero_row_challenge_summary
                    if review
                    and record.actions_accepted + record.targets_accepted == 0
                    else ""
                ),
            )
        )
    return assertions, coverage, complete
