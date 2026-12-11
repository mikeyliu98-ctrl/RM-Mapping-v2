#!/usr/bin/env python3
"""pm.py: the policy-mapping skill's tool. Run `pm.py status --work DIR` at any time to see the next step.

Commands (all take --work DIR):
  init PDF                         read the PDF into per-page text
  meta --country --title --year --publisher --kind --status
  status                           progress and the exact next command
  show [--batch N | --pages 3-5]   print pages to read
  image --page N                   render a page image (for pages with little or no text)
  set-text --page N --file F       replace a page's text with your transcription
  add --file F [--omission]        add screened candidates (quotes are checked against the page)
  options [--next K | --ids ..]    candidates waiting for Roadmap matching, with the criteria to apply
  roadmap [--index | --domain D | --show CODE ...]
  decide --file F [--second-look]  record matching decisions
  review [--next K]                matched rows waiting for validation
  verdict --file F                 record validation verdicts
  second-look [--next K]           excluded candidates that get one independent second look
  coverage [--pages a-b]           omission audit: pages with uncovered list items and commitments
  audited --pages a-b --note "…"   mark pages as audited
  dupes [--done]                   likely duplicates (then merge, or --done)
  merge --keep ID --drop ID --reason "…"
  zero-row --note "…"              record the zero-row challenge
  build --out FILE.xlsx [--one-row-lists] [--partial]
  compare A.xlsx B.xlsx [--out report.md]
  pack --out FILE.zip              save the work folder so a new chat can continue
"""
import argparse
import json
import shutil
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from pmlib import VERSION, export, ledger as L, pdfpages, roadmap  # noqa: E402
from pmlib.store import Work, parse_pages  # noqa: E402

SCRIPT = Path(__file__).resolve()
# agent mode: NEXT lines repeat the interpreter in use (for example the workflow's .venv), not a bare python3
PYTHON = f'"{sys.executable}"' if sys.executable else 'python3'


def cmd(work, text):
    return f'{PYTHON} "{SCRIPT}" {text} --work "{work.root}"'


def load_json(path):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except json.JSONDecodeError as exc:
        raise L.InputError(f'{path} is not valid JSON: {exc}. Fix the file (check quotes and commas) and rerun.')


# ------------------------------------------------------------------ status engine
def progress(work):
    doc = work.doc()
    if not doc:
        return [], 'init', None
    led = work.ledger()
    cands = led['candidates']
    pages = work.pages()
    meta = doc.get('meta')
    by = lambda *s: [c for c in cands if c['status'] in s]  # noqa: E731
    lines = [f"Document: {doc['pdf_name']} ({doc['page_count']} pages, text via {doc['text_tool']})"]
    if meta:
        lines.append(f"  {meta['policy_document']} | {meta['country']} | year {meta['year'] or 'not established'} | "
                     f"{meta['kind']} | notice: {meta['status_notice'] or '(none: implemented)'}")
    need_image = [p['page'] for p in pages if p['needs_image']]
    batches = doc.get('batches') or []
    done = led['batches_done']
    eligible = [c for c in cands if L.second_look_eligible(c)]
    audited = len(led['audited_pages'])
    final = by(*L.FINAL)
    steps = [
        ('Document details set', bool(meta), ''),
        ('Screening (Agents 1-2)', meta and len(done) == len(batches),
         f"{len(done)}/{len(batches)} batches; {sum(c['type'] == 'action' for c in cands)} action and "
         f"{sum(c['type'] == 'target' for c in cands)} target candidates"
         + (f'; pages needing transcription: {need_image}' if need_image else '')),
        ('Roadmap matching (Agents 3-4)', meta and not by('pending') and bool(done),
         f"{len(by('pending'))} waiting"),
        ('Validation (Agent 5)', meta and not by('pending', 'matched') and bool(done),
         f"{len(by('matched'))} waiting"),
        ('Second look at exclusions', meta and not by('pending', 'matched') and not eligible and bool(done),
         f'{len(eligible)} eligible'),
        ('Omission audit (Agent 5)', meta and audited >= doc['page_count'], f"{audited}/{doc['page_count']} pages"),
        ('Duplicate review', bool(led['dupes_reviewed']), ''),
        ('Zero-row challenge', bool(final) or bool(led.get('zero_row_note')), 'only if nothing is included'),
    ]
    for name, ok, detail in steps:
        lines.append(f"[{'x' if ok else ' '}] {name}" + (f': {detail}' if detail else ''))
    lines.append(f"Included so far: {sum(c['type'] == 'action' for c in final)} actions, "
                 f"{sum(c['type'] == 'target' for c in final)} targets; excluded "
                 f"{len(by('rejected', 'review_rejected', 'excluded_confirmed'))}; duplicates {len(by('duplicate'))}")
    # next step
    if not meta:
        nxt = ('meta', cmd(work, 'meta --country "…" --title "…" --year YYYY --publisher "…" '
                                 '--kind legislation|plan --status proposal|approved|unverified|implemented'))
    elif len(done) < len(batches):
        number, bpages = L.next_batch(work)
        blocked = [n for n in bpages if n in need_image]
        if blocked:
            nxt = ('image', cmd(work, f'image --page {blocked[0]}') + '   (then set-text for that page)')
        else:
            nxt = ('screen', cmd(work, f'show --batch {number}'))
    elif by('pending'):
        nxt = ('match', cmd(work, 'options --next 8'))
    elif by('matched'):
        nxt = ('review', cmd(work, 'review --next 10'))
    elif eligible:
        nxt = ('second-look', cmd(work, 'second-look --next 8'))
    elif audited < doc['page_count']:
        todo = [p['page'] for p in pages if str(p['page']) not in led['audited_pages']]
        nxt = ('omission', cmd(work, f'coverage --pages {todo[0]}-{todo[min(len(todo), 6) - 1]}'))
    elif not led['dupes_reviewed']:
        nxt = ('dupes', cmd(work, 'dupes'))
    elif not final and not led.get('zero_row_note'):
        nxt = ('zero-row', 'Do the zero-row challenge (rules_omission.md section 7), then '
               + cmd(work, 'zero-row --note "…"'))
    else:
        nxt = ('build', cmd(work, 'build --out "OUTPUT.xlsx"'))
    return lines, nxt[0], nxt[1]


