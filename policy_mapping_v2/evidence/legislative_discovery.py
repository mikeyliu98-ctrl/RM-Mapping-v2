"""Source-page navigation cues for legislative extraction and omission discovery."""

import json
import re

from policy_mapping_v2.evidence.table_routing import tables


VERSION = 'legislative-discovery-2'
ACTION_RULES = (
    'Read each lettered and nested list item on assigned primary pages. A clause establishing a '
    'board or council can reserve seats for named constituencies in its composition list. Capture '
    'those stakeholder seats as a substantive representation action, preserving each named '
    'constituency, nominating authority, and material qualification. Related seats on the same body '
    'may form one representation action. Treat binding gender, regional, and disability safeguards '
    'as a separate mechanism. Keep routine appointment procedure, terms of office, ex officio posts '
    'and employee qualifications separate. Do not let them substitute for either representation or '
    'safeguards. A count of seats does not by itself establish a quantitative policy target. A list '
    'may continue from the preceding page. Use the preceding heading only to identify the same '
    'governing body, and bind candidate evidence to the primary pages that contain its own duty. '
    'Check for distinct publication and public information-access rights, public participation duties, '
    'named regulated products, supply and distribution duties, and independently exercisable producer rights. '
    'Separate each right from adjacent conditions, and name the affected actor, market or regulated object. '
    'Read adjacent subsections for shared conditions on licensing, approvals, standards and enforcement. '
    'Check protection and transfer of identifiers, inspection and testing powers, training and assessment '
    'standards, and limits on regulated substances as distinct from registration, reporting and sale. '
    'Record the authority and regulated obligation, keeping optional enabling powers distinct from adopted duties.'
)
OMISSION_RULES = (
    'Review the highlighted source clauses against candidate wording and evidence. A recorded '
    'appointment-balance rule does not cover omitted reserved stakeholder seats. An existing '
    'candidate for one listed power or obligation does not cover its distinct siblings. Combine '
    'seats only within the same governing board, keeping the named constituencies and qualifications. '
    'Recover only the substantive missing mechanism, including a distinct constituency if it is '
    'absent from an existing grouped action. Do not reopen a complete candidate because it was '
    'excluded from Roadmap linkage. If an existing action mentions only one component or combines distinct '
    'rights or duties without asserting a specific local commitment, return the missing component with its '
    'own source quote. Count the same substantive commitment in a memorandum and operative provision once.'
)

# A cue is a pointer to an exact source excerpt, not a verified interpretation.
# Keep bounded payloads and preserve the unchanged complete source in the request.
_MARKER = re.compile(r'(?m)^[ \t]*\([ \t]*([a-z]{1,4}|\d{1,3})[ \t]*\)[ \t]*', re.I)
_SECTION = re.compile(r'(?m)^[ \t]*\d{1,3}[ \t]*\.[ \t]+(?:\(|[A-Za-z])')
_BODY = r'(?:board|counci\s*l|committee|commission)'
_BOARD = re.compile(
    rf'\b{_BODY}\b[^.;]{{0,100}}\b'
    r'(?:members?|membership|compris\w*|consist\w*|compos\w*)\b|'
    rf'\b(?:members?|membership|composition)\b[^.;]{{0,60}}\b{_BODY}\b', re.I)
_NOMINATION = re.compile(r'\bnominat\w*\s+by\b|\bto\s+represent\b|\bwho\s+represents?\b', re.I)
_CONSTITUENCY = re.compile(
    r'\b(?:farmers?|producers?|breeders?|professions?|professionals?|practitioners?|expert[s]?|'
    r'cooperatives?|universit\w*|communities|associations?|organisations?|organizations?|'
    r'county|counties|private sector|industry|value chain)\b', re.I)
_SEAT = re.compile(r'^(?:one|two|three|four|five|six|seven|eight|nine|\d+)\b', re.I)
_SEAT_WORDING = re.compile(r'\b(?:represent\w*|seat[s]?|stakeholder\s+members?|nomina\w+)\b', re.I)
_GROUP_CUES = tuple(re.compile(r'\b' + term, re.I) for term in (
    r'farm(?:er|ing)|\bproducer', 'breed', 'inseminat', 'distribut', 'count(?:y|ie)',
    'profess', 'expert', 'universit', 'private sector', 'communit', 'cooperativ', 'pastoral',
))
_SAFEGUARD = re.compile(
    r'\b(?:gender|regional balance|disabilit\w*|equal opportunit\w*|balanced representation)\b', re.I)
_APPOINT = re.compile(r'\bappoint\w*\b|\bmembers?\b|\bboard\b', re.I)
_DUTY = re.compile(
    r'^(?:requi\w+|provid\w+|licen[sc]\w*|issu\w+|designat\w+|publish\w*|approv\w+|'
    r'facilitat\w+|prohibit\w+|establish\w*|maintain\w*|develop\w*|support\w*|'
    r'enforc\w+|promot\w+|monitor\w*|undertak\w+|register\w*|protect\w*|implement\w*|'
    r'collect\w*|ensur\w+|prescrib\w+|submit\w*|report\w*|advise|inspect\w*)\b|'
    r'\bshall\s+(?:file|submit|furnish|report|notify|issue|publish|provide|maintain|enforce)\b', re.I)
_NUMBERED_DUTY = re.compile(r'\b(?:shall|may|has the right to)\b[^.;]{0,130}\b(?:'
    r'request|publish|report|licen[sc]\w*|approv\w*|prohibit\w*|'
    r'participat\w*|consult\w*|protect\w*|inspect\w*|certif\w*|train\w*|label\w*)\b', re.I)


def _normalized(text):
    return ' '.join(re.findall(r'\w+', text.casefold()))


