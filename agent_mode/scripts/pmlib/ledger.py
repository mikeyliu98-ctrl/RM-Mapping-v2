"""Candidate ledger: screening batches, candidates, decisions, reviews, second look, omission audit, duplicates."""
import difflib
import hashlib
import json
import re
from pathlib import Path

from . import pdfpages, quotes, roadmap
from .store import (ACTION_REJECTION_CODES, ALIGNMENTS, ALL_ERROR_CODES, DOMAINS, GATES, INSTRUMENTS,
                    STATUS_NOTICES, TARGET_CONTEXTS, TARGET_REJECTION_CODES, TESTS, Work, now, parse_pages)

FINAL = ('approved', 'revised')


class InputError(Exception):
    pass


# ------------------------------------------------------------------ setup
def init(work: Work, pdf_path):
    pdf_path = Path(pdf_path)
    if not pdf_path.is_file():
        raise InputError(f'PDF not found: {pdf_path}')
    work.root.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
    if work.exists():
        doc = work.doc()
        if doc.get('pdf_sha256') != digest:
            raise InputError(f'{work.root} already holds work on a different PDF. Use another --work folder.')
        doc['pdf'] = str(pdf_path.resolve())  # resumed in a new chat: relink, keep all saved work
        work.write(work.doc_path, doc)
        return work.pages()
    tool, pages = pdfpages.extract(pdf_path)
    labels = pdfpages.printed_labels([p[0] for p in pages])
    texts = []
    for (text, tables), label in zip(pages, labels):
        if label:  # a line holding only the printed page number is page furniture, not policy text
            text = '\n'.join(line for line in text.split('\n') if line.strip() != label)
        if tables:
            text = text.rstrip() + '\n\n' + pdfpages.table_markdown(tables)
        texts.append(text)
    info = []
    for n, text in enumerate(texts, 1):
        work.page_file(n).parent.mkdir(parents=True, exist_ok=True)
        work.page_file(n).write_text(text, encoding='utf-8')
        info.append({'page': n, 'chars': len(text.strip()), 'printed': labels[n - 1],
                     'needs_image': len(text.strip()) < pdfpages.MIN_TEXT_CHARS,
                     'tables': len(pages[n - 1][1]), 'transcribed': False})
    work.write(work.pages_path, info)
    work.write(work.doc_path, {'pdf': str(pdf_path.resolve()), 'pdf_name': pdf_path.name, 'pdf_sha256': digest,
                               'page_count': len(texts), 'text_tool': tool, 'created': now(), 'meta': None})
    if not work.ledger_path.is_file():
        work.save_ledger(work.ledger())
    return info


def set_meta(work: Work, country, title, year, publisher, kind, status):
    if kind not in ('legislation', 'plan'):
        raise InputError('--kind must be "legislation" (laws, bills, regulations) or "plan" '
                         '(plans, strategies, visions, policies).')
    if status not in STATUS_NOTICES:
        raise InputError('--status must be one of: ' + ', '.join(STATUS_NOTICES))
    if year and not re.fullmatch(r'\d{4}', str(year)):
        raise InputError('--year must be a four-digit publication or adoption year, or empty if the source does '
                         'not establish it.')
    doc = work.doc()
    doc['meta'] = {'country': country.strip(), 'policy_document': title.strip(), 'year': str(year or ''),
                   'publisher': (publisher or '').strip(), 'kind': kind, 'status': status,
                   'status_notice': STATUS_NOTICES[status]}
    pages = work.pages()
    max_pages, max_chars = (4, 14000) if kind == 'legislation' else (3, 12000)
    batches, current, size = [], [], 0
    for p in pages:
        if current and (len(current) >= max_pages or size + p['chars'] > max_chars):
            batches.append(current)
            current, size = [], 0
        current.append(p['page'])
        size += p['chars']
    if current:
        batches.append(current)
    doc['batches'] = batches
    work.write(work.doc_path, doc)
    refresh_cues(work)
    return doc


def refresh_cues(work: Work):
    doc = work.doc()
    kind = (doc.get('meta') or {}).get('kind', 'plan')
    cues, n = [], 0
    for p in work.pages():
        text = work.page_text(p['page'])
        for start, end, cue_kind in pdfpages.find_cues(text, kind):
            n += 1
            cues.append({'id': f'C{n:04d}', 'page': p['page'], 'start': start, 'end': end, 'kind': cue_kind})
    work.write(work.cues_path, cues)


def set_text(work: Work, page, text_file):
    text = Path(text_file).read_text(encoding='utf-8')
    if len(text.strip()) < 20:
        raise InputError('The transcription is empty.')
    work.page_file(page).write_text(text, encoding='utf-8')
    pages = work.pages()
    for p in pages:
        if p['page'] == page:
            p.update(chars=len(text.strip()), transcribed=True, needs_image=False)
    work.write(work.pages_path, pages)
    refresh_cues(work)


# ------------------------------------------------------------------ helpers
def page_header(work, n, info=None):
    info = info or {p['page']: p for p in work.pages()}
    p = info.get(n, {})
    label = f'PDF page {n}' + (f' (printed page {p["printed"]})' if p.get('printed') else '')
    flags = []
    if p.get('needs_image'):
        flags.append('LITTLE OR NO TEXT: view the page image and transcribe it first')
    if p.get('transcribed'):
        flags.append('text transcribed from the page image')
    if p.get('tables'):
        flags.append(f'{p["tables"]} table(s) also given cell by cell at the end')
    return f'===== {label}' + (' | ' + '; '.join(flags) if flags else '') + ' ====='


