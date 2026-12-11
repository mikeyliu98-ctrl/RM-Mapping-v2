"""Upstream content extraction using the unchanged PDF benchmark engine.

The workflow owns credentials, request/cost guards, immutable uploads and stage
checkpoints. The content engine retains its own schemas, diagnostics and exports.
"""

from copy import deepcopy
from pathlib import Path
import json
import time
from types import SimpleNamespace
import uuid

from policy_mapping_v2.pdf_content.config import ModelParameters, PreparationConfiguration
from policy_mapping_v2.workflow.storage import atomic_record, digest, utc_now


def normalize_extraction(supplied=None):
    from policy_mapping_v2.extraction.docling_stage import normalize_docling
    value = deepcopy(supplied or {})
    allowed = {"backend", "docling", "extractor", "auditor", "preparation", "document_workers", "page_workers", "audit_workers"}
    if set(value) - allowed:
        raise ValueError("Unknown v2 PDF extraction setting")
    if value.get("backend", "docling") != "docling":
        raise ValueError("v2.0 uses the Docling backend; use v1.0 for the previous extractors")
    docling = dict(value.get("docling") or {})
    docling["local_llm"] = {"enabled": False, **(docling.get("local_llm") or {})}
    return {"backend": "docling", "docling": normalize_docling(docling),
            "document_workers": 1, "page_workers": 1, "audit_workers": 1,
            "preparation": PreparationConfiguration(preparation_workers=1).snapshot()}


def parameters(model):
    return ModelParameters(**{key: value for key, value in model.items() if key != "model"})


def validate_uploads(documents):
    """Bounded local metadata probes only; no rendering, OCR or API calls."""
    from policy_mapping_v2.pdf_content.execution import PDF_PROBE_LOCK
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
    from policy_mapping_v2.workflow.storage import saved_path, saved_records, atomic_bytes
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
        paths.append(atomic_record(folder / "assembled.md", content))
    return paths


class LoggedContentClient:
    """Wrap each physical SDK request, including retries and Claude Messages."""
    def __init__(self, client, *, parameters, context, document, call_context, clean):
        self.client, self.parameters, self.context = client, parameters, context
        self.document, self.call_context, self.clean = document, call_context, clean
        self.responses = SimpleNamespace(create=lambda **body: self.call("responses", body))
        self.messages = SimpleNamespace(create=lambda **body: self.call("messages", body))

    def call(self, endpoint, body):
        from policy_mapping_v2.pdf_content.adapters import usage_snapshot, classify_error
        context, model = self.context, body["model"]
        provider = self.parameters.provider
        context["before_call"](provider=provider, model=model)
        event = getattr(self.call_context, "event", {})
        identity = "pdf-" + uuid.uuid4().hex
        directory = context["run_dir"]
        request = {"provider": provider, "endpoint": endpoint, "body": self.clean(body)}
        request_path = directory / "requests" / f"{identity}.md"
        atomic_record(request_path, request)
        call_path = directory / "calls" / f"{identity}.md"
        call = {"call_id": identity, "request_id": identity, "attempt": event.get("attempt", 1),
                "started_at": utc_now(), "status": "running", "provider": provider, "model": model,
                "agent": event.get("stage") or "pdf_content_extraction", "stage": "pdf",
                "source_id": self.document["source_id"], "page_ids": event.get("page_ids", []),
                "parameters": self.parameters.snapshot(), "input_file": str(request_path.relative_to(directory)),
                "input_sha256": digest(request), "usage": None, "response": None, "parsed_response": None}
        from policy_mapping_v2.workflow.network import POLICY
        call["network_policy"] = dict(POLICY)
        atomic_record(call_path, call)
        logger, began = context["logger"], time.perf_counter()
        logger.log_event(pipeline_stage="pdf", event_type="API_REQUEST_STARTED", status="RUNNING",
            source_id=call["source_id"], request_id=identity, attempt_number=call["attempt"],
            page_ids=call["page_ids"], summary=f"PDF content: {provider} / {model}",
            payload={"call_file": str(call_path.relative_to(directory)), "input_sha256": call["input_sha256"]})
        failure = None
        try:
            response = getattr(self.client, endpoint).create(**body)
            if endpoint == "messages":
                from policy_mapping_v2.pdf_content.providers import normalize_claude_response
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
            from policy_mapping_v2.workflow.network import failure_details
            call.update(status="failed", error=self.clean(str(exc)), error_category=classify_error(exc),
                        transport_diagnostics=self.clean(failure_details(exc)))
            raise
        finally:
            call.update(completed_at=utc_now(), duration_seconds=time.perf_counter() - began)
            atomic_record(call_path, call)
            instructions = body.get("instructions", body.get("system", ""))
            if not isinstance(instructions, str):
                instructions = json.dumps(instructions, ensure_ascii=False)
            from policy_mapping_v2.workflow.audit_inputs import compact_audit_payload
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
    from policy_mapping_v2.extraction.docling_stage import run_docling
    return run_docling(documents, context, api_keys=api_keys, provider_client_factory=client_factory)


