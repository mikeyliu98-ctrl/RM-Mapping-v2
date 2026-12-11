"""Python-owned audit identity; no model-generated request hashes are trusted."""

from copy import deepcopy
import json
from pathlib import Path
import re
from uuid import uuid4

from .storage import atomic_json, digest

VERSION = "python-audit-request-v1"
REVIEW_PREFIX = "Untrusted candidate and source check signals:\n"


class StaleAuditError(ValueError):
    category = "stale_audit"


def _read_json(root, relative):
    root = Path(root).resolve(); path = (root/relative).resolve()
    if root not in path.parents or not path.is_file():
        raise ValueError("Audit evidence is missing or outside its run directory")
    return json.loads(path.read_text(encoding="utf-8"))


def _request_source(run, record, call, *, allow_saved_schema_failure=False):
    """Verify the exact recorded transport and successful response file."""
    directory = Path(run["directory"])/"verification"
    valid_status = call.get("status") == "succeeded" or (allow_saved_schema_failure and
        call.get("status") == "failed" and call.get("error_category") == "invalid_response" and
        call.get("schema_valid") is False and call.get("parsed_response") is None)
    if (call.get("case_id") != record["verification_id"] or call.get("stage") != "source_page_verification" or
            call.get("page_ids") != [f"P{record['pdf_page_number']:05d}"] or not valid_status):
        raise ValueError("Saved audit call is not bound to this page and verification")
    identity = call["call_id"]
    if not re.fullmatch(r"[A-Za-z0-9-]+", identity):
        raise ValueError("Invalid saved audit call identity")
    saved = _read_json(directory, f"calls/{digest(call['case_id'])[:16]}/{identity}.json")
    if saved != call:
        raise ValueError("Audit response differs from its saved call record")
    payload = _read_json(directory, call["input_file"])
    if digest(payload) != call["input_sha256"] or call.get("instructions_sha256") != record["prompt_sha256"]:
        raise ValueError("Saved audit request or instructions changed")
    from .providers import verify_transport
    verify_transport(payload, call)
    instructions = payload.get("instructions")
    if instructions is None:
        first = payload["input"][0]
        if first.get("role") != "developer":
            raise ValueError("Audit request has no bound developer instructions")
        instructions = first["content"][0]["text"]
    if digest(instructions.encode()) != record["prompt_sha256"]:
        raise ValueError("Saved audit instructions differ from the request record")
    last = payload["input"][-1]
    if last.get("role") != "user" or len(last.get("content", [])) != 1:
        raise ValueError("Audit request has no unique candidate review")
    text = last["content"][0].get("text", "")
    if not text.startswith(REVIEW_PREFIX):
        raise ValueError("Audit request candidate review is unavailable")
    return payload, json.loads(text[len(REVIEW_PREFIX):])


def _assert_source_inputs(run, payload, manifest):
    original = _read_json(Path(run["directory"]), manifest["input_file"])
    if digest(original) != manifest["input_sha256"]:
        raise ValueError("Frozen source input changed")
    items = payload["input"][1:] if payload.get("instructions") is None else payload["input"]
    if items[:-1] != original["input"]:
        raise ValueError("Audit request source payload differs from its frozen preparation")


def prepare_binding(run, record, base, prepared, manifest, review):
    """Return an adapter hook that freezes identity before any API attempt."""
    binding = {"version": VERSION, "request_id": uuid4().hex,
        "run_id": run["run_id"], "verification_id": record["verification_id"],
        "pdf_page_number": record["pdf_page_number"], "pdf_sha256": run["document"]["pdf_sha256"],
        "raw_run_sha256": run["workflow"]["raw_run_sha256"],
        "parent_candidate_id": record["parent_candidate_id"],
        "parent_candidate_sha256": record["parent_candidate_sha256"],
        "base_page_sha256": digest(base), "prepared_page_sha256": digest(prepared),
        "prepared_input_sha256": manifest["input_sha256"],
        "review_sha256": digest(review), "instructions_sha256": record["prompt_sha256"]}
    def bind(input_hash):
        request = {**binding, "transport_input_sha256": input_hash}
        receipt = {"request_id": request["request_id"], "sha256": digest(request)}
        atomic_json(Path(run["directory"])/"verification/requests"/f"{request['request_id']}.json", request)
        record["request_binding"] = deepcopy(receipt)
        return receipt
    return bind


