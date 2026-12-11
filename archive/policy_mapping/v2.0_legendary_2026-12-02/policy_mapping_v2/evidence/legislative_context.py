"""Bind proposed legislative text, clauses and definitions to their source PDF."""

import json
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path
import re

from policy_mapping_v2.evidence.prose_evidence import unique_source_span
from policy_mapping_v2.workflow.storage import file_digest
from policy_mapping_v2.evidence.table_routing import visual_proof


PROPOSED_BILL = 'Published Bill · enactment and commencement unverified'
DRAFT_POLICY = 'Draft policy document · adoption and implementation unverified'
EXPLANATORY = 'explanatory_memorandum'
SOURCE_NOTE = 'The source is a published Bill. Enactment and commencement are unverified.'
CONTEXT_VERSION = 5
_CONTEXT_KEY = 'legislative_candidate_contexts'
OCR_PROSE_KEY = 'verified_lettered_prose_quotes'
_BASE_CONTEXT_INSTRUCTIONS = (
    'The original operative provision controls its clause number and wording; a memorandum summary '
    'cannot override it. Act-wide governing principles are supplied as source context, not as proof '
    'that every desired outcome is achieved by every subsidiary function. Same-section functions '
    'are RELATED evidence: do not silently borrow a sibling commitment as the candidate outcome. '
    'Use an outcome from context only when its scope actually governs this measure. Read the '
    'institution identity, complete supplied provision and explicit cross-references together. '
)
_TRUNCATION_RULE = 'Truncated excerpts do not establish that omitted qualifications or duties are absent.'
LEGACY_CONTEXT_INSTRUCTIONS = _BASE_CONTEXT_INSTRUCTIONS + _TRUNCATION_RULE
CONTEXT_INSTRUCTIONS = _BASE_CONTEXT_INSTRUCTIONS + (
    'When operative_mechanisms is present, test the nominated pathway against the exact activity '
    'and its linked excerpts. These source selection cues are not a decision. An explicitly condition-bound '
    'licence can implement input standards; verify the condition actually applies to the cited activity. '
    'A specialized technical duty can implement the institution\'s verified genetics mandate. '
    'Read training-centre standards with the power they expressly govern, and licence procedures '
    'with their related authorization. Preserve each activity and any discretionary wording. '
    'A context-only association does not verify a locator or supplement the candidate quote. '
    'Do not infer a later measured result or assume every board function implements that mandate. '
) + _TRUNCATION_RULE
_INTRODUCTION = re.compile(r'bill\s+for\s+introduction\s+into\b', re.I)
_BILL = re.compile(r'\bbill\b', re.I)
_DRAFT = re.compile(
    r'^(?:draft(?:\b.*\b(?:bill|strategy|plan|policy|regulation[s]?|programme|framework))?'
    r'|(?:public |stakeholder )?consultation draft|.+\(draft\))\s*$', re.I)
_CLAUSE = re.compile(r'^[ \t]*(\d{1,3})[ \t]*\.[ \t]+(?:\([ \t]*[A-Za-z0-9]|[A-Za-z0-9])', re.M)
_SUBSECTION = re.compile(r'^[ \t]*(?:\d{1,3}[ \t]*\.[ \t]*)?\([ \t]*(\d{1,2})[ \t]*\)[ \t]*', re.M)
_PARAGRAPH = re.compile(r'^[ \t]*\([ \t]*([a-z]{1,2})[ \t]*\)[ \t]*', re.M)
_DEFINITION = re.compile(r'^[ \t]*[“\"]([^”\"\n]{3,100})[”\"]\s+means\s+([^;]{4,380});', re.M)
_INSTITUTION_DEFINITION = re.compile(
    r'^[ \t]*([A-Z][A-Za-z]+)\s+means\s+(the\s+[^;]{4,280}?\s+established\s+under\s+section\s+\d+);', re.M)


@lru_cache(maxsize=4)
def _read_pdf(path, checksum, total_pages):
    """Bounded, content-keyed cache; the caller verifies file bytes before reuse."""
    import pymupdf
    with pymupdf.open(path) as pdf:
        if len(pdf) != total_pages:
            raise ValueError('Legislative source page inventory differs from the original PDF')
        raw, body = [], []
        for page in pdf:
            raw.append(page.get_text())
            blocks = page.get_text('blocks')
            kept = []
            for block in blocks:
                if len(block) < 5 or not isinstance(block[4], str):
                    continue
                x0, y0, x1, y1, text = block[:5]
                # Marginal headings occupy a narrow right-hand strip beside body
                # paragraphs. Do not remove an ordinary right column or a clause.
                margin = (x0 >= page.rect.width * .70 and x1-x0 <= page.rect.width * .25
                          and len(text) < 220 and not _CLAUSE.search(text)
                          and any(b[0] < page.rect.width * .50 and b[2] < page.rect.width * .78
                                  and min(b[3], y1) > max(b[1], y0) for b in blocks if len(b) >= 5))
                lines = [line.strip() for line in text.splitlines() if line.strip()]
                running = (y1 < page.rect.height * .10 and lines and not _CLAUSE.search(text)
                           and all(re.fullmatch(r'[\d\s\W]+', line) or
                                   re.search(r'\b(?:Bill|Act|Regulations)\b.{0,30}\d{4}', line)
                                   for line in lines))
                if not margin and not running:
                    kept.append(text)
            body.append('\n'.join(kept))
        return tuple(raw), tuple(body)


