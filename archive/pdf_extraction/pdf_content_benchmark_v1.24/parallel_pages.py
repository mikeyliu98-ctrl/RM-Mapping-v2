"""Isolated page workers sharing one bounded executor across model cases.

Workers own their clients, adapters and call lists. Only the model coordinator
updates page inventories and checkpoints, so response order cannot drop pages.
"""

from concurrent.futures import as_completed
import json
from pathlib import Path
from threading import Event

from .adapters import BenchmarkCallError, ContentResponsesAdapter, classify_error
from .recovery import recover_page
from .schemas import PageExtraction
from .storage import error_message, utc_now

FATAL = {"authentication", "model_access", "unsupported_request", "unsupported_model"}


def extract_page(*, prepared, manifest, run, entry, parameters, config,
                 client_factory, api_key, progress, stopped, ground_page, failed_page):
    number, client = prepared["pdf_page_number"], None
    result = {"index": number, "page": None, "calls": [], "errors": [], "recoveries": [], "ledger": {}}
    if manifest.get("local_native_page") is not None:
        result["page"] = PageExtraction.model_validate(manifest["local_native_page"]).model_dump(mode="json")
        return result
    if stopped.is_set():
        result["page"] = failed_page(number, "Not attempted: another page reported a fatal model/access error")
        return result
    try:
        if prepared["status"] == "failed" and config.input_mode != "original_pdf":
            raise BenchmarkCallError("Page preparation failed; see PDF diagnostics", "page_preparation")
        kinds = manifest["input_kinds"]
        if not any(kinds.values()) or not (kinds["original_pdf"] or kinds["page_images"] or
                prepared.get("blank_candidate") or (kinds["native_text"] and prepared["native_text"].strip()) or
                (kinds["ocr_text"] and (prepared["ocr_text"] or "").strip())):
            raise BenchmarkCallError("No usable text/image content; blank page could not be established", "page_preparation")
        payload = json.loads((Path(run["directory"]) / manifest["input_file"]).read_text(encoding="utf-8"))
        client = client_factory(api_key, parameters)
        adapter = ContentResponsesAdapter(client=client, model_id=entry["model_id"], case_id=entry["case_id"],
            parameters=parameters, run_directory=Path(run["directory"]), calls=result["calls"],
            errors=result["errors"], progress=progress, call_namespace=f"P{number:05d}")
        output = adapter.call(input_items=payload["input"], output_model=PageExtraction,
            instructions=run["prompt"]["text"], audit_context={"pipeline_stage": "pdf_content_transcription",
                "page_ids": [f"P{number:05d}"]})
        result["page"] = ground_page(output, prepared, config, kinds, result["ledger"])
    except Exception as exc:
        category, message = classify_error(exc), error_message(exc)
        error = {"case_id": entry["case_id"], "model_id": entry["model_id"], "pdf_page_number": number,
            "category": category, "message": message, "timestamp": utc_now(), "resolution": "unresolved"}
        result["errors"].append(error)
        if category in FATAL:
            stopped.set()
        if category in {"incomplete_output", "invalid_response"} and result["calls"]:
            try:
                call = result["calls"][-1]
                recovered, trace = recover_page(call.get("output_text", ""), number,
                    estimate_chart_values=config.estimate_chart_values)
                if recovered is not None:
                    result["page"] = ground_page(recovered, prepared, config, manifest["input_kinds"], result["ledger"])
                    result["recoveries"].append({**trace, "call_id": call["call_id"], "error_category": category})
                    error["resolution"] = "partial_content_preserved_page_unresolved"
            except Exception:
                pass
        if result["page"] is None:
            result["page"] = failed_page(number, message)
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass
    return result


def run_parallel_pages(*, executor, result, checkpoint, prepared_pages, input_files,
                       run, entry, parameters, config, client_factory, api_key,
                       progress, ground_page, failed_page, max_pending=None):
    stopped = Event()  # Fatal errors stop only this model case, never other models.
    remaining = iter(enumerate(zip(prepared_pages, input_files)))
    jobs = {}

    def fill():
        while len(jobs) < (max_pending or len(prepared_pages)):
            item = next(remaining, None)
            if item is None:
                break
            index, (prepared, manifest) = item
            future = executor.submit(extract_page, prepared=prepared, manifest=manifest, run=run, entry=entry,
                parameters=parameters, config=config, client_factory=client_factory, api_key=api_key, progress=progress,
                stopped=stopped, ground_page=ground_page, failed_page=failed_page)
            jobs[future] = (index, prepared["pdf_page_number"])

    fill()
    completed = {}
    while jobs:
        future = next(as_completed(jobs))
        index, number = jobs.pop(future)
        try:
            item = future.result()
        except Exception as exc:
            item = {"page": failed_page(number, error_message(exc)), "calls": [], "ledger": {}, "recoveries": [],
                "errors": [{"case_id": entry["case_id"], "model_id": entry["model_id"],
                    "pdf_page_number": number, "category": classify_error(exc), "message": error_message(exc)}]}
        completed[index] = item
        result["document"]["pages"][index] = item["page"]
        result["visual_policy"]["pages"][str(number)] = item["ledger"]
        # Stable page/attempt order, independent of response completion timing.
        for key in ("calls", "errors", "recoveries"):
            result[key] = [row for i in sorted(completed) for row in completed[i][key]]
        checkpoint()
        progress({"case_id": entry["case_id"], "model_id": entry["model_id"], "status": "running",
            "phase": "page_finished", "pdf_page_number": number, "total_pages": len(prepared_pages),
            "page_status": item["page"]["status"], "message": f"PDF page {number}/{len(prepared_pages)} · {item['page']['status']}"})
        fill()
