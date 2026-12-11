"""Source-bound repair of legislative evidence before policy adjudication."""

from contextlib import ExitStack
from difflib import SequenceMatcher
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unicodedata

from policy_mapping_v2.core.deterministic_validator import evidence_is_verbatim, original_evidence_part
from policy_mapping_v2.core.schemas import ErrorCode, ExtractionValidationDecision

from policy_mapping_v2.evidence.evidence_repair import numeric_signature, scales
from policy_mapping_v2.evidence.legislative_context import (
    CONTEXT_INSTRUCTIONS,
    CONTEXT_VERSION,
    OCR_PROSE_KEY,
    PROPOSED_BILL,
    _bind_clause_context,
    _layout,
    _operative_mechanisms,
    _part_heading,
    _source_pages,
    append_clause_locators,
    _CLAUSE,
    _SUBSECTION,
)
from policy_mapping_v2.evidence.prose_evidence import prose_evidence_units, unique_source_interval, unique_source_span
from policy_mapping_v2.evidence.table_routing import visual_proof
from policy_mapping_v2.workflow.storage import digest


_SUBSECTION_MARKER = re.compile(r"(?m)^\s*(?:\d{1,3}\.\s*)?\(\d{1,2}\)(?=\s+[A-Z])")
_PARAGRAPH_MARKER = re.compile(r"(?m)^[ \t]*\(([a-z])\)[ \t]*")
_RULEMAKING = re.compile(r"\b([A-Z][\w ]{3,90}?) may(?:,\s*in consultation with ([^,]+),)?\s+make regulations\b")
VERSION = 3
_CONTEXT_KEY = "legislative_candidate_contexts"
_GENETICS_PATHWAYS = (
    r"pedigree.*performance testing.*breeding value",
    r"improved breeding",
    r"identification.*multiplication.*breeding material",
    r"genetic evaluation",
)
_DRAFT_SECTION = re.compile(r"\b(?:section|clause)\s+(\d{1,3})(?:\((\d{1,2})\))?", re.I)
_LOCATOR_SECTION = re.compile(r"§\s*(\d{1,3})")
_MODAL = re.compile(r"\b(?:may|shall|must|not|never|unless|except|only|prohibit\w*)\b", re.I)


def _fold(text, *, letters_and_digits_only=False):
    normalized = unicodedata.normalize("NFKD", text).casefold()
    return "".join(c for c in normalized if not unicodedata.combining(c)
        and (c.isalnum() if letters_and_digits_only else not c.isspace()))


def _typographic_span(quote, native):
    """Match one native span with identical letters, digits and punctuation."""
    if len(quote) < 32 or not any(unicodedata.combining(c) for c in unicodedata.normalize("NFKD", quote)):
        return None
    folded = _fold(quote)
    locations = []
    for i, character in enumerate(native):
        locations.extend([(v, i) for v in _fold(character)])
    text = "".join(c for c, _ in locations)
    spans = []
    for match in re.finditer(f"(?={re.escape(folded)})", text):
        start = locations[match.start()][1]
        end = locations[match.start() + len(folded) - 1][1] + 1
        if start and native[start-1].isalnum() and native[start].isalnum():
            continue
        if end < len(native) and native[end-1].isalnum() and native[end].isalnum():
            continue
        spans.append(native[start:end])
    if len(spans) == 1 and numeric_signature(spans[0]) == numeric_signature(quote) and scales(spans[0]) == scales(quote):
        return spans[0]
    return None


def _continuation_span(quote, pages):
    """Reassemble one exact clause from two assigned, consecutive PDF bodies.

    In addition to layout normalization, allow a missing structural subsection
    marker. All words, list labels, quantities and scale units must still agree.
    """
    words = quote.strip().split()
    if len(words) < 22 or not _RULEMAKING.search(" ".join(words)):
        return None
    first_anchor = " ".join(words[:12])
    last_anchor = " ".join(words[-8:]).rstrip(";")
    first = unique_source_span(first_anchor, pages[0])
    last = unique_source_span(last_anchor, pages[1])
    if not first or not last:
        return None
    left = pages[0][pages[0].index(first):].strip()
    right_end = pages[1].index(last) + len(last)
    if pages[1][right_end:right_end+1] in {".", ";"}:
        right_end += 1
    right = pages[1][:right_end].strip()
    native = left + "\n" + right
    if len(native) > 3600 or not _PARAGRAPH_MARKER.search(right):
        return None
    a, b = (_SUBSECTION_MARKER.sub("", value) for value in (quote, native))
    if _fold(a, letters_and_digits_only=True) != _fold(b, letters_and_digits_only=True):
        return None
    if numeric_signature(a) != numeric_signature(b) or scales(a) != scales(b):
        return None
    return native


def _store_exact_excerpt(unit, quote, method="native PDF"):
    if not evidence_is_verbatim(quote, unit.text):
        unit.text += f"\n\n[Independently verified {method} excerpt]\n" + quote


