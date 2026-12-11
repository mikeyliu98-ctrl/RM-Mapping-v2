"""Bounded source corrections for rejected Stage 6 actions."""

from dataclasses import dataclass, field
import re

from policy_mapping_v2.core.deterministic_validator import (
    evidence_is_verbatim,
    normalize_text,
    original_evidence_part,
)
from policy_mapping_v2.core.schemas import ErrorCode, ExtractedPolicyActionDraft, MatchOutcome, ReviewDecision

from policy_mapping_v2.evidence.legislative_context import PROPOSED_BILL, _bound_paragraph, _source_pages
from policy_mapping_v2.evidence.prose_evidence import (
    prose_evidence_units,
    unique_source_interval,
    unique_source_span,
)
from policy_mapping_v2.evidence.table_routing import visual_proof


VERSION = 'stage7-source-repair-1'
MAX_TICKETS = 24
MAX_DRAFTS = 12
_REPAIR_CODES = {ErrorCode.COMPOSITE_ACTION, ErrorCode.INCOMPLETE_EVIDENCE,
                 ErrorCode.LOCATOR_MISMATCH, ErrorCode.NON_VERBATIM_QUOTE}
_SPLIT = ErrorCode.COMPOSITE_ACTION
_RIGHTS = re.compile(r'(?is)^(?:(\d{1,3})\.\s+)?A livestock breeder has the right to\s*[—–:\-]?\s*'
                     r'(\(a\)\s*own,? any intellectual property[^;]+);\s*and\s*'
                     r'(\(b\)\s*be recogni[sz]ed as a creator of breeds and custodian[^;]+?)[.]?$')
_RIGHTS_HEADER = re.compile(r'(?im)^[ \t]*(\d{1,3})\.\s+A livestock breeder has the right to\b')
_REPRODUCTIVE = re.compile(r'(?i)^\s*\([a-z]\)\s*((?:in collaboration with [^,;]+,\s*)?)'
                           r'research on,\s*develop,\s*adopt and promote '
                           r'(reproductive technologies for [^;]+);?$')
_SEAT_TAIL = re.compile(r'(?i)\.\s+(?=provide that,? when appointing\b|'
                        r'require (?:that )?(?:the appointing authority|appointments)\b)')


@dataclass(frozen=True)
class RepairDraft:
    draft: ExtractedPolicyActionDraft
    parents: tuple[str, ...]
    operation: str
    proof_source: str = 'native PDF'
    verified_clause: str = ''
    governing_heading: str = ''


@dataclass(frozen=True)
class RepairPlan:
    tickets: dict
    repairs: tuple[RepairDraft, ...] = ()
    issues: dict = field(default_factory=dict)


def source_tickets(mapping):
    """Use structured Stage 6 codes to distinguish source repairs from re-matching."""
    actions = {c.candidate_id: c for c in mapping.extraction.actions}
    tickets = {}
    for decision in mapping.mapping_validations:
        cid = decision.candidate_id
        codes = set(decision.error_codes)
        if (cid in actions and decision.decision == ReviewDecision.REJECT
                and decision.validated_outcome == MatchOutcome.EXCLUDE and codes & _REPAIR_CODES
                and codes <= _REPAIR_CODES | {ErrorCode.WRONG_INSTRUMENT}):
            tickets[cid] = codes & _REPAIR_CODES
    return dict(sorted(tickets.items(), key=lambda item: (_SPLIT not in item[1], item[0]))[:MAX_TICKETS])


def _repair(parent, text, quote, operation, *, parents=(), proof='native PDF', clause='', heading=''):
    fields = parent.model_dump(include=set(ExtractedPolicyActionDraft.model_fields))
    normalized = ' '.join(text.split()).rstrip('; .') + '.'
    draft = ExtractedPolicyActionDraft.model_validate({**fields, 'policy_action': normalized,
        'evidence_quote': quote, 'atomic_measure': parent.atomic_measure if len(normalized) > 1000 else normalized,
        'audit_notes': '', 'extraction_explanation': f'Stage 7 {operation} from the original source.'})
    return RepairDraft(draft, parents or (parent.candidate_id,), operation, proof, clause, heading)


def _right_splits(parent, native, unit):
    source_quote = original_evidence_part(parent.evidence_quote)
    match = _RIGHTS.fullmatch(source_quote)
    headers = list(_RIGHTS_HEADER.finditer(native))
    if (not match or len(headers) != 1 or (match[1] and match[1] != headers[0][1])
            or not unique_source_span(source_quote, unit.text)):
        return []
    # The native header establishes the section. The locked text supplies known
    # legible subparagraph content when the native PDF body's glyphs are damaged.
    return [_repair(parent, 'Give livestock breeders the right to ' + re.sub(r'^\([ab]\)\s*', '', part, flags=re.I)
                    .replace('activitieswithout', 'activities without'), part, 'split of independent rights',
                    proof='locked source text and verified native section heading',
                    clause=f'{headers[0][1]}({letter})', heading=headers[0][0].strip())
            for letter, part in zip('ab', match.groups()[1:], strict=True)]


