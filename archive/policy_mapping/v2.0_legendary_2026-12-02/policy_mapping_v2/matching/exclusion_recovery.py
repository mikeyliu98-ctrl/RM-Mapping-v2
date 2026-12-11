"""Bounded, source-safe selection for a focused Stage 6 exclusion review.

This module makes no Roadmap judgments and performs no provider requests. A
selected ticket authorizes one *review*, never inclusion. Genuine source failures
and routine agreed exclusions remain outside the recovery queue.
"""

from copy import deepcopy
from dataclasses import asdict, dataclass
from typing import Iterable, Mapping, Sequence
import re

from policy_mapping_v2.workflow.storage import digest


VERSION = 'targeted-exclusion-recovery-4'

# These failures cannot be cured by a different Roadmap choice or instrument.
SOURCE_FAILURES = frozenset({
    'NON_VERBATIM_QUOTE', 'DUPLICATE_SAME_SOURCE', 'SUPERSEDED_TEXT',
    'SOURCE_MANIFEST_INCOMPLETE', 'DOCUMENT_DROPPED_FROM_QUEUE',
    'DOCUMENT_REVIEW_INCOMPLETE', 'TERMINOLOGY_UNRESOLVED',
})
NON_POLICY_FAILURES = frozenset({
    'NOT_POLICY_ACTION', 'NOT_POLICY_TARGET', 'BACKGROUND_ONLY',
    'PROJECTION_NOT_TARGET', 'DISQUALIFIER_TRIGGERED',
})
CONTEXT_FAILURES = frozenset({
    'WRONG_OUTCOME', 'INCOMPLETE_EVIDENCE', 'WRONG_ACTOR', 'WRONG_SCALE',
    'WRONG_MECHANISM', 'MISSING_QUALIFIER', 'BETTER_ACTION_EXISTS',
})
TRIGGER_PRIORITY = {
    'COMPETING_ROADMAP_PATHWAY': 70,
    'GOVERNED_MECHANISM_REVIEW': 60,
    'DECISIVE_INSTRUMENT_CORRECTION': 50,
    'MATCHER_INCLUDED_VALIDATOR_EXCLUDED': 40,
    'VERIFIED_LOCATOR_CONFLICT': 30,
    'ROADMAP_OPTIONS_EXPANDED': 20,
    'SOURCE_CONTEXT_EXPANDED': 10,
    'PROVISIONAL_INSTRUMENT_REPAIR': 5,
}

# A Python-bound mechanism qualifies for a second review, not an inclusion.
# Keep this list narrow so an agreed exclusion cannot reopen on broad context.
_GOVERNED_COMPARISONS = {
    'genetics_service_in_genetic_resources_mandate': '1A',
    'conditional_livestock_input_licensing': '1J',
    'veterinary_vaccine_reserve': '1C',
    'linked_licensing_and_compliance': '1J',
    'linked_approved_feed_controls': '1J',
    'linked_infrastructure_standards': '1J',
    'linked_compliance_testing': '1J',
    'linked_science_policy_mandate': '9N',
    'county_livestock_training_under_linked_standards': '1J',
    'veterinary_vaccine_supply': '1C',
    'cross_level_livestock_coordination': '9O',
    'public_participation': '9O',
    'producer_rights': '9O',
    'animal_disease_programme_governance': '1J',
    'sector_information_access': '0L',
    'livestock_product_standards': '1J',
    'producer_animal_health_delivery': '1C',
    'specialized_value_chain_support': '1J',
    'regulated_feed_safety_control': '1J',
}