def print_next(work):
    _, phase, nxt = progress(work)
    if nxt:
        print(f'\nNEXT ({phase}): {nxt}')


# ------------------------------------------------------------------ commands
def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='command', required=True)

    def add(name, **kw):
        sp = sub.add_parser(name, **kw)
        sp.add_argument('--work', required=name not in ('compare', 'roadmap'), help='work folder for this document')
        return sp

    sp = add('init'); sp.add_argument('pdf')
    sp = add('meta')
    for a in ('country', 'title', 'kind', 'status'):
        sp.add_argument(f'--{a}', required=True)
    sp.add_argument('--year', default=''); sp.add_argument('--publisher', default='')
    add('status')
    sp = add('show'); sp.add_argument('--batch', type=int); sp.add_argument('--pages')
    sp = add('image'); sp.add_argument('--page', type=int, required=True)
    sp = add('set-text'); sp.add_argument('--page', type=int, required=True); sp.add_argument('--file', required=True)
    sp = add('add'); sp.add_argument('--file', required=True); sp.add_argument('--omission', action='store_true')
    sp.add_argument('--drop-invalid', action='store_true')
    sp = add('options'); sp.add_argument('--next', type=int, default=8); sp.add_argument('--ids')
    sp.add_argument('--full', action='store_true', help='print full criteria even if shown recently')
    sp = add('roadmap'); sp.add_argument('--index', action='store_true'); sp.add_argument('--domain')
    sp.add_argument('--show', nargs='*')
    sp = add('decide'); sp.add_argument('--file', required=True); sp.add_argument('--second-look', action='store_true')
    sp = add('review'); sp.add_argument('--next', type=int, default=10); sp.add_argument('--ids')
    sp.add_argument('--full', action='store_true')
    sp = add('verdict'); sp.add_argument('--file', required=True)
    sp = add('second-look'); sp.add_argument('--next', type=int, default=8)
    sp = add('coverage'); sp.add_argument('--pages')
    sp = add('audited'); sp.add_argument('--pages', required=True); sp.add_argument('--note', required=True)
    sp = add('dupes'); sp.add_argument('--done', action='store_true')
    sp = add('merge'); sp.add_argument('--keep', required=True); sp.add_argument('--drop', required=True)
    sp.add_argument('--reason', required=True)
    sp = add('zero-row'); sp.add_argument('--note', required=True)
    sp = add('build'); sp.add_argument('--out', required=True); sp.add_argument('--one-row-lists', action='store_true')
    sp.add_argument('--partial', action='store_true')
    sp = add('compare'); sp.add_argument('a'); sp.add_argument('b'); sp.add_argument('--out')
    sp = add('pack'); sp.add_argument('--out', required=True)
    args = p.parse_args(argv)
    work = Work(args.work) if getattr(args, 'work', None) else None

    try:
        return run(args, work)
    except L.InputError as exc:
        print('ERROR: ' + str(exc))
        return 2
    except export.ExportError as exc:
        print('EXPORT CHECK FAILED: ' + str(exc))
        return 3


