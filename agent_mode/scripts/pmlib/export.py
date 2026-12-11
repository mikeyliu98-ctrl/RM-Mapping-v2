"""Workbook export in the paper format (Actions 13 columns, Targets 20), its validation, a review workbook,
and a comparison with another workbook."""
import difflib
import re
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.formatting.rule import Rule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.styles.differential import DifferentialStyle
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

from . import roadmap
from .ledger import FINAL, describe, locator
from .store import STATUS_NOTICES

# Paper-baseline layout (contextual_v2_8_recall_balance): no second linkage column on Policy Actions.
ACTION_COLUMNS = ['country', 'domain', 'links_to_which_Roadmap_Action', 'links_to_which_Roadmap_Action_number',
                  'policy_action', 'year', 'policy_document', 'page_or_section', 'publisher', 'instrument_type',
                  'evidence_quote', 'alignment_with_roadmap', 'explanation']
TARGET_COLUMNS = ['country', 'domain', 'links_to_which_Roadmap_Action', 'links_to_which_Roadmap_Action_number',
                  'second_Roadmap_Action_linkage', 'target_description', 'target', 'by_when', 'baseline_value',
                  'baseline_year', 'target_numeric_value', 'units', 'target_context', 'year', 'policy_document',
                  'page_or_section', 'publisher', 'evidence_quote', 'alignment_with_roadmap', 'explanation']
ACTION_WIDTHS = [14, 28, 44, 18, 62, 11, 48, 28, 34, 26, 72, 18, 72]
TARGET_WIDTHS = [14, 28, 44, 18, 18, 48, 30, 16, 18, 16, 20, 24, 38, 11, 48, 28, 34, 72, 18, 72]
CENTERED = {'year', 'instrument_type', 'alignment_with_roadmap', 'by_when', 'baseline_year', 'target_numeric_value'}
NOTICES = tuple(v for v in STATUS_NOTICES.values() if v)


class ExportError(Exception):
    pass


def _explanation(notice, text):
    text = ' '.join(str(text or '').split())
    if notice and not text.startswith(NOTICES):
        return f'{notice} {text}'
    return text


def final_rows(work, one_row_lists=False):
    doc, ledger = work.doc(), work.ledger()
    meta = doc['meta']
    info = {p['page']: p for p in work.pages()}
    actions, targets = [], []
    for c in sorted(ledger['candidates'], key=lambda c: (c['page'], c['id'])):
        if c['status'] not in FINAL:
            continue
        d, r = c['decision'], c.get('review') or {}
        change = r.get('change') or {}
        code = change.get('match') or d['match']
        a = roadmap.get(code)
        alignment = change.get('alignment') or d['alignment']
        explanation = r.get('explanation') if r.get('verdict') == 'REVISE' and r.get('explanation') else d['explanation']
        base = {'country': meta['country'], 'domain': a['domain'], 'links_to_which_Roadmap_Action':
                a['roadmap_action_in_brief'], 'links_to_which_Roadmap_Action_number': code, 'year': meta['year'],
                'policy_document': meta['policy_document'], 'page_or_section': locator(work, c, info),
                'publisher': meta['publisher'], 'evidence_quote': c['quote'], 'alignment_with_roadmap': alignment,
                'explanation': _explanation(meta['status_notice'], explanation), '_id': c['id'],
                '_list_group': c.get('list_group') or ''}
        f = c['fields']
        if c['type'] == 'action':
            instrument = f['instrument_type']
            if d.get('instrument_fix'):
                instrument = d['instrument_fix']
            elif not d.get('instrument_ok', True):
                instrument = 'Unverified'
            if change.get('instrument_type'):
                instrument = change['instrument_type']
            actions.append({**base, 'policy_action': f['policy_action'], 'instrument_type': instrument})
        else:
            second = change['second'] if 'second' in change else d.get('second')
            description, target = f['target_description'], f['target']
            if f.get('range_bound'):
                label = f"range {f['range_bound']} bound"
                if 'bound' not in target.lower():
                    target = f'{target} ({label})'
            targets.append({**base, 'second_Roadmap_Action_linkage': second, 'target_description': description,
                            'target': target, 'by_when': f.get('by_when'), 'baseline_value': f.get('baseline_value'),
                            'baseline_year': f.get('baseline_year'),
                            'target_numeric_value': f['target_numeric_value'], 'units': f['units'],
                            'target_context': f.get('target_context')})
    if one_row_lists:
        actions = _one_row_lists(actions)
    return actions, targets


