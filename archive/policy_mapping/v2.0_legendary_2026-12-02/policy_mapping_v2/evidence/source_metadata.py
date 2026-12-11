"""Use the source record for document identity and keep instruments candidate-specific."""

import re

from policy_mapping_v2.core.deterministic_validator import normalize_text
from policy_mapping_v2.core.schemas import DocumentState


def cover_title(runtime, candidates):
    """Use an exact cover line corroborated by a candidate's proposed title."""
    units = runtime.snapshot.units
    if not units or units[0].page_number != 1:
        return None
    lines = [line.strip() for line in units[0].text.splitlines() if line.strip()][:12]
    proposed = {normalize_text(candidate.policy_document) for candidate in candidates}
    for index, line in enumerate(lines):
        if len(line.split()) < 3:
            continue
        next_line = lines[index + 1] if index + 1 < len(lines) else ""
        period = re.fullmatch(r"\(\d{4}\s*[-–—]\s*\d{4}\)", next_line)
        full_title = f"{line} {next_line}" if period else line
        if normalize_text(full_title) in proposed or normalize_text(line) in proposed:
            return full_title
    return None


def normalize_candidate_titles(pipeline, runtime, actions, targets):
    title = runtime.record.complete_official_title
    changed = []
    for candidate in [*actions, *targets]:
        if candidate.policy_document == title:
            continue
        changed.append({"candidate_id": candidate.candidate_id, "previous_title": candidate.policy_document})
        candidate.policy_document = title
    if changed:
        pipeline._audit().log_event(
            pipeline_stage="source_metadata", event_type="SOURCE_TITLE_CANONICALIZED", status="NORMALIZED",
            source_id=runtime.record.source_id, candidate_ids=[item["candidate_id"] for item in changed],
            summary="Used the frozen source record title for all candidates in this document.",
            payload={"official_title": title, "changes": changed})


def update_source_metadata(pipeline, runtime, actions, targets, resolve):
    # Evidence resolves document identity once. Later discovery can add
    # candidates but does not vote on that identity again.
    if runtime.record.current_review_state == DocumentState.QUEUED:
        resolve(runtime, actions, targets)
        verified = cover_title(runtime, [*actions, *targets])
        if verified:
            runtime.record.complete_official_title = verified
            runtime.review.complete_official_title = verified
            pipeline._audit().log_event(
                pipeline_stage="source_metadata", event_type="SOURCE_COVER_TITLE_BOUND", status="PASSED",
                source_id=runtime.record.source_id, page_ids=[runtime.snapshot.units[0].unit_id],
                summary="Locked the document title to the cover text.",
                payload={"official_title": verified})
    normalize_candidate_titles(pipeline, runtime, actions, targets)


def normalize_export_titles(logger, mapping):
    """Reconcile display titles inside one already adjudicated source mapping."""
    record = mapping.extraction.runtime.record
    title = record.complete_official_title
    changed = []
    for row in [*mapping.action_rows, *mapping.target_rows]:
        if row.policy_document != title:
            changed.append({"previous_title": row.policy_document, "page_or_section": row.page_or_section})
            row.policy_document = title
    if changed:
        logger.log_event(pipeline_stage="export", event_type="EXPORT_SOURCE_TITLES_RECONCILED",
                         status="NORMALIZED", source_id=record.source_id,
                         summary="Reconciled workbook titles to the saved document identity.",
                         payload={"official_title": title, "changes": changed})