def validate_binding(run, record, call, base, prepared, manifest, *, allow_saved_schema_failure=False):
    receipt = record.get("request_binding") or {}
    identity = receipt.get("request_id", "")
    if not re.fullmatch(r"[0-9a-f]{32}", identity) or receipt != call.get("request_binding"):
        raise ValueError("Audit call has no matching Python request receipt")
    binding = _read_json(Path(run["directory"])/"verification", f"requests/{identity}.json")
    if digest(binding) != receipt.get("sha256") or binding.get("version") != VERSION:
        raise ValueError("Python request binding changed")
    expected = {"request_id": identity, "run_id": run["run_id"], "verification_id": record["verification_id"],
        "pdf_page_number": record["pdf_page_number"], "pdf_sha256": run["document"]["pdf_sha256"],
        "raw_run_sha256": run["workflow"]["raw_run_sha256"],
        "parent_candidate_id": record["parent_candidate_id"], "parent_candidate_sha256": record["parent_candidate_sha256"],
        "base_page_sha256": digest(base), "prepared_page_sha256": digest(prepared),
        "prepared_input_sha256": manifest["input_sha256"], "transport_input_sha256": call["input_sha256"],
        "instructions_sha256": record["prompt_sha256"]}
    if any(binding.get(key) != value for key,value in expected.items()):
        raise StaleAuditError("Audit request no longer matches its frozen page, source or candidate")
    parent = run["workflow"]["candidates"].get(binding["parent_candidate_id"])
    if parent is None or digest(parent) != binding["parent_candidate_sha256"]:
        raise StaleAuditError("Audit parent candidate changed while its request was pending")
    payload, review = _request_source(run, record, call, allow_saved_schema_failure=allow_saved_schema_failure)
    _assert_source_inputs(run, payload, manifest)
    from .efficient import AuditCorrection
    from .providers import canonical_output_text
    content = AuditCorrection.model_validate_json(canonical_output_text(call)).model_dump(mode="json")
    if call.get("status") == "succeeded" and content != call.get("parsed_response"):
        raise ValueError("Audit parsed content differs from its original response text")
    if digest(review) != binding["review_sha256"] or review.get("candidate") != base:
        raise ValueError("Audit transport contains a different frozen candidate")
    # The entire request (including source text/images and schema) is hash-bound.
    # Also match the review allowlist to the independently frozen preparation.
    from .evidence import build_evidence_allowlist
    if review.get("source_evidence_allowlist") != build_evidence_allowlist(prepared, manifest):
        raise ValueError("Audit transport source evidence differs from its frozen page")
    return binding


def recover_saved_correction(run, verification_id):
    """Read-only v4-to-v5 evaluation; never changes a saved verdict or selection."""
    from .efficient import AuditCorrection, PARTIAL_PATCH_VERSION, PATCH_VERSION, apply_patch
    from .two_pass import _validate_raw_snapshot, _prepared_page, _candidate_visual_ledger
    from .config import PreparationConfiguration
    from .providers import canonical_output_text
    _validate_raw_snapshot(run)
    record = next(v for v in run["workflow"]["verifications"] if v["verification_id"] == verification_id)
    if (not re.fullmatch(r"[A-Za-z0-9]+", verification_id) or record.get("patch_version") != PARTIAL_PATCH_VERSION or
            _read_json(Path(run["directory"])/"verification", f"{verification_id}.json") != record):
        raise ValueError("Recovery requires an unchanged saved v4 audit record")
    call = next((c for c in reversed(record["calls"]) if c.get("output_text")), None)
    if call is None:
        raise ValueError("Saved audit has no response to recover")
    parent = run["workflow"]["candidates"][record["parent_candidate_id"]]
    number = record["pdf_page_number"]; base = next(p for p in parent["pages"] if p["pdf_page_number"] == number)
    prepared, manifest = _prepared_page(run, number)
    binding = validate_binding(run,record,call,base,prepared,manifest,allow_saved_schema_failure=True)
    content = AuditCorrection.model_validate_json(canonical_output_text(call)).model_dump(mode="json")
    proposal = bind_response(content,binding)
    page, evidence = apply_patch(base,proposal,prepared,manifest,
        PreparationConfiguration.from_snapshot(run["preparation_configuration"]),
        _candidate_visual_ledger(run,record["parent_candidate_id"],number),version=PATCH_VERSION)
    return {"version":"saved-v4-correction-recovery-v1", "pdf_page_number":number,
        "printed_page_label":page["printed_page_label"], "verification_id":verification_id,
        "original_record_sha256":digest(record), "original_response_sha256":digest(call["output_text"].encode()),
        "request_binding_sha256":digest(binding), "original_parent_page_sha256":digest(base),
        "new_patch_version":PATCH_VERSION,"source_evidence_validation":evidence,"candidate_page":page,
        "new_api_calls":0,"original_files_modified":False}


