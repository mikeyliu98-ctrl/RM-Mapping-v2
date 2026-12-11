"""Mechanical response repairs that never turn an exclusion into an inclusion."""

import re

from policy_mapping_v2.evidence.table_routing import preserve_periods


VALIDATION_OUTPUTS = {
    'MappingValidationOutput', 'MappingShortlistRevalidationOutput',
    'MappingConflictArbitrationOutput',
}


def normalize_policy_response(value, output_model, *, scale_baselines=False, target_context=False):
    result, changes = preserve_periods(value)
    def normalize_years(node, path=''):
        if isinstance(node, list):
            for index, child in enumerate(node):
                normalize_years(child, f'{path}/{index}')
        elif isinstance(node, dict):
            for key, child in node.items():
                pointer = f'{path}/{key}'
                if key in {'year', 'by_when', 'baseline_year'} and isinstance(child, str):
                    match = re.fullmatch(r'\s*(\d{4})\s*([-–—/])\s*(\d{4})\s*', child)
                    if match:
                        separator = '-' if match[2] == '—' else match[2]
                        normalized = match[1] + separator + match[3]
                        if normalized != child:
                            node[key] = normalized
                            changes.append({'field': pointer, 'source_value': child,
                                'normalized_value': normalized, 'reason_code': 'YEAR_RANGE_FORMAT_NORMALIZED',
                                'reason': 'Remove separator whitespace; preserve both complete years and all source wording'})
                normalize_years(node[key], pointer)
    normalize_years(result)
    if scale_baselines:
        def scale(node, path=''):
            if isinstance(node,list):
                for i,item in enumerate(node):scale(item,f'{path}/{i}')
            elif isinstance(node,dict):
                baseline=node.get('baseline_value')
                is_target='target_description' in node or 'proposed_target_description' in node
                scaled_units=re.search(r'\b(?:million|billion)s?\b',str(node.get('units','')),re.I)
                if is_target and not scaled_units and isinstance(baseline,(float,int)) and not isinstance(baseline,bool):
                    quote=str(node.get('evidence_quote',node.get('evidence_span','')))
                    found=list(re.finditer(r'(?<![\d.])([\d,]+(?:\.\d+)?)\s*(million|billion)s?\b',quote,re.I))
                    same=[m for m in found if float(m[1].replace(',',''))==baseline]
                    # More than one scaled number leaves baseline attribution
                    # uncertain. Preserve it for source review, never guess.
                    if len(found)==len(same)==1 and baseline>=0:
                        normalized=baseline*(1000000 if same[0][2].lower()=='million' else 1000000000)
                        node['baseline_value']=normalized
                        note='Baseline magnitude normalized from explicit source wording: '+same[0][0]+'. Baseline population/quantity units remain distinct from percentage target units.'
                        notes=(str(node.get('audit_notes',''))+' '+note).strip()
                        if len(notes)<=2500:
                            node['audit_notes']=notes
                        changes.append({'field':path+'/baseline_value','source_value':baseline,
                            'normalized_value':normalized,'source_span':same[0][0],
                            'reason_code':'EXPLICIT_BASELINE_MULTIPLIER_NORMALIZED'})
                for key,item in node.items():scale(item,path+'/'+key)
        scale(result)
    normalize_number_words(result, changes)
    if target_context:
        split_compound_targets(result, changes)
        normalize_target_context(result, changes)
    if output_model.__name__ not in VALIDATION_OUTPUTS:
        return result, changes

    def visit(node, path=''):
        if isinstance(node, list):
            for index, child in enumerate(node):
                visit(child, f'{path}/{index}')
        elif isinstance(node, dict):
            # This is the precise invalid legacy case. Do not infer a rejection
            # from a conflicting APPROVE, or change any inclusion or explanation.
            if (node.get('candidate_id') and node.get('decision') == 'REJECT'
                    and node.get('validated_outcome') == 'EXCLUDE'
                    and node.get('roadmap_action_number')):
                for field in ('roadmap_action_number', 'second_roadmap_action_number'):
                    if node.get(field) is not None:
                        changes.append({'field': f'{path}/{field}',
                            'source_value': node[field], 'normalized_value': None,
                            'reason_code': 'EXCLUDED_LINKAGE_CLEARED',
                            'reason': 'Preserve explicit REJECT/EXCLUDE; excluded decisions cannot carry a Roadmap linkage'})
                        node[field] = None
            for key, child in node.items():
                visit(child, f'{path}/{key}')
    visit(result)
    return result, changes


