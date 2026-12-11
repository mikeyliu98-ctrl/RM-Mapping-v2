"""Coverage aids for plan documents (plan-robustness-1 and general-v1).

Four general mechanisms address extraction omissions without document-specific regexes:

* ``split_plan_chunks``: smaller chunks for non-legislative documents (at most 3 pages and
  12,000 characters), so dense pages get the model's full attention.
* ``with_plan_checklist``: Agents 1 and 2 receive a navigation list of the list items,
  coordinated commitments, and quantified sentences on their pages.
* ``page_has_substantive_numbers``: detects pages with substantive numeric quantities so
  Stage 4 can flag and re-run any numeric page that silently returns zero policy targets.
* ``plan_checklist``: the Stage 7 omission audit receives the cues that no existing candidate
  covers, plus quantified delivery targets that have no matching action.

The cues come from text and are untrusted. They are navigation aids, never evidence, quotas or
eligibility decisions.
"""

from __future__ import annotations

import json
import re

from policy_mapping_v2.core.document_processing.chunking import DocumentChunk


VERSION = 'plan-robustness-1'
MAX_PRIMARY_UNITS = 3
TARGET_CHARACTERS = 12_000
MAX_CUES = 40
_BULLET = re.compile(r'\s*(?:square\d+|[•▪●◦·■□➢►\-–—*]|\(?[a-z]\)|\(?(?:i|ii|iii|iv|v|vi|vii|viii|ix|x)\)|\d{1,2}[.)])\s+',
                     re.I)
_COMMITMENT = re.compile(
    r"\b(?:will|shall|plans? to|aims? to|intends? to|seeks? to|is to be|are to be|"
    r"(?:is|are) expected to|flagship|initiative|programme|program|strateg(?:y|ies)|"
    r"commit(?:s|ted)? to|to be (?:built|established|constructed|introduced|developed|implemented|created))\b", re.I)
# general-v1 adds ongoing present-tense commitments. Used only when the general
# profile asks for it, so the paper-baseline profile keeps its frozen cues.
_GENERAL_COMMITMENT = re.compile(
    r"\b(?:will|shall|plans? to|aims? to|intends? to|seeks? to|is to be|are to be|"
    r"(?:is|are) expected to|flagship|initiative|programme|program|strateg(?:y|ies)|"
    r"commit(?:s|ted)? to|has been given|continues? to|operates?|maintains?|"
    r"to be (?:built|established|constructed|introduced|developed|implemented|created))\b", re.I)
_QUANTITY = re.compile(r'(?:\d|\b(?:a|one|two|three|four|five|six|seven|eight|nine|ten) '
                       r'(?:hundred|thousand|million|billion)\b|\bhalf\b|\bdouble\b)', re.I)
_DELIVERY = re.compile(r'^(?:build|construct|establish|create|rehabilitat\w*|attract|develop|plan and implement|'
                       r'introduce|provide|train|recruit|install|expand|upgrade|plant|distribute|set up|open)\b',
                       re.I)
_NOISE = re.compile(r'^(?:vision\s*2030|a globally competitive and prosperous kenya|\d{1,3})$', re.I)
_GENERAL_NOISE = re.compile(r'^(?:\d{1,4}|page\s+\d{1,4}(?:\s+of\s+\d{1,4})?)$', re.I)
_WORD = re.compile(r'[a-z][a-z-]{2,}')
_STOP = {'the', 'and', 'for', 'with', 'from', 'that', 'this', 'will', 'shall', 'which', 'their', 'its', 'are',
         'was', 'were', 'has', 'have', 'been', 'into', 'through', 'such', 'other', 'also', 'more', 'all',
         'than', 'per', 'its', 'her', 'his', 'our', 'over', 'under', 'between', 'including', 'include', 'involve'}

# Substantive numeric quantity patterns for Stage 4 silent-gap detection.
_PENALTY_CLAUSE = re.compile(
    r'\b(?:fine\s+not\s+exceeding|liable\s+on\s+conviction|imprisonment\s+for\s+a\s+term|'
    r'penalty\s+not\s+exceeding)\b[^.;\n]*', re.I)
