"""Durable one-click and individually runnable policy-mapping stages.

The same execution path serves the UI, scripts, and tests. Settings and source
versions are immutable within a run. Stage reruns append attempts and invalidate
descendants; a process lock prevents concurrent writers, including across app
restarts. Credentials exist only in the active worker's memory.
"""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime
import math
from pathlib import Path
import re
import threading
import time
import uuid
import zipfile

from audit_logging import sanitize_for_audit
from config import AgentModelConfiguration
from . import __version__
from .catalog import cost_summary, pricing_snapshot
from .errors import WorkflowBudgetReached, WorkflowStopped
from .logbook import DurableAuditLogger, read_journal
from .storage import atomic_bytes, atomic_json, digest, file_digest, read_json, utc_now

ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = ROOT.parent.parent
OUTPUTS = ROOT / "outputs"
STAGES = [
    {"id": "pdf", "label": "1 · PDF content extraction and audit", "requires": [],
     "description": "Prepare PDFs locally, extract native text or use the selected model, audit flagged pages and assemble JSON with Python."},
    {"id": "import", "label": "2 · Lock extracted content", "requires": ["pdf"],
     "description": "Freeze pages, blocks, tables, source warnings and document hashes locally."},
    {"id": "actions", "label": "3 · Policy Actions · Agent 1", "requires": ["import"],
     "description": "Search every page independently for atomic qualitative policy measures."},
    {"id": "targets", "label": "4 · Policy Targets · Agent 2", "requires": ["import"],
     "description": "Search every page independently for quantitative policy commitments."},
    {"id": "evidence", "label": "5 · Evidence gates and visual source audit",
     "requires": ["actions", "targets"],
     "description": "Python checks source provenance; Agent 5 independently confirms image-derived table evidence."},
    {"id": "mapping", "label": "6 · Roadmap matching and precision validation · Agents 3–5",
     "requires": ["evidence"],
     "description": "Compare full Roadmap criteria, test competing matches, and apply Agent 5 gates."},
    {"id": "closure", "label": "7 · Omission and zero-row checks · Agent 5",
     "requires": ["mapping"],
     "description": "Challenge missing candidates and reroute them through normal extraction/matching/validation."},
    {"id": "export", "label": "8 · Reconcile and export · Python", "requires": ["closure"],
     "description": "Produce the two analytical sheets, full logbook, coverage, JSON and delivery ZIP."},
]
_STAGE_BY_ID = {stage["id"]: stage for stage in STAGES}
SUCCESS = {"completed", "completed_with_warnings"}
CONTINUABLE = SUCCESS | {"partial"}
_STATE_LOCK = threading.RLock()
_JOBS = {}


def normalize_settings(settings=None):
    from .profiles import LATEST_PROFILE
    supplied = deepcopy(settings or {})
    allowed = {"agents", "profile", "include_images", "budget_usd", "max_api_calls", "table_reader", "pdf_extraction", "omission_audit_max_passes", "policy_page_workers", "policy_request_timeout_ceiling_seconds", "targeted_omission_follow_up"}
    if set(supplied) - allowed:
        raise ValueError("Unknown settings; credentials must be supplied only to start_run")
    agents = {}
    supplied_agents = dict(supplied.get("agents", {}))
    reader = dict(supplied.get("table_reader", {}))
    reader_enabled = reader.pop("enabled", True)
    provider5 = supplied_agents.get("agent5", {}).get("provider", "openai")
    reader.setdefault("provider", provider5)
    reader.setdefault("model", "gpt-6-luna" if reader["provider"] == "openai" else "claude-haiku-5-5")
    reader.setdefault("reasoning_effort", "high")
    supplied_agents["table_reader"] = reader
    for number in range(1, 7):
        identity = f"agent{number}" if number <= 5 else "table_reader"
        agent = supplied_agents.get(identity, {})
        if set(agent) - {"provider", "model", "reasoning_effort", "max_output_tokens", "timeout_seconds",
                         "attempts", "claude_workspace_id"}:
            raise ValueError("Unknown agent setting; API keys cannot be saved in settings")
        provider = agent.get("provider", "openai")
        if provider not in {"openai", "claude"}:
            raise ValueError("Choose OpenAI or Claude")
        model = agent.get("model") or ("claude-haiku-5-5" if provider == "claude" else "gpt-6-luna")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{1,127}", model):
            raise ValueError("Invalid model ID")
        if model.startswith("claude-") != (provider == "claude"):
            raise ValueError("Selected model does not belong to the selected API provider")
        effort = agent.get("reasoning_effort", "high" if number == 5 else "low")
        if effort in {"API default", "default", ""}:
            effort = None
        if effort not in {None, "none", "low", "medium", "high", "xhigh", "max"}:
            raise ValueError("Unsupported reasoning effort")
        if provider == "claude" and effort == "none":
            raise ValueError("Use API default rather than 'none' for Claude")
        normalized = {"provider": provider, "model": model, "reasoning_effort": effort,
                      "max_output_tokens": int(agent.get("max_output_tokens", 32000)),
                      "timeout_seconds": float(agent.get("timeout_seconds", 600)),
                      "attempts": int(agent.get("attempts", 2))}
        if not 1 <= normalized["attempts"] <= 5 or not 1 <= normalized["max_output_tokens"] <= 128000:
            raise ValueError("Choose 1–5 attempts and a positive output limit up to 128,000 tokens")
        if not 1 <= normalized["timeout_seconds"] <= 1800:
            raise ValueError("Timeout must be between 1 and 1800 seconds")
        workspace = agent.get("claude_workspace_id")
        if workspace:
            if provider != "claude" or not re.fullmatch(r"wrkspc_[A-Za-z0-9_-]+", workspace):
                raise ValueError("Invalid Claude workspace")
            normalized["claude_workspace_id"] = workspace
        agents[identity] = normalized
    budget = supplied.get("budget_usd")
    if budget is not None and (type(budget) not in {int, float} or not math.isfinite(budget) or budget <= 0):
        raise ValueError("Budget must be a positive finite USD amount")
    max_calls = supplied.get("max_api_calls", 5000)
    if type(max_calls) is not int or not 1 <= max_calls <= 100000:
        raise ValueError("Maximum API calls must be 1–100,000")
    omission_passes = supplied.get('omission_audit_max_passes', 3)
    if type(omission_passes) is not int or not 1 <= omission_passes <= 10:
        raise ValueError('Omission audit pass limit must be 1–10')
    policy_workers = supplied.get('policy_page_workers', 100)
    timeout_ceiling = supplied.get('policy_request_timeout_ceiling_seconds', 300)
    if timeout_ceiling is not None and (type(timeout_ceiling) is not int or not 1 <= timeout_ceiling <= 1800):
        raise ValueError('Policy request timeout ceiling must be 1–1800 seconds or null')
    if type(policy_workers) is not int or not 1 <= policy_workers <= 100:
        raise ValueError('Concurrent policy pages must be 1–100')
    profile = {"production": "production_v2_6", "updated": "audited_v2_7"}.get(
        supplied.get("profile"), supplied.get("profile", LATEST_PROFILE))
    from .pdf_stage import normalize_extraction
    return {"agents": agents, "profile": profile, "include_images": bool(supplied.get("include_images", False)),
            "budget_usd": budget, "max_api_calls": max_calls, "omission_audit_max_passes": omission_passes,
            "policy_page_workers": policy_workers,
            "targeted_omission_follow_up": bool(supplied.get("targeted_omission_follow_up", False)),
            "policy_request_timeout_ceiling_seconds": timeout_ceiling,
            "pdf_extraction": normalize_extraction(supplied.get("pdf_extraction")),
            "table_reader": {"enabled": bool(reader_enabled), **agents.pop("table_reader")}}


