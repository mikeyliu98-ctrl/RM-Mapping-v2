"""Bounded, source-only painted-cell geometry evidence; never repairs outputs.

This module recognizes exact tilings after bounded coordinate snapping. A
tiling is a table candidate, not proof of table semantics, complete native text,
empty cells, or human approval. No OCR, reference answers, or model output is read.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path

import pymupdf as fitz

VERSION = "source-painted-cell-tiling-v1"
LIMITS = {"coordinate_tolerance_points": 0.05, "max_rectangles_per_page": 2000,
    "max_grid_slots": 20000, "minimum_rows": 3, "minimum_columns": 2,
    "minimum_rectangle_area": 20, "minimum_edge_points": 2}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def box(rect):
    return dict(zip(("x0", "y0", "x1", "y1"), map(float, rect)))


def valid(rect):
    return len(rect) == 4 and all(math.isfinite(x) for x in rect) and rect[0] < rect[2] and rect[1] < rect[3]


def overlap(a, b):
    return max(0, min(a[2],b[2])-max(a[0],b[0])) * max(0,min(a[3],b[3])-max(a[1],b[1]))


def _connected(a, b):
    t = LIMITS["coordinate_tolerance_points"]
    horizontal = min(a[2],b[2])-max(a[0],b[0])
    vertical = min(a[3],b[3])-max(a[1],b[1])
    return overlap(a,b) > t*t or (horizontal > t and min(abs(a[3]-b[1]),abs(b[3]-a[1])) <= t) or (
        vertical > t and min(abs(a[2]-b[0]),abs(b[2]-a[0])) <= t)


def _clusters(values):
    groups = []
    for value in sorted(values):
        if groups and value-groups[-1][0] <= LIMITS["coordinate_tolerance_points"]:
            groups[-1].append(value)
        else:
            groups.append([value])
    # No chained merging beyond the stated maximum group spread.
    return [sum(group)/len(group) for group in groups], groups


def _components(rectangles):
    parents = list(range(len(rectangles)))
    def find(i):
        while parents[i] != i:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i
    for i, a in enumerate(rectangles):
        for j in range(i):
            if _connected(a["rect"],rectangles[j]["rect"]):
                parents[find(i)] = find(j)
    groups = {}
    for i, rectangle in enumerate(rectangles):
        groups.setdefault(find(i),[]).append(rectangle)
    return list(groups.values())


def _grid(rectangles):
    xs, xgroups = _clusters([r["rect"][i] for r in rectangles for i in (0,2)])
    ys, ygroups = _clusters([r["rect"][i] for r in rectangles for i in (1,3)])
    rows, columns = len(ys)-1,len(xs)-1
    if rows < LIMITS["minimum_rows"] or columns < LIMITS["minimum_columns"]:
        return None,"insufficient_logical_rows_or_columns"
    if rows*columns > LIMITS["max_grid_slots"]:
        return None,"grid_slot_limit"
    if any(b-a < LIMITS["minimum_edge_points"] for coordinates in (xs,ys) for a,b in zip(coordinates,coordinates[1:])):
        return None,"noisy_narrow_subdivision"
    cover = [[0]*columns for _ in range(rows)]
    cells = []
    for rectangle in rectangles:
        r = rectangle["rect"]
        xi = [min(range(len(xs)),key=lambda i:abs(xs[i]-r[k])) for k in (0,2)]
        yi = [min(range(len(ys)),key=lambda i:abs(ys[i]-r[k])) for k in (1,3)]
        if xi[0] >= xi[1] or yi[0] >= yi[1]:
            return None,"collapsed_cell"
        for row in range(*yi):
            for column in range(*xi):
                cover[row][column] += 1
        cells.append({"row":yi[0],"column":xi[0],"row_span":yi[1]-yi[0],"column_span":xi[1]-xi[0],
            "bbox":box((xs[xi[0]],ys[yi[0]],xs[xi[1]],ys[yi[1]])),
            "source_rectangles":[deepcopy(rectangle)],"native_words":[],"native_text":"",
            "image_intersections":[],"vector_intersections":[],"empty_text_certified":False})
    if any(count != 1 for row in cover for count in row):
        return None,"gap_or_overlapping_paint_cells"
    return {"row_count":rows,"column_count":columns,"bbox":box((xs[0],ys[0],xs[-1],ys[-1])),
        "x_boundaries":xs,"y_boundaries":ys,"cells":sorted(cells,key=lambda c:(c["row"],c["column"])),
        "snapped_grid_exact_once":True,"maximum_coordinate_adjustment_points":max(
            [abs(x-center) for groups,centers in ((xgroups,xs),(ygroups,ys)) for group,center in zip(groups,centers) for x in group]),
        "coordinate_snapping_changes_original_geometry":any(len(set(g))>1 for g in xgroups+ygroups),
        "table_semantics_certified":False,"native_text_complete_certified":False,"empty_cells_certified":False},None


def analyze_page(page):
    """Read atomic fill rectangles and exact native word spelling from one page."""
    drawings = page.get_drawings()
    rectangles, other_vectors = [],[]
    for index,drawing in enumerate(drawings):
        items = drawing.get("items",[])
        pure = bool(items) and all(item[0] == "re" for item in items)
        accepted = pure and drawing.get("fill") is not None and drawing.get("fill_opacity",0) >= .99 and not drawing.get("even_odd")
        if accepted:
            for item_index,item in enumerate(items):
                rect = tuple(map(float,item[1]))
                if not valid(rect) or fitz.Rect(rect).get_area() < LIMITS["minimum_rectangle_area"]:
                    continue
                if min(rect[2]-rect[0],rect[3]-rect[1]) < LIMITS["minimum_edge_points"]:
                    continue
                if not page.rect.contains(fitz.Rect(rect)):
                    continue
                rectangles.append({"rect":list(rect),"drawing_index":index,"item_index":item_index,
                    "paint_sequence_number":drawing.get("seqno"),"fill":list(drawing["fill"]),
                    "fill_opacity":drawing.get("fill_opacity"),"rectangle_orientation":item[2]})
        else:
            rect = tuple(drawing["rect"])
            if valid(rect):
                other_vectors.append({"drawing_index":index,"paint_sequence_number":drawing.get("seqno"),
                    "bbox":box(rect),"primitive_types":sorted({item[0] for item in items}),
                    "identity":"unclassified_source_vector","may_be_text_or_border":True})
    result = {"actual_pdf_page_number":page.number+1,"version":VERSION,"limits":deepcopy(LIMITS),
        "atomic_rectangle_count":len(rectangles),"candidates":[],"rejections":[],
        "fidelity_certified":False,"human_reviewed":False}
    if len(rectangles) > LIMITS["max_rectangles_per_page"]:
        result["status"] = "rectangle_limit_exceeded"
        return result
    words = page.get_text("words",sort=False)
    images = [{"image_number":i,"bbox":box(image["bbox"])} for i,image in enumerate(page.get_image_info()) if valid(image["bbox"])]
    for component in _components(rectangles):
        grid,reason = _grid(component)
        if grid is None:
            result["rejections"].append({"rectangle_count":len(component),"reason":reason,
                "drawing_indices":sorted({r["drawing_index"] for r in component})})
            continue
        grid["candidate_id"] = "PTG-"+digest(component)[:20]
        grid["unassigned_native_words"] = []
        for index,word in enumerate(words):
            x,y = (word[0]+word[2])/2,(word[1]+word[3])/2
            outer = grid["bbox"]
            if not (outer["x0"]<=x<=outer["x1"] and outer["y0"]<=y<=outer["y1"]):
                continue
            owners = [c for c in grid["cells"] if c["bbox"]["x0"] < x < c["bbox"]["x1"] and c["bbox"]["y0"] < y < c["bbox"]["y1"]]
            record = {"word_index":index,"text":word[4],"bbox":box(word[:4]),
                "native_block":word[5],"native_line":word[6],"native_word":word[7],
                "bbox_crosses_cell_boundary":False}
            if len(owners) != 1:
                grid["unassigned_native_words"].append(record)
                continue
            owner = owners[0];cellbox = fitz.Rect(tuple(owner["bbox"].values()))
            record["bbox_crosses_cell_boundary"] = not cellbox.contains(fitz.Rect(word[:4]))
            owner["native_words"].append(record)
        for c in grid["cells"]:
            groups = {}
            for word in sorted(c["native_words"],key=lambda w:(w["native_block"],w["native_line"],w["native_word"])):
                groups.setdefault((word["native_block"],word["native_line"]),[]).append(word["text"])
            c["native_text"] = "\n".join(" ".join(group) for group in groups.values())
            c["native_whitespace_reconstructed"] = True
            cb = tuple(c["bbox"].values())
            c["image_intersections"] = [deepcopy(x) for x in images if overlap(cb,tuple(x["bbox"].values())) > 0]
            c["vector_intersections"] = [deepcopy(x) for x in other_vectors if overlap(cb,tuple(x["bbox"].values())) > 0]
            c["unrepresented_source_visuals_possible"] = bool(c["image_intersections"] or c["vector_intersections"])
        grid["evidence_sha256"] = digest(grid)
        result["candidates"].append(grid)
    result["status"] = "measured_candidates" if result["candidates"] else "no_proven_tiling"
    return result


def analyze_pdf(path, pages=None):
    raw = Path(path).read_bytes()
    with fitz.open(stream=raw,filetype="pdf") as pdf:
        selected = list(range(1,len(pdf)+1)) if pages is None else list(pages)
        if not selected or len(set(selected)) != len(selected) or any(type(n) is not int or n<1 or n>len(pdf) for n in selected):
            raise ValueError("Choose distinct actual PDF page numbers within the document")
        report = {"version":VERSION,"source_pdf_sha256":hashlib.sha256(raw).hexdigest(),
            "total_pdf_pages":len(pdf),"actual_pdf_pages":selected,"limits":deepcopy(LIMITS),
            "human_reviewed":False,"fidelity_certified":False,"output_text_changed":False,
            "limitations":"Exact once coverage is proved only on the bounded snapped rectangle tiling. Native words may be incomplete or wrong; vector/image content stays unresolved. A mathematical tiling does not certify table semantics or an empty cell.",
            "pages":[analyze_page(pdf[n-1]) for n in selected]}
    report["evidence_sha256"] = digest(report)
    return report


def verify_against_pdf(report, path):
    """Regenerate all evidence from the hashed source; reject edits or substitution."""
    if not isinstance(report,dict) or report.get("version") != VERSION:
        return False
    try:
        return report == analyze_pdf(path,report["actual_pdf_pages"])
    except (KeyError,TypeError,ValueError,RuntimeError):
        return False


def source_cell_receipt(report, actual_pdf_page_number, candidate_id, row, column):
    """Return native-text-free proof for one whole, original painted source cell.

    The rendering bbox is the original atomic rectangle, not an expanded,
    snapped, glyph-adjusted, manually tuned or expected-answer-derived crop.
    """
    if any(type(x) is not int for x in (actual_pdf_page_number,row,column)):
        raise ValueError("Measured page, row and column must be integers")
    pages=[p for p in report["pages"] if p["actual_pdf_page_number"]==actual_pdf_page_number]
    candidates=[c for p in pages for c in p["candidates"] if c["candidate_id"]==candidate_id]
    cells=[c for grid in candidates for c in grid["cells"] if (c["row"],c["column"])==(row,column)]
    if len(candidates)!=1 or len(cells)!=1 or len(cells[0]["source_rectangles"])!=1:
        raise ValueError("Choose exactly one measured physical source cell")
    grid,cell=candidates[0],cells[0]
    receipt={"version":"whole-source-painted-cell-proof-v1","source_grid_version":VERSION,
        "source_pdf_sha256":report["source_pdf_sha256"],"source_grid_report_sha256":report["evidence_sha256"],
        "source_grid_actual_pdf_pages":report["actual_pdf_pages"],"actual_pdf_page_number":actual_pdf_page_number,
        "candidate_id":candidate_id,"candidate_evidence_sha256":grid["evidence_sha256"],
        "cell_id":f"{candidate_id}:R{row:03d}:C{column:03d}","row":row,"column":column,
        "row_span":cell["row_span"],"column_span":cell["column_span"],
        "bbox":box(cell["source_rectangles"][0]["rect"]),"snapped_grid_bbox":cell["bbox"],
        "source_rectangles":deepcopy(cell["source_rectangles"]),
        "image_intersections":deepcopy(cell["image_intersections"]),
        "vector_intersections":deepcopy(cell["vector_intersections"]),
        "basis":"One whole original filled rectangle within a measured exact-once snapped tiling",
        "contains_all_nearby_glyphs_certified":False,"text_complete_certified":False,
        "human_reviewed":False,"fidelity_certified":False,"expected_text_supplied":False}
    receipt["proof_sha256"]=digest(receipt)
    return receipt


def verify_cell_receipt_against_pdf(receipt,path):
    """Recompute frozen source geometry, not merely a supplied receipt checksum."""
    if not isinstance(receipt,dict) or receipt.get("version")!="whole-source-painted-cell-proof-v1":
        return False
    try:
        report=analyze_pdf(path,receipt["source_grid_actual_pdf_pages"])
        expected=source_cell_receipt(report,receipt["actual_pdf_page_number"],receipt["candidate_id"],receipt["row"],receipt["column"])
        return receipt==expected
    except (KeyError,TypeError,ValueError,RuntimeError):
        return False


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf",type=Path)
    parser.add_argument("--pages",type=int,nargs="+")
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    report=analyze_pdf(args.pdf,args.pages)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n")
    print(json.dumps({"source_pdf_sha256":report["source_pdf_sha256"],"pages":[{"page":p["actual_pdf_page_number"],"candidates":[[c["row_count"],c["column_count"]] for c in p["candidates"]]} for p in report["pages"]]}))


def refine_table_candidates(pdf_page, prepared):
    """Supply exact painted-cell geometry only for an existing detector table.

    A contiguous painted tiling is a geometry proof, never a text-completeness
    certificate. Detector prose panels without a tiling remain unresolved.
    Historical preparations are never changed in place by this pure function.
    """
    from copy import deepcopy
    result=deepcopy(prepared)
    report=analyze_page(pdf_page)
    result['painted_table_geometry']={'version':VERSION,'report':report,
        'text_complete_certified':False,'table_semantics_certified':False}
    for table in result.get('table_detection_candidates',[]):
        if table.get('structure_supplied'):continue
        outer=fitz.Rect(tuple(table['bbox'][k] for k in ('x0','y0','x1','y1')))
        matches=[]
        for candidate in report['candidates']:
            bounds=fitz.Rect(tuple(candidate['bbox'][k] for k in ('x0','y0','x1','y1')))
            overlap=(outer & bounds).get_area()/max(outer.get_area(),bounds.get_area(),1)
            if overlap>=.95 and candidate['snapped_grid_exact_once'] and not candidate['unassigned_native_words']:
                matches.append(candidate)
        if len(matches)!=1:continue
        candidate=matches[0]
        rows=[[None for _ in range(candidate['column_count'])] for _ in range(candidate['row_count'])]
        cell_boxes=[None]*(candidate['row_count']*candidate['column_count'])
        for cell in candidate['cells']:
            rows[cell['row']][cell['column']]=' '.join(w['text'] for w in cell['native_words'])
            cell_boxes[cell['row']*candidate['column_count']+cell['column']]=deepcopy(cell['bbox'])
        table['original_detector_grid']=deepcopy(table)
        table.update(row_count=candidate['row_count'],column_count=candidate['column_count'],
            structure_supplied=True,rows=rows,cell_boxes=cell_boxes,confidence='source_painted_geometry',cells=[{'row':c['row'],'column':c['column'],'row_span':c['row_span'],
                'column_span':c['column_span'],'text':' '.join(w['text'] for w in c['native_words']),
                'bbox':deepcopy(c['bbox']),'uncertainty_notes':['Native wording only; source pixels remain required for outlined or image text']}
                for c in candidate['cells']],source_grid_candidate_id=candidate['candidate_id'],
            source_grid_evidence_sha256=candidate['evidence_sha256'],
            source_grid_basis='Exact-once painted source-cell tiling plus existing native table detector; no text completeness claim',
            uncertainty_notes=['Painted cell geometry established; literal cell wording still requires source inspection'])
    result['table_hints']=[{k:deepcopy(v) for k,v in t.items() if k!='original_detector_grid'}
        for t in result.get('table_detection_candidates',[]) if t.get('structure_supplied')]
    return result
