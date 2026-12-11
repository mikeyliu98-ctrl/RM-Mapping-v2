"""Score run workbooks against the Livestock Bill accuracy benchmark, offline.

Scoring follows the benchmark's own rules. A reference measure is *Full* when a
final action description asserts the same operative measure, and *Correct* when
such a row also carries one of the reference's accepted Roadmap codes. Labels
come from the benchmark's ``Output review`` sheet and from the reviewed
adjudications file. A description seen in neither is listed for review and is
never guessed.

Usage, from the folder that contains ``policy_mapping_v2``::

    policy_mapping_v2/.venv-macos/bin/python -m policy_mapping_v2.tools.benchmark_score \\
        RUN_1.xlsx RUN_2.xlsx RUN_3.xlsx --out policy_mapping_v2/outputs/score.md

Acceptance gates (five-run review, 2026-11-24): at least 80 of the 94 Core
measures correctly mapped on every replicate, at least 90% pairwise agreement on
correctly mapped Core measures, and no output row matching an Exclude reference.
"""
import argparse
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
import re

from policy_mapping_v2.paths import OUTPUTS, PACKAGE_ROOT

BENCHMARK = OUTPUTS / 'Policy_Mapping_Accuracy_Benchmark_Livestock_Bill_2024_v2_2026-11-23.xlsx'
ADJUDICATIONS = PACKAGE_ROOT / 'docs/archive/validation/five-run-review-2026-11-24/adjudications.md'
GRADES = {'Full': 'F', 'Partial': 'P', 'Evidence only': 'E'}
LABEL = re.compile(r'([A-Za-z0-9][A-Za-z0-9\-]*) \(?(Full|Partial|Evidence only)\)?')
CORE_GATE, AGREEMENT_GATE = 80, 0.90


def norm(text):
    return re.sub(r'[^a-z0-9]+', ' ', str(text or '').lower()).strip()


def _sheet(workbook, name, first_header):
    """Rows of a sheet as dicts, starting at the row whose first cell is ``first_header``."""
    rows = workbook[name].iter_rows(values_only=True)
    for row in rows:
        if row and row[0] == first_header:
            header = [str(cell).strip() if cell is not None else '' for cell in row]
            break
    else:
        raise ValueError(f'Sheet {name!r} has no header row starting with {first_header!r}')
    return [dict(zip(header, row)) for row in rows if row and any(cell is not None for cell in row)]


def _labels(text):
    return [(code, GRADES[grade]) for code, grade in LABEL.findall(str(text or ''))]


def load_reference(benchmark=BENCHMARK, adjudications=ADJUDICATIONS):
    from openpyxl import load_workbook

    workbook = load_workbook(benchmark, read_only=True, data_only=True)
    reference = {row['Reference ID']: row for row in _sheet(workbook, 'Reference', 'Reference ID')
                 if row.get('Reference ID')}
    labels = {}
    for row in _sheet(workbook, 'Output review', 'Run'):
        labels.setdefault(norm(row.get('Original policy action')), _labels(row.get('Reference matches')))
    path = Path(adjudications)
    if path.is_file():
        for line in path.read_text(encoding='utf-8').splitlines():
            cells = [cell.strip() for cell in line.strip().strip('|').split('|')]
            if len(cells) == 6 and cells[0].isdigit():
                # The adjudication table shortens long descriptions; keep them as prefixes.
                key = norm(cells[1]) + (PREFIX if len(cells[1]) >= 175 else '')
                labels.setdefault(key, _labels(cells[5]))
    return reference, labels


PREFIX = ' …'


def lookup(labels, description):
    """Labels for a normalised description, matching a shortened adjudication as a prefix."""
    if description in labels:
        return labels[description]
    found = [value for key, value in labels.items()
             if key.endswith(PREFIX) and description.startswith(key[:-len(PREFIX)])]
    return found[0] if len(found) == 1 else None


def read_run(path):
    from openpyxl import load_workbook

    sheet = load_workbook(path, read_only=True, data_only=True)['Policy Actions']
    rows = sheet.iter_rows(values_only=True)
    header = [str(cell) for cell in next(rows)]
    return [dict(zip(header, row), xl=number) for number, row in enumerate(rows, start=2) if any(row)]


def accepted(reference_row):
    return {code.strip() for code in str(reference_row.get('Accepted RM') or '').split(',')
            if code.strip() and code.strip() != 'None'}


def score(rows, reference, labels):
    measures = defaultdict(lambda: {'F': 0, 'P': 0, 'E': 0, 'correct': 0, 'codes': set(), 'rows': []})
    unseen = []
    for row in rows:
        found = lookup(labels, norm(row.get('policy_action')))
        if found is None:
            unseen.append(row)
            continue
        code = str(row.get('links_to_which_Roadmap_Action_number') or '').strip()
        for rid, grade in found:
            if rid not in reference:
                continue
            state = measures[rid]
            state[grade] += 1
            state['rows'].append(row['xl'])
            if grade == 'F':
                state['codes'].add(code)
                state['correct'] += code in accepted(reference[rid])
    return measures, unseen


