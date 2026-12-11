"""Conservative recovery of independent commitments from frozen plan prose."""

import re

from policy_mapping_v2.core.schemas import Domain, InstrumentType, TargetContext
from policy_mapping_v2.evidence.legislative_context import is_proposal
from policy_mapping_v2.evidence.prose_evidence import unique_source_interval
from policy_mapping_v2.evidence.table_routing import tables

VERSION = 'prose-plan-coverage-1'
REPAIR_VERSION = 'prose-plan-repairs-1'

_LAND_FACILITATION = (
    r'The policy will facilitate the process of land administration, '
    r'(?P<registry>the (?:computerisation|computerization|digitisation|digitization) of land registries), '
    r'(?P<spatial>the establishment of (?:national )?spatial data infrastructure '
    r'(?:in order )?to track land[- ]use patterns), and '
    r'(?P<justice>the introduction of an? (?:enhanced |improved )?legal framework for '
    r'(?:faster )?resolution of land disputes)\.')
_LAND_POLICY = re.compile(
    r'(?P<policy>an? (?:national |agricultural )?land[- ]use policy), which,? therefore,? '
    r'needs to be completed[^.]*\. (?P<facilitation>' + _LAND_FACILITATION + ')', re.I)
_LAND_ITEM = re.compile(r'^the (?:computer|digit|establishment|introduction)', re.I)
_DIRECT_LAND_ACTIONS = {
    'registry': (r'^(?:computeri[sz]e|digiti[sz]e) (?:the )?land registries[.]?$',
                 Domain.DATA, InstrumentType.DATA_SYSTEM),
    'spatial': (r'^establish (?:the )?(?:national )?spatial data infrastructure'
                r'(?: (?:in order to track|to track|for tracking) land[- ]use patterns)?[.]?$',
                Domain.DATA, InstrumentType.DATA_SYSTEM),
    'justice': (r'^introduce an? (?:enhanced |improved )?legal framework for (?:faster )?'
                r'resolution of land disputes[.]?$', Domain.INCLUSIVE_POLICIES, InstrumentType.VISION),
}
_ZONE_PACKAGE = re.compile(
    r'\b(?:the )?planning and implementation of (?:\d+\s*[-–]\s*\d+\s+)?'
    r'disease[- ]free zones and livestock processing facilities (?P<purpose>to enable [^.]+)\.', re.I)
_DOMESTIC_PROCESSING = re.compile(r'There will be more domestic processing of these products[^.]*\.', re.I)
_LIVESTOCK_PRODUCTS = re.compile(r'\b(?:meat|hides?|skins?|milk|dairy|livestock products)\b', re.I)
_LAND_INVENTORY = re.compile(
    r'(?:(?:the )?Land Cover and Land[- ]Use Mapping Initiative\s*(?:[:–—-]\s*)+(?:comprehensively )?mapping|'
    r'(?:(?:the (?:government|programme|plan|initiative) will )?(?:comprehensively )?map)) '
    r'(?:land[- ]use patterns|land cover(?: and land[- ]use patterns)?)\b[^.\n]{0,80}\.', re.I)
_DELIVERY = r'(?:build|establish|provide|construct|rehabilitate)'
_MINIMUM = re.compile(
    rf'^{_DELIVERY} at least '
    r'(?P<count>[1-9]\d{0,7}|one|two|three|four|five|six|seven|eight|nine|ten) '
    r'(?P<facility>[a-z][a-z -]{2,80}?) in each (?P<denominator>constituency|district|county|'
    r'village|community|municipality|ward|region|province|school|facility|farm|household)'
    r'(?: in (?:the )?(?P<area>[a-z][a-z -]{2,80}?))?(?= to | for |[;,.]|$)', re.I)
_FLAGSHIP_LIST = re.compile(
    r'(?:^|\n\s*\n)The flagship(?: [^\n:]{1,120}?)? projects for (?P<year>20\d{2}) '
    r'(?:are(?: to)?|will involve):[ \t]*\n', re.I)
_BULLET = re.compile(r'^(?:square6|[•▪–-])(?:\s+|$)')
_ACCESS_LIST = re.compile(
    r'\b(?:another|an) initiative aims to expand access[^.:\n]{0,140}, including:\s*'
    r'(?P<items>[^.\n]{0,1000})\.', re.I)
_JUSTICE = re.compile(
    r'^(?:and\s+)?(?P<measure>(?P<verb>attaining|achieving|ensuring) '
    r'gender (?:parity|equality) (?:and fairness )?in the delivery of justice)$', re.I)
_SCHOOL_ACCESS = re.compile(
    r'^(?:increasing|expanding|raising) (?:primary |secondary )?school enro(?:l|ll)ment '
    r'(?:for|among) [^.;]{0,130}\b(?:rural|pastoral|nomadic)\b[^.;]{0,100}$', re.I)