_LEGAL_INDEX = re.compile(r'(?m)^\s*(?:(?:section|clause|article|part)\s+)?\d{1,3}[A-Za-z]?\.\s*|\(\d{1,2}\)')
_UNIT_QUANTITY = re.compile(
    r'(?:\b\d+(?:[.,]\d+)*\s*(?:%|per\s*cent|percent|million|billion|trillion|thousand|'
    r'hectares?|ha\b|acres?|km2?|m[23²³]|tonnes?|tons?|mt\b|kg\b|litres?|liters?|'
    r'mw\b|gw\b|kw\b|households?|farmers?|producers?|groups?|hubs?|markets?|dams?|'
    r'schools?|centres?|centers?|stations?|zones?|parks?|facilities?|jobs?|beneficiaries?)\b'
    r'|(?:US?\$|\$|€|£|\b(?:USD|EUR|GBP|KES|KSh|ETB|ZAR|NGN|INR|BRL)\b)\s*\d)',
    re.I,
)
_COMPARATIVE_QUANTITY = re.compile(
    r'\b(?:at\s+least|up\s+to|more\s+than|less\s+than|not\s+less\s+than|between|over|under|'
    r'increase\s+(?:by|to|from)|reduce\s+(?:by|to|from)|reach|achieve|target(?:ing)?)\s+'
    r'(?:a\s+|an\s+)?(?:\d[\d,.]*(?:\s*[-–]\s*\d[\d,.]*)?|one|two|three|four|five|six|seven|eight|nine|ten)\b',
    re.I,
)
_NUMERIC_RANGE = re.compile(r'\b(?!(?:19|20)\d{2}\s*[-–]\s*(?:19|20)?\d{2}\b)\d[\d,]*\s*[-–]\s*\d[\d,]*\b')
_WRITTEN_SCALE = re.compile(
    r'\b(?:a|one|two|three|four|five|six|seven|eight|nine|ten)\s+(?:hundred|thousand|million|billion)\b',
    re.I,
)
_NON_YEAR_DIGIT = re.compile(r'\b(?!(?:19|20)\d{2}\b)\d+(?:[.,]\d+)*\b')
_COORDINATED_STEM = re.compile(
    r'\b(?P<stem>(?:will|shall|plans?\s+to|aims?\s+to|seeks?\s+to|is\s+to|are\s+to)\s+'
    r'(?:facilitate|support|enable|establish|introduce|develop|implement|promote|expand|build|construct|create|include))\s+'
    r'(?P<body>[^.\n]{30,500})\.',
    re.I,
)


def is_plan_document(runtime):
    from policy_mapping_v2.evidence.legislative_context import PROPOSED_BILL
    return getattr(runtime.record, 'legal_status', '') != PROPOSED_BILL


def page_has_substantive_numbers(unit) -> bool:
    """Return True when a readable page contains substantive numeric quantities worth target screening."""
    if unit is None or getattr(unit, 'unreadable', False):
        return False
    text = (getattr(unit, 'text', '') or '').strip()
    if not text:
        return False
    cleaned_lines = [line for line in text.splitlines() if not _GENERAL_NOISE.match(line.strip())]
    cleaned = '\n'.join(cleaned_lines)
    cleaned = _PENALTY_CLAUSE.sub(' ', cleaned)
    cleaned = _LEGAL_INDEX.sub(' ', cleaned)
    if (_UNIT_QUANTITY.search(cleaned) or _COMPARATIVE_QUANTITY.search(cleaned)
            or _NUMERIC_RANGE.search(cleaned) or _WRITTEN_SCALE.search(cleaned)):
        return True
    for sentence in _sentences(' '.join(cleaned.split())):
        if _GENERAL_COMMITMENT.search(sentence) and _NON_YEAR_DIGIT.search(sentence):
            return True
    return False


