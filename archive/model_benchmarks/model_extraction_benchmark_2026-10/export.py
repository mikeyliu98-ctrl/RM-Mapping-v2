"""Benchmark workbook export using the project's existing XlsxWriter dependency."""

import io
import json
import re

import xlsxwriter

from .runner import summary_rows
from .cases import case_identity


def cell_value(value):
    if isinstance(value, (list, dict)):
        return json.dumps(value, ensure_ascii=False)
    return value


def workbook_bytes(run):
    stream = io.BytesIO()
    workbook = xlsxwriter.Workbook(stream, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False})
    header = workbook.add_format({"bold": True, "font_color": "white", "bg_color": "#075778", "text_wrap": True, "valign": "top"})
    text_format = workbook.add_format({"text_wrap": True, "valign": "top"})
    number_format = workbook.add_format({"num_format": "0.000000", "valign": "top"})
    percentage_format = workbook.add_format({"num_format": "0.0%", "valign": "top"})

    def sheet(name, rows, empty_headers=("Status",)):
        worksheet = workbook.add_worksheet(name)
        keys = list(dict.fromkeys(k for row in rows for k in row)) or list(empty_headers)
        worksheet.write_row(0, 0, keys, header)
        worksheet.set_row(0, 34)
        for index, key in enumerate(keys):
            long = any(marker in key.lower() for marker in ("quote", "notes", "message", "explanation", "json", "policy_action", "target_description"))
            worksheet.set_column(index, index, 54 if long else max(18, min(len(key) + 3, 32)))
        for row_number, row in enumerate(rows, 1):
            for column, key in enumerate(keys):
                value = cell_value(row.get(key))
                if isinstance(value, str) and len(value) > 32700:
                    # Continue in adjacent labelled rows without silently dropping data.
                    value = value[:32600] + " [Full value retained in run.json]"
                fmt = percentage_format if key.lower() in {"precision", "recall", "f1", "page accuracy", "field completeness", "completeness", "similarity"} else (number_format if isinstance(value, float) else text_format)
                worksheet.write(row_number, column, value, fmt)
            worksheet.set_row(row_number, 54 if name.startswith("Extract ") else 32)
        if rows:
            worksheet.autofilter(0, 0, len(rows), len(keys) - 1)
        worksheet.freeze_panes(1, 1)
        worksheet.hide_gridlines(2)
        return worksheet

    summary = sheet("Benchmark Summary", summary_rows(run), ("Model", "Status", "Records Extracted"))
    summary.set_landscape()
    model_configuration = [{"run_id": run["run_id"], "case_id": case_identity(model), "model_id": model["model_id"], "model_name": model["model_name"],
        "timestamp": model["timestamp"], "benchmark_version": run["benchmark_version"],
        "extraction_sop_version": run["extraction_sop_version"], "methodology_version": run["methodology_version"],
        "code_sha256": run["code"]["sha256"], "parameters_json": model["configuration"]["parameters"],
        "pricing_snapshot_json": model["configuration"]["catalog"].get("pricing"),
        "prompt_hashes": {k: v["sha256"] for k, v in run["prompt_snapshots"].items()},
        "pdf_configuration": run.get("pdf_processing", {}).get("configuration"),
        "reference_sha256": (run.get("reference") or {}).get("sha256"),
        "match_threshold": run["evaluation_configuration"]["match_threshold"]} for model in run["models"]]
    sheet("Model Configuration", model_configuration, ("run_id", "model_id", "parameters_json"))
    usage_rows = []
    for model in run["models"]:
        identity = {"case_id": case_identity(model), "model_id": model["model_id"],
            "reasoning_effort": model["configuration"]["parameters"].get("reasoning_effort") or "API default"}
        usage_rows.append({**identity, "row_type": "Total", **model["tokens"], **model["cost"], "duration_seconds": model["duration_seconds"]})
        for call in model["calls"]:
            usage_rows.append({**identity, "row_type": "API attempt", "call_id": call["call_id"],
                "stage": call["stage"], "timestamp": call["timestamp"], "status": call["status"],
                "model_id_returned": call.get("model_id_returned"), "page_ids": call["page_ids"],
                "input_sha256": call["input_sha256"], "duration_seconds": call["duration_seconds"], **(call.get("usage") or {})})
    sheet("Cost & Token Usage", usage_rows, ("model_id", "row_type", "status"))
    sheet("PDF Processing Diagnostics", run.get("pdf_processing", {}).get("pages", []), ("pdf_page_number", "ocr_status", "multi_column"))
    evaluation_rows = []
    errors = list(run.get("errors", []))
    for index, model in enumerate(run["models"], 1):
        identity = {"case_id": case_identity(model), "model_id": model["model_id"],
            "reasoning_effort": model["configuration"]["parameters"].get("reasoning_effort") or "API default"}
        effort = model["configuration"]["parameters"].get("reasoning_effort") or "default"
        name = re.sub(r"[\[\]:*?/\\]", "_", f"Extract {index} {effort} {model['model_id']}")[:31]
        sheet(name, model["records"], ("record_id", "record_type", "evidence_quote", "pdf_page_numbers"))
        evaluation = model["evaluation"]
        evaluation_rows.append({**identity, "row_type": "Metrics", **evaluation["metrics"]})
        for collection, label in (("reviews", "Human review"), ("field_completeness", "Field completeness"), ("field_agreement", "Field agreement")):
            evaluation_rows.extend({**identity, "row_type": label, **row} for row in evaluation.get(collection, []))
        errors.extend(model["errors"])
    sheet("Evaluation Results", evaluation_rows, ("model_id", "review_status", "review_notes"))
    sheet("Error Log", errors, ("model_id", "category", "message"))
    workbook.set_properties({"title": "FAO model extraction benchmark", "comments": f"Run {run['run_id']}; estimates and automatic reference agreement; full provenance in run.json"})
    workbook.close()
    return stream.getvalue()


def save_exports(run):
    from pathlib import Path
    from .storage import atomic_json
    directory = Path(run["directory"])
    workbook_path = directory / "benchmark.xlsx"
    data = workbook_bytes(run)
    temporary = directory / ".benchmark.xlsx.tmp"
    temporary.write_bytes(data)
    temporary.replace(workbook_path)
    atomic_json(directory / "run.json", run)
    return workbook_path, directory / "run.json"
