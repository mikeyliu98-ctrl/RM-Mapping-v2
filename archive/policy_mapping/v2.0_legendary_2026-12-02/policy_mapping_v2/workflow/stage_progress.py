"""Small per-document progress files for every stage, independent of raw receipts."""
from copy import deepcopy
from pathlib import Path
import threading

from policy_mapping_v2.workflow.storage import saved_path, atomic_record, digest, read_json, utc_now

COMPLETE = {'complete', 'completed', 'completed_with_warnings'}


class StageProgress:
    def __init__(self, directory, documents, stages):
        self.root = Path(directory)/'progress'
        self.documents = {doc['source_id']: doc for doc in documents}
        self.stages = {stage['id'] for stage in stages}
        self.lock = threading.RLock()
        self.cache = {}
        self.index_path = self.root / 'index.md'
        previous = saved_path(self.root / 'index.json')
        self.index = read_json(previous) if previous.is_file() else {'version': 'workflow-progress-v1', 'stages': {}}

    def path(self, stage, source):
        return self.root/stage/(digest(source)[:16]+'.md')

    def document(self, stage, source):
        if stage not in self.stages or source not in self.documents:
            return None
        key = stage, source
        if key not in self.cache:
            path = saved_path(self.path(stage, source).with_suffix('.json'))
            doc = self.documents[source]
            self.cache[key] = read_json(path) if path.exists() else {'source_id': source,
                'filename': doc['filename'], 'status': 'pending', 'completed_requests': 0,
                'pages': {str(number): {'pdf_page_number': number, 'status': 'queued', 'active_requests': [],
                    'message': 'Waiting for this stage'} for number in range(1, doc['total_pdf_pages']+1)}}
        return self.cache[key]

    def save(self, stage, source):
        value = self.document(stage, source)
        if value is None:
            return
        value['updated_at'] = utc_now()
        atomic_record(self.path(stage, source), value)
        pages = list(value['pages'].values())
        summary = self.index['stages'].setdefault(stage, {'documents': {}})
        summary['documents'][source] = {'filename': value['filename'], 'status': value['status'],
            'total': len(pages), 'complete': sum(page['status'] == 'complete' for page in pages),
            'failed': sum(page['status'] in {'failed', 'interrupted'} for page in pages),
            'active_requests': len({identity for page in pages for identity in page['active_requests']}),
            'completed_requests': value['completed_requests']}
        self.index['updated_at'] = utc_now()
        atomic_record(self.index_path, self.index)

    def numbers(self, source, ids):
        known = {unit['unit_id']: unit['page_number'] for unit in self.documents[source].get('units', [])}
        result = set()
        for identity in ids:
            if identity in known:
                result.add(known[identity])
            elif isinstance(identity, int):
                result.add(identity)
        return result

    def begin(self, stage, previous=None):
        with self.lock:
            prior = {row['source_id']: row for row in (previous or {}).get('documents', [])}
            for source in self.documents:
                value = self.document(stage, source)
                value.update(status='running', completed_requests=0)
                done = self.numbers(source, prior.get(source, {}).get('processed_page_ids', []))
                for number, page in value['pages'].items():
                    page.update(status='complete' if int(number) in done else 'queued', active_requests=[],
                        message='Reused confirmed page screening' if int(number) in done else 'Waiting for work in this stage')
                self.save(stage, source)

    def request_started(self, stage, source, ids, identity):
        with self.lock:
            value = self.document(stage, source)
            if value is None:
                return
            for number in self.numbers(source, ids):
                page = value['pages'].get(str(number))
                if page:
                    page['active_requests'] = list(set(page['active_requests']) | {identity})
                    page.update(status='running', message='Model request in progress')
            self.save(stage, source)

    def request_finished(self, stage, source, ids, identity, error=''):
        with self.lock:
            value = self.document(stage, source)
            if value is None:
                return
            value['completed_requests'] += 1
            for number in self.numbers(source, ids):
                page = value['pages'].get(str(number))
                if page:
                    page['active_requests'] = [item for item in page['active_requests'] if item != identity]
                    page.update(message='Request finished; remaining stage gates pending' if not error else 'Request failed; retry or stage outcome pending')
            self.save(stage, source)

    def pages_saved(self, stage, source, complete, failed=()):
        with self.lock:
            value = self.document(stage, source)
            if value is None:
                return
            for ids, status, message in ((complete, 'complete', 'Confirmed page screening saved'),
                    (failed, 'failed', 'Page remains unresolved after focused retries')):
                for number in self.numbers(source, ids):
                    if str(number) in value['pages']:
                        value['pages'][str(number)].update(status=status, active_requests=[], message=message)
            self.save(stage, source)

    def document_finished(self, stage, row):
        source = row['source_id']
        with self.lock:
            value = self.document(stage, source)
            if value is None:
                return
            status = row.get('status', 'failed')
            value['status'] = status
            if stage in {'actions', 'targets'}:
                done = self.numbers(source, row.get('processed_page_ids', []))
                for number, page in value['pages'].items():
                    page.update(status='complete' if int(number) in done else 'failed', active_requests=[],
                        message='Confirmed page screening saved' if int(number) in done else row.get('error', 'Unresolved page screening'))
            elif stage == 'closure' and row.get('closure_transport_failure'):
                failed = set(row.get('failed_pages', []))
                for number, page in value['pages'].items():
                    broken = int(number) in failed
                    page.update(status='failed' if broken else 'queued', active_requests=[],
                        message=row['error'] if broken else 'Document closure pending; saved results retained')
            else:
                failed = set(row.get('failed_pages', []))
                failed.update(int(number) for number,item in row.get('pages', {}).items()
                    if item.get('final') in {'failed','unreadable'})
                for number, page in value['pages'].items():
                    page.update(status='complete' if status in COMPLETE | {'partial'} and int(number) not in failed else 'failed',
                        active_requests=[], message='Stage work saved'+(' with diagnostics' if status == 'partial' else '')
                            if status in COMPLETE | {'partial'} else row.get('error', 'Stage did not finish'))
            self.save(stage, source)

    def finish(self, stage, output=None, *, interrupted=False):
        rows = {row['source_id']: row for row in (output or {}).get('documents', [])}
        with self.lock:
            for source in self.documents:
                value = self.document(stage, source)
                if interrupted:
                    value['status'] = 'interrupted'
                    for page in value['pages'].values():
                        if page['status'] != 'complete':
                            page.update(status='interrupted', active_requests=[], message='Stopped before this stage completed')
                    self.save(stage, source)
                elif source in rows:
                    self.document_finished(stage, rows[source])
                else:
                    self.document_finished(stage, {'source_id': source, 'status': 'complete'})


