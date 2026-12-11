"""Find numbered Bill measures that warrant a focused second look at the source image.

With ``lettered`` (recall-balance profile), every uncovered item of a function or
power list is also a cue. A cue selects review work; it never creates a candidate.
"""

import re

from policy_mapping_v2.evidence.legislative_context import (
    _CLAUSE,
    _PARAGRAPH,
    _STEM_NUMBER,
    _layout,
    _native_pages,
    _spaced,
)
from policy_mapping_v2.evidence.table_routing import tables


# Text matches select review work. Only the independently audited image can
# establish the provision or ground a new candidate.
RULES = {
    'facilities_and_systems': (
        r'establish.{0,24}facilities.{0,22}systems',
        r'(?:establish|create|set up).{0,60}facilities.{0,35}systems'),
    'inspection_samples_for_analysis': (
        r'inspector may submit.{0,160}designated laboratory for analysis',
        r'(?:submit|refer|send).{0,120}(?:sample|seized).{0,100}(?:analy[sz]|laborator)'),
    'laboratory_analysis_certificate': (
        r'analy[sz]e the sample.{0,60}issue a cert\s*ificate of analysis',
        r'(?:analy[sz]|sample).{0,120}certificat'),
    'cancel_animal_identification_registration': (
        r'cancel the registration.{0,50}animal identification',
        r'(?:cancel|revok).{0,75}(?:animal identification|identification registration)'),
    'assign_registered_animal_identification': (
        r'ownership.{0,160}right to use.{0,115}may be assigned',
        r'(?:assign|transfer).{0,110}(?:animal identification|right to use)'),
    'approve_feed_and_assign_serial_number': (
        r'declare.{0,60}feed.{0,160}assign a serial number',
        r'(?:approv|declar).{0,150}serial number|serial number.{0,150}(?:approv|declar)'),
}


def _normalize_source(source):
    return ' '.join(re.findall(r'[a-z0-9]+', source.casefold()))


# Recall-balance fix 5 & general-v1: every lettered/numbered item of an institution's
# function, duty, power or regulation-making list is a separately assessable measure.
# Only an uncovered item becomes a cue.
LETTERED_PREFIX = 'lettered:'
_LIST_STEM = re.compile('(?:' + _spaced('functions of the') + r'[^\n;]{0,90}?(?:' + _spaced('shall be') + '|'
                        + _spaced('shall include') + ')|' + _spaced('shall have powers to') + '|'
                        + _spaced('shall have power to') + ')', re.I)
_GENERAL_LIST_STEM = re.compile(
    r'(?:(?:' + _spaced('functions') + '|' + _spaced('duties') + '|' + _spaced('powers') + '|'
    + _spaced('responsibilities') + '|' + _spaced('mandate') + '|' + _spaced('objects')
    + r')\s+' + _spaced('of the') + r'[^\n;]{0,120}?(?:' + _spaced('shall be') + '|'
    + _spaced('shall include') + '|' + _spaced('are to') + '|' + _spaced('include') + r')'
    + '|' + _spaced('shall have') + r'(?:\s+' + _spaced('the') + r')?\s+' + _spaced('powers') + r'?\s+' + _spaced('to')
    + '|' + _spaced('shall have') + r'(?:\s+' + _spaced('the') + r')?\s+' + _spaced('power') + r'\s+' + _spaced('to')
    + '|' + _spaced('is empowered to')
    + '|' + _spaced('may make regulations') + r'[^\n;]{0,120}?(?:' + _spaced('for') + '|'
    + _spaced('respecting') + '|' + _spaced('providing for') + '|' + _spaced('prescribing') + '|'
    + _spaced('regarding') + r')'
    + '|' + _spaced('regulations') + r'[^\n;]{0,60}?' + _spaced('may provide for') + ')',
    re.I,
)
_GENERAL_LIST_ITEM = re.compile(r'(?m)^[ \t]*\(\s*([a-z]{1,2}|i{1,3}|iv|vi{0,3}|ix|x)\s*\)\s+')
_COVERED = 0.6


def _tokens(text):
    return set(re.findall(r'[a-z]{3,}', text.casefold()))


def quote_matches_cue(name, quote, cue=None):
    if name.startswith(LETTERED_PREFIX):
        item = _tokens((cue or {}).get('source_hint', ''))
        return bool(item) and len(item & _tokens(quote)) / len(item) >= _COVERED
    if name not in RULES:
        return False
    return re.search(r'\b' + RULES[name][0] + r'\b', _normalize_source(quote)) is not None


