"""Preserve both endpoints of a source-verified numerical target range."""

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
import re
import unicodedata

from policy_mapping_v2.core.deterministic_validator import original_evidence_part
from policy_mapping_v2.core.schemas import ErrorCode, MatchOutcome, ReviewDecision
from policy_mapping_v2.evidence.prose_evidence import unique_source_interval
from policy_mapping_v2.evidence.table_routing import tables


VERSION = 'target-range-pairs-1'
_NUMBER = r'(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?'
_SCALE = r'thousand|million|billion|trillion'
_RANGE = re.compile(
    rf'(?<![\w.,/−-])(?P<low>{_NUMBER})(?:[ \t]*(?P<low_scale>{_SCALE})\b)?'
    rf'(?P<low_percent>[ \t]*%)?\s*(?P<separator>[-–—−]|\bto\b|\band\b)\s*'
    rf'(?P<high>{_NUMBER})(?![\d.,/]\d)(?:[ \t]*(?P<high_scale>{_SCALE})\b)?'
    rf'(?P<high_percent>[ \t]*%)?(?![\d.,/]\d)', re.I)
_DISPLAY_VALUE = re.compile(rf'(?<![\w.,/−-])({_NUMBER})(?:[ \t]*({_SCALE})\b)?', re.I)
_EXPONENT = {None: 0, 'thousand': 3, 'million': 6, 'billion': 9, 'trillion': 12}
_BOUND = re.compile(r'\s*\((?:range )?(lower|upper) bound\)\s*$', re.I)
_RANGE_UNITS = re.compile(r'\s*[;(]\s*range\b.*$', re.I)
_SCALED_UNITS = re.compile(rf'^({_SCALE})\s+(.+)$', re.I)
_CHANGE = re.compile(r'\b(?:increas\w*|decreas\w*|ris\w*|fall\w*|reduc\w*)\s+from\s*$', re.I)
_ONE_SIDED = re.compile(r'\b(?:at least|at most|up to|no more than|no less than|minimum of|maximum of)\s*$', re.I)
_REPRESENTATION_ERRORS = {ErrorCode.DUPLICATE_SAME_SOURCE, ErrorCode.INCOMPLETE_EVIDENCE}


@dataclass(frozen=True)
class RangeProof:
    anchor: tuple
    lower: Decimal
    upper: Decimal
    excerpt: str
    bound: str

    def receipt(self):
        return {'source_range': self.excerpt, 'lower': str(self.lower), 'upper': str(self.upper),
                'endpoint': self.bound, 'source_kind': self.anchor[0]}


def apply_profile(profile):
    profile['target_range_version'] = VERSION
    instructions = (
        'A bounded numeric target is one commitment represented by two rows. Emit one explicitly labelled '
        'lower bound and one explicitly labelled upper bound for the same range. Preserve the measurement, '
        'unit, scope, baseline if stated, and applicable deadline. A shared quote is expected. The two '
        'different numbers are not duplicate targets or independent exact-point commitments. Do not split '
        'a change from a baseline, milestones in different years, a date range, or a one-sided minimum or maximum.'
    )
    for name in ('target_extraction', 'target_matching', 'mapping_validation', 'omission_audit', 'zero_row_challenge'):
        profile['instructions'][name] += f'\n\nTarget range rule ({VERSION}). {instructions}'


def _words(text):
    return ' '.join(re.findall(r'\w+|%', unicodedata.normalize('NFKC', str(text)).casefold()))


def _units(target):
    return _RANGE_UNITS.sub('', target.units).strip()


def _unit_basis(target):
    units = _units(target)
    match = _SCALED_UNITS.fullmatch(units)
    return (match[2], _EXPONENT[match[1].lower()]) if match else (units, 0)


def _bound(text):
    match = _BOUND.search(text)
    return match[1].lower() if match else None


def _values(match):
    high_scale = match['high_scale'].lower() if match['high_scale'] else None
    low_scale = match['low_scale'].lower() if match['low_scale'] else high_scale
    return (
        Decimal(match['low'].replace(',', '')).scaleb(_EXPONENT[low_scale]),
        Decimal(match['high'].replace(',', '')).scaleb(_EXPONENT[high_scale]),
    )


