"""Compact source inventories and additions-only omission routing."""

from copy import deepcopy
from collections import defaultdict
import re

from policy_mapping_v2.workflow.storage import digest


DISCOVERY_INSTRUCTIONS = (
    'Stage 7 searches for missing source measures. Every indexed candidate has already been considered, '
    'including candidates whose Roadmap linkage was excluded. Compare each proposed addition with the closest '
    'existing action or target before returning it. A paraphrase, different instrument classification, '
    'alternative Roadmap linkage, different alignment, or OCR spacing correction is not a missing action. '
    'For every proposed addition, use extraction_explanation to identify the closest existing candidate ID '
    'or say there is no related candidate, then describe the distinct actor, duty or power, object, condition, '
    'or target quantity and deadline that its evidence leaves uncovered. Preserve distinct obligations within '
    'a shared paragraph. Check the entire assigned source passage even when another measure on that page is '
    'already recorded. Do not revalidate existing Roadmap decisions. Record concerns about existing candidates '
    'in audit_explanation. Return no addition when the inventory already covers the measure.'
)

REPAIR_INSTRUCTIONS = (
    ' The source_repair_tickets are the limited exception for candidates Stage 6 returned for source repair. '
    'For those candidates, identify only a genuinely missing clause, independently exercisable duty, '
    'or exact evidence that repairs the cited description. A partial quote establishes only the duties '
    'it actually contains. Where several source clauses describe the same appointment mechanism, keep '
    'the constituencies and their conditions together or recover a missing constituency with its own quote. '
    'Keep independent rights and appointment safeguards separate. Do not recreate the same scope as a '
    'verified Python repair listed for the assigned pages. Existing closed Roadmap exclusions remain closed.'
)


class DiscoveryInventory:
    def __init__(self, rows, *, legislative_checklist=False, source_repair_plan=None,
                 plan_checklist=False, include_coordinated=False):
        self.legislative_checklist = legislative_checklist
        self.plan_checklist = plan_checklist and not legislative_checklist
        self.include_coordinated = include_coordinated
        self.rows = [{key: deepcopy(value) for key, value in row.items() if key not in {'match', 'validation'}}
                     for row in rows]
        self.source_repair_plan = source_repair_plan
        self.by_page = defaultdict(list)
        for index, row in enumerate(self.rows):
            for page_id in row['page_ids']:
                self.by_page[page_id].append(index)
        self.header = {'view': 'omission_source_inventory_v1', 'candidate_count': len(self.rows),
            'full_factual_ledger_sha256': digest(self.rows),
            'columns': ['candidate_id', 'candidate_type', 'page_ids', 'wording', 'target_details'],
            'rows': [[row['candidate_id'], row['candidate_type'], row['page_ids'], row['wording'],
                      {key: value for key, value in row.get('source_details', {}).items() if key in {
                          'target', 'target_numeric_value', 'units', 'by_when', 'baseline_value', 'baseline_year', 'target_context'}}]
                     for row in self.rows],
            'instructions': DISCOVERY_INSTRUCTIONS}

    def for_chunk(self, chunk):
        selected = {index for page_id in chunk.primary_unit_ids + chunk.context_unit_ids
                    for index in self.by_page.get(page_id, ())}
        rows = [self.rows[index] for index in sorted(selected)]
        header = self.header
        plan = self.source_repair_plan
        if plan and plan.tickets:
            assigned = set(chunk.primary_unit_ids)
            tickets = [{'candidate_id': row['candidate_id'], 'page_ids': row['page_ids'],
                        'source_issue_codes': sorted(c.value for c in plan.tickets[row['candidate_id']]),
                        **({'review_reason': plan.issues[row['candidate_id']]}
                           if row['candidate_id'] in plan.issues else {})}
                       for row in rows if row['candidate_id'] in plan.tickets and assigned.intersection(row['page_ids'])]
            local = [{'page_ids': repair.draft.source_unit_ids, 'wording': repair.draft.policy_action}
                     for repair in plan.repairs if assigned.issuperset(repair.draft.source_unit_ids)]
            if tickets:
                header = {**header, 'instructions': DISCOVERY_INSTRUCTIONS + REPAIR_INSTRUCTIONS,
                          'source_repair_tickets': tickets, 'verified_python_repairs': local}
        if self.plan_checklist:
            from policy_mapping_v2.evidence.plan_coverage import plan_checklist
            if checklist := plan_checklist(chunk, ledger=rows, include_coordinated=self.include_coordinated):
                header = {**header, 'plan_commitment_checklist': checklist}
        if self.legislative_checklist:
            from policy_mapping_v2.evidence.legislative_discovery import discovery_checklist
            covered = [row for row in rows if not plan or row['candidate_id'] not in plan.tickets]
            if checklist := discovery_checklist(chunk, ledger=covered):
                header = {**header, 'legislative_discovery_checklist': checklist}
        return [header, *rows]


def _words(text):
    return tuple(re.findall(r'\w+', text.casefold()))


