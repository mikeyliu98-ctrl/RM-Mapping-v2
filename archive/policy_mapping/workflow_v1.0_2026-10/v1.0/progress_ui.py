"""All-stage overview and bounded page tiles, with documents kept separate."""
from html import escape
from pathlib import Path

import streamlit as st

from .stage_progress import page_snapshot
from .storage import read_json


def color(status):
    if status in {'complete', 'completed', 'completed_with_warnings'}:
        return '#bbf7d0'
    if status in {'running', 'starting', 'queued_for_retry'}:
        return '#fef08a'
    if status in {'failed', 'interrupted', 'partial', 'blocked'}:
        return '#fecaca'
    return '#e2e8f0'


def render_progress(directory, run, stages):
    directory = Path(directory)
    states = run.get('stages', {})
    states = {row['id']:row for row in states} if isinstance(states, list) else states
    index_path = directory/'progress/index.json'
    index = read_json(index_path) if index_path.is_file() else {'stages': {}}
    tiles = []
    for stage in stages:
        state = states.get(stage['id'], {})
        status = state if isinstance(state, str) else state.get('status', 'pending')
        docs = index['stages'].get(stage['id'], {}).get('documents', {}).values()
        done = sum(doc['complete'] for doc in docs)
        total = sum(doc['total'] for doc in docs)
        detail = f'{done}/{total} pages' if total else status
        text = escape(stage['label'])
        tiles.append(f'<span title="{escape(status, quote=True)}" style="display:inline-block;vertical-align:top;background:{color(status)};color:#0f172a;padding:9px;margin:4px;border-radius:6px;max-width:260px">{text}<br><small>{escape(detail)}</small></span>')
    st.markdown(''.join(tiles), unsafe_allow_html=True)
    st.caption('Yellow: processing · Green: stage work saved · Red: failed, stopped or partial · Gray: waiting. Progress is not a certificate of text accuracy.')
    options = [stage['id'] for stage in stages]
    labels = {stage['id']: stage['label'] for stage in stages}
    active = [identity for identity in options if isinstance(states.get(identity), dict)
        and states[identity].get('status') == 'running']
    choice = st.selectbox('Page progress', ['automatic', *options],
        format_func=lambda identity: 'Follow current stage' if identity == 'automatic' else labels[identity],
        key=f'policy_page_progress_stage_{directory.name}')
    if choice == 'automatic':
        finished = [identity for identity in options if isinstance(states.get(identity), dict)
                    and states[identity].get('status') in {'completed', 'completed_with_warnings', 'partial'}]
        selected = active[0] if active else finished[-1] if finished else options[0]
    else:
        selected = choice
    selected_state = states.get(selected, {})
    if isinstance(selected_state, str):
        selected_state = {'status': selected_state}
    attempts = selected_state.get('attempts', [])
    # Existing PDF/evidence progress already records more detailed substeps.
    if attempts and selected == 'pdf' and (Path(attempts[-1]['directory'])/'artifacts/progress.json').is_file():
        return selected
    if attempts and selected == 'evidence' and not (directory/'progress/evidence').exists() and (
            Path(attempts[-1]['directory'])/'artifacts/visual-progress.json').is_file():
        return selected
    documents = run.get('documents', [])
    documents = list(documents.values()) if isinstance(documents, dict) else documents
    documents = [{**doc, 'source_id': doc.get('source_id') or f'D{index:03d}'}
        for index, doc in enumerate(documents, 1)]
    if not documents:
        return selected
    by_id = {doc['source_id']:doc for doc in documents}
    chosen = list(by_id)
    if len(chosen) > 3:
        chosen = st.multiselect('Documents shown in page progress', list(by_id), default=list(by_id)[:3],
            format_func=lambda identity: by_id[identity]['filename'], key=f'policy_page_progress_docs_{directory.name}')
    for identity in chosen:
        doc = by_id[identity]
        data = page_snapshot(directory, selected, doc, selected_state)
        pages = list(data['pages'].values())
        done = sum(page['status'] == 'complete' for page in pages)
        st.caption(f"{identity} · {doc['filename']}")
        st.progress(done/max(1,len(pages)), text=f"{done}/{len(pages)} pages · {data.get('completed_requests', 0)} model requests finished")
        blocks = []
        for page in sorted(pages, key=lambda value: value['pdf_page_number']):
            message = escape(f"PDF p. {page['pdf_page_number']} · {page['status']} · {page.get('message', '')}", quote=True)
            blocks.append(f'<span title="{message}" style="display:inline-block;background:{color(page["status"])};color:#0f172a;padding:5px 8px;margin:3px;border-radius:4px">{page["pdf_page_number"]}</span>')
        st.markdown(''.join(blocks), unsafe_allow_html=True)
    return selected