def _model_configuration(settings):
    return AgentModelConfiguration(**{
        f"agent_{i}_{key}": settings["agents"][f"agent{i}"][source] or "none"
        for i in range(1, 6) for key, source in (("model", "model"), ("reasoning", "reasoning_effort"))})


def _code_provenance():
    paths = [PROJECT_ROOT / name for name in (
        "policy_mapping_workflow/retention.py", "policy_mapping_workflow/closure_results.py",
        "policy_mapping_workflow/table_context.py", "policy_mapping_workflow/source_metadata.py",
        "orchestrator.py", "schemas.py", "config.py", "deterministic_validator.py", "reconciliation.py",
        "knowledge_loader.py", "roadmap_retriever.py", "terminology.py", "audit_logging.py", "artifacts.py",
        "excel_writer.py", "export_validator.py", "knowledge/roadmap_actions.json")]
    for folder in ("agents", "document_processing", "policy_mapping_workflow", "local_pdf_extraction"):
        paths.extend((ROOT if folder == "policy_mapping_workflow" else PROJECT_ROOT / folder).glob("*.py"))
    paths.extend((PROJECT_ROOT / "knowledge/terminology").glob("*.json"))
    from pdf_content_benchmark.storage import code_snapshot
    paths.extend(PROJECT_ROOT / name for name in code_snapshot()["files"])
    paths = list(set(paths))
    files = {str(path.relative_to(PROJECT_ROOT)): digest(path.read_bytes()) for path in sorted(paths)}
    return {"files": files, "sha256": digest(files)}


def _manifest_path(directory):
    return Path(directory) / "manifest.json"


def _save(directory, manifest):
    manifest["updated_at"] = utc_now()
    atomic_json(_manifest_path(directory), manifest)


def _lease(directory):
    from .file_lock import acquire_run_lock
    return acquire_run_lock(directory)


def _is_locked(directory):
    try:
        handle = _lease(directory)
    except RuntimeError:
        return True
    handle.close()
    return False


def _calls(directory):
    return [read_json(path) for path in sorted((Path(directory) / "calls").glob("*.json"))]


def create_run(source_paths, country, settings=None, output_root=None):
    return _create_run(source_paths, country, settings, output_root)


def create_pdf_run(documents, country, settings=None, output_root=None, *, recovery_parent=None):
    """Freeze uploads locally. No OCR or API request runs during creation."""
    return _create_run([], country, settings, output_root, pdf_documents=documents, recovery_parent=recovery_parent)


