"""Standalone local-only PDF testing, with page inspection and same-source comparison."""
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import streamlit as st

from local_pdf_extraction import VERSION
from local_pdf_extraction.client import LocalClient, LocalSettings
from local_pdf_extraction.ocr import RapidEngine
from local_pdf_extraction.pipeline import ExtractionSettings, extract
from local_pdf_extraction.storage import now, read_json


def page_tiles(pages):
    from html import escape
    blocks = []
    for number, page in sorted(pages.items(), key=lambda item: int(item[0])):
        status = page.get('status', 'queued')
        color = '#bbf7d0' if status == 'complete' else '#fef08a' if status in {'running', 'warning'} else '#fecaca' if status == 'failed' else '#e2e8f0'
        label = escape(f"PDF page {number}: {page.get('phase', '')} · {page.get('message', '')}", quote=True)
        blocks.append(f'<span title="{label}" style="display:inline-block;background:{color};color:#0f172a;padding:6px 9px;margin:3px;border-radius:4px">{number}</span>')
    return ''.join(blocks)


def main():
    st.set_page_config(page_title='Local PDF content extraction', layout='wide')
    st.title('Local PDF content extraction')
    st.caption(f'Version {VERSION} · Native text + RapidOCR coordinates + Qwen structure · No policy interpretation or cloud fallback')
    with st.sidebar:
        server = st.text_input('llama.cpp server', value='http://127.0.0.1:8080')
        model = st.text_input('Loaded model ID', value='auto')
        context = st.number_input('Server slot context tokens', min_value=1024, max_value=262144, value=2048, step=1024)
        output = st.number_input('Maximum generated tokens', min_value=64, max_value=8192, value=512, step=64)
        thinking = st.checkbox('Enable model thinking', value=False)
        workers = st.number_input('Local preparation workers', min_value=1, max_value=2, value=2)
        use_ocr = st.checkbox('Selective RapidOCR', value=True)
        structure_all = st.checkbox('Structure reliable native pages too', value=False)
        paths = {}
        with st.expander('Optional installed OCR ONNX files'):
            for kind in ('Det', 'Cls', 'Rec'):
                value = st.text_input(kind+' model path')
                if value.strip():
                    paths[kind] = value.strip()
        st.caption('One inference slot matches the laptop setup. OCR uses CPU. Required models must already exist locally.')
        if st.button('Check local setup'):
            client = None
            try:
                local = LocalSettings(server=server, model=model, context_tokens=int(context),
                    max_output_tokens=int(output), enable_thinking=thinking)
                client = LocalClient(local, ROOT/'local_pdf_extraction/diagnostics'/now().replace(':','-'))
                st.json(client.preflight())
                engine = RapidEngine(paths)
                engine.load()
                st.success('Local server and installed OCR models are ready')
            except Exception as exc:
                st.error(str(exc))
            finally:
                if client:
                    client.close()
    upload = st.file_uploader('PDF to extract', type=['pdf'])
    run_mode = st.radio('Processing mode', ['Extract and structure', 'OCR only'], horizontal=True)
    st.caption('Python emits every retained source atom. OCR can still misread text; chart associations and uncertain table topology remain explicit and images are retained.')
    progress = st.empty()
    if st.button('Run local PDF extraction', type='primary', disabled=upload is None):
        source = None
        try:
            local = LocalSettings(server=server, model=model, context_tokens=int(context),
                max_output_tokens=int(output), enable_thinking=thinking)
            slug = re.sub(r'[^A-Za-z0-9._-]+', '-', model)[:70] or 'auto'
            directory = ROOT/'local_pdf_extraction/results'/(now().replace(':','-')+'_'+slug)
            directory.mkdir(parents=True)
            source = directory.with_name(directory.name+'-upload.pdf')
            source.write_bytes(upload.getvalue())
            def update(event):
                with progress.container():
                    pages = event['pages']
                    done = sum(page['status'] in {'complete', 'warning', 'failed'} for page in pages.values())
                    st.progress(done/max(1,len(pages)), text=event['message'])
                    st.markdown(page_tiles(pages), unsafe_allow_html=True)
            document, manifest = extract(source, directory, local=local,
                settings=ExtractionSettings(ocr=use_ocr, preparation_workers=int(workers),
                    structure_all=structure_all, mode='ocr' if run_mode == 'OCR only' else 'extract'),
                model_paths=paths, progress=update, filename=upload.name)
            actual = (manifest.get('server') or {}).get('model') or (
                'rapidocr-python' if manifest.get('ocr_models') else 'native-python')
            labelled = directory.with_name(directory.name.split('_',1)[0]+'_'+
                (re.sub(r'[^A-Za-z0-9._-]+','-',actual)[:96] or 'local-model'))
            if labelled != directory and not labelled.exists():
                directory.rename(labelled)
                directory = labelled
            st.session_state['local_pdf_result'] = str(directory)
            st.success('Available content saved with recorded uncertainty')
        except Exception as exc:
            st.error(str(exc))
        finally:
            if source:
                source.unlink(missing_ok=True)
    saved = st.session_state.get('local_pdf_result')
    if not saved:
        return
    directory = Path(saved)
    document = read_json(directory/'assembled.json')
    st.caption(str(directory))
    columns = st.columns(3)
    for col, name, mime in zip(columns, ('assembled.json', 'assembled.md', 'content_comparison.xlsx'),
            ('application/json', 'text/markdown', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')):
        col.download_button('Download '+name, (directory/name).read_bytes(), name, mime)
    number = st.selectbox('Actual PDF page to inspect', [page['pdf_page_number'] for page in document['pages']])
    page = next(page for page in document['pages'] if page['pdf_page_number'] == number)
    left, right = st.columns(2)
    image = directory/'pdf/images'/f'page-{number:05d}.png'
    if image.exists():
        left.image(str(image), caption=f'Original PDF page {number}')
    right.json(page, expanded=False)
    other = st.file_uploader('Compare with another extraction JSON for this same PDF', type=['json'])
    if other and st.button('Compare extractions'):
        from local_pdf_extraction.comparison import compare
        candidate = directory/'comparison-input.json'
        candidate.write_bytes(other.getvalue())
        try:
            report = compare(directory/'assembled.json', candidate, directory/'comparison')
            st.json(report, expanded=False)
            st.download_button('Download comparison workbook', (directory/'comparison/comparison.xlsx').read_bytes(), 'comparison.xlsx')
        except Exception as exc:
            st.error(str(exc))


if __name__ == '__main__':
    main()
