"""Generate matched synthetic native/scanned fixtures and source-hash-bound references."""
from pathlib import Path

import pymupdf as fitz

from .storage import digest, write_json

EXPECTED = {'chart': [['2023', '42%'], ['2024', '51%'], ['2025', '62%']],
    'table': [['Indicator', 'Value'], ['Sites surveyed', '27'], ['Annual savings', '18.5 MWh'], ['Coverage', 'Rural areas']]}


def create_samples(directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    native = directory/'native_content_benchmark.pdf'
    with fitz.open() as pdf:
        page = pdf.new_page(width=600, height=800)
        page.insert_text((45, 48), 'OFFLINE OCR BENCHMARK', fontsize=19)
        page.insert_text((45, 78), 'Energy access summary - synthetic test figures only.', fontsize=12)
        page.insert_text((45, 122), 'Figure 1. Electricity access by year', fontsize=13)
        for x, (year, percent) in zip((150, 290, 430), EXPECTED['chart']):
            height = int(percent[:-1])*2
            page.draw_rect(fitz.Rect(x-23, 330-height, x+23, 330), color=(.12,.42,.65), fill=(.12,.42,.65))
            page.insert_text((x-12, 320-height), percent, fontsize=12)
            page.insert_text((x-14, 350), year, fontsize=12)
        page.insert_text((45, 400), 'Table 1. Solar pumping summary', fontsize=13)
        for y in (425, 465, 505, 545, 585):
            page.draw_line((45, y), (555, y), width=1)
        for x in (45, 365, 555):
            page.draw_line((x, 425), (x, 585), width=1)
        for row, values in enumerate(EXPECTED['table']):
            page.insert_text((57, 451+40*row), values[0], fontsize=12)
            page.insert_text((377, 451+40*row), values[1], fontsize=12)
        page.insert_text((45, 640), 'Footnote: All numbers are synthetic and are not policy commitments.', fontsize=10)
        page.insert_text((45, 754), 'Printed page 91', fontsize=10)
        pdf.set_page_labels([{'startpage': 0, 'prefix': '', 'style': 'D', 'firstpagenum': 91}])
        pdf.save(native)
        image = directory/'scanned_source.png'
        page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False).save(image)
    scan = directory/'scanned_ocr_benchmark.pdf'
    with fitz.open() as pdf:
        page = pdf.new_page(width=600, height=800)
        page.insert_image(page.rect, filename=image)
        pdf.set_page_labels([{'startpage': 0, 'prefix': '', 'style': 'D', 'firstpagenum': 91}])
        pdf.save(scan)
    for path in (native, scan):
        write_json(path.with_suffix('.expected.json'), {'pdf_sha256': digest(path.read_bytes()),
            'actual_pdf_page_number': 1, 'printed_page_label': '91', 'synthetic_reference': True, **EXPECTED})
    return [native, scan]
