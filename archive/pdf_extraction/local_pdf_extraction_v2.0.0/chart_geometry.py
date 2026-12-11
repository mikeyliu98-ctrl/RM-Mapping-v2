"""Associate explicitly printed bar values with labels using measured source geometry.

Never convert bar heights into numbers. Ambiguous/grouped/unlabelled charts keep
their original image and unpaired OCR labels instead of invented data.
"""
import re

import pymupdf as fitz


def _rect(value):
    return fitz.Rect([value[key] for key in ('x0','y0','x1','y1')])


def labelled_bar_tables(page, atoms, image_path, scale, existing_grids):
    width, height = page.rect.width, page.rect.height
    excluded = [_rect(grid['bbox']) for grid in existing_grids]
    bars = []
    for drawing in page.get_drawings():
        rect = fitz.Rect(drawing['rect'])
        if drawing.get('fill') is not None and width*.015 < rect.width < width*.15 and rect.height > rect.width*1.2:
            if not any(bounds.intersects(rect) for bounds in excluded):
                bars.append(rect)
    if not bars:
        try:
            import cv2
            image = cv2.imread(str(image_path), cv2.IMREAD_GRAYSCALE)
            binary = cv2.threshold(image, 190, 255, cv2.THRESH_BINARY_INV)[1]
            contours = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
            for contour in contours:
                x,y,w,h = cv2.boundingRect(contour)
                rect = fitz.Rect(x/scale,y/scale,(x+w)/scale,(y+h)/scale)
                if (width*.015 < rect.width < width*.15 and rect.height > rect.width*1.2
                        and cv2.contourArea(contour)/max(1,w*h) > .85
                        and not any(bounds.intersects(rect) for bounds in excluded)):
                    bars.append(rect)
        except Exception:
            # Optional chart geometry cannot invalidate recognized source text.
            pass
    groups = []
    for bar in sorted(bars, key=lambda rect: (rect.y1, rect.x0)):
        match = next((group for group in groups if abs(group[0].y1-bar.y1) <= 3), None)
        if match is None:
            groups.append([bar])
        else:
            match.append(bar)
    tables = []
    unresolved = False
    for group in groups:
        if len(group) < 2:
            continue
        pairs, used = [], set()
        for bar in sorted(group, key=lambda rect: rect.x0):
            values, labels = [], []
            for atom in atoms:
                bounds = _rect(atom['bbox'])
                if not bar.x0-3 <= (bounds.x0+bounds.x1)/2 <= bar.x1+3:
                    continue
                if bar.y0-30 <= bounds.y1 <= bar.y0+5 and re.fullmatch(r'\s*[-+]?\d+(?:[.,]\d+)?\s*%?\s*', atom['text']):
                    values.append(atom)
                if bar.y1+1 <= bounds.y0 <= bar.y1+30:
                    labels.append(atom)
            if len(values) != 1 or len(labels) != 1 or {values[0]['id'], labels[0]['id']} & used:
                unresolved = True
                pairs = []
                break
            used.update((values[0]['id'], labels[0]['id']))
            pairs.append((labels[0], values[0]))
        if pairs:
            bounds = fitz.Rect(group[0])
            for bar in group[1:]:
                bounds |= bar
            cells = [{'row': row, 'column': column, 'row_span': 1, 'column_span': 1,
                'bbox': atom['bbox'], 'source_ids': [atom['id']]} for row,pair in enumerate(pairs)
                for column,atom in enumerate(pair)]
            tables.append({'bbox': dict(zip(('x0','y0','x1','y1'), bounds)),
                'row_count': len(pairs), 'column_count': 2, 'cells': cells,
                'method': 'explicit_labelled_bar_data', 'header_rows': [],
                'source_bar_boxes': [dict(zip(('x0','y0','x1','y1'), bar)) for bar in group],
                'association_basis': 'One printed value above each measured filled bar and one unique label below the same bar; no height estimation'})
    return tables, unresolved
