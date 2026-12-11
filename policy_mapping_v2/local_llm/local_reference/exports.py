"""Faithful readable views and structured cell exports; JSON remains authoritative."""
import csv
import html
import io
from pathlib import Path

from policy_mapping_v2.workflow.storage import read_json, saved_records


def block_text(block):
    if block['table']:
        table = block['table']
        rows = []
        for row in range(table['row_count']):
            cells = sorted((cell for cell in table['cells'] if cell['row'] == row), key=lambda cell: cell['column'])
            rows.append(' | '.join(cell['text'] for cell in cells))
        return '\n'.join(rows)
    return block['text']


def markdown(document):
    lines = [f'# {document["filename"]}', '', 'Source schema · pdf-content-v1', '']
    for page in document['pages']:
        lines.extend([f'## PDF page {page["pdf_page_number"]}',
            f'Printed page label: {page["printed_page_label"] or "unavailable"} · {page["status"]}', ''])
        for block in page['blocks']:
            if block['table']:
                table = block['table']
                cells = {(cell['row'], cell['column']): cell for cell in table['cells']}
                covered = set()
                lines.append('<table>')
                for row in range(table['row_count']):
                    lines.append('<tr>')
                    for column in range(table['column_count']):
                        if (row, column) in covered:
                            continue
                        cell = cells.get((row, column))
                        if cell is None:
                            lines.append('<td>[unavailable]</td>')
                            continue
                        tag = 'th' if cell['is_header'] else 'td'
                        text = html.escape(cell['text']).replace('\n', '<br>')
                        lines.append(f'<{tag} rowspan="{cell["row_span"]}" colspan="{cell["column_span"]}">{text}</{tag}>')
                        covered.update((r,c) for r in range(row,row+cell['row_span']) for c in range(column,column+cell['column_span']))
                    lines.append('</tr>')
                lines.append('</table>')
            else:
                lines.append(('### ' if block['block_type'] in {'heading', 'title'} else '')+block['text'])
            if block['source_image_ref']:
                lines.append(f'[Original source image]({block["source_image_ref"]})')
            lines.extend('Uncertainty: '+note for note in block['uncertainty_notes'])
            lines.append('')
        lines.extend('Page note: '+note for note in page['uncertainty_notes'])
    return '\n'.join(lines)


def workbook(document, manifest, directory):
    import xlsxwriter
    path = Path(directory)/'content_comparison.xlsx'
    book = xlsxwriter.Workbook(path, {'strings_to_formulas': False, 'strings_to_urls': False})
    header = book.add_format({'bold': True, 'bg_color': '#D9EAF7', 'text_wrap': True})
    wrap = book.add_format({'text_wrap': True, 'valign': 'top'})
    def sheet(name, headers, rows):
        page = book.add_worksheet(name)
        page.write_row(0, 0, headers, header)
        page.freeze_panes(1, 0)
        page.set_column(0, len(headers)-1, 20)
        for index, values in enumerate(rows, 1):
            for col, value in enumerate(values):
                if isinstance(value, str) and len(value) > 32000:
                    # The authoritative cell value remains intact in JSON. Excel
                    # parts are additional rows, never silent string truncation.
                    page.write(index, col, value[:32000], wrap)
                    extra = book.get_worksheet_by_name('Long Text') or book.add_worksheet('Long Text')
                    start = getattr(extra, '_next_source_row', 0)
                    for offset in range(0, len(value), 32000):
                        extra.write_row(start, 0, [name, index, col, offset, value[offset:offset+32000]], wrap)
                        start += 1
                    extra._next_source_row = start
                else:
                    page.write(index, col, '' if value is None else value, wrap)
        if rows:
            page.autofilter(0, 0, len(rows), len(headers)-1)
    sheet('Summary', ['Measure', 'Value'], [
        ['PDF SHA256', document['pdf_sha256']], ['Schema', document['schema_version']],
        ['Actual PDF pages', document['total_pdf_pages']], ['Selected pages', str(manifest['selected_pages'])],
        ['Local model', (manifest.get('server') or {}).get('model', 'No model inference used')],
        ['Provider API cost USD', 0], ['Local hardware/electricity cost', 'Not measured'],
        ['Prompt', manifest['prompt_version']], ['Full coverage certified', False]])
    rows, cells, warnings = [], [], []
    for page in document['pages']:
        for block in page['blocks']:
            rows.append([page['pdf_page_number'], page['printed_page_label'], block['block_id'],
                block['block_type'], block['reading_order'], block_text(block), block['extraction_method'],
                block['source_image_ref'], '; '.join(block['uncertainty_notes'])])
            for cell in (block['table'] or {}).get('cells', []):
                cells.append([page['pdf_page_number'], block['block_id'], cell['row'], cell['column'],
                    cell['row_span'], cell['column_span'], cell['text'], '; '.join(cell['uncertainty_notes'])])
        warnings.extend([page['pdf_page_number'], note] for note in page['uncertainty_notes'])
    sheet('Content', ['PDF page', 'Printed label', 'Block', 'Type', 'Reading order', 'Text', 'Method', 'Image', 'Notes'], rows)
    sheet('Table Cells', ['PDF page', 'Block', 'Row', 'Column', 'Row span', 'Column span', 'Text', 'Notes'], cells)
    sheet('Warnings', ['PDF page', 'Note'], warnings)
    calls = [read_json(path) for path in saved_records(Path(directory) / 'calls')]
    sheet('Local Calls', ['Call', 'Page', 'Attempt', 'Status', 'Seconds', 'Prompt tokens', 'Completion tokens'], [
        [call['id'], call['pdf_page_number'], call['attempt'], call['status'], call.get('seconds'),
            (call.get('usage') or {}).get('prompt_tokens'), (call.get('usage') or {}).get('completion_tokens')] for call in calls])
    book.close()
    return path


def save(document, manifest, directory):
    directory = Path(directory)
    (directory/'assembled.md').write_text(markdown(document), encoding='utf-8')
    (directory/'extracted_text.txt').write_text('\n\n'.join(
        f'--- PDF page {page["pdf_page_number"]} ---\n'+'\n'.join(block_text(block) for block in page['blocks'])
        for page in document['pages']), encoding='utf-8')
    workbook(document, manifest, directory)
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(['pdf_page', 'source_id', 'text', 'confidence', 'x0', 'y0', 'x1', 'y1'])
    for path in sorted((directory/'prepared').glob('*.json')):
        prepared = read_json(path)
        for atom in prepared['atoms']:
            if atom['method'] == 'ocr':
                writer.writerow([prepared['pdf_page_number'], atom['id'], atom['text'], atom['confidence'],
                    *[atom['bbox'][key] for key in ('x0', 'y0', 'x1', 'y1')]])
    (directory/'ocr_lines.csv').write_text(stream.getvalue(), encoding='utf-8-sig')
