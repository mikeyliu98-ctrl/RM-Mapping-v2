"""Concurrent whole-document workflows with frozen confirmation and checkpoints."""

from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from copy import deepcopy
from dataclasses import fields, replace
from pathlib import Path
from queue import Empty, Queue
import shutil
import time
import zipfile

import pymupdf as fitz
import xlsxwriter

from .config import ModelParameters, PreparationConfiguration, RUNS
from .execution import BatchResources, PDF_PROBE_LOCK
from .storage import atomic_json, code_snapshot, create_run_directory, digest, error_message, utc_now

MAX_DOCUMENTS = 200
VERSION = "pdf-content-batch-v1"
BATCHES = RUNS / "batches"
TERMINAL = {"completed", "completed_with_warnings", "completed_with_failures", "failed"}


def _parameters(snapshot):
    names = {field.name for field in fields(ModelParameters)}
    return ModelParameters(**{key: value for key, value in snapshot.items() if key in names})


def make_plan(documents, configuration):
    """Count pages locally. No API client, rendering or OCR is used here."""
    if not 1 <= len(documents) <= MAX_DOCUMENTS:
        raise ValueError("Upload between 1 and 200 PDF documents")
    config = deepcopy(configuration)
    workers = config.get("document_workers", MAX_DOCUMENTS)
    if type(workers) is not int or not 1 <= workers <= MAX_DOCUMENTS:
        raise ValueError("Concurrent documents must be between 1 and 200")
    for field in ("page_workers", "verification_workers"):
        if type(config[field]) is not int or not 1 <= config[field] <= 100:
            raise ValueError("Batch page request limits must be between 1 and 100")
    preparation = PreparationConfiguration.from_snapshot(config["pdf_configuration"])
    entries = config["entries"]
    efficient = config.get("workflow_mode") == "efficient-content-v1"
    if efficient:
        from .cost_optimization import OptimizationConfiguration, cache_parameters
        optimized = OptimizationConfiguration.from_snapshot(config["optimization"])
        preparation = replace(preparation, source_comparison_version=3)
        config["pdf_configuration"] = preparation.snapshot()
        if config["two_pass"]:
            raise ValueError("Efficient extraction and paired two-pass comparison are separate workflows")
        if config["verification_rounds"] != 1:
            raise ValueError("Efficient extraction uses one bounded audit round per flagged page")
        if optimized.selective_images:
            preparation = replace(preparation, image_selection_strategy="selective")
            config["pdf_configuration"] = preparation.snapshot()
        for entry in entries:
            case = entry["case_id"]
            config["parameters"][case] = cache_parameters(_parameters(config["parameters"][case]),
                entry["model_id"], optimized.shared_prefix_cache).snapshot()
        verifier = config["verification_entry"]
        config["verification_parameters"] = cache_parameters(_parameters(config["verification_parameters"]),
            verifier["model_id"], optimized.shared_prefix_cache).snapshot()
    if not entries or ((config["two_pass"] or efficient) and len(entries) != 1):
        raise ValueError("Choose model runs; two-pass extraction requires one primary model")
    if not 1 <= config["verification_rounds"] <= 3:
        raise ValueError("Verification rounds must be between 1 and 3")
    for params in config["parameters"].values():
        _parameters(params)
    _parameters(config["verification_parameters"])
    records = []
    for index, document in enumerate(documents, 1):
        data = document["pdf_bytes"]
        row = {"document_id": f"D{index:04d}", "filename": Path(document["filename"]).name,
            "pdf_sha256": digest(data), "bytes": len(data), "total_pdf_pages": 0,
            "preflight_error": None}
        try:
            if not data or len(data) > 100 * 1024 * 1024:
                raise ValueError("PDF size must be between 1 byte and 100 MB")
            if preparation.input_mode == "original_pdf" and len(data) >= 50 * 1024 * 1024:
                raise ValueError("Original PDF API input must be under 50 MB")
            with PDF_PROBE_LOCK, fitz.open(stream=data, filetype="pdf") as pdf:
                if pdf.needs_pass:
                    raise ValueError("Upload an unlocked PDF")
                row["total_pdf_pages"] = len(pdf)
            if not 0 < row["total_pdf_pages"] <= preparation.max_pdf_pages:
                raise ValueError(f"PDF must contain 1–{preparation.max_pdf_pages} pages")
        except Exception as exc:
            row["preflight_error"] = error_message(exc)
        records.append(row)
    plan = {"version": VERSION, "created_at": utc_now(), "code_sha256": code_snapshot()["sha256"],
        "documents": records, "configuration": config}
    plan["cost_preview"] = cost_preview(plan)
    plan["sha256"] = digest(plan)
    return plan


