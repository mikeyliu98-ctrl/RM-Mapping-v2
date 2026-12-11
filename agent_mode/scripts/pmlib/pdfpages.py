"""PDF to per-page text: column-aware reading order, tables, printed page labels, page images, cues.

Works with whatever is installed: pdfplumber (preferred), then pypdf, then the pdftotext command.
One PDF page is one coverage unit, as in the workflow.
"""
import collections
import re
import shutil
import subprocess
from pathlib import Path

MIN_TEXT_CHARS = 80  # the workflow's MIN_TEXT_CHARACTERS_PER_PDF_PAGE


# ------------------------------------------------------------------ text extraction
def _pdfplumber_pages(pdf_path):
    import pdfplumber
    out = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            try:
                text = _column_aware_text(page)
            except Exception:  # noqa: BLE001 - fall back to plain extraction for odd pages
                text = page.extract_text() or ''
            tables = []
            try:
                for table in page.extract_tables():
                    rows = [[(cell or '').replace('\n', ' ').strip() for cell in row] for row in table if row]
                    rows = [row for row in rows if any(row)]
                    if len(rows) >= 2 and max(len(r) for r in rows) >= 2:
                        tables.append(rows)
            except Exception:  # noqa: BLE001
                pass
            out.append((text, tables))
    return out


def _lines_from_words(words):
    """Group words into lines by vertical position and join them left to right."""
    words = sorted(words, key=lambda w: (float(w['top']), float(w['x0'])))
    lines, current, top = [], [], None
    for w in words:
        t = float(w['top'])
        if current and abs(t - top) > 3:
            lines.append(current)
            current = []
        if not current:
            top = t
        current.append(w)
    if current:
        lines.append(current)
    return '\n'.join(' '.join(w['text'] for w in sorted(line, key=lambda w: float(w['x0']))) for line in lines)


def _column_aware_text(page):
    """Read a two-column page column by column; full-width lines stay in place."""
    words = page.extract_words(x_tolerance=1.5, y_tolerance=3, keep_blank_chars=False)
    plain = page.extract_text() or ''
    if len(words) < 40:
        return plain
    width = float(page.width)
    bands = collections.defaultdict(list)  # 10-point bands: the two columns' baselines rarely align exactly
    for word in words:
        bands[round(float(word['top']) / 10)].append(word)
    best = None
    x = width * 0.30
    while x <= width * 0.70:
        crossing = sum(1 for w in words if float(w['x0']) < x < float(w['x1']))
        left = sum(1 for w in words if float(w['x1']) <= x)
        right = sum(1 for w in words if float(w['x0']) >= x)
        if left >= 0.2 * len(words) and right >= 0.2 * len(words):
            lb = sum(1 for ws in bands.values() if any(float(w['x1']) <= x for w in ws))
            rb = sum(1 for ws in bands.values() if any(float(w['x0']) >= x for w in ws))
            both = sum(1 for ws in bands.values()
                       if any(float(w['x1']) <= x for w in ws) and any(float(w['x0']) >= x for w in ws))
            both = both / max(1, min(lb, rb))  # share of the shorter column that runs beside the other
            score = (crossing, -both)
            if best is None or score < best[0]:
                best = (score, x, both)
        x += 2.0
    if best is None:
        return plain
    (crossing, _), gutter, both = best
    if crossing > max(3, 0.04 * len(words)) or both < 0.5:
        return plain
    # Lines with a word crossing the gutter are full-width; the regions between them are two-column.
    spans = []
    for w in words:
        if float(w['x0']) < gutter < float(w['x1']):
            y0, y1 = float(w['top']) - 1, float(w['bottom']) + 1
            if spans and y0 <= spans[-1][1]:
                spans[-1] = (spans[-1][0], max(spans[-1][1], y1))
            else:
                spans.append((y0, y1))
    spans.sort()
    merged = []
    for y0, y1 in spans:
        if merged and y0 <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], y1))
        else:
            merged.append((y0, y1))
    regions = []  # (kind, y0, y1) in reading order
    cursor = -1.0
    for y0, y1 in merged:
        if y0 > cursor:
            regions.append(('cols', cursor, y0))
        regions.append(('full', y0, y1))
        cursor = y1
    regions.append(('cols', cursor, float(page.height) + 1))
    parts = []
    for kind, y0, y1 in regions:
        inside = [w for w in words if y0 <= (float(w['top']) + float(w['bottom'])) / 2 < y1]
        if not inside:
            continue
        if kind == 'full':
            parts.append(_lines_from_words(inside))
        else:
            centre = lambda w: (float(w['x0']) + float(w['x1'])) / 2  # noqa: E731
            for side in ([w for w in inside if centre(w) < gutter], [w for w in inside if centre(w) >= gutter]):
                if side:
                    parts.append(_lines_from_words(side))
    return '\n'.join(parts)


