"""Concurrent model runs sharing one immutable document and extraction methodology."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import time

import config as production_config
from deterministic_validator import remove_exact_same_source_duplicates, validate_candidate_source
from document_processing.chunking import build_chunks, split_chunk
from knowledge_loader import build_instructions
from schemas import CompletionStatus, PolicyActionCandidate, PolicyTargetCandidate
from . import VERSION
from .adapters import BenchmarkCallError, ResponsesAdapter, classify_error
from .catalog import estimate_cost
from .cases import case_label
from .config import ModelParameters, PDFConfiguration, RUNS
from .evaluation import evaluate
from .pdf_processing import prepare_pdf
from .storage import atomic_json, code_snapshot, create_run_directory, digest, error_message, utc_now


# Streamlit reruns app.py without necessarily reloading its imported modules.
# Compare this import-time snapshot with disk before accepting another UI run.
LOADED_CODE_SHA256 = code_snapshot()["sha256"]


def create_client(api_key, parameters):
    import httpx
    from openai import OpenAI
    return OpenAI(api_key=api_key.strip(),
        timeout=httpx.Timeout(parameters.timeout_seconds, connect=min(10.0, parameters.timeout_seconds)), max_retries=0)


def completion_exact(chunk, completion):
    return (completion.chunk_id == chunk.chunk_id and completion.assigned_page_ids == chunk.primary_unit_ids
        and completion.processed_page_ids == chunk.primary_unit_ids
        and not completion.failed_or_unresolved_page_ids and completion.completion_status == CompletionStatus.COMPLETE)


def token_totals(calls):
    keys = ("input_tokens", "cached_input_tokens", "output_tokens", "total_tokens", "reasoning_tokens")
    return {**{key: sum((c.get("usage") or {}).get(key, 0) for c in calls) for key in keys},
        "api_calls": len(calls), "usage_complete": all(c.get("usage") is not None for c in calls),
        "unreported_usage_calls": sum(c.get("usage") is None for c in calls)}


def run_model(*, entry, parameters, snapshot, chunks, run_directory, filename, country, reference, threshold, client, progress):
    started = time.perf_counter()
    model_id = entry["model_id"]
    case_id = entry["case_id"]
    result = {"model_id": model_id, "case_id": case_id, "model_name": entry.get("name", model_id), "timestamp": utc_now(),
        "configuration": {"catalog": entry, "parameters": parameters.snapshot()},
        "status": "running", "calls": [], "errors": [], "chunk_outputs": [], "records": [],
        "rejected_candidates": [], "coverage": {"action": [], "target": []}}
    adapter = ResponsesAdapter(client=client, model_id=model_id, parameters=parameters,
        run_directory=run_directory, calls=result["calls"], errors=result["errors"], progress=progress, case_id=case_id)
    lookup = {u.unit_id: u for u in snapshot.units}
    candidates = {"action": [], "target": []}
    try:
        if entry.get("benchmark_supported") is False:
            raise BenchmarkCallError("Official documentation reports functionality required by this benchmark as unsupported.", "unsupported_model")
        if parameters.reasoning_effort and entry.get("reasoning_efforts") and parameters.reasoning_effort not in entry["reasoning_efforts"]:
            raise BenchmarkCallError("Requested reasoning effort is not supported by the official model documentation.", "unsupported_request")
        for kind in ("action", "target"):
            agent = adapter.agent(kind)
            queue = list(chunks)
            while queue:
                chunk = queue.pop(0)
                try:
                    output = agent.run(chunk=chunk, country=country, source_filename=filename)
                    exact = completion_exact(chunk, output.completion)
                    result["chunk_outputs"].append({"record_type": kind, "chunk_id": chunk.chunk_id,
                        "primary_pages": chunk.primary_unit_ids, "completion_exact": exact,
                        "output": output.model_dump(mode="json")})
                    if not exact:
                        raise BenchmarkCallError("Completion contract did not prove exact assigned PDF-page coverage.", "coverage_incomplete")
                    result["coverage"][kind].extend(chunk.primary_unit_ids)
                    result["rejected_candidates"].extend(r.model_dump(mode="json") for r in output.rejected_candidates)
                    drafts = output.actions if kind == "action" else output.targets
                    candidate_class = PolicyActionCandidate if kind == "action" else PolicyTargetCandidate
                    for draft in drafts:
                        candidate = candidate_class(**draft.model_dump(), source_id=chunk.source_id,
                            origin_chunk_id=chunk.chunk_id, candidate_id=f"{kind[0].upper()}{len(candidates[kind])+1:05d}")
                        errors = [e.value for e in validate_candidate_source(candidate, lookup)]
                        if not set(candidate.source_unit_ids).issubset(chunk.primary_unit_ids):
                            errors.append("LOCATOR_MISMATCH")
                        record = candidate.model_dump(mode="json")
                        record.update({"record_id": candidate.candidate_id, "record_type": kind,
                            "pdf_page_numbers": [lookup[p].page_number for p in candidate.source_unit_ids if p in lookup],
                            "source_validation_errors": sorted(set(errors))})
                        candidates[kind].append(candidate)
                        result["records"].append(record)
                except Exception as exc:
                    category = classify_error(exc)
                    can_split = category in {"context_limit", "incomplete_output", "invalid_response", "coverage_incomplete"} and len(chunk.primary_units) > 1 and chunk.split_depth < parameters.max_split_depth
                    result["errors"].append({"model_id": model_id, "stage": kind, "chunk_id": chunk.chunk_id,
                        "page_ids": chunk.primary_unit_ids, "timestamp": utc_now(), "category": category,
                        "message": error_message(exc), "resolution": "split_and_retry" if can_split else "unresolved"})
                    if can_split:
                        children = split_chunk(chunk)
                        retry_batches = [child.primary_unit_ids for child in children]
                        result["errors"][-1]["retry_page_batches"] = retry_batches
                        queue[0:0] = children
                        stage = "agent_1_action_extraction" if kind == "action" else "agent_2_target_extraction"
                        batches = " / ".join(", ".join(pages) for pages in retry_batches)
                        progress({"model_id": model_id, "case_id": case_id, "status": "recovering", "phase": "batch_split",
                            "stage": stage, "page_ids": chunk.primary_unit_ids, "retry_page_batches": retry_batches,
                            "message": f"{stage} · {category.replace('_', ' ')}; retrying smaller batches: {batches}. Model parameters stay the same."})
                    elif category in {"authentication", "model_access", "unsupported_request"}:
                        raise
                finally:
                    # Retain completed batches even if the app is stopped during
                    # a later API request. Final metrics are added below.
                    result["duration_seconds"] = time.perf_counter() - started
                    atomic_json(run_directory / "models" / f"{digest(case_id)[:16]}.json", result)
        _, _, duplicates = remove_exact_same_source_duplicates(candidates["action"], candidates["target"])
        duplicate_map = {d.candidate_id: d.duplicate_of_candidate_id for d in duplicates}
        for record in result["records"]:
            record["duplicate_of"] = duplicate_map.get(record["record_id"])
        expected = [u.unit_id for u in snapshot.units]
        complete = all(result["coverage"][kind] == expected for kind in ("action", "target"))
        result["status"] = "completed" if complete else ("partial" if any(result["coverage"].values()) else "failed")
    except Exception as exc:
        result["status"] = "partial" if result["records"] else "failed"
        result["errors"].append({"model_id": model_id, "timestamp": utc_now(),
            "category": classify_error(exc), "message": error_message(exc)})
    finally:
        result["duration_seconds"] = time.perf_counter() - started
        for error in result["errors"]:
            error["case_id"] = case_id
        result["tokens"] = token_totals(result["calls"])
        result["evaluation"] = evaluate(result["records"], reference, result["calls"], threshold)
        result["cost"] = estimate_cost(entry.get("pricing", {}), result["calls"], snapshot.total_pdf_pages,
            result["evaluation"]["metrics"]["extracted_records"])
        # Actual service tier and returned aliases remain visible in every call.
        if any(c.get("service_tier_returned") not in {None, "default"} for c in result["calls"]):
            result["cost"] = {key: None for key in result["cost"] if key.endswith("cost") or key.startswith("cost_per")}
            result["cost"].update({"status": "Unavailable / Not verified", "reason": "API returned a different service tier."})
        atomic_json(run_directory / "models" / f"{digest(case_id)[:16]}.json", result)
        progress({"model_id": model_id, "case_id": case_id, "status": result["status"], "message": f"{len(result['records'])} raw records"})
    return result


def run_benchmark(*, pdf_bytes, filename, entries, api_key="", country="", parameters=None,
    pdf_configuration=None, reference=None, match_threshold=0.82, output_root=RUNS,
    max_workers=3, progress=None, client_factory=create_client):
    if not entries:
        raise ValueError("Select at least one model.")
    entries = [{**entry, "case_id": str(entry.get("case_id") or f"C{index:04d}")} for index, entry in enumerate(entries, 1)]
    ids = [e["case_id"] for e in entries]
    if len(set(ids)) != len(ids):
        raise ValueError("Benchmark configuration IDs must be unique.")
    if not 0 < match_threshold <= 1 or max_workers < 1:
        raise ValueError("Invalid threshold or worker count.")
    if len(pdf_bytes) > 100 * 1024 * 1024:
        raise ValueError("PDF upload exceeds 100 MB.")
    if reference is not None and reference.get("metadata", {}).get("pdf_sha256") not in {None, digest(pdf_bytes)}:
        raise ValueError("Reference PDF hash does not match the uploaded document.")
    progress = progress or (lambda event: None)
    parameters = parameters or {}

    def parameters_for(entry):
        return parameters.get(entry["case_id"], parameters.get(entry["model_id"], ModelParameters()))

    pdf_configuration = pdf_configuration or PDFConfiguration()
    timestamp = utc_now()
    directory = create_run_directory(output_root, [entry["model_id"] for entry in entries], timestamp)
    run_id = directory.name
    source_path = directory / "source.pdf"
    source_path.write_bytes(pdf_bytes)
    run = {"run_id": run_id, "benchmark_version": VERSION, "timestamp": timestamp, "status": "preparing",
        "document": {"filename": Path(filename).name, "pdf_sha256": digest(pdf_bytes), "country": country},
        "code": code_snapshot(), "methodology_version": production_config.METHODOLOGY_VERSION,
        "extraction_sop_version": production_config.RULES_VERSION,
        "scope": "Agent 1 and Agent 2 extraction only; no Roadmap matching or Agent 5 closure",
        "requested_models": [{"case_id": entry["case_id"], "catalog": entry, "parameters": parameters_for(entry).snapshot()} for entry in entries],
        "reference": reference, "evaluation_configuration": {"match_threshold": match_threshold},
        "models": [], "errors": [], "directory": str(directory.resolve())}
    run["prompt_snapshots"] = {kind: {"text": build_instructions(kind),
        "sha256": digest(build_instructions(kind).encode())} for kind in ("action_extraction", "target_extraction")}
    run["chunking_configuration"] = {key: getattr(production_config, key) for key in (
        "CHUNK_TARGET_CHARACTERS", "CHUNK_MAX_CHARACTERS", "CHUNK_MAX_PRIMARY_UNITS", "CHUNK_CONTEXT_UNITS_BEFORE",
        "CHUNK_CONTEXT_UNITS_AFTER", "MAX_IMAGES_PER_REQUEST", "PDF_RENDER_DPI", "RENDER_ALL_PDF_PAGES")}
    atomic_json(directory / "run.json", run)
    began = time.perf_counter()
    try:
        snapshot, diagnostics = prepare_pdf(source_path, directory / "pdf", pdf_configuration)
        run["pdf_processing"] = diagnostics
        run["document"]["total_pdf_pages"] = snapshot.total_pdf_pages
        if reference is not None and any(p > snapshot.total_pdf_pages for r in reference["records"] for p in r["pdf_page_numbers"]):
            raise ValueError("Reference contains PDF pages outside the uploaded document.")
        atomic_json(directory / "pdf" / "diagnostics.json", diagnostics)
        atomic_json(directory / "pdf" / "pages.json", [{"page_id": u.unit_id, "pdf_page_number": u.page_number,
            "locator": u.locator, "text": u.text, "layout_sensitive": u.layout_sensitive} for u in snapshot.units])
        chunks = build_chunks(f"BENCH-{snapshot.authoritative_pdf_sha256[:12]}", snapshot.units)
        run["chunks"] = [{"chunk_id": c.chunk_id, "primary_pages": c.primary_unit_ids, "context_pages": c.context_unit_ids} for c in chunks]
        run["preprocessing_seconds"] = time.perf_counter() - began
        run["status"] = "running"
        atomic_json(directory / "run.json", run)

        def execute(entry):
            params = parameters_for(entry)
            client = None
            try:
                client = client_factory(api_key, params)
                return run_model(entry=entry, parameters=params, snapshot=snapshot, chunks=chunks,
                    run_directory=directory, filename=run["document"]["filename"], country=country,
                    reference=reference, threshold=match_threshold, client=client, progress=progress)
            except Exception as exc:
                progress({"model_id": entry["model_id"], "case_id": entry["case_id"], "status": "failed", "message": error_message(exc)})
                result = {"model_id": entry["model_id"], "case_id": entry["case_id"], "model_name": entry.get("name", entry["model_id"]),
                    "timestamp": utc_now(), "status": "failed", "duration_seconds": 0,
                    "configuration": {"catalog": entry, "parameters": params.snapshot()},
                    "records": [], "calls": [], "tokens": token_totals([]), "coverage": {"action": [], "target": []},
                    "errors": [{"model_id": entry["model_id"], "case_id": entry["case_id"], "category": classify_error(exc), "message": error_message(exc)}],
                    "evaluation": evaluate([], reference, threshold=match_threshold),
                    "cost": estimate_cost(entry.get("pricing", {}), [], snapshot.total_pdf_pages, 0)}
                atomic_json(directory / "models" / f"{digest(entry['case_id'])[:16]}.json", result)
                return result
            finally:
                if client is not None and hasattr(client, "close"):
                    try:
                        client.close()
                    except Exception:
                        pass  # Closing a transport must not discard an already saved result.

        results = {}
        with ThreadPoolExecutor(max_workers=min(max_workers, len(entries))) as executor:
            futures = {executor.submit(execute, e): e["case_id"] for e in entries}
            for future in as_completed(futures):
                result = future.result()
                results[result["case_id"]] = result
                run["models"] = [results[case_id] for case_id in ids if case_id in results]
                atomic_json(directory / "run.json", run)
        run["status"] = "completed" if all(r["status"] == "completed" for r in run["models"]) else "partial"
    except Exception as exc:
        run["status"] = "failed"
        run["errors"].append({"category": "preprocessing_or_run_error", "message": error_message(exc), "timestamp": utc_now()})
    finally:
        run["total_duration_seconds"] = time.perf_counter() - began
        run["completed_at"] = utc_now()
        atomic_json(directory / "run.json", run)
    return run


def summary_rows(run):
    return [{"Model": case_label(m), "API Model ID": m["model_id"], "Case ID": m.get("case_id", m["model_id"]),
        "Reasoning Effort": m["configuration"]["parameters"].get("reasoning_effort") or "API default", "Status": m["status"],
        "Filename": run["document"]["filename"], "PDF Pages": run["document"].get("total_pdf_pages"),
        "OCR Required Pages": len(run.get("pdf_processing", {}).get("ocr_required_pages", [])),
        "Multi-column Pages": len(run.get("pdf_processing", {}).get("multi_column_pages", [])),
        "Records Extracted": m["evaluation"]["metrics"]["extracted_records"],
        "Precision": m["evaluation"]["metrics"]["precision"], "Recall": m["evaluation"]["metrics"]["recall"],
        "F1": m["evaluation"]["metrics"]["f1"], "Page Accuracy": m["evaluation"]["metrics"]["page_accuracy"],
        "Field Completeness": m["evaluation"]["metrics"]["required_field_completeness"],
        "Input Tokens": m["tokens"]["input_tokens"], "Cached Input Tokens": m["tokens"]["cached_input_tokens"],
        "Output Tokens": m["tokens"]["output_tokens"], "Total Tokens": m["tokens"]["total_tokens"],
        "Usage Complete": m["tokens"]["usage_complete"], "API Calls": m["tokens"]["api_calls"],
        "Time (s)": m["duration_seconds"], "Total Cost (USD)": m["cost"].get("total_estimated_cost"),
        "Cost / Page": m["cost"].get("cost_per_page"), "Cost / Record": m["cost"].get("cost_per_record"),
        "Cost Status": m["cost"]["status"]} for m in run["models"]]