_TIER = re.compile(r'''['"“‘]?(tier\s+\d+)['"”’]? retail markets?\b''', re.I)
_HUBS = re.compile(
    r'\bproducer business groups\b[^.\n]{0,240}\b(?:feed|supply)\b'
    r'[^.\n]{0,90}\bwholesale hubs\b[^.\n]{0,90}\brural areas\.', re.I)
_TIER_DEFINITION = re.compile(
    rf'\bThese hubs (?:will be|are) {_TIER.pattern} that (?:will )?'
    r'(?:provide|give) (?:the )?primary producers? (?:with )?'
    r'(?:better value|fairer prices?|(?:improved|better) market access)\b[^.\n]{0,120}\.', re.I)
_MARKET_BUILD = re.compile(
    rf'^Building of at least (?P<count>[1-9]\d*) {_TIER.pattern}'
    r'(?: \(starting with a pilot project in [^.()]{1,100}\))?[.;]?$', re.I)
_HUB_CREATION = re.compile(
    r'^Creation of at least (?P<count>[1-9]\d*) wholesale hubs and \d[\d,]*\s*[-–]\s*\d[\d,]* '
    r'Producer Business Groups(?: \(starting with a pilot project in [^.()]{1,200}\))?[.;]?$', re.I)
_DAM_BUILD = re.compile(
    r'^Construct (?P<count>[1-9]\d*) (?P<dams>(?:medium[- ]sized )?multi[- ]?purpose dams) '
    r'with (?:a total )?capacity of \d[\d.,]* (?:thousand |million |billion )?m[3³] '
    r'(?P<purpose>to supply water for [^.;]{3,100} use in (?:the )?[^.;]{3,90})[.;]?$', re.I)
_MARKET_DELIVERY = re.compile(r'^(?:build|construct|establish|create|develop)\b', re.I)
_HUB_DELIVERY = re.compile(
    r'\b(?:creat(?:e|ion of)|construct(?:ion of)?|establish(?:ment of)?|build(?:ing)?)\s+'
    r'(?:at least \d+ )?(?:the )?(?:large )?(?:rural )?wholesale hubs\b', re.I)
_RURAL = re.compile(r'\b(?:rural|nomadic|pastoral)\b', re.I)
_CONDITIONAL = re.compile(
    r'\b(?:if|unless|subject to|provided that|depending on|where feasible|where possible|excluding|except)\b',
    re.I)

_COUNTS = dict(zip('one two three four five six seven eight nine ten'.split(), range(1, 11)))
_ZONE = 'disease free zone'
_PROCESSING = 'livestock processing facilit'