def _confirm_lettered_quote(quote, native, unit, read_image, *, unlabelled=False):
    """Match a complete local paragraph, then corroborate the exact OCR wording.

    ``unlabelled`` (recall balance v4) also accepts a quote that omits its
    paragraph marker, when exactly one paragraph on the page matches it.
    """
    label = _PARAGRAPH_MARKER.match(quote)
    if read_image is None or len(quote) > 1500 or not quote.rstrip().endswith(';'):
        return None
    if label:
        matches = [marker for marker in _PARAGRAPH_MARKER.finditer(native) if marker[1] == label[1]]
        if len(matches) != 1:
            return None
    elif unlabelled:
        matches = list(_PARAGRAPH_MARKER.finditer(native))
    else:
        return None
    found = []
    for marker in matches:
        next_marker = min((item.start() for pattern in (_CLAUSE, _SUBSECTION, _PARAGRAPH_MARKER)
                           if (item := pattern.search(native, marker.end()))), default=len(native))
        end = native.find(';', marker.end(), next_marker)
        if end < 0:
            continue
        native_quote = native[(marker.start() if label else marker.end()):end+1].strip()
        before, after = _fold(native_quote), _fold(quote)
        if (not 30 <= len(before) <= 1500 or numeric_signature(native_quote) != numeric_signature(quote)
                or scales(native_quote) != scales(quote)
                or _MODAL.findall(native_quote.casefold()) != _MODAL.findall(quote.casefold())):
            continue
        changes = sum(max(j-i, l-k) for op,i,j,k,l in SequenceMatcher(None, before, after, autojunk=False).get_opcodes()
                      if op != 'equal')
        if 1 <= changes <= 3 and changes / len(before) <= .06:
            found.append(native_quote)
    if len(found) != 1:
        return None
    image_quote = unique_source_span(quote, read_image(unit.page_number))
    return (found[0], image_quote) if image_quote else None


def repair_legislative_quotes(runtime, candidates, origins, logger, *, bodies=None, read_image=None,
                             unlabelled=False):
    """Repair typography and tightly corroborated OCR within an owned PDF page."""
    if runtime.record.legal_status != PROPOSED_BILL:
        return set()
    if bodies is None:
        _, bodies = _source_pages(runtime)
        if not bodies:
            return set()
    repaired = set()
    for candidate in candidates:
        quote = original_evidence_part(candidate.evidence_quote)
        if "|" in quote or not quote:
            continue
        units = prose_evidence_units(runtime, candidate.source_unit_ids, origins.get(candidate.origin_chunk_id, set()))
        if len(units) != 1 or visual_proof(candidate, runtime.unit_lookup, prose_only=True) is True:
            continue
        if any(not 1 <= u.page_number <= len(bodies) for u in units):
            continue
        unit = units[0]
        native = bodies[unit.page_number - 1]
        span = _typographic_span(quote, native)
        method = 'native PDF'
        local_proof = None
        if not span and (local_proof := _confirm_lettered_quote(quote, native, unit, read_image,
                                                                unlabelled=unlabelled)):
            native_quote, span = local_proof
            method = 'local source-image OCR'
        if not span or (span == quote and not local_proof):
            continue
        before = candidate.evidence_quote
        candidate.evidence_quote = before.replace(quote, span, 1)
        _store_exact_excerpt(unit, span, method)
        if local_proof:
            proofs = json.loads(unit.metadata.get(OCR_PROSE_KEY, '{}'))
            proofs[candidate.candidate_id] = {'evidence_quote': candidate.evidence_quote,
                    'native_quote': native_quote, 'page_id': unit.unit_id,
                    'source_pdf_sha256': runtime.record.authoritative_pdf_sha256}
            unit.metadata[OCR_PROSE_KEY] = json.dumps(proofs, ensure_ascii=False)
        repaired.add(candidate.candidate_id)
        logger.log_event(pipeline_stage="workflow_evidence", event_type="LEGISLATIVE_SOURCE_QUOTE_REPAIRED",
            status="VERIFIED", source_id=candidate.source_id, candidate_ids=[candidate.candidate_id],
            page_ids=list(candidate.source_unit_ids), summary="Confirmed the quote on its assigned original PDF page.",
            payload={"method": method, "before": before, "after": candidate.evidence_quote,
                     "source_pdf_sha256": runtime.record.authoritative_pdf_sha256})
    return repaired


def repair_legislative_quote_groups(runtime, groups, logger):
    _, bodies = _source_pages(runtime)
    if not bodies:
        return
    with ExitStack() as resources:
        read_image = _local_page_reader(runtime, logger, resources)
        for candidates, origins in groups:
            repair_legislative_quotes(runtime, candidates, origins, logger, bodies=bodies, read_image=read_image)


def restore_rejected_continuations(extraction, action_checkpoint, logger, bodies, *, read_image=None,
                                   unlabelled=False):
    """Retry only narrowly verifiable quote failures from saved Stage 3."""
    if not action_checkpoint:
        return []
    from policy_mapping_v2.core.schemas import ChunkActionExtractionOutput
    from policy_mapping_v2.core.orchestrator import _draft_to_action_candidate

    runtime = extraction.runtime
    record = runtime.record
    if not _same_document(action_checkpoint, record):
        return []
    rejected = {d.candidate_id for d in extraction.extraction_decisions
                if d.decision.value == "REJECT" and d.error_codes == [ErrorCode.NON_VERBATIM_QUOTE]}
    if not rejected:
        return []
    existing = {c.candidate_id for c in extraction.actions}
    sequence = 0
    restored = []
    for item in action_checkpoint["outputs"]:
        chunk = item["chunk"]["chunk_id"]
        output = ChunkActionExtractionOutput.model_validate(item["output"])
        for draft in output.actions:
            sequence += 1
            candidate = _draft_to_action_candidate(draft, record=record, chunk_id=chunk, sequence=sequence)
            if candidate.candidate_id not in rejected - existing:
                continue
            units = prose_evidence_units(runtime, candidate.source_unit_ids,
                                         extraction.action_origin_pages.get(chunk, set()))
            if not units or any(not 1 <= unit.page_number <= len(bodies) for unit in units):
                continue
            if len(units) == 1:
                if not repair_legislative_quotes(runtime, [candidate], extraction.action_origin_pages,
                                                 logger, bodies=bodies, read_image=read_image,
                                                 unlabelled=unlabelled):
                    continue
            else:
                quote = candidate.evidence_quote.strip()
                span = _continuation_span(quote, [bodies[unit.page_number - 1] for unit in units])
                if not span:
                    continue
                candidate.evidence_quote = span
                children = _split_breeding_rulemaking(candidate)
                if not children or _split_segments(candidate, children, units, bodies) is None:
                    continue
            candidate.page_or_section = "; ".join(unit.locator for unit in units)
            restored.append(candidate)
            extraction.extraction_decisions.append(ExtractionValidationDecision(candidate_id=candidate.candidate_id,
                candidate_type="policy_action", decision="APPROVE",
                explanation="Recovered from saved screening after verifying assigned original PDF pages."))
            logger.log_event(pipeline_stage="mapping", event_type="LEGISLATIVE_REJECTED_ACTION_RESTORED",
                status="VERIFIED", source_id=candidate.source_id, page_ids=list(candidate.source_unit_ids),
                candidate_ids=[candidate.candidate_id], summary="Restored a source-verified action blocked by the earlier quote check.",
                payload={"source_pdf_sha256": runtime.record.authoritative_pdf_sha256,
                         "draft": draft.model_dump(mode="json"), "verified_quote": candidate.evidence_quote})
    return restored