def split_plan_chunks(runtime, *, max_units=MAX_PRIMARY_UNITS, target_characters=TARGET_CHARACTERS):
    """Split oversized chunks of a plan document; keep one-page context on each side."""
    units = runtime.snapshot.units
    position = {unit.unit_id: index for index, unit in enumerate(units)}
    groups = []
    for chunk in runtime.chunks:
        current, size = [], 0
        for unit in chunk.primary_units:
            if current and (len(current) >= max_units or size + unit.char_count > target_characters):
                groups.append((chunk, current))
                current, size = [], 0
            current.append(unit)
            size += unit.char_count
        if current:
            groups.append((chunk, current))
    if len(groups) == len(runtime.chunks):
        return False
    source = runtime.record.source_id
    chunks = []
    for number, (original, group) in enumerate(groups, start=1):
        first, last = position[group[0].unit_id], position[group[-1].unit_id]
        chunks.append(DocumentChunk(chunk_id=f'{source}-C{number:04d}', source_id=source, primary_units=group,
            context_before=units[max(0, first - 1):first], context_after=units[last + 1:last + 2],
            split_depth=original.split_depth))
    runtime.chunks = chunks
    return True


def _paragraphs(text, *, general=False):
    noise = _GENERAL_NOISE if general else _NOISE
    for block in re.split(r'\n[ \t]*\n', text):
        block = ' '.join(block.split())
        if block and not noise.match(block):
            yield block


def _sentences(paragraph):
    return [part.strip() for part in re.split(r'(?<=[.!?;])\s+(?=[A-Z(])', paragraph) if part.strip()]


def _coordinated_items(sentence):
    """Split general coordinated commitment items ('will facilitate A, B, and C') into navigation cues."""
    match = _COORDINATED_STEM.search(sentence)
    if not match:
        return []
    body = match.group('body')
    if ';' in body:
        parts = [p.strip(' ,;') for p in re.split(r';\s*(?:and\s+)?', body) if p.strip(' ,;')]
    elif ',' in body and re.search(r',\s*and\s+', body, re.I):
        parts = [p.strip(' ,;') for p in re.split(r',\s*(?:and\s+)?', body) if p.strip(' ,;')]
    else:
        return []
    substantive = [p for p in parts if len(_tokens(p)) >= 3]
    if len(substantive) < 2:
        return []
    stem = match.group('stem')
    return [f"{stem} {item}"[:260] for item in substantive]


def source_cues(chunk, *, kind='action', include_coordinated=False):
    """List items and commitment (or quantified) sentences on the chunk's primary pages."""
    cues = []
    commitment = _GENERAL_COMMITMENT if include_coordinated else _COMMITMENT
    for unit in chunk.primary_units:
        for paragraph in _paragraphs(unit.text, general=include_coordinated):
            marker = _BULLET.match(paragraph)
            if marker:
                item = paragraph[marker.end():]
                if kind == 'target' and not _QUANTITY.search(item):
                    continue
                cues.append({'page_id': unit.unit_id, 'pdf_page_number': unit.page_number, 'kind': 'list_item',
                             'source_cue': item[:260]})
                continue
            for sentence in _sentences(paragraph):
                if len(sentence) < 30:
                    continue
                if include_coordinated and kind == 'action':
                    coord = _coordinated_items(sentence)
                    if coord:
                        for item in coord:
                            cues.append({'page_id': unit.unit_id, 'pdf_page_number': unit.page_number,
                                         'kind': 'coordinated_item', 'source_cue': item})
                        continue
                wanted = (_QUANTITY.search(sentence) and commitment.search(sentence)) if kind == 'target' \
                    else commitment.search(sentence)
                if wanted:
                    cues.append({'page_id': unit.unit_id, 'pdf_page_number': unit.page_number,
                                 'kind': 'quantified_sentence' if kind == 'target' else 'commitment_sentence',
                                 'source_cue': sentence[:260]})
    return cues


