"""Python owns all emitted wording, IDs, page references and omission recovery."""
from collections import Counter
import re

from pdf_content_benchmark.schemas import PageExtraction
from .preparation import box, rectangle


def _text(atoms):
    return '\n'.join(atom['text'] for atom in sorted(atoms, key=lambda atom: atom['order']))


def _block(prepared, atoms, kind='paragraph', *, table=None, notes=()):
    bounds = rectangle(atoms[0]['bbox']) if atoms else None
    for atom in atoms[1:]:
        bounds |= rectangle(atom['bbox'])
    methods = {atom['method'] for atom in atoms}
    method = next(iter(methods)) if len(methods) == 1 else 'mixed' if methods else 'unavailable'
    return {'block_id': '', 'pdf_page_number': prepared['pdf_page_number'], 'block_type': kind,
        'reading_order': 0, 'text': '' if table else _text(atoms),
        'heading_level': min((atom.get('native_heading_level', 2) for atom in atoms), default=2) if kind == 'heading' else None,
        'list_items': [atom['text'] for atom in atoms] if kind == 'list' else [],
        'bbox': box(bounds) if bounds else None, 'source_region_ids': [atom['id'] for atom in atoms],
        'extraction_method': method, 'uncertainty_notes': list(notes),
        'source_image_ref': next((atom['image_ref'] for atom in atoms if atom.get('image_ref')),
            prepared['source_images'][0]['ref'] if table else None),
        'visual_extraction_notes': 'Cells assembled from source IDs and measured grid geometry.' if table else None,
        'estimated_chart_values': [], 'table': table}


def _native_kind(atom):
    if re.fullmatch(r'(?:\d+|[ivxlcdmIVXLCDM]+)', atom['text'].strip()) and atom.get('role') == 'footer':
        return 'page_label'
    if atom.get('native_heading_level'):
        return 'heading'
    if atom.get('role') in {'header', 'footer', 'footnote'}:
        return atom['role']
    if re.match(r'^\s*(?:[A-Z][.)]|\d+[.)]|[•●▪-])\s+', atom['text']):
        return 'list'
    return 'paragraph'


def grid_assignments(grid, atoms, claimed=()):
    assignments = {index: [] for index in range(len(grid['cells']))}
    for identity, atom in atoms.items():
        if identity in claimed:
            continue
        bounds = rectangle(atom['bbox'])
        owners = [index for index, cell in enumerate(grid['cells'])
            if identity in cell.get('source_ids', []) or ('source_ids' not in cell and
                (bounds & rectangle(cell['bbox'])).get_area()/max(.001, bounds.get_area()) >= .8)]
        if len(owners) == 1:
            assignments[owners[0]].append(atom)
    return assignments