def _intervals(text):
    for match in _RANGE.finditer(text):
        left = text[:match.start()]
        separator = match['separator'].lower()
        between = re.search(r'\bbetween\s*$', left, re.I)
        if (separator == 'and' and not between or _CHANGE.search(left) or _ONE_SIDED.search(left)
                or re.search(r'\bfrom\s*$', left, re.I) and not re.search(r'\brang(?:e|es|ing) from\s*$', left, re.I)):
            continue
        low, high = _values(match)
        if low < high:
            yield match, low, high


def _connected_unit(text, match, units, *, indicator=''):
    unit = _words(units)
    if not unit:
        return False
    if match['high_percent']:
        return 'point' not in unit and (unit == '%' or unit.startswith(('% ', 'percent', 'percentage')))
    if indicator and not text[match.end():].strip() and _words(text[:match.start()]) in {'', 'between'}:
        # A validated target cell can get its unit from its own indicator.
        key = _words(indicator)
        if f' {unit} ' in f' {key} ' or unit in {'%', 'percent', 'percentage'} and '%' in key.split():
            return True
    tail = re.split(r'[,;.!?()]|\b(?:and|or|to|with|by|from)\b', text[match.end():], maxsplit=1, flags=re.I)[0]
    following = re.sub(r'^(?:(?:new|additional|rural|farm|disease free) )+', '', _words(tail))
    head = _words(text[:match.start()].rstrip(' .'))
    return (
        any(wording == unit or wording.startswith(unit + ' ') for wording in (_words(tail), following))
        or unit in {'ksh', 'kshs', 'usd', 'eur', 'kes'} and head.split()[-1:] == [unit]
    )


def _proof(runtime, target, table_contexts, origins=None):
    if target.terminology_check_required or len(target.source_unit_ids) != 1 or target.source_id != runtime.record.source_id:
        return None
    page = target.source_unit_ids[0]
    if origins is not None and page not in origins.get(target.origin_chunk_id, ()):
        return None
    unit = runtime.unit_lookup.get(page)
    quote = original_evidence_part(target.evidence_quote)
    if not unit or unit.unreadable or not any(_intervals(quote)):
        return None
    context = table_contexts.get(target.candidate_id)
    if context:
        if (context['source_pdf_sha256'] != runtime.record.authoritative_pdf_sha256
                or context['pdf_page_number'] != unit.page_number):
            return None
        text = context['target']
        base = ('target_cell', page, context['commitment_id'])
        offset = 0
    else:
        if tables(unit.metadata) or not (span := unique_source_interval(quote, unit.text)):
            return None
        offset, end = span
        text = unit.text[offset:end]
        base = ('page_text', page)
    units, scale = _unit_basis(target)
    value = Decimal(str(target.target_numeric_value)).scaleb(scale)
    baseline = Decimal(str(target.baseline_value)).scaleb(scale) if target.baseline_value is not None else None
    matches = [(m, lo, hi) for m, lo, hi in _intervals(text)
               if value in (lo, hi) and baseline != lo
               and _connected_unit(text, m, units, indicator=context['indicator'] if context else '')]
    if len(matches) != 1:
        return None
    m, low, high = matches[0]
    bound = 'lower' if value == low else 'upper'
    if any(label and label != bound for label in (_bound(target.target), _bound(target.target_description))):
        return None
    return RangeProof((*base, offset + m.start(), offset + m.end()), low, high, m[0], bound)


def _identity(target, proof):
    return (proof.anchor, proof.lower, proof.upper, _words(_BOUND.sub('', target.target_description)),
            _words(_units(target)), target.domain, target.target_context, target.by_when,
            target.baseline_value, target.baseline_year, _words(target.beneficiary_or_coverage))


def _groups(runtime, targets, origins=None):
    from policy_mapping_v2.extraction.table_context import table_commitment_contexts

    possible = [target for target in targets if _RANGE.search(target.evidence_quote)]
    contexts = table_commitment_contexts(runtime, possible)
    groups = defaultdict(list)
    for target in possible:
        if proof := _proof(runtime, target, contexts, origins):
            groups[_identity(target, proof)].append((target, proof))
    return list(groups.values())


def _endpoint_fields(target, proof, bound):
    label = _BOUND.sub('', target.target_description).rstrip(' .')
    _, scale = _unit_basis(target)
    value = (proof.lower if bound == 'lower' else proof.upper).scaleb(-scale)
    # XLSX numeric cells and the candidate schema retain the shared numeric type.
    number = float(value)
    if Decimal(str(number)) != value:
        return None
    units = _units(target)
    text = f'{label}: {value:,f} {units} (range {bound} bound)'
    description = f'{label} ({bound} bound)'
    if len(text) > 500 or len(description) > 800:
        return None
    return {'target_description': description, 'target': text, 'target_numeric_value': number, 'units': units}