def _one_row_lists(rows):
    """Author decision of 30 Nov 2026 (opt-in): items of one list that share a Roadmap Action become one row,
    with the items named in the description."""
    order = {'High': 0, 'Medium': 1, 'Low': 2}
    groups, out = {}, []
    for row in rows:
        key = (row['_list_group'], row['links_to_which_Roadmap_Action_number'])
        if row['_list_group']:
            groups.setdefault(key, []).append(row)
        else:
            out.append(row)
    for key, members in groups.items():
        if len(members) == 1:
            out.append(members[0])
            continue
        first = dict(members[0])
        first['policy_action'] = '; '.join(m['policy_action'].rstrip('.') for m in members) + '.'
        first['evidence_quote'] = ' [...] '.join(dict.fromkeys(m['evidence_quote'] for m in members))
        pages = list(dict.fromkeys(m['page_or_section'] for m in members))
        first['page_or_section'] = pages[0] if len(pages) == 1 else ' / '.join(pages)
        first['alignment_with_roadmap'] = max((m['alignment_with_roadmap'] for m in members), key=lambda a: order[a])
        instruments = {m['instrument_type'] for m in members}
        first['instrument_type'] = instruments.pop() if len(instruments) == 1 else 'Unverified'
        first['explanation'] = (first['explanation'] + f' One-row rule (author decision 30 Nov 2026): '
                                f'{len(members)} items of one list share {key[1]} and are combined in this row '
                                f'({", ".join(m["_id"] for m in members)}); the lowest item alignment is shown.')
        out.append(first)
    out.sort(key=lambda r: (_page_number(r['page_or_section']), r['_id']))
    return out


def _page_number(locator_text):
    m = re.search(r'PDF pp?\. (\d+)', str(locator_text))
    return int(m.group(1)) if m else 0


# ------------------------------------------------------------------ writing
_THIN = Side(style='thin', color='B4C6E7')
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)
_HEAD_BORDER = Border(*(Side(style='thin', color='A6A6A6'),) * 4)