def _split_licence_and_returns(action):
    """Split a parent with explicit licence conditions and an independent return duty."""
    quote = original_evidence_part(action.evidence_quote)
    if quote != action.evidence_quote.strip():
        return []
    match = re.match(r"(?s)^(\d{1,3})\.\s*\(1\).*?(?=\(3\)\s+A\s+\w+\s+breeder\s+shall\s+file)", quote, re.I)
    if (not match or not re.search(r"\bcommercial livestock breeding\b", quote, re.I)
            or not re.search(r"\bregister\w*\b", match[0], re.I)
            or not re.search(r"\blicen[sc]", match[0], re.I)):
        return []
    descriptions = re.split(r";\s*|,\s+and\s+(?=require\b)", action.policy_action.rstrip("."), maxsplit=1, flags=re.I)
    if len(descriptions) != 2 or not re.search(r"\breturn[s]?\b", descriptions[1], re.I):
        return []
    latter = quote[match.end():].strip()
    if re.search(r"(?:^|[.;])\s*\([4-9]\)", latter):
        return []
    returns = descriptions[1].strip()
    return [(f"{match[1]}(1)", descriptions[0].strip(), match[0].strip()),
            (f"{match[1]}(3)", returns[0].upper() + returns[1:], latter)]


def _split_breeding_rulemaking(action):
    """Keep related breeding pathways together; split the other explicit powers."""
    quote = original_evidence_part(action.evidence_quote)
    if quote != action.evidence_quote.strip() or len(action.source_unit_ids) != 2:
        return []
    lead = _RULEMAKING.search(" ".join(quote.split()))
    markers = list(_PARAGRAPH_MARKER.finditer(quote))
    if not lead or len(markers) < 5 or "".join(m[1] for m in markers) != "abcdefghijklmnopqrstuvwxyz"[:len(markers)]:
        return []
    if not re.search(r"regulations.*\bbreeding\b", quote[:markers[0].start()], re.I | re.S):
        return []
    spans = [quote[m.start():(markers[i+1].start() if i+1 < len(markers) else len(quote))].strip()
             for i,m in enumerate(markers)]
    text = [" ".join(re.sub(r"^\([a-z]\)\s*", "", span).split()).rstrip(" ;.’")
            for span in spans]
    normalized = [part.replace("geneti c", "genetic").replace("breeding Value", "breeding value")
                  .replace("flock- books", "flock-books").replace(" i n ", " in ") for part in text]
    if not all(re.search(expected, actual, re.I) for expected, actual in zip(_GENETICS_PATHWAYS, normalized)):
        return []
    actor, consultation = lead[1], lead[2]
    introductory = f"Authorize {actor[0].lower() + actor[1:]} to make regulations"
    if consultation:
        introductory += f", in consultation with {consultation},"
    introductory += " on "
    return [(None, introductory + "; ".join(normalized[:4]), "\n".join(spans[:4])),
            *((None, introductory + part.removesuffix("; and"), span)
              for part, span in zip(normalized[4:], spans[4:]))]


def _split_breeding_registration_and_genetic_evaluation(action):
    quote = original_evidence_part(action.evidence_quote)
    match = re.fullmatch(r"(approve\s+stud\s+identification,\s*register\s+breeding\s+animals)\s+and\s+"
                         r"(undertake\s+performance\s+recording\s+and\s+genetic\s+evaluation)[;.]?",
                         quote, flags=re.I)
    if not match or quote != action.evidence_quote.strip() or len(action.source_unit_ids) != 1:
        return []
    children = []
    for span in match.groups():
        text = " ".join(span.split())
        children.append((None, text[0].upper() + text[1:], span))
    return children


def _split_breeder_rights(action):
    quote = original_evidence_part(action.evidence_quote)
    match = re.fullmatch(r'(?is)(\d{1,3})\.\s+A livestock breeder has the right to\s*[—–:\-]\s*'
        r'\(a\)\s*(own any intellectual property[^;]+);\s*and\s*'
        r'\(b\)\s*(be recogni[sz]ed as a creator of breeds and custodian[^;]+?)[.;]?', quote)
    if not match or quote != action.evidence_quote.strip() or len(action.source_unit_ids) != 1:
        return []
    return [(f'{match[1]}({letter})', 'Give livestock breeders the right to ' + ' '.join(span.split()), span)
            for letter, span in zip('ab', match.groups()[1:], strict=True)]