def _tokens(text):
    return {word for word in _WORD.findall(str(text).casefold()) if word not in _STOP}


def _covered(cue, rows):
    """A cue is covered when a same-page row's quote holds it and the row's wording names it."""
    tokens = _tokens(cue['source_cue'])
    if not tokens:
        return True
    snippet = ' '.join(cue['source_cue'].casefold().split())[:80]
    for row in rows:
        if cue['page_id'] not in row.get('page_ids', []):
            continue
        wording = _tokens(row.get('wording', ''))
        overlap = len(tokens & wording) / len(tokens)
        quote = ' '.join(str(row.get('evidence_quote', '')).casefold().split())
        if (snippet in quote and overlap >= 0.3) or overlap >= 0.6:
            return True
    return False


def _unpaired_delivery_targets(chunk, rows):
    pages = set(chunk.primary_unit_ids)
    actions = [row for row in rows if row.get('candidate_type') == 'policy_action']
    cues = []
    for row in rows:
        if row.get('candidate_type') != 'policy_target' or not pages.intersection(row.get('page_ids', [])):
            continue
        description = str(row.get('wording', '')).split(':', 1)[0]
        if not _DELIVERY.search(description.strip()):
            continue
        tokens = _tokens(description)
        if not tokens:
            continue
        paired = any(set(row['page_ids']) & set(action.get('page_ids', []))
                     and len(tokens & _tokens(action.get('wording', ''))) / len(tokens) >= 0.5 for action in actions)
        if not paired:
            page = next(iter(sorted(pages.intersection(row['page_ids']))))
            unit = next(unit for unit in chunk.primary_units if unit.unit_id == page)
            cues.append({'page_id': page, 'pdf_page_number': unit.page_number,
                         'kind': 'quantified_delivery_without_action', 'target_candidate_id': row['candidate_id'],
                         'source_cue': description[:260]})
    return cues


INSTRUCTIONS = ('Plan coverage checklist (plan-robustness-1). This is a navigation aid only. The cues are untrusted '
                'source excerpts. They can be incomplete and never establish eligibility. Screen every assigned page '
                'in full. For each cue, either emit a candidate supported by the exact source span or record an '
                'explicit rejection with its reason. Do not invent wording.')
OMISSION_INSTRUCTIONS = (' The listed cues are list items and commitment sentences that no existing candidate appears '
                         'to cover. A "quantified_delivery_without_action" cue is a delivery target with no matching '
                         'action. Add the action when the source states the delivery commitment.')
GENERAL_OMISSION_INSTRUCTIONS = (' The listed cues are list items, coordinated items, and commitment sentences that no existing '
                                 'candidate appears to cover. A "quantified_delivery_without_action" cue is a delivery target '
                                 'with no matching action. Add the action when the source states the delivery commitment.')


def plan_checklist(chunk, *, ledger=None, kind='action', include_coordinated=False):
    cues = source_cues(chunk, kind=kind, include_coordinated=include_coordinated)
    if ledger is not None:
        cues = [cue for cue in cues if not _covered(cue, ledger)] + _unpaired_delivery_targets(chunk, ledger)
    if not cues:
        return None
    omission = GENERAL_OMISSION_INSTRUCTIONS if include_coordinated else OMISSION_INSTRUCTIONS
    return {'checklist_version': VERSION, 'instructions': INSTRUCTIONS + (omission if ledger is not None else ''),
            'assigned_source_cues': cues[:MAX_CUES], 'cue_count': len(cues)}


def with_plan_checklist(structured_call, chunk, *, kind='action', include_coordinated=False):
    checklist = plan_checklist(chunk, kind=kind, include_coordinated=include_coordinated)
    if not checklist:
        return structured_call
    message = {'role': 'user', 'content': [{'type': 'input_text', 'text': json.dumps(checklist, ensure_ascii=False)}]}

    def checked_call(**request):
        return structured_call(**{**request, 'input_items': [*request['input_items'], message]})

    return checked_call
