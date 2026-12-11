"""Authoritative JSON, readable Markdown, and the existing XlsxWriter export pattern."""

import html
import io
import json
from pathlib import Path
import zipfile

import xlsxwriter

from .evaluation import block_text
from .runner import case_label, summary_rows
from .storage import atomic_json


def markdown_document(document):
    parts = [f"# {document['filename']}", "", f"Schema: {document['schema_version']}",
        "JSON is the authoritative structured output. Source images are relative to the run directory.", ""]
    for page in sorted(document["pages"], key=lambda p: p["pdf_page_number"]):
        label = f" · Printed label: {page['printed_page_label']}" if page["printed_page_label"] is not None else ""
        parts.extend([f"## PDF page {page['pdf_page_number']}{label}", "", f"Status: {page['status']}", ""])
        for block in sorted(page["blocks"], key=lambda b: b["reading_order"]):
            parts.append(f"<!-- {block['block_id']} · {block['block_type']} · {block['extraction_method']} -->")
            if block["table"]:
                table = block["table"]
                cells = {(c["row"], c["column"]): c for c in table["cells"]}
                covered = set()
                parts.append("<table>")
                for row in range(table["row_count"]):
                    parts.append("<tr>")
                    for col in range(table["column_count"]):
                        if (row, col) in covered:
                            continue
                        cell = cells.get((row, col))
                        if cell is None:
                            parts.append("<td>[cell unavailable]</td>")
                            continue
                        tag = "th" if cell["is_header"] else "td"
                        attrs = f' rowspan="{cell["row_span"]}" colspan="{cell["column_span"]}"'
                        parts.append(f"<{tag}{attrs}>{html.escape(cell['text']).replace(chr(10), '<br>')}</{tag}>")
                        covered.update((r, c) for r in range(row, row+cell["row_span"])
                            for c in range(col, col+cell["column_span"]))
                    parts.append("</tr>")
                parts.append("</table>")
                if block["text"]:
                    parts.append(block["text"])
            elif block["block_type"] in {"title", "heading"}:
                level = max(3, min(6, (block["heading_level"] or 1)+2))
                parts.append("#"*level + " " + block["text"])
            else:
                parts.append(block_text(block))
            if block["source_image_ref"]:
                parts.append(f"![Source for {block['block_id']}]({block['source_image_ref']})")
            if block["visual_extraction_notes"]:
                parts.append("Visual extraction notes: " + block["visual_extraction_notes"])
            for estimate in block["estimated_chart_values"]:
                parts.append("Chart value estimate (separate from transcription): " + estimate)
            for note in block["uncertainty_notes"]:
                parts.append("Uncertainty: " + note)
            if block["table"]:
                for cell in block["table"]["cells"]:
                    parts.extend(f"Cell ({cell['row']}, {cell['column']}) uncertainty: {n}" for n in cell["uncertainty_notes"])
                parts.extend("Table uncertainty: " + n for n in block["table"]["uncertainty_notes"])
            parts.append("")
        parts.extend("Page uncertainty: " + n for n in page["uncertainty_notes"])
        parts.append("")
    return "\n".join(parts)