def _pypdf_pages(pdf_path):
    from pypdf import PdfReader
    reader = PdfReader(str(pdf_path))
    return [((page.extract_text() or ''), []) for page in reader.pages]


def _pdftotext_pages(pdf_path):
    result = subprocess.run(['pdftotext', '-enc', 'UTF-8', str(pdf_path), '-'], capture_output=True, check=True)
    pages = result.stdout.decode('utf-8', 'replace').split('\f')
    if pages and not pages[-1].strip():
        pages = pages[:-1]
    return [(text, []) for text in pages]


_GLYPH_BULLETS = {'n', 'l', 'q', 'u', 'v', 'w', '§', 'Ø', 'ü', '¨', '•', '▪', '■', '●', '◦', '', '', ''}


def tidy(text):
    """Symbol-font bullets that come out as a lone letter on their own line become '• ' on the item's line."""
    lines = text.split('\n')
    out = []
    for line in lines:
        if line.strip() in _GLYPH_BULLETS and out:
            # pdfplumber places the glyph after the item's first line; mark that line as a bullet item
            j = len(out) - 1
            if not out[j].lstrip().startswith('•'):
                out[j] = '• ' + out[j].lstrip()
            continue
        out.append(line)
    return '\n'.join(out)


def extract(pdf_path):
    errors = []
    for name, fn in (('pdfplumber', _pdfplumber_pages), ('pypdf', _pypdf_pages), ('pdftotext', _pdftotext_pages)):
        try:
            return name, [(tidy(text), tables) for text, tables in fn(pdf_path)]
        except Exception as exc:  # noqa: BLE001
            errors.append(f'{name}: {exc}')
    raise RuntimeError('Could not read the PDF text with any installed tool: ' + '; '.join(errors))


def table_markdown(tables):
    blocks = []
    for i, rows in enumerate(tables, 1):
        width = max(len(r) for r in rows)
        rows = [r + [''] * (width - len(r)) for r in rows]
        lines = [f'[Table {i} on this page, cell by cell]']
        lines.append('| ' + ' | '.join(rows[0]) + ' |')
        lines.append('|' + '---|' * width)
        lines.extend('| ' + ' | '.join(r) + ' |' for r in rows[1:])
        blocks.append('\n'.join(lines))
    return '\n\n'.join(blocks)


# ------------------------------------------------------------------ printed page labels
_EDGE_NUMBER = re.compile(r'^\s*(\d{1,4})\b|\b(\d{1,4})\s*$')


def printed_labels(texts):
    """Detect printed page numbers shown at the top or bottom of pages.

    A label is assigned only to pages that visibly show a number consistent with the document's dominant
    offset (the workflow prohibits estimated page numbers).
    """
    candidates = []
    for index, text in enumerate(texts, 1):
        lines = [l for l in text.splitlines() if l.strip()]
        edge = lines[:2] + lines[-2:]
        found = set()
        for line in lines:  # a line holding only a number, anywhere (column reordering can move it)
            if re.fullmatch(r'\s*\d{1,4}\s*', line):
                value = int(line)
                if 0 < value < 3000 and not (1900 <= value <= 2100):
                    found.add(value)
        for line in edge:
            if len(line.strip()) > 90:
                continue
            for m in _EDGE_NUMBER.finditer(line):
                value = int(m.group(1) or m.group(2))
                if 0 < value < 3000 and not (1900 <= value <= 2100):
                    found.add(value)
        candidates.append(found)
    offsets = collections.Counter(i - v for i, found in enumerate(candidates, 1) for v in found)
    labels = [None] * len(texts)
    if not offsets:
        return labels
    offset, support = offsets.most_common(1)[0]
    if support < max(3, 0.25 * len(texts)):
        return labels
    for i, found in enumerate(candidates, 1):
        if (i - offset) in found:
            labels[i - 1] = str(i - offset)
    return labels