def show_pages(work: Work, pages):
    info = {p['page']: p for p in work.pages()}
    out = []
    for n in pages:
        if n not in info:
            raise InputError(f'No page {n}. The document has {len(info)} pages.')
        out.append(page_header(work, n, info))
        out.append(work.page_text(n).rstrip())
    return '\n'.join(out)


def candidate_text(c):
    f = c['fields']
    parts = [f.get('policy_action', ''), f.get('target_description', ''), f.get('target', ''),
             f.get('units', ''), f.get('beneficiary_or_coverage', ''), c['quote']]
    return ' '.join(str(p) for p in parts if p)


def describe(c):
    f = c['fields']
    if c['type'] == 'action':
        return f['policy_action']
    return f"{f['target_description']} -> {f['target']}"


def locator(work, c, info=None):
    info = info or {p['page']: p for p in work.pages()}
    a, b = c['page'], c.get('end_page', c['page'])
    pa, pb = info.get(a, {}).get('printed'), info.get(b, {}).get('printed')
    loc = f'PDF p. {a}' if a == b else f'PDF pp. {a}–{b}'
    if pa and (a == b or pb):
        loc += f'; printed p. {pa}' if a == b or pa == pb else f'; printed pp. {pa}–{pb}'
    clause = (c.get('clause') or '').strip().lstrip('§').strip()
    if clause:
        loc += f'; §{clause}'
    return loc


def context_window(work, c, width=250):
    text = work.page_text(c['page'])
    s, e = c['span']['start'], min(c['span']['end'], len(text))
    before = pdfpages.display(text[max(0, s - width):s])
    inside = pdfpages.display(text[s:e])
    after = pdfpages.display(text[e:e + width])
    if c.get('end_page', c['page']) != c['page']:
        nxt = work.page_text(c['end_page'])
        after = pdfpages.display(nxt[:width])
    return f'...{before} »{inside}« {after}...'


def required_codes(work, c):
    hint = c.get('domain_hint') or ''
    codes = roadmap.recall_routes(candidate_text(c))
    if hint in roadmap.OTHER_BY_DOMAIN:
        codes.append(roadmap.OTHER_BY_DOMAIN[hint])
    return list(dict.fromkeys(codes))


def suggested_codes(work, c, required):
    """Retrieval aid only: closest Actions in the hinted domain AND in all other domains (the hint can be
    wrong), plus the "commonly confused with" codes that the required options' own criteria name."""
    text, hint = candidate_text(c), c.get('domain_hint') or None
    inside = [x for x in roadmap.similar(text, k=6, only_domain=hint) if not roadmap.is_other(x)] if hint else []
    outside = [x for x in roadmap.similar(text, k=6, exclude_domain=hint) if not roadmap.is_other(x)]
    picks = [x for x in inside if x not in required][:2] + [x for x in outside if x not in required][:3]
    for code in required:
        a = roadmap.get(code)
        picks.extend(x for x in (a['commonly_confused_with'] if a else []) if x not in required)
    return list(dict.fromkeys(picks))[:7]


def _num(value, field, errors, where, allow_none=False):
    if value is None or value == '':
        if allow_none:
            return None
        errors.append(f'{where}: {field} is required and must be a number.')
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    try:
        cleaned = str(value).replace(',', '').strip()
        return float(cleaned) if '.' in cleaned else int(cleaned)
    except ValueError:
        errors.append(f'{where}: {field} must be a plain number (got {value!r}). Put words in "target" or "units".')
        return None


# ------------------------------------------------------------------ screening (Agents 1 and 2)
def next_batch(work: Work):
    doc, ledger = work.doc(), work.ledger()
    done = set(ledger['batches_done'])
    for i, pages in enumerate(doc.get('batches') or [], 1):
        if i not in done:
            return i, pages
    return None, None


def _check_quote(work, page, quote, page_count):
    pages = [(page, work.page_text(page))]
    if page + 1 <= page_count:
        pages.append((page + 1, work.page_text(page + 1)))
    return quotes.check(quote, pages)