def _source_pages(runtime):
    """Check the source once and return both native views of the same PDF."""
    path = Path(runtime.snapshot.authoritative_pdf_path)
    if path.suffix.casefold() != '.pdf' or not path.is_file():
        return (), ()
    checksum = file_digest(path)
    if checksum != runtime.record.authoritative_pdf_sha256:
        raise ValueError('Original PDF changed before legislative context verification')
    return _read_pdf(str(path.resolve()), checksum, runtime.snapshot.total_pdf_pages)


def _native_pages(runtime, *, cover_only=False):
    raw, _ = _source_pages(runtime)
    return list(raw[:1] if cover_only else raw)


def _excerpt(runtime, pages, start_page, start, end_page, end, *, role, limit):
    """Keep text page-bound and mark any payload truncation explicitly."""
    excerpts, remaining, full_size = [], limit, 0
    for index in range(start_page, end_page + 1):
        text = pages[index][start if index == start_page else 0:end if index == end_page else None]
        full_size += len(text)
        if remaining > 0 and text:
            value = text[:remaining]
            excerpts.append({'page_id': runtime.snapshot.units[index].unit_id,
                             'pdf_page': index + 1, 'text': value})
            remaining -= len(value)
    return {'role': role, 'source_pdf_sha256': runtime.record.authoritative_pdf_sha256,
            'excerpts': excerpts, 'full_character_count': full_size,
            'truncated': full_size > limit}


def _section_index(pages, first, stop):
    entries = [(i, marker) for i in range(first, stop) for marker in _CLAUSE.finditer(pages[i])]
    return [(i, marker, entries[n+1] if n+1 < len(entries) else (stop-1, None))
            for n, (i, marker) in enumerate(entries)]


def _governing_intro(pages, section, index, offset):
    first, marker, (last, following) = section
    parts = [pages[i][marker.start() if i == first else 0:
                      following.start() if i == last and following else None]
             for i in range(first, last+1)]
    at = sum(len(parts[i-first])+1 for i in range(first, index))
    at += offset - (marker.start() if index == first else 0)
    whole = '\n'.join(parts)
    subs = _local_subsections(whole, len(whole))
    prior = [m for m in subs if m.start() <= at+2]
    start = prior[-1].start() if prior else 0
    end = next((m.start() for m in subs if m.start() > max(start, at+2)), len(whole))
    paragraph = _PARAGRAPH.search(whole, start, end)
    return whole[start:paragraph.start() if paragraph else max(start, at)]


def _controlling_provisions(runtime, pages, sections):
    governing = []
    # Only explicitly Act-wide principles/purposes qualify for this selection.
    for pi, pm, (pe, pn) in sections:
        prefix = ' '.join(pages[pi][pm.start():pm.start()+220].split())
        if not re.search(r'\b(?:guiding principles|objects|purposes?)\s+of\s+(?:this|the)\s+Act\b', prefix, re.I):
            continue
        governing.append(_excerpt(runtime, pages, pi, pm.start(), pe,
            pn.start() if pn else len(pages[pe]), role='act_wide_principles_scope_must_be_checked', limit=1800))
        if len(governing) == 2:
            break
    return governing


def _institution_provisions(runtime, pages, sections_by_number, linked):
    identities = []
    for definition in linked:
        match = re.search(r'\bestablished\s+under\s+section\s+(\d+)\b', definition['text'], re.I)
        if not match:
            continue
        matching = sections_by_number.get(match[1], [])
        if len(matching) == 1:
            si, sm, (se, sn) = matching[0]
            identities.append(_excerpt(runtime, pages, si, sm.start(), se,
                sn.start() if sn else len(pages[se]), role='explicit_institution_definition_reference', limit=1000))
        if len(identities) == 2:
            break
    return identities


def _spaced(phrase):
    """Match a phrase whose letters OCR may have separated with spaces."""
    return r'\s*'.join(re.escape(char) for char in phrase.replace(' ', ''))


# "The functions of the <institution> shall be to —", tolerant of OCR spacing.
_FUNCTIONS_STEM = re.compile(_spaced('the functions of the') + r'[^\n;]{0,90}?'
                             + '(?:' + _spaced('shall be') + '|' + _spaced('shall include') + ')', re.I)