def page_snapshot(directory, stage, document, stage_state):
    """A saved-run fallback uses checkpoints, never large API/image receipts."""
    path = saved_path(Path(directory)/'progress'/stage/(digest(document['source_id'])[:16]+'.json'))
    if path.is_file():
        return read_json(path)
    status = stage_state.get('status', 'pending')
    done = set()
    if stage in {'actions', 'targets'} and stage_state.get('output_path'):
        output = Path(stage_state['output_path']).resolve()
        if Path(directory).resolve() in output.parents and output.is_file():
            row = next((row for row in read_json(output).get('documents', [])
                if row['source_id'] == document['source_id']), {})
            ids = set(row.get('processed_page_ids', []))
            done = {unit['page_number'] for unit in document.get('units', []) if unit['unit_id'] in ids}
    return {'source_id': document['source_id'], 'filename': document['filename'], 'status': status,
        'completed_requests': 0, 'pages': {str(number): {'pdf_page_number': number,
            'status': 'complete' if status in COMPLETE or number in done else 'running' if status == 'running'
                else 'failed' if status in {'failed', 'interrupted'} else 'queued',
            'message': 'Saved stage checkpoint' if status in COMPLETE or number in done else 'Page progress unavailable in this older run',
            'active_requests': []} for number in range(1, document.get('total_pdf_pages', document.get('pages', 0))+1)}}