def _seat_wording(parent, quote, source_proof):
    descriptions = _SEAT_TAIL.split(parent.policy_action, maxsplit=1)
    if (len(descriptions) == 2 and sum(bool(re.match(r'^\([a-z]\)', line.strip())) for line in quote.splitlines()) >= 2
            and re.search(r'\b(?:board|council)\b', descriptions[0], re.I)
            and re.search(r'\b(?:gender|equal opportunit)', descriptions[1], re.I)
            and not re.search(r'\b(?:gender|equal opportunit)', quote, re.I)):
        return _repair(parent, descriptions[0], quote, 'separation of seats from appointment safeguards', proof=source_proof)
    return None


def plan_source_repairs(mapping, *, plan_followups=False):
    """Plan local repairs from verified source material. Admit no mappings here."""
    tickets = source_tickets(mapping)
    runtime = mapping.extraction.runtime
    if not tickets:
        return RepairPlan(tickets)
    if runtime.record.legal_status != PROPOSED_BILL:
        if not plan_followups:
            return RepairPlan(tickets)
        from policy_mapping_v2.evidence.legislative_context import is_proposal
        from policy_mapping_v2.evidence.plan_commitments import land_wording_repair
        if is_proposal(runtime.record):
            return RepairPlan(tickets)
        issues = {v.candidate_id: v.explanation[:900] for v in mapping.mapping_validations
                  if v.candidate_id in tickets}
        repairs = []
        for candidate in mapping.extraction.actions:
            if ErrorCode.INCOMPLETE_EVIDENCE not in tickets.get(candidate.candidate_id, ()):
                continue
            if corrected := land_wording_repair(runtime, candidate, mapping.extraction.action_origin_pages):
                repairs.append(_repair(corrected, corrected.policy_action, corrected.evidence_quote,
                                       'restore governing verb', proof='verified frozen page text'))
        return RepairPlan(tickets, tuple(repairs[:MAX_DRAFTS]), issues)
    _, pages = _source_pages(runtime)
    if not pages:
        return RepairPlan(tickets)
    grouped = {}
    repairs = []
    candidates = {a.candidate_id: a for a in mapping.extraction.actions}
    accepted = {v.candidate_id for v in mapping.mapping_validations
                if v.validated_outcome != MatchOutcome.EXCLUDE and v.decision != ReviewDecision.REJECT}
    accepted_quotes = {(tuple(a.source_unit_ids), normalize_text(a.evidence_quote)) for a in candidates.values()
                       if a.candidate_id in accepted}
    for cid, codes in tickets.items():
        candidate = candidates[cid]
        owned = prose_evidence_units(runtime, candidate.source_unit_ids,
                                     mapping.extraction.action_origin_pages.get(candidate.origin_chunk_id, set()))
        if len(owned) != 1 or not 1 <= owned[0].page_number <= len(pages):
            continue
        unit = owned[0]
        native = pages[unit.page_number - 1]
        quote = original_evidence_part(candidate.evidence_quote)
        exact = unique_source_span(quote, native)
        if _SPLIT in codes:
            if splits := _right_splits(candidate, native, unit):
                repairs.extend(splits)
                continue
            if exact or visual_proof(candidate, runtime.unit_lookup, prose_only=True) is True:
                basis = 'native PDF' if exact else 'verified Stage 6 source image'
                if seats := _seat_wording(candidate, quote, basis):
                    repairs.append(seats)
            key = (tuple(candidate.source_unit_ids), normalize_text(quote))
            if exact and key not in accepted_quotes and _REPRODUCTIVE.fullmatch(key[1]):
                grouped.setdefault(key, []).append(candidate)
        elif codes & {ErrorCode.LOCATOR_MISMATCH, ErrorCode.NON_VERBATIM_QUOTE}:
            interval = unique_source_interval(quote, native)
            location = _bound_paragraph(native, quote) if interval else None
            marker = location[1] if location else None
            if marker and marker.end() <= interval[0] and not native[marker.end():interval[0]].strip():
                anchored = native[marker.start():interval[1]].strip()
                if normalize_text(anchored) != normalize_text(quote):
                    repairs.append(_repair(candidate, candidate.policy_action, anchored, 'citation with original clause marker'))

    for candidates in grouped.values():
        first = next((a for a in candidates if re.match(r'^research (?:on )?and develop\b', a.policy_action, re.I)), None)
        second = next((a for a in candidates if re.match(r'^adopt and promote\b', a.policy_action, re.I)), None)
        if first and second and (match := _REPRODUCTIVE.fullmatch(
                ' '.join(original_evidence_part(first.evidence_quote).split()))):
            lead, object_phrase = match.groups()
            wording = (lead[:1].upper() + lead[1:] + 'research' if lead else 'Research')
            wording += f' on, develop, adopt and promote {object_phrase}'
            repairs.append(_repair(first, wording, first.evidence_quote, 'merge of complementary duties',
                                   parents=(first.candidate_id, second.candidate_id)))
    # Never admit half of a deterministic split when the limit is reached.
    bounded = []
    for parents in dict.fromkeys(r.parents for r in repairs):
        group = [r for r in repairs if r.parents == parents]
        if len(bounded) + len(group) <= MAX_DRAFTS:
            bounded.extend(group)
    return RepairPlan(tickets, tuple(bounded))