_STEM_NUMBER = re.compile(r'(\d(?:\s*\d){0,2})\s*\.\s*(?:\(\s*1\s*\)\s*)?$')
MANDATE_ROLE = 'institution_identity_and_lead_function'


def _governing_mandates(runtime, pages, first, sections):
    """Map each Part heading to its institution's identity and lead function.

    Recall-balance fix 3. A Part that establishes an institution and lists
    "The functions of the <institution> shall be to (a) ..." gives every
    substantive function of that institution the outcome its lead function
    states. Only the stem and paragraph (a) are bound, never sibling functions.
    The stem is searched inside the section text because OCR can break the
    printed section number that would otherwise start a new section.
    """
    mandates = {}
    for section in sections:
        start, marker, (end, end_marker) = section
        heading = _part_heading(runtime, pages, first, start)
        if not heading or heading['text'] in mandates:
            continue
        text = '\n'.join(pages[i][marker.start() if i == start else 0:
                                  end_marker.start() if i == end and end_marker else None]
                         for i in range(start, end + 1))
        stem = _FUNCTIONS_STEM.search(text)
        items = list(_PARAGRAPH.finditer(text, stem.end())) if stem else []
        if not items or items[0].start() - stem.end() > 300:
            continue
        number = _STEM_NUMBER.search(text[max(0, stem.start() - 24):stem.start()])
        clause = re.sub(r'\s', '', number[1]) if number else marker[1]
        lead_end = items[1].start() if len(items) > 1 else min(len(text), items[0].end() + 500)
        mandates[heading['text']] = {
            'role': MANDATE_ROLE, 'institution_heading': heading['text'], 'clause': f'{clause}({items[0][1]})',
            'page_id': runtime.snapshot.units[start].unit_id, 'pdf_page': start + 1,
            'source_pdf_sha256': runtime.record.authoritative_pdf_sha256,
            'text': ' '.join(text[stem.start():lead_end].split())[:700]}
    return mandates


def _mandate_applies(candidate):
    """Corporate, financial and staffing machinery never inherits a mandate."""
    from policy_mapping_v2.matching.recall_balance import ADMINISTRATIVE
    wording = getattr(candidate, 'policy_action', getattr(candidate, 'target_description', ''))
    return not ADMINISTRATIVE.search(f'{wording} {candidate.evidence_quote}')


def _part_heading(runtime, pages, first, index):
    """Return the nearest preceding, page-bound legislative part heading."""
    for page_index in range(index, first-1, -1):
        lines = pages[page_index].splitlines()
        for number in range(len(lines)-1, -1, -1):
            line = lines[number]
            compact = re.sub(r'[^a-z]', '', line.casefold())
            if re.match(r'^part[ivxlcdm]+', compact):
                values = [line]
                for following in lines[number+1:number+3]:
                    if _CLAUSE.match(following) or re.match(r'\s*\(', following):
                        break
                    values.append(following)
                return {'role': 'part_heading_identity_only', 'page_id': runtime.snapshot.units[page_index].unit_id,
                        'pdf_page': page_index+1, 'text': '\n'.join(values)[:500]}
    return None


def _letters(text):
    """Allow harmless OCR spaces in exact native source selection cues."""
    return re.sub(r'[^a-z]', '', text.casefold())