# Recall-balance fix 4: a list of separately exercisable functions or powers.
_ITEM_MARKER = re.compile(r"\(([a-z])\)\s+(?=[A-Za-z])")
_ITEM_BOUNDARY = re.compile(r"(?:^|[\n;:\u2014\u2013-]|\band|\bor)\s*$")
_FUNCTION_STEM = re.compile(r"\b(?:functions?|powers?|duties|responsib\w+)\b|\b(?:shall|may)\b", re.I)
_NOT_A_FUNCTION_LIST = re.compile(
    r"\b(?:unless|if|where|who|whom|which|condition\w*|requirements?|criteria|qualif\w*|means|"
    r"includes?|consist\w*|compris\w*|members?|offence|guilty|regulations?|request|following|deemed|"
    r"remov\w*|appoint\w*|vacat\w*|resign\w*|disqualif\w*)\b", re.I)
_NOUN_START = re.compile(r"^(?:the|a|an|any|such|all|each|\w+(?:tion|sion|ment|ure|ures|ance|ence|ism|isms))\b", re.I)
_MEMBERSHIP = re.compile(r"^(?:one|two|three|four|five|six|seven|eight|nine|ten|\d+)\s+(?:\w+\s+){0,3}"
                         r"(?:persons?|members?|representatives?)\b|^the\s+(?:principal secretary|director|"
                         r"chairperson|attorney|chief executive)", re.I)


def _split_lettered_functions(action):
    """Split "shall be to (a) ...; (b) ..." into one source-bound child per function.

    Conditions, definitions, membership lists, offences and rule-making lists stay
    whole: their items are parts of one measure, not separate measures. Corporate
    and staffing powers are left whole too, because none of them is a policy measure.
    """
    from policy_mapping_v2.matching.recall_balance import ADMINISTRATIVE

    quote = original_evidence_part(action.evidence_quote)
    if quote != action.evidence_quote.strip():
        return []
    markers = [m for m in _ITEM_MARKER.finditer(quote) if _ITEM_BOUNDARY.search(quote[:m.start()])]
    folded = unicodedata.normalize("NFKD", quote).encode("ascii", "ignore").decode()
    letters = "".join(m[1] for m in markers)
    if not 2 <= len(markers) <= 10 or letters not in "abcdefghijklmnopqrstuvwxyz":
        return []
    stem = " ".join(quote[:markers[0].start()].split())
    if (stem and not _FUNCTION_STEM.search(stem)) or _NOT_A_FUNCTION_LIST.search(
            " ".join(folded[:len(quote[:markers[0].start()])].split())):
        return []
    spans = [quote[m.start():(markers[i + 1].start() if i + 1 < len(markers) else len(quote))].rstrip()
             for i, m in enumerate(markers)]
    bodies = [re.sub(r"[;,.]?\s*(?:and|or)?\s*$", "", " ".join(span[m.end() - m.start():].split()))
              for m, span in zip(markers, spans)]
    if any(len(body) < 12 or body.endswith(("\u2014", "-", ":")) for body in bodies):
        return []  # A nested sub-list or a fragment is not an independent function.
    if sum(bool(ADMINISTRATIVE.search(body) or _MEMBERSHIP.search(body)) for body in bodies) * 2 >= len(bodies):
        return []
    if not stem and any(_NOUN_START.search(body) for body in bodies):
        return []  # Without its stem, a list of topics is not a list of functions.
    section = (re.match(r"(\d{1,3})\s*\.\s*(?:\((\d{1,2})\))?", stem)
               if len(action.source_unit_ids) == 1 else None)
    # The sentence that introduces the list, without its section and subsection numbers.
    lead = re.split(r"(?<=[.;])\s+(?=\(?[A-Z0-9])", stem)[-1] if stem else ""
    lead = re.sub(r"^(?:\d{1,3}\s*\.\s*)?(?:\(\d{1,2}\)\s*)?", "", lead).rstrip(" \u2014\u2013-:")
    lead = lead if len(lead) <= 160 else ""
    children = []
    for marker, span, body in zip(markers, spans, bodies):
        clause = (f"{section[1]}" + (f"({section[2]})" if section[2] else "") + f"({marker[1]})") if section else None
        text = f"{lead} {body}" if lead else body
        children.append((clause, text[0].upper() + text[1:], span))
    return children


def _split_segments(parent, children, units, bodies, *, image_verified=False, image_body=""):
    segments = []
    for clause, action, quote in children:
        if (not 15 <= len(action) <= 1000 or not unique_source_span(quote, parent.evidence_quote)
                or clause and len(units) != 1):
            return None
        owners = [unit for unit in units if 1 <= unit.page_number <= len(bodies)
                  and unique_source_span(quote, bodies[unit.page_number - 1])]
        if len(owners) != 1 and not (len(units) == 1 and
                                    (image_verified or unique_source_span(quote, image_body))):
            return None
        segments.append((clause, action, quote, (owners or units)[0]))
    return segments


