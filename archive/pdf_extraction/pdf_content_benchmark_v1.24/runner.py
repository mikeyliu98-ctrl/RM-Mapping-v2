"""Independent model runs, shared page inputs, durable partial results."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import ExitStack
from copy import deepcopy
import json
from pathlib import Path
import time

from . import VERSION, PROMPT_VERSION, SCHEMA_VERSION
from .adapters import BenchmarkCallError, ContentResponsesAdapter, classify_error
from .audit import audit_document
from .catalog import estimate_cost
from .config import ModelParameters, PreparationConfiguration, RUNS, MAX_PAGE_CONCURRENCY
from .evaluation import evaluate
from .pdf_processing import build_input, prepare_pdf
from .prompts import instructions, prompt_version
from .visual_output_policy import apply_visual_content_policy, VERSION as VISUAL_POLICY_VERSION
from .recovery import recover_page
from .schemas import DocumentContent, PageExtraction, schema_snapshot
from .storage import atomic_json, code_snapshot, create_run_directory, digest, error_message, utc_now
from .uncertainty import substantive_uncertainty_notes
from .reading_order import split_cross_column_blocks

LOADED_CODE_SHA256 = code_snapshot()["sha256"]
GROUNDING_VERSION = "source-grounding-v5"


def create_client(api_key, parameters):
    if getattr(parameters, "provider", "openai") == "claude":
        from .providers import ClaudeClient
        return ClaudeClient(api_key, parameters)
    import httpx
    from openai import OpenAI
    return OpenAI(api_key=api_key.strip(), max_retries=0,
        timeout=httpx.Timeout(parameters.timeout_seconds, connect=min(10, parameters.timeout_seconds)))


def token_totals(calls):
    keys = ("input_tokens", "cached_input_tokens", "cache_write_tokens", "output_tokens", "total_tokens", "reasoning_tokens")
    return {**{key: sum((c.get("usage") or {}).get(key, 0) for c in calls) for key in keys},
        "api_calls": len(calls), "usage_complete": all(c.get("usage") is not None for c in calls),
        "unreported_usage_calls": sum(c.get("usage") is None for c in calls)}


def failed_page(number, message):
    return {"schema_version": SCHEMA_VERSION, "pdf_page_number": number, "printed_page_label": None,
        "status": "failed", "blocks": [], "uncertainty_notes": [message]}


def ground_page(output, prepared, config, kinds, policy_diagnostics=None):
    """Validate evidence references and remove unavailable geometry, never guess it."""
    page = output.model_dump(mode="json")
    if page["pdf_page_number"] != prepared["pdf_page_number"]:
        raise BenchmarkCallError("Response used the wrong actual PDF page number", "page_reference_error")
    picture_ids = {p["picture_region_id"] for p in prepared.get("picture_scope_candidates", [])}
    regions = {r["region_id"]: r["bbox"] for r in prepared["source_regions"]
        if kinds["native_text"] or (config.content_rules_version >= 2 and
            (r.get("kind") in {"visual_region", "visual_ocr_location"} or
             (config.content_rules_version >= 4 and r["region_id"] in picture_ids)) and
            (kinds["page_images"] or kinds["original_pdf"]))}
    allowed_images = {i["ref"] for i in prepared["source_images"]}
    full_image = next((i["ref"] for i in prepared["source_images"] if i["kind"] == "page"), None)
    cell_boxes = [box for t in prepared["table_hints"] for box in t["cell_boxes"] if box] if kinds["native_text"] else []

    def equal_box(a, b):
        return a is not None and all(abs(a[k]-b[k]) < 0.001 for k in ("x0", "y0", "x1", "y1"))

    for block in page["blocks"]:
        # IDs remain stable and globally unique even when models repeat local IDs.
        block["block_id"] = f"P{page['pdf_page_number']:05d}-{block['block_id']}"
        notes = block["uncertainty_notes"]
        region_ids = block["source_region_ids"]
        if any(r not in regions for r in region_ids):
            notes.append("Unknown source region reference; geometry unavailable")
            block["source_region_ids"] = []
            region_ids = []
        union = None
        if region_ids:
            boxes = [regions[r] for r in region_ids]
            union = {"x0": min(b["x0"] for b in boxes), "y0": min(b["y0"] for b in boxes),
                "x1": max(b["x1"] for b in boxes), "y1": max(b["y1"] for b in boxes)}
        if block["bbox"] is not None and (union is None or not equal_box(block["bbox"], union)):
            block["bbox"] = None
            notes.append("Model bounding box not grounded in supplied regions; left unavailable")
        elif block["bbox"] is None and union is not None:
            # Prompt v2 delegates only known geometry to deterministic local grounding.
            block["bbox"] = union
        if block["source_image_ref"] not in allowed_images and block["source_image_ref"] is not None:
            block["source_image_ref"] = None
            notes.append("Model source image reference unavailable")
        if (block["block_type"] in {"image", "diagram", "chart", "unreadable"} or
            block["extraction_method"] in {"vision", "ocr", "mixed"} or
            block["visual_extraction_notes"]) and block["source_image_ref"] is None:
            block["source_image_ref"] = full_image
        if block["block_type"] in {"image", "diagram", "chart"} and not block["visual_extraction_notes"]:
            notes.append("Visual block lacks an account of what was extracted")
        if block["estimated_chart_values"] and not config.estimate_chart_values:
            raise BenchmarkCallError("Chart estimates returned in an experiment with estimation disabled", "invalid_response")
        if block["table"]:
            table = block["table"]
            occupied = sum(c["row_span"]*c["column_span"] for c in table["cells"])
            if occupied != table["row_count"]*table["column_count"]:
                notes.append("Table has missing cell positions; structure/transcription is incomplete")
            for cell in block["table"]["cells"]:
                if cell["bbox"] is not None and not any(equal_box(cell["bbox"], box) for box in cell_boxes):
                    cell["bbox"] = None
                    cell["uncertainty_notes"].append("Cell geometry unavailable from supplied table hints")
                if substantive_uncertainty_notes(cell["uncertainty_notes"]):
                    notes.append(f"Table cell ({cell['row']}, {cell['column']}) requires review")
            if substantive_uncertainty_notes(block["table"]["uncertainty_notes"]):
                notes.append("Table structure requires review")
        if block["block_type"] == "unreadable" or "[unreadable]" in block["text"].lower():
            notes.append("Unreadable source content requires review")
        method = block["extraction_method"]
        available = {"native_text": kinds["native_text"], "ocr": kinds["ocr_text"],
            "vision": kinds["page_images"] or kinds["original_pdf"],
            "mixed": sum(bool(v) for v in kinds.values()) > 1 or kinds["original_pdf"], "unavailable": True}
        if not available[method]:
            block["extraction_method"] = "unavailable"
            notes.append(f"Claimed {method} input was not supplied")
    expected_content = (prepared["native_text"].strip() or (prepared.get("ocr_text") or "").strip() or
        (prepared.get("image_count", 0) and config.visual_content_policy == "all_content"))
    if not page["blocks"] and expected_content:
        page["uncertainty_notes"].append("No content blocks returned despite source text or image regions; inspect page")
    if config.input_mode == "native_ocr" and (prepared["ocr_required"] or prepared.get("vector_drawings_present")):
        page["uncertainty_notes"].append("Text-only input cannot verify all visual content; retained page image requires review")
    if not any(kinds.values()):
        page["uncertainty_notes"].append("No usable page content input was supplied")
    # Keep all original annotations. Certain continuation metadata alone does not
    # make readable page content uncertain; never promote a model's partial status.
    if page["status"] == "complete" and (substantive_uncertainty_notes(page["uncertainty_notes"]) or
            any(substantive_uncertainty_notes(b["uncertainty_notes"]) for b in page["blocks"])):
        page["status"] = "partial"
    page["blocks"].sort(key=lambda b: b["reading_order"])
    scope_context = None
    if config.content_rules_version >= 4:
        from .pdf_processing import transmitted_image_views
        scope_context = {"original_pdf": bool(kinds["original_pdf"]),
            "transmitted_picture_refs": [image["ref"] for image in transmitted_image_views(prepared, config)]
                if kinds["page_images"] else []}
        from .scope_bindings import source_context
        scope_context = source_context(prepared, scope_context)
    policy_options = {"picture_scope_input": scope_context} if config.content_rules_version >= 4 else {}
    page, ledger = apply_visual_content_policy(page, policy=config.visual_content_policy, prepared=prepared,
        content_rules_version=config.content_rules_version, **policy_options)
    if config.content_rules_version >= 2:
        page, flow = split_cross_column_blocks(page, prepared)
        ledger["reading_order_transformation"] = flow
    if policy_diagnostics is not None:
        policy_diagnostics.update(ledger)
    return PageExtraction.model_validate(page).model_dump(mode="json")


def run_model(*, entry, parameters, run, prepared_pages, input_files, config, client_factory, api_key, progress,
              page_executor=None, page_window=None):
    began = time.perf_counter()
    case_id, model_id = entry["case_id"], entry["model_id"]
    directory = Path(run["directory"])
    result = {"case_id": case_id, "model_id": model_id, "status": "running", "timestamp": utc_now(),
        "grounding_policy_version": GROUNDING_VERSION,
        "visual_policy": {"version": VISUAL_POLICY_VERSION, "policy": config.visual_content_policy, "pages": {}},
        "configuration": {"catalog": entry, "parameters": parameters.snapshot()}, "calls": [], "errors": [], "recoveries": [],
        "document": {**run["document"], "schema_version": SCHEMA_VERSION,
            "pages": [failed_page(p["pdf_page_number"], "Page has not been processed") for p in prepared_pages]},
        "coverage": {}, "input_manifest": input_files}
    model_path = directory / "models" / f"{case_id}.json"
    client = None

    def checkpoint():
        result["duration_seconds"] = time.perf_counter()-began
        atomic_json(model_path, result)

    try:
        checkpoint()
        vision_required = config.input_mode in {"hybrid", "page_images", "original_pdf"}
        needs_model = any(manifest.get("local_native_page") is None for manifest in input_files)
        if needs_model and (entry.get("structured_outputs") is False or (vision_required and entry.get("vision") is False)):
            raise BenchmarkCallError("Documented model capabilities do not support the selected input/schema", "unsupported_model")
        if needs_model and parameters.reasoning_effort and entry.get("reasoning_efforts") and parameters.reasoning_effort not in entry["reasoning_efforts"]:
            raise BenchmarkCallError("Requested reasoning effort is not documented for this model", "unsupported_request")
        if page_executor is not None:
            from .parallel_pages import run_parallel_pages
            run_parallel_pages(executor=page_executor, result=result, checkpoint=checkpoint,
                prepared_pages=prepared_pages, input_files=input_files, run=run, entry=entry,
                parameters=parameters, config=config, client_factory=client_factory, api_key=api_key,
                progress=progress, ground_page=ground_page, failed_page=failed_page, max_pending=page_window)
            return result  # Common finally block validates, audits and exports the result.
        for index, prepared in enumerate(prepared_pages):
            number = prepared["pdf_page_number"]
            manifest = input_files[index]
            try:
                if manifest.get("local_native_page") is not None:
                    result["document"]["pages"][index] = PageExtraction.model_validate(manifest["local_native_page"]).model_dump(mode="json")
                    continue
                if prepared["status"] == "failed" and config.input_mode != "original_pdf":
                    raise BenchmarkCallError("Page preparation failed; see PDF diagnostics", "page_preparation")
                if not any(manifest["input_kinds"].values()):
                    raise BenchmarkCallError("No usable input for this page", "page_preparation")
                kinds = manifest["input_kinds"]
                if not (kinds["original_pdf"] or kinds["page_images"] or prepared.get("blank_candidate") or
                    (kinds["native_text"] and prepared["native_text"].strip()) or
                    (kinds["ocr_text"] and (prepared["ocr_text"] or "").strip())):
                    raise BenchmarkCallError("No usable text/image content; blank page could not be established", "page_preparation")
                payload = json.loads((directory / manifest["input_file"]).read_text(encoding="utf-8"))
                if client is None:
                    client = client_factory(api_key, parameters)
                    adapter = ContentResponsesAdapter(client=client, model_id=model_id, case_id=case_id,
                        parameters=parameters, run_directory=directory, calls=result["calls"], errors=result["errors"], progress=progress)
                output = adapter.call(input_items=payload["input"], output_model=PageExtraction,
                    instructions=run["prompt"]["text"], audit_context={"pipeline_stage": "pdf_content_transcription",
                        "page_ids": [f"P{number:05d}"]})
                ledger = {}
                result["document"]["pages"][index] = ground_page(output, prepared, config, manifest["input_kinds"], ledger)
                result["visual_policy"]["pages"][str(number)] = ledger
            except Exception as exc:
                category = classify_error(exc)
                message = error_message(exc)
                error = {"case_id": case_id, "model_id": model_id, "pdf_page_number": number,
                    "category": category, "message": message, "timestamp": utc_now(), "resolution": "unresolved"}
                result["errors"].append(error)
                # Retain complete blocks, while preserving the raw response and failed call.
                partial = None
                if category in {"incomplete_output", "invalid_response"} and result["calls"]:
                    try:
                        call = result["calls"][-1]
                        if call.get("page_ids") == [f"P{number:05d}"]:
                            recovered, trace = recover_page(call.get("output_text", ""), number,
                                estimate_chart_values=config.estimate_chart_values)
                            if recovered is not None:
                                ledger = {}
                                partial = ground_page(recovered, prepared, config, manifest["input_kinds"], ledger)
                                result["visual_policy"]["pages"][str(number)] = ledger
                                result["recoveries"].append({**trace, "call_id": call["call_id"], "error_category": category})
                                error["resolution"] = "partial_content_preserved_page_unresolved"
                    except Exception:
                        pass
                result["document"]["pages"][index] = partial or failed_page(number, message)
                if category in {"authentication", "model_access", "unsupported_request", "unsupported_model"}:
                    for later in range(index+1, len(prepared_pages)):
                        result["document"]["pages"][later] = failed_page(later+1, f"Not attempted: {category} on PDF page {number}")
                    break
            finally:
                checkpoint()
                page_status = result["document"]["pages"][index]["status"]
                progress({"case_id": case_id, "model_id": model_id, "status": "running", "phase": "page_finished",
                    "pdf_page_number": number, "total_pages": len(prepared_pages), "page_status": page_status,
                    "message": f"PDF page {number}/{len(prepared_pages)} · {page_status}"})
    except Exception as exc:
        message = error_message(exc)
        result["errors"].append({"case_id": case_id, "model_id": model_id,
            "category": classify_error(exc), "message": message, "timestamp": utc_now()})
        for index, page in enumerate(result["document"]["pages"]):
            if page["uncertainty_notes"] == ["Page has not been processed"]:
                result["document"]["pages"][index] = deepcopy(input_files[index]["local_native_page"]) if input_files[index].get("local_native_page") is not None else failed_page(index+1, "Not attempted: " + message)
    finally:
        if client is not None and hasattr(client, "close"):
            try:
                client.close()
            except Exception:
                pass
        pages = result["document"]["pages"]
        result["coverage"] = {"expected_pages": list(range(1, len(pages)+1)),
            "reported_complete_pages": [p["pdf_page_number"] for p in pages if p["status"] == "complete"],
            "partial_pages": [p["pdf_page_number"] for p in pages if p["status"] == "partial"],
            "failed_or_unresolved_pages": [p["pdf_page_number"] for p in pages if p["status"] != "complete"],
            "note": "Model-reported page completion does not prove text fidelity or visual completeness"}
        succeeded = sum(p["status"] != "failed" for p in pages)
        complete = len(result["coverage"]["reported_complete_pages"]) == len(pages)
        result["status"] = "completed" if complete else ("partial" if succeeded else "failed")
        result["document"] = DocumentContent.model_validate(result["document"]).model_dump(mode="json")
        result["tokens"] = token_totals(result["calls"])
        result["source_audit"] = audit_document(result["document"], prepared_pages,
            policy_diagnostics_by_page=result["visual_policy"]["pages"])
        result["coverage"]["review_required_pages"] = result["source_audit"]["review_required_pages"]
        result["coverage"]["recovered_pages"] = [r["pdf_page_number"] for r in result["recoveries"]]
        result["coverage"]["raw_schema_valid_pages"] = sorted({int(c["page_ids"][0][1:])
            for c in result["calls"] if c.get("status") == "succeeded" and
            c.get("parsed_response", {}).get("pdf_page_number") == int(c["page_ids"][0][1:])})
        result["evaluation"] = evaluate(result["document"], run.get("reference"))
        result["evaluation"]["output_basis"] = "Delivered content after deterministic grounding and explicit partial recovery"
        recovered_numbers = set(result["coverage"]["recovered_pages"])
        raw_document = {**result["document"], "pages": [failed_page(p["pdf_page_number"],
            "Raw response failed; recovered content excluded from raw-model evaluation") if p["pdf_page_number"] in recovered_numbers
            else p for p in result["document"]["pages"]]}
        result["raw_evaluation"] = evaluate(raw_document, run.get("reference"))
        result["raw_evaluation"]["output_basis"] = "Successful responses after page/evidence checks; all recovered pages excluded"
        if run.get("optimization"):
            result["configuration"]["optimization"] = deepcopy(run["optimization"])
            result["evaluation"]["output_basis"] = "Efficient hybrid delivery: local native pages and model-routed pages, including retained partial recovery"
            result["raw_evaluation"]["output_basis"] = "Efficient hybrid candidate: local native pages and successful model responses; not a pure model benchmark"
        result["cost"] = estimate_cost(entry.get("pricing", {}), result["calls"], len(pages), 0)
        result["cost"].pop("cost_per_record", None)
        if any(c.get("service_tier_returned") not in {None, "default"} for c in result["calls"]):
            result["cost"] = {k: None for k in result["cost"] if "cost" in k}
            result["cost"].update(status="Unavailable / Not verified", reason="API returned a different service tier")
        result["cost"]["scope_note"] = "Published token rates applied to reported usage; image/PDF modality surcharges are not independently verified"
        checkpoint()
        progress({"case_id": case_id, "model_id": model_id, "status": result["status"], "phase": "model_finished",
            "message": f"{len(result['coverage']['reported_complete_pages'])}/{len(pages)} pages reported complete"})
    return result


def run_benchmark(*, pdf_bytes, filename, entries, api_key="", parameters=None, pdf_configuration=None,
    folder_model_ids=None,
    reference=None, pricing_snapshot=None, output_root=RUNS, max_workers=3, progress=None, client_factory=create_client,
    page_workers=1, execution_resources=None, optimization=None):
    if not entries:
        raise ValueError("Select at least one model")
    if max_workers < 1 or not pdf_bytes or len(pdf_bytes) > 100*1024*1024:
        raise ValueError("Worker count must be positive and PDF size between 1 byte and 100 MB")
    if type(page_workers) is not int or not 1 <= page_workers <= MAX_PAGE_CONCURRENCY:
        raise ValueError("Concurrent page requests must be between 1 and 100")
    config = pdf_configuration or PreparationConfiguration()
    if config.input_mode == "original_pdf" and len(pdf_bytes) >= 50*1024*1024:
        raise ValueError("Original PDF API input must be under 50 MB")
    if reference and reference["document"]["pdf_sha256"] != digest(pdf_bytes):
        raise ValueError("Reference document hash differs from uploaded PDF")
    if reference:
        DocumentContent.model_validate(reference["document"])
        numbers = {p["pdf_page_number"] for p in reference["document"]["pages"]}
        if not reference.get("reviewed_pages") or not set(reference["reviewed_pages"]).issubset(numbers):
            raise ValueError("Reviewed reference pages are missing from reference document")
        reference_policy = reference.get("metadata", {}).get("visual_content_policy", "all_content")
        if reference_policy != config.visual_content_policy:
            raise ValueError("Reference visual-content policy differs from this extraction task. Use a matching "
                "reviewed reference or select all_content for historical references without a declared policy.")
        if reference_policy == "text_and_chart_tables":
            reference_rules = reference.get("metadata", {}).get("content_rules_version", 1)
            if type(reference_rules) is not int or reference_rules != config.content_rules_version:
                raise ValueError("Reference content rules version differs from this extraction task; use a reference reviewed for the same rules")
    entries = [{**e, "case_id": e.get("case_id") or f"C{i:04d}"} for i, e in enumerate(entries, 1)]
    ids = [e["case_id"] for e in entries]
    if len(set(ids)) != len(ids) or any(not isinstance(i, str) or not i.isalnum() for i in ids):
        raise ValueError("Case IDs must be unique and alphanumeric")
    parameters = parameters or {}
    progress = progress or (lambda event: None)

    def params(entry):
        from .providers import provider_for_model
        return parameters.get(entry["case_id"], parameters.get(entry["model_id"],
            ModelParameters(provider=provider_for_model(entry["model_id"]))))

    timestamp, began = utc_now(), time.perf_counter()
    directory = create_run_directory(output_root, folder_model_ids or [e["model_id"] for e in entries], timestamp)
    (directory / "source.pdf").write_bytes(pdf_bytes)
    prompt = instructions(config.estimate_chart_values, config.visual_content_policy, config.content_rules_version)
    schemas = schema_snapshot()
    run = {"run_id": directory.name, "directory": str(directory.resolve()), "benchmark_version": VERSION,
        "timestamp": timestamp, "status": "preparing", "scope": "Whole-PDF transcription under the recorded visual-content policy",
        "document": {"document_id": "PDF-" + digest(pdf_bytes)[:16], "filename": Path(filename).name,
            "pdf_sha256": digest(pdf_bytes), "total_pdf_pages": 0,
            "bbox_coordinate_system": "PDF points, unrotated page, top-left origin"},
        "code": code_snapshot(), "prompt": {"version": prompt_version(config.visual_content_policy, config.content_rules_version), "text": prompt, "sha256": digest(prompt.encode())},
        "schema": {**schemas, "sha256": digest(schemas)}, "preparation_configuration": config.snapshot(),
        "requested_models": [{"catalog": e, "parameters": params(e).snapshot()} for e in entries],
        "pricing_snapshot": pricing_snapshot or {"models": entries}, "reference": reference,
        "models": [], "errors": [],
        "concurrency": {"extraction_page_workers": page_workers,
            "maximum_page_requests": MAX_PAGE_CONCURRENCY,
            "scope": "One shared extraction page pool across model cases and independent passes; verification is a later phase"}}
    if optimization is not None:
        run["optimization"] = optimization.snapshot()
        run["scope"] = "Efficient content delivery: local native extraction plus one model pass for complex pages; not a paired-model benchmark"
    atomic_json(directory / "run.json", run)
    if execution_resources is not None:
        progress({"phase": "document_run_created", "run_directory": run["directory"], "run_id": run["run_id"],
            "message": "Document folder reserved; preparing local PDF inputs"})
    atomic_json(directory / "schemas.json", schemas)
    (directory / "instructions.txt").write_text(prompt, encoding="utf-8")
    try:
        if execution_resources is None:
            prepared, diagnostics = prepare_pdf(directory / "source.pdf", directory, config, progress)
        else:
            prepared, diagnostics = prepare_pdf(directory / "source.pdf", directory, config, progress,
                preparation_executor=execution_resources.preparation)
            run["concurrency"]["scope"] = "Batch-shared page and preparation pools across all documents"
        run["pdf_processing"] = diagnostics
        run["document"]["total_pdf_pages"] = len(prepared)
        if reference and reference["document"]["total_pdf_pages"] != len(prepared):
            raise ValueError("Reference page count differs from uploaded PDF")
        manifests = []
        for page in prepared:
            local, route = None, None
            page_config = config
            if optimization is not None and optimization.native_first:
                from .cost_optimization import native_page
                from dataclasses import replace
                try:
                    local, route = native_page(page, config)
                except Exception as exc:
                    route = {"version": "efficient-content-v1", "route": "model",
                        "reasons": ["Native route validation failed: " + error_message(exc)],
                        "fidelity_certified": False}
                if local is not None:
                    page_config = replace(config, input_mode="native_ocr")
            input_items, kinds = build_input(page, directory, page_config)
            shared = {"instructions": prompt, "input": input_items, "schema": {"type": "json_schema",
                "name": PageExtraction.__name__, "schema": schemas["response_schema"], "strict": True}}
            fingerprint = digest(shared)
            path = directory / "inputs" / f"{fingerprint}.json"
            atomic_json(path, shared)
            manifest = {"pdf_page_number": page["pdf_page_number"], "input_kinds": kinds,
                "input_sha256": fingerprint, "input_file": str(path.relative_to(directory)),
                "prepared_page_sha256": page["prepared_page_sha256"],
                "transmitted_images": json.loads(input_items[0]["content"][0]["text"])["transmitted_images"]}
            if optimization is not None:
                manifest.update(routing=route or {"version": "efficient-content-v1", "route": "model", "reasons": ["Native-first optimization disabled"]},
                    local_native_page=local, requires_api_extraction=local is None)
                if local is not None:
                    manifest["api_input_transmitted"] = False
            manifests.append(manifest)
        run["input_manifest"] = manifests
        run["preprocessing_seconds"] = time.perf_counter()-began
        run["status"] = "running"
        atomic_json(directory / "run.json", run)
        results = {}
        with ExitStack() as stack:
            pages_pool = (execution_resources.extraction if execution_resources else stack.enter_context(
                ThreadPoolExecutor(max_workers=page_workers, thread_name_prefix="content-page")))
            if execution_resources is None:
                pool = stack.enter_context(ThreadPoolExecutor(max_workers=min(max_workers, len(entries), MAX_PAGE_CONCURRENCY)))
                futures = {pool.submit(run_model, entry=e, parameters=params(e), run=run, prepared_pages=prepared,
                    input_files=manifests, config=config, client_factory=client_factory, api_key=api_key, progress=progress,
                    page_executor=pages_pool if page_workers > 1 else None): e for e in entries}
                completed = ((futures[future], future.result) for future in as_completed(futures))
            else:
                # The document coordinator also coordinates its model cases.
                # No additional per-document page/model thread pools are created.
                completed = ((e, lambda e=e: run_model(entry=e, parameters=params(e), run=run,
                    prepared_pages=prepared, input_files=manifests, config=config,
                    client_factory=client_factory, api_key=api_key, progress=progress,
                    page_executor=pages_pool, page_window=execution_resources.page_window)) for e in entries)
            for entry, get_result in completed:
                try:
                    result = get_result()
                except Exception as exc:
                    # An unexpected finalization failure must not discard other models.
                    path = directory / "models" / f"{entry['case_id']}.json"
                    result = json.loads(path.read_text()) if path.is_file() else {
                        "case_id": entry["case_id"], "model_id": entry["model_id"], "timestamp": utc_now(),
                        "configuration": {"catalog": entry, "parameters": params(entry).snapshot()},
                        "calls": [], "errors": [], "document": {**run["document"], "schema_version": SCHEMA_VERSION,
                            "pages": [failed_page(p["pdf_page_number"], "Model failed before processing") for p in prepared]}}
                    result["errors"].append({"category": "model_finalization", "message": error_message(exc)})
                    pages = result["document"]["pages"]
                    result["status"] = "partial" if any(p["blocks"] for p in pages) else "failed"
                    result["coverage"] = {"reported_complete_pages": [p["pdf_page_number"] for p in pages if p["status"] == "complete"],
                        "failed_or_unresolved_pages": [p["pdf_page_number"] for p in pages if p["status"] != "complete"]}
                    result["duration_seconds"] = result.get("duration_seconds", 0)
                    result["tokens"] = token_totals(result["calls"])
                    result["evaluation"] = evaluate(result["document"], reference)
                    result["cost"] = {"status": "Unavailable / Not verified", "reason": "Model finalization failed", "total_estimated_cost": None}
                    atomic_json(path, result)
                    progress({"case_id": entry["case_id"], "model_id": entry["model_id"], "phase": "model_finished",
                        "status": result["status"], "message": error_message(exc)})
                results[result["case_id"]] = result
                run["models"] = [results[i] for i in ids if i in results]
                atomic_json(directory / "run.json", run)
        run["status"] = "completed" if all(m["status"] == "completed" for m in run["models"]) else (
            "failed" if all(m["status"] == "failed" for m in run["models"]) else "partial")
    except Exception as exc:
        run["status"] = "failed"
        run["errors"].append({"category": "preparation_or_run", "message": error_message(exc), "timestamp": utc_now()})
    finally:
        run["total_duration_seconds"] = time.perf_counter()-began
        run["completed_at"] = utc_now()
        atomic_json(directory / "run.json", run)
    return run


def case_label(model):
    effort = model["configuration"]["parameters"].get("reasoning_effort") or "API default"
    return f"{model['case_id']} · {model['model_id']} · {effort}"


def summary_rows(run):
    return [{"Case": case_label(m), "Status": m["status"], "PDF pages": len(m["document"]["pages"]),
        "Reported complete pages": len(m["coverage"]["reported_complete_pages"]),
        "Review flagged pages": len(m.get("source_audit", {}).get("review_required_pages", [])) if m.get("source_audit") else None,
        "Recovered partial pages": m["coverage"].get("recovered_pages"),
        "Unresolved pages": m["coverage"]["failed_or_unresolved_pages"], "Time (s)": m["duration_seconds"],
        "API calls": m["tokens"]["api_calls"], "Input tokens": m["tokens"]["input_tokens"],
        "Output tokens": m["tokens"]["output_tokens"], "Reasoning tokens": m["tokens"]["reasoning_tokens"],
        "Usage complete": m["tokens"]["usage_complete"], "Estimated cost (USD)": m["cost"].get("total_estimated_cost"),
        "Cost status": m["cost"]["status"], **m.get("raw_evaluation", m["evaluation"])["metrics"]} for m in run["models"]]
