"""Conservative repairs backed by the original PDF's measured table grid."""
from copy import deepcopy
from policy_mapping_v2.pdf_content.schemas import Table


def source_grids(page):
    if page is None:
        return []
    try:
        return [list(dict.fromkeys(tuple(cell) for cell in table.cells if cell))
                for table in page.find_tables().tables]
    except Exception:
        # Geometry is optional corroboration, never permission to invent cells.
        return []


def _owner(box, grids):
    if not box:
        return None
    x0,y0,x1,y1=(box[k] for k in ('x0','y0','x1','y1'))
    area=(x1-x0)*(y1-y0)
    if area<=0:
        return None
    owners=[]
    for gi,grid in enumerate(grids):
        for ci,(l,t,r,b) in enumerate(grid):
            overlap=max(0,min(x1,r)-max(x0,l))*max(0,min(y1,b)-max(y0,t))
            if l <= (x0+x1)/2 <= r and t <= (y0+y1)/2 <= b and overlap/area >= .75:
                owners.append((gi,ci))
    return owners[0] if len(owners)==1 else None


def reconcile_table(table, *, source_page=None):
    """Merge overlapping fragments only when their original physical cell agrees.

No wording/numbers are generated. Non-conflicting cells remain untouched, and
ambiguous overlap raises for the caller's source-image/text fallback.
"""
    try:
        Table.model_validate(table,strict=True)
        return table
    except ValueError:
        pass
    cells=table['cells']
    parents=list(range(len(cells)))
    def root(i):
        while parents[i]!=i:
            parents[i]=parents[parents[i]];i=parents[i]
        return i
    occupied={}
    conflicts=False
    for i,cell in enumerate(cells):
        for row in range(cell['row'],cell['row']+cell['row_span']):
            for col in range(cell['column'],cell['column']+cell['column_span']):
                key=(row,col)
                if key in occupied:
                    parents[root(i)]=root(occupied[key]);conflicts=True
                else:
                    occupied[key]=i
    if not conflicts:
        raise ValueError('Docling table structure is invalid; no safe overlap-only repair')
    grids=source_grids(source_page)
    groups={}
    for i in range(len(cells)):groups.setdefault(root(i),[]).append(i)
    merged=[]
    for indexes in groups.values():
        if len(indexes)==1:
            merged.append((indexes[0],deepcopy(cells[indexes[0]])));continue
        parts=[cells[i] for i in indexes]
        columns={(c['column'],c['column_span']) for c in parts}
        owners={_owner(c['bbox'],grids) for c in parts}
        if len(columns)!=1 or len(owners)!=1 or None in owners:
            raise ValueError('Overlapping Docling cells could not be confirmed as one measured PDF cell')
        ordered=sorted(zip(indexes,parts),key=lambda pair:(pair[1]['bbox']['y0'],pair[1]['bbox']['x0'],pair[0]))
        cell=deepcopy(ordered[0][1])
        cell['text']='\n'.join(c['text'] for _,c in ordered)
        cell['row']=min(c['row'] for c in parts)
        cell['row_span']=max(c['row']+c['row_span'] for c in parts)-cell['row']
        cell['bbox']={key:fun(c['bbox'][key] for c in parts) for key,fun in
            [('x0',min),('y0',min),('x1',max),('y1',max)]}
        cell['uncertainty_notes']=[note for c in parts for note in c['uncertainty_notes']]+[
            'Joined Docling text fragments inside one measured original PDF cell; raw fragments retained in diagnostics.']
        merged.append((min(indexes),cell))
    result={**deepcopy(table),'cells':[cell for _,cell in sorted(merged)]}
    result['uncertainty_notes'].append('Overlapping Docling fragments reconciled against original PDF grid geometry.')
    Table.model_validate(result,strict=True)
    return result