def require(work):
    if not work.exists():
        raise L.InputError(f'No work folder at {work.root}. Start with: pm.py init PDF --work {work.root}')


def run(args, work):
    c = args.command
    if c == 'init':
        existed = work.exists()
        info = L.init(work, args.pdf)
        if existed:
            print(f'Existing work in {work.root} kept; PDF relinked to {args.pdf}.')
            print_next(work)
            return 0
        empty = [p['page'] for p in info if p['needs_image']]
        print(f"Read {len(info)} pages from {Path(args.pdf).name} into {work.root}.")
        labelled = sum(1 for p in info if p['printed'])
        print(f"Printed page numbers detected on {labelled} pages; tables found on "
              f"{sum(1 for p in info if p['tables'])} pages.")
        if empty:
            print(f'Pages with little or no text (scans; transcribe them when their batch comes): {empty}')
        print('\nFirst pages, to fill in the document details:\n')
        first = [p['page'] for p in info if not p['needs_image']][:2] or [1]
        print(L.show_pages(work, first)[:5000])
        print_next(work)
        return 0
    require(work) if c not in ('compare', 'roadmap') else None
    if c == 'meta':
        doc = L.set_meta(work, args.country, args.title, args.year, args.publisher, args.kind, args.status)
        print(f"Saved. {len(doc['batches'])} screening batches of up to "
              f"{4 if args.kind == 'legislation' else 3} pages.")
        print_next(work)
    elif c == 'status':
        lines, _, _ = progress(work)
        print(VERSION)
        print('\n'.join(lines))
        print_next(work)
    elif c == 'show':
        if args.batch:
            doc = work.doc()
            batches = doc.get('batches') or []
            if not 1 <= args.batch <= len(batches):
                raise L.InputError(f'Batch must be 1-{len(batches)}.')
            pages = batches[args.batch - 1]
            print(f"BATCH {args.batch} of {len(batches)}: PDF pages {pages[0]}-{pages[-1]}. Screen every page for "
                  "actions AND targets (rules_extraction.md), write them to a JSON file, then run:\n  "
                  + cmd(work, f'add --file batch{args.batch:03d}.json') + '\n')
        elif args.pages:
            pages = parse_pages(args.pages)
        else:
            raise L.InputError('Give --batch N or --pages a-b.')
        print(L.show_pages(work, pages))
    elif c == 'image':
        doc = work.doc()
        path = pdfpages.render_page(doc['pdf'], args.page, work.root / 'images')
        print(f'Page image: {path}\nView it, type out its full text into a .txt file (keep line breaks, numbering '
              f'and numbers exactly), then run:\n  ' + cmd(work, f'set-text --page {args.page} --file FILE.txt'))
    elif c == 'set-text':
        L.set_text(work, args.page, args.file)
        print(f'Page {args.page} text replaced with your transcription.')
        print_next(work)
    elif c == 'add':
        accepted, warnings, errors = L.add(work, load_json(args.file), omission=args.omission,
                                           drop_invalid=args.drop_invalid)
        ids = [x['id'] for x in accepted]
        print(f"Added {len(ids)} candidate(s)" + (f": {', '.join(ids)}" if ids else '') + '.')
        for w in warnings:
            print('  note: ' + w)
        for e in errors:
            print('  dropped: ' + e)
        print_next(work)
    elif c == 'options':
        res = L.options(work, args.next, args.ids.split(',') if args.ids else None, args.full)
        if not res:
            print('No candidates are waiting for matching.')
        else:
            print(f"MATCH these {len(res['ids'])} candidates (rules_matching.md). Write a JSON list of decisions "
                  f"and run:\n  " + cmd(work, 'decide --file decisions.json') + '\n')
            print(res['text'])
            return 0
        print_next(work)
    elif c == 'roadmap':
        if args.show:
            print(roadmap.general_rules_text())
            for code in args.show:
                print(roadmap.show(code))
        elif args.domain:
            print('\n'.join(roadmap.index_lines(args.domain)))
        else:
            print('\n'.join(roadmap.compact_index()))
    elif c == 'decide':
        ids, notes = L.decide(work, load_json(args.file), second_look=args.second_look)
        print(f"Saved {len(ids)} decision(s): {', '.join(ids)}")
        for n in notes:
            print('  ' + n)
        print_next(work)
    elif c == 'review':
        res = L.review_list(work, args.next, args.ids.split(',') if args.ids else None, args.full)
        if not res:
            print('No matched rows are waiting for validation.')
            print_next(work)
        else:
            print(f"VALIDATE these {len(res['ids'])} rows (rules_validation.md: try to disprove each one). Write a "
                  f"JSON list of verdicts and run:\n  " + cmd(work, 'verdict --file reviews.json') + '\n')
            print(res['text'])
    elif c == 'verdict':
        ids, notes = L.verdict(work, load_json(args.file))
        print(f"Saved {len(ids)} verdict(s): {', '.join(ids)}")
        for n in notes:
            print('  ' + n)
        print_next(work)
    elif c == 'second-look':
        res = L.second_look_list(work, args.next)
        if not res:
            print('No exclusions are eligible for a second look.')
            print_next(work)
        else:
            print(f"SECOND LOOK at {len(res['ids'])} excluded candidates (rules_validation.md, 'Second look'). "
                  "Find the strongest linkage the source supports, or confirm the exclusion. Same JSON as "
                  "decisions, then run:\n  " + cmd(work, 'decide --second-look --file second_look.json') + '\n')
            print(res['text'])
    elif c == 'coverage':
        pages = parse_pages(args.pages) if args.pages else None
        pages, text = L.coverage(work, pages)
        print('OMISSION AUDIT (rules_omission.md). Uncovered cues are list items, clauses and commitment sentences '
              'that no candidate quote covers. They are a navigation aid, not proof. Re-read the pages '
              '(pm.py show --pages ...) where needed; add genuine misses with\n  '
              + cmd(work, 'add --omission --file omission.json') + '\nthen mark the pages audited:\n  '
              + cmd(work, f'audited --pages {pages[0]}-{pages[-1]} --note "what you checked"') + '\n')
        print(text)
    elif c == 'audited':
        L.audited(work, parse_pages(args.pages), args.note)
        print(f'Marked pages {args.pages} as audited.')
        print_next(work)
    elif c == 'dupes':
        if args.done:
            L.set_flag(work, 'dupes_reviewed', True)
            print('Duplicate review recorded.')
            print_next(work)
            return 0
        pairs = L.duplicate_pairs(work)
        if not pairs:
            print('No likely duplicates found.')
        for a, b, d, s in pairs:
            print(f"\n{a['id']} vs {b['id']} (description similarity {d}, quote overlap {s})")
            for x in (a, b):
                print(f"  {x['id']} {L.locator(work, x)} [{x['status']}]: {L.describe(x)}\n     \"{x['quote'][:300]}\"")
        print('\nMerge only true duplicates: same source measure, actor, mechanism and conditions (different '
              'obligations, institutions, conditions or target endpoints stay separate):\n  '
              + cmd(work, 'merge --keep ID --drop ID --reason "…"') + '\nWhen finished:\n  ' + cmd(work, 'dupes --done'))
    elif c == 'merge':
        L.merge(work, args.keep, args.drop, args.reason)
        print(f'{args.drop} marked as a duplicate of {args.keep}.')
    elif c == 'zero-row':
        L.set_flag(work, 'zero_row_note', args.note)
        print('Zero-row challenge recorded.')
        print_next(work)
    elif c == 'build':
        _, phase, _ = progress(work)
        out = Path(args.out)
        if phase != 'build' and not args.partial:
            raise L.InputError(f'The mapping is not finished (next step: {phase}). Finish it, or add --partial for '
                               'an interim workbook marked PARTIAL.')
        if args.partial and phase != 'build' and 'PARTIAL' not in out.stem:
            out = out.with_name(out.stem + '_PARTIAL' + out.suffix)
        out.parent.mkdir(parents=True, exist_ok=True)
        actions, targets = export.final_rows(work, one_row_lists=args.one_row_lists)
        export.write_workbook(out, actions, targets)
        counts = export.validate(out)
        review = out.with_name(out.stem + '_review.xlsx')
        export.write_review(review, work)
        print(f"Workbook: {out}\n  Policy Actions {counts['Policy Actions']} rows, Policy Targets "
              f"{counts['Policy Targets']} rows; format check passed (paper 13/20-column layout).")
        print(f'Review workbook (every candidate, decision and reason): {review}')
    elif c == 'compare':
        report = export.compare(args.a, args.b)
        if args.out:
            Path(args.out).write_text(report, encoding='utf-8')
            print(f'Report written to {args.out}')
        print(report)
    elif c == 'pack':
        out = Path(args.out)
        with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
            for f in work.root.rglob('*'):
                if f.is_file() and 'images' not in f.parts:
                    z.write(f, f.relative_to(work.root.parent))
        print(f'Saved {out}. To continue in a new chat: upload this zip and the PDF, unzip it, and run status.')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except BrokenPipeError:  # output piped into head or similar
        sys.exit(0)
