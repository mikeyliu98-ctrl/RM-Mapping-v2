"""Plan-document robustness rules (plan-robustness-1).

Written after six Kenya Vision 2030 runs on 2026-11-25/26. The failure analysis is in
docs/validation/kenya-vision-2030-review-2026-11-26/failure-analysis-2026-11-26.md. Every rule here is
general. None matches a sentence from one document.

What this module does:
* Stage 5: completes each prose quote to its full sentence, plus the list lead-in, from the locked
  text (``complete_quotes``). Turns "less than X" baselines into qualifiers
  (``normalize_baseline_qualifiers``).
* Stage 6, at the end of every mapping pass (``finalize_mapping``):
  - a correct linkage is never excluded only because a source field needs correcting;
  - quantified expected results of adopted interventions are targets (user decision, 26 Nov 2026);
  - both endpoints of a verified range are kept when they were rejected only for representation;
  - the agrifood-nexus gates run last, after every recovery path, so no later step can undo them.
* Prompt rules frozen into the profile (``apply_profile``): burden of proof, interpretation ledger,
  extraction rules for plan documents.
"""

from __future__ import annotations

import re
import unicodedata

from policy_mapping_v2.core.deterministic_validator import (
    evidence_is_verbatim,
    normalize_text,
    original_evidence_part,
)
from policy_mapping_v2.core.schemas import ErrorCode, MatchOutcome, ReviewDecision, TargetContext


VERSION = 'plan-robustness-1'

# ---------------------------------------------------------------------------------------------
# Prompt rules
# ---------------------------------------------------------------------------------------------

EXTRACTION_RULES = f"""Plan-document extraction rules ({VERSION}). They apply to plans, strategies and visions; legislation keeps its clause rules.
1. Coordinated items: when a sentence says a plan, policy or programme will facilitate, support, enable or include several items ("The policy will facilitate A, B and C"), emit one action per item. Begin each with the governing verb and keep the source's modality ("Facilitate the computerisation of land registries."). Emit the plan or policy itself as its own action when completing or adopting it is a stated measure.
2. One mechanism per row. A measure named for several sectors ("agriculture, livestock and fisheries") is one action per sector, or one action naming every sector. Never keep only one sector.
3. Lists are commitments. Screen every bullet, numbered or lettered item under headings such as flagship projects, strategies, initiatives, programmes or "will be achieved through". Each item needs a candidate or an explicit rejection. A cue list may be supplied as a navigation aid. It is not proof and not a quota.
4. Quantified delivery commitments ("Build at least 10 markets", "Attract at least 10 investors") give BOTH an action (Agent 1) and a target (Agent 2). Agent 1 must not reject the action as numeric or as a duplicate of the target.
5. Restatements: when a flagship item repeats a measure already stated in prose and adds only quantities, keep one action with the fuller wording and evidence, and send the quantities to targets.
6. Expected results are targets: a quantified result that an adopted plan says its named interventions will or are expected to generate ("These interventions are expected to generate a KSh 80-90 billion increase in GDP", "utilisation of a million hectares of uncultivated land") is a policy target. Scenario forecasts and modelled projections that the document does not adopt remain excluded.
7. Quote the complete sentence or list item, including the governing words that make it a commitment ("will introduce new land-use policies through …", "The flagship projects for 2012 are: …"). Python completes quotes from the locked text, but it cannot add words the quote's sentence does not contain."""