def duplicate_candidate(draft, candidates):
    """Skip exact same-source measures, including a proposed domain change."""
    action = hasattr(draft, 'policy_action')
    for candidate in candidates:
        if action != hasattr(candidate, 'policy_action'):
            continue
        if set(draft.source_unit_ids) != set(candidate.source_unit_ids):
            continue
        if action:
            if (_words(draft.policy_action) == _words(candidate.policy_action)
                    and _words(draft.evidence_quote) == _words(candidate.evidence_quote)):
                return candidate
        else:
            fields = ('target_description', 'target', 'target_numeric_value', 'units', 'by_when',
                      'baseline_value', 'baseline_year', 'target_context')
            if (_words(draft.evidence_quote) == _words(candidate.evidence_quote) and
                all((_words(getattr(draft, key)) if isinstance(getattr(draft, key), str) else getattr(draft, key))
                   == (_words(getattr(candidate, key)) if isinstance(getattr(candidate, key), str) else getattr(candidate, key))
                   for key in fields)):
                return candidate
    return None


def filter_additions(extraction, outputs, logger, *, near_duplicates=False, extend_seats=False, source_repairs=()):
    """Skip drafts that restate a recorded measure before any further API work.

    ``near_duplicates`` (recall-balance profile) also skips an action draft whose
    quote restates an existing candidate's clause, accepted or validly excluded.
    ``extend_seats`` (recall balance v4) joins a late stakeholder seat to the
    adjacent seat row of the same body, so the body's seat list stays one measure.
    """
    from policy_mapping_v2.matching.recall_balance import near_duplicate

    existing = [*extraction.actions, *extraction.targets]
    filtered = []
    skipped = []
    extended = []
    wording_repairs = {id(repair.draft): set(repair.parents) for repair in source_repairs
                       if repair.operation == 'restore governing verb'}
    bodies = ()
    if extend_seats:
        from policy_mapping_v2.evidence.legislative_context import _source_pages
        from policy_mapping_v2.evidence.legislative_repairs import extend_seat_draft
        try:
            _, bodies = _source_pages(extraction.runtime)
        except Exception:
            bodies = ()
    for chunk, output in outputs:
        values = {}
        for name in ('missed_actions', 'missed_targets'):
            values[name] = []
            for draft in getattr(output, name):
                previous = duplicate_candidate(draft, existing)
                if previous is None and near_duplicates:
                    parents = wording_repairs.get(id(draft))
                    comparison = ([item for item in existing if getattr(item, 'candidate_id', None) not in parents]
                                  if parents else existing)
                    previous = near_duplicate(draft, comparison)
                if previous is None:
                    joined = extend_seat_draft(draft, extraction.actions, bodies,
                                               extraction.runtime.unit_lookup) if bodies else None
                    if joined:
                        extended.append({'draft': draft.model_dump(mode='json'),
                                         'joined_with': joined[1].candidate_id,
                                         'extended_quote': joined[0].evidence_quote})
                        draft = joined[0]
                    values[name].append(draft)
                    existing.append(draft)
                    continue
                skipped.append({'existing_candidate_id': getattr(previous, 'candidate_id', None),
                    'source_unit_ids': draft.source_unit_ids,
                    'measure': getattr(draft, 'policy_action', getattr(draft, 'target_description', ''))})
        filtered.append((chunk, output.model_copy(update=values)))
    if extended:
        logger.log_event(pipeline_stage='closure', event_type='OMISSION_SEATS_JOINED', status='RECORDED',
            source_id=extraction.runtime.record.source_id,
            summary='Joined late stakeholder seats to the adjacent seat row of the same body.',
            payload={'count': len(extended), 'joined': extended})
    if skipped:
        logger.log_event(pipeline_stage='closure', event_type='OMISSION_DUPLICATES_AVOIDED', status='RECORDED',
            source_id=extraction.runtime.record.source_id,
            summary='Skipped previously recorded measures before source review or Roadmap matching.',
            payload={'count': len(skipped), 'duplicates': skipped})
    return filtered


def deduplicate_additions(actions, targets, known_ids):
    from policy_mapping_v2.core.schemas import (
        CandidateType,
        ErrorCode,
        ExtractionValidationDecision,
        ReviewDecision,
    )
    kept_actions, kept_targets, decisions = [], [], []
    for candidates, kept, kind in ((actions, kept_actions, CandidateType.ACTION), (targets, kept_targets, CandidateType.TARGET)):
        existing = [item for item in candidates if item.candidate_id in known_ids]
        for item in candidates:
            previous = duplicate_candidate(item, existing) if item.candidate_id not in known_ids else None
            if previous is None:
                kept.append(item)
                if item.candidate_id not in known_ids:
                    existing.append(item)
                continue
            decisions.append(ExtractionValidationDecision(candidate_id=item.candidate_id, candidate_type=kind,
                decision=ReviewDecision.REJECT, error_codes=[ErrorCode.DUPLICATE_SAME_SOURCE],
                duplicate_of_candidate_id=previous.candidate_id,
                explanation='An existing candidate already records the same source measure.'))
    return kept_actions, kept_targets, decisions