def _create_run(source_paths, country, settings, output_root, pdf_documents=None, recovery_parent=None,
                policy_recovery_parent=None, reuse_completed_analysis=False, restart_omission=False):
    from model_extraction_benchmark.storage import create_run_directory
    from .importer import import_documents
    from .profiles import freeze_profile
    if not str(country).strip() or not (source_paths or pdf_documents):
        raise ValueError("Upload PDFs or select extracted documents and enter their country")
    settings = normalize_settings(settings)
    if pdf_documents is not None:
        from .pdf_stage import validate_uploads
        uploads = validate_uploads(pdf_documents)
    models = [agent["model"] for agent in settings["agents"].values()] + (
        [settings["table_reader"]["model"]] if settings["table_reader"]["enabled"] else [])
    if pdf_documents is not None:
        if settings['pdf_extraction'].get('backend') == 'local':
            models.append('local-'+settings['pdf_extraction']['local']['model'])
        else:
            models += [settings["pdf_extraction"][key]["model"] for key in ("extractor", "auditor")]
    directory = create_run_directory(output_root or OUTPUTS,
        models, utc_now()).resolve()
    run_id = directory.name
    if pdf_documents is None:
        imported = import_documents([Path(path) for path in source_paths], directory / "inputs")
    else:
        records = []
        for document, record in zip(pdf_documents, uploads):
            path = directory / "inputs/uploads" / record["source_id"] / "source.pdf"
            atomic_bytes(path, document["pdf_bytes"])
            records.append({**record, "source_pdf_path": str(path), "status": "pending"})
        imported = {"documents": records, "warnings": [], "source_hashes": {
            row["source_id"]: {"pdf_sha256": row["pdf_sha256"]} for row in records}}
        atomic_json(directory / "inputs/pdf-inputs.json", imported)
    recovery = None
    if recovery_parent:
        from .content_resume import freeze_recovery
        recovery = freeze_recovery(recovery_parent, directory / "inputs/pdf-recovery", imported["documents"])
        atomic_json(directory / "inputs/pdf-recovery.json", recovery)
    policy_recovery = None
    if policy_recovery_parent:
        from .policy_resume import freeze_policy_recovery
        policy_recovery = freeze_policy_recovery(policy_recovery_parent,
            directory / "inputs/policy-recovery", imported["documents"], settings,
            reuse_completed_analysis=reuse_completed_analysis, restart_omission=restart_omission)
    profile = freeze_profile(settings["profile"], directory / "profile")
    from .network import POLICY as NETWORK_POLICY
    frozen = {"workflow_version": __version__, "country": str(country).strip(), "settings": settings,
              "network_policy": NETWORK_POLICY,
              "pdf_recovery": recovery, "policy_recovery": policy_recovery,
              "source_hashes": imported["source_hashes"], "profile_sha256": profile["sha256"],
              "input_kind": "uploaded_pdfs" if pdf_documents is not None else "saved_extractions",
              "pricing": pricing_snapshot(settings), "code": _code_provenance()}
    atomic_json(directory / "configuration.json", frozen)
    frozen_files = {str(path.relative_to(directory)): file_digest(path)
                    for folder in (directory / "inputs", directory / "profile")
                    for path in sorted(folder.rglob("*")) if path.is_file()}
    frozen_files["configuration.json"] = digest((directory / "configuration.json").read_bytes())
    manifest = {"schema_version": "policy-workflow-v1", "run_id": run_id, "directory": str(directory),
                "country": frozen["country"], "created_at": utc_now(), "status": "ready", "settings": settings,
                "input_kind": frozen["input_kind"],
                "documents": imported["documents"], "warnings": imported.get("warnings", []),
                "configuration_sha256": digest(frozen), "frozen_files": frozen_files,
                "stages": {stage["id"]: {"status": "pending", "attempts": [], "current_attempt": None,
                                           "last_error": ""} for stage in STAGES}}
    logger = DurableAuditLogger.open(directory, run_id=run_id, started_at_utc=manifest["created_at"])
    logger.update_run_summary(country=frozen["country"], rules_version=profile["rules_version"],
                              methodology_version=profile["methodology_version"], workflow_version=__version__,
                              profile_sha256=profile["sha256"], source_hashes=imported["source_hashes"],
                              model_configuration=settings["agents"], pricing_snapshot=frozen["pricing"],
                              table_reader_configuration=settings["table_reader"],
                              pdf_extraction_configuration=settings["pdf_extraction"],
                              code_provenance=frozen["code"])
    logger.log_event(pipeline_stage="pdf" if pdf_documents is not None else "import", event_type="INPUTS_FROZEN", status="PASSED",
                     summary=f"Locked {len(imported['documents'])} document versions and all PDF page inventories.",
                     payload={"source_hashes": imported["source_hashes"], "warnings": imported.get("warnings", [])})
    if pdf_documents is not None:
        logger.checkpoint()
        _save(directory, manifest)
        return directory
    manifest["stages"]["pdf"].update(status="completed", reused_saved_extraction=True)
    # Local import is already a completed, reproducible stage; no API key needed.
    stage_dir = directory / "stages/import/attempt-0001"
    atomic_json(stage_dir / "output.json", imported)
    stage = manifest["stages"]["import"]
    stage.update(status="completed_with_warnings" if imported.get("partial") or imported.get("warnings") else "completed",
                 current_attempt=1, output_path=str(stage_dir / "output.json"),
                 output_sha256=digest((stage_dir / "output.json").read_bytes()))
    stage["attempts"].append({"attempt": 1, "directory": str(stage_dir), "status": stage["status"],
                              "completed_at": utc_now(), "output_sha256": stage["output_sha256"]})
    atomic_json(stage_dir / "attempt.json", stage["attempts"][-1])
    if policy_recovery:
        from .policy_resume import seed_policy_checkpoints
        seed_policy_checkpoints(directory, manifest, policy_recovery, logger)
    logger.checkpoint()
    _save(directory, manifest)
    return directory


def _verify_frozen(directory, manifest, *, check_code=True):
    directory = Path(directory).resolve()
    for filename, expected in manifest["frozen_files"].items():
        path = (directory / filename).resolve()
        if directory not in path.parents or not path.is_file() or file_digest(path) != expected:
            raise ValueError(f"Frozen workflow input changed: {filename}. Create a new workflow.")
    frozen = read_json(directory / "configuration.json")
    # Historical runs started after extraction; represent that completed input
    # choice in memory without rewriting their original saved manifests.
    manifest["stages"].setdefault("pdf", {"status": "completed", "attempts": [],
        "current_attempt": None, "reused_saved_extraction": True, "last_error": ""})
    if digest(frozen) != manifest["configuration_sha256"] or manifest["settings"] != frozen["settings"]:
        raise ValueError("Frozen workflow configuration changed. Create a new workflow.")
    current = _code_provenance()
    if check_code and current != frozen["code"]:
        raise ValueError("Workflow code changed since this run was created. Create a new workflow to use updated code.")
    return frozen


def _recovery_settings(frozen):
    settings = deepcopy(frozen["settings"])
    # Older saved cloud runs omitted the backend field.
    settings.setdefault("pdf_extraction", {}).setdefault("backend", "cloud")
    return settings


def create_recovery_run(run_dir, output_root=None):
    """Locally prepare an updated run; do not start paid work or alter its parent."""
    directory = Path(run_dir).resolve()
    lease = _lease(directory)
    try:
        manifest = read_json(_manifest_path(directory))
        frozen = _verify_frozen(directory, manifest, check_code=False)
        if manifest.get("input_kind") != "uploaded_pdfs":
            raise ValueError("Recovery requires a workflow that started from PDF uploads")
        inputs = read_json(directory / "inputs/pdf-inputs.json")["documents"]
        uploads = [{"filename": d["filename"], "pdf_bytes": Path(d["source_pdf_path"]).read_bytes()} for d in inputs]
        result = create_pdf_run(uploads, frozen["country"], _recovery_settings(frozen), output_root,
                                recovery_parent=directory)
        logger = DurableAuditLogger.open(result, run_id=result.name)
        logger.log_event(pipeline_stage="pdf", event_type="RECOVERY_PREPARED", status="READY",
            summary="Preserved frozen PDF inputs and saved responses; only missing pages need new extraction requests.",
            payload={"parent_run": str(directory), "network_policy": read_json(result / "configuration.json")["network_policy"]})
        logger.checkpoint()
        return result
    finally:
        lease.close()