MATCHING_RULES = f"""Burden of proof and interpretation ledger ({VERSION}). These rulings apply in every domain and to every document. A ruling never waives the source evidence requirements.
A. Burden of proof. A Roadmap linkage needs positive evidence of the Action's object or actor and of its outcome or pathway. If no disqualifier is triggered, that never establishes eligibility. "The text does not show an urban-only scope" is not evidence of an agrifood scope. When choosing between an exclusion and an inclusion, choose the inclusion only if you can name the words in the evidence that supply the object and the outcome.
B. Agrifood actors. Primary producers, smallholders, farmers, pastoralists, fisherfolk, producer groups and producer co-operatives are agrifood actors whatever section heading they appear under. Markets, hubs, aggregation and marketing structures created for them can meet the market-access pathway (for example 3L) without naming a crop.
C. Domain Other after a disqualifier. When a specific Action is ruled out by its disqualifier or a missing qualifier, test the same evidence against that domain's Other Action before excluding (for example 0H to 0L, 9B to 9O). Exclude only when the Other Action also fails.
D. Value chains. Processing, value-addition, storage and market-standard infrastructure for livestock, crop or fish products meets the value-chain outcome of Livestock Other (1J), Crops Other (3N) or Fisheries Other (2J).
E. Education access. Enrolment or access measures for rural, pastoral or nomadic communities, or for girls, meet the education-access pathway (9B). Quality wording is not required.
F. General public services are outside the Roadmap unless the measure itself names an agrifood, natural-resource or rural-livelihood object: domestic or urban water supply and sanitation, health care, housing, electoral and political-party processes, and general business, banking or credit-reporting reform. Equity or inclusion wording does not change this. Social-protection mechanisms, and funds or credit aimed at a named vulnerable or equity group, remain Inclusive Policies measures.
G. Expected results. A quantified result that an adopted plan states its named interventions will or are expected to generate is a policy target (user ruling). Do not reject it as PROJECTION_NOT_TARGET. That code is for scenario forecasts and modelled projections the document does not adopt.
H. Field defects are not linkage defects. Decide the Roadmap linkage on the evidence. When the wording, quote scope, baseline qualifier ("less than 3%"), locator or deadline needs a correction, state the defect in the explanation and still return your linkage decision (REVISE or APPROVE). Python repairs or flags the field. Reject a row only when the source does not support the measure or the linkage.
I. Composite rows. Use COMPOSITE_ACTION only when the bundled parts need different Roadmap Actions or one part is ineligible. When every part fits the same Action, judge the linkage.
J. Range endpoints. A target range is one commitment represented as a lower-bound row and an upper-bound row with the same evidence. The two rows are not duplicates and do not fragment the range."""


def apply_profile(profile):
    profile['plan_robustness_version'] = VERSION
    for name in ('action_extraction', 'target_extraction', 'omission_audit', 'zero_row_challenge'):
        if name in profile['instructions']:
            profile['instructions'][name] += '\n\n' + EXTRACTION_RULES
    for name in ('action_matching', 'target_matching', 'mapping_validation', 'adversarial_validation',
                 'omission_audit', 'zero_row_challenge'):
        if name in profile['instructions']:
            profile['instructions'][name] += '\n\n' + MATCHING_RULES


def _frozen_profile(owner):
    factory = owner.get('agent_factory') if isinstance(owner, dict) else getattr(owner, 'agent_factory', None)
    return getattr(factory, 'profile', None)


def enabled(owner):
    """True when the frozen profile of this run (pipeline or workflow context) carries this version."""
    profile = _frozen_profile(owner)
    return bool(profile and profile.get('plan_robustness_version') == VERSION)


def is_legislation(runtime):
    from policy_mapping_v2.evidence.legislative_context import PROPOSED_BILL
    return getattr(runtime.record, 'legal_status', '') == PROPOSED_BILL


# ---------------------------------------------------------------------------------------------
# Stage 5: quote completion and baseline qualifiers
# ---------------------------------------------------------------------------------------------

MAX_QUOTE_CHARACTERS = 1200
MAX_LEAD_IN_DISTANCE = 900
# List markers, including Docling's rendering of symbol-font bullets ("square6").
_BULLET = re.compile(r'(?:square\d+|[•▪●◦·■□➢►\-–—*]|\(?[a-z]\)|\(?(?:i|ii|iii|iv|v|vi|vii|viii|ix|x)\)|\d{1,2}[.)])\s+', re.I)
_SENTENCE_END = re.compile(r'[.!?;](?=\s|$)')


def _normalised_with_map(text):
    """normalize_text(text) plus, for each output character, its index in ``text``."""
    chars, index, pending_space = [], [], False
    for position, character in enumerate(text):
        if character.isspace():
            pending_space = bool(chars)
            continue
        if pending_space:
            chars.append(' ')
            index.append(position)
            pending_space = False
        for folded in character.casefold():
            chars.append(folded)
            index.append(position)
    return ''.join(chars), index


def _paragraphs(text):
    """(start, end) of each blank-line separated paragraph."""
    spans, cursor = [], 0
    for match in re.finditer(r'\n[ \t]*\n', text):
        if text[cursor:match.start()].strip():
            spans.append((cursor, match.start()))
        cursor = match.end()
    if text[cursor:].strip():
        spans.append((cursor, len(text)))
    return spans