def _sheet(wb, name, columns, widths, rows, table_name):
    ws = wb.create_sheet(name)
    ws.freeze_panes = 'A2'
    ws.row_dimensions[1].height = 38
    head_font = Font(bold=True, color='FFFFFF')
    head_fill = PatternFill('solid', fgColor='1F4E78')
    for col, (field, width) in enumerate(zip(columns, widths), 1):
        cell = ws.cell(1, col, field)
        cell.font, cell.fill, cell.border = head_font, head_fill, _HEAD_BORDER
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        ws.column_dimensions[get_column_letter(col)].width = width
    blue, white = PatternFill('solid', fgColor='DDEBF7'), PatternFill('solid', fgColor='FFFFFF')
    for i, row in enumerate(rows, 2):
        longest = max(len(str(row.get(f) or '')) for f in columns
                      if f in {'policy_action', 'target_description', 'evidence_quote', 'explanation'})
        ws.row_dimensions[i].height = min(360, max(60, 18 * -(-longest // 110)))
        fill = blue if i % 2 == 0 else white
        for col, field in enumerate(columns, 1):
            value = row.get(field)
            if value is None:
                value = ''
            cell = ws.cell(i, col, value)
            cell.fill, cell.border = fill, _BORDER
            cell.alignment = Alignment(horizontal='center' if field in CENTERED else None, vertical='top',
                                       wrap_text=True)
    last = max(2, len(rows) + 1)
    letter = get_column_letter(len(columns))
    if rows:
        table = Table(displayName=table_name, ref=f'A1:{letter}{len(rows) + 1}')
        table.tableStyleInfo = TableStyleInfo(name='TableStyleMedium2', showRowStripes=True)
        ws.add_table(table)
    else:
        ws.auto_filter.ref = f'A1:{letter}1'
    col = get_column_letter(columns.index('alignment_with_roadmap') + 1)
    for value, bg, fg in (('High', 'C6EFCE', '006100'), ('Medium', 'FFEB9C', '9C6500'), ('Low', 'D9E1F2', '404040')):
        dxf = DifferentialStyle(font=Font(color=fg), fill=PatternFill('solid', bgColor=bg, fgColor=bg))
        rule = Rule(type='containsText', operator='containsText', text=value, dxf=dxf)
        rule.formula = [f'NOT(ISERROR(SEARCH("{value}",{col}2)))']
        ws.conditional_formatting.add(f'{col}2:{col}{last}', rule)
    return ws


def write_workbook(path, actions, targets):
    wb = Workbook()
    wb.remove(wb.active)
    _sheet(wb, 'Policy Actions', ACTION_COLUMNS, ACTION_WIDTHS, actions, 'PolicyActionsTable')
    _sheet(wb, 'Policy Targets', TARGET_COLUMNS, TARGET_WIDTHS, targets, 'PolicyTargetsTable')
    wb.save(path)


def validate(path):
    """Mirror of core/export_validator.py checks, for the paper's 13/20-column layout."""
    wb = load_workbook(path)
    if wb.sheetnames != ['Policy Actions', 'Policy Targets']:
        raise ExportError(f'Unexpected worksheets: {wb.sheetnames}')
    counts = {}
    for name, columns in (('Policy Actions', ACTION_COLUMNS), ('Policy Targets', TARGET_COLUMNS)):
        ws = wb[name]
        headers = [ws.cell(1, i + 1).value for i in range(len(columns))]
        if headers != columns or ws.max_column != len(columns):
            raise ExportError(f'Header mismatch in {name}')
        if ws.freeze_panes != 'A2':
            raise ExportError(f'Header row not frozen in {name}')
        index = {f: i + 1 for i, f in enumerate(columns)}
        required = ['evidence_quote', 'page_or_section', 'links_to_which_Roadmap_Action_number',
                    'alignment_with_roadmap', 'policy_document']
        required += (['policy_action', 'instrument_type'] if name == 'Policy Actions'
                     else ['target_description', 'target', 'target_numeric_value', 'units'])
        rows = 0
        for r in range(2, ws.max_row + 1):
            if not any(str(ws.cell(r, c).value or '').strip() for c in range(1, len(columns) + 1)):
                continue
            rows += 1
            for field in required:
                if not str(ws.cell(r, index[field]).value or '').strip():
                    raise ExportError(f'Required value {field!r} is blank in {name} row {r}.')
            if ws.cell(r, index['alignment_with_roadmap']).value not in ('High', 'Medium', 'Low'):
                raise ExportError(f'Invalid alignment in {name} row {r}.')
            if name == 'Policy Targets' and not isinstance(ws.cell(r, index['target_numeric_value']).value,
                                                           (int, float)):
                raise ExportError(f'target_numeric_value is not numeric in {name} row {r}.')
            for c in range(1, len(columns) + 1):
                cell = ws.cell(r, c)
                if cell.alignment.wrap_text is not True or cell.border.left.style is None:
                    raise ExportError(f'Formatting missing in {name} row {r} column {c}.')
        if rows:
            if len(ws.tables) != 1:
                raise ExportError(f'Expected one table in {name}.')
            if rows and len(ws.conditional_formatting) == 0:
                raise ExportError(f'Alignment colours missing in {name}.')
        header = ws.cell(1, 1)
        if not header.font.bold or getattr(header.fill.fgColor, 'rgb', '') not in ('FF1F4E78', '001F4E78'):
            raise ExportError(f'Header style wrong in {name}.')
        counts[name] = rows
    return counts


def write_review(path, work):
    """All candidates with every decision, so an analyst can check exclusions as well as inclusions."""
    doc, ledger = work.doc(), work.ledger()
    info = {p['page']: p for p in work.pages()}
    wb = Workbook()
    ws = wb.active
    ws.title = 'All candidates'
    headers = ['id', 'type', 'origin', 'final_status', 'page_or_section', 'description', 'evidence_quote',
               'quote_check', 'domain_hint', 'instrument_type', 'final_code', 'alignment', 'match_decision',
               'rejection_code', 'compared', 'match_explanation', 'review_verdict', 'review_gates_codes',
               'review_explanation', 'second_look', 'scope_gate', 'merged', 'extraction_note']
    ws.append(headers)
    for c in sorted(ledger['candidates'], key=lambda c: (c['page'], c['id'])):
        d, r, s = c.get('decision') or {}, c.get('review') or {}, c.get('second_look') or {}
        change = r.get('change') or {}
        ws.append([
            c['id'], c['type'], c['origin'], c['status'], locator(work, c, info), describe(c), c['quote'],
            f"{c['quote_match']} ({c.get('quote_ratio')})", c.get('domain_hint'),
            c['fields'].get('instrument_type', ''), change.get('match') or d.get('match') or '',
            change.get('alignment') or d.get('alignment') or '', 'MATCHED' if d.get('match') else (
                'REJECTED' if d else ''), d.get('rejection_code') or '',
            '; '.join(f"{e['code']} {'pass' if e['pass'] else 'fail(' + ','.join(e['failed']) + ')'}"
                      + (f": {e['why']}" if e.get('why') else '') for e in d.get('compared', [])),
            d.get('explanation', ''), r.get('verdict', ''),
            ' '.join(r.get('failed_gates', []) + r.get('error_codes', [])), r.get('explanation', ''),
            (('included: ' + s['match']) if s.get('match') else ('confirmed exclusion: ' + s.get('explanation', '')))
            if s else '', ' '.join(d.get('gate') or []),
            ('into ' + c['merged_into']) if c.get('merged_into') else
            ', '.join(m['id'] for m in c.get('merged_from', [])), c.get('note', '')])
    for col, width in enumerate([8, 8, 10, 16, 22, 50, 60, 14, 16, 18, 8, 9, 10, 18, 50, 60, 10, 18, 50, 30, 30,
                                 12, 30], 1):
        ws.column_dimensions[get_column_letter(col)].width = width
    for row in ws.iter_rows(min_row=1):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical='top')
    for cell in ws[1]:
        cell.font = Font(bold=True, color='FFFFFF')
        cell.fill = PatternFill('solid', fgColor='1F4E78')
    ws.freeze_panes = 'A2'
    ws.auto_filter.ref = ws.dimensions
    ws2 = wb.create_sheet('Not included at screening')
    ws2.append(['page', 'reason', 'quote'])
    for n in ledger.get('not_included', []):
        ws2.append([n.get('page'), n.get('reason'), n.get('quote')])
    ws3 = wb.create_sheet('Pages')
    ws3.append(['page', 'printed', 'chars', 'transcribed_from_image', 'tables', 'candidates', 'omission_audit_note'])
    counts = {}
    for c in ledger['candidates']:
        counts[c['page']] = counts.get(c['page'], 0) + 1
    for p in work.pages():
        ws3.append([p['page'], p['printed'], p['chars'], p['transcribed'], p['tables'], counts.get(p['page'], 0),
                    (ledger['audited_pages'].get(str(p['page'])) or {}).get('note', '')])
    ws4 = wb.create_sheet('Run')
    meta = doc['meta']
    from . import VERSION
    for key, value in [('skill', VERSION), ('source PDF', doc['pdf_name']), ('PDF sha256', doc['pdf_sha256']),
                       ('text extraction', doc['text_tool']), *[(k, str(v)) for k, v in meta.items()],
                       ('zero-row challenge', ledger.get('zero_row_note') or ''),
                       ('dropped invalid items', str(len(ledger.get('dropped', []))))]:
        ws4.append([key, value])
    wb.save(path)


# ------------------------------------------------------------------ comparison
def _rows(path):
    wb = load_workbook(path, read_only=True, data_only=True)
    out = {}
    for name in ('Policy Actions', 'Policy Targets'):
        if name not in wb.sheetnames:
            out[name] = []
            continue
        rows = list(wb[name].iter_rows(values_only=True))
        header = [str(h) for h in rows[0]] if rows else []
        out[name] = [dict(zip(header, r)) for r in rows[1:] if any(v is not None for v in r)]
    return out


def _key(text):
    return re.sub(r'[^a-z0-9]', '', str(text or '').casefold())


def compare(path_a, path_b):
    a, b = _rows(path_a), _rows(path_b)
    lines = [f'# Workbook comparison', f'- A: {Path(path_a).name}', f'- B: {Path(path_b).name}', '',
             'Rows are paired when they are on the same or a neighbouring PDF page and their evidence quotes '
             '(or descriptions) mostly overlap. Pairing is approximate; check the listed rows by eye.', '']
    for sheet in ('Policy Actions', 'Policy Targets'):
        ra, rb = a[sheet], b[sheet]
        desc = 'policy_action' if sheet == 'Policy Actions' else 'target_description'
        scores = []
        for i, x in enumerate(ra):
            for j, y in enumerate(rb):
                if abs(_page_number(x.get('page_or_section')) - _page_number(y.get('page_or_section'))) > 1:
                    continue
                qa, qb = _key(x.get('evidence_quote')), _key(y.get('evidence_quote'))
                q = difflib.SequenceMatcher(None, qa, qb).ratio() if qa and qb else 0
                if qa and qb and (qa in qb or qb in qa):
                    q = max(q, 0.9)
                dsc = difflib.SequenceMatcher(None, _key(x.get(desc)), _key(y.get(desc))).ratio()
                value_ok = sheet == 'Policy Actions' or x.get('target_numeric_value') == y.get('target_numeric_value')
                same = x['links_to_which_Roadmap_Action_number'] == y['links_to_which_Roadmap_Action_number']
                score = (q + dsc) / 2 + (0.05 if same else 0) + (0 if value_ok else -0.3)
                if score >= 0.55:
                    scores.append((score, i, j))
        scores.sort(reverse=True)
        used_a, used_b, pairs = set(), set(), []
        for score, i, j in scores:
            if i not in used_a and j not in used_b:
                used_a.add(i)
                used_b.add(j)
                pairs.append((i, j))
        same = [(i, j) for i, j in pairs if ra[i]['links_to_which_Roadmap_Action_number']
                == rb[j]['links_to_which_Roadmap_Action_number']]
        lines += [f'## {sheet}', f'- Rows: A {len(ra)}, B {len(rb)}; paired {len(pairs)}; same Roadmap code in '
                  f'{len(same)} of {len(pairs)} pairs'
                  + (f' ({100 * len(same) // len(pairs)}%)' if pairs else ''),
                  f'- Only in A: {len(ra) - len(pairs)}; only in B: {len(rb) - len(pairs)}', '']
        diff = [(i, j) for i, j in pairs if (i, j) not in same]
        if diff:
            lines.append('### Paired rows with different codes (A code / B code)')
            for i, j in diff:
                lines.append(f"- {ra[i].get('page_or_section')}: {ra[i]['links_to_which_Roadmap_Action_number']} / "
                             f"{rb[j]['links_to_which_Roadmap_Action_number']} | A: {str(ra[i].get(desc))[:110]}")
            lines.append('')
        for label, rows, used in (('A', ra, used_a), ('B', rb, used_b)):
            rest = [r for k, r in enumerate(rows) if k not in used]
            if rest:
                lines.append(f'### Only in {label}')
                for r in rest:
                    lines.append(f"- {r.get('page_or_section')} [{r['links_to_which_Roadmap_Action_number']}] "
                                 f"{str(r.get(desc))[:140]}")
                lines.append('')
    return '\n'.join(lines)