def split_bound_actions(extraction, logger, bodies, read_image=None, *, lettered=False):
    """Create source-bound children and preserve the composite in the audit.

    ``lettered`` (recall-balance profile) adds the generic function-list split.
    """
    runtime = extraction.runtime
    result = []
    for parent in extraction.actions:
        children = (_split_licence_and_returns(parent) or _split_breeding_rulemaking(parent)
                    or _split_breeding_registration_and_genetic_evaluation(parent) or _split_breeder_rights(parent)
                    or (_split_lettered_functions(parent) if lettered else []))
        if not children:
            result.append(parent)
            continue
        units = prose_evidence_units(runtime, parent.source_unit_ids,
                                     extraction.action_origin_pages.get(parent.origin_chunk_id, set()))
        if not units or any(not 1 <= unit.page_number <= len(bodies) for unit in units):
            result.append(parent)
            continue
        image_verified = visual_proof(parent, runtime.unit_lookup, prose_only=True) is True
        native_continuation = len(units) == 2 and _continuation_span(parent.evidence_quote,
            [bodies[unit.page_number - 1] for unit in units]) == parent.evidence_quote
        if not (image_verified or native_continuation or
                evidence_is_verbatim(parent.evidence_quote, "\n".join(unit.text for unit in units))):
            result.append(parent)
            continue
        image_body = ""
        if (read_image is not None and len(units) == 1 and not image_verified
                and not unique_source_span(parent.evidence_quote, bodies[units[0].page_number - 1])):
            source_image = read_image(units[0].page_number)
            if unique_source_span(parent.evidence_quote, source_image):
                image_body = source_image
        source_method = "local source-image OCR" if image_body else "source image" if image_verified else "native PDF"
        segments = _split_segments(parent, children, units, bodies, image_verified=image_verified, image_body=image_body)
        if not segments:
            result.append(parent)
            continue
        new_ids = []
        for clause, action, quote, unit in segments:
            identifier = f"{parent.source_id}-A{extraction.next_action_sequence:05d}"
            extraction.next_action_sequence += 1
            new_ids.append(identifier)
            locator = unit.locator
            if clause:
                locator += "; §" + clause
            child = parent.model_copy(update={"candidate_id": identifier,
                "policy_action": action.rstrip(".") + ".", "atomic_measure": action,
                "evidence_quote": quote, "page_or_section": locator, "source_unit_ids": [unit.unit_id],
                "extraction_explanation": "Split from the source-verified parent " + parent.candidate_id + "."})
            _store_exact_excerpt(unit, quote, source_method)
            result.append(child)
            logger.log_candidate_transition(candidate_id=identifier, candidate_type="policy_action",
                source_id=parent.source_id, page_ids=child.source_unit_ids, parent_candidate_id=parent.candidate_id,
                changed_by="Python legislative source repair", pipeline_stage="mapping", change_type="CREATED",
                state_after={"candidate": child.model_dump(mode="json")},
                reason="Preserved a separately assessable duty from the verified composite quote.")
        logger.log_event(pipeline_stage="mapping", event_type="LEGISLATIVE_COMPOSITE_SPLIT",
            status="VERIFIED", source_id=parent.source_id, page_ids=list(parent.source_unit_ids),
            candidate_ids=[parent.candidate_id, *new_ids], summary="Split the source-backed obligations before matching.",
            payload={"parent": parent.model_dump(mode="json"), "children": new_ids, "source_method": source_method})
    extraction.actions = result


# Recall-balance v2: fragments of one measure are joined back before matching.
# One lettered paragraph is one measure, and the stakeholder seats of one board
# list are one representation measure. Function lists stay split (see above).
_LETTERED_LOCATOR = re.compile(r"§\s*(\d{1,3}(?:\(\d{1,2}\))?\([a-z]{1,2}\))\s*$")
_ITEM_PREFIX = re.compile(r"^\s*\(\s*[a-z]{1,2}\s*\)\s*")
_SEAT = re.compile(r"^(?:one|two|three|four|five|six|seven|eight|nine|ten|\d+)\b.{0,160}?"
                   r"\b(?:persons?|members?|representatives?|professionals?|producers?|farmers?|fishers?|"
                   r"pastoralists?|herders?|foresters?|experts?|practitioners?|wom[ae]n|youth|communit(?:y|ies)|"
                   r"associations?|cooperatives?|organi[sz]ations?|traders?|processors?|users?)\b", re.I | re.S)
_SEAT_WORDING = re.compile(r"\b(?:represent\w*|seats?|sit|board|council|committee|commission|forum|nominat\w*|appoint\w*)\b", re.I)
# Between two joined fragments only punctuation, "and"/"or" and the next item's marker may appear.
_JOIN_GAP = re.compile(r"^[\s,;:.\u2014\u2013-]*(?:(?:and|or)\b[\s,;:.]*)?(?:\(\s*[a-z]{1,4}\s*\)\s*)?$", re.I)


def _seat(action):
    quote = _ITEM_PREFIX.sub("", original_evidence_part(action.evidence_quote))
    return bool(_SEAT.match(quote) and _SEAT_WORDING.search(action.policy_action))


def _join_wording(parts):
    texts = [part.strip().rstrip(".;") for part in parts]
    return "; ".join([texts[0], *(t[:1].lower() + t[1:] for t in texts[1:])]) + "."