def cost_preview(plan):
    """Transparent scenarios using the frozen rates, never a promised bill/cap."""
    config = plan["configuration"]
    pages = sum(r["total_pdf_pages"] for r in plan["documents"] if not r["preflight_error"])
    stages = []
    for entry in config["entries"]:
        params = config["parameters"][entry["case_id"]]
        stages.append(("Extraction", entry, params, pages * (2 if config["two_pass"] else 1)))
    if (config["two_pass"] or config.get("workflow_mode") == "efficient-content-v1") and config["auto_verify"]:
        stages.append(("Audit", config["verification_entry"], config["verification_parameters"],
            pages * config["verification_rounds"]))
    scenarios, attempts = [], 0
    for stage, entry, params, requests in stages:
        pricing = entry.get("pricing", {})
        maximum = requests * params["attempts"]
        attempts += maximum
        rate = pricing.get("output")
        verified = (pricing.get("status") == "verified" and type(rate) in (int, float) and rate >= 0
            and not pricing.get("conditional_pricing") and pricing.get("currency", "USD") == "USD"
            and pricing.get("unit", "per_million_tokens") == "per_million_tokens")
        scenarios.append({"stage": stage, "model": entry["model_id"],
            "reasoning_effort": params.get("reasoning_effort") or "API default",
            "maximum_request_attempts": maximum, "max_output_tokens_per_request": params["max_output_tokens"],
            "output_only_scenario_usd": maximum * params["max_output_tokens"] * rate / 1e6 if verified else None,
            "pricing_status": pricing.get("status", "Unavailable / Not verified"),
            "pricing_snapshot_at": pricing.get("refreshed_at") or entry.get("refreshed_at"),
            "source_url": pricing.get("source_url")})
    return {"valid_documents": sum(not r["preflight_error"] for r in plan["documents"]),
        "invalid_documents": sum(bool(r["preflight_error"]) for r in plan["documents"]),
        "total_pdf_pages": pages, "maximum_request_attempts": attempts, "scenarios": scenarios,
        "basis": "Output-only scenario assumes every configured attempt uses its full output-token allowance. "
            "Input text, page images, crops and audit candidates cost extra. Audit may skip pages and retries may "
            "not occur. This is not a forecast, total-cost ceiling or spending limit. Frozen standard rates only."}


def confirm_plan(plan):
    return {"plan_sha256": plan["sha256"], "confirmed_at": utc_now(),
        "acknowledgement": "Confirmed potentially costly concurrent API processing"}


def _validate(plan, documents, confirmation):
    if plan.get("version") != VERSION or digest({k: v for k, v in plan.items() if k != "sha256"}) != plan.get("sha256"):
        raise ValueError("Batch plan changed; review and confirm a new plan")
    if not confirmation or confirmation.get("plan_sha256") != plan["sha256"] or not confirmation.get("confirmed_at"):
        raise ValueError("Confirm this batch's potential API costs before starting")
    if plan["code_sha256"] != code_snapshot()["sha256"]:
        raise ValueError("Code changed after confirmation; prepare a new batch plan")
    if len(documents) != len(plan["documents"]):
        raise ValueError("Uploaded documents changed after confirmation")
    for document, record in zip(documents, plan["documents"]):
        if digest(document["pdf_bytes"]) != record["pdf_sha256"] or Path(document["filename"]).name != record["filename"]:
            raise ValueError("Uploaded document changed after confirmation")


