"""Upstream content extraction using the unchanged PDF benchmark engine.

The workflow owns credentials, request/cost guards, immutable uploads and stage
checkpoints. The content engine retains its own schemas, diagnostics and exports.
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import deepcopy
from pathlib import Path
import json
import re
import threading
import time
from types import SimpleNamespace
import uuid

from audit_logging import sanitize_for_audit
from pdf_content_benchmark.config import ModelParameters, PreparationConfiguration
from .storage import atomic_json, digest, read_json, utc_now


def normalize_extraction(supplied=None):
    value = deepcopy(supplied or {})
    allowed = {"extractor", "auditor", "preparation", "document_workers", "page_workers", "audit_workers", "backend", "local"}
    if set(value) - allowed:
        raise ValueError("Unknown PDF extraction setting; credentials cannot be saved")
    backend = value.get('backend', 'local')
    if backend not in {'cloud', 'local'}:
        raise ValueError('Choose cloud or local PDF extraction')
    result = {"backend": backend}
    if backend == 'local':
        from .local_pdf_stage import normalize_local
        result["local"] = normalize_local(value.get("local"))
    elif value.get('local'):
        raise ValueError('Local server settings require the local PDF backend')
    for role in ("extractor", "auditor"):
        model = dict(value.get(role, {}))
        if set(model) - {"provider", "model", "reasoning_effort", "max_output_tokens", "timeout_seconds", "attempts", "claude_workspace_id"}:
            raise ValueError("Unknown PDF model setting; credentials cannot be saved")
        provider = model.setdefault("provider", "openai")
        identity = model.setdefault("model", "claude-haiku-5-5" if provider == "claude" else "gpt-6-luna")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{1,127}", identity) or identity.startswith("claude-") != (provider == "claude"):
            raise ValueError("PDF model must belong to its selected provider")
        model.setdefault("reasoning_effort", "high" if role == "auditor" else "low")
        model.setdefault("max_output_tokens", 16000 if role == "auditor" else 32000)
        model.setdefault("timeout_seconds", 180 if role == "auditor" else 600)
        model.setdefault("attempts", 1 if role == "auditor" else 2)
        if not 1 <= model["attempts"] <= 5 or not 1 <= model["max_output_tokens"] <= 128000 or not 1 <= model["timeout_seconds"] <= 1800:
            raise ValueError("Invalid PDF model attempts, output limit or timeout")
        parameters(model)  # Reuse the content engine's provider/effort validation.
        result[role] = model
    preparation = {"content_rules_version": 5, "preparation_workers": 2 if backend == 'local' else 10,
                   "source_comparison_version": 3, "image_selection_strategy": "selective",
                   **value.get("preparation", {})}
    config = PreparationConfiguration(**preparation)
    if config.estimate_chart_values:
        raise ValueError("Authoritative extraction does not estimate unprinted chart values")
    result["preparation"] = config.snapshot()
    if backend == 'local' and config.preparation_workers > 2:
        raise ValueError('Local extraction supports 1–2 preparation workers on the laptop profile')
    for field, default, maximum in (("document_workers", 200, 200), ("page_workers", 100, 100), ("audit_workers", 100, 100)):
        number = value.get(field, 1 if backend == 'local' else default)
        if type(number) is not int or not 1 <= number <= maximum:
            raise ValueError(f"{field} must be between 1 and {maximum}")
        result[field] = number
        if backend == 'local' and number != 1:
            raise ValueError('Local documents and inference use one shared slot; use 1 for local worker settings')
    return result


def parameters(model):
    return ModelParameters(**{key: value for key, value in model.items() if key != "model"})


def validate_uploads(documents):
    """Bounded local metadata probes only; no rendering, OCR or API calls."""
    from pdf_content_benchmark.execution import PDF_PROBE_LOCK
    import pymupdf as fitz
    if not 1 <= len(documents) <= 200:
        raise ValueError("Upload between 1 and 200 PDF documents")
    result, seen = [], set()
    for index, document in enumerate(documents, 1):
        data = document["pdf_bytes"]
        if not data or len(data) > 100 * 1024 * 1024:
            raise ValueError("Each PDF must be between 1 byte and 100 MB")
        sha = digest(data)
        if sha in seen:
            raise ValueError("The same PDF was uploaded twice; select one copy")
        with PDF_PROBE_LOCK, fitz.open(stream=data, filetype="pdf") as pdf:
            if pdf.needs_pass or not 1 <= len(pdf) <= 1000:
                raise ValueError("Upload an unlocked PDF with 1–1,000 pages")
            count = len(pdf)
        seen.add(sha)
        result.append({"source_id": f"D{index:03d}", "filename": Path(document["filename"]).name,
                       "pdf_sha256": sha, "total_pdf_pages": count, "bytes": len(data)})
    return result


def verify_artifacts(directory, output):
    root = Path(directory).resolve()
    for relative, expected in output.get("artifact_hashes", {}).items():
        path = (root / relative).resolve()
        if root not in path.parents or not path.is_file() or digest(path.read_bytes()) != expected:
            raise ValueError(f"PDF extraction artifact changed or is missing: {relative}")


def import_paths(output, documents, destination):
    """Maintain original IDs/order and explicit page coverage for failed siblings."""
    from .storage import atomic_bytes
    rows = {row["source_id"]: row for row in output["documents"]}
    paths = []
    for document in documents:
        row = rows[document["source_id"]]
        if row.get("assembled_path"):
            paths.append(Path(row["assembled_path"]))
            continue
        folder = Path(destination) / document["source_id"]
        content = {"schema_version": "pdf-content-v1", "document_id": "PDF-" + document["pdf_sha256"][:16],
            "filename": document["filename"], "pdf_sha256": document["pdf_sha256"],
            "total_pdf_pages": document["total_pdf_pages"], "bbox_coordinate_system": "PDF points; unavailable",
            "pages": [{"schema_version": "pdf-content-v1", "pdf_page_number": n, "printed_page_label": None,
                "status": "failed", "blocks": [], "uncertainty_notes": ["PDF extraction failed: " + row.get("error", "See upstream diagnostics")]}
                for n in range(1, document["total_pdf_pages"] + 1)]}
        atomic_bytes(folder / "source.pdf", Path(document["source_pdf_path"]).read_bytes())
        atomic_json(folder / "assembled.json", content)
        paths.append(folder / "assembled.json")
    return paths


class LoggedContentClient:
    """Wrap each physical SDK request, including retries and Claude Messages."""
    def __init__(self, client, *, parameters, context, document, call_context, clean):
        self.client, self.parameters, self.context = client, parameters, context
        self.document, self.call_context, self.clean = document, call_context, clean
        self.responses = SimpleNamespace(create=lambda **body: self.call("responses", body))
        self.messages = SimpleNamespace(create=lambda **body: self.call("messages", body))

    def call(self, endpoint, body):
        from pdf_content_benchmark.adapters import usage_snapshot, classify_error
        context, model = self.context, body["model"]
        provider = self.parameters.provider
        context["before_call"](provider=provider, model=model)
        event = getattr(self.call_context, "event", {})
        identity = "pdf-" + uuid.uuid4().hex
        directory = context["run_dir"]
        request = {"provider": provider, "endpoint": endpoint, "body": self.clean(body)}
        request_path = directory / "requests" / f"{identity}.json"
        atomic_json(request_path, request)
        call_path = directory / "calls" / f"{identity}.json"
        call = {"call_id": identity, "request_id": identity, "attempt": event.get("attempt", 1),
                "started_at": utc_now(), "status": "running", "provider": provider, "model": model,
                "agent": event.get("stage") or "pdf_content_extraction", "stage": "pdf",
                "source_id": self.document["source_id"], "page_ids": event.get("page_ids", []),
                "parameters": self.parameters.snapshot(), "input_file": str(request_path.relative_to(directory)),
                "input_sha256": digest(request), "usage": None, "response": None, "parsed_response": None}
        from .network import POLICY
        call["network_policy"] = dict(POLICY)
        atomic_json(call_path, call)
        logger, began = context["logger"], time.perf_counter()
        logger.log_event(pipeline_stage="pdf", event_type="API_REQUEST_STARTED", status="RUNNING",
            source_id=call["source_id"], request_id=identity, attempt_number=call["attempt"],
            page_ids=call["page_ids"], summary=f"PDF content: {provider} / {model}",
            payload={"call_file": str(call_path.relative_to(directory)), "input_sha256": call["input_sha256"]})
        failure = None
        try:
            response = getattr(self.client, endpoint).create(**body)
            if endpoint == "messages":
                from pdf_content_benchmark.providers import normalize_claude_response
                normalized = normalize_claude_response(response)
            else:
                normalized = response
            raw = (response if isinstance(response, dict) else response.model_dump(mode="json")
                   if hasattr(response, "model_dump") else vars(response))
            call.update(status="succeeded", response=self.clean(raw), usage=usage_snapshot(normalized),
                        model_returned=getattr(normalized, "model", None))
            return response
        except BaseException as exc:
            failure = exc
            from .network import failure_details
            call.update(status="failed", error=self.clean(str(exc)), error_category=classify_error(exc),
                        transport_diagnostics=self.clean(failure_details(exc)))
            raise
        finally:
            call.update(completed_at=utc_now(), duration_seconds=time.perf_counter() - began)
            atomic_json(call_path, call)
            instructions = body.get("instructions", body.get("system", ""))
            if not isinstance(instructions, str):
                instructions = json.dumps(instructions, ensure_ascii=False)
            from .audit_inputs import compact_audit_payload
            logged_request = compact_audit_payload(request, str(request_path.relative_to(directory)), call['input_sha256'])
            logger.log_agent_call(request_id=identity, attempt_number=call["attempt"],
                status="FAILED" if failure else "SUCCEEDED", agent_number=0, agent_name=call["agent"],
                operating_mode="pdf_content_only", pipeline_stage="pdf", agent_rule_version="content-engine",
                model_name=model, model_configuration=self.parameters.snapshot(),
                instructions=instructions, structured_input=logged_request,
                raw_response=call["response"], parsed_response=None,
                state_before=None, state_after=None,
                validation_result={"usage": call["usage"], "duration_seconds": call["duration_seconds"],
                                   "network_policy": call["network_policy"],
                                   "transport_diagnostics": call.get("transport_diagnostics"),
                                   "schema_validation": "Recorded separately by the content engine"},
                source_id=call["source_id"], document_name=self.document["filename"], page_ids=call["page_ids"],
                error={"type": type(failure).__name__, "message": call.get("error")} if failure else None)

    def close(self):
        self.client.close()


def run_pdf_stage(documents, context, *, api_keys, client_factory=None, engine=None):
    if context['settings']['pdf_extraction'].get('backend') == 'local':
        from .local_pdf_stage import run_local
        return run_local(documents, context)
    from pdf_content_benchmark.efficient import run_efficient
    from pdf_content_benchmark.execution import BatchResources
    from .network import ClientPool
    from pdf_content_benchmark.progress_view import RunProgress
    engine = engine or run_efficient
    settings = context["settings"]["pdf_extraction"]
    directory, stage_dir = context["run_dir"], context["stage_dir"]
    stage_dir.mkdir(parents=True, exist_ok=True)
    call_context, progress_lock = threading.local(), threading.RLock()
    clients = ClientPool(api_keys, client_factory)
    states = {d["source_id"]: {"source_id": d["source_id"], "filename": d["filename"], "status": "pending",
              "total_pdf_pages": d["total_pdf_pages"], "pages": {}} for d in documents}
    progress_path = stage_dir / "progress.json"
    def clean(value):
        encoded = json.dumps(sanitize_for_audit(value), ensure_ascii=False)
        for key in api_keys.values():
            if key:
                encoded = encoded.replace(key, "[REDACTED]")
        return json.loads(encoded)
    def checkpoint():
        atomic_json(progress_path, {"updated_at": utc_now(), "documents": list(states.values())})
    def entry(role):
        model = settings[role]["model"]
        return {**context["pricing"]["models"][model], "case_id": "C0001"}
    def process(document, resources):
        identity = document["source_id"]
        state = states[identity]
        # Resume completed siblings from a previous interrupted/failed attempt.
        prior_paths = sorted((directory / "stages/pdf").glob("attempt-*/artifacts/progress.json"), reverse=True)
        for prior in prior_paths if context.get("reuse_pdf_results", True) else []:
            if prior == progress_path:
                continue
            for row in read_json(prior)["documents"]:
                if row["source_id"] == identity and row.get("status") == "completed" and row.get("assembled_path") and row.get("pdf_sha256") == document["pdf_sha256"]:
                    verify_artifacts(directory, row)
                    with progress_lock:
                        states[identity] = {**row, "resumed_from": str(prior)}
                        checkpoint()
                    return states[identity]
        tracker = RunProgress(["C0001"], two_pass=True, automatic_delivery=True)
        def progress(event):
            call_context.event = event
            if event.get("phase") != "waiting":
                context["check_cancel"]()
            with progress_lock:
                tracker.update(event)
                state.update(status="running", message=clean(event.get("message", "")),
                    fraction=tracker.fraction, pages={str(n): {"final": p.final, "message": p.message,
                        "preparation": p.preparation, "extraction": dict(p.extraction), "audit": p.audit} for n, p in tracker.pages.items()})
                # Heartbeats are transient UI state; completed events go in the full journal.
                checkpoint()
                if event.get("phase") not in {"waiting", "request_started"}:
                    context["logger"].log_event(pipeline_stage="pdf", event_type="PDF_PROGRESS", status="RUNNING",
                        source_id=identity, summary=clean(event.get("message", event.get("phase", "PDF progress"))), payload=clean(event))
        def factory(key, params):
            provider = params.provider
            client = clients.borrow(params)
            return LoggedContentClient(client, parameters=params, context=context, document=document,
                                       call_context=call_context, clean=clean)
        context["check_cancel"]()
        try:
            recovery_path = directory / "inputs/pdf-recovery.json"
            recovery = read_json(recovery_path).get("documents", {}).get(identity) if recovery_path.is_file() else None
            selected_engine = engine
            if recovery:
                from functools import partial
                from .content_resume import resume_extraction
                selected_engine = partial(resume_extraction, recovery["seed_directory"])
            run = selected_engine(pdf_bytes=Path(document["source_pdf_path"]).read_bytes(), filename=document["filename"],
                entry=entry("extractor"), parameters=parameters(settings["extractor"]),
                verification_entry=entry("auditor"), verification_parameters=parameters(settings["auditor"]),
                api_key="", client_factory=factory,
                pdf_configuration=PreparationConfiguration(**settings["preparation"]),
                output_root=stage_dir / identity, pricing_snapshot={"models": list(context["pricing"]["models"].values())},
                page_workers=settings["page_workers"], verification_workers=settings["audit_workers"],
                native_text_priority=True, auto_verify=True, progress=progress, execution_resources=resources)
            context["check_cancel"]()
            run_directory = Path(run["directory"])
            assembled = run_directory / "assembled.json"
            if not assembled.is_file():
                raise ValueError("PDF extraction produced no assembled document; inspect its raw run/errors")
            from .importer import _load
            _, _, content, _ = _load(assembled)
            if content["pdf_sha256"] != document["pdf_sha256"] or content["total_pdf_pages"] != document["total_pdf_pages"]:
                raise ValueError("Assembled extraction does not match the uploaded PDF")
            hashes = {str(p.relative_to(directory)): digest(p.read_bytes()) for p in run_directory.rglob("*")
                      if p.is_file() and p.suffix.lower() != ".zip"}
            tracker.finish(run)
            failures = [p["pdf_page_number"] for p in content["pages"] if p["status"] in {"failed", "unreadable"}]
            with progress_lock:
                state.update(status="partial" if failures else "completed", assembled_path=str(assembled),
                    pdf_sha256=document["pdf_sha256"], artifact_hashes=hashes, fraction=1.0,
                    failed_pages=failures, pages={str(n): {"final": p.final, "message": p.message} for n, p in tracker.pages.items()},
                    message="Available PDF content assembled; warnings remain recorded.")
                checkpoint()
            return state
        except Exception as exc:
            with progress_lock:
                state.update(status="failed", error=clean(str(exc)), message="PDF extraction failed; other documents continue.")
                checkpoint()
            context["logger"].log_event(pipeline_stage="pdf", event_type="PDF_DOCUMENT_FAILED", status="FAILED",
                                      source_id=identity, summary=clean(str(exc)))
            return state
    checkpoint()
    document_workers = min(len(documents), settings["document_workers"])
    from contextlib import closing
    with closing(clients), BatchResources(preparation_workers=settings["preparation"]["preparation_workers"],
        page_workers=settings["page_workers"], verification_workers=settings["audit_workers"],
        document_workers=document_workers) as resources:
        context["logger"].log_event(pipeline_stage="pdf", event_type="PDF_EXECUTION_LIMITS", status="RUNNING",
            summary=f"Sharing page capacity across {document_workers} actual document workers.",
            payload={"actual_document_workers": document_workers, "configured_document_workers": settings["document_workers"],
                     "extraction_page_workers": settings["page_workers"], "audit_page_workers": settings["audit_workers"],
                     "per_document_extraction_window": resources.page_window,
                     "per_document_audit_window": resources.verification_window})
        with ThreadPoolExecutor(max_workers=document_workers) as pool:
            futures = [pool.submit(process, document, resources) for document in documents]
            rows = [future.result() for future in as_completed(futures)]
    rows.sort(key=lambda row: row["source_id"])
    failed = sum(row["status"] == "failed" for row in rows)
    partial = sum(row["status"] == "partial" for row in rows)
    return {"stage": "pdf", "documents": rows, "partial": bool(failed or partial),
            "source_paths": [row["assembled_path"] for row in rows if row.get("assembled_path")],
            "artifact_hashes": {key: value for row in rows for key, value in row.get("artifact_hashes", {}).items()},
            "summary": {"documents": len(rows), "failed": failed, "partial": partial + (1 if failed and failed < len(rows) else 0),
                        "completed": len(rows) - failed - partial}}