def _content_start(text, start, end):
    """Paragraph start after leading whitespace and any list marker."""
    while start < end and text[start].isspace():
        start += 1
    marker = _BULLET.match(text, start)
    return marker.end() if marker and marker.end() < end else start


def _is_item(text, span):
    start = span[0]
    while start < span[1] and text[start].isspace():
        start += 1
    return bool(_BULLET.match(text, start))


def completed_span(text, quote):
    """(start, end) of the completed quote in ``text``, or None when the quote is not uniquely present.

    A bulleted item is completed to the whole item, plus the sentence that introduces the list when
    that sentence is the paragraph directly above it. Running prose is completed to the sentence,
    cut at ';' item boundaries: the first item keeps its introducing words, and later items stand
    alone. A completed quote never takes in another list item.
    """
    normalised, index = _normalised_with_map(text)
    needle = normalize_text(original_evidence_part(quote))
    if len(needle) < 12 or normalised.count(needle) != 1:
        return None
    first = normalised.index(needle)
    raw_start, raw_end = index[first], index[first + len(needle) - 1] + 1
    paragraphs = _paragraphs(text)
    inside = [p for p in paragraphs if p[0] <= raw_start < p[1] or p[0] < raw_end <= p[1]]
    if not inside:
        return None
    para_start, para_end = inside[0][0], inside[-1][1]
    lead = None
    if _is_item(text, inside[0]):
        start, end = _content_start(text, *inside[0]), para_end
        # Bulleted list item: the whole item, plus an adjacent lead-in paragraph ending with ':'.
        position = paragraphs.index(inside[0])
        previous = paragraphs[position - 1] if position else None
        # Only an adjacent lead-in: a quote that spans other list items would also "cover" them.
        if previous and not _is_item(text, previous) and text[previous[0]:previous[1]].rstrip().endswith(':'):
            lead = previous
        if lead is not None:
            boundaries = [m.end() for m in _SENTENCE_END.finditer(text, lead[0], lead[1])]
            candidates = [b for b in boundaries if b < lead[1] - 1]
            lead_start = candidates[-1] if candidates else lead[0]
            while text[lead_start].isspace():
                lead_start += 1
            if end - lead_start <= MAX_QUOTE_CHARACTERS and start - lead_start <= MAX_LEAD_IN_DISTANCE:
                start = lead_start
    else:
        # Stay on the quote's own lines: a neighbouring line may be a heading or a running header.
        line_end = text.find('\n', raw_end)
        para_start = max(para_start, _line_start(text, raw_start))
        para_end = min(para_end, len(text) if line_end < 0 else line_end)
        # Running prose: the sentence, cut at ';' item boundaries. The first item keeps the words
        # that introduce it ("will introduce new land-use policies through: …"); later items stand alone.
        before = [m.end() for m in _SENTENCE_END.finditer(text, para_start, raw_start) if text[m.start()] != ';']
        sentence_start = before[-1] if before else para_start
        items = [m.end() for m in re.finditer(r';(?=\s)', text[sentence_start:raw_start])]
        start = sentence_start + items[-1] if items else sentence_start
        after = next((m for m in _SENTENCE_END.finditer(text, max(raw_end - 1, start), para_end)), None)
        end = after.end() if after else para_end
    # A quote that already starts or ends a line keeps that edge: the neighbouring line may be a
    # heading, a running header or another item, not part of this sentence.
    if text[_line_start(text, raw_start):raw_start].strip() == '':
        start = max(start, raw_start)
    line_end = text.find('\n', raw_end)
    if text[raw_end:len(text) if line_end < 0 else line_end].strip() == '':
        end = min(end, raw_end)
    while start < end and text[start].isspace():
        start += 1
    if end - start > MAX_QUOTE_CHARACTERS or start > raw_start or end < raw_end:
        return None
    return start, end


def _line_start(text, position):
    return text.rfind('\n', 0, position) + 1