def apply_profile(profile):
    """Freeze the new guidance without changing the previous profile snapshots."""
    profile['plan_commitments_version'] = VERSION
    profile['plan_commitment_repairs_version'] = REPAIR_VERSION
    assessment = {
        '0H': 'Compare separate operational land-registry digitisation and spatial land-use monitoring '
              'infrastructure as natural-resource data measures. A land-use policy by itself remains '
              'a land-governance measure. Apply the underlying rights, use or monitoring requirement.',
        '1C': 'A commitment to implement livestock disease-free zones directly delivers disease control, '
              'even with an export objective. Assess this separately from co-listed processing facilities. '
              'A study, recommendation or coordination-only function does not establish a zone.',
        '3L': 'An exact same-programme definition tying the named facility to producer aggregation and '
              'direct primary-producer benefit can establish the scope of its construction and numeric '
              'targets. Check the common facility identity and beneficiary proof. General retail, export '
              'or consumer infrastructure still needs evidence of direct farmer benefit. Link separately '
              'stated facility aliases to the same programme and avoid adding overlapping facility counts.',
        '6O': 'A public-private partnership for ordinary water and sanitation services needs positive '
              'evidence of a qualifying soil, water-resource, agricultural or rural purpose for that '
              'measure. Unknown geography and unrelated water objectives in the same section do not '
              'supply that evidence.',
        '9A': 'A concrete commitment to gender parity or equal treatment in the delivery of justice '
              'is a rights and justice safeguard for the protected group. Compare an explicit legal '
              'mechanism for resolving land disputes under this Action. General equality aspirations, '
              'election reform and institutional capacity alone still do not qualify.',
        '9B': 'A commitment to increase formal school participation for identified rural, pastoral or '
              'nomadic communities can meet the equitable education-access pathway without a parallel '
              'teaching-quality standard. A target for school provision needs the same scope. Generic '
              'enrolment, urban-only access and agricultural extension alone remain outside this Action.',
    }
    for row in profile['roadmap']:
        number = row['roadmap_action_number']
        if number in assessment:
            version = REPAIR_VERSION if number == '6O' else VERSION
            row['minimum_match_rule'] += f' Verified plan interpretation ({version}): {assessment[number]}'
    actions = (
        'For operative plan prose, identify independently deliverable commitments inside a sentence, '
        'including coordinated items under one governing verb. Keep each item’s conditions and force. '
        'Keep objects and steps together when they are part of one intervention. Scan each item in an '
        'inline list separately, including the last item. Distinguish actual commitments from diagnoses, '
        'examples, historical counts and exploratory options. An outcome figure without an independently '
        'stated delivery mechanism belongs in target screening. Keep recurring metrics out of duplicate '
        'action rows when they describe the same intervention. An explicit numeric commitment to build, '
        'construct or establish a facility can also contain a distinct delivery action. Preserve the '
        'source verb, including an explicitly limited enabling role, after splitting an action.'
    )
    targets = (
        'Read implementation bullets and prose independently of the action list. A stated minimum count '
        'per constituency, district or other unit is a target in its own right. Preserve the minimum, '
        'denominator and affected geography. Use a deadline only when explicitly controlling the target. '
        'Never multiply by an inferred number of units or use earlier observed counts as targets.'
    )
    for name, instructions in (('action_extraction', actions), ('target_extraction', targets),
                               ('omission_audit', actions + '\n' + targets),
                               ('zero_row_challenge', actions + '\n' + targets)):
        profile['instructions'][name] += '\n\n' + instructions
    for name in ('omission_audit', 'zero_row_challenge'):
        profile['instructions'][name] += (
            '\nA shared source quote does not cover every intervention it mentions. Compare the existing '
            'candidate wording and target fields with each separately deliverable commitment. For a '
            'genuine addition, cite its narrowest sufficient source span. An action row alone does not '
            'cover a separately stated numeric target, and a numeric target alone does not cover an '
            'explicitly stated delivery action. For a source repair ticket, check the cited defect in '
            'the wording against the source and return a correction when supported.'
        )
    interpretation = (
        'For verified prose programme context, use the quoted governing text only for the identified '
        'commitment. Check the linkage and exact beneficiary scope. Co-listed interventions do not '
        'supply each other’s qualifiers. A suggested comparison is neither approval nor a stronger '
        'match by default. Keep standalone exclusions and the normal specific-action checks.'
    )
    for name in ('action_matching', 'target_matching', 'mapping_validation'):
        profile['instructions'][name] += '\n\n' + interpretation


def _prose(unit):
    return unit is not None and not unit.unreadable and not tables(unit.metadata)


def _owned_interval(runtime, candidate, origins=None):
    if len(candidate.source_unit_ids) != 1:
        return None
    page_id = candidate.source_unit_ids[0]
    unit = runtime.unit_lookup.get(page_id)
    if not _prose(unit) or origins is not None and page_id not in origins.get(candidate.origin_chunk_id, ()):
        return None
    interval = unique_source_interval(candidate.evidence_quote, unit.text)
    return (unit, interval) if interval else None


def _words(text):
    return ' '.join(re.findall(r'\w+', text.casefold()))


def _facility_key(text):
    return re.sub(r'\b(schools|centres|centers|facilities|clinics|hospitals|wells|markets)\b',
                  lambda m: 'facility' if m[0] == 'facilities' else m[0][:-1], _words(text))


def _land_actions(quote, wording):
    match = _LAND_POLICY.search(quote)
    if not match or not all(term in wording for term in ('land registr', 'spatial data', 'land dispute')):
        return ()
    # Decline to edit a longer candidate when the independent package does not
    # account for all its source evidence.
    if quote[match.end():].strip() or quote[:match.start()].casefold() not in (
            '', 'this transformation is dependent on ', 'implementation depends on '):
        return ()
    return [
        (f'Complete {match["policy"]} to facilitate land administration.',
         Domain.SOIL_WATER, InstrumentType.VISION, quote[:match.start('registry')].rstrip(' ,')),
        (f'Facilitate {match["registry"]}.', Domain.DATA, InstrumentType.DATA_SYSTEM, match['registry']),
        (f'Facilitate {match["spatial"]}.', Domain.DATA, InstrumentType.DATA_SYSTEM, match['spatial']),
        (f'Facilitate {match["justice"]}.', Domain.INCLUSIVE_POLICIES, InstrumentType.VISION, match['justice']),
    ]