def add(work: Work, payload, omission=False, drop_invalid=False):
    doc, ledger = work.doc(), work.ledger()
    if not doc.get('meta'):
        raise InputError('Set the document details first (pm.py meta).')
    page_count = doc['page_count']
    batches = doc['batches']
    if omission:
        allowed = set(range(1, page_count + 1))
        batch = None
    else:
        batch = payload.get('batch')
        if not isinstance(batch, int) or not 1 <= batch <= len(batches):
            raise InputError(f'"batch" must be the batch number shown by pm.py show (1-{len(batches)}).')
        if batch in ledger['batches_done']:
            raise InputError(f'Batch {batch} was already added. Use --omission to add a missed item later.')
        allowed = set(batches[batch - 1])
    info = {p['page']: p for p in work.pages()}
    blocked = [n for n in sorted(allowed) if info[n]['needs_image'] and not omission]
    if blocked:
        raise InputError(f'Pages {blocked} have little or no text. Transcribe them first: pm.py image, then '
                         'pm.py set-text.')
    errors, warnings, accepted = [], [], []
    existing = {c['id'] for c in ledger['candidates']}
    counters = {'action': sum(c['type'] == 'action' for c in ledger['candidates']),
                'target': sum(c['type'] == 'target' for c in ledger['candidates'])}
    for kind, key in (('action', 'actions'), ('target', 'targets')):
        items = payload.get(key, [])
        if not isinstance(items, list):
            raise InputError(f'"{key}" must be a list.')
        for i, item in enumerate(items, 1):
            where = f'{key}[{i}]'
            item_errors = []
            page = item.get('page')
            if not isinstance(page, int) or page not in allowed:
                item_errors.append(f'{where}: "page" must be one of the pages {sorted(allowed)[:12]}...'
                                   if len(allowed) > 12 else f'{where}: "page" must be one of {sorted(allowed)}.')
            quote = str(item.get('quote') or '').strip()
            fields = {}
            if kind == 'action':
                text = str(item.get('policy_action') or '').strip()
                if len(text) < 6:
                    item_errors.append(f'{where}: "policy_action" is required (a short English description '
                                       'starting with the source\'s verb).')
                fields['policy_action'] = text
                instrument = item.get('instrument_type')
                if instrument not in INSTRUMENTS:
                    item_errors.append(f'{where}: "instrument_type" must be one of: ' + ', '.join(INSTRUMENTS))
                fields['instrument_type'] = instrument
            else:
                for field in ('target_description', 'target', 'units'):
                    value = str(item.get(field) or '').strip()
                    if not value:
                        item_errors.append(f'{where}: "{field}" is required.')
                    fields[field] = value
                fields['target_numeric_value'] = _num(item.get('target_numeric_value'), 'target_numeric_value',
                                                      item_errors, where)
                fields['baseline_value'] = _num(item.get('baseline_value'), 'baseline_value', item_errors, where,
                                                allow_none=True)
                context = item.get('target_context') or None
                if context is not None and context not in TARGET_CONTEXTS:
                    item_errors.append(f'{where}: "target_context" must be null or one of: '
                                       + ', '.join(TARGET_CONTEXTS))
                fields['target_context'] = context
                for field in ('by_when', 'baseline_year', 'beneficiary_or_coverage'):
                    value = item.get(field)
                    fields[field] = None if value in (None, '') else str(value).strip()
                bound = item.get('range_bound') or None
                if bound not in (None, 'lower', 'upper'):
                    item_errors.append(f'{where}: "range_bound" must be null, "lower" or "upper".')
                fields['range_bound'] = bound
            hint = item.get('domain_hint') or ''
            if hint and hint not in DOMAINS:
                item_errors.append(f'{where}: "domain_hint" must be empty or one of: ' + ', '.join(DOMAINS))
            result = None
            if not item_errors:
                result = _check_quote(work, page, quote, page_count)
                if not result['ok']:
                    item_errors.append(f'{where} (page {page}): {result["message"]}')
            if item_errors:
                errors.extend(item_errors)
                continue
            if result['status'] == 'fuzzy' and result['ratio'] < 0.98:
                warnings.append(f'{where}: quote matched with OCR/spelling differences (similarity '
                                f'{result["ratio"]}); the exact page text is stored.')
            if kind == 'target':
                value = fields['target_numeric_value']
                digits_in_quote = quotes.digits(result['source'])
                plain = re.sub(r'\.0+$', '', str(value))
                if plain not in digits_in_quote and not re.search(r'million|billion|thousand|hundred|half|'
                                                                   r'double|one|two|three|four|five|six|seven|'
                                                                   r'eight|nine|ten|twelve|twenty|fifty|dozen',
                                                                   result['source'], re.I) \
                        and not any(plain.replace('.', '') == d for d in digits_in_quote):
                    warnings.append(f'{where}: target_numeric_value {value} does not appear in the quote; check '
                                    'it is the source value (standardised units are fine).')
            counters[kind] += 1
            cid = f"{'A' if kind == 'action' else 'T'}{counters[kind]:04d}"
            while cid in existing:
                counters[kind] += 1
                cid = f"{'A' if kind == 'action' else 'T'}{counters[kind]:04d}"
            existing.add(cid)
            accepted.append({
                'id': cid, 'type': kind, 'origin': 'omission' if omission else 'screening', 'batch': batch,
                'page': result['page'], 'end_page': result['end_page'],
                'span': {'start': result['start'], 'end': result['end']},
                'quote': result['source'], 'quote_given': quote, 'quote_match': result['status'],
                'quote_ratio': result['ratio'], 'clause': str(item.get('clause') or '').strip(),
                'fields': fields, 'domain_hint': hint, 'list_group': str(item.get('list_group') or '').strip(),
                'note': str(item.get('note') or '').strip(), 'status': 'pending', 'added': now(),
            })
    not_included = []
    for i, item in enumerate(payload.get('not_included', []) or [], 1):
        page, quote = item.get('page'), str(item.get('quote') or '')
        entry = {'page': page, 'quote': quote, 'reason': str(item.get('reason') or ''), 'batch': batch}
        if isinstance(page, int) and page in allowed and quote:
            r = _check_quote(work, page, quote, page_count)
            if r['ok']:
                entry.update(span={'start': r['start'], 'end': r['end']}, page=r['page'], quote=r['source'])
            else:
                warnings.append(f'not_included[{i}]: quote not found on page {page}; kept as a note only.')
        not_included.append(entry)
    if errors and not drop_invalid:
        raise InputError('Nothing was added. Fix these items and run the same command again '
                         '(or add --drop-invalid to keep the valid items and log the rest):\n- '
                         + '\n- '.join(errors))
    ledger['candidates'].extend(accepted)
    ledger.setdefault('not_included', []).extend(not_included)
    if errors:
        ledger.setdefault('dropped', []).extend({'batch': batch, 'error': e, 'at': now()} for e in errors)
    if batch:
        ledger['batches_done'].append(batch)
    work.log(ledger, 'add', batch=batch, omission=omission, ids=[c['id'] for c in accepted], errors=len(errors))
    work.save_ledger(ledger)
    return accepted, warnings, errors