# Number-word repair (target-number-words-1). A model sometimes writes "Build one free trade
# port" in the ``target`` field, which the schema rejects because ``target`` must carry a
# numeral. When exactly one cardinal word in a digit-free ``target`` equals the candidate's own
# ``target_numeric_value``, write that word as digits. Nothing is inferred: a mismatch, several
# number words or a missing numeric value leave the field unchanged for the validator to reject.
_UNITS = {'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6, 'seven': 7, 'eight': 8,
          'nine': 9, 'ten': 10, 'eleven': 11, 'twelve': 12, 'thirteen': 13, 'fourteen': 14,
          'fifteen': 15, 'sixteen': 16, 'seventeen': 17, 'eighteen': 18, 'nineteen': 19,
          'twenty': 20, 'thirty': 30, 'forty': 40, 'fifty': 50, 'sixty': 60, 'seventy': 70,
          'eighty': 80, 'ninety': 90, 'hundred': 100, 'thousand': 1000}
_NUMBER_WORD = re.compile(r'\b(' + '|'.join(sorted(_UNITS, key=len, reverse=True)) + r')\b', re.I)
_SCALES = {'hundred': 100, 'thousand': 1_000, 'million': 1_000_000, 'billion': 1_000_000_000}
_SCALED_WORD = re.compile(r'\b(a|an|one|two|three|four|five|six|seven|eight|nine|ten)\s+(hundred|thousand|million|billion)\b',
                          re.I)


def normalize_number_words(node, changes, path=''):
    if isinstance(node, list):
        for index, child in enumerate(node):
            normalize_number_words(child, changes, f'{path}/{index}')
        return
    if not isinstance(node, dict):
        return
    is_target = 'target_description' in node or 'proposed_target_description' in node
    target, value = node.get('target'), node.get('target_numeric_value')
    if (is_target and isinstance(target, str) and not re.search(r'\d', target)
            and isinstance(value, (int, float)) and not isinstance(value, bool)):
        scaled = _SCALED_WORD.search(target)
        if scaled:
            # "a million hectares" (plan-robustness-1): one scaled amount, written with digits.
            count = 1 if scaled.group(1).lower() in {'a', 'an', 'one'} else _UNITS[scaled.group(1).lower()]
            scale = _SCALES[scaled.group(2).lower()]
            if float(value) in {float(count * scale), float(count)} and len(_SCALED_WORD.findall(target)) == 1:
                digits = f'{count} {scaled.group(2).lower()}'
                normalized = target[:scaled.start()] + digits + target[scaled.end():]
                node['target'] = normalized
                changes.append({'field': f'{path}/target', 'source_value': target,
                    'normalized_value': normalized, 'reason_code': 'TARGET_NUMBER_WORD_NORMALIZED',
                    'reason': 'The only scaled number phrase equals target_numeric_value; written as digits. '
                              'No value inferred.'})
                for key, child in node.items():
                    normalize_number_words(child, changes, f'{path}/{key}')
                return
        words = _NUMBER_WORD.findall(target)
        if len(words) == 1 and float(_UNITS[words[0].lower()]) == float(value):
            digits = str(int(value)) if float(value).is_integer() else str(value)
            normalized = _NUMBER_WORD.sub(digits, target, count=1)
            node['target'] = normalized
            changes.append({'field': f'{path}/target', 'source_value': target,
                'normalized_value': normalized, 'reason_code': 'TARGET_NUMBER_WORD_NORMALIZED',
                'reason': 'The only number word equals target_numeric_value; written as digits. No value inferred.'})
    for key, child in node.items():
        normalize_number_words(child, changes, f'{path}/{key}')


# Item quarantine (extraction-item-quarantine-1). Before this, one invalid candidate made the
# whole page response fail validation, every valid candidate on those pages was lost, and the
# 100% page-coverage gate then failed Stages 5-8 (Kenya Vision 2030 run 2026-11-25_23-33-15,
# p. 18). Retries repeat the same content, so they cannot clear such an error. On the final
# attempt only, when every validation error lies inside one listed candidate, those candidates
# become visible HUMAN_REVIEW_REQUIRED screening rejections carrying the exact error and their
# original evidence, and the valid candidates are kept. Completion, page and schema errors are
# never quarantined.
EXTRACTION_ITEM_LISTS = {'ChunkTargetExtractionOutput': ('targets', 'policy_target'),
                         'ChunkActionExtractionOutput': ('actions', 'policy_action')}