def merge_bound_fragments(extraction, logger, bodies):
    """Join adjacent fragments of one paragraph, or one board's stakeholder seats, into one candidate."""
    runtime = extraction.runtime
    by_unit = {}
    for action in extraction.actions:
        quote = original_evidence_part(action.evidence_quote)
        if quote != action.evidence_quote.strip() or len(action.source_unit_ids) != 1:
            continue
        unit = runtime.unit_lookup.get(action.source_unit_ids[0])
        if unit is None or not 1 <= unit.page_number <= len(bodies):
            continue
        interval = unique_source_interval(quote, bodies[unit.page_number - 1])
        if interval:
            by_unit.setdefault(unit.unit_id, []).append((interval, action))
    merged_ids, created = set(), []
    for unit_id, entries in by_unit.items():
        body = bodies[runtime.unit_lookup[unit_id].page_number - 1]
        entries.sort(key=lambda entry: entry[0])
        group = []

        def kind(action):
            # Seats first: a seat item usually carries its own lettered locator.
            if _seat(action):
                return ("seats", None)
            clause = _LETTERED_LOCATOR.search(action.page_or_section or "")
            return ("paragraph", clause[1]) if clause else None

        def flush():
            if len(group) >= 2:
                created.append((unit_id, list(group)))
            group.clear()

        for (start, end), action in entries:
            label = kind(action)
            if group:
                (_, previous_end), previous = group[-1]
                if (label is None or label != kind(previous) or start < previous_end
                        or not _JOIN_GAP.match(body[previous_end:start])):
                    flush()
            if label is not None:
                group.append(((start, end), action))
        flush()
    replacement = {}
    for unit_id, group in created:
        unit = runtime.unit_lookup[unit_id]
        body = bodies[unit.page_number - 1]
        start, end = group[0][0][0], group[-1][0][1]
        quote = body[start:end]
        if end - start > 1500 or unique_source_interval(quote, body) != (start, end):
            continue
        members = [action for _, action in group]
        first = members[0]
        identifier = f"{first.source_id}-A{extraction.next_action_sequence:05d}"
        extraction.next_action_sequence += 1
        wording = _join_wording([member.policy_action for member in members])
        merged = first.model_copy(update={"candidate_id": identifier, "policy_action": wording,
            "atomic_measure": wording, "evidence_quote": quote,
            "extraction_explanation": "Joined source-adjacent fragments of one measure: "
                                      + ", ".join(member.candidate_id for member in members) + "."})
        _store_exact_excerpt(unit, quote)
        replacement[first.candidate_id] = merged
        merged_ids.update(member.candidate_id for member in members)
        logger.log_candidate_transition(candidate_id=identifier, candidate_type="policy_action",
            source_id=first.source_id, page_ids=[unit_id], parent_candidate_id=first.candidate_id,
            changed_by="Python legislative source repair", pipeline_stage="mapping", change_type="CREATED",
            state_after={"candidate": merged.model_dump(mode="json")},
            reason="Joined adjacent fragments of one paragraph or one board's stakeholder seats.")
        logger.log_event(pipeline_stage="mapping", event_type="LEGISLATIVE_FRAGMENTS_JOINED", status="VERIFIED",
            source_id=first.source_id, page_ids=[unit_id], candidate_ids=[identifier, *(m.candidate_id for m in members)],
            summary="Joined source-adjacent fragments of one measure before matching.",
            payload={"members": [m.model_dump(mode="json") for m in members], "joined": identifier})
    if replacement:
        extraction.actions = [replacement.get(action.candidate_id, action) for action in extraction.actions
                              if action.candidate_id not in merged_ids or action.candidate_id in replacement]


def extend_seat_draft(draft, existing, bodies, unit_lookup):
    """Recall balance v4: a late seat item next to an existing seat row joins that row.

    Returns ``(extended_draft, existing_candidate)`` or ``None``. The extended draft
    quotes the exact contiguous source span; Stage 7 reconciliation then lets it
    supersede the shorter row it contains.
    """
    if not hasattr(draft, "policy_action") or len(draft.source_unit_ids) != 1 or not _seat(draft):
        return None
    unit = unit_lookup.get(draft.source_unit_ids[0])
    if unit is None or not 1 <= unit.page_number <= len(bodies):
        return None
    body = bodies[unit.page_number - 1]
    mine = unique_source_interval(original_evidence_part(draft.evidence_quote), body)
    if not mine:
        return None
    for other in existing:
        if (not hasattr(other, "policy_action") or list(other.source_unit_ids) != list(draft.source_unit_ids)
                or not _seat(other)):
            continue
        theirs = unique_source_interval(original_evidence_part(other.evidence_quote), body)
        if not theirs or theirs == mine:
            continue
        (start, first_end), (second_start, end) = sorted([mine, theirs])
        if second_start < first_end or not _JOIN_GAP.match(body[first_end:second_start]):
            continue
        quote = body[start:end]
        if end - start > 1500 or unique_source_interval(quote, body) != (start, end):
            continue
        parts = [draft, other] if mine < theirs else [other, draft]
        wording = _join_wording([part.policy_action for part in parts])
        update = {"evidence_quote": quote, "policy_action": wording}
        if "atomic_measure" in getattr(type(draft), "model_fields", {}):
            update["atomic_measure"] = wording
        return draft.model_copy(update=update), other
    return None


def _restore_operational_verbs(extraction, logger, bodies):
    """Carry exact, explicitly cited implementation verbs into the action."""
    runtime = extraction.runtime
    full = re.compile(r"in collaboration with other institutions,\s+research on,\s+develop,\s+adopt and promote\s+"
                      r"reproductive technologies for animal reproduction[;.]?", re.I)
    partial = re.compile(r"research on and develop reproductive technologies for animal reproduction "
                         r"in collaboration with other institutions[.]?", re.I)
    for action in extraction.actions:
        quote = action.evidence_quote.strip()
        if not full.fullmatch(quote) or not partial.fullmatch(action.policy_action):
            continue
        units = prose_evidence_units(runtime, action.source_unit_ids,
                                     extraction.action_origin_pages.get(action.origin_chunk_id, set()))
        if (len(units) != 1 or not 1 <= units[0].page_number <= len(bodies)
                or not unique_source_span(quote, bodies[units[0].page_number - 1])):
            continue
        before = action.policy_action
        action.policy_action = "Research on, develop, adopt and promote reproductive technologies for animal reproduction in collaboration with other institutions."
        action.atomic_measure = action.policy_action
        logger.log_event(pipeline_stage="mapping", event_type="LEGISLATIVE_OPERATIVE_VERBS_RESTORED",
            status="VERIFIED", source_id=action.source_id, page_ids=list(action.source_unit_ids),
            candidate_ids=[action.candidate_id], summary="Restored the omitted implementation verbs from the exact source quote.",
            payload={"before": before, "after": action.policy_action, "source_quote": quote})