def _governed_review(item, candidate, context, codes, source_pdf_sha256):
    if (context.get('kind') != 'legislative_clause' or not context.get('clause')
            or not source_pdf_sha256 or context.get('source_pdf_sha256') != source_pdf_sha256
            or context.get('page_id') not in candidate.get('source_unit_ids', [])
            or not codes.intersection({'WRONG_INSTRUMENT', 'WRONG_OUTCOME', 'WRONG_MECHANISM',
                                       'BETTER_ACTION_EXISTS', 'INCOMPLETE_EVIDENCE', 'WRONG_OBJECT'})):
        return False
    supplied = {row['roadmap_action_number'] for row in item.get('roadmap_options', [])}
    for mechanism in context.get('operative_mechanisms', []):
        code = _GOVERNED_COMPARISONS.get(mechanism.get('kind'))
        excerpts = mechanism.get('excerpts', [])
        if (code in supplied and code in mechanism.get('comparison_action_numbers', [])
                and excerpts and all(excerpt.get('page_id') and excerpt.get('text', '').strip()
                                      for excerpt in excerpts)):
            return True
    return False


def _competing_options(item, candidate, final):
    """Consider a supplied, explicit alternative when a match remains broad."""
    from policy_mapping_v2.matching.matching_v28 import cross_domain_options, mechanism_options

    options = {row['roadmap_action_number']: row for row in item.get('roadmap_options', [])}
    selected = {final.get('roadmap_action_number'), final.get('second_roadmap_action_number')} - {None}
    # Use the asserted mechanism. An incidental sibling in a long quote or a
    # neighboring target in a governing table row must not trigger a review.
    wording = ' '.join(str(candidate.get(key) or '') for key in ('policy_action', 'target_description', 'target'))
    broad_or_excluded = not selected or any(options.get(code, {}).get('domain_other_action') for code in selected)
    hints = dict.fromkeys((*cross_domain_options(wording), *mechanism_options(wording))) if broad_or_excluded else {}
    context = item.get('source_clause_context') or {}
    if (context.get('page_id') in candidate.get('source_unit_ids', [])
            and context.get('source_pdf_sha256')):
        if (broad_or_excluded and context.get('kind') == 'prose_programme'
                and context.get('activity') == candidate.get('evidence_quote')
                and context.get('indicator', '').strip()):
            for code in context.get('comparison_action_numbers', []):
                hints[code] = None
        for mechanism in context.get('operative_mechanisms', []):
            kind = mechanism.get('kind')
            if not broad_or_excluded and not (kind == 'animal_disease_programme_governance' and selected == {'1C'}):
                continue
            code = _GOVERNED_COMPARISONS.get(kind)
            if code in mechanism.get('comparison_action_numbers', []):
                hints[code] = None
    return tuple(code for code in hints if code in options and code not in selected)


def _bound_fallback(item, candidate, context, source_pdf_sha256):
    """A distinct source-proven pathway can receive a review after a code-specific failure."""
    from policy_mapping_v2.evidence.programme_evidence import VERSION as PROGRAMME_VERSION

    proof = context.get('verified_prose_evidence') or {}
    route = context.get('verified_fallback') or {}
    specific, alternative = route.get('specific'), route.get('alternative')
    initial = item.get('initial_match_decision') or {}
    if (context.get('kind') != 'prose_programme' or proof.get('version') != PROGRAMME_VERSION
            or (specific, alternative) != ('0H', '0L') or initial.get('roadmap_action_number') != specific
            or not source_pdf_sha256 or proof.get('source_pdf_sha256') != source_pdf_sha256
            or candidate.get('source_unit_ids') != [context.get('page_id')]
            or context.get('page_id') != proof.get('page_id')
            or context.get('activity') != candidate.get('evidence_quote')
            or proof.get('candidate_sha256') != digest({k: v for k, v in candidate.items() if k != 'candidate_type'})
            or not (proof.get('primary') or {}).get('text')):
        return None
    supplied = {row['roadmap_action_number'] for row in item.get('roadmap_options', [])}
    return alternative if {specific, alternative} <= supplied else None


def _plain(value):
    if hasattr(value, 'model_dump'):
        return value.model_dump(mode='json')
    if isinstance(value, Mapping):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [_plain(v) for v in value]
    return getattr(value, 'value', value)


def _codes(decision):
    return {str(_plain(c)) for c in decision.get('error_codes', [])}