def complete_quotes(runtime, candidates, logger):
    """Extend prose quotes to complete sentences and list lead-ins, verbatim from the locked text.

    Run on plan documents only, before the Stage 5 verbatim gate. The extended quote is a contiguous
    span of the candidate's own pages, so the same verbatim check verifies it. Table, image and
    layout-sensitive evidence is left to its own proof route.
    """
    changed = []
    for candidate in candidates:
        units = [runtime.unit_lookup.get(unit_id) for unit_id in candidate.source_unit_ids]
        if not units or any(unit is None for unit in units):
            continue
        if any(unit.metadata.get('table_image_primary') for unit in units):
            continue
        quote = candidate.evidence_quote
        if '|' in quote or re.search(r'\bEnglish translation\s*:', quote, re.I):
            continue
        text = '\n'.join(unit.text for unit in units)
        span = completed_span(text, quote)
        if span is None:
            continue
        completed = text[span[0]:span[1]].strip()
        if (len(normalize_text(completed)) <= len(normalize_text(quote))
                or not evidence_is_verbatim(completed, text)
                or normalize_text(original_evidence_part(quote)) not in normalize_text(completed)):
            continue
        before = candidate.evidence_quote
        try:
            candidate.evidence_quote = completed
        except ValueError:
            continue
        changed.append(candidate.candidate_id)
        logger.log_event(pipeline_stage='workflow_evidence', event_type='PLAN_QUOTE_COMPLETED', status='NORMALIZED',
            source_id=runtime.record.source_id, candidate_ids=[candidate.candidate_id],
            page_ids=list(candidate.source_unit_ids),
            summary='Completed the quote to its full sentence and list lead-in from the locked page text.',
            payload={'version': VERSION, 'before': before, 'after': completed})
    return changed


_COMPARATOR = re.compile(r'\b(less than|fewer than|under|below|more than|over|above|about|around|approximately|'
                         r'nearly|almost|close to|some|roughly|at least|at most|up to)\s*$', re.I)
_TO_ABSOLUTE = {
    TargetContext.ABSOLUTE_INCREASE_BASELINE: TargetContext.ABSOLUTE_INCREASE_TARGET,
    TargetContext.RELATIVE_INCREASE_BASELINE: TargetContext.ABSOLUTE_INCREASE_TARGET,
    TargetContext.ABSOLUTE_DECREASE_BASELINE: TargetContext.ABSOLUTE_DECREASE_TARGET,
    TargetContext.RELATIVE_DECREASE_BASELINE: TargetContext.ABSOLUTE_DECREASE_TARGET,
}


def _number_pattern(value):
    if value is None:
        return None
    whole = float(value).is_integer()
    digits = f'{int(value):,}' if whole else f'{value:g}'
    alternatives = {digits, digits.replace(',', ''), f'{value:g}'}
    return re.compile(r'(?<![\d.,])(?:' + '|'.join(re.escape(item) for item in alternatives) + r')(?![\d])')


def normalize_baseline_qualifiers(runtime, targets, logger):
    """A baseline stated as "less than 3%" is a qualifier, not the exact baseline value 3.

    The value moves to the audit notes. The row keeps its exact target and no longer claims a
    calculable change from the baseline.
    """
    changed = []
    for target in targets:
        pattern = _number_pattern(target.baseline_value)
        if pattern is None:
            continue
        quote = original_evidence_part(target.evidence_quote)
        hits = [match for match in pattern.finditer(quote)]
        if not hits or not all(_COMPARATOR.search(quote[:match.start()]) for match in hits):
            continue
        qualifier = _COMPARATOR.search(quote[:hits[0].start()]).group(1).lower()
        before = target.model_dump(mode='json')
        note = (f'Baseline stated with a qualifier ("{qualifier} {hits[0].group(0)}") in the source; '
                f'not recorded as an exact baseline value ({VERSION}).')
        try:
            target.baseline_value = None
            if target.target_context in _TO_ABSOLUTE:
                target.target_context = _TO_ABSOLUTE[target.target_context]
            target.audit_notes = (f'{target.audit_notes} {note}'.strip())[:2500]
        except ValueError:
            continue
        changed.append(target.candidate_id)
        logger.log_event(pipeline_stage='workflow_evidence', event_type='BASELINE_QUALIFIER_NORMALIZED',
            status='NORMALIZED', source_id=runtime.record.source_id, candidate_ids=[target.candidate_id],
            page_ids=list(target.source_unit_ids), summary=note,
            payload={'version': VERSION, 'before': before, 'after': target.model_dump(mode='json')})
    return changed


# ---------------------------------------------------------------------------------------------
# Stage 6: final decision rules
# ---------------------------------------------------------------------------------------------

