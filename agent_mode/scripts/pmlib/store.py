"""Work-folder layout and atomic JSON storage."""
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

DOMAINS = ('Livestock', 'Fisheries and Aquaculture', 'Crops', 'Enabling Healthy Diets for All',
           'Forests and Wetlands', 'Soil and Water', 'Food Loss and Waste', 'Clean Energy',
           'Inclusive Policies', 'Data')
INSTRUMENTS = ('Vision', 'Regulation', 'Public investment', 'Subsidy', 'Tax incentive', 'Credit or finance',
               'Insurance', 'Capacity building', 'Research and development', 'Data system',
               'Institutional coordination', 'Awareness campaign')
TARGET_CONTEXTS = ('Absolute decrease target value', 'Absolute increase target value',
                   'Absolute decrease from the baseline', 'Absolute increase from the baseline',
                   'Relative decrease from the baseline', 'Relative increase from the baseline')
ALIGNMENTS = ('High', 'Medium', 'Low')
STATUS_NOTICES = {
    'proposal': 'Proposal only. Adoption or commencement is unverified.',
    'approved': 'Approved measure. Implementation is planned or pending.',
    'unverified': 'Implementation status unverified.',
    'implemented': '',
}
ACTION_REJECTION_CODES = ('NOT_POLICY_ACTION', 'WRONG_OBJECT', 'WRONG_OUTCOME', 'WRONG_SCALE', 'MISSING_QUALIFIER',
                          'BETTER_ACTION_EXISTS', 'COMPOSITE_ACTION', 'INCOMPLETE_EVIDENCE', 'LOCATOR_MISMATCH',
                          'NON_VERBATIM_QUOTE', 'SUPERSEDED_TEXT', 'WRONG_INSTRUMENT', 'WRONG_MECHANISM',
                          'TERMINOLOGY_MISMATCH', 'TERMINOLOGY_UNRESOLVED')
TARGET_REJECTION_CODES = ('NOT_POLICY_TARGET', 'BACKGROUND_ONLY', 'PROJECTION_NOT_TARGET', 'WRONG_OBJECT',
                          'WRONG_OUTCOME', 'WRONG_SCALE', 'MISSING_QUALIFIER', 'BETTER_ACTION_EXISTS',
                          'COMPOSITE_TARGET', 'INCOMPLETE_EVIDENCE', 'LOCATOR_MISMATCH', 'NON_VERBATIM_QUOTE',
                          'SUPERSEDED_TEXT', 'WRONG_MECHANISM', 'TERMINOLOGY_MISMATCH', 'TERMINOLOGY_UNRESOLVED')
ALL_ERROR_CODES = tuple(dict.fromkeys(ACTION_REJECTION_CODES + TARGET_REJECTION_CODES + (
    'DOCUMENT_REVIEW_INCOMPLETE',)))
TESTS = ('intervention', 'object', 'outcome', 'actor', 'scale', 'mechanism', 'qualifier', 'disqualifier',
         'better_action')
GATES = tuple(f'G{i}' for i in range(1, 21))


def now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


class Work:
    def __init__(self, path):
        self.root = Path(path)

    # paths
    @property
    def doc_path(self):
        return self.root / 'doc.json'

    @property
    def pages_path(self):
        return self.root / 'pages.json'

    @property
    def ledger_path(self):
        return self.root / 'ledger.json'

    @property
    def cues_path(self):
        return self.root / 'cues.json'

    def page_file(self, n):
        return self.root / 'pages' / f'{n:04d}.txt'

    # io
    def exists(self):
        return self.doc_path.is_file()

    def read(self, path, default=None):
        path = Path(path)
        if not path.is_file():
            return default
        return json.loads(path.read_text(encoding='utf-8'))

    def write(self, path, value):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix='.tmp-')
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            json.dump(value, handle, ensure_ascii=False, indent=1)
        os.replace(tmp, path)

    def doc(self):
        return self.read(self.doc_path)

    def pages(self):
        return self.read(self.pages_path, [])

    def page_text(self, n):
        path = self.page_file(n)
        return path.read_text(encoding='utf-8') if path.is_file() else ''

    def ledger(self):
        return self.read(self.ledger_path) or {
            'candidates': [], 'batches_done': [], 'audited_pages': {}, 'dupes_reviewed': False,
            'zero_row_note': None, 'log': []}

    def save_ledger(self, ledger):
        self.write(self.ledger_path, ledger)

    def log(self, ledger, event, **details):
        ledger['log'].append({'at': now(), 'event': event, **details})


def parse_pages(spec):
    """'3', '3-5', '3,7,9-11' -> sorted list of ints."""
    out = set()
    for part in str(spec).replace(' ', '').split(','):
        if not part:
            continue
        if '-' in part:
            a, b = part.split('-', 1)
            out.update(range(int(a), int(b) + 1))
        else:
            out.add(int(part))
    return sorted(out)