def _operative_mechanisms(context):
    """Select directly relevant, same-source passages for a bounded comparison."""
    activity = _letters(context['activity'])
    heading = context.get('institution_heading') or {}
    identity = _letters(heading.get('text', ''))
    related = context['related_provision']['excerpts']
    matches = []

    def find_paragraph(marker, condition):
        for excerpt in related:
            text = excerpt['text']
            markers = list(marker.finditer(text))
            for i, match in enumerate(markers):
                end = markers[i+1].start() if i+1 < len(markers) else len(text)
                # If OCR dropped the next subsection header, a later section
                # cannot supply this clause's governing condition.
                following = re.search(r'(?m)^\s*\d{1,3}\s*[.,]\s+\(', text[match.end():end])
                if following:
                    end = match.end() + following.start()
                passage = text[match.start():end].strip()
                if len(passage) <= 700 and condition(_letters(passage)):
                    return {**excerpt, 'text': passage}
        return None

    if ('animalgeneticresourcescentre' in identity
            and any(cue in activity for cue in ('genotyping', 'germplasm', 'reproductivetechnolog',
                    'animalbreedingprogrammes', 'inventoryofandmonitortrends',
                    'satellitecentresforvariouslivestockbreeds'))):
        mandate = find_paragraph(_PARAGRAPH, lambda s: 'conservationofanimalgeneticresources' in s)
        if mandate:
            matches.append({
                'kind': 'genetics_service_in_genetic_resources_mandate',
                'comparison_action_numbers': ['1A'],
                'excerpts': [mandate],
            })
    manufacture_feed = re.compile(r'manufactur(?:e|ing)(?:any|of)?animalfeed')
    if (any(licence in activity for licence in ('licence', 'license'))
            and manufacture_feed.search(activity)):
        condition = find_paragraph(
            _SUBSECTION, lambda s: 'requirements' in s and 'issue' in s
            and manufacture_feed.search(s) and any(k in s for k in ('licence', 'license')))
        rule = find_paragraph(
            _SUBSECTION, lambda s: 'exceptunder' in s and manufacture_feed.search(s)
            and any(k in s for k in ('licence', 'license')))
        if condition and rule:
            matches.append({
                'kind': 'conditional_livestock_input_licensing',
                'comparison_action_numbers': ['1J'],
                'excerpts': [condition, rule],
            })
    if 'livestock' in activity and 'trainingcentre' in activity and 'standards' in activity:
        standards = find_paragraph(
            _SUBSECTION, lambda s: 'prescribing' in s and 'trainingcentre' in s)
        power = find_paragraph(
            _SUBSECTION, lambda s: 'county' in s and 'mayestablish' in s
            and 'trainingcentre' in s and 'inaccordancewiththestandards' in s)
        if standards and power and standards != power:
            matches.append({
                'kind': 'county_livestock_training_under_linked_standards',
                'comparison_action_numbers': ['1J'],
                'excerpts': [standards, power],
            })
    if 'veterinaryvaccinesinstitute' in identity and 'vaccinesreserve' in activity:
        matches.append({
            'kind': 'veterinary_vaccine_reserve',
            'comparison_action_numbers': ['1C'],
            'excerpts': [{'page_id': heading['page_id'], 'pdf_page': heading['pdf_page'],
                          'text': heading['text']}],
        })
    return matches


def is_proposal(record):
    return getattr(record, 'legal_status', '') in {PROPOSED_BILL, DRAFT_POLICY}


def bind_legal_status(runtime, logger, *, include_drafts=False):
    """Only classify a Bill when the original cover identifies it as introduced text."""
    if not runtime.snapshot.units or getattr(runtime.record, 'legal_status', ''):
        return
    cover = runtime.snapshot.units[0]
    if cover.page_number != 1:
        return
    hint = '\n'.join([runtime.record.exact_uploaded_filename, *cover.text.splitlines()[:30]])
    could_be_bill = bool(_BILL.search(hint))
    could_be_draft = include_drafts and bool(re.search(r'\bdraft\b', hint, re.I))
    if not (could_be_bill or could_be_draft):
        return
    source = getattr(runtime.snapshot, 'authoritative_pdf_path', None)
    if not source or Path(source).suffix.casefold() != '.pdf' or not Path(source).is_file():
        return
    pages = _native_pages(runtime, cover_only=True)
    if not pages:
        return
    text = ' '.join(pages[0].split())
    match = _INTRODUCTION.search(text)
    draft_line = next((line.strip() for line in pages[0].splitlines()[:30]
                       if _DRAFT.fullmatch(line.strip())), '') if could_be_draft else ''
    if not match and not draft_line:
        return
    status = PROPOSED_BILL if match else DRAFT_POLICY
    excerpt = text[max(0, match.start()-42):match.end()+42] if match else draft_line
    runtime.record.official_status = 'Published legislative proposal' if match else 'Draft policy document'
    runtime.record.legal_status = status
    cover.metadata['verified_legal_status'] = status
    logger.log_event(pipeline_stage='source_metadata', event_type='SOURCE_LEGAL_STATUS_BOUND',
        status='RECORDED', source_id=runtime.record.source_id, page_ids=[cover.unit_id],
        summary=SOURCE_NOTE if match else 'The source cover explicitly identifies the document as a draft.',
        payload={'pdf_sha256': runtime.record.authoritative_pdf_sha256,
            'cover_excerpt': excerpt, 'legal_status': status})


def _layout(runtime, pages):
    """Index only the body and explanatory boundary, with page-bound headings."""
    units = runtime.snapshot.units
    first_body = next((i for i, text in enumerate(pages) if re.search(
        r'\b(?:AN\s+ACT\s+of\s+Parliament|(?:Be\s+it\s+)?enacted\s+by\s+the\s+Parliament)\b', text, re.I)), None)
    memorandum = next((i for i, text in enumerate(pages) if any(
        re.sub(r'[^a-z]', '', line.casefold()) == 'memorandumofobjectsandreasons'
        for line in text.splitlines()[:12])), None)
    if memorandum is not None:
        for unit in units[memorandum:]:
            unit.metadata['legislative_page_role'] = EXPLANATORY
    return first_body, memorandum