FIELD_CODES = {ErrorCode.INCOMPLETE_EVIDENCE, ErrorCode.NON_VERBATIM_QUOTE, ErrorCode.LOCATOR_MISMATCH}
_FIELD_REASON = re.compile(
    r'source[- ]field|field (?:correction|integrity)|numeric(?:/context)? fields?|context field|baseline|'
    r'longer (?:exact )?(?:evidence )?quote|complete evidence quote|corrected (?:quote|locator)|quote omits|'
    r'(?:omits|absent from) (?:the )?(?:submitted |assigned )?(?:evidence )?(?:quote|the governing|the controlling|'
    r'the preceding|the operative authority)|controlling (?:words|wording|heading)|governing (?:words|wording|“|")|'
    r'wording defect|overstates|locator|cites §|not verbatim|source repair unresolved|source correction|'
    r'cannot be (?:made|supplied|cured|repaired) (?:through|as) (?:a )?(?:mapping[- ]only |roadmap-linkage |linkage-only )?revis|'
    r'controlled (?:source-field )?recovery|reroute', re.I)
# Not a field defect: the quote shows a different measure, or the page cannot establish the measure at all.
_CONTENT_DEFECT = re.compile(
    r'different measure|separate (?:\w+ ){0,4}(?:commitment|measure|initiative)|cannot support the unchanged action|'
    r'explanatory memorandum|memorandum summary|operative (?:measure|provision) cannot|not (?:an )?operative|'
    r'not a policy (?:action|target)|no (?:policy )?commitment', re.I)
_FIELD_GATE = re.compile(r'G(?:6|7|8|16|18)\b')
_SUGGESTED = re.compile(r'(?:strongest(?: potential| supplied)? linkage(?: is)?|strongest pathway|appears to be the '
                        r'strongest|is the plausible linkage|plausible|could (?:otherwise )?fit|is the applicable)', re.I)
_CODE = re.compile(r'(?<![\w-])(\d[A-Z])(?![\w-])')
_PROJECTION_CODES = {ErrorCode.PROJECTION_NOT_TARGET, ErrorCode.NOT_POLICY_TARGET, ErrorCode.INCOMPLETE_EVIDENCE}
_EXPECTED_RESULT = re.compile(
    r'\b(?:(?:is|are|was|were) (?:also )?expected to|will|would) (?:\w+ ){0,2}?(?:generate|result in|yield|produce|'
    r'lead to|deliver|create|bring about|raise|increase|add)\b|\bexpected (?:results?|outcomes?|impacts?|benefits?)\b',
    re.I)
_SCENARIO = re.compile(r'\b(?:scenario|forecast\w*|projection|projected|modell?ed|simulat\w*|business[- ]as[- ]usual)\b',
                       re.I)
_RANK = ['Low', 'Medium', 'High']


def _outcome_value(outcome):
    return outcome.value if hasattr(outcome, 'value') else str(outcome)


def _capped(outcome, cap='Medium'):
    value = _outcome_value(outcome)
    return MatchOutcome(min(value, cap, key=_RANK.index)) if value in _RANK else MatchOutcome(cap)


def _restored(decision, match, *, explanation, second=None):
    return decision.model_copy(update={
        'decision': ReviewDecision.REVISE, 'validated_outcome': _capped(match.outcome),
        'roadmap_action_number': match.roadmap_action_number,
        'second_roadmap_action_number': second, 'failed_gates': [], 'error_codes': [],
        'explanation': explanation})


def field_only_exclusion(decision, match):
    """True when Agent 5 excluded a matched candidate only for a correctable field defect."""
    if (decision.validated_outcome != MatchOutcome.EXCLUDE or match is None
            or match.outcome == MatchOutcome.EXCLUDE or not match.roadmap_action_number):
        return False
    codes = set(decision.error_codes)
    if not codes or not codes <= FIELD_CODES:
        return False
    if any(re.match(r'\s*G\d', gate) and not _FIELD_GATE.match(gate.strip()) for gate in decision.failed_gates):
        return False
    text = ' '.join([decision.explanation or '', *decision.failed_gates])
    return bool(_FIELD_REASON.search(text)) and not _CONTENT_DEFECT.search(text)