def quarantine_invalid_items(values, output_model, error):
    """Return (values, changes) with invalid extraction items moved to rejections, or None."""
    spec = EXTRACTION_ITEM_LISTS.get(output_model.__name__)
    errors = getattr(error, 'errors', None)
    if spec is None or not callable(errors) or not isinstance(values, dict):
        return None
    field, candidate_type = spec
    items = values.get(field)
    if not isinstance(items, list):
        return None
    bad = {}
    for detail in errors():
        loc = detail.get('loc', ())
        if len(loc) < 2 or loc[0] != field or not isinstance(loc[1], int) or not 0 <= loc[1] < len(items):
            return None
        bad.setdefault(loc[1], []).append(f"{'.'.join(str(part) for part in loc[2:])}: {detail.get('msg', '')}")
    if not bad:
        return None
    kept, rejected, changes = [], list(values.get('rejected_candidates') or []), []
    for index, item in enumerate(items):
        if index not in bad:
            kept.append(item)
            continue
        item = item if isinstance(item, dict) else {}
        label = (item.get('proposed_target_description') or item.get('target_description')
                 or item.get('proposed_policy_action') or item.get('policy_action') or '')
        reason = '; '.join(bad[index])
        pages = item.get('page_ids') or item.get('source_unit_ids') or []
        rejected.append({
            'candidate_type': candidate_type,
            'evidence_quote': str(item.get('evidence_span') or item.get('evidence_quote') or '')[:10000],
            'page_or_section': str(item.get('locator') or item.get('page_or_section') or '')[:500],
            'source_unit_ids': [str(page) for page in pages] if isinstance(pages, list) else [],
            'rejection_code': 'HUMAN_REVIEW_REQUIRED',
            'explanation': (f'Schema quarantine: candidate "{label}" failed output validation ({reason}). '
                            'Kept for review; valid candidates on the same pages were preserved.')[:4000],
        })
        changes.append({'field': f'/{field}/{index}', 'source_value': label, 'normalized_value': None,
                        'reason_code': 'INVALID_CANDIDATE_QUARANTINED', 'reason': reason})
    repaired = dict(values)
    repaired[field] = kept
    repaired['rejected_candidates'] = rejected
    return repaired, changes


# Target-context repair (recall-balance-v5). Agent 2 labelled counts of new things ("22 dams",
# "600 stations") as "Absolute increase from the baseline" with no baseline; Agent 5 then rejected
# three valid targets for that field alone (Kenya Vision 2030 run 2026-11-25_23-57-38). A
# "from the baseline" context needs a stated baseline or an added/removed amount in the wording.
_ADDED_AMOUNT = re.compile(r'\b(?:additional|more|extra|further|another|uncultivated|newly|'
                           r'(?:increase|rise|grow|reduce|decrease|cut|lower)\w*\s+by(?!\s+(?:19|20)\d{2}\b)|'
                           r'by\s+(?:about\s+)?(?!(?:19|20)\d{2}\b)\d)', re.I)
_FROM_BASELINE = {'Absolute increase from the baseline': 'Absolute increase target value',
                  'Absolute decrease from the baseline': 'Absolute decrease target value'}


def normalize_target_context(node, changes, path=''):
    if isinstance(node, list):
        for index, child in enumerate(node):
            normalize_target_context(child, changes, f'{path}/{index}')
        return
    if not isinstance(node, dict):
        return
    for key in ('proposed_target_context', 'target_context'):
        context = node.get(key)
        if context in _FROM_BASELINE and node.get('baseline_value') in (None, ''):
            wording = ' '.join(str(node.get(field) or '') for field in (
                'target', 'evidence_span', 'evidence_quote'))
            if not _ADDED_AMOUNT.search(wording):
                node[key] = _FROM_BASELINE[context]
                changes.append({'field': f'{path}/{key}', 'source_value': context,
                    'normalized_value': node[key], 'reason_code': 'TARGET_CONTEXT_ENDPOINT_NORMALIZED',
                    'reason': 'No baseline and no added-amount wording: an endpoint or count, not a change from baseline.'})
    for key, child in node.items():
        normalize_target_context(child, changes, f'{path}/{key}')