def _result_summary(run):
    from .progress_view import RunProgress
    from .runner import token_totals
    state = run.get("workflow", {})
    delivery = state.get("delivery", {})
    calls = [c for model in run.get("models", []) for c in model.get("calls", [])]
    calls += [c for record in state.get("verifications", []) for c in record.get("calls", [])]
    costs = [model.get("cost", {}).get("total_estimated_cost") for model in run.get("models", [])]
    costs += [record.get("cost", {}).get("total_estimated_cost") for record in state.get("verifications", [])]
    progress = RunProgress.from_run(run)
    failed = delivery.get("failed_pages", sorted({page["pdf_page_number"]
        for model in run.get("models", []) for page in model["document"]["pages"] if page["status"] == "failed"}))
    warnings = delivery.get("warning_pages", sorted({page["pdf_page_number"]
        for model in run.get("models", []) for page in model["document"]["pages"] if page["status"] == "partial"}))
    status = delivery.get("status") or ("failed" if run["status"] == "failed" else
        "completed_with_failures" if failed else "completed_with_warnings" if warnings else "completed")
    return {"status": status, "run_id": run["run_id"], "run_directory": run["directory"],
        "failed_pages": failed, "warning_pages": warnings,
        "delivered_pages": delivery.get("delivered_pages", [n for n in progress.pages if n not in failed]),
        "tokens": token_totals(calls), "estimated_cost_usd": sum(costs) if costs and all(c is not None for c in costs) else None,
        "page_results": {str(n): {"final": p.final, "message": p.message} for n, p in progress.pages.items()},
        "errors": run.get("errors", []), "duration_seconds": state.get("total_workflow_duration_seconds", run.get("total_duration_seconds"))}


def _run_document(document, record, *, plan, directory, resources, api_key, progress, client_factory):
    from . import delivery, runner, two_pass
    config = plan["configuration"]
    progress({"phase": "document_started", "message": "Starting document workflow"})
    options = dict(pdf_bytes=document["pdf_bytes"], filename=record["filename"], api_key=api_key,
        pdf_configuration=PreparationConfiguration.from_snapshot(config["pdf_configuration"]),
        pricing_snapshot=config["pricing_snapshot"], output_root=directory,
        page_workers=config["page_workers"], execution_resources=resources, progress=progress)
    if client_factory is not None:
        options["client_factory"] = client_factory
    params = {key: _parameters(value) for key, value in config["parameters"].items()}
    if config.get("workflow_mode") == "efficient-content-v1":
        from .efficient import run_efficient
        from .cost_optimization import OptimizationConfiguration
        entry = config["entries"][0]
        run = run_efficient(**options, entry=entry, parameters=params[entry["case_id"]],
            optimization=OptimizationConfiguration.from_snapshot(config["optimization"]),
            native_text_priority=config["native_text_priority"], verification_entry=config["verification_entry"],
            verification_parameters=_parameters(config["verification_parameters"]),
            verification_workers=config["verification_workers"], auto_verify=config["auto_verify"])
    elif config["two_pass"]:
        entry = config["entries"][0]
        run = two_pass.run_two_pass(**options, entry=entry, parameters=params[entry["case_id"]],
            acceptance_policy="text_completeness_v1", delivery_policy=delivery.AUTOMATIC,
            native_text_priority=config["native_text_priority"], verification_entry=config["verification_entry"],
            verification_parameters=_parameters(config["verification_parameters"]),
            verification_workers=config["verification_workers"], max_verification_rounds=config["verification_rounds"],
            auto_verify=config["auto_verify"])
    else:
        from .export import save_exports
        run = runner.run_benchmark(**options, entries=config["entries"], parameters=params)
        save_exports(run)
    return _result_summary(run)