def suggested_code(decision, match, catalog):
    """The linkage Agent 5 called plausible or strongest, when it names exactly one; else the match's code."""
    explanation = decision.explanation or ''
    named = []
    for found in _SUGGESTED.finditer(explanation):
        window = explanation[max(0, found.start() - 90):found.end() + 60]
        named += [code for code in _CODE.findall(window) if code in catalog]
    named = list(dict.fromkeys(named))
    return named[0] if len(named) == 1 else match.roadmap_action_number


def expected_result_exclusion(decision, match, candidate):
    if (decision.validated_outcome != MatchOutcome.EXCLUDE or match is None or candidate is None
            or match.outcome == MatchOutcome.EXCLUDE or not match.roadmap_action_number
            or not hasattr(candidate, 'target_description')):
        return False
    codes = set(decision.error_codes)
    if not codes or not codes <= _PROJECTION_CODES or not codes & {ErrorCode.PROJECTION_NOT_TARGET,
                                                                  ErrorCode.NOT_POLICY_TARGET}:
        return False
    quote = original_evidence_part(candidate.evidence_quote)
    return bool(_EXPECTED_RESULT.search(quote)) and not _SCENARIO.search(quote)


# Final agrifood-nexus gate ------------------------------------------------------------------

_WASH = re.compile(
    r'\b(?:drinking|potable|piped|domestic|household|urban|municipal|town|city)\s+water(?:\s+(?:supply|supplies|services?))?\b|'
    r'\bwater(?:\s*,\s*|\s+(?:and|&)\s+)(?:sewerage|sanitation)(?:\s*,?\s*(?:and|&)\s+(?:sanitation|sewerage))?'
    r'(?:\s+(?:services?|delivery|facilities|infrastructure))?\b|'
    r'\b(?:sanitation|sewerage|sewers?)\b(?:\s+(?:and|&)\s+water)?|'
    r'\bwater supply\b|\bwater (?:services?|utilit\w+|kiosks?)\b|'
    r'\bsupply (?:of )?water to [^.;]{0,60}\b(?:towns?|cities|city|urban|households?|industr\w*)\b', re.I)
_JUSTICE_OBJECT = re.compile(r'\b(?:justice|courts?|legal|laws?|legislat\w*|rights?|protect\w*|prohibit\w*|'
                             r'dispute\w*|tenure|inheritance|violence|mutilation|discriminat\w*|equity commitments)\b',
                             re.I)
_POLITICAL_PROCESS = re.compile(r'\b(?:elector\w*|elections?|political part\w*|political process\w*|'
                                r'voters?|voting|parliament\w*|campaign\w*)\b', re.I)
_EXTRA_VULNERABLE = ('disadvantaged', 'excluded', 'minority', 'refugee', 'landless', 'smallholder')
FINANCE_GATED = {'9J'}


def other_codes(catalog):
    return {number for number, row in catalog.items()
            if 'other ongoing' in str(row.get('roadmap_action_in_brief', '')).casefold()}


def nexus_failure(code, item, catalog):
    """Reason the code lacks an agrifood link in the measure itself, or None.

    Applies to the cross-cutting gated codes (9A/9M/9N/9O/0L), every domain's Other Action, and 9J.
    Domestic and urban water-and-sanitation wording is removed before the word search, so "water" in a
    water-services measure is not a natural-resource link.
    """
    from policy_mapping_v2.matching import recall_balance as rb
    gated = set(rb.SCOPE_GATED) | other_codes(catalog) | FINANCE_GATED
    if not code or code not in gated:
        return None
    text = _WASH.sub(' ', rb.scope_text(item))
    terms = rb.nexus_terms()
    if catalog.get(code, {}).get('domain') == 'Clean Energy':
        # Energy wording alone is the sector, not an agrifood link (national generation and grids).
        own = set(rb.SECTOR_TERMS.get('Clean Energy', ()))
        terms = tuple(term for term in terms if term not in own)
    if rb._has(text, terms) or rb.governing_scope(item):
        return None
    vulnerable = rb._VULNERABLE + _EXTRA_VULNERABLE
    if code == '9A':
        if (rb._has(text, vulnerable) and _JUSTICE_OBJECT.search(text)
                and not _POLITICAL_PROCESS.search(text)):
            return None
        return ('the measure names no agrifood, natural-resource, land or rural object, and no justice, rights '
                'or legal protection for a named vulnerable group (electoral and political processes are outside '
                'the Roadmap)')
    if code == '9O' and (rb._has(text, rb._SOCIAL_PROTECTION) or (
            rb._has(text, rb._INCLUSIVE_FINANCE) and rb._has(text, vulnerable + rb._EQUITY))):
        return None
    if code in FINANCE_GATED and rb._has(text, rb._INCLUSIVE_FINANCE) and rb._has(text, vulnerable):
        return None
    return ('the measure names no agrifood, food, natural-resource, land, agricultural water or rural object or '
            'actor; general public services (domestic or urban water and sanitation, health care, housing, '
            'general finance) are outside the Roadmap')