# ------------------------------------------------------------------ criteria printing
def criteria_block(work, codes, full=False):
    """Full criteria for codes not printed in the last three screens; a one-line reminder for the others."""
    ledger = work.ledger()
    recent = set(code for screen in ledger.get('recent_codes', [])[-3:] for code in screen)
    out = [roadmap.general_rules_text()]
    for code in codes:
        a = roadmap.get(code)
        if not a:
            continue
        if code in recent and not full and not a['domain_other_action']:  # Others hold the routing readings
            out.append(f"--- {code} | {a['domain']} | {a['roadmap_action_in_brief']}  (full criteria printed in a "
                       f"recent step; run pm.py roadmap --show {code} if you no longer have them)")
        else:
            out.append(roadmap.show(code))
    ledger.setdefault('recent_codes', []).append(list(codes))
    ledger['recent_codes'] = ledger['recent_codes'][-6:]
    work.save_ledger(ledger)
    return out


# ------------------------------------------------------------------ matching (Agents 3 and 4)
def _pick(ledger, statuses, k, ids=None, predicate=None):
    pool = [c for c in ledger['candidates'] if c['status'] in statuses and (predicate is None or predicate(c))]
    if ids:
        wanted = set(ids)
        return [c for c in ledger['candidates'] if c['id'] in wanted]
    pool.sort(key=lambda c: (c.get('domain_hint') or 'zz', c['page'], c['id']))
    if not pool:
        return []
    # keep one domain per batch when possible so the printed criteria are shared
    first = pool[0].get('domain_hint')
    same = [c for c in pool if c.get('domain_hint') == first]
    chosen = same[:k]
    if len(chosen) < k:
        chosen += [c for c in pool if c not in chosen][:k - len(chosen)]
    return chosen


def candidate_block(work, c, info, with_reasons=True):
    f = c['fields']
    lines = [f"## {c['id']} ({c['type']}, {locator(work, c, info)}, domain hint: {c.get('domain_hint') or 'none'})"]
    if c['type'] == 'action':
        lines.append(f"policy_action: {f['policy_action']}")
        lines.append(f"instrument_type (provisional): {f['instrument_type']}")
    else:
        lines.append(f"target_description: {f['target_description']}")
        lines.append(f"target: {f['target']} | value: {f['target_numeric_value']} | units: {f['units']} | "
                     f"context: {f.get('target_context')} | by_when: {f.get('by_when')} | baseline: "
                     f"{f.get('baseline_value')} ({f.get('baseline_year')})"
                     + (f" | range bound: {f['range_bound']}" if f.get('range_bound') else ''))
    lines.append(f"evidence_quote: \"{c['quote']}\"")
    lines.append(f"source context: {context_window(work, c)}")
    if c.get('note'):
        lines.append(f"extraction note: {c['note']}")
    return lines


def options(work: Work, k=8, ids=None, full=False):
    ledger = work.ledger()
    chosen = _pick(ledger, ('pending',), k, ids)
    if not chosen:
        return None
    info = {p['page']: p for p in work.pages()}
    out, codes = [], []
    for c in chosen:
        req = required_codes(work, c)
        sug = suggested_codes(work, c, req)
        out.extend(candidate_block(work, c, info))
        out.append('MUST compare (record each in "compared"): ' + (', '.join(req) or 'none beyond your own choice'))
        out.append('Also worth testing: ' + (', '.join(sug) or 'none'))
        out.append('')
        codes.extend(req + sug)
    codes = list(dict.fromkeys(codes))
    hints = {c.get('domain_hint') for c in chosen if c.get('domain_hint')}
    if not ledger.get('index_shown'):
        out.append('# All 129 Roadmap Actions (shown once; reprint with pm.py roadmap --index)')
        out.append('The domain hint only steers what is printed and can be wrong. Before deciding each candidate, ask '
                   'which Action in ANY domain names its mechanism and object, and test it with pm.py roadmap '
                   '--show CODE if it is not printed below.')
        out.extend(roadmap.compact_index())
        out.append('')
        ledger['index_shown'] = True
        work.save_ledger(ledger)
    out.append('# Roadmap criteria for these candidates')
    out.append('(Domain index for the hinted domain(s), then full criteria for every listed code. For any other '
               'code run: pm.py roadmap --show CODE)')
    for d in sorted(hints):
        out.append(f'Index of {d}: ' + ' / '.join(line.split(' | ')[0] + ' ' + line.split(' | ')[2]
                                                  for line in roadmap.index_lines(d)))
    out.extend(criteria_block(work, codes, full))
    return {'ids': [c['id'] for c in chosen], 'text': '\n'.join(out)}