def _bound_paragraph(text, quote, verified_clause=None):
    from policy_mapping_v2.core.deterministic_validator import original_evidence_part
    quote = original_evidence_part(quote)
    span = unique_source_span(quote, text)
    structural = _recover_letter_l(text)
    if span is not None:
        start = text.find(span)
    else:
        if not verified_clause:
            return None
        clause_number = verified_clause.split('(')[0]
        clauses = [item for item in _CLAUSE.finditer(text) if item[1] == clause_number]
        if len(clauses) != 1:
            return None
        start = clauses[0].start()
        end = next((item.start() for item in _CLAUSE.finditer(text) if item.start() > start), len(text))
        scope = text[start:end]
        if subsection := re.match(r'\d+\((\d+)\)', verified_clause):
            markers = _local_subsections(scope, len(scope))
            matches = [item for item in markers if item[1] == subsection[1]]
            if len(matches) != 1:
                return None
            start += matches[0].start()
            scope = text[start:end]
            if next_subsection := next((item for item in markers if item.start() > matches[0].start()), None):
                end = start + next_subsection.start() - matches[0].start()
        if paragraph := re.search(r'\(([a-z]{1,2})\)$', verified_clause):
            matches = [item for item in _PARAGRAPH.finditer(structural, start, end) if item[1] == paragraph[1]]
            if len(matches) != 1:
                return None
            start = matches[0].start()
    subsections = _local_subsections(structural, start + 2)
    subsection_start = subsections[-1].start() if subsections else 0
    paragraphs = [item for item in _PARAGRAPH.finditer(structural, subsection_start) if item.start() <= start + 2]
    return start, paragraphs[-1] if paragraphs else None


def _recover_letter_l(text):
    """Read OCR (1) as (l) only between intact adjacent sibling markers."""
    markers = list(re.finditer(r'(?m)^[ \t]*(\d{1,3}\s*\.|\([ \t]*([a-z]{1,2}|\d{1,2})[ \t]*\))', text))
    offsets = [middle.start(2) for left, middle, right in zip(markers, markers[1:], markers[2:])
               if (left[2], middle[2], right[2]) == ('k', '1', 'm')]
    if not offsets:
        return text
    characters = list(text)
    for offset in offsets:
        characters[offset] = 'l'
    return ''.join(characters)


def _local_subsections(text, offset):
    """Exclude OCR's (1) when the apparent subsection is between (k) and (m)."""
    paragraphs = list(_PARAGRAPH.finditer(text))
    out = []
    for match in _SUBSECTION.finditer(text, 0, offset):
        if match[1] == "1" and not re.match(r'\s*\d+\s*\.', match[0]):
            before = next((p for p in reversed(paragraphs) if p.start() < match.start()), None)
            after = next((p for p in paragraphs if p.start() > match.start()), None)
            if before and after and (before[1], after[1]) == ("k", "m"):
                continue
        out.append(match)
    return out


def _locked_subsection_context(runtime, unit, candidate, sections, pages):
    """Select native context for a uniquely corroborated, already locked quote."""
    metadata = unit.metadata
    quote = candidate.evidence_quote
    activity = _letters(quote)
    if not ('trainingcentre' in activity or 'manufactureanimalfeed' in activity):
        return None
    if (metadata.get('pdf_sha256') != runtime.record.authoritative_pdf_sha256
            or str(metadata.get('authoritative_pdf_page')) != str(unit.page_number)
            or not metadata.get('content_page_sha256')):
        return None
    locked = unit.text.split('[Independently verified ', 1)[0]
    span = unique_source_span(quote, locked)
    if not span or not 100 <= len(activity) <= 700:
        return None
    start = locked.index(span)
    markers = [m for m in _SUBSECTION.finditer(locked) if m.start() < start + len(span)]
    owners = [m for m in markers if m.start() <= start + 3]
    if not owners:
        return None
    labels = [m[1] for m in markers if m.start() >= owners[-1].start()]
    if not 1 <= len(labels) <= 3:
        return None
    index = unit.page_number - 1
    page = pages[index]
    matches = []
    for section in sections:
        first, marker, (last, next_marker) = section
        if not first <= index <= last:
            continue
        lower = marker.start() if index == first else 0
        upper = next_marker.start() if index == last and next_marker else len(page)
        native = list(_SUBSECTION.finditer(page, lower, upper))
        for offset, beginning in enumerate(native):
            after = offset + len(labels)
            if [m[1] for m in native[offset:after]] != labels:
                continue
            end = native[after].start() if after < len(native) else upper
            window = _letters(page[beginning.start():end])
            if len(window) <= 780 and SequenceMatcher(None, activity, window, autojunk=False).ratio() >= .90:
                matches.append((section, labels[0]))
    return matches[0] if len(matches) == 1 else None


def bind_clause_context(runtime, candidates, logger, *, mechanism_review=True, governing_mandate=False):
    """Bind compact, verified operative context while labeling related evidence."""
    if runtime.record.legal_status != PROPOSED_BILL:
        return
    raw, pages = _source_pages(runtime)
    if not raw:
        return
    _bind_clause_context(runtime, candidates, logger, raw, pages, mechanism_review=mechanism_review,
                         governing_mandate=governing_mandate)


