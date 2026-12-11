"""Check that a quote is verbatim source text, and return the exact source wording.

Following the workflow's automatic-review rule: capitalization, harmless punctuation and OCR spacing
differences are warnings; numbers must match exactly. The stored evidence is always the exact text of the
page (OCR errors included), as in the paper workbooks.
"""
import difflib
import re

_TRANS = {
    '‘': "'", '’': "'", '‚': "'", '‛': "'", '′': "'", '`': "'",
    '“': '"', '”': '"', '„': '"', '″': '"',
    '–': '-', '—': '-', '―': '-', '−': '-', '‐': '-', '‑': '-', '­': '',
    'ﬁ': 'fi', 'ﬂ': 'fl', 'ﬀ': 'ff', 'ﬃ': 'ffi', 'ﬄ': 'ffl', '…': '...',
    ' ': ' ',
}
FUZZY_ACCEPT = 0.86


def keyed(text):
    """Comparison key (no whitespace, case-folded, unified punctuation) and map back to text positions."""
    key, index = [], []
    for i, ch in enumerate(text):
        if ch.isspace():
            continue
        rep = _TRANS.get(ch, ch)
        for c in rep.casefold():
            if not c.isspace() and c != '-':  # hyphens (incl. line-break hyphens) are not significant
                key.append(c)
                index.append(i)
    return ''.join(key), index


def digits(text):
    return re.findall(r'\d+', text.replace(',', '').replace(' ', ''))


def _best_window(page_key, quote_key):
    n, m = len(page_key), len(quote_key)
    if not n or not m:
        return 0.0, 0, 0
    sm = difflib.SequenceMatcher(None, page_key, quote_key, autojunk=False)
    blocks = [b for b in sm.get_matching_blocks() if b.size >= 6]
    if not blocks:
        return 0.0, 0, 0
    anchors = {max(0, b.a - b.b) for b in sorted(blocks, key=lambda b: -b.size)[:6]}
    best = (0.0, 0, 0)
    for anchor in anchors:
        for start in range(max(0, anchor - 40), min(n, anchor + 41), 4):
            for length in range(int(m * 0.85), int(m * 1.2) + 1, max(1, m // 25)):
                window = page_key[start:start + length]
                matcher = difflib.SequenceMatcher(None, window, quote_key, autojunk=False)
                if matcher.real_quick_ratio() <= best[0] or matcher.quick_ratio() <= best[0]:
                    continue
                ratio = matcher.ratio()
                if ratio > best[0]:
                    best = (ratio, start, start + length)
    ratio, s, e = best
    # refine boundaries one character at a time
    improved = True
    while improved:
        improved = False
        for ds, de in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            s2, e2 = s + ds, e + de
            if 0 <= s2 < e2 <= n:
                r = difflib.SequenceMatcher(None, page_key[s2:e2], quote_key, autojunk=False).ratio()
                if r > ratio:
                    ratio, s, e, improved = r, s2, e2, True
    return ratio, s, e


def find(quote, text):
    """Locate quote in text. Returns dict(status, ratio, start, end) with positions in text, or status 'missing'."""
    qk, _ = keyed(quote)
    tk, index = keyed(text)
    if len(qk) < 12:
        return {'status': 'too_short', 'ratio': 0.0}
    pos = tk.find(qk)
    if pos >= 0:
        start, end = index[pos], index[pos + len(qk) - 1] + 1
        exact = ' '.join(quote.split()) == ' '.join(text[start:end].split())
        return {'status': 'exact' if exact else 'spacing', 'ratio': 1.0, 'start': start, 'end': end}
    ratio, s, e = _best_window(tk, qk)
    if ratio <= 0 or e <= s:
        return {'status': 'missing', 'ratio': 0.0}
    start, end = index[s], index[e - 1] + 1
    return {'status': 'fuzzy' if ratio >= FUZZY_ACCEPT else 'missing', 'ratio': round(ratio, 3),
            'start': start, 'end': end}


def check(quote, pages):
    """pages: list of (page_number, text) to search, first one is the stated page.

    Returns dict(ok, status, ratio, page, end_page, start, end, source, message).
    """
    joined, bounds, offset = [], [], 0
    for number, text in pages:
        bounds.append((number, offset, offset + len(text)))
        joined.append(text)
        offset += len(text) + 1
    text = '\n'.join(joined)
    first_number, first_text = pages[0]
    result = find(quote, first_text)
    if result['status'] not in ('exact', 'spacing', 'fuzzy') and len(pages) > 1:
        result = find(quote, text)
        search = text
    else:
        search = first_text
    if result['status'] == 'too_short':
        return {'ok': False, 'status': 'too_short', 'message': 'Quote too short: give the complete sentence, '
                'clause or list item that makes it a commitment.'}
    if result['status'] == 'missing':
        hint = ''
        if 'start' in result:
            hint = ' Closest page text: "' + ' '.join(search[result['start']:result['end']].split())[:400] + '"'
        return {'ok': False, 'status': 'missing', 'ratio': result.get('ratio', 0.0),
                'message': f'Quote not found on page {first_number}'
                           + (f' or {pages[-1][0]}' if len(pages) > 1 else '') + '.' + hint}
    raw = search[result['start']:result['end']]
    raw = re.sub(r'(?<=[A-Za-z0-9])-[ \t]*\n\s*(?=[a-z0-9])', '-', raw)  # line-end hyphen: keep it, drop the break
    source = ' '.join(raw.split())
    if digits(quote) != digits(source):
        return {'ok': False, 'status': 'number_mismatch', 'ratio': result['ratio'],
                'message': f'Numbers differ from the source ({digits(quote)} vs {digits(source)}). '
                           f'Copy the numbers exactly as printed: "{source[:400]}"'}
    if search is first_text:
        page, end_page, start, end = first_number, first_number, result['start'], result['end']
    else:
        start, end = result['start'], result['end']
        page = next(n for n, a, b in bounds if a <= start < b + 1)
        end_page = next(n for n, a, b in bounds if a <= max(start, end - 1) < b + 1)
        page_offset = next(a for n, a, b in bounds if n == page)
        start, end = start - page_offset, end - page_offset
    return {'ok': True, 'status': result['status'], 'ratio': result['ratio'], 'page': page, 'end_page': end_page,
            'start': start, 'end': end, 'source': source}