def _shows_verified_bound(target, proof):
    if _bound(target.target) != proof.bound or _bound(target.target_description) != proof.bound:
        return False
    if any((lo, hi) == (proof.lower, proof.upper) for _, lo, hi in _intervals(target.target)):
        return False
    expected = proof.lower if proof.bound == 'lower' else proof.upper
    return any(Decimal(value.replace(',', '')).scaleb(_EXPONENT[scale.lower() if scale else None]) == expected
               for value, scale in _DISPLAY_VALUE.findall(target.target))


def complete_target_ranges(runtime, targets, origins, logger, *, prior_targets=()):
    """Label existing candidates and prepare a missing bound using the same owned source."""
    next_sequence = max((int(row.candidate_id.rsplit('-T', 1)[1]) for row in targets), default=0) + 1
    positions = {target.candidate_id: i for i, target in enumerate(targets)}
    changed_ids = set()
    for rows in _groups(runtime, [*prior_targets, *targets], origins):
        bounds = {proof.bound for _, proof in rows}
        rows = [(target, proof) for target, proof in rows if target.candidate_id in positions]
        if not rows:
            continue
        for target, proof in rows:
            if not _shows_verified_bound(target, proof):
                # Preserve a proved single-endpoint rendering. Replace a
                # compound quantity rather than adding two endpoint labels.
                patch = _endpoint_fields(target, proof, proof.bound)
                if not patch:
                    continue
                corrected = target.model_copy(update=patch)
                targets[positions[target.candidate_id]] = corrected
                changed_ids.add(corrected.candidate_id)
                _log_completion(logger, target, corrected, proof, proof.bound)
        if len(bounds) == 1:
            target, proof = rows[0]
            missing = 'upper' if proof.bound == 'lower' else 'lower'
            if patch := _endpoint_fields(target, proof, missing):
                sibling = target.model_copy(update={**patch, 'candidate_id': f'{target.source_id}-T{next_sequence:05d}'})
                next_sequence += 1
                targets.append(sibling)
                changed_ids.add(sibling.candidate_id)
                _log_completion(logger, target, sibling, proof, missing)
    return changed_ids


def _log_completion(logger, before, after, proof, bound):
    logger.log_event(pipeline_stage='evidence', event_type='TARGET_RANGE_ENDPOINT_PREPARED', status='RECORDED',
        source_id=after.source_id, candidate_ids=[after.candidate_id], page_ids=after.source_unit_ids,
        summary='Prepared an explicit target range endpoint from verified source wording.',
        payload={'version': VERSION, **proof.receipt(), 'endpoint': bound,
                 'before': before.model_dump(mode='json'), 'after': after.model_dump(mode='json')})


def verified_range_pairs(runtime, targets, origins):
    return [rows for rows in _groups(runtime, targets, origins)
            if len(rows) == 2 and {proof.bound for _, proof in rows} == {'lower', 'upper'}
            and all(_shows_verified_bound(row, proof) for row, proof in rows)]


def range_review_payload(pairs, payload):
    receipts = {}
    for lower, upper in pairs:
        for (row, proof), (peer, _) in ((lower, upper), (upper, lower)):
            receipts[row.candidate_id] = {**proof.receipt(), 'companion_candidate_id': peer.candidate_id}
    return [{**item, 'source_target_range': receipts[item['candidate_id']]}
            if item['candidate_id'] in receipts else item for item in payload]


def _paired_objection(decision, peer, proof):
    if re.search(r'(?<!\w)' + re.escape(peer.candidate_id) + r'(?!\w)', decision.explanation):
        return True
    return bool(re.search(r'\b(?:range|endpoints?|bounds?)\b', decision.explanation, re.I)) and any(
        (low, high) == (proof.lower, proof.upper) for _, low, high in _intervals(decision.explanation))


