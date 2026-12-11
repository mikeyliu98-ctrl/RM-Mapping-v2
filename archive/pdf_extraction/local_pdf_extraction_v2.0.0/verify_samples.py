"""Real local OCR verification on known synthetic content; no LLM/cloud calls."""
import argparse
import json
from pathlib import Path

from .pipeline import ExtractionSettings, extract
from .samples import EXPECTED, create_samples
from .storage import now, read_json, write_json


def verify(directory):
    directory = Path(directory)
    sources = create_samples(directory/'samples')
    reports = []
    for source in sources:
        output = directory/source.stem
        document, manifest = extract(source, output,
            settings=ExtractionSettings(mode='ocr', preparation_workers=1))
        page = document['pages'][0]
        prepared = read_json(output/'prepared/page-00001.json')
        tables = [block['table'] for block in page['blocks'] if block['table']]
        values = []
        for table in tables:
            values.append([[cell['text'] for cell in sorted(table['cells'], key=lambda cell:cell['column'])
                if cell['row'] == row] for row in range(table['row_count'])])
        checks = {'explicit_chart_pairs': EXPECTED['chart'] in values,
            'structured_table_values': EXPECTED['table'] in values,
            'actual_page_1_printed_label_91': page['pdf_page_number'] == 1 and page['printed_page_label'] == '91',
            'single_ocr_pass_for_scan': len(prepared['ocr_runs']) == (1 if source == sources[1] else 0),
            'source_atoms_conserved': read_json(output/'diagnostics/page-00001.json')['all_available_source_atoms_retained'],
            'no_figure_bar_noise': not any(block['text'].strip() == '_' for block in page['blocks']),
            'no_inference': manifest.get('local_generation_calls') == 0 and manifest['server'] is None}
        reports.append({'source': source.name, 'pdf_sha256':document['pdf_sha256'], 'checks':checks,
            'passed':all(checks.values()), 'processing_seconds':manifest['processing_seconds'],
            'ocr_passes':len(prepared['ocr_runs']), 'retained_atoms':len(prepared['atoms']),
            'graphical_ocr_records_preserved':len(prepared.get('discarded_graphical_ocr', []))})
    result = {'created_at':now(), 'kind':'synthetic native/layout and real RapidOCR verification',
        'passed':all(row['passed'] for row in reports), 'cases':reports, 'live_qwen_tested':False,
        'limitation':'Synthetic examples validate implemented cases; this does not establish general PDF/OCR accuracy or Windows GPU performance.'}
    write_json(directory/'verification.json', result)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True, help='New folder for paired samples, outputs and verification.json')
    result = verify(parser.parse_args().out)
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result['passed'] else 1)
