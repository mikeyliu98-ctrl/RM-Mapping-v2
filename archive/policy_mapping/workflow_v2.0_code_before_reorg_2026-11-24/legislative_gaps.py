"""Find numbered Bill measures that warrant a focused second look at the source image."""

import re

from .legislative_context import _CLAUSE, _layout, _native_pages
from .table_routing import tables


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


def quote_matches_cue(name, quote):
    return re.search(r'\b' + RULES[name][0] + r'\b', _normalize_source(quote)) is not None


def gaps_by_page(runtime, actions, owners):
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
    return gaps