def _validate_compared(compared, where, errors):
    out = []
    if not isinstance(compared, list) or not compared:
        errors.append(f'{where}: "compared" must list the Roadmap Actions you tested.')
        return out
    for j, entry in enumerate(compared, 1):
        code = str(entry.get('code') or '').strip().upper()
        if not roadmap.get(code):
            errors.append(f'{where}: compared[{j}] code {code!r} is not a Roadmap Action.')
            continue
        passed = entry.get('pass')
        if not isinstance(passed, bool):
            errors.append(f'{where}: compared[{j}] ({code}) needs "pass": true or false.')
            continue
        failed = [str(t).strip().lower() for t in entry.get('failed') or []]
        bad = [t for t in failed if t not in TESTS]
        if bad:
            errors.append(f'{where}: compared[{j}] ({code}) "failed" may only contain: ' + ', '.join(TESTS))
        if not passed and not failed:
            errors.append(f'{where}: compared[{j}] ({code}) failed: name the failed test(s) in "failed".')
        out.append({'code': code, 'pass': passed, 'failed': failed, 'why': str(entry.get('why') or '').strip()})
    return out


def _apply_gates(work, c, code, doc_title):
    reasons = []
    measure = candidate_text(c)
    reason = roadmap.scope_failure(code, measure, document_title=doc_title)
    if reason:
        reasons.append(reason)
    if c['type'] == 'action':
        reason = roadmap.water_scope_failure(code, c['fields'].get('policy_action', ''), c['quote'])
        if reason:
            reasons.append(reason)
    return reasons


def decide(work: Work, payload, second_look=False):
    ledger, doc = work.ledger(), work.doc()
    title = doc['meta']['policy_document']
    by_id = {c['id']: c for c in ledger['candidates']}
    items = payload if isinstance(payload, list) else payload.get('decisions', [])
    errors, notes, staged = [], [], []
    for i, d in enumerate(items, 1):
        cid = str(d.get('id') or '')
        where = f'decision {i} ({cid or "no id"})'
        c = by_id.get(cid)
        if not c:
            errors.append(f'{where}: unknown candidate id.')
            continue
        if second_look:
            if c['status'] not in ('rejected', 'review_rejected') or c.get('second_look'):
                errors.append(f'{where}: not waiting for a second look (status {c["status"]}).')
                continue
        elif c['status'] != 'pending':
            errors.append(f'{where}: already decided (status {c["status"]}).')
            continue
        item_errors = []
        compared = _validate_compared(d.get('compared'), where, item_errors)
        match = d.get('match')
        match = str(match).strip().upper() if match else None
        explanation = str(d.get('explanation') or '').strip()
        if len(explanation) < 20:
            item_errors.append(f'{where}: "explanation" must state the mechanism, object and outcome reasoning.')
        record = {'match': match, 'compared': compared, 'explanation': explanation, 'at': now()}
        required = required_codes(work, c)
        missing = [code for code in required if code not in {e['code'] for e in compared}]
        if missing:
            item_errors.append(f'{where}: also record your test of {", ".join(missing)} in "compared".')
        if match:
            a = roadmap.get(match)
            if not a:
                item_errors.append(f'{where}: match {match!r} is not a Roadmap Action.')
            else:
                alignment = d.get('alignment')
                if alignment not in ALIGNMENTS:
                    item_errors.append(f'{where}: "alignment" must be High, Medium or Low for a match.')
                record['alignment'] = alignment
                mine = [e for e in compared if e['code'] == match]
                if not mine or not mine[0]['pass']:
                    item_errors.append(f'{where}: the matched code {match} must appear in "compared" with '
                                       '"pass": true.')
                if a['domain_other_action']:
                    specifics = [e for e in compared if roadmap.domain_of(e['code']) == a['domain']
                                 and not roadmap.is_other(e['code'])]
                    if not specifics:
                        item_errors.append(f'{where}: {match} is a domain Other. First test the relevant specific '
                                           f'{a["domain"]} Actions and record why they fail.')
                    passing = [e['code'] for e in compared if e['pass'] and not roadmap.is_other(e['code'])]
                    if passing:
                        item_errors.append(f'{where}: {", ".join(passing)} passed, so it takes precedence over '
                                           f'the domain Other {match}. Select it (or mark why it fails).')
            second = d.get('second')
            if second:
                second = str(second).strip().upper()
                if c['type'] != 'target':
                    item_errors.append(f'{where}: "second" (a second Roadmap linkage) is for targets only.')
                elif second == match or not roadmap.get(second):
                    item_errors.append(f'{where}: "second" must be a different, valid Roadmap Action.')
                elif not any(e['code'] == second and e['pass'] for e in compared):
                    item_errors.append(f'{where}: the second linkage {second} must also pass in "compared".')
            record['second'] = second or None
        else:
            code = str(d.get('rejection_code') or '').strip().upper()
            allowed = ACTION_REJECTION_CODES if c['type'] == 'action' else TARGET_REJECTION_CODES
            if code not in allowed:
                item_errors.append(f'{where}: no match, so "rejection_code" must be one of: ' + ', '.join(allowed))
            record['rejection_code'] = code
        if c['type'] == 'action':
            ok = d.get('instrument_ok', True)
            record['instrument_ok'] = bool(ok)
            fix = d.get('instrument_fix')
            if fix and fix not in INSTRUMENTS:
                item_errors.append(f'{where}: "instrument_fix" must be one of: ' + ', '.join(INSTRUMENTS))
            record['instrument_fix'] = fix or None
        wording = d.get('wording_fix')
        if wording:
            if not isinstance(wording, dict):
                item_errors.append(f'{where}: "wording_fix" must be an object, e.g. {{"policy_action": "..."}}.')
            else:
                allowed_fields = ('policy_action',) if c['type'] == 'action' else (
                    'target_description', 'target', 'units', 'target_context', 'by_when', 'baseline_year')
                bad = [k for k in wording if k not in allowed_fields]
                if bad:
                    item_errors.append(f'{where}: "wording_fix" may only change: ' + ', '.join(allowed_fields))
                record['wording_fix'] = wording
        if item_errors:
            errors.extend(item_errors)
            continue
        staged.append((c, record))
    if errors:
        raise InputError('Nothing was saved. Fix these decisions and run the same command again:\n- '
                         + '\n- '.join(errors))
    for c, record in staged:
        if record.get('wording_fix'):
            c.setdefault('wording_before', dict(c['fields']))
            c['fields'].update(record['wording_fix'])
        if record['match']:
            reasons = _apply_gates(work, c, record['match'], title)
            if reasons:
                record['gate'] = reasons
                record.update(match=None, rejection_code='MISSING_QUALIFIER', alignment=None, second=None,
                              explanation=record['explanation'] + ' [Scope gate: ' + ' '.join(reasons) + ']')
                notes.append(f"{c['id']}: excluded by the agrifood-nexus/scope gate ({reasons[0][:120]})")
        record['near_miss'] = any(not e['pass'] and 'intervention' not in e['failed'] and 'object' not in e['failed']
                                  for e in record['compared'])
        if second_look:
            c['second_look'] = record
            if record['match']:
                c['decision'] = {**record, 'origin': 'second_look'}
                c['review'] = None
                c['status'] = 'matched'
            else:
                c['status'] = 'excluded_confirmed'
        else:
            c['decision'] = record
            c['status'] = 'matched' if record['match'] else 'rejected'
    work.log(ledger, 'second_look' if second_look else 'decide', ids=[c['id'] for c, _ in staged])
    work.save_ledger(ledger)
    return [c['id'] for c, _ in staged], notes