def assemble_page(prepared, proposals=(), model_errors=()):
    atoms = {atom['id']: atom for atom in prepared['atoms']}
    claimed, blocks, rejected = set(), [], []
    for grid in prepared['grids']:
        assignments = grid_assignments(grid, atoms, claimed)
        selected = [atom for values in assignments.values() for atom in values]
        if not selected:
            continue
        cells = []
        for index, cell in enumerate(grid['cells']):
            cells.append({**{key: value for key,value in cell.items() if key != 'source_ids'},
                'text': _text(assignments[index]), 'is_header': cell['row'] in grid.get('header_rows', []),
                'uncertainty_notes': [] if assignments[index] else ['No reliable text assigned to this measured cell']})
        table = {'row_count': grid['row_count'], 'column_count': grid['column_count'], 'cells': cells,
            'uncertainty_notes': [grid['association_basis']] if grid.get('association_basis') else
                [] if grid.get('header_rows') else ['Header semantics are not inferred from geometry alone']}
        block = _block(prepared, selected, 'table', table=table)
        if grid.get('association_basis'):
            block['visual_extraction_notes'] = grid['association_basis']
        blocks.append(block)
        claimed.update(atom['id'] for atom in selected)
    for proposed in proposals:
        if not isinstance(proposed, dict) or set(proposed) != {'kind', 'ids', 'cells'}:
            rejected.append('Malformed structure group; original source retained')
            continue
        kind, ids, proposed_cells = proposed['kind'], proposed['ids'], proposed['cells']
        allowed = {'heading', 'paragraph', 'list', 'table', 'footnote', 'header', 'footer'}
        if (not isinstance(kind, str) or kind not in allowed or not isinstance(proposed_cells, list)
                or not isinstance(ids, list) or not ids
                or any(not isinstance(identity, str) for identity in ids)
                or len(set(ids)) != len(ids) or set(ids)-atoms.keys() or set(ids)&claimed):
            rejected.append('Unknown, repeated or already claimed source ID; original source retained')
            continue
        selected = [atoms[identity] for identity in ids]
        columns = {atom.get('column') for atom in selected} - {None}
        if kind != 'table' and len(columns) > 1:
            rejected.append('Cross-column prose grouping rejected; source reading order retained')
            continue
        table = None
        if kind == 'table':
            try:
                seen, positions, cells = [], set(), []
                for cell in proposed_cells:
                    if set(cell) != {'row', 'column', 'ids'} or type(cell['row']) is not int or type(cell['column']) is not int:
                        raise ValueError('Invalid proposed table cell')
                    if not 0 <= cell['row'] < 1000 or not 0 <= cell['column'] < 100 or (cell['row'], cell['column']) in positions:
                        raise ValueError('Invalid or repeated cell position')
                    if not cell['ids'] or set(cell['ids'])-set(ids):
                        raise ValueError('Foreign or empty proposed cell')
                    seen.extend(cell['ids'])
                    positions.add((cell['row'], cell['column']))
                    source = [atoms[identity] for identity in cell['ids']]
                    value = _block(prepared, source)
                    cells.append({'row': cell['row'], 'column': cell['column'], 'row_span': 1, 'column_span': 1,
                        'is_header': False, 'text': _text(source), 'bbox': value['bbox'],
                        'uncertainty_notes': ['Model-proposed association; cell topology not independently verified']})
                if not cells or Counter(seen) != Counter(ids):
                    raise ValueError('Proposed table did not use every source ID exactly once')
                table = {'row_count': max(cell['row'] for cell in cells)+1,
                    'column_count': max(cell['column'] for cell in cells)+1, 'cells': cells,
                    'uncertainty_notes': ['Unverified table proposal; retained original image is authoritative for relationships']}
            except (ValueError, KeyError, TypeError) as exc:
                rejected.append(str(exc))
                continue
        elif proposed_cells:
            rejected.append('Non-table group carried cell data')
            continue
        blocks.append(_block(prepared, selected, kind, table=table,
            notes=['Table association requires source-image confirmation'] if table else []))
        claimed.update(ids)
    restored = []
    for identity, atom in atoms.items():
        if identity in claimed:
            continue
        blocks.append(_block(prepared, [atom], _native_kind(atom)))
        claimed.add(identity)
        restored.append(identity)
    missing_images = [run['image_ref'] for run in prepared['ocr_runs'] if run['status'] != 'complete']
    if missing_images:
        image_block = _block(prepared, [], 'unreadable', notes=['OCR failed; source image retained'])
        image_block.update(source_image_ref=missing_images[0], visual_extraction_notes='No reliable OCR text obtained')
        blocks.append(image_block)
    if prepared.get('unresolved_chart_relationships'):
        chart = _block(prepared, [], 'chart', notes=['Chart relationships are unverified; labels remain in source text'])
        chart.update(source_image_ref=prepared['source_images'][0]['ref'],
            visual_extraction_notes='Local extraction: unverified chart relationships. Original image required for downstream visual interpretation.')
        blocks.append(chart)
    positions = {identity: atom['order'] for identity, atom in atoms.items()}
    blocks.sort(key=lambda block: min((positions[identity] for identity in block['source_region_ids']), default=len(atoms)))
    for index, block in enumerate(blocks):
        block.update(block_id=f'P{prepared["pdf_page_number"]:05d}-B{index+1:05d}', reading_order=index)
    used = [identity for block in blocks for identity in block['source_region_ids']]
    if Counter(used) != Counter(atoms.keys()):
        raise ValueError('Deterministic assembly source-ID conservation failed')
    warnings = list(prepared['warnings'])
    if any(atom.get('confidence') is not None and atom['confidence'] < .8 for atom in atoms.values()):
        warnings.append('Low-confidence OCR text is preserved with its original confidence in prepared evidence')
    if model_errors:
        warnings.append('Local structure inference failed; Python retained all available source text')
    if any(block.get('table', {}).get('uncertainty_notes') for block in blocks if block.get('table') and
           any('Unverified table proposal' in note for note in block['table']['uncertainty_notes'])):
        warnings.append('Some proposed table relationships are unverified; consult the retained source image')
    page = PageExtraction.model_validate({'schema_version': 'pdf-content-v1',
        'pdf_page_number': prepared['pdf_page_number'], 'printed_page_label': prepared['printed_page_label'],
        'status': 'unreadable' if missing_images and not atoms else 'partial' if warnings else 'complete',
        'blocks': blocks, 'uncertainty_notes': warnings}).model_dump(mode='json')
    return page, {'represented_source_ids': used, 'python_retained_source_ids': restored,
        'rejected_structure_groups': rejected, 'all_available_source_atoms_retained': True,
        'zero_ocr_omissions_certified': False, 'model_errors': list(model_errors)}