def run_batch(*, documents, plan, confirmation, api_key="", output_root=BATCHES,
              progress=None, client_factory=None):
    """One owner per document; errors never stop other document workflows."""
    _validate(plan, documents, confirmation)
    progress = progress or (lambda event: None)
    config, events = plan["configuration"], Queue()
    model_ids = [entry["model_id"] for entry in config["entries"]]
    if config.get("verification_entry"):
        model_ids.append(config["verification_entry"]["model_id"])
    directory = create_run_directory(output_root, ["batch", *model_ids], utc_now())
    began = time.perf_counter()
    manifest = {"version": VERSION, "batch_id": directory.name, "directory": str(directory.resolve()),
        "created_at": utc_now(), "status": "running", "plan": deepcopy(plan), "confirmation": deepcopy(confirmation),
        "documents": [{**record, "status": "failed" if record["preflight_error"] else "queued",
            "errors": [{"category": "pdf_preflight", "message": record["preflight_error"]}] if record["preflight_error"] else []}
            for record in plan["documents"]]}
    rows = {r["document_id"]: r for r in manifest["documents"]}
    atomic_json(directory / "batch.json", manifest)
    progress({"phase": "batch_started", "batch": deepcopy(manifest)})

    def drain():
        while True:
            try:
                identity, event = events.get_nowait()
            except Empty:
                break
            row = rows[identity]
            if event.get("phase") == "document_started":
                row.update(status="running", started_at=utc_now())
            if event.get("phase") == "document_run_created":
                row.update(run_directory=event["run_directory"], run_id=event["run_id"])
            row["message"] = event.get("message", row.get("message", ""))
            progress({**event, "document_id": identity})

    try:
        valid = [(doc, record) for doc, record in zip(documents, manifest["documents"]) if not record["preflight_error"]]
        if valid:
            count = min(config["document_workers"], len(valid))
            with BatchResources(preparation_workers=config["pdf_configuration"]["preparation_workers"],
                    page_workers=config["page_workers"], verification_workers=config["verification_workers"],
                    document_workers=count) as resources, ThreadPoolExecutor(max_workers=count,
                        thread_name_prefix="content-document") as executor:
                pending = {executor.submit(_run_document, document, record, plan=plan,
                    directory=directory / "documents" / record["document_id"], resources=resources, api_key=api_key,
                    progress=lambda event, identity=record["document_id"]: events.put((identity, event)),
                    client_factory=client_factory): record["document_id"] for document, record in valid}
                last_checkpoint = 0.0
                while pending:
                    done, _ = wait(pending, timeout=.1, return_when=FIRST_COMPLETED)
                    drain()
                    for future in done:
                        identity = pending.pop(future)
                        row = rows[identity]
                        try:
                            row.update(future.result())
                        except Exception as exc:
                            row.update(status="failed", message=error_message(exc))
                            row["errors"].append({"category": "document_workflow", "message": error_message(exc)})
                        row["completed_at"] = utc_now()
                        progress({"phase": "document_finished", "document_id": identity, "result": deepcopy(row)})
                    if done or time.monotonic() - last_checkpoint >= 1:
                        manifest["elapsed_seconds"] = time.perf_counter()-began
                        atomic_json(directory / "batch.json", manifest)
                        last_checkpoint = time.monotonic()
        drain()
    except Exception as exc:
        for row in manifest["documents"]:
            if row["status"] not in TERMINAL:
                row.update(status="failed", message=error_message(exc))
                row["errors"].append({"category": "batch_execution", "message": error_message(exc)})
    manifest["status"] = ("completed_with_failures" if any(r["status"] in {"failed", "completed_with_failures"} for r in rows.values())
        else "completed_with_warnings" if any(r["status"] == "completed_with_warnings" for r in rows.values()) else "completed")
    manifest["duration_seconds"] = time.perf_counter()-began
    manifest["completed_at"] = utc_now()
    costs = [r.get("estimated_cost_usd") for r in rows.values()]
    manifest["cost"] = {"total_estimated_cost_usd": sum(costs) if all(c is not None for c in costs) else None,
        "known_estimated_cost_usd": sum(c for c in costs if c is not None),
        "documents_with_unavailable_cost": [r["document_id"] for r in rows.values() if r.get("estimated_cost_usd") is None]}
    atomic_json(directory / "batch.json", manifest)
    save_summary_workbook(manifest)
    progress({"phase": "batch_finished", "batch": deepcopy(manifest)})
    return manifest