def _candidate(item):
    if isinstance(item.get('candidate'), Mapping):
        return deepcopy(item['candidate'])
    auxiliary = {
        'roadmap_options', 'initial_match_decision', 'source_clause_context',
        'source_table_commitment', 'source_target_range', 'roadmap_shortlist_control',
        'exclusion_recovery_evidence', 'terminology_support',
    }
    return {k: deepcopy(v) for k, v in item.items() if k not in auxiliary}


def _context(item):
    return deepcopy(item.get('source_clause_context') or item.get('source_table_commitment') or {})


def _context_evidence(value):
    """Instruction/version changes alone are not newly discovered source text."""
    annotations = {'context_version', 'interpretation_instructions', 'source_precedence',
                   'role', 'governing_text_truncated', 'full_character_count', 'truncated',
                   'locator_verification'}
    if isinstance(value, Mapping):
        return {k: _context_evidence(v) for k, v in value.items() if k not in annotations}
    if isinstance(value, (list, tuple)):
        return [_context_evidence(v) for v in value]
    return value


def _source_conflict(value, source_id, source_pdf_sha256):
    """Reject explicit conflicting ownership; do not infer ownership from prose."""
    if isinstance(value, Mapping):
        if value.get('source_id') and value['source_id'] != source_id:
            return True
        if (source_pdf_sha256 and value.get('source_pdf_sha256')
                and value['source_pdf_sha256'] != source_pdf_sha256):
            return True
        for key in ('page_id', 'governing_page_id'):
            match = re.fullmatch(r'(.+)-P\d+', str(value.get(key, '')))
            if match and match[1] != source_id:
                return True
        for key in ('source_unit_ids', 'evidence_page_ids', 'page_ids'):
            for page in value.get(key, []):
                match = re.fullmatch(r'(.+)-P\d+', str(page))
                if match and match[1] != source_id:
                    return True
        return any(_source_conflict(v, source_id, source_pdf_sha256) for v in value.values())
    if isinstance(value, (tuple, list)):
        return any(_source_conflict(v, source_id, source_pdf_sha256) for v in value)
    return False


def recovery_fingerprint(item, *, source_id):
    """Identify the reviewed source/options state, independent of explanation text.

    Rephrasing an exclusion or adding a transport receipt must not authorize a
    second request. Changed verified evidence, context, criteria or the original
    matcher position produces a new fingerprint.
    """
    item = _plain(item)
    initial = item.get('initial_match_decision') or {}
    matcher_position = {k: initial.get(k) for k in (
        'candidate_id', 'outcome', 'roadmap_action_number', 'second_roadmap_action_number')}
    return digest({
        'version': VERSION, 'source_id': source_id, 'candidate': _candidate(item),
        'matcher_position': matcher_position, 'source_context': _context_evidence(_context(item)),
        'roadmap_options': item.get('roadmap_options', []),
    })


@dataclass(frozen=True)
class RecoveryTicket:
    candidate_id: str
    candidate_type: str
    source_id: str
    source_unit_ids: tuple[str, ...]
    triggers: tuple[str, ...]
    fingerprint: str
    original_candidate: dict
    original_match: dict
    original_validation: dict
    original_payload: dict
    allow_instrument_repair: bool
    priority: int
    comparison_action_numbers: tuple[str, ...] = ()

    def to_dict(self):
        return asdict(self)


INSTRUMENT_TRIGGERS = frozenset({'PROVISIONAL_INSTRUMENT_REPAIR', 'DECISIVE_INSTRUMENT_CORRECTION'})


def instrument_ticket(ticket):
    """A review raised only to settle the instrument label, not the Roadmap fit."""
    triggers = ticket.triggers if hasattr(ticket, 'triggers') else ticket.get('triggers', ())
    return bool(triggers) and set(triggers) <= INSTRUMENT_TRIGGERS