def create_policy_recovery_run(run_dir, output_root=None, *, omission_audit_max_passes=None,
                               reuse_completed_analysis=False, max_api_calls=None, budget_usd=None,
                               targeted_omission_follow_up=None, restart_omission=False):
    """Keep completed screening and add source images for unresolved pages."""
    directory = Path(run_dir).resolve()
    lease = _lease(directory)
    try:
        manifest = read_json(_manifest_path(directory))
        frozen = _verify_frozen(directory, manifest, check_code=False)
        previous = _previous_outputs(directory, manifest)
        documents = previous.get("import", {}).get("documents", [])
        if not documents:
            raise ValueError("Policy recovery requires a completed content import")
        settings = _recovery_settings(frozen)
        if not (reuse_completed_analysis is True and all(manifest['stages'][stage]['status'] in SUCCESS
                for stage in ('actions','targets'))):
            settings["include_images"] = True
        if omission_audit_max_passes is not None:
            settings['omission_audit_max_passes'] = omission_audit_max_passes
        if max_api_calls is not None:
            settings['max_api_calls'] = max_api_calls
        if budget_usd is not None:
            settings['budget_usd'] = budget_usd
        if targeted_omission_follow_up is not None:
            settings['targeted_omission_follow_up'] = targeted_omission_follow_up
        return _create_run([d["content_path"] for d in documents], frozen["country"], settings,
                           output_root, policy_recovery_parent=directory,
                           reuse_completed_analysis=reuse_completed_analysis, restart_omission=restart_omission)
    finally:
        lease.close()


def load_run(run_dir):
    directory = Path(run_dir).resolve()
    with _STATE_LOCK:
        manifest = read_json(_manifest_path(directory))
        recovery_lease = None
        if manifest.get("status") == "running":
            try:
                recovery_lease = _lease(directory)
            except RuntimeError:
                pass
        if recovery_lease is not None:
            try:
                recovery_log = DurableAuditLogger.open(directory, run_id=manifest["run_id"],
                                                       started_at_utc=manifest["created_at"])
                for stage_id, stage in manifest["stages"].items():
                    if stage["status"] == "running":
                        stage.update(status="interrupted", last_error="Worker stopped before its checkpoint completed.")
                        if stage["attempts"]:
                            stage["attempts"][-1].update(status="interrupted", completed_at=utc_now())
                            atomic_json(Path(stage["attempts"][-1]["directory"]) / "attempt.json", stage["attempts"][-1])
                        recovery_log.log_event(
                            pipeline_stage=stage_id, event_type="WORKER_INTERRUPTED", status="INTERRUPTED",
                            summary="Recovered an unfinished attempt after its worker exited.",
                            payload={"attempt": stage.get("current_attempt"),
                                     "previous_checkpoints_preserved": True})
                for path in (directory / "calls").glob("*.json"):
                    call = read_json(path)
                    if call["status"] == "running":
                        call.update(status="interrupted", completed_at=utc_now(),
                                    error="Worker exited without a response receipt; API charges are unknown.")
                        atomic_json(path, call)
                        recovery_log.log_event(
                            pipeline_stage=call.get("stage", "workflow"), event_type="API_REQUEST_INTERRUPTED",
                            status="UNRESOLVED", request_id=call["request_id"], attempt_number=call["attempt"],
                            summary=call["error"], payload={"call_file": str(path.relative_to(directory))})
                manifest["status"] = "interrupted"
                recovery_log.checkpoint()
                _save(directory, manifest)
            finally:
                recovery_lease.close()
    frozen = read_json(directory / "configuration.json")
    # Older workflows reused extraction before this stage existed.
    manifest["stages"].setdefault("pdf", {"status": "completed", "attempts": [],
        "current_attempt": None, "reused_saved_extraction": True, "last_error": ""})
    # Present historical all-failed source results truthfully without rewriting
    # their immutable attempt artifacts or original recorded manifest state.
    for stage_id, stage in manifest["stages"].items():
        if stage_id == "export":
            continue
        summary = stage.get("attempts", [{}])[-1].get("summary", {}) if stage.get("attempts") else {}
        if summary.get("documents") and summary.get("failed") == summary["documents"] and stage["status"] in SUCCESS:
            stage["recorded_status"] = stage["status"]
            stage["status"] = "failed"
            stage["last_error"] = "All source documents failed this stage; see its saved per-document errors."
    failed_analysis = any(manifest["stages"][key]["status"] in {"failed", "blocked"}
                          for key in ("actions", "targets", "evidence", "mapping", "closure"))
    if failed_analysis and manifest["status"] in SUCCESS:
        manifest["recorded_status"] = manifest["status"]
        manifest["status"] = "failed"
    manifest["cost"] = cost_summary(_calls(directory), frozen["pricing"])
    manifest["api_calls"] = manifest["cost"]["api_calls"]
    return manifest


def list_runs(output_root=None):
    """Read-only picker metadata; never open receipts or recover idle workers.

    Opening a selected workflow calls load_run for its authoritative state and
    costs. Listing history must not hydrate archived/cloud-offloaded payloads.
    """
    rows = []
    for path in sorted(Path(output_root or OUTPUTS).glob("*/manifest.json"), reverse=True):
        row = {"directory": str(path.parent.resolve()), "run_id": path.parent.name,
               "country": "", "status": "saved"}
        try:
            # macOS UF_DATALESS marks a cloud placeholder. Even a small JSON
            # read can otherwise wait indefinitely for the file provider.
            if getattr(path.stat(), "st_flags", 0) & 0x40000000:
                row.update(status="not_loaded", metadata_unavailable=True)
            else:
                saved = read_json(path)
                if not isinstance(saved, dict):
                    raise ValueError("Saved workflow metadata must be a JSON object")
                row.update({key: saved[key] for key in ("country", "status", "created_at", "updated_at")
                            if key in saved})
        except (ValueError, OSError, KeyError) as exc:
            row.update(status="unavailable", last_error=str(sanitize_for_audit(str(exc))))
        rows.append(row)
    return rows


def _descendants(stage_id):
    result = set()
    for stage in STAGES:
        if stage_id in stage["requires"] or any(parent in result for parent in stage["requires"]):
            result.add(stage["id"])
    return result


