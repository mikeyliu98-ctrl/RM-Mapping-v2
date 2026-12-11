"""Reproducible batch entry point for whole-PDF content extraction."""

import argparse
import json
import os
from pathlib import Path

from .catalog import load_catalog, refresh_catalog, unknown_model
from .config import (ModelParameters, PreparationConfiguration,
    DEFAULT_MODEL_ID, DEFAULT_EXTRACTION_EFFORT, DEFAULT_AUDIT_EFFORT, DEFAULT_PREPARATION_WORKERS,
    DEFAULT_AUDIT_TIMEOUT_SECONDS, DEFAULT_AUDIT_ATTEMPTS)
from .evaluation import load_reference
from .export import save_exports
from .runner import create_client, run_benchmark, summary_rows
from .delivery import AUTOMATIC


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path, nargs="?")
    parser.add_argument("--models", nargs="+", default=[DEFAULT_MODEL_ID])
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--verify-pricing", action="store_true")
    parser.add_argument("--reasoning-efforts", nargs="+", help="One effort per model entry; default low; use default to omit the setting")
    parser.add_argument("--input-mode", choices=["hybrid", "page_images", "native_ocr", "original_pdf"], default="hybrid")
    parser.add_argument("--image-detail", choices=["high", "low", "auto"], default="high")
    parser.add_argument("--max-output-tokens", type=int, default=32000)
    parser.add_argument("--timeout", type=float, default=600)
    parser.add_argument("--attempts", type=int, default=2)
    parser.add_argument("--temperature", type=float)
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--ocr-language", default="eng")
    parser.add_argument("--no-ocr", action="store_true")
    parser.add_argument("--ocr-tessdata", help="Language-data folder; defaults to bundled English data or PyMuPDF discovery")
    parser.add_argument("--no-detail-crops", action="store_true")
    parser.add_argument("--detail-dpi", type=int, default=300)
    parser.add_argument("--max-detail-crops", type=int, default=8)
    parser.add_argument("--no-visual-ocr", action="store_true", help="Disable bounded visual-region occurrence checks")
    parser.add_argument("--visual-ocr-dpi", type=int, default=400)
    parser.add_argument("--max-visual-regions", type=int, default=12)
    parser.add_argument("--estimate-chart-values", action="store_true")
    parser.add_argument("--visual-content-policy", choices=["text_and_chart_tables", "all_content"],
        default="text_and_chart_tables", help="Default: pictures with a complete sentence and chart data; no picture captions")
    parser.add_argument("--content-rules-version", type=int, choices=[1, 2, 3, 4, 5], default=5,
        help="Instruction profile: 5 adds autonomous layout decisions to useful picture text and chart data; 1/2/3/4 preserve historical profiles")
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--preparation-workers", type=int, choices=range(1, 11), default=DEFAULT_PREPARATION_WORKERS,
        metavar="1..10", help="Local PDF preparation processes; default 10")
    parser.add_argument("--no-native-text-priority", action="store_true", help="Disable native-source omission recovery for comparison experiments")
    parser.add_argument("--page-workers", type=int, choices=range(1, 101), default=100,
        metavar="1..100", help="Maximum simultaneous extraction page requests across all models/passes; default 100")
    parser.add_argument("--two-pass", action="store_true", help="Two independent identical passes, source verification, Python assembly")
    parser.add_argument("--efficient", action="store_true", help="Native-first extraction, one model pass, targeted audits, selective images and shared-prefix caching")
    parser.add_argument("--verification-model", default=DEFAULT_MODEL_ID, help="Verifier model; default gpt-6-luna")
    parser.add_argument("--verification-effort", default=DEFAULT_AUDIT_EFFORT)
    parser.add_argument("--verification-timeout", type=float, default=DEFAULT_AUDIT_TIMEOUT_SECONDS,
        help="Per-request audit timeout in seconds; default 180, independent of extraction timeout")
    parser.add_argument("--verification-attempts", type=int, default=DEFAULT_AUDIT_ATTEMPTS,
        help="Audit attempts for retryable errors; default 1. Timed-out audit requests are not repeated")
    parser.add_argument("--verification-rounds", type=int, choices=[1, 2, 3], default=1)
    parser.add_argument("--verification-workers", type=int, choices=range(1, 101), default=100,
        metavar="1..100", help="Independent page verification calls in flight; default 100")
    parser.add_argument("--no-auto-verify", action="store_true", help="Deliver available extraction without additional audit calls")
    parser.add_argument("--output-root", type=Path)
    args = parser.parse_args()
    if args.two_pass and args.efficient:
        parser.error("Choose --efficient or --two-pass")
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if not key:
        parser.error("Set OPENAI_API_KEY in the environment")
    catalog = load_catalog()
    if args.refresh or args.verify_pricing:
        client = create_client(key, ModelParameters(timeout_seconds=30))
        try:
            catalog = refresh_catalog(client, verify_pricing=args.verify_pricing)
        finally:
            client.close()
        print(json.dumps({"models": [e["model_id"] for e in catalog["models"]], "errors": catalog.get("errors", [])}))
    if args.pdf is None:
        if args.refresh or args.verify_pricing:
            return 2 if catalog.get("cached") else 0
        parser.error("Supply a PDF or use --refresh")
    if not args.models:
        parser.error("Select at least one model with --models")
    efforts = args.reasoning_efforts or [DEFAULT_EXTRACTION_EFFORT]*len(args.models)
    if len(efforts) != len(args.models):
        parser.error("Supply one reasoning effort per model entry")
    by_id = {e["model_id"]: e for e in catalog["models"]}
    entries = [{**by_id.get(model_id, unknown_model(model_id)), "case_id": f"C{i:04d}"}
        for i, model_id in enumerate(args.models, 1)]
    parameters = {e["case_id"]: ModelParameters(reasoning_effort=None if effort == "default" else effort,
        temperature=args.temperature, max_output_tokens=args.max_output_tokens, timeout_seconds=args.timeout,
        attempts=args.attempts, max_split_depth=0) for e, effort in zip(entries, efforts)}
    reference = load_reference(args.reference.read_bytes(), args.reference.name) if args.reference else None
    extra = {"output_root": args.output_root} if args.output_root else {}
    common = dict(pdf_bytes=args.pdf.read_bytes(), filename=args.pdf.name,
        api_key=key, reference=reference, pricing_snapshot=catalog,
        pdf_configuration=PreparationConfiguration(content_rules_version=args.content_rules_version,
            preparation_workers=args.preparation_workers,
            visual_content_policy=args.visual_content_policy,
            input_mode=args.input_mode, image_detail=args.image_detail,
            ocr=not args.no_ocr, ocr_language=args.ocr_language, ocr_tessdata=args.ocr_tessdata,
            send_detail_crops=not args.no_detail_crops, detail_dpi=args.detail_dpi, max_detail_crops=args.max_detail_crops,
            visual_ocr=not args.no_ocr and not args.no_visual_ocr, visual_ocr_dpi=args.visual_ocr_dpi,
            max_visual_regions=args.max_visual_regions,
            estimate_chart_values=args.estimate_chart_values),
        max_workers=args.workers, page_workers=args.page_workers,
        progress=lambda e: print(e["message"], flush=True), **extra)
    if args.two_pass or args.efficient:
        if len(entries) != 1:
            parser.error("This extraction workflow requires exactly one primary model")
        from .two_pass import run_two_pass, save_workflow
        verifier_id = args.verification_model or entries[0]["model_id"]
        verifier = by_id.get(verifier_id, unknown_model(verifier_id))
        verifier_params = ModelParameters(reasoning_effort=None if args.verification_effort == "default" else args.verification_effort,
            max_output_tokens=args.max_output_tokens, timeout_seconds=args.verification_timeout, attempts=args.verification_attempts)
        if args.efficient:
            from .efficient import run_efficient
            run = run_efficient(entry=entries[0], parameters=parameters[entries[0]["case_id"]],
                native_text_priority=not args.no_native_text_priority,
                verification_entry=verifier, verification_parameters=verifier_params,
                verification_workers=args.verification_workers, auto_verify=not args.no_auto_verify, **common)
        else:
            run = run_two_pass(entry=entries[0], parameters=parameters[entries[0]["case_id"]],
                acceptance_policy="text_completeness_v1",
                delivery_policy=AUTOMATIC,
                native_text_priority=not args.no_native_text_priority,
                verification_entry=verifier, verification_parameters=verifier_params,
                max_verification_rounds=args.verification_rounds, verification_workers=args.verification_workers,
                auto_verify=not args.no_auto_verify, **common)
        exports = save_workflow(run) if "workflow" in run else save_exports(run)
    else:
        run = run_benchmark(entries=entries, parameters=parameters, **common)
        exports = save_exports(run)
    print(json.dumps({"status": run["status"], "summary": summary_rows(run),
        "exports": {k: str(p) for k, p in exports.items()}}, indent=2))
    return 0 if (run.get("workflow", {}).get("status", run["status"]) in
        {"accepted", "completed", "completed_with_warnings"}) else 2


if __name__ == "__main__":
    raise SystemExit(main())