def _bind_clause_context(runtime, candidates, logger, raw, pages, *, mechanism_review=True,
                         governing_mandate=False):
    """Bind against the verified views already read by the caller."""
    first, memorandum = _layout(runtime, raw)
    if first is None:
        return
    stop = memorandum if memorandum is not None else len(pages)
    sections = _section_index(pages, first, stop)
    sections_by_number = {}
    for section in sections:
        sections_by_number.setdefault(section[1][1], []).append(section)
    units = runtime.snapshot.units
    # Refresh is authoritative. An unbindable candidate must not silently keep
    # an older, narrower context or an obsolete clause association.
    identities = {candidate.candidate_id for candidate in candidates}
    bindings_by_page = {}
    for unit in units:
        if stored := unit.metadata.get(_CONTEXT_KEY):
            bindings_by_page[unit.unit_id] = {
                key: value for key, value in json.loads(stored).items() if key not in identities}
    definitions = {}
    for i in range(first, min(first + 12, stop)):
        for match in [*_DEFINITION.finditer(pages[i]), *_INSTITUTION_DEFINITION.finditer(pages[i])]:
            term = ' '.join(match[1].split())
            definitions.setdefault(term, []).append({'term': term, 'text': ' '.join(match[0].split()),
                'page_id': units[i].unit_id, 'locator': units[i].locator})
    governing_provisions = _controlling_provisions(runtime, pages, sections)
    mandates = _governing_mandates(runtime, pages, first, sections) if governing_mandate else {}
    section_packages = {}

    def package(section, linked):
        if section not in section_packages:
            start, marker, (end, end_marker) = section
            section_packages[section] = (
                _excerpt(runtime, pages, start, marker.start(), end,
                    end_marker.start() if end_marker else len(pages[end]),
                    role='same_section_related_functions_not_automatic_outcomes', limit=3400),
                _part_heading(runtime, pages, first, start),
            )
        related, heading = section_packages[section]
        return {'related_provision': related, 'controlling_provisions': governing_provisions,
                'institution_provisions': _institution_provisions(runtime, pages, sections_by_number, linked),
                'institution_heading': heading,
                'interpretation_instructions': CONTEXT_INSTRUCTIONS if mechanism_review else LEGACY_CONTEXT_INSTRUCTIONS,
                'source_precedence': 'operative_text_controls_memorandum_clause_and_commitment'}

    for candidate in candidates:
        if (not candidate.source_unit_ids or
                getattr(candidate, 'source_id', runtime.record.source_id) != runtime.record.source_id or
                any(identity not in runtime.unit_lookup for identity in candidate.source_unit_ids)):
            continue
        owned = sorted((runtime.unit_lookup[identity] for identity in candidate.source_unit_ids),
                       key=lambda item: item.page_number)
        if any(not first <= item.page_number-1 < stop for item in owned):
            continue
        transcribed = None
        if visual_proof(candidate, runtime.unit_lookup, prose_only=True):
            proofs = [proof for item in owned for proof in json.loads(item.metadata.get('visual_evidence_proofs', '[]'))]
            clauses = {proof.get('printed_clause') for proof in proofs if proof['candidate_id'] == candidate.candidate_id}
            transcribed = next(iter(clauses)) if len(clauses) == 1 else None
        unit, location, checked_image = owned[0], None, False
        for item in owned:
            location = _bound_paragraph(pages[item.page_number-1], candidate.evidence_quote, transcribed)
            if location:
                unit = item
                break
        if not location and len(owned) == 1:
            proof = json.loads(unit.metadata.get(OCR_PROSE_KEY, '{}')).get(candidate.candidate_id, {})
            if (proof.get('evidence_quote') == candidate.evidence_quote
                    and proof.get('source_pdf_sha256') == runtime.record.authoritative_pdf_sha256
                    and proof.get('page_id') == unit.unit_id):
                location = _bound_paragraph(pages[unit.page_number-1], proof.get('native_quote', ''))
                checked_image = bool(location)
        if not location and len(owned) > 1 and all(
                b.page_number == a.page_number+1 for a, b in zip(owned, owned[1:])):
            combined = '\n'.join(pages[item.page_number-1] for item in owned)
            found = _bound_paragraph(combined, candidate.evidence_quote, transcribed)
            if found:
                offset, _ = found
                for item in owned:
                    length = len(pages[item.page_number-1]) + 1
                    if offset < length:
                        unit = item
                        paragraphs = [p for p in _PARAGRAPH.finditer(pages[item.page_number-1]) if p.start() <= offset+2]
                        location = offset, paragraphs[-1] if paragraphs else None
                        break
                    offset -= length
        if not location:
            linked_context = (_locked_subsection_context(runtime, unit, candidate, sections, pages)
                              if mechanism_review and len(owned) == 1 else None)
            if linked_context:
                section, subsection = linked_context
                context = {
                    'kind': 'legislative_clause', 'activity': candidate.evidence_quote,
                    'context_version': CONTEXT_VERSION, 'context_only': True,
                    'activity_binding': 'unique_locked_quote_with_native_subsection_correspondence',
                    'source_pdf_sha256': runtime.record.authoritative_pdf_sha256,
                    'legal_status': runtime.record.legal_status, 'page_id': unit.unit_id,
                    'evidence_page_ids': list(candidate.source_unit_ids),
                    'governing_page_id': units[section[0]].unit_id,
                    'related_clause': f'{section[1][1]}({subsection})',
                }
                context.update(package(section, []))
                hints = _operative_mechanisms(context)
                if hints:
                    context['operative_mechanisms'] = hints
                    context['comparison_action_numbers'] = sorted({
                        number for hint in hints for number in hint['comparison_action_numbers']})
                    bindings_by_page.setdefault(unit.unit_id, {})[candidate.candidate_id] = context
                    logger.log_event(pipeline_stage='workflow_evidence',
                        event_type='LEGISLATIVE_CONTEXT_BOUND', status='RECORDED',
                        source_id=candidate.source_id, candidate_ids=[candidate.candidate_id],
                        page_ids=list(candidate.source_unit_ids),
                        summary='Linked native governing context to the independently locked page quote.',
                        payload=context)
            continue
        index = unit.page_number-1
        text = pages[index]
        offset, paragraph = location
        preceding = [section for section in sections if (section[0], section[1].start()) <= (index, offset)]
        if not preceding:
            continue
        section = preceding[-1]
        clause_page, marker = section[:2]
        if clause_page == index and paragraph and paragraph.start() < marker.start():
            paragraph = None
        preceding_source = _recover_letter_l(pages[clause_page][marker.start():])
        subsections = _local_subsections(preceding_source, offset - marker.start() if clause_page == index else len(preceding_source))
        subsection = subsections[-1][1] if subsections else ''
        own_subsection = next((m for m in _local_subsections(text, len(text)) if m.start() <= offset < m.end()), None)
        if own_subsection:
            subsection = own_subsection[1]
        elif clause_page != index and (local := _local_subsections(text, offset)):
            subsection = local[-1][1]
        preamble = _governing_intro(pages, section, index, offset)
        governing_full = ' '.join(preamble.split())
        governing = governing_full[:1600]
        if not re.search(r'[A-Za-z]{2}', governing):
            governing = ''
        context_text = governing + ' ' + candidate.evidence_quote
        terms = {term for term in definitions if re.search(
            r'(?<!\w)' + r'\s*'.join(map(re.escape, term)) + r'(?!\w)',
            context_text, flags=re.I if term.islower() else 0)}
        # The institutional title in a continuing clause is contextual evidence.
        # Definitions elsewhere are linked only by an actual term in the evidence.
        linked = [definitions[term][0] for term in sorted(terms) if len(definitions[term]) == 1]
        context = {'kind': 'legislative_clause', 'activity': candidate.evidence_quote,
                   'context_version': CONTEXT_VERSION if mechanism_review else 2,
                   'source_pdf_sha256': runtime.record.authoritative_pdf_sha256,
                   'legal_status': runtime.record.legal_status, 'page_id': unit.unit_id,
                   'evidence_page_ids': list(candidate.source_unit_ids),
                   'governing_page_id': units[clause_page].unit_id, 'governing_text': governing,
                   'governing_text_truncated': len(governing_full) > len(governing),
                   'definitions': linked, 'clause': marker[1] + (f'({subsection})' if subsection else '')
                   + (f'({paragraph[1]})' if paragraph else '')}
        context.update(package(section, linked))
        if transcribed and context['clause'] != transcribed:
            continue
        mandate = mandates.get((context.get('institution_heading') or {}).get('text'))
        if mandate and _mandate_applies(candidate):
            context['governing_mandate'] = mandate
        native_quote = unique_source_span(candidate.evidence_quote, '\n'.join(
            pages[item.page_number-1] for item in owned))
        context['locator_verification'] = {
            'status': 'verified', 'method': ('native_exact_quote' if native_quote else
                'local_image_exact_quote' if checked_image else 'independent_visual_receipt'),
            'clause': context['clause'], 'printed_section_marker': marker[0],
            'source_pdf_sha256': runtime.record.authoritative_pdf_sha256,
            'evidence_page_ids': list(candidate.source_unit_ids),
            'governing_page_id': units[clause_page].unit_id}
        if mechanism_review and (native_quote or transcribed or checked_image):
            hints = _operative_mechanisms(context)
            if hints:
                context['operative_mechanisms'] = hints
                context['comparison_action_numbers'] = sorted({
                    number for hint in hints for number in hint['comparison_action_numbers']})
        owner_id = candidate.source_unit_ids[0]
        bindings_by_page.setdefault(owner_id, {})[candidate.candidate_id] = context
        logger.log_event(pipeline_stage='workflow_evidence', event_type='LEGISLATIVE_CONTEXT_BOUND',
            status='RECORDED', source_id=candidate.source_id, candidate_ids=[candidate.candidate_id],
            page_ids=list(candidate.source_unit_ids), summary='Bound source context, with governing and related provisions distinguished.', payload=context)
    for page_id, bindings in bindings_by_page.items():
        runtime.unit_lookup[page_id].metadata[_CONTEXT_KEY] = json.dumps(bindings, ensure_ascii=False)