def _invalidate(manifest, stage_id, logger):
    invalidated = []
    for child in _descendants(stage_id):
        stage = manifest["stages"][child]
        if stage["status"] != "pending":
            stage.update(status="stale", last_error=f"Upstream stage {stage_id} was rerun.",
                         output_path=None, output_sha256=None)
            invalidated.append(child)
    if invalidated:
        logger.log_event(pipeline_stage=stage_id, event_type="DOWNSTREAM_INVALIDATED", status="STALE",
                         summary="A new upstream attempt invalidated dependent checkpoints.", payload=invalidated)


def _previous_outputs(directory, manifest):
    result = {}
    for stage_id, stage in manifest["stages"].items():
        if stage["status"] in CONTINUABLE | {"failed", "blocked"} and stage.get("output_path"):
            path = Path(stage["output_path"]).resolve()
            if Path(directory) not in path.parents or digest(path.read_bytes()) != stage["output_sha256"]:
                raise ValueError(f"The {stage_id} checkpoint was modified or is unavailable")
            result[stage_id] = read_json(path)
            from .pdf_stage import verify_artifacts
            verify_artifacts(directory, result[stage_id])
    return result


def _finish_logbook(directory, manifest, logger):
    """Materialize the journal through the final controller event, too."""
    from audit_logging import validate_system_log_workbook
    logbook = directory / "logbook.xlsx"
    atomic_bytes(logbook, logger.export_excel())
    validate_system_log_workbook(logbook)
    export = manifest["stages"]["export"]
    if export["status"] not in SUCCESS or not export.get("output_path"):
        return
    artifact_dir = Path(export["output_path"]).parent / "artifacts"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    package = artifact_dir / "workflow-delivery.zip"
    if package.exists():
        # A no-op resume must not rewrite a completed delivery.
        return
    output = read_json(export["output_path"])
    artifacts = output.get("artifacts", {})
    artifacts = artifacts.values() if isinstance(artifacts, dict) else artifacts
    paths = {Path(path) for path in artifacts if Path(path).suffix.lower() not in {".zip", ".xlsx"}}
    if isinstance(output.get("artifacts"), dict) and output["artifacts"].get("workbook"):
        paths.add(Path(output["artifacts"]["workbook"]))
    paths.update(directory / filename for filename in
                 ("logbook.xlsx", "logbook.jsonl", "audit-snapshot.json", "manifest.json", "configuration.json"))
    for folder in ("requests", "calls", "profile", "audit-payloads"):
        paths.update(path for path in (directory / folder).rglob("*") if path.is_file())
    paths.update(path for path in (directory / "inputs").rglob("*.json") if path.is_file())
    paths.update(path for path in (directory / "inputs/policy-recovery").rglob("*")
                 if path.is_file() and path.suffix.lower() in {".jsonl", ".xlsx"})
    # Include upstream structured extraction and diagnostics in one delivery.
    for stage_id in ("pdf", "import"):
        stage = manifest["stages"].get(stage_id, {})
        if stage.get("output_path"):
            attempt_dir = Path(stage["output_path"]).parent
            paths.update(path for path in attempt_dir.rglob("*") if path.is_file()
                         and path.suffix.lower() in {".json", ".jsonl", ".md", ".txt", ".gz"})
    # Exact payloads and original hashes are included. Frozen source PDFs and
    # image copies stay in the run folder, avoiding another full corpus copy.
    temporary = package.with_suffix(".zip.writing")
    try:
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=3) as archive:
            for path in sorted(paths):
                if path.is_file() and directory in path.resolve().parents:
                    archive.write(path, str(path.relative_to(directory)))
        temporary.replace(package)
    finally:
        temporary.unlink(missing_ok=True)


