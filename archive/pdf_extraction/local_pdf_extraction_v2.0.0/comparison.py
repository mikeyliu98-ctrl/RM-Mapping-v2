"""Source-bound comparisons; segmentation counts never certify completeness."""
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path
import re

from pdf_content_benchmark.schemas import DocumentContent
from .exports import block_text
from .storage import read_json, write_json


def compare(first, second, directory, *, reference=False):
    paths = [Path(first), Path(second)]
    documents = [DocumentContent.model_validate(read_json(path)).model_dump(mode='json') for path in paths]
    left, right = documents
    if left['pdf_sha256'] != right['pdf_sha256'] or left['total_pdf_pages'] != right['total_pdf_pages']:
        raise ValueError('Comparison requires the same original PDF hash and actual page count; these references belong to different PDFs')
    report = {'pdf_sha256': left['pdf_sha256'], 'comparison_kind': 'provided reference' if reference else 'pipeline comparison',
        'model_only_controlled_comparison': False,
        'reference_human_review_verified': False,
        'limitation': 'Differences do not establish which extraction is correct without a reviewed source reference. Prompt/preparation may differ.',
        'pages': []}
    if reference:
        review = paths[1].with_name(paths[1].stem+'.review.json')
        if review.exists():
            receipt = read_json(review)
            if receipt.get('pdf_sha256') != left['pdf_sha256']:
                raise ValueError('Reference review belongs to a different PDF')
            report['reference_human_review_verified'] = receipt.get('human_reviewed') is True
    by_page = [{page['pdf_page_number']: page for page in doc['pages']} for doc in documents]
    for number in range(1, left['total_pdf_pages']+1):
        pages = [values.get(number, {'blocks': [], 'status': 'failed'}) for values in by_page]
        texts = ['\n'.join(block_text(block) for block in page['blocks']) for page in pages]
        words = [re.findall(r'\w+(?:[.,]\d+)*|%', text, re.UNICODE) for text in texts]
        counters = [Counter(word.casefold() for word in value) for value in words]
        numeric = [Counter(re.findall(r'(?<!\w)\d+(?:[.,]\d+)*(?:\s*%)?', text)) for text in texts]
        table_cells = [Counter((cell['row'], cell['column'], cell['row_span'], cell['column_span'], cell['text'])
            for block in page['blocks'] if block['table'] for cell in block['table']['cells']) for page in pages]
        shared = sum((counters[0] & counters[1]).values())
        report['pages'].append({'pdf_page_number': number, 'first_status': pages[0]['status'], 'second_status': pages[1]['status'],
            'tokens_in_first': sum(counters[0].values()), 'tokens_in_second': sum(counters[1].values()),
            'shared_token_fraction_of_second': shared/max(1, sum(counters[1].values())),
            'tokens_only_in_first': dict(counters[0]-counters[1]), 'tokens_only_in_second': dict(counters[1]-counters[0]),
            'numbers_only_in_first': dict(numeric[0]-numeric[1]), 'numbers_only_in_second': dict(numeric[1]-numeric[0]),
            'reading_order_agreement': SequenceMatcher(None, words[0], words[1], autojunk=True).ratio(),
            'table_cell_position_text_agreement': sum((table_cells[0] & table_cells[1]).values())/max(1, sum(table_cells[1].values())),
            'actual_page_reference_valid': all(block['pdf_page_number'] == number for page in pages for block in page['blocks'])})
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    write_json(directory/'comparison.json', report)
    import xlsxwriter
    with xlsxwriter.Workbook(directory/'comparison.xlsx', {'strings_to_formulas': False, 'strings_to_urls': False}) as book:
        sheet = book.add_worksheet('Page comparison')
        headings = ['PDF page', 'First status', 'Second status', 'Shared text / second', 'Order agreement', 'Cell agreement', 'Numeric differences']
        sheet.write_row(0, 0, headings)
        for index, row in enumerate(report['pages'], 1):
            sheet.write_row(index, 0, [row['pdf_page_number'], row['first_status'], row['second_status'],
                row['shared_token_fraction_of_second'], row['reading_order_agreement'], row['table_cell_position_text_agreement'],
                str({'first': row['numbers_only_in_first'], 'second': row['numbers_only_in_second']})])
        sheet.freeze_panes(1, 0)
        sheet.set_column(0, 6, 22)
        info = book.add_worksheet('Comparison limits')
        info.write_column(0, 0, [report['comparison_kind'], report['limitation'], 'Block count is not a completeness measure',
            'Reference reviewed: '+str(report['reference_human_review_verified'])])
        info.set_column(0, 0, 100)
    return report