def land_wording_repair(runtime, action, origins):
    """Recover the governing enabling verb for a single already-separated item."""
    if action.terminology_check_required:
        return None
    for part, (pattern, domain, instrument) in _DIRECT_LAND_ACTIONS.items():
        if not re.fullmatch(pattern, action.policy_action, re.I):
            continue
        owned = _owned_interval(runtime, action, origins)
        if not owned:
            return None
        unit, interval = owned
        quote = ' '.join(unit.text[slice(*interval)].split())
        for paragraph in re.split(r'\n\s*\n', unit.text):
            package = _LAND_POLICY.search(' '.join(paragraph.split()))
            if (not package or _CONDITIONAL.search(package[0]) or _words(quote) not in {
                    _words(package[part]), _words(package['facilitation'])}):
                continue
            evidence = package[part]
            if not unique_source_interval(evidence, unit.text):
                return None
            wording = f'Facilitate {evidence}.'
            return action.model_copy(update={
                'policy_action': wording, 'atomic_measure': wording, 'evidence_quote': evidence,
                'domain': domain, 'instrument_type': instrument,
                'extraction_explanation': 'Preserved the source’s governing facilitation commitment.',
            })
    return None


def _processing_action(match, tail):
    """Keep the facility's explicit product and purpose when separating the package."""
    purpose = match['purpose']
    if not _LIVESTOCK_PRODUCTS.search(purpose):
        return None
    return f'Plan and implement livestock processing facilities {purpose}.' + (f' {tail}' if tail else '')


def _zone_actions(quote, wording, *, preserve_purpose=False):
    match = _ZONE_PACKAGE.match(quote)
    if not match or _ZONE not in wording or _PROCESSING not in wording:
        return ()
    tail = quote[match.end():].strip()
    if tail and not _DOMESTIC_PROCESSING.fullmatch(tail):
        return ()
    processing = _processing_action(match, tail) if preserve_purpose else None
    return [
        ('Plan and implement livestock disease-free zones.', Domain.LIVESTOCK,
         InstrumentType.PUBLIC_INVESTMENT, match[0]),
        (processing or 'Plan and implement livestock processing facilities.', Domain.LIVESTOCK,
         InstrumentType.VISION if processing else InstrumentType.PUBLIC_INVESTMENT, quote),
    ]


def _has_action(runtime, actions, candidate, description, quote, origins):
    wanted = _words(description)
    for other in actions:
        if other is candidate or other.source_unit_ids != candidate.source_unit_ids:
            continue
        wording = _words(other.policy_action)
        other_quote = _words(other.evidence_quote)
        if _words(quote) not in other_quote and other_quote not in _words(quote):
            continue
        if not _owned_interval(runtime, other, origins):
            continue
        if wording == wanted:
            return True
        if _ZONE in wanted or _PROCESSING in wanted:
            term = _ZONE if _ZONE in wanted else _PROCESSING
            if term in wording and not all(key in wording for key in (_ZONE, _PROCESSING)):
                return True
        elif any(key in wanted and key in wording for key in ('land registr', 'spatial data', 'land dispute')):
            if sum(key in wording for key in ('land registr', 'spatial data', 'land dispute')) == 1:
                return True
    return False


def _deadline(unit, start):
    # A dated introductory list governs its bullets only. A paragraph or section
    # break terminates the linkage. No date is inferred from the document title.
    prefix = unit.text[:start]
    matches = list(_FLAGSHIP_LIST.finditer(prefix))
    if not matches:
        return None
    heading = matches[-1]
    bullets = [part.strip() for part in re.split(r'\n\s*\n', prefix[heading.end():]) if part.strip()]
    if bullets and _BULLET.fullmatch(bullets[-1]) and all(_BULLET.match(part) for part in bullets[:-1]):
        return heading['year']
    return None


def _minimum_target(action, unit, interval, existing):
    quote = unit.text[slice(*interval)]
    source = ' '.join(quote.split())
    match = _MINIMUM.match(source)
    if not match or _CONDITIONAL.search(source):
        return None
    tail = source[match.end():]
    if tail and not re.fullmatch(r'(?: to (?:ensure|support|improve|reduce|increase) [^;.?!]+)?[.;]?', tail, re.I):
        return None
    facility = match['facility']
    facility_key = _facility_key(facility)
    # Tie the numeric statement to the action. A different facility in the
    # same quote must be reviewed normally by the target extractor.
    if (not re.match(rf'^{_DELIVERY}\b', action.policy_action, re.I)
            or facility_key not in _facility_key(action.policy_action)):
        return None
    count = _COUNTS.get(match['count'].lower()) or int(match['count'])
    denominator = match['denominator']
    area = match['area']
    deadline = _deadline(unit, interval[0])
    if any(item.source_unit_ids == action.source_unit_ids
           and item.target_numeric_value == count
           and facility_key in _facility_key(f'{item.target_description} {item.units}')
           and denominator in _words(f'{item.target} {item.units}').split()
           and (not area or _words(area) in _words(f'{item.target} {item.beneficiary_or_coverage} {item.units}'))
           and (known := unique_source_interval(item.evidence_quote, unit.text))
           and known[0] <= interval[0] < known[1]
           for item in existing):
        return None
    label = f'{facility} per {denominator}'
    domain = action.domain
    if _RURAL.search(area or '') and re.search(r'\b(?:primary|secondary) schools?\b', facility, re.I):
        domain = Domain.INCLUSIVE_POLICIES
    return dict(
        domain=domain, target_description=label[0].upper() + label[1:],
        target=f'At least {count} {facility} per {denominator}' + (f' in {area}' if area else ''),
        target_numeric_value=count, units=label, by_when=deadline,
        target_context=TargetContext.ABSOLUTE_INCREASE_TARGET,
        beneficiary_or_coverage=area or f'Each {denominator}', evidence_quote=quote,
        page_or_section=unit.locator, source_unit_ids=[unit.unit_id],
        atomic_measure=label, extraction_explanation='Explicit per-unit minimum from an owned source action.',
    )