def execute_run(run_dir, api_keys=None, *, stages=None, stop_after=None, bridge=None, client_factory=None, _held_lease=None):
    """Synchronous runner for scripts/tests; UI uses start_run's background worker."""
    from .bridge import Bridge
    from .transport import AgentFactory
    directory = Path(run_dir).resolve()
    lease = _held_lease or _lease(directory)
    factory = None
    scheduler = None
    logger = None
    no_work = False
    try:
        with _STATE_LOCK:
            manifest = read_json(_manifest_path(directory))
            manifest["stages"].setdefault("pdf", {"status": "completed", "attempts": [],
                "current_attempt": None, "reused_saved_extraction": True, "last_error": ""})
            frozen = _verify_frozen(directory, manifest)
            explicit = stages is not None
            selected = list(stages) if explicit else [stage["id"] for stage in STAGES]
            if len(set(selected)) != len(selected) or any(stage not in _STAGE_BY_ID for stage in selected):
                raise ValueError("Select valid stages without duplicates")
            # Always execute in dependency order, including an explicit selection.
            selected = [stage["id"] for stage in STAGES if stage["id"] in selected]
            if stop_after and stop_after not in _STAGE_BY_ID:
                raise ValueError("Unknown pause checkpoint")
            if stop_after in selected:
                selected = selected[:selected.index(stop_after) + 1]
            if not explicit and all(manifest["stages"][stage]["status"] in SUCCESS for stage in selected):
                no_work = True
                return load_run(directory)
            profile = read_json(directory / "profile/profile.json")
            saved_outputs = _previous_outputs(directory, manifest)
            imported = (saved_outputs["import"] if "import" in saved_outputs and manifest["stages"]["import"]["status"] in CONTINUABLE
                        else {"documents": manifest["documents"]})
            logger = DurableAuditLogger.open(directory, run_id=manifest["run_id"], started_at_utc=manifest["created_at"])
            from .stage_progress import StageProgress
            progress = StageProgress(directory, imported['documents'], STAGES)
            logger.progress = progress
            manifest.update(status="running", job_started_at=utc_now(), last_error="")
            _save(directory, manifest)
            logger.log_event(pipeline_stage="workflow", event_type="WORKFLOW_STARTED", status="RUNNING",
                             summary="Started the controlled workflow runner.",
                             payload={"selected_stages": selected, "stop_after": stop_after,
                                      "explicit_stage_rerun": explicit})
        call_lock = threading.RLock()
        claimed = len(_calls(directory))

        def check_cancel():
            if (directory / ".stop-requested").exists():
                raise WorkflowStopped("Stopped before starting another API request or stage.")

        def before_call(**_):
            nonlocal claimed
            with call_lock:
                check_cancel()
                if claimed >= frozen["settings"]["max_api_calls"]:
                    raise WorkflowBudgetReached("Maximum API request count reached.")
                budget = frozen["settings"]["budget_usd"]
                if budget is not None:
                    calls = _calls(directory)
                    cost = cost_summary(calls, frozen["pricing"])
                    # Unreported in-flight charges are allowed, unknown failed
                    # charges are not. A budget is a stop threshold, not a quote.
                    settled = [call for call in calls if call["status"] != "running"]
                    settled_cost = cost_summary(settled, frozen["pricing"])
                    if not settled_cost["usage_complete"]:
                        raise WorkflowBudgetReached("Cannot enforce the cost threshold because charges are unavailable.")
                    if settled_cost["known_estimated_cost"] >= budget:
                        raise WorkflowBudgetReached("Estimated API spending threshold reached.")
                    model = _["model"]
                    pricing = frozen["pricing"].get("models", {}).get(model, {}).get("pricing", {})
                    if pricing.get("status") != "verified":
                        raise WorkflowBudgetReached("The selected model has no verified pricing for the spending threshold.")
                claimed += 1

        runner = bridge or Bridge()
        from .scheduling import PageScheduler
        from .table_context import header_links
        def related_header_pages(page_ids):
            pages = getattr(factory, 'pages', {})
            return {link['context_page_id'] for page in page_ids
                for link in header_links(pages.get(page, {}).get('metadata', {}))}
        scheduler = PageScheduler(frozen['settings'].get('policy_page_workers', 100), check_cancel,
            related_pages=related_header_pages)
        logger.log_event(pipeline_stage='workflow', event_type='POLICY_EXECUTION_LIMITS', status='RECORDED',
            summary='Independent policy batches share bounded page capacity across Actions, Targets and audits.',
            payload={'max_batch_workers': frozen['settings'].get('policy_page_workers', 100),
                'shared_page_slots': scheduler.limit, 'counts_context_pages': True})

        def run_stage(stage_id, parallel_previous=None):
            nonlocal factory, imported
            with _STATE_LOCK:
                stage = manifest["stages"][stage_id]
                previous_stage_status = stage["status"]
                if not explicit and stage["status"] in SUCCESS:
                    return
                check_cancel()
                missing = [parent for parent in _STAGE_BY_ID[stage_id]["requires"]
                           if manifest["stages"][parent]["status"] not in CONTINUABLE]
                diagnostic_export = stage_id == "export" and all(manifest["stages"][key]["status"] not in
                    {"pending", "running", "stale"} for key in ("actions", "targets", "evidence", "mapping", "closure"))
                blocked = bool(missing) and not diagnostic_export
                if missing:
                    if explicit and not diagnostic_export:
                        raise ValueError(f"{stage_id} requires completed or usable partial checkpoints: {', '.join(missing)}")
                _invalidate(manifest, stage_id, logger)
                previous = deepcopy(parallel_previous) if parallel_previous is not None else _previous_outputs(directory, manifest)
                if "import" in previous and manifest["stages"]["import"]["status"] in CONTINUABLE:
                    imported = previous["import"]
                if stage_id not in {"pdf", "import"} and factory is None:
                    factory = AgentFactory(settings=frozen["settings"], profile=profile, run_dir=directory, logger=logger,
                        api_keys=api_keys or {}, documents=imported["documents"],
                        before_call=before_call, client_factory=client_factory)
                attempt_number = len(stage["attempts"]) + 1
                stage_dir = directory / "stages" / stage_id / f"attempt-{attempt_number:04d}"
                attempt = {"attempt": attempt_number, "directory": str(stage_dir), "status": "running",
                           "started_at": utc_now(), "upstream": {parent: manifest["stages"][parent].get("output_sha256")
                               for parent in _STAGE_BY_ID[stage_id]["requires"]},
                           "configuration_sha256": manifest["configuration_sha256"]}
                inputs = {"documents": imported["documents"], "previous": previous}
                atomic_json(stage_dir / "input.json", inputs)
                attempt["input_sha256"] = digest((stage_dir / "input.json").read_bytes())
                stage["attempts"].append(attempt)
                stage.update(status="running", current_attempt=attempt_number, last_error="", output_path=None,
                             output_sha256=None)
                atomic_json(stage_dir / "attempt.json", attempt)
                _save(directory, manifest)
                logger.log_event(pipeline_stage=stage_id, event_type="STAGE_STARTED", status="RUNNING",
                                 summary=f"Started {stage_id} attempt {attempt_number}.", payload=attempt)
                logger.update_run_summary(api_cost=cost_summary(_calls(directory), frozen["pricing"]))
            started = time.perf_counter()
            with progress.lock:
                progress.documents = {doc['source_id']: doc for doc in imported['documents']}
            progress.begin(stage_id, previous.get(stage_id))
            if factory:
                factory.active_stage = stage_id
            try:
                context = {"run_id": manifest["run_id"], "country": frozen["country"], "run_dir": directory,
                           "stage_dir": stage_dir / "artifacts", "logger": logger,
                           "workflow_stage": stage_id, "stage_progress": progress,
                           "models": _model_configuration(frozen["settings"]), "agent_factory": factory,
                           "model_configuration": {
                               f"agent_{i}_{field}": str(frozen["settings"]["agents"][f"agent{i}"][key]
                                   if frozen["settings"]["agents"][f"agent{i}"][key] is not None else "API default")
                               for i in range(1, 6) for field, key in
                               (("model", "model"), ("provider", "provider"), ("reasoning", "reasoning_effort"))},
                           "check_cancel": check_cancel, "include_images": frozen["settings"]["include_images"],
                           "before_call": before_call, "pricing": frozen["pricing"],
                           "reuse_pdf_results": previous_stage_status not in SUCCESS,
                           "settings": frozen["settings"], "page_scheduler": scheduler,
                           "rules_version": profile["rules_version"], "methodology_version": profile["methodology_version"]}
                context["roadmap_snapshot"] = profile["roadmap"]
                context["focused_page_image_ids"] = (frozen.get("policy_recovery") or {}).get("focused_page_image_ids", [])
                context['omission_resume'] = ((frozen.get('policy_recovery') or {}).get('analysis_reuse') or {}).get('omission_resume', {})
                if frozen["settings"].get("table_reader"):
                    context["model_configuration"].update({"table_reader_" + key: str(value)
                        for key, value in frozen["settings"]["table_reader"].items()})
                if blocked:
                    output = {"stage": stage_id, "partial": True,
                              "documents": [{"source_id": document["source_id"], "status": "failed",
                                  "error": f"Blocked by unavailable checkpoints: {', '.join(missing)}"}
                                  for document in imported["documents"]],
                              "summary": {"documents": len(imported["documents"]), "completed": 0,
                                          "failed": len(imported["documents"]), "partial": 0}}
                elif stage_id == "pdf":
                    if manifest.get("input_kind") != "uploaded_pdfs":
                        raise ValueError("This workflow uses saved extraction; create a PDF upload workflow to rerun extraction")
                    from .pdf_stage import run_pdf_stage
                    output = run_pdf_stage(read_json(directory / "inputs/pdf-inputs.json")["documents"], context,
                                           api_keys=api_keys or {}, client_factory=client_factory)
                elif stage_id == "import":
                    if manifest.get("input_kind") == "uploaded_pdfs":
                        from .importer import import_documents
                        paths = previous["pdf"].get("source_paths", [])
                        if not paths:
                            raise ValueError("PDF extraction has no usable assembled documents")
                        from .pdf_stage import import_paths
                        paths = import_paths(previous["pdf"], read_json(directory / "inputs/pdf-inputs.json")["documents"],
                                             context["stage_dir"] / "failed-documents")
                        output = import_documents(paths, context["stage_dir"] / "inputs")
                        output["artifact_hashes"] = {str(path.relative_to(directory)): digest(path.read_bytes())
                            for path in (context["stage_dir"] / "inputs").rglob("*") if path.is_file()}
                        manifest.update(documents=output["documents"], warnings=output.get("warnings", []))
                        if factory:
                            factory.close()
                            factory = None
                        logger.log_event(pipeline_stage="import", event_type="EXTRACTION_HANDOFF_FROZEN", status="PASSED",
                            summary="Locked content extraction results for policy analysis.", payload={
                                "source_hashes": output["source_hashes"], "warnings": output.get("warnings", [])})
                    else:
                        output = imported
                else:
                    output = runner.run(stage_id, inputs, context)
                if output.get("system_audit_log"):
                    logger.adopt_export_snapshot(output["system_audit_log"])
                if stage_id == "export":
                    from .retention import compact_audit_result
                    output = compact_audit_result(output, logger.audit_reference())
                atomic_json(stage_dir / "output.json", output)
                progress.finish(stage_id, output)
                with _STATE_LOCK:
                    summary = output.get("summary", {})
                    all_failed = bool(summary.get("documents")) and summary.get("failed") == summary["documents"]
                    outcome = "blocked" if blocked else ("failed" if all_failed and stage_id != "export" else
                        ("partial" if summary.get("partial", 0) else
                         ("completed_with_warnings" if output.get("partial") else "completed")))
                    stage.update(status=outcome,
                                 output_path=str(stage_dir / "output.json"),
                                 output_sha256=digest((stage_dir / "output.json").read_bytes()))
                    if outcome in {"failed", "blocked", "partial"}:
                        stage["last_error"] = "; ".join(str(row.get("error", "")) for row in output.get("documents", [])
                            if row.get("error")) or "Some source pages remain unresolved; available results were preserved."
                    attempt.update(status=stage["status"], output_sha256=stage["output_sha256"],
                                   summary=output.get("summary", {}))
                    logger.log_event(pipeline_stage=stage_id, event_type="STAGE_" + (
                                     outcome.upper() if outcome in {"failed", "blocked", "partial"} else "COMPLETED"),
                                     status=stage["status"].upper(),
                                     summary=f"Saved {stage_id} checkpoint.",
                                     payload={"attempt": attempt_number, "output_sha256": stage["output_sha256"],
                                              "summary": output.get("summary"), "partial": output.get("partial", False)})
            except BaseException as exc:
                progress.finish(stage_id, interrupted=True)
                with _STATE_LOCK:
                    stage.update(status="interrupted" if isinstance(exc, WorkflowStopped) else "failed",
                                 last_error=str(sanitize_for_audit(str(exc))))
                    attempt.update(status=stage["status"], error=stage["last_error"])
                    logger.log_error(pipeline_stage=stage_id, component="Workflow controller", error=exc,
                                     resolution_status="UNRESOLVED", details={"attempt": attempt_number})
                raise
            finally:
                with _STATE_LOCK:
                    attempt.update(completed_at=utc_now(), duration_seconds=time.perf_counter() - started)
                    atomic_json(stage_dir / "attempt.json", attempt)
                    _save(directory, manifest)
                logger.checkpoint()

        handled = set()
        for stage_id in selected:
            if stage_id in handled:
                continue
            group = [stage_id]
            if stage_id == 'actions' and 'targets' in selected:
                group.append('targets')
            handled.update(group)
            if len(group) == 1:
                run_stage(stage_id)
                check_cancel()
                continue
            active = [key for key in group if explicit or manifest['stages'][key]['status'] not in SUCCESS]
            if len(active) == 2:
                logger.log_event(pipeline_stage='workflow', event_type='PARALLEL_POLICY_BRANCHES_STARTED',
                    status='RUNNING', summary='Actions and Targets run independently at the same time.',
                    payload={'stages': group, 'shared_page_limit': scheduler.limit})
            # Await both branches even if one fails, retaining successful sibling
            # checkpoints before the evidence dependency barrier is evaluated.
            shared_previous = _previous_outputs(directory, manifest)
            for key in _descendants('actions') | _descendants('targets'):
                shared_previous.pop(key, None)
            failures = []
            with ThreadPoolExecutor(max_workers=2, thread_name_prefix='policy-branch') as branches:
                futures = [branches.submit(run_stage, key, shared_previous) for key in group]
                for future in futures:
                    try:
                        future.result()
                    except BaseException as exc:
                        failures.append(exc)
            if failures:
                raise failures[0]
            check_cancel()
        export = manifest["stages"]["export"]
        analysis_states = [manifest["stages"][key]["status"] for key in ("actions", "targets", "evidence", "mapping", "closure")]
        if export["status"] in SUCCESS:
            manifest["status"] = ("failed" if any(state in {"failed", "blocked"} for state in analysis_states) else
                                  ("partial" if "partial" in analysis_states else export["status"]))
        else:
            manifest["status"] = "paused"
    except BaseException as exc:
        if "manifest" in locals():
            manifest.update(status="stopped" if isinstance(exc, WorkflowStopped) else "failed",
                            last_error=str(sanitize_for_audit(str(exc))))
        if logger:
            logger.log_event(pipeline_stage="workflow", event_type="WORKFLOW_STOPPED" if isinstance(exc, WorkflowStopped)
                             else "WORKFLOW_FAILED", status="STOPPED" if isinstance(exc, WorkflowStopped) else "FAILED",
                             summary=str(sanitize_for_audit(str(exc))))
        raise
    finally:
        try:
            if scheduler:
                scheduler.close()
                if logger:
                    logger.update_run_summary(policy_scheduler={
                        'max_batch_workers': frozen['settings'].get('policy_page_workers', 100),
                        'page_limit': scheduler.limit, 'peak_page_slots': scheduler.peak_pages})
            if factory:
                factory.close()
            if logger:
                completed = (manifest.get("status") in SUCCESS | {"partial"} and
                             manifest["stages"]["export"]["status"] in SUCCESS)
                if completed:
                    from .retention import compact_stage_inputs
                    cleanup = compact_stage_inputs(directory, manifest)
                    manifest["storage_cleanup"] = cleanup
                    logger.log_event(pipeline_stage="workflow", event_type="STORAGE_CLEANUP",
                        status="WARNING" if cleanup["warnings"] else "COMPLETED",
                        summary="Compressed verified stage inputs and removed their plain copies.",
                        payload=cleanup)
                logger.update_run_summary(api_cost=cost_summary(_calls(directory), frozen["pricing"]),
                                          workflow_status=manifest.get("status", "failed"))
                logger.log_event(pipeline_stage="workflow", event_type="WORKFLOW_FINISHED",
                                 status=manifest.get("status", "failed").upper(),
                                 summary="Worker released the workflow; all completed checkpoints were preserved.")
                logger.checkpoint(journal_only=completed)
            if "manifest" in locals() and not no_work:
                manifest["job_completed_at"] = utc_now()
                _save(directory, manifest)
            if logger:
                try:
                    _finish_logbook(directory, manifest, logger)
                except Exception as exc:
                    manifest.update(status="failed", last_error=f"Final logbook delivery failed: {sanitize_for_audit(str(exc))}")
                    _save(directory, manifest)
                    raise
        finally:
            lease.close()
    return load_run(directory)