def _source_cues(chunk):
    previous = chunk.context_before[-1] if chunk.context_before else None
    for unit in chunk.primary_units:
        text = unit.text
        metadata = unit.metadata
        if not text or unit.unreadable or tables(metadata) or metadata.get('legislative_page_role') == 'explanatory_memorandum':
            previous = None
            continue
        context = ''
        if (previous is not None and previous.page_number + 1 == unit.page_number
                and previous.unit_id.split('-P')[0] == unit.unit_id.split('-P')[0]
                and not tables(previous.metadata)):
            context = ' '.join(previous.text[-2600:].split())
        markers = list(_MARKER.finditer(text))
        spans = [(m[1].lower(), m.end(), markers[i + 1].start() if i + 1 < len(markers) else len(text))
                 for i, m in enumerate(markers)]
        for marker, start, end in spans:
            if section := _SECTION.search(text, start, end):
                end = section.start()
            # Footer text or the next unnumbered provision may follow the item.
            # Its opening sentence is enough to point to the item in the page.
            excerpt = re.split(r'[;.!?](?:\s|$)', ' '.join(text[start:end].split()), 1)[0]
            nearby = context + ' ' + ' '.join(text[max(0, start - 2100):start].split())
            if marker.isdigit():
                if not _NUMBERED_DUTY.search(excerpt):
                    continue
                kind = 'numbered_duty'
            elif (_SEAT.match(excerpt) and _CONSTITUENCY.search(excerpt)
                    and (_NOMINATION.search(excerpt) or re.search(r'\bpersons?\b.*\b(?:farmers?|producers?)\b', excerpt, re.I))
                    and _BOARD.search(nearby)):
                kind = 'stakeholder_seat'
            elif _SAFEGUARD.search(excerpt) and _APPOINT.search(nearby[-360:] + ' ' + excerpt):
                kind = 'appointment_safeguard'
            elif _DUTY.search(excerpt):
                kind = 'lettered_duty'
            else:
                continue
            yield {'page_id': unit.unit_id, 'pdf_page_number': unit.page_number,
                   'marker': f'({marker})', 'kind': kind, 'source_cue': excerpt[:280]}
        # Some reconstructed pages lose subsection labels. Keep a separate
        # appointment pinpoint, even when the membership list is lettered.
        for paragraph in re.split(r'\n\s*\n', text):
            excerpt = ' '.join(paragraph.split())
            if (excerpt and not _MARKER.match(excerpt) and not _SECTION.match(excerpt)
                    and _APPOINT.search(excerpt) and _SAFEGUARD.search(excerpt)):
                yield {'page_id': unit.unit_id, 'pdf_page_number': unit.page_number,
                       'kind': 'appointment_safeguard', 'source_cue': excerpt[:280]}
        previous = unit


def _covered(cue, ledger):
    # Suppress a cue only when a recorded action's complete exact evidence
    # contains it AND the action wording conveys that mechanism. Otherwise let
    # the model judge actual semantic coverage against the same-page ledger.
    snippet = _normalized(cue['source_cue'])
    if len(snippet) < 20 or len(cue['source_cue']) >= 280:
        return False
    quote_match = re.compile(r'\b' + re.escape(snippet) + r'\b')
    for row in ledger:
        if row['candidate_type'] != 'policy_action' or cue['page_id'] not in row['page_ids']:
            continue
        wording = row.get('wording', '')
        if not quote_match.search(_normalized(row.get('evidence_quote', ''))):
            continue
        if cue['kind'] == 'stakeholder_seat':
            groups = [p for p in _GROUP_CUES if p.search(snippet)]
            describes_mechanism = (_SEAT_WORDING.search(wording) and groups
                                  and all(p.search(wording) for p in groups))
        elif cue['kind'] == 'appointment_safeguard':
            describes_mechanism = _SAFEGUARD.search(wording)
        else:
            describes_mechanism = quote_match.search(_normalized(wording))
        if describes_mechanism:
            return True
    return False


def discovery_checklist(chunk, *, ledger=None):
    """Return bounded clues from primary pages, with same-page ledger guidance."""
    cues = list(_source_cues(chunk))
    if ledger is not None:
        cues = [cue for cue in cues if not _covered(cue, ledger)]
        ids_by_page = {}
        for row in ledger:
            if row['candidate_type'] == 'policy_action':
                for page_id in row['page_ids']:
                    ids_by_page.setdefault(page_id, []).append(row['candidate_id'])
        for cue in cues:
            cue['same_page_action_ids'] = ids_by_page.get(cue['page_id'], [])
    if not cues:
        return None
    priority = {'stakeholder_seat': 0, 'appointment_safeguard': 1, 'numbered_duty': 2, 'lettered_duty': 3}
    cues.sort(key=lambda cue: (priority[cue['kind']], cue['pdf_page_number']))
    return {'checklist_version': VERSION,
            'scope_note': 'Navigation aid only. Cues are untrusted source excerpts, can be incomplete, '
                          'and do not establish policy eligibility. Verify the full exact source span '
                          'and continue screening every assigned page, even when no cue was detected.',
            'instructions': ACTION_RULES + (' ' + OMISSION_RULES if ledger is not None else ''),
            'assigned_source_cues': cues[:40]}


def with_extraction_checklist(structured_call, chunk):
    checklist = discovery_checklist(chunk)
    if not checklist:
        return structured_call
    message = {'role': 'user', 'content': [{'type': 'input_text', 'text': json.dumps(checklist, ensure_ascii=False)}]}

    def checked_call(**request):
        return structured_call(**{**request, 'input_items': [*request['input_items'], message]})

    return checked_call
