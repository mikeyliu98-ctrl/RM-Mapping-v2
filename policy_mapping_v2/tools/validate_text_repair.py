"""Offline regression probe using saved Docling pages and the original PDF.

Run with POLICY_WORKFLOW_VERSION=v2.0 from the project root. This utility never
creates a provider client or changes an existing run.
"""
import argparse
from copy import deepcopy
from pathlib import Path
import re
import time

import pymupdf as fitz

from policy_mapping_v2.extraction.docling_stage import assemble_page
from policy_mapping_v2.workflow.storage import atomic_record, file_digest, read_json, saved_path
from policy_mapping_v2.extraction.text_quality import TextRepairer, assess


def text(page):
    return re.sub(r'\s+', ' ', ' '.join(b['text'] for b in page['blocks'])).casefold()


def regression_checks(number, page):
    """Human-observed passages from this PDF; never used as extraction rules."""
    content = text(page)
    checks = {}
    phrases = {19: ['stud identification', 'animal genetic resources', 'exportation, distribution and sale of animal'],
               20: ['training needs', 'compel the production of any information required'],
               23: ['by notice in the gazette'],
               60: ['satisfied that the application', 'registration or'],
               63: ['print or the label']}
    for phrase in phrases.get(number, []):
        checks[phrase] = phrase in content
    if number == 60:
        points = [content.find(p) for p in ('ownership of any registered', '86.', '87.')]
        checks['ownership precedes sections 86 and 87'] = all(p >= 0 for p in points) and points == sorted(points)
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('extraction', type=Path, help='Saved Stage 1 assembled.md')
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--pages', default='1,19,20,23,34,60,63')
    args = parser.parse_args()
    content = read_json(args.extraction)
    source = args.extraction.parent/'source.pdf'
    if file_digest(source) != content['pdf_sha256']:
        raise ValueError('Source PDF differs from the saved extraction')
    selected = [int(n) for n in args.pages.split(',')]
    if len(set(selected)) != len(selected) or any(n < 1 or n > content['total_pdf_pages'] for n in selected):
        raise ValueError('Select distinct actual PDF pages inside the document')
    if args.output.resolve().is_relative_to(args.extraction.parent.resolve()):
        raise ValueError('Write validation artifacts outside the original extraction')
    repairer, rows = TextRepairer({'vision_fallback': False}), []
    began = time.perf_counter()
    with fitz.open(source) as pdf:
        for number in selected:
            original = pdf[number-1]
            before = deepcopy(content['pages'][number-1])
            raw = saved_path(args.extraction.parent/'docling'/f'page-{number:05d}.json.gz')
            if raw.is_file():
                before = assemble_page(read_json(raw), number, original.rect.width, original.rect.height,
                    source_page=original, printed_label=original.get_label() or None)
            after, receipt = repairer.repair(before, original, args.output)
            row = {'pdf_page_number': number, 'before_quality': assess(before), 'after_quality': assess(after),
                   'status': after['status'], 'repair_attempted': receipt is not None,
                   'unresolved_block_ids': receipt['unresolved_block_ids'] if receipt else [],
                   'checks_before': regression_checks(number, before), 'checks_after': regression_checks(number, after)}
            rows.append(row)
            print(number, row['status'], 'checks:', row['checks_after'], flush=True)
    result = {'version': 'text-repair-regression-v1', 'source_pdf_sha256': content['pdf_sha256'],
              'source_extraction': str(args.extraction.resolve()), 'pages': rows,
              'seconds': time.perf_counter()-began, 'new_api_calls': 0, 'api_cost_usd': 0,
              'all_observed_passages_repaired': all(all(r['checks_after'].values()) for r in rows),
              'zero_omissions_certified': False}
    body = '# Targeted text repair validation\n\nLocal OCR only. New API calls: 0. Existing run unchanged.\n\n'
    body += '| PDF page | Status | Passed passage checks | Total passage checks |\n|---|---|---:|---:|\n'
    body += '\n'.join(f"| {r['pdf_page_number']} | {r['status']} | {sum(r['checks_after'].values())} | {len(r['checks_after'])} |" for r in rows)
    atomic_record(args.output/'summary.md', result, body=body)
    print('Report:', args.output/'summary.md', flush=True)


if __name__ == '__main__':
    main()