# ------------------------------------------------------------------ validation (Agent 5)
def review_list(work: Work, k=10, ids=None, full=False):
    ledger = work.ledger()
    chosen = _pick(ledger, ('matched',), k, ids)
    if not chosen:
        return None
    info = {p['page']: p for p in work.pages()}
    out, codes = [], []
    for c in chosen:
        d = c['decision']
        out.extend(candidate_block(work, c, info))
        a = roadmap.get(d['match'])
        out.append(f"PROPOSED: {d['match']} ({a['roadmap_action_in_brief']}), alignment {d['alignment']}"
                   + (f", second linkage {d['second']}" if d.get('second') else '')
                   + ('' if c['type'] == 'target' else
                      f", instrument {'confirmed' if d.get('instrument_ok', True) else 'questioned'}"
                      + (f" -> {d['instrument_fix']}" if d.get('instrument_fix') else ''))
                   + (' [from second look]' if d.get('origin') == 'second_look' else ''))
        out.append('Matcher compared: ' + '; '.join(
            f"{e['code']} {'pass' if e['pass'] else 'fail(' + ','.join(e['failed']) + ')'}" for e in d['compared']))
        out.append('Matcher explanation: ' + d['explanation'])
        out.append('')
        codes.extend([d['match']] + ([d['second']] if d.get('second') else []))
        codes.extend(e['code'] for e in d['compared'] if e['pass'])
    out.append('# Roadmap criteria of the proposed and passing codes')
    out.extend(criteria_block(work, list(dict.fromkeys(codes)), full))
    return {'ids': [c['id'] for c in chosen], 'text': '\n'.join(out)}


