"""Keep completed validations when their candidate and source inputs are intact."""

from dataclasses import replace

from policy_mapping_v2.core.schemas import ErrorCode, MatchOutcome, ReviewDecision

from policy_mapping_v2.workflow.storage import file_digest
from policy_mapping_v2.extraction.table_context import header_links


def _same_unit(before, after):
    if before is None or replace(before, image_path=None) != replace(after, image_path=None):
        return False
    if before.image_path == after.image_path:
        return True
    return (before.image_path and after.image_path and before.image_path.is_file() and after.image_path.is_file()
            and file_digest(before.image_path) == file_digest(after.image_path))


def unchanged_validations(prior, runtime, payload, source_context, *, include_rejections=False):
    previous = prior.extraction.runtime
    if (previous.record.source_id != runtime.record.source_id
            or previous.record.authoritative_pdf_sha256 != runtime.record.authoritative_pdf_sha256):
        return {}
    candidates = {item.candidate_id: item.model_dump(mode="json")
                  for item in [*prior.extraction.actions, *prior.extraction.targets]}
    matches = {item.candidate_id: item.model_dump(mode="json")
               for item in [*prior.action_matches, *prior.target_matches]}
    decisions = {item.candidate_id: item for item in prior.mapping_validations
                 if ErrorCode.HUMAN_REVIEW_REQUIRED not in item.error_codes and
                 (include_rejections or (item.decision != ReviewDecision.REJECT
                                         and item.validated_outcome != MatchOutcome.EXCLUDE))}
    changed_pages = {identity for identity, unit in runtime.unit_lookup.items()
                     if not _same_unit(previous.unit_lookup.get(identity), unit)}
    cover = next((unit.unit_id for unit in runtime.snapshot.units if unit.page_number == 1), None)
    retained = {}
    for item in payload:
        identity = item["candidate_id"]
        approval, original = decisions.get(identity), candidates.get(identity)
        if (approval is None or original is None or item.get("terminology_support")
                or any(item.get(field) != value for field, value in original.items())
                or item["initial_match_decision"] != matches.get(identity)
                or (item.get('source_table_commitment') or item.get('source_clause_context')) != source_context.get(identity)):
            continue
        pages = set(item["source_unit_ids"]) | set(item["document_context_page_ids"])
        pages.update(link["context_page_id"] for page in item["source_unit_ids"]
                     for link in header_links(runtime.unit_lookup[page].metadata))
        if cover in changed_pages or pages.intersection(changed_pages):
            continue
        final_links = {approval.roadmap_action_number, approval.second_roadmap_action_number} - {None}
        if final_links <= set(item["roadmap_shortlist_control"]["criteria_evaluated_numbers"]):
            retained[identity] = approval.model_copy(deep=True)
    return retained