def start_run(run_dir, api_keys, stages=None, stop_after=None):
    directory = Path(run_dir).resolve()
    lease = _lease(directory)
    try:
        manifest = read_json(_manifest_path(directory))
        _verify_frozen(directory, manifest)
        job_id = uuid.uuid4().hex
        (directory / ".stop-requested").unlink(missing_ok=True)
        job = {"job_id": job_id, "run_id": manifest["run_id"], "status": "running", "started_at": utc_now()}
        def work():
            try:
                execute_run(directory, api_keys=dict(api_keys), stages=stages, stop_after=stop_after, _held_lease=lease)
                job["status"] = "completed"
            except BaseException as exc:
                job.update(status="stopped" if isinstance(exc, WorkflowStopped) else "failed",
                           error=str(sanitize_for_audit(str(exc))))
            finally:
                job["completed_at"] = utc_now()
        with _STATE_LOCK:
            _JOBS[str(directory)] = job
        worker = threading.Thread(target=work, name=f"policy-workflow-{job_id[:8]}", daemon=True)
        job["thread"] = worker
        worker.start()
        return job_id
    except BaseException:
        lease.close()
        raise


def record_cost_confirmation(run_dir, *, stages=None, stop_after=None):
    """Record the UI's explicit consent against the frozen run, without keys."""
    directory = Path(run_dir).resolve()
    lease = _lease(directory)
    try:
        manifest = read_json(_manifest_path(directory))
        frozen = _verify_frozen(directory, manifest)
        logger = DurableAuditLogger.open(directory, run_id=manifest["run_id"], started_at_utc=manifest["created_at"])
        logger.log_event(pipeline_stage="workflow", event_type="API_COSTS_CONFIRMED", status="APPROVED",
            summary="User confirmed potentially costly PDF extraction and selected downstream processing.",
            payload={"configuration_sha256": manifest["configuration_sha256"], "selected_stages": stages,
                     "stop_after": stop_after, "pdf_extraction": frozen["settings"]["pdf_extraction"],
                     "document_count": len(manifest["documents"]),
                     "total_pdf_pages": sum(d["total_pdf_pages"] for d in manifest["documents"])})
        logger.checkpoint()
    finally:
        lease.close()