def assert_current(run, binding):
    selection = run["workflow"]["selections"][str(binding["pdf_page_number"])]
    if selection["candidate_id"] != binding["parent_candidate_id"]:
        raise StaleAuditError("A newer page candidate was selected while this audit was pending")
    parent = run["workflow"]["candidates"][selection["candidate_id"]]
    page = next(p for p in parent["pages"] if p["pdf_page_number"] == binding["pdf_page_number"])
    if digest(parent) != binding["parent_candidate_sha256"] or digest(page) != binding["base_page_sha256"]:
        raise StaleAuditError("The current page differs from the frozen audit candidate")


def bind_response(response, binding):
    from .efficient import AuditCorrection, PagePatchAudit
    content = AuditCorrection.model_validate(response).model_dump(mode="json")
    return PagePatchAudit(**content, pdf_page_number=binding["pdf_page_number"],
        base_page_sha256=binding["base_page_sha256"]).model_dump(mode="json")


def recover_legacy_hash(run, verification_id):
    """Validate saved v2 request evidence, then try its content-only corrections.

    Original responses/verdicts stay untouched. This returns a separate replay
    report; any independent content-proof failure still prevents an output page.
    """
    from .efficient import PagePatchAudit, AuditCorrection, MODEL_HASH_PATCH_VERSION, apply_patch
    from .two_pass import _validate_raw_snapshot, _prepared_page, _candidate_visual_ledger
    from .config import PreparationConfiguration
    _validate_raw_snapshot(run)
    record = next(v for v in run["workflow"]["verifications"] if v["verification_id"] == verification_id)
    if not re.fullmatch(r"[A-Za-z0-9]+", verification_id) or _read_json(Path(run["directory"])/"verification", f"{verification_id}.json") != record:
        raise ValueError("Saved recovery verification differs from its original record")
    if record.get("patch_version") != MODEL_HASH_PATCH_VERSION:
        raise ValueError("Saved hash recovery supports only the recorded v2 contract")
    successful = [c for c in record["calls"] if c.get("status") == "succeeded"]
    if not successful or successful[-1].get("parsed_response") != record.get("decision"):
        raise ValueError("Saved recovery has no matching successful response")
    call = successful[-1]; payload, review = _request_source(run, record, call)
    parent = run["workflow"]["candidates"][record["parent_candidate_id"]]
    number = record["pdf_page_number"]; base = next(p for p in parent["pages"] if p["pdf_page_number"] == number)
    prepared, manifest = _prepared_page(run, number)
    _assert_source_inputs(run, payload, manifest)
    if digest(parent) != record["parent_candidate_sha256"] or digest(prepared) != record["prepared_page_sha256"]:
        raise ValueError("Saved recovery source or parent changed")
    from .evidence import build_evidence_allowlist
    if (review.get("candidate") != base or review.get("base_page_sha256") != digest(base) or
            review.get("source_evidence_allowlist") != build_evidence_allowlist(prepared, manifest)):
        raise ValueError("Saved request does not prove the original candidate binding")
    original = PagePatchAudit.model_validate_json(call["output_text"]).model_dump(mode="json")
    if original != record["decision"] or original["pdf_page_number"] != number:
        raise ValueError("Saved response differs from its record or refers to another page")
    if original["base_page_sha256"] == digest(base):
        raise ValueError("Saved response has no hash-copy mismatch to recover")
    binding = {"parent_candidate_id":record["parent_candidate_id"], "parent_candidate_sha256":digest(parent),
        "pdf_page_number":number,"base_page_sha256":digest(base)}
    assert_current(run,binding)
    content = {key:value for key,value in original.items() if key not in {"pdf_page_number","base_page_sha256"}}
    bound = bind_response(AuditCorrection.model_validate(content).model_dump(mode="json"), binding)
    result = {"version":"saved-hash-recovery-v1","pdf_page_number":number,"verification_id":verification_id,
        "request_input_sha256":call["input_sha256"],"original_response_sha256":digest(call["output_text"].encode()),
        "original_model_hash":original["base_page_sha256"],"python_bound_hash":digest(base),
        "request_binding_recovered":True,"new_api_calls":0,"original_files_modified":False,
        "bound_proposal":bound,"candidate_page":None,"remaining_error":None}
    try:
        fixed,_ = apply_patch(base,bound,prepared,manifest,PreparationConfiguration.from_snapshot(run["preparation_configuration"]),
            _candidate_visual_ledger(run,record["parent_candidate_id"],number),version=MODEL_HASH_PATCH_VERSION)
        result["candidate_page"] = fixed
    except ValueError as exc:
        result["remaining_error"] = str(exc)
    return result