def verdict(work: Work, payload):
    ledger, doc = work.ledger(), work.doc()
    title = doc['meta']['policy_document']
    by_id = {c['id']: c for c in ledger['candidates']}
    items = payload if isinstance(payload, list) else payload.get('reviews', [])
    errors, notes, staged = [], [], []
    for i, r in enumerate(items, 1):
        cid = str(r.get('id') or '')
        where = f'review {i} ({cid or "no id"})'
        c = by_id.get(cid)
        if not c or c['status'] != 'matched':
            errors.append(f'{where}: not waiting for validation.')
            continue
        v = str(r.get('verdict') or '').upper()
        item_errors = []
        if v not in ('APPROVE', 'REVISE', 'REJECT'):
            item_errors.append(f'{where}: "verdict" must be APPROVE, REVISE or REJECT.')
        gates = [str(g).upper() for g in r.get('failed_gates') or []]
        codes = [str(e).upper() for e in r.get('error_codes') or []]
        if [g for g in gates if g not in GATES]:
            item_errors.append(f'{where}: "failed_gates" may only contain G1-G20.')
        if [e for e in codes if e not in ALL_ERROR_CODES]:
            item_errors.append(f'{where}: unknown error code(s); use the codes in rules_validation.md section 8.')
        if v == 'REJECT' and not codes:
            item_errors.append(f'{where}: a REJECT needs at least one error code.')
        explanation = str(r.get('explanation') or '').strip()
        if v in ('REVISE', 'REJECT') and len(explanation) < 20:
            item_errors.append(f'{where}: explain the {v.lower()} with the source-based reason.')
        record = {'verdict': v, 'failed_gates': gates, 'error_codes': codes, 'explanation': explanation,
                  'at': now()}
        change = {}
        if v == 'REVISE':
            if r.get('match'):
                code = str(r['match']).strip().upper()
                if not roadmap.get(code):
                    item_errors.append(f'{where}: match {code!r} is not a Roadmap Action.')
                change['match'] = code
            if r.get('alignment'):
                if r['alignment'] not in ALIGNMENTS:
                    item_errors.append(f'{where}: alignment must be High, Medium or Low.')
                change['alignment'] = r['alignment']
            if 'second' in r:
                second = str(r['second']).strip().upper() if r['second'] else None
                if second and (c['type'] != 'target' or not roadmap.get(second)):
                    item_errors.append(f'{where}: "second" must be a valid code, and only for targets.')
                change['second'] = second
            if r.get('instrument_type'):
                if r['instrument_type'] not in INSTRUMENTS + ('Unverified',):
                    item_errors.append(f'{where}: instrument_type must be an approved type or "Unverified".')
                change['instrument_type'] = r['instrument_type']
            wording = r.get('wording_fix') or {}
            allowed_fields = ('policy_action',) if c['type'] == 'action' else (
                'target_description', 'target', 'units', 'target_numeric_value', 'target_context', 'by_when',
                'baseline_value', 'baseline_year')
            if [k for k in wording if k not in allowed_fields]:
                item_errors.append(f'{where}: "wording_fix" may only change: ' + ', '.join(allowed_fields))
            change['wording_fix'] = wording
            if r.get('quote'):
                q = _check_quote(work, c['page'], str(r['quote']), doc['page_count'])
                if not q['ok']:
                    item_errors.append(f'{where}: corrected quote rejected: {q["message"]}')
                else:
                    change['quote'] = q
            if not any(change.get(k) for k in ('match', 'alignment', 'instrument_type', 'wording_fix', 'quote')) \
                    and 'second' not in change:
                item_errors.append(f'{where}: REVISE must say what changes (match, alignment, second, '
                                   'instrument_type, wording_fix or quote).')
        if item_errors:
            errors.extend(item_errors)
            continue
        staged.append((c, record, change))
    if errors:
        raise InputError('Nothing was saved. Fix these reviews and run the same command again:\n- '
                         + '\n- '.join(errors))
    for c, record, change in staged:
        v = record['verdict']
        # recall-balance-v5 fix 2: an objection that concerns only the instrument never excludes.
        if v == 'REJECT' and set(record['error_codes']) == {'WRONG_INSTRUMENT'} and c['type'] == 'action':
            v = record['verdict'] = 'REVISE'
            change = {'instrument_type': 'Unverified'}
            record['failed_gates'] = ['G6']
            record['explanation'] += (' Only the instrument label was contested, so the Roadmap linkage is kept '
                                      'and the label is exported as Unverified.')
            notes.append(f"{c['id']}: instrument-only rejection turned into a kept linkage (instrument Unverified)")
        if v == 'REVISE':
            if change.get('wording_fix'):
                c.setdefault('wording_before', dict(c['fields']))
                c['fields'].update(change['wording_fix'])
            if change.get('quote'):
                q = change['quote']
                c.update(quote=q['source'], page=q['page'], end_page=q['end_page'],
                         span={'start': q['start'], 'end': q['end']}, quote_match=q['status'])
            code = change.get('match') or c['decision']['match']
            reasons = _apply_gates(work, c, code, title)
            if reasons:
                v = record['verdict'] = 'REJECT'
                record['error_codes'] = list(dict.fromkeys(record['error_codes'] + ['MISSING_QUALIFIER']))
                record['explanation'] += ' [Scope gate: ' + ' '.join(reasons) + ']'
                notes.append(f"{c['id']}: revised code {code} excluded by the scope gate")
        record['change'] = {k: v2 for k, v2 in change.items() if k != 'quote'}
        c['review'] = record
        c['status'] = {'APPROVE': 'approved', 'REVISE': 'revised', 'REJECT': 'review_rejected'}[v]
    work.log(ledger, 'verdict', ids=[c['id'] for c, _, _ in staged])
    work.save_ledger(ledger)
    return [c['id'] for c, _, _ in staged], notes


# ------------------------------------------------------------------ second look (inclusion challenge)
def second_look_eligible(c):
    if c['status'] not in ('rejected', 'review_rejected') or c.get('second_look'):
        return False
    if c.get('decision', {}).get('origin') == 'second_look':
        return False  # its tie-break was the validation review
    if c['status'] == 'rejected':
        codes = {c['decision'].get('rejection_code')}
        near = c['decision'].get('near_miss', True)
    else:
        codes = set(c['review'].get('error_codes') or [])
        near = True
    if c['decision'].get('gate'):
        return False
    text = c['fields'].get('policy_action') or c['fields'].get('target_description') or ''
    return bool(codes) and codes <= roadmap.CHALLENGE_CODES and near and not roadmap.ADMINISTRATIVE.search(text)


def second_look_list(work: Work, k=8):
    ledger = work.ledger()
    chosen = _pick(ledger, ('rejected', 'review_rejected'), k, predicate=second_look_eligible)
    if not chosen:
        return None
    info = {p['page']: p for p in work.pages()}
    out, codes = [], []
    for c in chosen:
        out.extend(candidate_block(work, c, info))
        req = required_codes(work, c)
        earlier = [e['code'] for e in c['decision']['compared']]
        sug = suggested_codes(work, c, req)
        opts = list(dict.fromkeys(req + earlier + sug))
        out.append('Options to test (earlier reasons are withheld so this review is independent): '
                   + ', '.join(opts))
        out.append('')
        codes.extend(opts)
    out.append('# Roadmap criteria')
    out.extend(criteria_block(work, list(dict.fromkeys(codes)), full=True))
    return {'ids': [c['id'] for c in chosen], 'text': '\n'.join(out)}


