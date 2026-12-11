"""Measured PDF/OCR evidence. Full-page scans are recognized exactly once."""
from copy import deepcopy
from pathlib import Path
import re
from statistics import median

import pymupdf as fitz
from PIL import Image

from policy_mapping_v2.pdf_content.layout import ordered_lines
from policy_mapping_v2.extraction.local_ocr.storage import digest, write_json


def box(rect):
    return dict(zip(('x0', 'y0', 'x1', 'y1'), map(float, rect)))


def rectangle(value):
    return fitz.Rect([value[key] for key in ('x0', 'y0', 'x1', 'y1')])


def render(page, path, *, dpi=200, clip=None):
    bounds = fitz.Rect(clip) if clip is not None else page.rect
    scale = min(dpi/72, (6_000_000/max(1, bounds.get_area()))**.5)
    image = page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=bounds, alpha=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return scale, image.width, image.height


def deduplicate(atoms):
    """Suppress only the same words in the same physical area; keep repeated cells."""
    kept, discarded = [], []
    for atom in sorted(atoms, key=lambda value: value['method'] != 'native_text'):
        bounds = rectangle(atom['bbox'])
        match = next((other for other in kept
            if ' '.join(other['text'].split()) == ' '.join(atom['text'].split()) and
            (bounds & rectangle(other['bbox'])).get_area()/max(1, min(bounds.get_area(), rectangle(other['bbox']).get_area())) >= .75), None)
        if match:
            discarded.append({'id': atom['id'], 'same_source_as': match['id'], 'text': atom['text'], 'bbox': atom['bbox']})
        else:
            kept.append(atom)
    return kept, discarded


def spatial_order(atoms, page, table_boxes=()):
    """Reuse the benchmark's column/band logic on OCR/native source rectangles."""
    if not atoms:
        return [], {'multi_column': False}
    # ordered_lines consumes a source page. A text-only proxy supplies measured
    # OCR lines without inventing their positions or re-rendering recognized text.
    class SourcePage:
        rect = page.rect
        def get_text(self, *args, **kwargs):
            return {'blocks': [{'type': 0, 'lines': [{'bbox': list(rectangle(a['bbox'])),
                'spans': [{'text': a['text'], 'size': a.get('font_size', rectangle(a['bbox']).height)}]}]} for a in atoms]}
        def get_drawings(self):
            return page.get_drawings()
        def get_image_info(self):
            return page.get_image_info()
    lines, layout = ordered_lines(SourcePage(), table_boxes=table_boxes)
    lookup = {}
    for atom in atoms:
        lookup.setdefault((atom['text'], tuple(rectangle(atom['bbox']))), []).append(atom)
    result = []
    for line in lines:
        key = (line['text'], tuple(line['rect']))
        atom = lookup[key].pop(0)
        atom.update(order=len(result), role=line.get('role', 'body'), band=line.get('band'), column=line.get('column'))
        result.append(atom)
    return result, layout


def _grid_from_native(table):
    rectangles = [fitz.Rect(cell) for cell in dict.fromkeys(tuple(cell) for cell in table.cells if cell is not None)]
    xs = sorted({round(value, 2) for cell in rectangles for value in (cell.x0, cell.x1)})
    ys = sorted({round(value, 2) for cell in rectangles for value in (cell.y0, cell.y1)})
    if len(xs) < 2 or len(ys) < 2:
        return None
    cells = []
    for rect in rectangles:
        start_col = min(range(len(xs)), key=lambda index: abs(xs[index]-rect.x0))
        end_col = min(range(len(xs)), key=lambda index: abs(xs[index]-rect.x1))
        start_row = min(range(len(ys)), key=lambda index: abs(ys[index]-rect.y0))
        end_row = min(range(len(ys)), key=lambda index: abs(ys[index]-rect.y1))
        if end_col > start_col and end_row > start_row:
            cells.append({'row': start_row, 'column': start_col, 'row_span': end_row-start_row,
                'column_span': end_col-start_col, 'bbox': box(rect)})
    return {'bbox': box(table.bbox), 'row_count': len(ys)-1, 'column_count': len(xs)-1,
        'cells': cells, 'method': 'native_pdf_grid',
        'header_rows': [0] if getattr(table, 'header', None) and not table.header.external else []}