def protect_range_endpoints(pairs, payload, decisions, logger):
    """Preserve a separately matched endpoint when its only remaining issue is duplication."""
    supplied = {row['candidate_id']: row for row in payload}
    by_id = {decision.candidate_id: decision for decision in decisions}
    changed = {}
    for rows in pairs:
        if any(row.candidate_id not in supplied or row.candidate_id not in by_id
               for row, _ in rows):
            continue
        for (row, proof), (peer, _) in (rows, rows[::-1]):
            rejected, accepted = by_id[row.candidate_id], by_id[peer.candidate_id]
            codes = set(rejected.error_codes)
            selected = supplied[row.candidate_id]['initial_match_decision']
            if (rejected.validated_outcome != MatchOutcome.EXCLUDE
                    or ErrorCode.DUPLICATE_SAME_SOURCE not in codes or not codes <= _REPRESENTATION_ERRORS
                    or any(not re.match(r'G18\b', gate) for gate in rejected.failed_gates)
                    or not _paired_objection(rejected, peer, proof)
                    or accepted.validated_outcome == MatchOutcome.EXCLUDE or accepted.decision == ReviewDecision.REJECT
                    or accepted.error_codes
                    or selected.get('roadmap_action_number') != accepted.roadmap_action_number
                    or selected.get('second_roadmap_action_number') != accepted.second_roadmap_action_number
                    or selected.get('outcome') not in ('Low', 'Medium', 'High')):
                continue
            # Retain the conservative alignment already supported by both reviews.
            rank = ['Low', 'Medium', 'High']
            outcome = MatchOutcome(min((selected['outcome'], accepted.validated_outcome.value), key=rank.index))
            repaired = rejected.model_copy(update={
                'decision': ReviewDecision.REVISE, 'validated_outcome': outcome,
                'roadmap_action_number': accepted.roadmap_action_number,
                'second_roadmap_action_number': accepted.second_roadmap_action_number,
                'failed_gates': [], 'error_codes': [],
                'explanation': f'Verified {proof.bound} bound of the same source range as {peer.candidate_id}. '
                               f'The separately matched endpoint is retained under {accepted.roadmap_action_number}.',
            })
            changed[row.candidate_id] = repaired
            logger.log_event(pipeline_stage='mapping', event_type='TARGET_RANGE_ENDPOINT_RETAINED', status='NORMALIZED',
                source_id=row.source_id, candidate_ids=[row.candidate_id, peer.candidate_id], page_ids=row.source_unit_ids,
                summary='Retained the distinct source-verified bound following independent Roadmap matching.',
                payload={'version': VERSION, **proof.receipt(), 'before': rejected.model_dump(mode='json'),
                         'after': repaired.model_dump(mode='json'), 'approved_peer': accepted.model_dump(mode='json')})
    return [changed.get(decision.candidate_id, decision) for decision in decisions]


def reconcile_range_rows(pipeline, mapping):
    """Retain source-verified bounds across late review and omission-stage merges."""
    if not any(ErrorCode.DUPLICATE_SAME_SOURCE in decision.error_codes
               for decision in mapping.mapping_validations if decision.candidate_type.value == 'policy_target'):
        return mapping
    from policy_mapping_v2.closure.omission_additions import candidate_ids_by_row
    from policy_mapping_v2.core.deterministic_validator import finalize_rows

    extraction = mapping.extraction
    pairs = verified_range_pairs(extraction.runtime, extraction.targets, extraction.target_origin_pages)
    if not pairs:
        return mapping
    payload = [{'candidate_id': item.candidate_id, 'initial_match_decision': item.model_dump(mode='json')}
               for item in mapping.target_matches]
    decisions = protect_range_endpoints(pairs, payload, mapping.mapping_validations, pipeline._audit())
    if decisions == mapping.mapping_validations:
        return mapping
    repaired = {row.candidate_id for row, previous in zip(decisions, mapping.mapping_validations, strict=True)
                if row != previous}
    prior_rows = dict(zip(candidate_ids_by_row(mapping, 'target_rows'), mapping.target_rows, strict=True))
    targets = [item for item in extraction.targets if item.candidate_id in repaired]
    _, rows = finalize_rows(country=extraction.runtime.record.country, actions=[], targets=targets,
        action_matches=[], target_matches=mapping.target_matches, mapping_validations=decisions,
        roadmap={item['roadmap_action_number']: item for item in pipeline._workflow_context['roadmap_snapshot']})
    prior_rows.update((target.candidate_id, row) for target, row in zip(targets, rows, strict=True))
    mapping.mapping_validations = decisions
    mapping.target_rows = [prior_rows[target.candidate_id] for target in extraction.targets
                           if target.candidate_id in prior_rows]
    return mapping