@dataclass(frozen=True)
class RecoveryPlan:
    tickets: tuple[RecoveryTicket, ...] = ()
    diagnostics: tuple[dict, ...] = ()
    eligible_count: int = 0
    deferred_candidate_ids: tuple[str, ...] = ()

    def to_dict(self):
        return asdict(self)


def plan_recovery(mapping_payload: Sequence, mapping_validations: Sequence, *,
                  source_id: str, verified_source_ids: Iterable[str],
                  extraction_decisions: Sequence = (),
                  attempted_fingerprints: Iterable[str] = (), max_candidates: int = 12,
                  source_pdf_sha256: str | None = None, compare_pathways: bool = False,
                  prefer_roadmap: bool = False, uncapped_instrument: bool = False):
    """Select only evidence-backed reasons to recheck a completed decision.

    The controller supplies ``verified_source_ids`` after deterministic evidence
    verification. ``exclusion_recovery_evidence`` is controller metadata, not an
    instruction a model can use to waive a failure. It may contain:

    * ``prior_source_context`` and/or ``prior_roadmap_options``: actual earlier
      request snapshots, allowing a verified material input change to be seen;
    * ``verified_locator_conflict``: the original clause was independently bound
      to the PDF but a model objected to a conflicting memorandum locator;
    * ``transport_failed``: defer to the existing transport recovery, never here.

    An agreed outcome exclusion can be reconsidered when it has new context,
    new options, or a bounded, source-bound operative mechanism. The
    returned limit diagnostics are explicit; a deferred ticket is not an approved
    action or a completed second review. Callers persist fingerprints when they
    dispatch attempts so interruption cannot silently repeat a paid request.

    With ``uncapped_instrument`` (recall-balance profile), a ticket raised only
    to settle an instrument label does not count against ``max_candidates``:
    the instrument must never cost a measure its Roadmap linkage.
    """
    if not isinstance(max_candidates, int) or isinstance(max_candidates, bool) or max_candidates < 0:
        raise ValueError('max_candidates must be a nonnegative integer')
    if not source_id:
        raise ValueError('A source isolation key is required')
    verified = set(verified_source_ids)
    attempted = set(attempted_fingerprints)
    decisions = {}
    for value in mapping_validations:
        decision = _plain(value)
        cid = decision.get('candidate_id')
        if not cid or cid in decisions:
            raise ValueError('Final mapping validations must have unique candidate IDs')
        decisions[cid] = decision
    # The latest extraction decision owns the active candidate state.
    source_decisions = {_plain(v).get('candidate_id'): _plain(v) for v in extraction_decisions}
    diagnostics = []
    eligible = []
    seen = set()
    for index, value in enumerate(mapping_payload):
        item = _plain(value)
        candidate = _candidate(item)
        cid = item.get('candidate_id') or candidate.get('candidate_id')
        if not cid or cid in seen:
            raise ValueError('Mapping payload must have unique candidate IDs')
        seen.add(cid)

        def skip(reason):
            diagnostics.append({'candidate_id': cid, 'status': 'SKIPPED', 'reason': reason})

        final = decisions.get(cid)
        if final is None:
            skip('NO_COMPLETED_VALIDATION'); continue
        excluded = final.get('validated_outcome') == 'EXCLUDE'
        codes = _codes(final)
        candidate_type = str(item.get('candidate_type') or candidate.get('candidate_type')
                             or ('policy_target' if 'target_description' in candidate else 'policy_action'))
        instrument = candidate_type == 'policy_action' and ('WRONG_INSTRUMENT' in codes or (
            compare_pathways and item.get('roadmap_shortlist_control', {}).get('instrument_objection') is True))
        comparisons = (_competing_options(item, candidate, final)
                       if compare_pathways and (not excluded or codes & CONTEXT_FAILURES
                                               or (prefer_roadmap and codes == {'WRONG_INSTRUMENT'})) else ())
        # Under recall balance an inclusion kept with an Unverified label still gets
        # one uncapped attempt at a source-bound correction of that label.
        if (prefer_roadmap and not comparisons and not excluded and not uncapped_instrument
                and item.get('roadmap_shortlist_control', {}).get('independent_instrument_status')):
            skip('INSTRUMENT_UNVERIFIED_ROADMAP_VERIFIED'); continue
        if not excluded and not (compare_pathways and (instrument or comparisons)):
            skip('NOT_EXCLUDED'); continue
        evidence = item.get('exclusion_recovery_evidence') or {}
        if (evidence.get('transport_failed') or item.get('match_review_unresolved')
                or 'HUMAN_REVIEW_REQUIRED' in _codes(final)):
            skip('TRANSPORT_OR_UNRESOLVED_REVIEW'); continue
        if cid not in verified:
            skip('SOURCE_NOT_VERIFIED'); continue
        if (_source_conflict(candidate, source_id, source_pdf_sha256)
                or _source_conflict(_context(item), source_id, source_pdf_sha256)):
            skip('SOURCE_OWNERSHIP_CONFLICT'); continue
        if not candidate.get('evidence_quote') or not candidate.get('source_unit_ids'):
            skip('INCOMPLETE_SOURCE_PROVENANCE'); continue
        prior_source = source_decisions.get(cid, {})
        if prior_source.get('decision') == 'REJECT':
            skip('EXTRACTION_REJECTED'); continue
        if codes & SOURCE_FAILURES:
            skip('SOURCE_FAILURE'); continue
        context = _context(item)
        non_policy = codes & NON_POLICY_FAILURES
        if non_policy:
            alternative = (_bound_fallback(item, candidate, context, source_pdf_sha256)
                           if excluded and compare_pathways and non_policy == {'DISQUALIFIER_TRIGGERED'} else None)
            if not alternative:
                skip('NON_POLICY_OR_DISQUALIFIED'); continue
            comparisons = (alternative,)
        locator_conflict = bool(evidence.get('verified_locator_conflict')
                                and context.get('clause') and context.get('source_pdf_sha256'))
        if 'LOCATOR_MISMATCH' in codes and not locator_conflict:
            skip('UNVERIFIED_LOCATOR_FAILURE'); continue
        triggers = []
        initial = item.get('initial_match_decision') or {}
        if excluded and initial.get('outcome') in {'High', 'Medium', 'Low'} and initial.get('roadmap_action_number'):
            triggers.append('MATCHER_INCLUDED_VALIDATOR_EXCLUDED')
        if locator_conflict and 'LOCATOR_MISMATCH' in codes:
            triggers.append('VERIFIED_LOCATOR_CONFLICT')
        if codes & CONTEXT_FAILURES:
            if 'prior_roadmap_options' in evidence:
                before = evidence['prior_roadmap_options'] or []
                def number(row):
                    return row.get('roadmap_action_number') if isinstance(row, dict) else str(row)
                previous_numbers = {number(row) for row in before}
                current_numbers = {number(row) for row in item.get('roadmap_options', [])}
                if current_numbers - previous_numbers:
                    triggers.append('ROADMAP_OPTIONS_EXPANDED')
            if ('prior_source_context' in evidence and context
                    and digest(_context_evidence(evidence['prior_source_context'])) != digest(_context_evidence(context))):
                triggers.append('SOURCE_CONTEXT_EXPANDED')
        if 'WRONG_INSTRUMENT' in codes or instrument:
            triggers.append('PROVISIONAL_INSTRUMENT_REPAIR')
        if compare_pathways and instrument and (not excluded or codes == {'WRONG_INSTRUMENT'}):
            triggers.append('DECISIVE_INSTRUMENT_CORRECTION')
        if comparisons:
            triggers.append('COMPETING_ROADMAP_PATHWAY')
        if excluded and _governed_review(item, candidate, context, codes, source_pdf_sha256):
            triggers.append('GOVERNED_MECHANISM_REVIEW')
        if (triggers == ['MATCHER_INCLUDED_VALIDATOR_EXCLUDED']
                and item.get('roadmap_shortlist_control', {}).get('automatic_majority_resolved')):
            skip('NO_NEW_EVIDENCE_AFTER_COMPLETED_MAJORITY'); continue
        if not triggers:
            skip('NO_TARGETED_RECOVERY_REASON'); continue
        fingerprint = recovery_fingerprint(item, source_id=source_id)
        if fingerprint in attempted:
            diagnostics.append({'candidate_id': cid, 'status': 'ALREADY_ATTEMPTED',
                                'reason': 'UNCHANGED_EVIDENCE_CONTEXT_AND_OPTIONS', 'fingerprint': fingerprint})
            continue
        ticket = RecoveryTicket(
            candidate_id=cid,
            candidate_type=candidate_type,
            source_id=source_id, source_unit_ids=tuple(candidate['source_unit_ids']),
            triggers=tuple(triggers), fingerprint=fingerprint,
            original_candidate=deepcopy(candidate), original_match=deepcopy(initial),
            original_validation=deepcopy(final), original_payload=deepcopy(item),
            allow_instrument_repair=instrument,
            comparison_action_numbers=comparisons,
            priority=sum(TRIGGER_PRIORITY[t] for t in triggers))
        eligible.append((index, ticket))
    def rank(pair):
        position, ticket = pair
        roadmap_review = (ticket.comparison_action_numbers or
                          'GOVERNED_MECHANISM_REVIEW' in ticket.triggers)
        return (not bool(prefer_roadmap and roadmap_review), -ticket.priority, position)

    ranked = sorted(eligible, key=rank)
    # A long queue of omissions must not starve a source-backed challenge to a
    # code already going to the workbook. Leave the rest of the same budget
    # available to omissions, other comparisons and source repairs.
    reserved = []
    if prefer_roadmap and max_candidates >= 4:
        for pair in ranked:
            _, ticket = pair
            context = ticket.original_payload.get('source_clause_context') or {}
            if (ticket.original_validation.get('validated_outcome') == 'EXCLUDE'
                    or not source_pdf_sha256 or context.get('source_pdf_sha256') != source_pdf_sha256):
                continue
            explicit = {code for mechanism in context.get('operative_mechanisms', [])
                        if mechanism.get('excerpts') and mechanism.get('kind') in {
                            'cross_level_livestock_coordination', 'animal_disease_programme_governance'}
                        for code in mechanism.get('comparison_action_numbers', [])}
            if explicit.intersection(ticket.comparison_action_numbers):
                reserved.append(pair)
            if len(reserved) == min(2, max_candidates // 4):
                break
    reserved_ids = {ticket.candidate_id for _, ticket in reserved}
    instrument_only = ({ticket.candidate_id for _, ticket in ranked if instrument_ticket(ticket)}
                       if uncapped_instrument else set()) - reserved_ids
    capped = [pair for pair in ranked if pair[1].candidate_id not in reserved_ids | instrument_only]
    selected = (reserved + capped[:max_candidates-len(reserved)]
                + [pair for pair in ranked if pair[1].candidate_id in instrument_only])
    selected_ids = {t.candidate_id for _, t in selected}
    deferred = []
    for _, ticket in eligible:
        chosen = ticket.candidate_id in selected_ids
        if not chosen:
            deferred.append(ticket.candidate_id)
        diagnostics.append({'candidate_id': ticket.candidate_id,
                            'status': 'SELECTED' if chosen else 'LIMIT_DEFERRED',
                            'reason': 'FOCUSED_REVIEW_REQUIRED' if chosen else 'RECOVERY_LIMIT_REACHED',
                            'triggers': list(ticket.triggers), 'fingerprint': ticket.fingerprint,
                            **({'comparison_action_numbers': list(ticket.comparison_action_numbers)}
                               if ticket.comparison_action_numbers else {})})
    return RecoveryPlan(tickets=tuple(t for _, t in selected), diagnostics=tuple(diagnostics),
                        eligible_count=len(eligible), deferred_candidate_ids=tuple(deferred))
