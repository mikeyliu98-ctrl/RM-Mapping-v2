"""Optional batch interface for reproducible benchmark experiments."""

import argparse
import json
import os
from pathlib import Path

from .catalog import load_catalog, refresh_catalog, unknown_model
from .config import ModelParameters, PDFConfiguration
from .evaluation import load_reference
from .export import save_exports
from .runner import create_client, run_benchmark, summary_rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path, nargs="?")
    parser.add_argument("--models", nargs="+", help="Exact account-enabled API model IDs")
    parser.add_argument("--country", default="")
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--reasoning-effort")
    parser.add_argument("--reasoning-efforts", nargs="+", help="One effort per model entry; use default for API defaults. Model IDs may repeat.")
    parser.add_argument("--temperature", type=float)
    parser.add_argument("--ocr-language", default="eng")
    parser.add_argument("--no-ocr", action="store_true")
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        parser.error("Set OPENAI_API_KEY in your environment.")
    catalog = load_catalog()
    if args.refresh:
        client = create_client(api_key, ModelParameters(timeout_seconds=30))
        try:
            catalog = refresh_catalog(client)
        finally:
            client.close()
        print(json.dumps({"models": [model["model_id"] for model in catalog["models"]], "refreshed_at": catalog["refreshed_at"], "errors": catalog["errors"]}, indent=2))
    if args.pdf is None:
        if args.refresh:
            return 0 if not catalog.get("cached") else 2
        parser.error("Supply a PDF or use --refresh.")
    if not args.models:
        parser.error("Select at least one exact model ID with --models.")
    if args.reasoning_efforts and args.reasoning_effort:
        parser.error("Use --reasoning-effort or --reasoning-efforts, not both.")
    if args.reasoning_efforts and len(args.reasoning_efforts) != len(args.models):
        parser.error("Supply one reasoning effort per model entry.")
    by_id = {m["model_id"]: m for m in catalog["models"]}
    entries = [{**by_id.get(model_id, unknown_model(model_id)), "case_id": f"C{index:04d}"} for index, model_id in enumerate(args.models, 1)]
    efforts = args.reasoning_efforts or [args.reasoning_effort] * len(entries)
    parameters = {entry["case_id"]: ModelParameters(reasoning_effort=None if effort == "default" else effort,
        temperature=args.temperature) for entry, effort in zip(entries, efforts)}
    reference = load_reference(args.reference.read_bytes(), args.reference.name) if args.reference else None
    run = run_benchmark(pdf_bytes=args.pdf.read_bytes(), filename=args.pdf.name, country=args.country,
        entries=entries, api_key=api_key, parameters=parameters, reference=reference,
        pdf_configuration=PDFConfiguration(ocr=not args.no_ocr, ocr_language=args.ocr_language), max_workers=args.workers,
        progress=lambda event: print(f"{event['case_id']} · {event['model_id']}: {event['status']} · {event['message']}", flush=True))
    workbook, output = save_exports(run)
    print(json.dumps({"run_id": run["run_id"], "status": run["status"], "summary": summary_rows(run),
        "excel": str(workbook), "json": str(output)}, indent=2))
    return 0 if run["status"] == "completed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
