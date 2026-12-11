"""Small page-level evidence progress, independent of large model receipts."""
from pathlib import Path
import threading

from policy_mapping_v2.workflow.storage import atomic_record, read_json, saved_path, utc_now


class VisualProgress:
    def __init__(self, context, source_id, filename, units):
        self.path = saved_path(Path(context['stage_dir']) / 'visual-progress.json') if context.get('stage_dir') else None
        self.lock = threading.RLock()
        self.source_id = source_id
        self.data = read_json(self.path) if self.path and self.path.exists() else {'documents': {}}
        self.data['documents'][source_id] = {'filename': filename, 'pages': {
            unit.unit_id: {'pdf_page_number': unit.page_number, 'status': 'queued'} for unit in units}}
        self.save()

    def save(self):
        self.data['updated_at'] = utc_now()
        if self.path:
            atomic_record(self.path, self.data)

    def update(self, page_id, status, error=''):
        with self.lock:
            self.data['documents'][self.source_id]['pages'][page_id].update(
                status=status, error=error, updated_at=utc_now())
            self.save()