def save_summary_workbook(manifest):
    path = Path(manifest["directory"]) / "batch-summary.xlsx"
    with xlsxwriter.Workbook(path, {"strings_to_formulas": False, "strings_to_urls": False}) as book:
        sheet = book.add_worksheet("Documents")
        headers = ["Document", "Filename", "Status", "PDF pages", "Delivered pages", "Failed pages",
            "Warning pages", "API attempts", "Duration seconds", "Estimated USD", "Cost status", "Run folder", "Errors"]
        header = book.add_format({"bold": True, "bg_color": "#075778", "font_color": "white"})
        sheet.write_row(0, 0, headers, header)
        sheet.freeze_panes(1, 2)
        sheet.set_column(0, 0, 14)
        sheet.set_column(1, 2, 36)
        sheet.set_column(3, 10, 20)
        sheet.set_column(11, 12, 70)
        for index, row in enumerate(manifest["documents"], 1):
            sheet.write_row(index, 0, [row["document_id"], row["filename"], row["status"], row["total_pdf_pages"],
                len(row.get("delivered_pages", [])), ", ".join(map(str, row.get("failed_pages", []))),
                ", ".join(map(str, row.get("warning_pages", []))), row.get("tokens", {}).get("api_calls", 0),
                row.get("duration_seconds"), row.get("estimated_cost_usd"),
                "Verified estimate" if row.get("estimated_cost_usd") is not None else "Unavailable / Not verified",
                row.get("run_directory", ""), str(row.get("errors", []))[:32000]])
        sheet.autofilter(0, 0, len(manifest["documents"]), len(headers)-1)
    return path


def load_batch(directory):
    import json
    path = Path(directory) / "batch.json"
    batch = json.loads(path.read_text(encoding="utf-8"))
    if batch.get("version") != VERSION:
        raise ValueError("Unsupported batch version")
    batch["directory"] = str(path.parent.resolve())
    return batch


def document_directory(manifest, row):
    root = Path(manifest["directory"]).resolve()
    path = Path(row["run_directory"]).resolve()
    if root not in path.parents or not path.is_dir():
        raise ValueError("Document run folder is unavailable or outside this batch")
    return path


def build_bundle(manifest):
    """Build on disk and stream source bundles, avoiding a batch-sized RAM copy."""
    root = Path(manifest["directory"])
    path, temporary = root / "batch-results.zip", root / ".batch-results.zip.tmp"
    with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as archive:
        for filename in ("batch.json", "batch-summary.xlsx"):
            if (root / filename).is_file():
                archive.write(root / filename, filename)
        for row in manifest["documents"]:
            if not row.get("run_directory"):
                continue
            source = document_directory(manifest, row)
            prefix = row["document_id"] + "/"
            bundle = source / "assembled-sources.zip"
            if bundle.is_file():
                with zipfile.ZipFile(bundle) as contents:
                    for info in contents.infolist():
                        if info.is_dir():
                            continue
                        parts = Path(info.filename).parts
                        if Path(info.filename).is_absolute() or ".." in parts:
                            raise ValueError("Unsafe path inside document source bundle")
                        with contents.open(info) as reader, archive.open(prefix + info.filename, "w", force_zip64=True) as writer:
                            shutil.copyfileobj(reader, writer)
                if (source / "workflow.xlsx").is_file():
                    archive.write(source / "workflow.xlsx", prefix + "workflow.xlsx")
            else:
                paths = [*source.glob("C*.json"), *source.glob("C*.md"), source / "comparison.xlsx"]
                paths.extend((source / "pdf" / "images").glob("*.png"))
                for item in paths:
                    if item.is_file():
                        archive.write(item, prefix + str(item.relative_to(source)))
    temporary.replace(path)
    return path