# ------------------------------------------------------------------ omission audit
def coverage(work: Work, pages=None):
    ledger = work.ledger()
    cues = work.read(work.cues_path, [])
    info = {p['page']: p for p in work.pages()}
    spans = {}
    for c in ledger['candidates']:
        _add_span(spans, work, c['page'], c.get('end_page', c['page']), c['span'])
    for n in ledger.get('not_included', []):
        if n.get('span'):
            _add_span(spans, work, n['page'], n['page'], n['span'])
    counts = {}
    for c in ledger['candidates']:
        counts[c['page']] = counts.get(c['page'], 0) + 1
    pages = pages or [p for p in sorted(info) if str(p) not in ledger['audited_pages']][:6]
    shown = ledger.setdefault('coverage_shown', [])
    shown.extend(n for n in pages if n not in shown)
    work.save_ledger(ledger)
    out = []
    for n in pages:
        page_cues = [q for q in cues if q['page'] == n]
        uncovered = [q for q in page_cues if _overlap(spans.get(n, []), q['start'], q['end']) < 0.3]
        text = work.page_text(n)
        out.append(f"{page_header(work, n, info)} candidates: {counts.get(n, 0)}; uncovered cues: "
                   f"{len(uncovered)} of {len(page_cues)}")
        for q in uncovered:
            out.append(f"  {q['id']} [{q['kind']}] " + pdfpages.display(text[q['start']:q['end']])[:300])
    return pages, '\n'.join(out)


def _add_span(spans, work, page, end_page, span):
    if end_page == page:
        spans.setdefault(page, []).append((span['start'], span['end']))
    else:
        length = len(work.page_text(page))
        spans.setdefault(page, []).append((span['start'], length))
        spans.setdefault(end_page, []).append((0, max(0, span['end'] - length - 1)))


def _overlap(spans, s, e):
    if e <= s:
        return 1.0
    covered = 0
    for a, b in sorted(spans):
        lo, hi = max(a, s), min(b, e)
        if hi > lo:
            covered += hi - lo
    return min(1.0, covered / (e - s))


MAX_AUDIT_PAGES = 8


def audited(work: Work, pages, note):
    ledger = work.ledger()
    if len(pages) > MAX_AUDIT_PAGES:
        raise InputError(f'Audit at most {MAX_AUDIT_PAGES} pages at a time, so each page gets a real check. '
                         'Run coverage for a smaller range.')
    unseen = [n for n in pages if n not in set(ledger.get('coverage_shown', []))]
    if unseen:
        raise InputError(f'Pages {unseen} have not been shown by pm.py coverage yet. Run coverage for them first.')
    if len(note.strip()) < 30:
        raise InputError('Say what you checked on these pages and why the uncovered cues are not measures.')
    for n in pages:
        ledger['audited_pages'][str(n)] = {'note': note, 'at': now()}
    work.log(ledger, 'audited', pages=pages, note=note)
    work.save_ledger(ledger)


# ------------------------------------------------------------------ duplicates
def _norm_words(text):
    return ' '.join(re.findall(r'[a-z0-9]+', str(text).casefold()))


def duplicate_pairs(work: Work):
    ledger = work.ledger()
    live = [c for c in ledger['candidates'] if c['status'] in FINAL + ('pending', 'matched')]
    pairs = []
    for i, a in enumerate(live):
        for b in live[i + 1:]:
            if a['type'] != b['type'] or abs(a['page'] - b['page']) > 1:
                continue
            fa, fb = a['fields'], b['fields']
            if a['type'] == 'target' and (fa.get('range_bound') != fb.get('range_bound')
                                          or fa.get('target_numeric_value') != fb.get('target_numeric_value')):
                continue
            desc = difflib.SequenceMatcher(None, _norm_words(describe(a)), _norm_words(describe(b))).ratio()
            span = 0.0
            if a['page'] == b['page']:
                s, e = a['span']['start'], a['span']['end']
                s2, e2 = b['span']['start'], b['span']['end']
                inter = max(0, min(e, e2) - max(s, s2))
                span = inter / max(1, min(e - s, e2 - s2))
            if desc >= 0.8 or (span >= 0.8 and desc >= 0.55):
                pairs.append((a, b, round(desc, 2), round(span, 2)))
    return pairs


def merge(work: Work, keep, drop, reason):
    ledger = work.ledger()
    by_id = {c['id']: c for c in ledger['candidates']}
    if keep not in by_id or drop not in by_id or keep == drop:
        raise InputError('Give two different existing candidate ids.')
    if len(reason.strip()) < 10:
        raise InputError('Give the reason (same actor, mechanism and conditions).')
    d = by_id[drop]
    d['status_before_merge'] = d['status']
    d['status'] = 'duplicate'
    d['merged_into'] = keep
    by_id[keep].setdefault('merged_from', []).append({'id': drop, 'quote': d['quote'], 'reason': reason})
    work.log(ledger, 'merge', keep=keep, drop=drop, reason=reason)
    work.save_ledger(ledger)


def set_flag(work: Work, key, value):
    ledger = work.ledger()
    ledger[key] = value
    work.log(ledger, key, value=value)
    work.save_ledger(ledger)
