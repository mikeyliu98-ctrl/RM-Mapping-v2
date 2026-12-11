from copy import deepcopy
import json
from pathlib import Path

import httpx
import pymupdf as fitz
import pytest

from local_pdf_extraction.assembly import assemble_page
from local_pdf_extraction.client import LocalClient, LocalSettings, bounded_batches
from local_pdf_extraction.comparison import compare
from local_pdf_extraction.pipeline import ExtractionSettings, extract
from local_pdf_extraction.preparation import deduplicate, prepare_page
from local_pdf_extraction.samples import create_samples
from local_pdf_extraction.storage import digest, read_json


@pytest.fixture
def samples(tmp_path):
    return create_samples(tmp_path/'samples')


class OCR:
    snapshot = {'fixture': True}
    def __init__(self):
        self.calls = []
    def recognize(self, image):
        from PIL import Image
        self.calls.append(image)
        with Image.open(image) as source:
            sx, sy = source.width/600, source.height/800
        lines = [('OFFLINE OCR BENCHMARK', (45,30,340,49)),
            ('Energy access summary - synthetic test figures only.', (45,65,510,80)),
            ('Indicator', (57,435,120,453)), ('Value', (377,435,420,453)),
            ('Sites surveyed', (57,475,155,493)), ('27', (377,475,400,493)),
            ('Annual savings', (57,515,155,533)), ('18.5 MWh', (377,515,445,533)),
            ('Footnote: All numbers are synthetic.', (45,625,350,642))]
        return [{'text': text, 'confidence': .98, 'polygon': [[x0*sx,y0*sy],[x1*sx,y0*sy],
            [x1*sx,y1*sy],[x0*sx,y1*sy]]} for text,(x0,y0,x1,y1) in lines]


def test_native_shortcut_preserves_values_tables_and_printed_page_without_a_model(samples, tmp_path):
    document, run = extract(samples[0], tmp_path/'result',
        settings=ExtractionSettings(ocr=False, preparation_workers=1))
    page = document['pages'][0]
    assert page['pdf_page_number'] == 1 and page['printed_page_label'] == '91'
    assert any(block['table'] for block in page['blocks'])
    assert any(block['block_type'] == 'heading' and block['text'] == 'OFFLINE OCR BENCHMARK'
        for block in page['blocks'])
    derived = [block for block in page['blocks'] if block['table'] and block.get('visual_extraction_notes', '').startswith('One printed value')]
    assert len(derived) == 1
    assert [(cell['row'], cell['column'], cell['text']) for cell in derived[0]['table']['cells']] == [
        (0,0,'2023'), (0,1,'42%'), (1,0,'2024'), (1,1,'51%'), (2,0,'2025'), (2,1,'62%')]
    all_text = json.dumps(page, ensure_ascii=False)
    assert '18.5 MWh' in all_text and '27' in all_text and '42%' in all_text
    assert run['server'] is None and run.get('local_generation_calls') == 0
    assert (tmp_path/'result/content_comparison.xlsx').is_file()
    assert read_json(tmp_path/'result/diagnostics/page-00001.json')['all_available_source_atoms_retained']


def test_full_scan_runs_ocr_once_and_preserves_coordinate_confidence_evidence(samples, tmp_path):
    engine = OCR()
    prepared = prepare_page(samples[1], 1, tmp_path/'result', engine=engine, dpi=144)
    assert len(engine.calls) == len(prepared['ocr_runs']) == 1
    assert prepared['picture_decisions'][0]['embedded_views_suppressed'] == 1
    assert prepared['atoms'][0]['bbox']['x0'] == pytest.approx(45, abs=1)
    assert all(atom['confidence'] == .98 for atom in prepared['atoms'])


def test_model_cannot_invent_text_or_delete_source_ids(samples, tmp_path):
    prepared = prepare_page(samples[1], 1, tmp_path/'result', engine=OCR())
    prepared['grids'] = []
    first = prepared['atoms'][0]['id']
    page, proof = assemble_page(prepared, [
        {'kind': 'heading', 'ids': [first], 'cells': []},
        {'kind': 'paragraph', 'ids': ['foreign-page-text'], 'cells': []},
        {'kind': ['invalid-kind'], 'ids': [first], 'cells': []},
        {'kind': 'paragraph', 'ids': [first], 'cells': []}])
    assert proof['all_available_source_atoms_retained'] and proof['rejected_structure_groups']
    assert set(proof['represented_source_ids']) == {atom['id'] for atom in prepared['atoms']}
    assert '18.5 MWh' in json.dumps(page) and 'foreign-page-text' not in json.dumps(page)