def raster_grids(image_path, scale, offset=(0, 0)):
    """Recover ruled table geometry from actual raster line intersections only."""
    try:
        import cv2
    except ImportError:
        return [], 'OpenCV unavailable; raster table geometry remains unverified'
    image = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
    if image is None:
        raise ValueError('Cannot read raster source for table-line detection')
    binary = cv2.threshold(image, 190, 255, cv2.THRESH_BINARY_INV)[1]
    height, width = image.shape
    horizontal = cv2.morphologyEx(binary, cv2.MORPH_OPEN,
        cv2.getStructuringElement(cv2.MORPH_RECT, (max(30, width//25), 1)))
    vertical = cv2.morphologyEx(binary, cv2.MORPH_OPEN,
        cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(25, height//35))))
    contours = cv2.findContours(cv2.bitwise_or(horizontal, vertical), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
    grids = []
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        if w < width*.18 or h < height*.035:
            continue
        def centers(indices):
            groups = []
            for value in indices:
                if groups and value-groups[-1][-1] <= 3:
                    groups[-1].append(int(value))
                else:
                    groups.append([int(value)])
            return [sum(group)/len(group) for group in groups]
        import numpy as np
        xs = centers(np.where((vertical[y:y+h, x:x+w] > 0).sum(axis=0) >= max(20,h*.15))[0])
        ys = centers(np.where((horizontal[y:y+h, x:x+w] > 0).sum(axis=1) >= max(20,w*.15))[0])
        if len(xs) < 3 or len(ys) < 3 or (len(xs)-1)*(len(ys)-1) > 2000:
            continue
        row_count, col_count = len(ys)-1, len(xs)-1
        parent = list(range(row_count*col_count))
        def find(item):
            while parent[item] != item:
                parent[item] = parent[parent[item]]
                item = parent[item]
            return item
        def join(first, second):
            parent[find(first)] = find(second)
        ambiguous = False
        for row in range(row_count):
            for col in range(col_count):
                if col+1 < col_count:
                    cut = int(round(x+xs[col+1]))
                    segment = vertical[int(y+ys[row]+3):int(y+ys[row+1]-3), max(0,cut-2):cut+3]
                    strength = (segment.max(axis=1)>0).mean() if segment.size else .5
                    if strength < .1:
                        join(row*col_count+col, row*col_count+col+1)
                    elif strength < .7:
                        ambiguous = True
                if row+1 < row_count:
                    cut = int(round(y+ys[row+1]))
                    segment = horizontal[max(0,cut-2):cut+3, int(x+xs[col]+3):int(x+xs[col+1]-3)]
                    strength = (segment.max(axis=0)>0).mean() if segment.size else .5
                    if strength < .1:
                        join(row*col_count+col, (row+1)*col_count+col)
                    elif strength < .7:
                        ambiguous = True
        if ambiguous:
            continue
        groups = {}
        for row in range(row_count):
            for col in range(col_count):
                groups.setdefault(find(row*col_count+col), []).append((row,col))
        cells = []
        for members in groups.values():
            row, col = min(r for r,c in members), min(c for r,c in members)
            bottom, right = max(r for r,c in members)+1, max(c for r,c in members)+1
            if len(members) != (bottom-row)*(right-col):
                ambiguous = True
                break
            rect = fitz.Rect(offset[0]+(x+xs[col])/scale, offset[1]+(y+ys[row])/scale,
                offset[0]+(x+xs[right])/scale, offset[1]+(y+ys[bottom])/scale)
            cells.append({'row':row, 'column':col, 'row_span':bottom-row,
                'column_span':right-col, 'bbox':box(rect)})
        if ambiguous:
            continue
        grids.append({'bbox': box((offset[0]+x/scale, offset[1]+y/scale,
            offset[0]+(x+w)/scale, offset[1]+(y+h)/scale)), 'row_count': len(ys)-1,
            'column_count': len(xs)-1, 'cells': cells, 'method': 'raster_line_grid'})
    return grids, None


def prepare_page(pdf_path, number, directory, *, engine=None, dpi=200, ocr=True):
    directory = Path(directory)
    result = {'pdf_page_number': number, 'atoms': [], 'grids': [], 'ocr_runs': [], 'warnings': [],
        'deduplicated': [], 'picture_decisions': [], 'source_images': []}
    with fitz.open(pdf_path) as pdf:
        page = pdf[number-1]
        result['original_rotation'] = page.rotation
        page.set_rotation(0)
        result.update(width=page.rect.width, height=page.rect.height,
            printed_page_label=page.get_label() or None)
        image = directory/'pdf/images'/f'page-{number:05d}.png'
        scale, _, _ = render(page, image, dpi=dpi)
        result['source_images'].append({'ref': str(image.relative_to(directory)), 'bbox': box(page.rect),
            'sha256': digest(image.read_bytes()), 'kind': 'page'})
        native_lines, layout = ordered_lines(page)
        for index, line in enumerate(native_lines, 1):
            result['atoms'].append({'id': f'P{number:05d}-N{index:05d}', 'text': line['text'],
                'bbox': box(line['rect']), 'method': 'native_text', 'font_size': line.get('font_size'),
                'confidence': None, 'image_ref': None})
        sizes = [atom['font_size'] for atom in result['atoms'] if atom.get('font_size')]
        body_size = median(sizes) if sizes else 12
        for atom in result['atoms']:
            if ((atom.get('font_size') or 0) >= body_size*1.3 and len(atom['text']) <= 200
                    and len(atom['text'].split()) <= 30):
                atom['native_heading_level'] = 1 if atom['font_size'] == max(sizes) and number == 1 else 2
        try:
            result['grids'] = [grid for table in page.find_tables().tables if (grid := _grid_from_native(table))]
        except Exception as exc:
            result['warnings'].append(f'Native table detection failed: {exc}')
        native_reliable = bool(result['atoms']) and not any('\ufffd' in atom['text'] or '\x00' in atom['text'] for atom in result['atoms'])
        result['native_reliable'] = native_reliable
        image_boxes = [fitz.Rect(item['bbox']) & page.rect for item in page.get_image_info()]
        full_scan = not native_reliable and (bool(image_boxes) or bool(page.get_drawings()) or bool(result['atoms']))
        if result['atoms'] and not native_reliable:
            result['warnings'].append('Native glyph mapping is unreliable; original wording and OCR evidence are retained separately')
        clips = [page.rect] if full_scan else []
        if full_scan:
            result['picture_decisions'].append({'kind': 'full_page_ocr',
                'embedded_views_suppressed': len(image_boxes), 'reason': 'One authoritative full-page scan; do not OCR its embedded image again'})
        else:
            for bounds in image_boxes:
                if bounds.is_empty or bounds.get_area()/max(1, page.rect.get_area()) < .01:
                    continue
                if any(prior.contains(bounds) for prior in clips):
                    continue
                clips.append(bounds)
        for index, bounds in enumerate(clips):
            reference = result['source_images'][0]['ref'] if full_scan else f'pdf/images/page-{number:05d}-visual-{index:03d}.png'
            crop = directory/reference
            crop_scale = scale
            if not full_scan:
                crop_scale, _, _ = render(page, crop, dpi=dpi, clip=bounds)
                result['source_images'].append({'ref': reference, 'bbox': box(bounds),
                    'sha256': digest(crop.read_bytes()), 'kind': 'visual_crop'})
            receipt = {'image_ref': reference, 'bbox': box(bounds), 'scale': crop_scale, 'status': 'running'}
            try:
                if not ocr or engine is None:
                    raise ValueError('OCR disabled or unavailable; source image retained')
                raw = engine.recognize(crop)
                result['ocr_models'] = deepcopy(getattr(engine, 'snapshot', {}))
                receipt.update(status='complete', lines=raw)
                if full_scan and not any(item['text'].strip() for item in raw):
                    receipt.update(status='unreadable', error='No readable OCR text detected on the image-based page')
                    result['warnings'].append('Image-based page returned no OCR text; source image retained and page remains unreadable')
                text = ' '.join(item['text'] for item in raw)
                has_sentence = bool(re.search(r'\w[^.!?。！？]*[.!?。！？](?:\s|$)', text))
                try:
                    crop_grids, grid_warning = raster_grids(crop, crop_scale, (bounds.x0, bounds.y0))
                except Exception as exc:
                    crop_grids, grid_warning = [], 'Raster table geometry failed; OCR text retained: '+str(exc)
                numeric = sum(bool(re.search(r'\d', item['text'])) for item in raw) >= 2
                keep = full_scan or has_sentence or bool(crop_grids) or numeric
                result['picture_decisions'].append({'image_ref': reference, 'included': keep,
                    'reason': 'scan, sentence or potential chart/table data' if keep else 'No complete sentence or data detected',
                    'scope_heuristic': True})
                if grid_warning:
                    result['warnings'].append(grid_warning)
                for grid in crop_grids:
                    candidate = rectangle(grid['bbox'])
                    if not any((candidate & rectangle(prior['bbox'])).get_area()/max(1,candidate.get_area()) > .7
                            for prior in result['grids']):
                        result['grids'].append(grid)
                if not keep:
                    continue
                for item in raw:
                    xs, ys = zip(*item['polygon'])
                    bbox = (bounds.x0+min(xs)/crop_scale, bounds.y0+min(ys)/crop_scale,
                        bounds.x0+max(xs)/crop_scale, bounds.y0+max(ys)/crop_scale)
                    if bbox[2] <= bbox[0] or bbox[3] <= bbox[1] or not item['text'].strip():
                        continue
                    result['atoms'].append({'id': f'P{number:05d}-O{len(result["atoms"])+1:05d}',
                        'text': item['text'], 'bbox': box(bbox), 'method': 'ocr',
                        'confidence': item['confidence'], 'image_ref': reference})
                if not full_scan and numeric and not crop_grids:
                    result['warnings'].append('Possible chart/data image: visible text retained; label/value relationships unverified by this text-only model')
            except Exception as exc:
                receipt.update(status='failed', error=str(exc))
                result['warnings'].append('OCR failed: '+str(exc))
            result['ocr_runs'].append(receipt)
        result['atoms'], result['deduplicated'] = deduplicate(result['atoms'])
        result['atoms'], result['layout'] = spatial_order(result['atoms'], page,
            [rectangle(grid['bbox']) for grid in result['grids']])
        from policy_mapping_v2.extraction.local_ocr.chart_geometry import labelled_bar_tables
        chart_tables, unresolved_chart = labelled_bar_tables(page, result['atoms'], image, scale, result['grids'])
        result['grids'].extend(chart_tables)
        chart_source_ids = {identity for grid in chart_tables for cell in grid['cells'] for identity in cell['source_ids']}
        # A one-character OCR result whose rectangle covers an entire measured
        # filled bar is graphical noise, not a missing-value dash in a table.
        text_heights = sorted(rectangle(atom['bbox']).height for atom in result['atoms'] if re.search(r'\w', atom['text']))
        normal_height = text_heights[len(text_heights)//2] if text_heights else 12
        bar_boxes = [rectangle(value) for grid in chart_tables for value in grid['source_bar_boxes']]
        graphical, kept = [], []
        for atom in result['atoms']:
            bounds = rectangle(atom['bbox'])
            if (atom['method'] == 'ocr' and re.fullmatch(r'\s*[_|—-]+\s*', atom['text'])
                    and bounds.height > normal_height*2.5 and any(
                        (bounds & bar).get_area()/max(1,bounds.get_area()) >= .7 for bar in bar_boxes)):
                graphical.append({**atom, 'reason': 'OCR punctuation box covers a measured filled chart bar, not a text glyph'})
            else:
                kept.append(atom)
        result['discarded_graphical_ocr'] = graphical
        result['atoms'] = kept
        not_in_tables = [atom for atom in result['atoms'] if atom['id'] not in chart_source_ids and not any(
            rectangle(grid['bbox']).contains((rectangle(atom['bbox']).tl+rectangle(atom['bbox']).br)/2)
            for grid in result['grids'])]
        years = [atom for atom in not_in_tables if re.fullmatch(r'\s*(?:19|20)\d{2}\s*', atom['text'])]
        values = [atom for atom in not_in_tables if re.fullmatch(r'\s*\d+(?:[.,]\d+)?\s*%?\s*', atom['text']) and atom not in years]
        unresolved_chart = unresolved_chart or len(years) >= 2 and len(values) >= 2
        result['chart_data_tables'] = len(chart_tables)
        result['unresolved_chart_relationships'] = unresolved_chart
        if unresolved_chart:
            result['warnings'].append('Chart labels/values are ambiguous; source image retained without estimated or guessed data associations')
    result['warnings'] = list(dict.fromkeys(result['warnings']))
    write_json(directory/'prepared'/f'page-{number:05d}.json', result)
    return result
