"""Text-completeness acceptance; visual fidelity diagnostics remain available.

This changes delivery decisions, never extracted pages or historical AI verdicts.
Passing means no blocking text issue was detected, not proof of zero omissions.
"""

from .uncertainty import page_uncertainty, substantive_uncertainty_notes

TEXT_COMPLETENESS = "text_completeness_v1"
LEGACY_FIDELITY = "strict_fidelity"
POLICIES = {TEXT_COMPLETENESS, LEGACY_FIDELITY}
TEXT_ACCEPTANCE_VERSION = "text-completeness-checks-v3"
PROTECTED_PICTURE_NOTE = "Verification picture scope: Source chart/table/title geometry overrides the proposed picture exclusion."
PROTECTED_PICTURE_NOTES = {PROTECTED_PICTURE_NOTE,
    "Visual content policy: Source chart/table/title geometry overrides the proposed picture exclusion."}

VISUAL_WARNINGS = frozenset({
    "ocr_text_disagreement", "visual_ocr_inconclusive", "visual_ocr_location_conflict",
    "unresolved_compact_visual_region", "visual_text_occurrence_disagreement",
    "visual_text_location_disagreement", "visual_content_requires_review",
    "picture_usefulness_unresolved", "machine_picture_scope_conflict",
    "picture_scope_consensus_unresolved", "caption_scope_requires_review",
    "uncertain_source_table_grid",
})
ORDER_WARNINGS = frozenset({
    "column_order_disagreement", "reading_order_alignment_incomplete",
    "reading_order_structure_unresolved",
})


def policy_for(run):
    # Historical workflows retain their recorded acceptance behavior.
    policy = run.get("workflow", {}).get("configuration", {}).get("acceptance_policy", LEGACY_FIDELITY)
    if policy not in POLICIES:
        raise ValueError("Unsupported content acceptance policy")
    return policy


def picture_scope_note(note, *, protected_text_retained=False):
    """Narrowly identify picture eligibility notes, never document-text losses."""
    text = note.lower()
    if protected_text_retained and note in PROTECTED_PICTURE_NOTES:
        return True
    if any(term in text for term in (
        "body text", "native text", "scanned", "paragraph", "footnote", "table",
        "missing text", "omitted text", "unreadable text", "missing number",
    )):
        return False
    return any(term in text for term in (
        "picture scope", "picture-scope", "raw picture", "raw source assessments",
        "picture assessment", "picture usefulness",
    ))


def text_acceptance(page, audit=None, remaining_uncertainties=None, *, source_verified=False):
    audit = audit or {}
    blockers, warnings = [], []
    native = audit.get("native_text_agreement") or {}
    # Delivery with a picture warning never grants permission to erase protected
    # source content. Require a source-aware verdict, positive native coverage,
    # and clean chart-data checks before treating the geometry warning as advisory.
    protected_text_retained = bool(source_verified and native.get("expected_word_occurrences", 0) > 0 and
        native.get("missing_word_occurrences") == 0 and not audit.get("chart_contract_issues") and
        not any(flag.startswith("chart_") for flag in audit.get("flags", [])))
    notes = [row["note"] for row in page_uncertainty(page)["substantive_uncertainty_notes"]]
    notes += substantive_uncertainty_notes(remaining_uncertainties)
    text_notes = [note for note in notes if not picture_scope_note(note, protected_text_retained=protected_text_retained)]
    warnings.extend(note for note in notes if picture_scope_note(note, protected_text_retained=protected_text_retained))
    if page.get("status") in {"failed", "unreadable"}:
        blockers.append("Document page is failed or unreadable")
    elif page.get("status") != "complete" and not (notes and not text_notes):
        blockers.append("Document text extraction remains partial")
    blockers.extend("Unresolved document text: " + note for note in text_notes)
    for block in page.get("blocks", []):
        values = [block.get("text", ""), *block.get("list_items", [])]
        values += [cell["text"] for cell in (block.get("table") or {}).get("cells", [])]
        if block.get("block_type") == "unreadable" or any("[unreadable]" in value.lower() for value in values):
            blockers.append("Document content remains unreadable")
    if native.get("missing_word_occurrences", 0):
        blockers.append("Native document text has missing word occurrences")
    flags = audit.get("flags", [])
    # A source-aware verifier can settle an incidental-picture classification.
    # Only conflicts from the earlier raw passes are eligible, and only when
    # every occurrence of that flag has an independently source-bound decision.
    adjudicated = set(audit.get("source_picture_adjudication", {}).get("incidental_region_ids", []))
    raw_issues = audit.get("raw_picture_scope_consensus_issues", [])
    selected_flags = audit.get("selected_picture_scope_flags", [])
    resolved_raw_flags = set()
    if protected_text_retained:
        for flag in {"picture_sentence_transcription_missing"}:
            matching = [i for i in raw_issues if i.get("flag") == flag]
            if matching and flag not in selected_flags and all(i.get("picture_region_id") in adjudicated for i in matching):
                resolved_raw_flags.add(flag)
    for flag in flags:
        if (flag in VISUAL_WARNINGS or (source_verified and flag in ORDER_WARNINGS) or
                flag in resolved_raw_flags or
                (protected_text_retained and flag == "picture_scope_protected_source")):
            warnings.append(flag)
        elif flag in {"model_or_pipeline_unresolved", "substantive_extraction_uncertainty"}:
            if notes and not text_notes and page.get("status") not in {"failed", "unreadable"}:
                warnings.append(flag)
            else:
                blockers.append(flag)
        else:
            # Unknown checks, known missing text, chart data loss and source
            # identity problems never become warnings by default.
            blockers.append(flag)
    return {"policy": TEXT_COMPLETENESS, "version": TEXT_ACCEPTANCE_VERSION, "ready": not blockers,
            "blockers": list(dict.fromkeys(blockers)), "warnings": list(dict.fromkeys(warnings)),
            "basis": "No blocking text issue detected; picture OCR and cosmetic checks are advisory",
            "zero_omissions_certified": False, "source_verified": source_verified,
            "protected_picture_text_retained": protected_text_retained}


def comparison_issues(row, pages):
    """Queue text changes and ambiguous reading order, not paragraph styling."""
    flags = [flag for flag in row.get("flags", []) if flag not in VISUAL_WARNINGS]
    details = row.get("details", {})
    differences = list(row.get("differences", []))
    if not row.get("agrees", False) and not differences:
        differences.append("unexplained_disagreement")
    if details.get("ordered_text_equal"):
        differences = [d for d in differences if d not in {"content_structure", "list_structure_or_items"}]
    differences = [d for d in differences if d != "printed_page_label"]
    assessments = [text_acceptance(page) for page in pages if page is not None]
    if len(assessments) == len(pages) and all(a["ready"] for a in assessments):
        flags = [f for f in flags if f not in {"model_or_pipeline_unresolved", "substantive_extraction_uncertainty"}]
        differences = [d for d in differences if d not in {
            "uncertainty_notes", "extraction_uncertainty", "unresolved_extraction", "page_status"}]
    return flags, differences