def clause_contexts(runtime, candidates):
    result = {}
    bindings_by_page = {}
    for candidate in candidates:
        if (not candidate.source_unit_ids or
                any(identity not in runtime.unit_lookup for identity in candidate.source_unit_ids) or
                (getattr(candidate, 'source_id', None) is not None and
                 getattr(runtime.record, 'source_id', None) is not None and
                 candidate.source_id != runtime.record.source_id)):
            continue
        unit = runtime.unit_lookup[candidate.source_unit_ids[0]]
        if unit.unit_id not in bindings_by_page:
            bindings_by_page[unit.unit_id] = json.loads(unit.metadata.get(_CONTEXT_KEY, '{}'))
        data = bindings_by_page[unit.unit_id].get(candidate.candidate_id)
        if (data and data['activity'] == candidate.evidence_quote
                and data['page_id'] in candidate.source_unit_ids
                and data.get('evidence_page_ids', candidate.source_unit_ids) == candidate.source_unit_ids
                and data['source_pdf_sha256'] == runtime.record.authoritative_pdf_sha256):
            result[candidate.candidate_id] = data
            continue
        if (getattr(runtime.record, 'legal_status', '') != PROPOSED_BILL
                or unit.metadata.get('legislative_page_role') == EXPLANATORY):
            continue
        proofs = json.loads(unit.metadata.get('visual_evidence_proofs', '[]'))
        clause = next((proof.get('printed_clause') for proof in proofs if proof['candidate_id'] == candidate.candidate_id), None)
        if clause and visual_proof(candidate, runtime.unit_lookup, prose_only=True) is True:
            result[candidate.candidate_id] = {'kind': 'legislative_clause', 'activity': candidate.evidence_quote,
                'page_id': unit.unit_id, 'evidence_page_ids': candidate.source_unit_ids,
                'source_pdf_sha256': runtime.record.authoritative_pdf_sha256,
                'legal_status': runtime.record.legal_status, 'clause': clause, 'definitions': []}
    return result