def gate_decision(decision, item, catalog):
    """Return (decision, reason). Promotes a passing second linkage when the first fails."""
    if decision.validated_outcome == MatchOutcome.EXCLUDE or not decision.roadmap_action_number:
        return decision, None
    reason = nexus_failure(decision.roadmap_action_number, item, catalog)
    if reason is None:
        return decision, None
    second = decision.second_roadmap_action_number
    if second and nexus_failure(second, item, catalog) is None:
        return decision.model_copy(update={'roadmap_action_number': second, 'second_roadmap_action_number': None,
            'explanation': f'{decision.explanation} Final nexus gate ({VERSION}): '
                           f'{decision.roadmap_action_number} removed because {reason}.'}), reason
    return decision.model_copy(update={
        'decision': ReviewDecision.REJECT, 'validated_outcome': MatchOutcome.EXCLUDE,
        'roadmap_action_number': None, 'second_roadmap_action_number': None,
        'failed_gates': [*decision.failed_gates, f'G13: final agrifood nexus gate ({VERSION})'],
        'error_codes': list(dict.fromkeys([*decision.error_codes, ErrorCode.MISSING_QUALIFIER])),
        'explanation': f'Final nexus gate ({VERSION}): {decision.roadmap_action_number} requires that '
                       f'link and {reason}. Previously {decision.roadmap_action_number} '
                       f'({_outcome_value(decision.validated_outcome)}). {decision.explanation}'.strip()}), reason


# Range endpoints -----------------------------------------------------------------------------

_RANGE_REPRESENTATION = {ErrorCode.DUPLICATE_SAME_SOURCE, ErrorCode.INCOMPLETE_EVIDENCE}


def rescue_range_pairs(pairs, decisions, matches):
    """Restore both verified endpoints when each was rejected only as a representation problem."""
    restored = {}
    for rows in pairs:
        (low, low_proof), (high, _) = rows
        ids = (low.candidate_id, high.candidate_id)
        if any(cid not in decisions or cid not in matches for cid in ids):
            continue
        rejected = [decisions[cid] for cid in ids]
        selected = [matches[cid] for cid in ids]
        if not all(d.validated_outcome == MatchOutcome.EXCLUDE and d.error_codes
                   and set(d.error_codes) <= _RANGE_REPRESENTATION for d in rejected):
            continue
        if not all(m.outcome != MatchOutcome.EXCLUDE and m.roadmap_action_number for m in selected):
            continue
        if len({m.roadmap_action_number for m in selected}) != 1:
            continue
        outcome = min((_outcome_value(m.outcome) for m in selected), key=_RANK.index)
        for cid, decision, match in zip(ids, rejected, selected):
            restored[cid] = decision.model_copy(update={
                'decision': ReviewDecision.REVISE, 'validated_outcome': _capped(outcome),
                'roadmap_action_number': match.roadmap_action_number,
                'second_roadmap_action_number': getattr(match, 'second_roadmap_action_number', None),
                'failed_gates': [], 'error_codes': [],
                'explanation': (f'Verified {"lower" if cid == ids[0] else "upper"} bound of the source range '
                                f'{low_proof.excerpt!r}, linked under {match.roadmap_action_number} as matched. '
                                f'A range is one commitment written as two endpoint rows ({VERSION}). '
                                f'Original objection: {decision.explanation}')})
    return restored


# Orchestration -------------------------------------------------------------------------------