def _justice_actions(unit, actions):
    for passage in _ACCESS_LIST.finditer(unit.text):
        for item in passage['items'].split(';'):
            match = _JUSTICE.fullmatch(item.strip())
            if not match:
                continue
            quote = match['measure']
            # Retain the governing initiative and exact wording in the audit.
            # The candidate uses the independent operative item only.
            if not unique_source_interval(quote, unit.text):
                continue
            if any(unit.unit_id in action.source_unit_ids
                   and 'gender' in _words(action.policy_action)
                   and 'justice' in _words(action.policy_action)
                   and _words(quote) in _words(action.evidence_quote) for action in actions):
                continue
            verb = {'attaining': 'Attain', 'achieving': 'Achieve', 'ensuring': 'Ensure'}[match['verb'].lower()]
            wording = verb + quote[len(match['verb']):]
            yield (
                dict(domain=Domain.INCLUSIVE_POLICIES, policy_action=wording,
                     instrument_type=InstrumentType.VISION, atomic_measure=wording,
                     page_or_section=unit.locator, source_unit_ids=[unit.unit_id], evidence_quote=quote,
                     extraction_explanation='Explicit justice safeguard in an operative inclusion initiative.'),
                passage[0],
            )


def _delivery_target(target, unit, interval):
    """Identify a verified count whose own bullet contains a construction or creation commitment."""
    if target.target_context != TargetContext.ABSOLUTE_INCREASE_TARGET or target.baseline_value is not None:
        return None
    quote = unit.text[slice(*interval)]
    source = ' '.join(quote.split())
    date = _deadline(unit, interval[0])
    if not date or (target.by_when and target.by_when != date) or _CONDITIONAL.search(source):
        return None
    label = _words(f'{target.target_description} {target.units}')
    if (match := _MARKET_BUILD.fullmatch(source)) and _market_context(unit, interval[0], _TIER.search(source)[1]):
        tier = _words(_TIER.search(source)[1])
        if tier + ' retail market' in label and re.fullmatch(r'(?:tier \d+ retail )?markets?', _words(target.units)):
            return ('market', match['count'], 'Build ' + source[len('Building of '):], Domain.CROPS, quote)
    if (match := _HUB_CREATION.fullmatch(source)) and _market_context(unit, interval[0]):
        if 'wholesale hub' in label and re.fullmatch(r'(?:wholesale )?hubs?', _words(target.units)):
            return ('hubs', match['count'],
                    'Establish Producer Business Groups and create the wholesale hubs they supply, principally in rural areas.',
                    Domain.CROPS, quote)
    if match := _DAM_BUILD.fullmatch(source):
        if 'dam' in label and re.fullmatch(r'(?:medium sized )?(?:multi purpose |multipurpose )?dams?', _words(target.units)):
            return ('dams', match['count'], source.rstrip('; .') + '.', Domain.SOIL_WATER, quote)
    return None


def _delivery_matches(runtime, actions, unit, interval, kind, wording, origins):
    """Check the extracted intervention itself for coverage, using only owned actions."""
    complete = False
    group = None
    programme = _market_context(unit, interval[0]) if kind == 'hubs' else ''
    hub_clause = _HUBS.search(programme)
    hub_interval = unique_source_interval(hub_clause[0], unit.text) if hub_clause else None
    object_key = ''
    if kind == 'dams':
        object_key = _words(_DAM_BUILD.fullmatch(wording)['dams']).replace('multi purpose', 'multipurpose')
    for action in actions:
        if action.source_unit_ids != [unit.unit_id] or not (owned := _owned_interval(runtime, action, origins)):
            continue
        text = action.policy_action
        _, (start, end) = owned
        same_quote = start <= interval[0] < end or interval[0] <= start < interval[1]
        if kind == 'market':
            tier = _TIER.search(text)
            complete |= bool(same_quote and _MARKET_DELIVERY.match(text) and tier and
                             _words(tier[1]) == _words(_TIER.search(wording)[1]))
        elif kind == 'dams':
            normal = _words(text).replace('multi purpose', 'multipurpose')
            complete |= bool(_MARKET_DELIVERY.match(text) and object_key in normal
                             and (same_quote or _words(wording) == _words(text)))
        else:
            linked = hub_interval and start <= hub_interval[0] and hub_interval[1] <= end
            complete |= bool(_HUB_DELIVERY.search(text) and (same_quote or linked))
            if not action.terminology_check_required and re.match(
                    r'^Establish (?:the )?Producer Business Groups\b', text, re.I
            ) and linked:
                group = action
    return complete, group