def workbook_bytes(run):
    stream = io.BytesIO()
    workbook = xlsxwriter.Workbook(stream, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False})
    header = workbook.add_format({"bold": True, "font_color": "white", "bg_color": "#075778",
        "text_wrap": True, "valign": "top", "font_name": "Arial", "font_size": 10})
    body = workbook.add_format({"text_wrap": True, "valign": "top", "font_name": "Arial", "font_size": 10})
    decimal = workbook.add_format({"num_format": "0.000000", "valign": "top", "font_name": "Arial", "font_size": 10})
    sheets = {}

    def sheet(name, rows, headers=("Status",)):
        ws = workbook.add_worksheet(name)
        sheets[name] = ws
        keys = list(dict.fromkeys(k for row in rows for k in row)) or list(headers)
        ws.write_row(0, 0, keys, header)
        ws.set_row(0, 48)
        for col, key in enumerate(keys):
            wide = any(s in key.lower() for s in ("text", "notes", "message", "json", "configuration", "snapshot"))
            ws.set_column(col, col, 65 if wide else max(18, min(len(key)+3, 32)))
        for row_index, row in enumerate(rows, 1):
            for col, key in enumerate(keys):
                value = row.get(key)
                if isinstance(value, (dict, list)):
                    value = json.dumps(value, ensure_ascii=False)
                if isinstance(value, str) and len(value) > 32000:
                    value = value[:31800] + " [Full value retained in authoritative JSON]"
                ws.write(row_index, col, value, decimal if isinstance(value, float) else body)
            ws.set_row(row_index, 60)
        if rows:
            ws.autofilter(0, 0, len(rows), len(keys)-1)
        ws.freeze_panes(1, 1)
        ws.hide_gridlines(2)
        return ws

    sheet("Comparison", summary_rows(run), ("Case", "Status", "PDF pages"))
    page_rows, block_rows, cell_rows, usage_rows, reviews, errors = [], [], [], [], [], list(run.get("errors", []))
    audit_rows, recovery_rows = [], []
    for model in run["models"]:
        identity = {"case_id": model["case_id"], "model_id": model["model_id"]}
        for page in model["document"]["pages"]:
            page_rows.append({**identity, **{k: v for k, v in page.items() if k != "blocks"},
                "source_image": next((i["ref"] for p in run.get("pdf_processing", {}).get("pages", [])
                    if p["pdf_page_number"] == page["pdf_page_number"] for i in p["source_images"] if i["kind"] == "page"), None)})
            for block in page["blocks"]:
                block_rows.append({**identity, **{k: v for k, v in block.items() if k != "table"}})
                if block["table"]:
                    cell_rows.extend({**identity, "block_id": block["block_id"], "pdf_page_number": page["pdf_page_number"],
                        "table_rows": block["table"]["row_count"], "table_columns": block["table"]["column_count"], **c}
                        for c in block["table"]["cells"])
        usage_rows.append({**identity, "row_type": "Total", **model["tokens"], **model["cost"]})
        usage_rows.extend({**identity, "row_type": "Attempt", **{k: v for k, v in c.items()
            if k not in {"response", "parsed_response", "output_text"}}} for c in model["calls"])
        if "raw_evaluation" in model:
            reviews.extend({**identity, "row_type": "Raw successful response agreement", **row} for row in model["raw_evaluation"]["pages"])
        reviews.extend({**identity, "row_type": "Delivered content agreement", **row} for row in model["evaluation"]["pages"])
        reviews.extend({**identity, "row_type": "Human page review", **row} for row in model["evaluation"]["human_reviews"])
        errors.extend(model["errors"])
        audit_rows.extend({**identity, **row} for row in model.get("source_audit", {}).get("pages", []))
        recovery_rows.extend({**identity, **row} for row in model.get("recoveries", []))
    sheet("Pages", page_rows, ("case_id", "pdf_page_number", "status"))
    sheet("Content blocks", block_rows, ("case_id", "block_id", "text"))
    sheet("Table cells", cell_rows, ("case_id", "block_id", "row", "column", "text"))
    sheet("Usage and costs", usage_rows, ("case_id", "api_calls"))
    sheet("Evaluation and review", reviews, ("case_id", "pdf_page_number", "review_notes"))
    sheet("PDF diagnostics", run.get("pdf_processing", {}).get("pages", []), ("pdf_page_number", "ocr_status"))
    sheet("Source checks", audit_rows, ("case_id", "pdf_page_number", "requires_review", "flags"))
    sheet("Partial recovery", recovery_rows, ("case_id", "pdf_page_number", "call_id"))
    sheet("Errors", errors, ("case_id", "category", "message"))
    sheet("Configuration", [{"case": case_label(m), "pdf_sha256": run["document"]["pdf_sha256"],
        "prompt_version": run["prompt"]["version"], "prompt_sha256": run["prompt"]["sha256"],
        "schema_version": run["schema"]["version"], "schema_sha256": run["schema"]["sha256"],
        "code_sha256": run["code"]["sha256"], "configuration_json": m["configuration"],
        "input_manifest_json": run.get("input_manifest"), "preparation_configuration_json": run["preparation_configuration"],
        "concurrency_json": run.get("concurrency"),
        "pricing_snapshot_json": run["pricing_snapshot"], "reference_sha256": (run.get("reference") or {}).get("sha256")}
        for m in run["models"]], ("case", "configuration_json"))
    # Review fields stay editable and cannot imply that automatic scores are human judgments.
    ws = sheets["Evaluation and review"]
    if reviews:
        keys = list(dict.fromkeys(k for row in reviews for k in row))
        for field in ("text_fidelity", "missing_content", "invented_content", "reading_order", "table_structure", "page_accuracy"):
            col = keys.index(field) if field in keys else None
            if col is not None:
                ws.data_validation(1, col, len(reviews), col, {"validate": "list", "source": ["Unreviewed", "Pass", "Fail", "Uncertain", "Not applicable"]})
    workbook.set_properties({"title": "PDF content extraction comparison", "comments":
        "JSON is authoritative. Model-reported completion and block counts do not prove completeness. "
        "Automatic disagreement requires review. Run " + run["run_id"]})
    workbook.close()
    return stream.getvalue()


def save_exports(run):
    directory = Path(run["directory"])
    atomic_json(directory / "run.json", run)
    markdown = [f"# PDF content extraction benchmark {run['run_id']}", ""]
    for model in run["models"]:
        atomic_json(directory / f"{model['case_id']}.json", model["document"])
        content = markdown_document(model["document"])
        (directory / f"{model['case_id']}.md").write_text(content, encoding="utf-8")
        markdown.extend([f"# {case_label(model)}", "", content, ""])
    (directory / "comparison.md").write_text("\n".join(markdown), encoding="utf-8")
    temporary = directory / ".comparison.xlsx.tmp"
    temporary.write_bytes(workbook_bytes(run))
    temporary.replace(directory / "comparison.xlsx")
    return {"json": directory / "run.json", "markdown": directory / "comparison.md", "excel": directory / "comparison.xlsx"}


def source_bundle_bytes(run):
    """Portable source image references for downloaded Markdown/JSON."""
    stream = io.BytesIO()
    directory = Path(run["directory"])
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted((directory / "pdf" / "images").glob("*.png")):
            archive.write(path, str(path.relative_to(directory)))
        for model in run["models"]:
            archive.writestr(f"{model['case_id']}.json", json.dumps(model["document"], ensure_ascii=False, indent=2))
            archive.writestr(f"{model['case_id']}.md", markdown_document(model["document"]))
    return stream.getvalue()
