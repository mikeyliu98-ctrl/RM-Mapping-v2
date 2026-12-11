"""Coverage aids for plan documents (plan-robustness-1).

In the Kenya Vision 2030 runs, Agent 1's output for the same six-page chunk ranged from 16 to 66
candidates, and whole flagship lists were skipped without a candidate or a rejection. Three general
mechanisms address this:

* ``split_plan_chunks``: smaller chunks for non-legislative documents (at most 3 pages and
  12,000 characters), so dense pages get the model's full attention.
* ``with_plan_checklist``: Agents 1 and 2 receive a navigation list of the list items and commitment
  sentences on their pages. This mirrors the legislative discovery checklist.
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
_QUANTITY = re.compile(r'(?:\d|\b(?:a|one|two|three|four|five|six|seven|eight|nine|ten) '
                       r'(?:hundred|thousand|million|billion)\b|\bhalf\b|\bdouble\b)', re.I)
_DELIVERY = re.compile(r'^(?:build|construct|establish|create|rehabilitat\w*|attract|develop|plan and implement|'
                       r'introduce|provide|train|recruit|install|expand|upgrade|plant|distribute|set up|open)\b',
                       re.I)
_NOISE = re.compile(r'^(?:vision\s*2030|a globally competitive and prosperous kenya|\d{1,3})$', re.I)
_WORD = re.compile(r'[a-z][a-z-]{2,}')
_STOP = {'the', 'and', 'for', 'with', 'from', 'that', 'this', 'will', 'shall', 'which', 'their', 'its', 'are',
         'was', 'were', 'has', 'have', 'been', 'into', 'through', 'such', 'other', 'also', 'more', 'all',
         'than', 'per', 'its', 'her', 'his', 'our', 'over', 'under', 'between', 'including', 'include', 'involve'}


def is_plan_document(runtime):
    from policy_mapping_v2.evidence.legislative_context import PROPOSED_BILL
    return getattr(runtime.record, 'legal_status', '') != PROPOSED_BILL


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


def _paragraphs(text):
    for block in re.split(r'\n[ \t]*\n', text):
        block = ' '.join(block.split())
        if block and not _NOISE.match(block):
            yield block


def _sentences(paragraph):
    return [part.strip() for part in re.split(r'(?<=[.!?;])\s+(?=[A-Z(])', paragraph) if part.strip()]


def source_cues(chunk, *, kind='action'):
    """List items and commitment (or quantified) sentences on the chunk's primary pages."""
    cues = []
    for unit in chunk.primary_units:
        for paragraph in _paragraphs(unit.text):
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
                wanted = (_QUANTITY.search(sentence) and _COMMITMENT.search(sentence)) if kind == 'target' \
                    else _COMMITMENT.search(sentence)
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


def plan_checklist(chunk, *, ledger=None, kind='action'):
    cues = source_cues(chunk, kind=kind)
    if ledger is not None:
        cues = [cue for cue in cues if not _covered(cue, ledger)] + _unpaired_delivery_targets(chunk, ledger)
    if not cues:
        return None
    return {'checklist_version': VERSION, 'instructions': INSTRUCTIONS + (OMISSION_INSTRUCTIONS if ledger is not None else ''),
            'assigned_source_cues': cues[:MAX_CUES], 'cue_count': len(cues)}


def with_plan_checklist(structured_call, chunk, *, kind='action'):
    checklist = plan_checklist(chunk, kind=kind)
    if not checklist:
        return structured_call
    message = {'role': 'user', 'content': [{'type': 'input_text', 'text': json.dumps(checklist, ensure_ascii=False)}]}

    def checked_call(**request):
        return structured_call(**{**request, 'input_items': [*request['input_items'], message]})

    return checked_call