def _recover_delivery_actions(runtime, actions, targets, origins, action_chunks, next_action):
    from policy_mapping_v2.core.orchestrator import _draft_to_action_candidate
    from policy_mapping_v2.core.schemas import ExtractedPolicyActionDraft

    for target in targets:
        if target.terminology_check_required or not any(pattern.match(' '.join(target.evidence_quote.split()))
                for pattern in (_MARKET_BUILD, _HUB_CREATION, _DAM_BUILD)):
            continue
        owned = _owned_interval(runtime, target, origins['targets'])
        if not owned:
            continue
        unit, interval = owned
        if unit.unit_id not in action_chunks or not (delivery := _delivery_target(target, unit, interval)):
            continue
        kind, count, wording, domain, quote = delivery
        if int(count) != target.target_numeric_value:
            continue
        complete, group = _delivery_matches(runtime, actions, unit, interval, kind, wording, origins['actions'])
        if complete:
            continue
        explanation = 'The owned target evidence states the delivery commitment explicitly.'
        if group:
            action = group.model_copy(update={
                'policy_action': wording, 'atomic_measure': wording, 'evidence_quote': quote,
                'numeric_target_present': True, 'extraction_explanation': explanation,
            })
            actions[actions.index(group)] = action
        else:
            draft = ExtractedPolicyActionDraft(
                policy_action=wording, atomic_measure=wording, domain=domain,
                instrument_type=InstrumentType.PUBLIC_INVESTMENT if kind != 'hubs' else InstrumentType.VISION,
                evidence_quote=quote, page_or_section=unit.locator, source_unit_ids=[unit.unit_id],
                numeric_target_present=True, extraction_explanation=explanation,
            )
            action = _draft_to_action_candidate(draft, record=runtime.record,
                chunk_id=action_chunks[unit.unit_id], sequence=next_action)
            actions.append(action)
            next_action += 1
        yield action, {
            'kind': 'completed_hub_commitment' if group else 'recovered_delivery_action',
            'target_id': target.candidate_id, 'after': action.model_dump(mode='json'),
            **({'before': group.model_dump(mode='json')} if group else {}),
        }