def test_spatial_duplicate_suppression_keeps_repeated_numbers_in_different_cells():
    def atom(identity, y):
        return {'id': identity, 'text': '27', 'method': 'ocr', 'bbox': {'x0': 10, 'y0': y, 'x1': 25, 'y1': y+10}}
    kept, dropped = deduplicate([atom('one', 10), atom('duplicate', 10), atom('another-row', 40)])
    assert [atom['id'] for atom in kept] == ['one', 'another-row'] and len(dropped) == 1


@pytest.mark.parametrize('url', ['https://api.openai.com/v1', 'http://192.168.1.5:8080',
    'http://localhost:8080@evil.example', 'http://127.0.0.1:8080/?key=secret'])
def test_local_mode_cannot_send_documents_to_remote_or_credential_urls(url):
    with pytest.raises(ValueError):
        LocalSettings(server=url)


def fake_transport(captured, *, truncate=False):
    def request(req):
        body = json.loads(req.content) if req.content else None
        captured.append((req.method, req.url.path, body))
        if req.url.path == '/health':
            return httpx.Response(200, json={'status': 'ok'})
        if req.url.path == '/v1/models':
            return httpx.Response(200, json={'data': [{'id': 'Qwen-test.gguf'}]})
        if req.url.path == '/props':
            return httpx.Response(200, json={'default_generation_settings': {'n_ctx': 2048}})
        if req.url.path == '/apply-template':
            return httpx.Response(200, json={'prompt': json.dumps(body['messages'])})
        if req.url.path == '/tokenize':
            return httpx.Response(200, json={'tokens': list(range(len(body['content'])//3))})
        if req.url.path == '/v1/chat/completions':
            atoms = json.loads(body['messages'][1]['content'])['atoms']
            result = {'groups': [{'kind': 'paragraph', 'ids': [atom[0] for atom in atoms], 'cells': []}]}
            return httpx.Response(200, json={'choices': [{'finish_reason': 'length' if truncate else 'stop',
                'message': {'content': json.dumps(result)}}], 'usage': {'prompt_tokens': 120, 'completion_tokens': 30}})
        return httpx.Response(404)
    return httpx.MockTransport(request)


def test_llama_request_is_measured_bounded_and_logged_without_cloud_parameters(samples, tmp_path):
    captured = []
    client = LocalClient(LocalSettings(), tmp_path/'result', transport=fake_transport(captured))
    document, run = extract(samples[1], tmp_path/'result', engine=OCR(), client=client,
        settings=ExtractionSettings(preparation_workers=1))
    requests = [body for method,path,body in captured if path == '/v1/chat/completions']
    assert requests and run['server']['model'] == 'Qwen-test.gguf'
    assert all('service_tier' not in body and 'reasoning' not in body and 'store' not in body for body in requests)
    assert read_json(next((tmp_path/'result/calls').glob('*.json')))['status'] == 'complete'
    assert any(block['text'] for block in document['pages'][0]['blocks'])
    client.close()


def test_truncation_does_not_count_as_success_or_lose_ocr_text(samples, tmp_path):
    client = LocalClient(LocalSettings(), tmp_path/'result', transport=fake_transport([], truncate=True))
    document, run = extract(samples[1], tmp_path/'result', engine=OCR(), client=client,
        settings=ExtractionSettings(preparation_workers=1))
    assert document['pages'][0]['status'] == 'partial'
    assert '18.5 MWh' in json.dumps(document)
    assert all(read_json(path)['status'] == 'failed' for path in (tmp_path/'result/calls').glob('*.json'))
    client.close()


def test_resume_reuses_pages_but_rejects_tampered_images(samples, tmp_path):
    out = tmp_path/'result'
    settings = ExtractionSettings(ocr=False, preparation_workers=1)
    first, _ = extract(samples[0], out, settings=settings)
    second, _ = extract(samples[0], out, settings=settings)
    assert first == second
    (out/'pdf/images/page-00001.png').write_bytes(b'changed')
    with pytest.raises(ValueError, match='source image/evidence changed'):
        extract(samples[0], out, settings=settings)


def test_different_pdfs_cannot_be_compared_even_when_the_visible_sample_is_the_same(samples, tmp_path):
    for index, source in enumerate(samples):
        extract(source, tmp_path/str(index), engine=OCR(), settings=ExtractionSettings(mode='ocr', preparation_workers=1))
    with pytest.raises(ValueError, match='different PDFs'):
        compare(tmp_path/'0/assembled.json', tmp_path/'1/assembled.json', tmp_path/'comparison')


def test_reading_order_keeps_left_column_before_right(tmp_path):
    source = tmp_path/'columns.pdf'
    with fitz.open() as pdf:
        page = pdf.new_page(width=600, height=800)
        page.insert_text((40, 50), 'Full width source heading', fontsize=20)
        for row in range(4):
            page.insert_text((40, 150+35*row), f'Left source paragraph {row}.', fontsize=12)
            page.insert_text((340, 150+35*row), f'Right source paragraph {row}.', fontsize=12)
        pdf.save(source)
    document, _ = extract(source, tmp_path/'result', settings=ExtractionSettings(ocr=False, preparation_workers=1))
    texts = [block['text'] for block in document['pages'][0]['blocks']]
    assert texts.index('Left source paragraph 3.') < texts.index('Right source paragraph 0.')


def test_empty_scan_cannot_silently_pass(samples, tmp_path):
    class Empty:
        def recognize(self, path):
            return []
    document, run = extract(samples[1], tmp_path/'empty', engine=Empty(),
        settings=ExtractionSettings(mode='ocr',preparation_workers=1))
    assert document['pages'][0]['status'] == 'unreadable'
    assert run['status'] == 'partial'
    assert any(block['source_image_ref'] for block in document['pages'][0]['blocks'])


def test_oversize_atoms_are_preserved_and_tokenizer_splits_without_truncation():
    class Context:
        def fits(self, atoms):
            return len(atoms) < 3 and all(len(atom['text']) < 100 for atom in atoms)
    source = [{'id':str(number),'text':'x'*200 if number == 2 else 'text'} for number in range(8)]
    batches = list(bounded_batches(source, Context()))
    assert [] in batches
    assert [atom['id'] for batch in batches for atom in batch] == ['0','1','3','4','5','6','7']
    assert len(source[2]['text']) == 200


def test_retry_incomplete_preserves_earlier_receipts_and_exact_source(samples, tmp_path):
    output = tmp_path/'retry'
    settings = ExtractionSettings(preparation_workers=1)
    first_client = LocalClient(LocalSettings(), output, transport=fake_transport([],truncate=True))
    first, _ = extract(samples[1], output, engine=OCR(),client=first_client,settings=settings)
    first_client.close()
    prior = {path.name:path.read_bytes() for path in (output/'calls').glob('*.json')}
    next_client = LocalClient(LocalSettings(), output, transport=fake_transport([]))
    second, _ = extract(samples[1], output, engine=OCR(),client=next_client,settings=settings,retry_incomplete=True)
    next_client.close()
    assert first['pages'][0]['status'] == 'partial'
    assert all((output/'calls'/name).read_bytes() == data for name,data in prior.items())
    assert len(list((output/'calls').glob('*.json'))) > len(prior)
    assert list((output/'history').glob('page-*.json'))
    assert second['pdf_sha256'] == first['pdf_sha256']


def test_measured_native_merged_cells_preserve_span_and_text(tmp_path):
    source = tmp_path/'merged.pdf'
    with fitz.open() as pdf:
        page = pdf.new_page(width=400,height=400)
        for y in (80,120,160,200):
            page.draw_line((40,y),(360,y))
        for x in (40,360):
            page.draw_line((x,80),(x,200))
        page.draw_line((200,120),(200,200))
        page.insert_text((55,105),'Combined heading')
        page.insert_text((55,145),'Left A')
        page.insert_text((215,145),'Right A')
        page.insert_text((55,185),'Left B')
        page.insert_text((215,185),'Right B')
        pdf.save(source)
    document,_ = extract(source,tmp_path/'merged',settings=ExtractionSettings(ocr=False,preparation_workers=1))
    cells = [cell for block in document['pages'][0]['blocks'] if block['table'] for cell in block['table']['cells']]
    heading = next(cell for cell in cells if cell['text'] == 'Combined heading')
    assert heading['column_span'] == 2 and heading['row_span'] == 1
    assert {cell['text'] for cell in cells} == {'Combined heading','Left A','Right A','Left B','Right B'}