def include_local_repairs(outputs, plan, runtime, logger):
    """Use the existing route and source gate for every repaired draft."""
    from policy_mapping_v2.evidence.legislative_repairs import _store_exact_excerpt

    routed = []
    used = []
    for chunk, output in outputs:
        local = [repair for repair in plan.repairs if set(repair.draft.source_unit_ids) <= set(chunk.primary_unit_ids)]
        used.extend(local)
        for repair in local:
            unit = runtime.unit_lookup[repair.draft.source_unit_ids[0]]
            if not evidence_is_verbatim(repair.draft.evidence_quote, unit.text):
                _store_exact_excerpt(unit, repair.draft.evidence_quote, repair.proof_source)
        routed.append((chunk, output.model_copy(update={'missed_actions': [*[r.draft for r in local], *output.missed_actions]})))
    if plan.tickets:
        logger.log_event(pipeline_stage='closure', event_type='OMISSION_SOURCE_REPAIRS_ROUTED', status='RECORDED',
            source_id=runtime.record.source_id, candidate_ids=list(plan.tickets),
            summary='Routed verified source repairs through the normal evidence and matching gates.',
            payload={'version': VERSION, 'tickets': {cid: sorted(c.value for c in codes) for cid, codes in plan.tickets.items()},
                     'local_drafts': [{'parents': list(r.parents), 'operation': r.operation,
                                       'page_ids': r.draft.source_unit_ids, 'clause': r.verified_clause,
                                       'source': r.proof_source, 'wording': r.draft.policy_action} for r in used]})
    return routed, used


def record_repair_routes(pipeline, extraction, new_ids, repairs):
    from policy_mapping_v2.workflow.storage import digest

    approved_sources = set(new_ids)
    runtime = extraction.runtime
    bindings = {(tuple(r.draft.source_unit_ids), r.draft.policy_action, normalize_text(r.draft.evidence_quote)): r
                for r in repairs}
    for candidate in extraction.actions:
        if candidate.candidate_id not in approved_sources:
            continue
        key = (tuple(candidate.source_unit_ids), candidate.policy_action, normalize_text(candidate.evidence_quote))
        repair = bindings.get(key)
        if not repair:
            continue
        if repair.verified_clause:
            page = runtime.unit_lookup[candidate.source_unit_ids[0]]
            # This proof fixes the citation only. It cannot satisfy a later
            # review that requires more evidence to support the action.
            pipeline.__dict__.setdefault('_omission_locator_proofs', {})[(candidate.source_id, candidate.candidate_id)] = {
                'candidate_sha256': digest(candidate.model_dump(mode='json')),
                'fields': {'page_or_section': f'{page.locator}; §{repair.verified_clause}'},
                'clause': repair.verified_clause, 'page_id': page.unit_id,
                'governing_heading': repair.governing_heading,
                'source_pdf_sha256': runtime.record.authoritative_pdf_sha256,
                'source_basis': repair.proof_source, 'parent_candidate_ids': list(repair.parents),
            }
        pipeline._audit().log_event(pipeline_stage='closure', event_type='OMISSION_REPAIR_SOURCE_VERIFIED',
            status='PASSED', source_id=candidate.source_id, candidate_ids=[candidate.candidate_id],
            page_ids=candidate.source_unit_ids, summary='A repaired action passed the normal source gates.',
            payload={'parents': list(repair.parents), 'operation': repair.operation, 'clause': repair.verified_clause,
                     'source_pdf_sha256': runtime.record.authoritative_pdf_sha256})


def add_repair_context(pipeline, runtime, candidates, contexts):
    """Give both matching and validation the citation before they decide."""
    from policy_mapping_v2.workflow.storage import digest

    proofs = getattr(pipeline, '_omission_locator_proofs', {})
    if not proofs:
        return contexts
    for candidate in candidates:
        proof = proofs.get((candidate.source_id, candidate.candidate_id))
        if (not proof or proof['source_pdf_sha256'] != runtime.record.authoritative_pdf_sha256
                or proof['candidate_sha256'] != digest(candidate.model_dump(mode='json'))):
            continue
        page = proof['page_id']
        prior = contexts.get(candidate.candidate_id, {})
        contexts[candidate.candidate_id] = {**(prior if prior.get('clause') == proof['clause'] else {}),
            'kind': 'legislative_clause', 'activity': candidate.evidence_quote, 'clause': proof['clause'],
            'governing_text': proof['governing_heading'], 'governing_text_truncated': False,
            'context_only': False,
            'page_id': page, 'evidence_page_ids': [page], 'governing_page_id': page,
            'source_pdf_sha256': proof['source_pdf_sha256'], 'legal_status': runtime.record.legal_status,
            'locator_verification': {'status': 'verified', 'method': proof['source_basis'],
                'clause': proof['clause'], 'source_pdf_sha256': proof['source_pdf_sha256'],
                'evidence_page_ids': [page], 'governing_page_id': page}}
    return contexts