def _lettered_items(native, first, stop, *, general_lists=False):
    """Yield (page index, section label, letter, item text) for function, power and regulation lists.

    A list opens at a function/power/regulation stem and closes at the next numbered
    section, so a list that continues onto the next page keeps its section.
    """
    stem_re = _GENERAL_LIST_STEM if general_lists else _LIST_STEM
    item_re = _GENERAL_LIST_ITEM if general_lists else _PARAGRAPH
    active = None
    for index in range(first, stop):
        text = native[index]
        events = sorted([(m.start(), 'stem', m) for m in stem_re.finditer(text)]
                        + [(m.start(), 'clause', m) for m in _CLAUSE.finditer(text)], key=lambda e: e[0])

        def state_at(position):
            prior = [event for event in events if event[0] < position]
            if not prior:
                return active
            at, kind, _ = prior[-1]
            if kind == 'clause':
                return None
            number = _STEM_NUMBER.search(text[max(0, at - 24):at])
            clause = next((match[1] for _, k, match in reversed(prior) if k == 'clause'), None)
            return re.sub(r'\s', '', number[1]) if number else clause or active or '?'

        items = list(item_re.finditer(text))
        for n, item in enumerate(items):
            section = state_at(item.start())
            if section is None:
                continue
            following = [e[0] for e in events if e[0] > item.start()]
            end = min([items[n + 1].start() if n + 1 < len(items) else len(text), *following])
            yield index, section, item[1], ' '.join(text[item.end():end].split())[:300]
        active = state_at(len(text) + 1)


def _lettered_gaps(runtime, native, first, stop, owners, by_page, *, general_lists=False):
    from policy_mapping_v2.matching.recall_balance import ADMINISTRATIVE

    gaps = {}
    units = runtime.snapshot.units
    for index, section, letter, text in _lettered_items(native, first, stop, general_lists=general_lists):
        unit = units[index]
        if (unit.unit_id not in owners or unit.unreadable or len(_tokens(text)) < 3
                or ADMINISTRATIVE.search(text)):
            continue
        cue = {'source_hint': text, 'preceding_printed_heading': None,
               'lettered_item': f'{section}({letter})'}
        nearby = [item for page in units[max(first, index - 1):index + 2]
                  for item in by_page.get(page.unit_id, [])]
        if any(quote_matches_cue(LETTERED_PREFIX, item.evidence_quote, cue) for item in nearby):
            continue
        page = gaps.setdefault(unit.unit_id, {})
        name = f'{LETTERED_PREFIX}{section}({letter})'
        while name in page:  # Two unnumbered lists on one page.
            name += "'"
        page[name] = cue
    return gaps


def gaps_by_page(runtime, actions, owners, *, lettered=False, include_legacy_rules=True, general_lists=False):
    native = _native_pages(runtime)
    if not native:
        return {}
    first, memorandum = _layout(runtime, native)
    if first is None:
        return {}
    by_page = {}
    for item in actions:
        for page in item.source_unit_ids:
            by_page.setdefault(page, []).append(item)
    gaps = {}
    if include_legacy_rules:
        preceding_section = None
        for index in range(first, len(native) if memorandum is None else memorandum):
            unit = runtime.snapshot.units[index]
            previous = preceding_section
            if headings := list(_CLAUSE.finditer(native[index])):
                preceding_section = {'pdf_page': unit.page_number, 'section': headings[-1][1]}
            if unit.unit_id not in owners or unit.unreadable or unit.metadata.get('table_image_primary') or tables(unit.metadata):
                continue
            # Keep the native and frozen OCR separate so a hit cannot span the two versions.
            sources = [_normalize_source(source) for source in (native[index], unit.text)]
            existing = by_page.get(unit.unit_id, [])
            for name, (cue, coverage) in RULES.items():
                hit = next((match for source in sources if (match := re.search(r'\b' + cue + r'\b', source))), None)
                if hit and not any(re.search(coverage, item.policy_action, re.I)
                                   and quote_matches_cue(name, item.evidence_quote) for item in existing):
                    gaps.setdefault(unit.unit_id, {})[name] = {'source_hint': hit[0],
                        'preceding_printed_heading': previous if previous and unit.page_number - previous['pdf_page'] <= 2 else None}
    if lettered or general_lists:
        stop = len(native) if memorandum is None else memorandum
        for page_id, cues in _lettered_gaps(runtime, native, first, stop, owners, by_page,
                                            general_lists=general_lists).items():
            gaps.setdefault(page_id, {}).update(cues)
    return gaps