def recover_commitments(runtime, actions, targets, origins, logger, *, followups=False, structural=False):
    """Repair only source-proven commitments, then pass them through normal evidence gates."""
    if is_proposal(runtime.record):
        return set()
    from policy_mapping_v2.core.orchestrator import _draft_to_action_candidate, _draft_to_target_candidate
    from policy_mapping_v2.core.schemas import ExtractedPolicyActionDraft, ExtractedPolicyTargetDraft

    repairs, changed_ids = [], set()
    next_action = max((int(item.candidate_id.rsplit('-A', 1)[1]) for item in actions), default=0) + 1
    next_target = max((int(item.candidate_id.rsplit('-T', 1)[1]) for item in targets), default=0) + 1
    for index, action in enumerate(actions[:]):
        if action.terminology_check_required:
            continue
        if followups and (repaired := land_wording_repair(runtime, action, origins['actions'])):
            actions[index] = repaired
            changed_ids.add(action.candidate_id)
            repairs.append({'kind': 'preserved_governing_verb', 'before': action.model_dump(mode='json'),
                            'after': repaired.model_dump(mode='json')})
            continue
        owned = _owned_interval(runtime, action, origins['actions'])
        if not owned:
            continue
        unit, interval = owned
        quote = ' '.join(unit.text[slice(*interval)].split())
        if _CONDITIONAL.search(quote):
            continue
        wording = _words(action.policy_action)
        if structural and wording == 'plan and implement livestock processing facilities':
            package = _ZONE_PACKAGE.match(quote)
            tail = quote[package.end():].strip() if package else ''
            if package and (not tail or _DOMESTIC_PROCESSING.fullmatch(tail)) and (processing := _processing_action(package, tail)):
                repaired = action.model_copy(update={'policy_action': processing, 'atomic_measure': processing,
                    'instrument_type': InstrumentType.VISION,
                    'numeric_target_present': False,
                    'extraction_explanation': 'Preserved the stated processing purpose of the separated facility.'})
                actions[index] = repaired
                changed_ids.add(action.candidate_id)
                repairs.append({'kind': 'preserved_processing_purpose', 'before': action.model_dump(mode='json'),
                                'after': repaired.model_dump(mode='json')})
                continue
        components = _land_actions(quote, wording) or _zone_actions(quote, wording, preserve_purpose=structural)
        if not components:
            continue
        # Keep the parent ID on the first component. New IDs use the existing
        # converter and share the original chunk's verified ownership.
        after = []
        for offset, (description, domain, instrument, evidence) in enumerate(components):
            if offset and _has_action(runtime, actions, action, description, evidence, origins['actions']):
                continue
            values = action.model_dump(include={'page_or_section', 'source_unit_ids', 'policy_document',
                                                'year', 'publisher'})
            draft = ExtractedPolicyActionDraft(
                **values, policy_action=description, atomic_measure=description, domain=domain,
                instrument_type=instrument, evidence_quote=evidence,
                numeric_target_present=bool(re.search(r'\d+\s*[-–]\s*\d+', evidence))
                and (not structural or _PROCESSING not in _words(description)),
                extraction_explanation='Independent implementation commitment in a shared source passage.',
            )
            sequence = int(action.candidate_id.rsplit('-A', 1)[1]) if offset == 0 else next_action
            child = _draft_to_action_candidate(draft, record=runtime.record,
                chunk_id=action.origin_chunk_id, sequence=sequence)
            if offset == 0:
                actions[index] = child
            else:
                actions.append(child)
                next_action += 1
            changed_ids.add(child.candidate_id)
            after.append(child.model_dump(mode='json'))
        repairs.append({'kind': 'split_independent_commitments', 'before': action.model_dump(mode='json'),
                        'after': after})

    action_chunks = {page: chunk for chunk, pages in origins['actions'].items() for page in pages}
    target_chunks = {page: chunk for chunk, pages in origins['targets'].items() for page in pages}
    for unit in runtime.snapshot.units:
        if not _prose(unit) or unit.unit_id not in action_chunks:
            continue
        for values, governing_text in _justice_actions(unit, actions):
            action = _draft_to_action_candidate(ExtractedPolicyActionDraft(**values), record=runtime.record,
                chunk_id=action_chunks[unit.unit_id], sequence=next_action)
            actions.append(action)
            next_action += 1
            changed_ids.add(action.candidate_id)
            repairs.append({'kind': 'recovered_justice_commitment', 'after': action.model_dump(mode='json'),
                            'governing_text': governing_text})
    for action in actions:
        # A regex cannot establish that a bare imperative is operative. Limit
        # recovery to affirmative actions already found in the screening branch.
        if not action.numeric_target_present and not _MINIMUM.match(action.evidence_quote):
            continue
        owned = _owned_interval(runtime, action, origins['actions'])
        if not owned:
            continue
        unit, interval = owned
        if unit.unit_id not in target_chunks:
            continue
        values = _minimum_target(action, unit, interval, targets)
        if values:
            target = _draft_to_target_candidate(ExtractedPolicyTargetDraft(**values), record=runtime.record,
                chunk_id=target_chunks[unit.unit_id], sequence=next_target)
            targets.append(target)
            next_target += 1
            changed_ids.add(target.candidate_id)
            repairs.append({'kind': 'recovered_per_unit_minimum', 'action_id': action.candidate_id,
                            'after': target.model_dump(mode='json')})
    if followups:
        for action, receipt in _recover_delivery_actions(runtime, actions, targets, origins, action_chunks, next_action):
            changed_ids.add(action.candidate_id)
            repairs.append(receipt)
    if repairs:
        logger.log_event(pipeline_stage='workflow_evidence', event_type='PROSE_PLAN_COMMITMENTS_RECOVERED',
            status='RECORDED', source_id=runtime.record.source_id,
            summary='Prepared separately supported plan commitments for ordinary evidence and matching checks.',
            payload={'version': REPAIR_VERSION if followups else VERSION, 'repairs': repairs})
    return changed_ids


def _market_context(unit, start, tier=None, *, complete_scope=False):
    blocks = re.split(r'\n\s*\n', unit.text[:start])
    if not _BULLET.fullmatch(blocks[-1].strip()):
        return ''
    # Cross only the directly attached project heading, dated list lead and
    # preceding bullets. Never borrow purpose from an unrelated section.
    while blocks and (not blocks[-1].strip() or _BULLET.match(blocks[-1].strip())):
        blocks.pop()
    if (len(blocks) < 3 or not re.fullmatch(r'The flagship projects for 20\d{2} (?:are|will involve):',
                                             blocks[-1].strip(), re.I)
            or not re.fullmatch(r'Flagship Projects for [^\n]{1,80}', blocks[-2].strip(), re.I)):
        return ''
    definition = _TIER_DEFINITION.search(blocks[-3])
    hubs = _HUBS.search(blocks[-3])
    if (not definition or not hubs or (tier and _words(definition[1]) != _words(tier))
            or definition.start() < hubs.end()
            or blocks[-3][hubs.end():definition.start()].strip()):
        return ''
    scope_start = hubs.start()
    if complete_scope:
        boundary = blocks[-3].rfind('. ', 0, scope_start)
        scope_start = boundary + 2 if boundary >= 0 else 0
    return blocks[-3][scope_start:definition.end()].strip()