def candidate_ids_by_row(mapping, name):
    """Finalization emits one row per accepted candidate in extraction order."""
    from policy_mapping_v2.core.schemas import MatchOutcome, ReviewDecision

    actions = name == 'action_rows'
    candidates = mapping.extraction.actions if actions else mapping.extraction.targets
    rows = getattr(mapping, name)
    decisions = {v.candidate_id: v for v in mapping.mapping_validations}
    fields = ('policy_action',) if actions else (
        'target_description', 'target', 'target_numeric_value', 'units', 'by_when',
        'baseline_value', 'baseline_year', 'target_context')
    accepted = [(c, decisions[c.candidate_id]) for c in candidates if c.candidate_id in decisions
                and decisions[c.candidate_id].decision != ReviewDecision.REJECT
                and decisions[c.candidate_id].validated_outcome != MatchOutcome.EXCLUDE]

    def key(item):
        return tuple(getattr(item, field) for field in fields)

    expected = [(key(c), d.roadmap_action_number, d.validated_outcome.value,
                 getattr(d, 'second_roadmap_action_number', None)) for c, d in accepted]
    actual = [(key(row), row.links_to_which_Roadmap_Action_number, row.alignment_with_roadmap.value,
               getattr(row, 'second_Roadmap_Action_linkage', None)) for row in rows]
    if expected != actual:
        raise ValueError(f'Published {name} do not reconcile with the accepted candidate order')
    return [c.candidate_id for c, _ in accepted]


def merge_mapping_decisions(prior, additions, extraction, changed_ids):
    from policy_mapping_v2.core.orchestrator import DocumentMappingResult
    result = DocumentMappingResult(extraction=extraction)
    for name in ('action_matches', 'target_matches', 'mapping_validations'):
        rows = [deepcopy(item) for item in getattr(prior, name) if item.candidate_id not in changed_ids]
        rows.extend(item for item in getattr(additions, name) if item.candidate_id in changed_ids)
        by_id = {item.candidate_id: item for item in rows}
        candidates = (extraction.actions if name == 'action_matches' else extraction.targets if name == 'target_matches'
                      else [*extraction.actions, *extraction.targets])
        setattr(result, name, [by_id[item.candidate_id] for item in candidates if item.candidate_id in by_id])

    for name, candidates in (('action_rows', extraction.actions), ('target_rows', extraction.targets)):
        retained = {cid: row for cid, row in zip(candidate_ids_by_row(prior, name), getattr(prior, name), strict=True)
                    if cid not in changed_ids}
        retained.update({cid: row for cid, row in zip(candidate_ids_by_row(additions, name), getattr(additions, name), strict=True)
                         if cid in changed_ids})
        setattr(result, name, [deepcopy(retained[c.candidate_id]) for c in candidates if c.candidate_id in retained])
    return result


def migrate_omission_checkpoint(stage6_mapping, checkpoint):
    """Keep adjudicated discoveries from an older run while restoring its Stage 6 decisions."""
    from policy_mapping_v2.workflow.bridge import dump_mapping, load_mapping
    original = load_mapping(stage6_mapping)
    saved = load_mapping(checkpoint['mapping'])
    source = original.extraction.runtime.record
    if source.authoritative_pdf_sha256 != saved.extraction.runtime.record.authoritative_pdf_sha256:
        raise ValueError('Omission checkpoint refers to a different original PDF')
    known = {item.candidate_id for item in [*original.extraction.actions, *original.extraction.targets]}
    new_ids = {item.candidate_id for item in [*saved.extraction.actions, *saved.extraction.targets]} - known
    from dataclasses import replace
    restored = replace(saved.extraction,
        actions=[*deepcopy(original.extraction.actions), *[c for c in saved.extraction.actions if c.candidate_id in new_ids]],
        targets=[*deepcopy(original.extraction.targets), *[c for c in saved.extraction.targets if c.candidate_id in new_ids]],
        extraction_decisions=[item for item in saved.extraction.extraction_decisions if item.candidate_id not in known])
    merged = merge_mapping_decisions(original, saved, restored, new_ids)
    decisions = {item.candidate_id: item for item in merged.mapping_validations}
    complete = (checkpoint['omission_audits'][-1]['processed_page_ids'] == source.expected_page_ids
        and source.candidate_adjudication_complete
        and saved.extraction.runtime.record.candidate_adjudication_complete
        and all(identity in decisions for identity in known | new_ids))
    merged.extraction.runtime.record.omission_audit_complete = complete
    merged.extraction.runtime.record.candidate_adjudication_complete = complete
    return {**checkpoint, 'mapping': dump_mapping(merged), 'complete': complete,
            'closure_mode': 'source-discovery-and-validated-additions-v1',
            'restored_stage6_candidate_ids': sorted(known)}