def finalize_mapping(pipeline, mapping):
    """Apply the final Stage 6 rules once every recovery path has finished, then rebuild rows."""
    from policy_mapping_v2.core.deterministic_validator import finalize_rows
    extraction = mapping.extraction
    runtime = extraction.runtime
    context = pipeline._workflow_context
    catalog = {row['roadmap_action_number']: row for row in context.get('roadmap_snapshot') or []}
    if not catalog or not mapping.mapping_validations:
        return mapping
    candidates = {c.candidate_id: c for c in [*extraction.actions, *extraction.targets]}
    matches = {m.candidate_id: m for m in [*mapping.action_matches, *mapping.target_matches]}
    decisions = {v.candidate_id: v for v in mapping.mapping_validations}
    source_context = (pipeline._roadmap_source_context(extraction)
                      if hasattr(pipeline, '_roadmap_source_context') else {}) or {}
    log = pipeline._audit()
    stage = context.get('workflow_stage', 'mapping')
    source_id = runtime.record.source_id
    changed = {}

    def record(event, cid, summary, before, after, **payload):
        candidate = candidates.get(cid)
        log.log_event(pipeline_stage=stage, event_type=event, status='NORMALIZED', source_id=source_id,
            candidate_ids=[cid], page_ids=list(getattr(candidate, 'source_unit_ids', []) or []), summary=summary,
            payload={'version': VERSION, 'before': before.model_dump(mode='json'),
                     'after': after.model_dump(mode='json'), **payload})

    for cid, decision in list(decisions.items()):
        match, candidate = matches.get(cid), candidates.get(cid)
        if field_only_exclusion(decision, match):
            code = suggested_code(decision, match, catalog)
            second = getattr(match, 'second_roadmap_action_number', None)
            after = _restored(decision, match, second=second if second != code else None,
                explanation=(f'Linkage retained ({VERSION}): Agent 5 objected only to a correctable source field, '
                             f'not to the Roadmap linkage ({code}). Field flagged for review: {decision.explanation}'))
            if code != match.roadmap_action_number:
                after = after.model_copy(update={'roadmap_action_number': code})
            record('FIELD_ONLY_EXCLUSION_REVERSED', cid,
                   'Kept the matched linkage; the only objection was a correctable wording or field defect.',
                   decision, after)
            decisions[cid] = changed[cid] = after
        elif expected_result_exclusion(decision, match, candidate):
            after = _restored(decision, match, second=getattr(match, 'second_roadmap_action_number', None),
                explanation=(f'Expected result of adopted interventions counted as a policy target (user ruling, '
                             f'{VERSION}); linked as matched under {match.roadmap_action_number}. '
                             f'Original objection: {decision.explanation}'))
            record('EXPECTED_RESULT_TARGET_RETAINED', cid,
                   'Kept a quantified expected result of adopted interventions as a target.', decision, after)
            decisions[cid] = changed[cid] = after

    if getattr(pipeline, '_target_ranges', False) and extraction.targets:
        from policy_mapping_v2.evidence.target_ranges import verified_range_pairs
        pairs = verified_range_pairs(runtime, extraction.targets, extraction.target_origin_pages)
        for cid, after in rescue_range_pairs(pairs, decisions, matches).items():
            record('TARGET_RANGE_PAIR_RESTORED', cid,
                   'Restored a verified range endpoint rejected only for representation.', decisions[cid], after)
            decisions[cid] = changed[cid] = after

    for cid, decision in list(decisions.items()):
        candidate = candidates.get(cid)
        if candidate is None:
            continue
        item = candidate.model_dump(mode='json')
        evidence = source_context.get(cid)
        if evidence and hasattr(pipeline, '_source_context_payload'):
            item.update(pipeline._source_context_payload(evidence))
        after, reason = gate_decision(decision, item, catalog)
        if after is not decision:
            record('FINAL_NEXUS_GATE_APPLIED', cid, f'Final agrifood-nexus gate: {reason}.', decision, after,
                   reason=reason)
            decisions[cid] = changed[cid] = after

    if not changed:
        return mapping
    mapping.mapping_validations = [decisions[v.candidate_id] for v in mapping.mapping_validations]
    mapping.action_rows, mapping.target_rows = finalize_rows(
        country=runtime.record.country, actions=extraction.actions, targets=extraction.targets,
        action_matches=mapping.action_matches, target_matches=mapping.target_matches,
        mapping_validations=mapping.mapping_validations, roadmap=catalog)
    log.log_event(pipeline_stage=stage, event_type='PLAN_ROBUSTNESS_FINALIZED', status='COMPLETE', source_id=source_id,
        candidate_ids=sorted(changed), summary=f'Applied the final {VERSION} decision rules.',
        payload={'version': VERSION, 'changed': len(changed)})
    return mapping