def status(measures, rid):
    state = measures.get(rid)
    if not state:
        return 'Missing'
    if state['F']:
        return 'Correct' if state['correct'] else 'Wrong code'
    return 'Partial' if state['P'] else 'Evidence only'


def report(paths, benchmark=BENCHMARK, adjudications=ADJUDICATIONS):
    reference, labels = load_reference(benchmark, adjudications)
    core = [rid for rid, row in reference.items() if row.get('Scoring tier') == 'Core' and row.get('Decision') == 'Include']
    contextual = [rid for rid, row in reference.items()
                  if row.get('Scoring tier') == 'Contextual' and row.get('Decision') == 'Include']
    excluded = {rid for rid, row in reference.items() if row.get('Decision') == 'Exclude'}
    runs = {}
    for path in paths:
        measures, unseen = score(read_run(path), reference, labels)
        runs[Path(path).stem.split('__')[-1]] = (measures, unseen)  # the run's timestamp and model
    lines = ['# Benchmark score', '', f'Benchmark: `{Path(benchmark).name}`. Core measures: {len(core)}.', '',
             '| Run | Correct core | Wrong code | Partial | Missing | Contextual full | Exclude rows | Unseen rows |',
             '|---|---:|---:|---:|---:|---:|---:|---:|']
    correct_sets, gates = {}, []
    for name, (measures, unseen) in runs.items():
        counts = Counter(status(measures, rid) for rid in core)
        context = Counter(status(measures, rid) for rid in contextual)
        exclude_hits = sorted(rid for rid in excluded if measures.get(rid, {}).get('F'))
        correct_sets[name] = {rid for rid in core if status(measures, rid) == 'Correct'}
        lines.append(f"| {name} | {counts['Correct']} | {counts['Wrong code']} | {counts['Partial']} | "
                     f"{counts['Missing'] + counts['Evidence only']} | {context['Correct'] + context['Wrong code']} | "
                     f"{len(exclude_hits)} | {len(unseen)} |")
        gates.append((f'{name}: correct core ≥ {CORE_GATE}', counts['Correct'] >= CORE_GATE))
        gates.append((f'{name}: no Exclude-row inclusions', not exclude_hits))
    if len(correct_sets) > 1:
        lines += ['', '## Pairwise agreement on correctly mapped core measures', '',
                  '| Runs | Agreement |', '|---|---:|']
        for a, b in combinations(correct_sets, 2):
            union = correct_sets[a] | correct_sets[b]
            agreement = len(correct_sets[a] & correct_sets[b]) / len(union) if union else 1.0
            lines.append(f'| {a} · {b} | {agreement:.0%} |')
            gates.append((f'{a} · {b}: agreement ≥ {AGREEMENT_GATE:.0%}', agreement >= AGREEMENT_GATE))
    lines += ['', '## Acceptance gates', '', *(f"- {'PASS' if ok else 'FAIL'} — {text}" for text, ok in gates)]
    lines += ['', '## Core measures by run', '', '| Reference | Measure | ' + ' | '.join(runs) + ' |',
              '|---|---|' + '---|' * len(runs)]
    for rid in core:
        lines.append(f"| {rid} | {str(reference[rid].get('Expected semantic measure') or '')[:90]} | "
                     + ' | '.join(status(measures, rid) for measures, _ in runs.values()) + ' |')
    pending = {norm(row.get('policy_action')): row for _, unseen in runs.values() for row in unseen}
    if pending:
        lines += ['', '## Descriptions to adjudicate', '',
                  'These rows have no benchmark label yet. Add a row for each to the adjudications file.', '',
                  '| Final description | Locator | Code |', '|---|---|---|']
        lines += [f"| {row.get('policy_action')} | {row.get('page_or_section')} | "
                  f"{row.get('links_to_which_Roadmap_Action_number')} |" for row in pending.values()]
    return '\n'.join(lines) + '\n', all(ok for _, ok in gates)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('runs', nargs='+', type=Path, help='Run output workbooks (.xlsx)')
    parser.add_argument('--benchmark', type=Path, default=BENCHMARK)
    parser.add_argument('--adjudications', type=Path, default=ADJUDICATIONS)
    parser.add_argument('--out', type=Path, help='Write the Markdown report here as well')
    args = parser.parse_args(argv)
    text, passed = report(args.runs, args.benchmark, args.adjudications)
    if args.out:
        args.out.write_text(text, encoding='utf-8')
    print(text)
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