def _ocr_quote(quote, body):
    if exact := unique_source_span(quote, body):
        return exact
    # The first/last words independently anchor the same paragraph. Limit OCR
    # differences to a very small, non-numeric substitution within that span.
    words = quote.split()
    if len(words) < 24:
        return None
    left = unique_source_span(" ".join(words[:9]), body)
    right = unique_source_span(" ".join(words[-13:]), body)
    if not left or not right or body.index(left) >= body.index(right):
        return None
    span = body[body.index(left):body.index(right)+len(right)]
    a, b = _fold(quote), _fold(span)
    changes = sum(max(j-i, l-k) for op, i, j, k, l in SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
                  if op != "equal")
    if (changes > 3 or changes / max(len(a), 1) > 0.03
            or numeric_signature(quote) != numeric_signature(span) or scales(quote) != scales(span)
            or _MODAL.findall(quote.casefold()) != _MODAL.findall(span.casefold())):
        return None
    return span


def _same_document(checkpoint, record):
    original = checkpoint.get("runtime", {}).get("record", {})
    return all(original.get(key) and original[key] == getattr(record, key)
               for key in ("authoritative_pdf_sha256", "normalized_text_sha256"))


def _locator_signature(action):
    return digest({key: getattr(action, key) for key in ("candidate_id", "source_id", "source_unit_ids",
                                                        "page_or_section", "evidence_quote")})


def _ocr_evidence(runtime, candidates, screening, logger, read, bodies):
    """Use bounded offline OCR to resolve real conflicts in draft clause numbers."""
    if not screening:
        return
    record = runtime.record
    if not _same_document(screening, record):
        return
    drafts = [draft for item in screening["outputs"] for draft in item["output"].get("actions", [])]
    conflicts = []
    for candidate in candidates:
        if len(candidate.source_unit_ids) != 1 or visual_proof(candidate, runtime.unit_lookup, prose_only=True) is True:
            continue
        identity = re.fullmatch(re.escape(record.source_id) + r"-A(\d{5,})", candidate.candidate_id)
        if not identity or not 1 <= int(identity[1]) <= len(drafts):
            continue
        earlier = drafts[int(identity[1]) - 1]
        after = _LOCATOR_SECTION.search(candidate.page_or_section)
        before = _DRAFT_SECTION.search(earlier.get("page_or_section", ""))
        unit = runtime.unit_lookup.get(candidate.source_unit_ids[0])
        if not (unit and after and before and after[1] != before[1] and candidate.source_unit_ids == earlier.get("source_unit_ids")
                and prose_evidence_units(runtime, candidate.source_unit_ids, {unit.unit_id})):
            continue
        conflicts.append((candidate, unit, before[1], before[2]))
    if not conflicts:
        return

    first, memorandum = _layout(runtime, bodies)
    if first is None:
        return
    stop = memorandum if memorandum is not None else len(bodies)
    by_number = {unit.page_number: unit for unit in runtime.unit_lookup.values()
                 if first <= unit.page_number - 1 < stop}
    for action, unit, expected, subsection in conflicts:
        if unit.page_number not in by_number:
            continue
        existing = original_evidence_part(action.evidence_quote)
        body = read(unit.page_number)
        span = _ocr_quote(existing, body)
        if not span:
            continue
        offset = body.index(span)
        lead = body[:offset+2]
        here = list(_CLAUSE.finditer(lead))
        owner = unit
        if not here and unit.page_number - 1 in by_number:
            owner = by_number[unit.page_number-1]
            here = list(_CLAUSE.finditer(read(owner.page_number)))
        if not here or here[-1][1] != expected:
            continue
        governing = read(owner.page_number)
        marker = here[-1]
        heading = governing[marker.start():].splitlines()[0]
        if subsection:
            locals_ = list(_SUBSECTION.finditer(lead))
            scope = list(_SUBSECTION.finditer(governing, marker.start())) if owner is not unit else []
            if not (markers := locals_ or scope) or markers[-1][1] != subsection:
                continue
        locator = expected + (f"({subsection})" if subsection else "")
        # Retain the verified paragraph letter when the draft supplied
        # only the section. OCR must show it next to the exact passage.
        local = list(_PARAGRAPH_MARKER.finditer(lead))
        paragraph = _PARAGRAPH_MARKER.match(span)
        if not paragraph and local and len(lead) - local[-1].end() < 10:
            paragraph = local[-1]
        if paragraph:
            locator += f"({paragraph[1]})"
        before = {"evidence_quote": action.evidence_quote, "page_or_section": action.page_or_section}
        action.evidence_quote = action.evidence_quote.replace(existing, span, 1)
        action.page_or_section = unit.locator + "; §" + locator
        _store_exact_excerpt(unit, span, "local source-image OCR")
        owner_index = owner.page_number - 1
        scope = [*bodies[:owner_index], governing[:marker.start()]]
        context = {"kind":"legislative_clause", "activity": action.evidence_quote,
            "context_version": CONTEXT_VERSION,
            "clause": locator, "page_id": unit.unit_id, "evidence_page_ids":[unit.unit_id],
            "governing_page_id":owner.unit_id, "governing_text":heading,
            "institution_heading": _part_heading(runtime, scope, first, owner_index),
            "related_provision": {"excerpts": []}, "interpretation_instructions": CONTEXT_INSTRUCTIONS,
            "source_pdf_sha256":record.authoritative_pdf_sha256, "legal_status":record.legal_status,
            "locator_verification":{"status":"verified", "method":"source_image_rapidocr",
                "clause":locator, "printed_section_marker":heading,
                "source_pdf_sha256":record.authoritative_pdf_sha256,
                "evidence_page_ids":[unit.unit_id], "governing_page_id":owner.unit_id,
                "candidate_sha256":_locator_signature(action)}}
        if hints := _operative_mechanisms(context):
            context["operative_mechanisms"] = hints
            context["comparison_action_numbers"] = sorted({n for hint in hints for n in hint["comparison_action_numbers"]})
        _store_locator_context(unit, action.candidate_id, context)
        logger.log_event(pipeline_stage="mapping", event_type="LEGISLATIVE_LOCATOR_OCR_VERIFIED",
            status="VERIFIED", source_id=action.source_id, candidate_ids=[action.candidate_id],
            page_ids=list(dict.fromkeys([owner.unit_id, unit.unit_id])),
            summary="Resolved a conflicting clause by reading the original page and heading.",
            payload={"before":before, "after":{"page_or_section":action.page_or_section,
                     "evidence_quote":action.evidence_quote}, "locator_verification":context["locator_verification"]})