def proposed_matches(mapping):
    extraction = mapping.extraction
    candidates = {candidate.candidate_id: candidate for candidate in [*extraction.actions, *extraction.targets]}
    contexts = clause_contexts(extraction.runtime, candidates.values())
    rows = []
    for match in [*mapping.action_matches, *mapping.target_matches]:
        if not match.roadmap_action_number:
            continue
        item = candidates[match.candidate_id]
        rows.append({'candidate_id': item.candidate_id, 'policy_action': getattr(item, 'policy_action', None),
                     'target_description': getattr(item, 'target_description', None), 'page_or_section': item.page_or_section,
                     'clause': contexts.get(item.candidate_id, {}).get('clause'),
                     'evidence_quote': item.evidence_quote, 'roadmap_action_number': match.roadmap_action_number,
                     'proposed_alignment': match.outcome.value, 'explanation': match.explanation})
    return rows


def duplicate_rank(runtime, candidate):
    units = [runtime.unit_lookup[identity] for identity in candidate.source_unit_ids if identity in runtime.unit_lookup]
    context = clause_contexts(runtime, [candidate]).get(candidate.candidate_id)
    return (bool(context and not context.get('context_only')),
            not any(unit.metadata.get('legislative_page_role') == EXPLANATORY for unit in units))


def append_clause_locators(runtime, candidates):
    contexts = clause_contexts(runtime, candidates)
    for candidate in candidates:
        context = contexts.get(candidate.candidate_id)
        if not context or context.get('context_only'):
            continue
        unit = runtime.unit_lookup[context['page_id']]
        # Visual receipts bind the complete candidate. Keep that exact locator
        # in the checkpoint and pass the clause separately to the matcher.
        if unit.metadata.get('table_image_primary') or any(
                proof['candidate_id'] == candidate.candidate_id and proof.get('confirmed') for proof in
                json.loads(unit.metadata.get('visual_evidence_proofs', '[]'))):
            continue
        locators = '; '.join(runtime.unit_lookup[key].locator for key in candidate.source_unit_ids)
        candidate.page_or_section = f'{locators}; §{context["clause"]}'
