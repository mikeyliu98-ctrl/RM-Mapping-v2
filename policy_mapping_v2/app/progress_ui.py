"""All-stage overview and bounded page tiles, with documents kept separate."""
from html import escape
from pathlib import Path

import streamlit as st

from policy_mapping_v2.workflow.stage_progress import page_snapshot
from policy_mapping_v2.workflow.storage import read_json, saved_path


def color(status):
    if status in {'complete', 'completed', 'completed_with_warnings'}:
        return '#bbf7d0'
    if status in {'running', 'starting', 'queued_for_retry'}:
        return '#fef08a'
    if status == 'partial':
        return '#fed7aa'
    if status in {'failed', 'interrupted', 'blocked'}:
        return '#fecaca'
    return '#e2e8f0'


def stage_display_status(stage_id, status, documents):
    """Completion colour measures finished work; quality diagnostics stay intact."""
    docs=list(documents)
    total=sum(doc.get('total',0) for doc in docs)
    done=sum(doc.get('complete',0) for doc in docs)
    failed=sum(doc.get('failed',0) for doc in docs)
    if stage_id=='pdf' and status=='partial' and total>0 and done==total and failed==0:
        return 'completed_with_warnings'
    return status


def _documents(run):
    documents = run.get('documents', [])
    documents = list(documents.values()) if isinstance(documents, dict) else documents
    return [{**doc, 'source_id': doc.get('source_id') or f'D{index:03d}'}
            for index, doc in enumerate(documents, 1)]


def progress_filters(directory, run, stages):
    directory = Path(directory)
    labels = {stage['id']: stage['label'] for stage in stages}
    choice = st.selectbox('Page progress', ['automatic', *labels],
        format_func=lambda identity: 'Follow current stage' if identity == 'automatic' else labels[identity],
        key=f'policy_page_progress_stage_{directory.name}')
    documents = _documents(run)
    selected = None
    if len(documents) > 3:
        names = {doc['source_id']: doc['filename'] for doc in documents}
        selected = st.multiselect('Documents shown in page progress', list(names), default=list(names)[:3],
            format_func=names.__getitem__, key=f'policy_page_progress_docs_{directory.name}')
    return choice, selected


def render_progress(directory, run, stages, *, filters=None):
    directory = Path(directory)
    states = run.get('stages', {})
    states = {row['id']:row for row in states} if isinstance(states, list) else states
    index_path = saved_path(directory/'progress/index.json')
    index = read_json(index_path) if index_path.is_file() else {'stages': {}}
    tiles = []
    for stage in stages:
        state = states.get(stage['id'], {})
        status = state if isinstance(state, str) else state.get('status', 'pending')
        docs = list(index['stages'].get(stage['id'], {}).get('documents', {}).values())
        done = sum(doc['complete'] for doc in docs)
        total = sum(doc['total'] for doc in docs)
        display = stage_display_status(stage['id'],status,docs)
        label = display.replace('_', ' ')
        if display == 'partial' and stage['id'] == 'closure':
            label = 'closure unproven'
        if total:
            detail = f'{done}/{total} pages'
            if display == 'completed_with_warnings':
                detail += ' · warnings retained'
            elif display in {'partial', 'failed', 'interrupted', 'blocked'}:
                detail += f' · {label}'
        else:
            detail = label
        reason = state.get('last_error') if isinstance(state, dict) else None
        tooltip = escape(reason or label, quote=True)
        text = escape(stage['label'])
        tiles.append(f'<span title="{tooltip}" style="display:inline-block;vertical-align:top;background:{color(display)};color:#0f172a;padding:9px;margin:4px;border-radius:6px;max-width:260px">{text}<br><small>{escape(detail)}</small></span>')
    st.markdown(''.join(tiles), unsafe_allow_html=True)
    st.caption('Yellow · Processing | Green · Completed, including warnings | Amber · Partial | Red · Failed, interrupted or blocked | Gray · Waiting')
    options = [stage['id'] for stage in stages]
    active = [identity for identity in options if isinstance(states.get(identity), dict)
        and states[identity].get('status') == 'running']
    choice, chosen = filters if filters is not None else progress_filters(directory, run, stages)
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
    if attempts and selected == 'pdf' and saved_path(Path(attempts[-1]['directory'])/'artifacts/progress.json').is_file():
        return selected
    if attempts and selected == 'evidence' and not (directory/'progress/evidence').exists() and saved_path(
            Path(attempts[-1]['directory'])/'artifacts/visual-progress.json').is_file():
        return selected
    by_id = {doc['source_id']: doc for doc in _documents(run)}
    for identity in by_id if chosen is None else (identity for identity in chosen if identity in by_id):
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