def _inclusion_code(item):
    if _JUSTICE.fullmatch(item):
        return '9A'
    if _SCHOOL_ACCESS.fullmatch(item):
        return '9B'
    return None


def _programme_proof(unit, interval, quote, inclusion_code, hub_creation=False, *, structural=False):
    if tier := _TIER.search(quote):
        if context := _market_context(unit, interval[0], tier[1], complete_scope=structural):
            return context, ['3L']
    if hub_creation and (context := _market_context(unit, interval[0])):
        return context, ['3L']
    item = quote.strip().rstrip(';')
    if inclusion_code:
        for passage in _ACCESS_LIST.finditer(unit.text):
            items = [re.sub(r'^and\s+', '', part.strip(), flags=re.I)
                     for part in passage['items'].split(';')]
            if (passage.start('items') <= interval[0] < interval[1] <= passage.end('items')
                    and item in items):
                return unit.text[passage.start():passage.start('items')].strip(), [inclusion_code]
    if _LAND_ITEM.match(quote):
        for paragraph in re.split(r'\n\s*\n', unit.text):
            package = _LAND_POLICY.search(' '.join(paragraph.split()))
            if package and any(_words(quote) == _words(package[key])
                               for key in ('registry', 'spatial', 'justice')):
                return package[0][:package.start('registry') - package.start()].rstrip(' ,'), (
                    ['0H'] if _words(quote) != _words(package['justice']) else ['9A'])
    return '', []


def source_contexts(runtime, candidates, *, followups=False, structural=False, origins=None):
    """Bind a candidate to its own governing plan wording and optional comparison."""
    if is_proposal(runtime.record):
        return {}
    if structural:
        from policy_mapping_v2.evidence.programme_evidence import OriginalProse
        original = OriginalProse(runtime)
    contexts = {}
    for candidate in candidates:
        quote = candidate.evidence_quote
        action = getattr(candidate, 'policy_action', '')
        inventory = (structural and _LAND_INVENTORY.fullmatch(' '.join(quote.split()))
                     and not _CONDITIONAL.search(quote) and re.match(r'^(?:comprehensively )?map\b', action, re.I))
        inclusion_code = _inclusion_code(quote.strip().rstrip(';'))
        hub_creation = followups and hasattr(candidate, 'policy_action') and _HUB_CREATION.fullmatch(' '.join(quote.split()))
        if not (inclusion_code or _TIER.search(quote) or _LAND_ITEM.match(quote) or hub_creation or inventory):
            continue
        origin = origins['actions' if action else 'targets'] if origins is not None else None
        owned = _owned_interval(runtime, candidate, origin)
        if not owned and inventory and len(candidate.source_unit_ids) == 1:
            page = candidate.source_unit_ids[0]
            unit = runtime.unit_lookup.get(page)
            if (_prose(unit) and (origin is None or page in origin.get(candidate.origin_chunk_id, ()))
                    and (span := original.locked_interval(unit, quote))):
                owned = (unit, span)
        if not owned:
            continue
        unit, interval = owned
        context, comparisons = (quote, ['0L']) if inventory else _programme_proof(
            unit, interval, quote, inclusion_code, hub_creation, structural=structural and bool(action))
        if not context:
            continue
        entry = {
            'kind': 'prose_programme', 'page_id': unit.unit_id, 'activity': quote,
            'source_pdf_sha256': runtime.record.authoritative_pdf_sha256,
            'indicator': context, 'comparison_action_numbers': comparisons,
        }
        if structural and action:
            linked = []
            if _TIER.search(quote) and comparisons == ['3L']:
                linked = [context]
            elif _LAND_ITEM.match(quote):
                for match in _LAND_POLICY.finditer(' '.join(unit.text.split())):
                    if any(_words(quote) == _words(match[key]) for key in ('registry', 'spatial', 'justice')):
                        linked = [match['facilitation']]
                        break
            if (inventory or linked) and (proof := original.bundle(unit, candidate, linked)):
                entry['verified_prose_evidence'] = proof
                if inventory:
                    entry['verified_fallback'] = {'specific': '0H', 'alternative': '0L'}
            elif inventory:
                continue
        contexts[candidate.candidate_id] = entry
    return contexts