# Compound-target split (recall-balance-v5). Agent 2 kept ranges ("4-5 Disease Free Zones") and
# count-plus-capacity pairs ("22 dams with a total capacity of 2 billion m3") in one row, putting the
# second quantity into ``units`` ("Disease Free Zones; range 4-5"). Agent 2 rules section 6 require separate
# candidates. Python splits only these two exact shapes, with every value taken from the source wording;
# anything else is left as it is.
_NUM = r'(\d[\d,]*(?:\.\d+)?)'
_RANGE = re.compile(_NUM + r'\s*(?:-|\u2013|\u2014)\s*' + _NUM)
_MULTIPLIER = {'thousand': 1e3, 'million': 1e6, 'billion': 1e9}
_CAPACITY = re.compile(r'(?P<count>\d[\d,]*)\s+(?P<noun>[A-Za-z][A-Za-z\- ]*?)\s+with\s+(?:an?\s+)?'
                       r'(?:(?P<kind>total|storage|installed|combined|generating)\s+)?capacity\s+of\s+'
                       r'(?P<value>\d[\d,]*(?:\.\d+)?)\s*(?P<mult>thousand|million|billion)?\s*'
                       r'(?P<unit>m3|m\u00b3|cubic met(?:re|er)s?|MW|GW|kW|megawatts?|litres?|liters?|tonnes?|hectares?|ha)\b', re.I)


def _number(text):
    return float(text.replace(',', ''))


def _is_year(value):
    return value.is_integer() and 1900 <= value <= 2100


def _clean_units(units, fragment):
    return re.sub(r'\s*;\s*' + re.escape(fragment) + r'.*$', '', str(units or '')).strip() or str(units or '')


def _split_target(node):
    """Two target dicts for a range or count+capacity target, or None."""
    target, value = str(node.get('target') or ''), node.get('target_numeric_value')
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    description_key = 'proposed_target_description' if 'proposed_target_description' in node else 'target_description'
    capacity = _CAPACITY.search(target)
    if capacity:
        count = _number(capacity['count'])
        if float(value) != count:
            return None
        amount = _number(capacity['value']) * _MULTIPLIER.get((capacity['mult'] or '').lower(), 1)
        unit = 'm\u00b3' if capacity['unit'].lower() in {'m3', 'm\u00b3'} or 'cubic' in capacity['unit'].lower() else capacity['unit']
        kind = (capacity['kind'] + ' ' if capacity['kind'] else '').lower()
        first = {**node, 'target': target[:capacity.start()] + capacity['count'] + ' ' + capacity['noun'].strip(),
                 'units': capacity['noun'].strip()}
        second = {**node, description_key: f"{node.get(description_key, '').rstrip('.')}: {kind}capacity",
                  'target': f"{capacity['value']} {(capacity['mult'] + ' ') if capacity['mult'] else ''}{unit} {kind}capacity",
                  'target_numeric_value': amount, 'units': unit}
        return [first, second], 'TARGET_COUNT_CAPACITY_SPLIT'
    for match in _RANGE.finditer(target):
        low, high = _number(match[1]), _number(match[2])
        if _is_year(low) or _is_year(high) or not low < high or float(value) not in (low, high):
            continue
        if re.search(r'\bfrom\s*$', target[:match.start()], re.I) or node.get('baseline_value') == low:
            continue  # a baseline-to-target change, not a range
        pieces = []
        for bound, number, label in (('lower', low, match[1]), ('upper', high, match[2])):
            pieces.append({**node, 'target': target[:match.start()] + label + target[match.end():] + f' (range {bound} bound)',
                           'target_numeric_value': int(number) if number.is_integer() else number,
                           'units': _clean_units(node.get('units'), 'range'),
                           description_key: f"{node.get(description_key, '').rstrip('.')} ({bound} bound)"})
        return pieces, 'TARGET_RANGE_SPLIT'
    return None


def split_compound_targets(node, changes, path=''):
    if isinstance(node, list):
        index = 0
        while index < len(node):
            child = node[index]
            if isinstance(child, dict) and ('proposed_target_description' in child or 'target_description' in child):
                split = _split_target(child)
                if split:
                    pieces, code = split
                    node[index:index + 1] = pieces
                    changes.append({'field': f'{path}/{index}', 'source_value': child.get('target'),
                        'normalized_value': [piece['target'] for piece in pieces], 'reason_code': code,
                        'reason': 'Agent 2 section 6: separate candidates for each bound or measurable outcome; values copied from the source wording.'})
                    index += len(pieces)
                    continue
            split_compound_targets(child, changes, f'{path}/{index}')
            index += 1
    elif isinstance(node, dict):
        for key, child in node.items():
            split_compound_targets(child, changes, f'{path}/{key}')
