#!/usr/bin/env python3
"""batch.py: map every policy PDF in one folder with agent mode.

The agent (Claude Code, Codex, Antigravity or any other coding agent) does the model work for each document
with pm.py. This script keeps the list of documents, gives each one its own folder under <FOLDER>/output/,
tells the agent which document and which command come next, and writes a summary when all are done.

Commands (FOLDER is the folder that holds the PDFs):
  start FOLDER                       find the PDFs, create FOLDER/output/ if missing, register new PDFs
  next FOLDER                        the document to work on now and its exact next command
  status FOLDER                      one line per document
  skip FOLDER --pdf NAME --reason …  leave a document out (for example: not a policy document, unreadable)
  unskip FOLDER --pdf NAME           put a skipped document back in the queue
  summary FOLDER                     write FOLDER/output/batch_summary.md

Only PDFs directly inside FOLDER are mapped (not sub-folders). Running `start` again picks up PDFs added
later. All progress lives on disk, so a new agent session continues with `next`.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pm  # noqa: E402
from pmlib import ledger as L  # noqa: E402
from pmlib.store import Work  # noqa: E402

SCRIPT = Path(__file__).resolve()
OUTPUT_NAME = 'output'
STATE_NAME = 'batch.json'
SUMMARY_NAME = 'batch_summary.md'


class BatchError(Exception):
    pass


def now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def slugify(stem):
    slug = re.sub(r'[^A-Za-z0-9]+', '_', stem).strip('_')
    return slug[:80] or 'document'


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix='.tmp-')
    with os.fdopen(fd, 'w', encoding='utf-8') as handle:
        json.dump(value, handle, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


# ------------------------------------------------------------------ folder layout
class Batch:
    def __init__(self, folder):
        self.folder = Path(folder).expanduser().resolve()
        if not self.folder.is_dir():
            raise BatchError(f'Folder not found: {self.folder}')
        self.output = self._output_dir()
        self.state_path = self.output / STATE_NAME

    def _output_dir(self):
        # Reuse an existing output folder whatever its capitalisation ("Output" on a case-sensitive disk).
        for child in self.folder.iterdir():
            if child.is_dir() and child.name.lower() == OUTPUT_NAME:
                return child
        return self.folder / OUTPUT_NAME

    def pdfs(self):
        return sorted((p for p in self.folder.iterdir()
                       if p.is_file() and p.suffix.lower() == '.pdf' and not p.name.startswith('.')),
                      key=lambda p: p.name.lower())

    def state(self):
        if not self.state_path.is_file():
            raise BatchError(f'No batch in {self.folder}. Start one with:\n  {cmd("start", self.folder)}')
        return json.loads(self.state_path.read_text(encoding='utf-8'))

    def save(self, state):
        state['updated_at'] = now()
        write_json(self.state_path, state)

    def doc_dir(self, entry):
        return self.output / entry['slug']

    def work(self, entry):
        return Work(self.doc_dir(entry) / 'work')

    def workbook(self, entry):
        return self.doc_dir(entry) / f"Policy_Mapping_{entry['slug']}.xlsx"

    def pdf(self, entry):
        return self.folder / entry['pdf']


def cmd(name, folder, extra=''):
    return f'{pm.PYTHON} "{SCRIPT}" {name} "{folder}"' + (f' {extra}' if extra else '')


def start(batch):
    if not batch.state_path.is_file() and not batch.pdfs():
        return None, []  # nothing to map: leave the folder untouched
    batch.output.mkdir(parents=True, exist_ok=True)
    if batch.state_path.is_file():
        state = batch.state()
    else:
        state = {'version': 1, 'folder': str(batch.folder), 'created_at': now(), 'documents': []}
    known = {d['pdf'] for d in state['documents']}
    slugs = {d['slug'] for d in state['documents']}
    added = []
    for path in batch.pdfs():
        if path.name in known:
            continue
        slug, n = slugify(path.stem), 2
        base = slug
        while slug.lower() in {s.lower() for s in slugs}:
            slug, n = f'{base}_{n}', n + 1
        slugs.add(slug)
        entry = {'pdf': path.name, 'slug': slug, 'sha256': sha256(path), 'added_at': now(),
                 'skipped': False, 'skip_reason': ''}
        state['documents'].append(entry)
        added.append(entry)
    batch.save(state)
    return state, added


def find(state, name):
    for entry in state['documents']:
        if name in (entry['pdf'], entry['slug']):
            return entry
    raise BatchError(f'No document named {name!r} in this batch. Names: '
                     + ', '.join(d['pdf'] for d in state['documents']))


def phase(batch, entry):
    """(phase, detail): skipped, missing, not started, a pm.py phase, or done."""
    if entry['skipped']:
        return 'skipped', entry['skip_reason']
    if batch.workbook(entry).is_file():
        return 'done', ''
    if not batch.pdf(entry).is_file():
        return 'missing', 'the PDF is no longer in the folder'
    work = batch.work(entry)
    if not work.exists():
        return 'not started', ''
    _, step, _ = pm.progress(work)
    return step, ''


def counts(batch, entry):
    work = batch.work(entry)
    if not work.exists():
        return None
    doc = work.doc() or {}
    cands = work.ledger()['candidates']
    final = [c for c in cands if c['status'] in L.FINAL]
    meta = doc.get('meta') or {}
    return {'pages': doc.get('page_count'), 'country': meta.get('country', ''),
            'title': meta.get('policy_document', ''),
            'actions': sum(c['type'] == 'action' for c in final),
            'targets': sum(c['type'] == 'target' for c in final),
            'excluded': sum(c['status'] in ('rejected', 'review_rejected', 'excluded_confirmed') for c in cands)}


def summary(batch):
    state = batch.state()
    lines = [f'# Agent mode batch: {batch.folder.name}', '',
             f'Folder: `{batch.folder}`  ', f'Written: {now()}  ', f'Rules: {pm.VERSION}', '',
             '| # | PDF | Status | Country | Title | Pages | Actions | Targets | Excluded | Workbook |',
             '|---|---|---|---|---|---|---|---|---|---|']
    for i, entry in enumerate(state['documents'], 1):
        step, detail = phase(batch, entry)
        c = counts(batch, entry) or {}
        book = batch.workbook(entry)
        link = f'[{book.name}]({book.relative_to(batch.output).as_posix()})' if book.is_file() else ''
        status = step + (f': {detail}' if detail else '')
        cells = [str(i), entry['pdf'], status, c.get('country', ''), c.get('title', ''), c.get('pages', ''),
                 c.get('actions', ''), c.get('targets', ''), c.get('excluded', ''), link]
        lines.append('| ' + ' | '.join(str(x).replace('|', '/') for x in cells) + ' |')
    done = sum(phase(batch, d)[0] == 'done' for d in state['documents'])
    lines += ['', f'{done} of {len(state["documents"])} documents mapped. Each document folder also holds a '
              '`_review.xlsx` workbook with every candidate, decision and reason.']
    path = batch.output / SUMMARY_NAME
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return path


def next_step(batch):
    """Text telling the agent what to do now."""
    state = batch.state()
    docs = state['documents']
    phases = [(entry, *phase(batch, entry)) for entry in docs]
    todo = [(e, s) for e, s, _ in phases if s not in ('done', 'skipped', 'missing')]
    if not todo:
        path = summary(batch)
        done = sum(s == 'done' for _, s, _ in phases)
        return (f'BATCH COMPLETE: {done} of {len(docs)} documents mapped. Summary: {path}\n'
                'Tell the person in one or two lines: documents mapped, skipped or missing, and anything to check.')
    entry, step = todo[0]
    position = docs.index(entry) + 1
    work = batch.work(entry)
    pdf = batch.pdf(entry)
    head = (f'DOCUMENT {position} of {len(docs)}: {entry["pdf"]} ({len(todo)} still to map)\n'
            f'Document folder: {batch.doc_dir(entry)}\n'
            'Keep your JSON answer files (batch, decisions, reviews…) in that folder.\n')
    if step == 'not started':
        if sha256(pdf) != entry['sha256']:
            head += 'note: the PDF changed since it was registered; mapping the current file.\n'
        return head + f'\nNEXT (init): {pm.PYTHON} "{pm.SCRIPT}" init "{pdf}" --work "{work.root}"'
    lines, step, nxt = pm.progress(work)
    if step == 'build':
        nxt = f'{pm.PYTHON} "{pm.SCRIPT}" build --out "{batch.workbook(entry)}" --work "{work.root}"'
        tail = f'\nAfter the build, run:\n  {cmd("next", batch.folder)}'
    else:
        tail = ''
    return head + '\n' + '\n'.join(lines) + f'\n\nNEXT ({step}): {nxt}' + tail


# ------------------------------------------------------------------ commands
def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='command', required=True)
    for name in ('start', 'next', 'status', 'summary'):
        sub.add_parser(name).add_argument('folder')
    sp = sub.add_parser('skip'); sp.add_argument('folder'); sp.add_argument('--pdf', required=True)
    sp.add_argument('--reason', required=True)
    sp = sub.add_parser('unskip'); sp.add_argument('folder'); sp.add_argument('--pdf', required=True)
    args = p.parse_args(argv)
    try:
        return run(args)
    except BatchError as exc:
        print('ERROR: ' + str(exc))
        return 2
    except L.InputError as exc:
        print('ERROR: ' + str(exc))
        return 2


def run(args):
    batch = Batch(args.folder)
    c = args.command
    if c == 'start':
        existed = batch.output.is_dir()
        state, added = start(batch)
        if not state or not state['documents']:
            print(f'No PDF files found directly inside {batch.folder}. Nothing to map.')
            return 1
        print(f"Output folder: {batch.output}" + ('' if existed else ' (created)'))
        print(f"{len(state['documents'])} PDF(s) in the batch; {len(added)} newly registered"
              + (': ' + ', '.join(e['pdf'] for e in added) if added else '') + '.')
        print('\n' + next_step(batch))
    elif c == 'next':
        print(next_step(batch))
    elif c == 'status':
        state = batch.state()
        print(f'Batch: {batch.folder} -> {batch.output}\n{pm.VERSION}')
        for i, entry in enumerate(state['documents'], 1):
            step, detail = phase(batch, entry)
            print(f"{i:>3}. {entry['pdf']}: {step}" + (f' ({detail})' if detail else ''))
        print(f'\nNEXT: {cmd("next", batch.folder)}')
    elif c == 'summary':
        print(f'Summary written to {summary(batch)}')
    elif c in ('skip', 'unskip'):
        state = batch.state()
        entry = find(state, args.pdf)
        entry['skipped'] = c == 'skip'
        entry['skip_reason'] = args.reason.strip() if c == 'skip' else ''
        if c == 'skip' and not entry['skip_reason']:
            raise BatchError('Give a reason for skipping the document.')
        batch.save(state)
        print(f"{entry['pdf']} {'skipped' if c == 'skip' else 'back in the queue'}.")
        print(f'NEXT: {cmd("next", batch.folder)}')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except BrokenPipeError:
        sys.exit(0)