def request_stop(run_dir):
    directory = Path(run_dir).resolve()
    (directory / ".stop-requested").write_text(utc_now())


def job_status(run_dir):
    directory = Path(run_dir).resolve()
    job = {key: value for key, value in _JOBS.get(str(directory), {}).items() if key != "thread"}
    if not job:
        job = {"status": "running" if _is_locked(directory) else load_run(directory)["status"]}
    job["running"] = _is_locked(directory)
    job["active_calls"] = [{**call, "elapsed_seconds": max(0, (datetime.now().astimezone() -
                           datetime.fromisoformat(call["started_at"])).total_seconds())}
                           for call in _calls(directory) if call["status"] == "running"]
    job["stop_requested"] = (directory / ".stop-requested").exists()
    return job


def log_events(run_dir):
    return [{**row["payload"], "stage": row["payload"].get("pipeline_stage", ""),
             "timestamp": row["payload"].get("timestamp_utc", ""),
             "document_id": row["payload"].get("source_id", ""),
             "message": row["payload"].get("summary", "")}
            for row in read_journal(Path(run_dir) / "logbook.jsonl") if row["family"] == "events"]


def artifact_files(run_dir):
    directory = Path(run_dir).resolve()
    return [path for path in sorted(directory.rglob("*")) if path.is_file()
            and not path.name.startswith(".") and directory in path.resolve().parents]