# ------------------------------------------------------------------ page images
def render_page(pdf_path, page, out_dir, dpi=110):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f'page-{page:04d}.png'
    if target.is_file():
        return target
    if shutil.which('pdftoppm'):
        stem = out_dir / f'page-{page:04d}'
        subprocess.run(['pdftoppm', '-f', str(page), '-l', str(page), '-r', str(dpi), '-png', '-singlefile',
                        str(pdf_path), str(stem)], check=True, capture_output=True)
        return target
    try:
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(str(pdf_path))
        image = pdf[page - 1].render(scale=dpi / 72).to_pil()
        image.save(target)
        return target
    except ImportError:
        pass
    try:
        import fitz  # PyMuPDF
        doc = fitz.open(str(pdf_path))
        doc[page - 1].get_pixmap(dpi=dpi).save(str(target))
        return target
    except ImportError:
        raise RuntimeError('No PDF renderer found (pdftoppm, pypdfium2 or PyMuPDF).')


# ------------------------------------------------------------------ cues (navigation aid, not proof)
_LEGAL_MARK = re.compile(r'^\s*(?:\(\s*(?:[a-z]{1,3}|[ivxl]{1,5}|\d{1,3})\s*\)|\d{1,3}\s*\.\s*(?:\(\s*\d{1,3}\s*\))?)\s*\S')
_BULLET = re.compile(r'^\s*(?:[•●▪◦■□➢►\-–—*]|n\s+(?=[A-Z])|\d{1,2}[.)]\s|[ivx]{1,4}[.)]\s|[a-h][.)]\s)')
_COMMIT = re.compile(r'\b(?:will|shall|must|to be|aims? to|plans? to|planned|target(?:s|ed)?|by 20\d\d|'
                     r'is expected to|are expected to|commit\w*|intends? to|propos\w+)\b', re.I)
_QUANT = re.compile(r'\d[\d,.]*\s*(?:%|per ?cent|percent|hectares?|ha\b|tonnes?|tons?\b|km\b|mw\b|million|'
                    r'billion|households|farmers|people|beneficiar\w+|units?\b|sites?\b|schools?\b|markets?\b)',
                    re.I)


def find_cues(text, kind):
    """Return [(start, end, cue_kind)] spans worth checking for coverage on one page."""
    cues = []
    lines = text.split('\n')
    pos = 0
    starts = []
    for line in lines:
        starts.append(pos)
        pos += len(line) + 1
    marks = []
    for i, line in enumerate(lines):
        if kind == 'legislation' and _LEGAL_MARK.match(line):
            marks.append((i, 'clause'))
        elif _BULLET.match(line) or (kind != 'legislation' and re.match(r'^\s*\((?:[ivx]{1,4}|[a-h])\)\s', line)):
            marks.append((i, 'list item'))
    mark_rows = {i for i, _ in marks}
    for n, (i, cue_kind) in enumerate(marks):
        j = i + 1
        while (j < len(lines) and j not in mark_rows and lines[j].strip() and j - i < 8
               and not re.search(r'[.;:]\s*$', lines[j - 1])):
            j += 1
        start = starts[i]
        end = starts[j - 1] + len(lines[j - 1])
        if end - start >= 25:
            cues.append((start, end, cue_kind))
    if kind != 'legislation':
        covered = [(s, e) for s, e, _ in cues]
        for m in re.finditer(r'[^.;:!?]{25,}?(?:[.;!?](?=\s|$)|$)', text, re.S):
            s, e = m.start(), m.end()
            sentence = m.group(0)
            if not (_COMMIT.search(sentence) or _QUANT.search(sentence)):
                continue
            if any(cs <= s and e <= ce for cs, ce in covered):
                continue
            while s < e and text[s].isspace():
                s += 1
            cues.append((s, e, 'commitment sentence' if _COMMIT.search(sentence) else 'quantity'))
    cues.sort()
    kept = []
    for s, e, k in cues:  # drop a cue that mostly repeats the previous one
        if kept and min(e, kept[-1][1]) - max(s, kept[-1][0]) > 0.6 * min(e - s, kept[-1][1] - kept[-1][0]):
            if e - s > kept[-1][1] - kept[-1][0]:
                kept[-1] = (s, e, k)
            continue
        kept.append((s, e, k))
    return kept


def display(text):
    """Readable one-line form of page text: line-end hyphens joined, whitespace collapsed."""
    text = re.sub(r'(?<=[A-Za-z0-9])-[ \t]*\n\s*(?=[a-z0-9])', '-', text)
    return ' '.join(text.split())