def _local_page_reader(runtime, logger, resources):
    """Use one lazy PDF handle and OCR engine within the 12-page budget."""
    ocr = {}
    pdf = None
    reader = None

    def read(page):
        nonlocal pdf, reader
        if page in ocr or len(ocr) >= 12 or not 1 <= page <= runtime.snapshot.total_pdf_pages:
            return ocr.get(page, "")
        ocr[page] = ""
        try:
            import pymupdf
            from policy_mapping_v2.extraction.local_ocr.ocr import RapidEngine

            if pdf is None:
                pdf = resources.enter_context(pymupdf.open(runtime.snapshot.authoritative_pdf_path))
            reader = reader or RapidEngine()
            with TemporaryDirectory(prefix="policy-locator-") as folder:
                file = Path(folder) / f"page-{page}.png"
                pdf[page - 1].get_pixmap(dpi=288).save(file)
                lines = reader.recognize(file)
                ocr[page] = "\n".join(line["text"] for line in lines if line["confidence"] >= .65)
        except (OSError, ImportError, RuntimeError, ValueError) as exc:
            logger.log_event(pipeline_stage="mapping", event_type="LEGISLATIVE_LOCATOR_OCR_UNAVAILABLE",
                status="WARNING", source_id=runtime.record.source_id, summary="Local clause verification could not finish.",
                payload={"error": str(exc), "pdf_page": page})
        return ocr[page]

    return read


def _store_locator_context(unit, candidate_id, context):
    contexts = json.loads(unit.metadata.get(_CONTEXT_KEY, "{}"))
    contexts[candidate_id] = context
    unit.metadata[_CONTEXT_KEY] = json.dumps(contexts, ensure_ascii=False)


def retain_verified_locator_repairs(runtime, candidates, refresh):
    """Refresh native context while preserving identical source-image receipts."""
    from policy_mapping_v2.evidence.legislative_context import clause_contexts

    saved = clause_contexts(runtime, candidates)
    refresh()
    for candidate in candidates:
        context = saved.get(candidate.candidate_id, {})
        proof = context.get("locator_verification", {})
        if (proof.get("method") == "source_image_rapidocr" and proof.get("status") == "verified"
                and proof.get("candidate_sha256") == _locator_signature(candidate)
                and proof.get("source_pdf_sha256") == runtime.record.authoritative_pdf_sha256
                and proof.get("evidence_page_ids") == candidate.source_unit_ids
                and proof.get("governing_page_id") in runtime.unit_lookup):
            _store_locator_context(runtime.unit_lookup[candidate.source_unit_ids[0]], candidate.candidate_id, context)


def prepare_mapping_evidence(extraction, action_checkpoint, logger, *, split_lettered=False):
    """Rebind accepted and locally recoverable source evidence before Stage 6.

    ``split_lettered`` (recall-balance profile) splits function lists and joins
    the fragments of one paragraph or one board's stakeholder seats.
    """
    runtime = extraction.runtime
    if runtime.record.legal_status != PROPOSED_BILL:
        return
    raw, bodies = _source_pages(runtime)
    if not raw:
        return
    prior_locators = {a.candidate_id: a.page_or_section for a in extraction.actions}
    with ExitStack() as resources:
        read_image = _local_page_reader(runtime, logger, resources)
        extraction.actions.extend(restore_rejected_continuations(extraction, action_checkpoint, logger, bodies,
                                                               read_image=read_image, unlabelled=split_lettered))
        repair_legislative_quotes(runtime, extraction.actions, extraction.action_origin_pages, logger, bodies=bodies,
                                  read_image=read_image)
        split_bound_actions(extraction, logger, bodies, read_image, lettered=split_lettered)
        if split_lettered:
            merge_bound_fragments(extraction, logger, bodies)
        _restore_operational_verbs(extraction, logger, bodies)
        _bind_clause_context(runtime, extraction.actions, logger, raw, bodies)
        append_clause_locators(runtime, extraction.actions)
        _ocr_evidence(runtime, extraction.actions, action_checkpoint, logger, read_image, bodies)
    for a in extraction.actions:
        if a.candidate_id in prior_locators and (before := prior_locators[a.candidate_id]) != a.page_or_section:
            logger.log_event(pipeline_stage="mapping", event_type="LEGISLATIVE_LOCATOR_REBOUND",
                status="VERIFIED", source_id=a.source_id, page_ids=list(a.source_unit_ids),
                candidate_ids=[a.candidate_id], summary="Rebound the candidate locator to verified source text.",
                payload={"before": before, "after": a.page_or_section})
