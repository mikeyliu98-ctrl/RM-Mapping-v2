"""Durable one-click and individually runnable policy-mapping stages.

The same execution path serves the UI, scripts, and tests. Settings and source
versions are immutable within a run. Stage reruns append attempts and invalidate
descendants; a process lock prevents concurrent writers, including across app
restarts. Credentials exist only in the active worker's memory.
"""

from concurrent.futures import ThreadPoolExecutor
from collections import OrderedDict
from copy import deepcopy
from datetime import datetime
import gzip
import math
import os
from pathlib import Path
import re
import threading
import time
import uuid
import zipfile

from policy_mapping_v2.core.audit_logging import sanitize_for_audit
from policy_mapping_v2.core.config import AgentModelConfiguration
from policy_mapping_v2 import __version__
from policy_mapping_v2.workflow.catalog import cost_summary, pricing_snapshot
from policy_mapping_v2.workflow.errors import WorkflowBudgetReached, WorkflowStopped
from policy_mapping_v2.workflow.logbook import DurableAuditLogger, journal_path, read_journal
from policy_mapping_v2.workflow.stage_models import STAGE_MODEL_ROLES, effective_settings, model_roles
from policy_mapping_v2.workflow.stage_reports import save_stage_report, write_stage_checkpoint
from policy_mapping_v2.workflow.storage import (
    atomic_bytes,
    atomic_record,
    decode_record,
    digest,
    file_digest,
    read_json,
    saved_path,
    saved_records,
    utc_now,
)

from policy_mapping_v2.paths import LOCAL_LLM as LOCAL_ROOT, OUTPUTS, PACKAGE_ROOT, PROJECT_ROOT, RULES
from policy_mapping_v2.workflow.code_freshness import require_fresh_code

LOCAL_ONLY = os.getenv("POLICY_WORKFLOW_LOCAL_ONLY") == "1"
STAGES = [
    {"id": "pdf", "label": "1 · Extract PDF content · Docling", "requires": [],
     "description": "Extract layout, OCR, table cells and source images with Docling." if LOCAL_ONLY else
     "Extract layout, OCR, table cells and source images with Docling. Local prose organization is optional."},
    {"id": "import", "label": "2 · Assemble and lock extracted content", "requires": ["pdf"],
     "description": "Assemble whole-page policy inputs from structured blocks and cells; validate and freeze source images, warnings and hashes locally."},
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
     "description": "Produce the two analytical sheets, full logbook, coverage, Markdown and delivery ZIP."},
]
_STAGE_BY_ID = {stage["id"]: stage for stage in STAGES}
SUCCESS = {"completed", "completed_with_warnings"}
CONTINUABLE = SUCCESS | {"partial"}
_STATE_LOCK = threading.RLock()
_JOBS = {}
# These caches retain small display/accounting projections, never model payloads.
# File identity changes invalidate them immediately, including atomic replacement.
_READ_CACHE_LOCK = threading.RLock()
_ACCOUNTING_CACHE = OrderedDict()
_HISTORY_CACHE = OrderedDict()
_ACCOUNTING_CACHE_LIMIT = 8192
_HISTORY_CACHE_LIMIT = 2048  # Accommodate a 1,000-test series plus existing history.


def _file_identity(path):
    value = path.stat()
    return value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns, value.st_ctime_ns


def _cached_projection(path, cache, limit, project):
    path = Path(path).resolve()
    identity = _file_identity(path)
    with _READ_CACHE_LOCK:
        entry = cache.get(path)
        if entry is not None and entry[0] == identity:
            cache.move_to_end(path)
            return deepcopy(entry[1])
    value = project(read_json(path))
    # Do not bind a value to a different version when a writer replaces the file
    # during parsing. The next poll will read it afresh.
    if _file_identity(path) == identity:
        with _READ_CACHE_LOCK:
            cache[path] = identity, value
            cache.move_to_end(path)
            while len(cache) > limit:
                cache.popitem(last=False)
    return deepcopy(value)


def _normalize_model(agent, *, default_effort):
    provider = agent.get("provider", "openai")
    local_fields = {"server", "local_runtime"} if provider == "local" else set()
    if set(agent) - ({"provider", "model", "reasoning_effort", "max_output_tokens", "timeout_seconds",
                      "attempts", "claude_workspace_id"} | local_fields):
        raise ValueError("Unknown agent setting; API keys cannot be saved in settings")
    if provider not in {"openai", "claude", "local"}:
        raise ValueError("Choose OpenAI, Claude or local llama.cpp")
    if provider == "local" and not agent.get("model"):
        raise ValueError("Select the local model alias")
    model = agent.get("model") or ("claude-haiku-5-5" if provider == "claude" else "gpt-6-luna")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{1,127}", model):
        raise ValueError("Invalid model ID")
    if provider != "local" and model.startswith("claude-") != (provider == "claude"):
        raise ValueError("Selected model does not belong to the selected API provider")
    effort = agent.get("reasoning_effort", default_effort)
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
    if provider == "local":
        from policy_mapping_v2.local_llm.client import MIN_CONTEXT, normalize_server
        runtime = agent.get("local_runtime") or {}
        context = runtime.get("context_tokens")
        if runtime.get("vision") is not True or type(context) is not int or context < MIN_CONTEXT:
            raise ValueError("Check the local vision model and its context before creating a workflow")
        if normalized["max_output_tokens"] >= context:
            raise ValueError("The output token budget must fit inside the local context")
        if effort not in {"none", None}:
            raise ValueError("Choose local model default thinking or disable it")
        normalized.update(server=normalize_server(agent.get("server", "")), local_runtime=runtime)
    workspace = agent.get("claude_workspace_id")
    if workspace:
        if provider != "claude" or not re.fullmatch(r"wrkspc_[A-Za-z0-9_-]+", workspace):
            raise ValueError("Invalid Claude workspace")
        normalized["claude_workspace_id"] = workspace
    return normalized


def normalize_settings(settings=None):
    from policy_mapping_v2.rules.profiles import LATEST_PROFILE
    supplied = deepcopy(settings or {})
    allowed = {"agents", "stage_models", "profile", "include_images", "budget_usd", "max_api_calls", "table_reader", "pdf_extraction", "omission_audit_max_passes", "policy_page_workers", "policy_request_timeout_ceiling_seconds", "targeted_omission_follow_up", "lean_artifacts", "work_window_seconds"}
    if set(supplied) - allowed:
        raise ValueError("Unknown settings; credentials must be supplied only to start_run")
    agents = {}
    supplied_agents = dict(supplied.get("agents", {}))
    reader = dict(supplied.get("table_reader", {}))
    reader_enabled = reader.pop("enabled", True)
    provider5 = supplied_agents.get("agent5", {}).get("provider", "openai")
    reader.setdefault("provider", provider5)
    if reader["provider"] == "local":
        for key, value in supplied_agents.get("agent5", {}).items():
            reader.setdefault(key, value)
    else:
        reader.setdefault("model", "gpt-6-luna" if reader["provider"] == "openai" else "claude-haiku-5-5")
        reader.setdefault("reasoning_effort", "high")
    supplied_agents["table_reader"] = reader
    for number in range(1, 7):
        identity = f"agent{number}" if number <= 5 else "table_reader"
        agent = supplied_agents.get(identity, {})
        agents[identity] = _normalize_model(agent, default_effort="high" if number == 5 else "low")
    stage_models = {}
    for stage, overrides in supplied.get("stage_models", {}).items():
        if stage not in STAGE_MODEL_ROLES or set(overrides) - set(STAGE_MODEL_ROLES[stage]):
            raise ValueError(f"Invalid model role for stage {stage}")
        if overrides:
            stage_models[stage] = {}
            for role, override in overrides.items():
                base = agents[role].copy()
                if override.get("provider", base["provider"]) != base["provider"]:
                    base.pop("claude_workspace_id", None)
                parameters = _normalize_model({**base, **override}, default_effort=base["reasoning_effort"])
                stage_models[stage][role] = parameters
    stage_parameters = [model for overrides in stage_models.values() for model in overrides.values()]
    all_models = [*agents.values(), *stage_parameters]
    budget = supplied.get("budget_usd")
    providers = {agent["provider"] for agent in all_models}
    if LOCAL_ONLY or "local" in providers:
        if providers != {"local"} or budget is not None:
            raise ValueError("The local edition requires local inference for every agent and reader")
        reference = agents["agent5"]
        if any(agent[key] != reference[key] for agent in all_models
               for key in ("server", "model", "local_runtime")):
            raise ValueError("Use the same dedicated llama.cpp server and model throughout a local run")
    if budget is not None and (type(budget) not in {int, float} or not math.isfinite(budget) or budget <= 0):
        raise ValueError("Budget must be a positive finite USD amount")
    max_calls = supplied.get("max_api_calls", 5000)
    if type(max_calls) is not int or not 1 <= max_calls <= 100000:
        raise ValueError("Maximum API calls must be 1–100,000")
    omission_passes = supplied.get('omission_audit_max_passes', 3)
    if type(omission_passes) is not int or not 1 <= omission_passes <= 10:
        raise ValueError('Omission audit pass limit must be 1–10')
    policy_workers = supplied.get('policy_page_workers', 1 if "local" in providers else 100)
    timeout_ceiling = supplied.get('policy_request_timeout_ceiling_seconds', None if "local" in providers else 300)
    if timeout_ceiling is not None and (type(timeout_ceiling) is not int or not 1 <= timeout_ceiling <= 1800):
        raise ValueError('Policy request timeout ceiling must be 1–1800 seconds or null')
    if type(policy_workers) is not int or not 1 <= policy_workers <= 100:
        raise ValueError('Concurrent policy pages must be 1–100')
    work_window = supplied.get('work_window_seconds')
    if work_window is not None and (type(work_window) is not int or not 1 <= work_window <= 86400):
        raise ValueError('The work window must be 1–86,400 seconds or disabled')
    profile = {"production": "production_v2_6", "updated": "audited_v2_7"}.get(
        supplied.get("profile"), supplied.get("profile", LATEST_PROFILE))
    from policy_mapping_v2.extraction.pdf_stage import normalize_extraction
    extraction = deepcopy(supplied.get("pdf_extraction"))
    if "local" in providers:
        extraction = extraction or {}
        docling = extraction.setdefault("docling", {})
        organizer = docling.setdefault("local_llm", {})
        organizer.setdefault("enabled", False)
        docling["offline"] = True
    return {"agents": agents, **({"stage_models": stage_models} if stage_models else {}), "profile": profile, "include_images": bool(supplied.get("include_images", False)),
            "budget_usd": budget, "max_api_calls": max_calls, "omission_audit_max_passes": omission_passes,
            "policy_page_workers": policy_workers,
            "lean_artifacts": bool(supplied.get('lean_artifacts', True)),
            "work_window_seconds": work_window,
            "targeted_omission_follow_up": bool(supplied.get("targeted_omission_follow_up", False)),
            "policy_request_timeout_ceiling_seconds": timeout_ceiling,
            "pdf_extraction": normalize_extraction(extraction),
            "table_reader": {"enabled": bool(reader_enabled), **agents.pop("table_reader")}}


def _model_configuration(settings):
    return AgentModelConfiguration(**{
        f"agent_{i}_{key}": settings["agents"][f"agent{i}"][source] or "none"
        for i in range(1, 6) for key, source in (("model", "model"), ("reasoning", "reasoning_effort"))})


def _code_provenance(*, local=False):
    """Hash every executable file and rule source that can change a result.

    Paths are relative to the project root, so moving the project folder does
    not change the fingerprint. ``local`` is kept for call compatibility; the
    local client is always part of the package now.
    """
    skip = {"tests", "docs", "outputs", "cache", "models", "runtime", "__pycache__"}
    paths = []
    for folder, subfolders, names in os.walk(PACKAGE_ROOT):
        subfolders[:] = sorted(d for d in subfolders if d not in skip and not d.startswith("."))
        paths += [Path(folder) / name for name in names if name.endswith(".py")]
    paths += [path for path in RULES.rglob("*") if path.is_file() and path.name != "README.md"]
    paths += [PACKAGE_ROOT / "local_llm/local-model.md"]
    files = {path.relative_to(PROJECT_ROOT).as_posix(): digest(path.read_bytes()) for path in sorted(set(paths))}
    return {"files": files, "sha256": digest(files)}


def _manifest_path(directory):
    return saved_path(Path(directory) / 'manifest.json')


def _save(directory, manifest):
    manifest["updated_at"] = utc_now()
    atomic_record(Path(directory) / 'manifest.md', manifest)


def _lease(directory):
    from policy_mapping_v2.workflow.file_lock import acquire_run_lock
    return acquire_run_lock(directory)


def _is_locked(directory):
    try:
        handle = _lease(directory)
    except RuntimeError:
        return True
    handle.close()
    return False


def _calls(directory):
    """Fresh accounting state without reparsing unchanged raw provider responses."""
    keys = ('call_id', 'model', 'status', 'usage', 'completed_at',
            'service_tier_returned', 'regional_processing')
    return [_cached_projection(path, _ACCOUNTING_CACHE, _ACCOUNTING_CACHE_LIMIT,
                               lambda value: {key: value[key] for key in keys if key in value})
            for path in saved_records(Path(directory) / 'calls')]


_PRICING_CACHE = OrderedDict()


def usage_summary(directory):
    """Current cost and attempt totals, cheap enough to poll while a run is active."""
    directory = Path(directory)
    pricing = _cached_projection(saved_path(directory / "configuration.json"), _PRICING_CACHE, 64,
                                 lambda value: value["pricing"])
    return cost_summary(_calls(directory), pricing, live=True)


def create_run(source_paths, country, settings=None, output_root=None):
    return _create_run(source_paths, country, settings, output_root)


def create_pdf_run(documents, country, settings=None, output_root=None):
    """Freeze uploads locally. No OCR or API request runs during creation."""
    return _create_run([], country, settings, output_root, pdf_documents=documents)


def _create_run(source_paths, country, settings, output_root, pdf_documents=None,
                policy_recovery_parent=None, reuse_completed_analysis=False, repeat_snapshot=None, repeat_stages=()):
    from policy_mapping_v2.model_catalog.storage import create_run_directory
    from policy_mapping_v2.extraction.importer import import_documents
    from policy_mapping_v2.rules.profiles import freeze_profile
    require_fresh_code()
    if not str(country).strip() or not (source_paths or pdf_documents):
        raise ValueError("Upload PDFs or select extracted documents and enter their country")
    settings = normalize_settings(settings)
    local = settings["agents"]["agent5"]["provider"] == "local"
    if pdf_documents is not None:
        from policy_mapping_v2.extraction.pdf_stage import validate_uploads
        uploads = validate_uploads(pdf_documents)
    models = [agent["model"] for agent in settings["agents"].values()] + (
        [settings["table_reader"]["model"]] if settings["table_reader"]["enabled"] else [])
    models.extend(parameters["model"] for roles in settings.get("stage_models", {}).values()
                  for parameters in roles.values())
    if pdf_documents is not None:
        if settings['pdf_extraction'].get('backend') == 'docling':
            models.append('docling-local')
        else:
            models += [settings["pdf_extraction"][key]["model"] for key in ("extractor", "auditor")]
    directory = create_run_directory(output_root or OUTPUTS,
        models, utc_now()).resolve()
    run_id = directory.name
    if pdf_documents is None:
        imported = import_documents([Path(path) for path in source_paths], directory / "inputs",
            defer_reproducible_images=settings['lean_artifacts'] and not settings['include_images'])
    else:
        records = []
        for document, record in zip(pdf_documents, uploads):
            path = directory / "inputs/uploads" / record["source_id"] / "source.pdf"
            atomic_bytes(path, document["pdf_bytes"])
            records.append({**record, "source_pdf_path": str(path), "status": "pending"})
        imported = {"documents": records, "warnings": [], "source_hashes": {
            row["source_id"]: {"pdf_sha256": row["pdf_sha256"]} for row in records}}
        atomic_record(directory / "inputs/pdf-inputs.md", imported)
    policy_recovery = None
    if policy_recovery_parent:
        from policy_mapping_v2.workflow.policy_resume import freeze_policy_recovery
        policy_recovery = freeze_policy_recovery(policy_recovery_parent,
            directory / "inputs/policy-recovery", imported["documents"], settings,
            reuse_completed_analysis=reuse_completed_analysis)
    if repeat_snapshot:
        import shutil
        snapshot = Path(repeat_snapshot)
        shutil.copytree(snapshot / 'profile', directory / 'profile')
        profile = read_json(directory / 'profile/profile.json')
        repeat_configuration = read_json(snapshot / 'configuration.json')
    else:
        profile = freeze_profile(settings["profile"], directory / "profile")
    from policy_mapping_v2.workflow.network import POLICY as NETWORK_POLICY
    repeat_screening = {'stages': {}}
    for stage in repeat_stages:
        if stage not in {'actions', 'targets'} or not repeat_snapshot:
            raise ValueError('Only saved Action or Target extraction can seed repeated screening')
        original_manifest = read_json(Path(repeat_snapshot)/'manifest.json')
        original = original_manifest['stages'][stage]
        if original['status'] not in SUCCESS:
            raise ValueError(f'No completed {stage} checkpoint is available')
        source = Path(original['output_path'])
        if file_digest(source) != original['output_sha256']:
            raise ValueError('Saved screening checkpoint changed')
        output = read_json(source)
        docs = {doc['source_id']:doc for doc in imported['documents']}
        for row in output['documents']:
            doc = docs[row['source_id']]
            record = row['runtime']['record']
            if (record['authoritative_pdf_sha256'] != doc['pdf_sha256'] or
                    record['normalized_text_sha256'] != digest('\n\f\n'.join(u['text'] for u in doc['units']).encode())):
                raise ValueError('Saved screening belongs to a different document or extraction')
        checkpoint = atomic_record(directory/'inputs/repeated-screening'/f'{stage}.md',output)
        repeat_screening['stages'][stage] = {'checkpoint':str(checkpoint),'sha256':file_digest(checkpoint),
            'status':original['status'],'source_output_sha256':original['output_sha256']}
    frozen = {"workflow_version": __version__, "country": str(country).strip(), "settings": settings,
              "network_policy": NETWORK_POLICY,
              "pdf_recovery": None,  # non-Docling recovery removed; key kept for schema stability
              "policy_recovery": policy_recovery,
              "source_hashes": imported["source_hashes"], "profile_sha256": profile["sha256"],
              "input_kind": "uploaded_pdfs" if pdf_documents is not None else "saved_extractions",
              "pricing": repeat_configuration['pricing'] if repeat_snapshot else pricing_snapshot(settings),
              "code": _code_provenance(local=local)}
    if repeat_stages:
        frozen['repeat_screening'] = repeat_screening
    configuration_path = atomic_record(directory / 'configuration.md', frozen)
    frozen_files = {str(path.relative_to(directory)): file_digest(path)
                    for folder in (directory / "inputs", directory / "profile")
                    for path in sorted(folder.rglob("*")) if path.is_file()}
    frozen_files[configuration_path.name] = file_digest(configuration_path)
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
    if settings.get("stage_models"):
        logger.update_run_summary(stage_model_configuration=settings["stage_models"])
    logger.log_event(pipeline_stage="pdf" if pdf_documents is not None else "import", event_type="INPUTS_FROZEN", status="PASSED",
                     summary=f"Locked {len(imported['documents'])} document versions and all PDF page inventories.",
                     payload={"source_hashes": imported["source_hashes"], "warnings": imported.get("warnings", [])})
    if pdf_documents is not None:
        logger.checkpoint(journal_only=settings['lean_artifacts'])
        _save(directory, manifest)
        return directory
    manifest['stages']['pdf'].update(status='completed_with_warnings' if imported.get('partial') else 'completed',
                                     reused_saved_extraction=True)
    # Local import is already a completed, reproducible stage; no API key needed.
    stage_dir = directory / "stages/import/attempt-0001"
    stage = manifest["stages"]["import"]
    # Provenance notes ("photo retained as an image", the zero-omission disclaimer) do not make a
    # stage "with warnings"; review and blocking notes do (extraction-warning-levels-1).
    from policy_mapping_v2.extraction.importer import warning_level
    attention = [w for w in imported.get("warnings", []) if warning_level(w) != "information"]
    stage.update(status="completed_with_warnings" if imported.get("partial") or attention else "completed",
                 current_attempt=1)
    checkpoint = write_stage_checkpoint(directory, stage_dir, _STAGE_BY_ID['import'], stage, imported)
    stage.update(output_path=str(checkpoint), output_sha256=file_digest(checkpoint))
    stage["attempts"].append({"attempt": 1, "directory": str(stage_dir), "status": stage["status"],
                              "completed_at": utc_now(), "output_sha256": stage["output_sha256"]})
    atomic_record(stage_dir / "attempt.md", stage["attempts"][-1])
    if policy_recovery:
        from policy_mapping_v2.workflow.policy_resume import seed_policy_checkpoints
        seed_policy_checkpoints(directory, manifest, policy_recovery, logger)
    if repeat_stages:
        from policy_mapping_v2.workflow.policy_resume import seed_policy_checkpoints
        seed_policy_checkpoints(directory, manifest, repeat_screening, logger)
    state = manifest['stages']['pdf']
    path = directory / 'stages/pdf/reused-extraction'
    documents = [{key: value for key, value in doc.items() if key != 'units'} for doc in imported['documents']]
    reused = {'stage': 'pdf', 'source': 'saved extraction', 'documents': documents}
    checkpoint = write_stage_checkpoint(directory, path, _STAGE_BY_ID['pdf'], state, reused)
    state.update(output_path=str(checkpoint), output_sha256=file_digest(checkpoint))
    logger.checkpoint(journal_only=settings['lean_artifacts'])
    _save(directory, manifest)
    return directory


def _verify_frozen(directory, manifest, *, check_code=True, current_code=None):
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
    local = frozen["settings"]["agents"]["agent5"]["provider"] == "local"
    if LOCAL_ONLY and not local:
        raise ValueError("Open this workflow in the API edition")
    if check_code:
        current_code = current_code or _code_provenance(local=local)
        if current_code != frozen["code"]:
            upgrades = LOCAL_ROOT / "storage-upgrade.json"
            # Accept only exact published transitions for non-analytical changes.
            transition = {"from": frozen["code"]["sha256"], "to": current_code["sha256"]}
            if (frozen["code"]["sha256"] != digest(frozen["code"]["files"])
                    or not upgrades.is_file() or transition not in read_json(upgrades)):
                raise ValueError("Workflow code changed since this run was created. Create a new workflow to use updated code.")
    return frozen


def create_policy_recovery_run(run_dir, output_root=None, *, omission_audit_max_passes=None,
                               reuse_completed_analysis=False, max_api_calls=None):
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
        settings = deepcopy(frozen["settings"])
        if not all(manifest['stages'][stage]['status'] in SUCCESS for stage in ('actions','targets')):
            settings["include_images"] = True
        if omission_audit_max_passes is not None:
            settings['omission_audit_max_passes'] = omission_audit_max_passes
        if max_api_calls is not None:
            settings['max_api_calls'] = max_api_calls
        return _create_run([d["content_path"] for d in documents], frozen["country"], settings,
                           output_root, policy_recovery_parent=directory,
                           reuse_completed_analysis=reuse_completed_analysis)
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
                            atomic_record(Path(stage["attempts"][-1]["directory"]) / "attempt.md", stage["attempts"][-1])
                        recovery_log.log_event(
                            pipeline_stage=stage_id, event_type="WORKER_INTERRUPTED", status="INTERRUPTED",
                            summary="Recovered an unfinished attempt after its worker exited.",
                            payload={"attempt": stage.get("current_attempt"),
                                     "previous_checkpoints_preserved": True})
                for path in saved_records(directory / 'calls'):
                    call = read_json(path)
                    if call["status"] == "running":
                        call.update(status="interrupted", completed_at=utc_now(),
                                    error="Worker exited without a response receipt; API charges are unknown.")
                        if path.suffix == '.json':
                            from policy_mapping_v2.workflow.storage import atomic_json
                            atomic_json(path, call)
                        else:
                            atomic_record(path, call)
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
    for path in reversed(saved_records(output_root or OUTPUTS, '*/manifest.json')):
        row = {"directory": str(path.parent.resolve()), "run_id": path.parent.name,
               "country": "", "status": "saved"}
        try:
            # macOS UF_DATALESS marks a cloud placeholder. Even a small JSON
            # read can otherwise wait indefinitely for the file provider.
            if getattr(path.stat(), "st_flags", 0) & 0x40000000:
                row.update(status="not_loaded", metadata_unavailable=True)
            else:
                def project(saved):
                    if not isinstance(saved, dict):
                        raise ValueError("Saved workflow metadata must be a JSON object")
                    stages = saved.get('stages', {})
                    if not isinstance(stages, dict):
                        stages = {value['id']: value for value in stages
                                  if isinstance(value, dict) and 'id' in value} if isinstance(stages, list) else {}
                    documents = saved.get('documents') or []
                    if isinstance(documents, dict):
                        documents = list(documents.values())
                    return {**{key: saved[key] for key in ("country", "status", "created_at", "updated_at")
                               if key in saved},
                            'stage_statuses': {key: value if isinstance(value, str) else value.get('status', 'pending')
                                               for key, value in stages.items() if isinstance(value, (str, dict))},
                            'document_names': [doc.get('filename', '') for doc in documents if isinstance(doc, dict)]}
                row.update(_cached_projection(path, _HISTORY_CACHE, _HISTORY_CACHE_LIMIT, project))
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


def _checkpoint_bytes(directory, path, checksum, label):
    path = Path(path).resolve()
    error = f"The {label} checkpoint was modified or is unavailable"
    if Path(directory).resolve() not in path.parents or not path.is_file():
        raise ValueError(error)
    raw = path.read_bytes()
    if digest(raw) != checksum:
        raise ValueError(error)
    return path, raw


def _previous_outputs(directory, manifest, *, decoded=None, references=None):
    from policy_mapping_v2.extraction.pdf_stage import verify_artifacts

    result = {}
    for stage_id, stage in manifest["stages"].items():
        if stage["status"] in CONTINUABLE | {"failed", "blocked"} and stage.get("output_path"):
            checksum = stage['output_sha256']
            path, raw = _checkpoint_bytes(directory, stage['output_path'], checksum, stage_id)
            key = (path, checksum)
            entry = decoded.get(stage_id) if decoded is not None else None
            if entry and entry[0] == key:
                output = deepcopy(entry[1])
            else:
                raw = gzip.decompress(raw) if path.suffix == '.gz' else raw
                output = decode_record(path, raw.decode('utf-8'))
                if decoded is not None:
                    decoded.pop(stage_id, None)
                    if len(raw) + sum(cached[2] for cached in decoded.values()) <= 16 * 1024 * 1024:
                        decoded[stage_id] = (key, output, len(raw))
                        output = deepcopy(output)
            verify_artifacts(directory, output)
            result[stage_id] = output
            if references is not None:
                references[stage_id] = {'path': str(path.relative_to(Path(directory).resolve())), 'sha256': checksum}
    return result


def _stage_input_record(inputs, references):
    """Reference verified inputs already on disk. Inline genuinely derived data."""
    previous = inputs['previous']
    documents_from_import = ('import' in references and inputs['documents'] is previous['import']['documents'])
    return {'stage_input_version': 'checkpoint-references-v1',
            'checkpoint_references': references,
            'documents_from_import': documents_from_import,
            **({} if documents_from_import else {'documents': inputs['documents']}),
            'previous': {stage: output for stage, output in previous.items() if stage not in references}}


def read_stage_input(path, *, run_dir):
    """Expand a lean stage input from hash-bound checkpoints in its workflow."""
    record = read_json(path)
    if record.get('stage_input_version') != 'checkpoint-references-v1':
        return record
    previous = dict(record['previous'])
    for stage, reference in record['checkpoint_references'].items():
        checkpoint, raw = _checkpoint_bytes(run_dir, Path(run_dir) / reference['path'], reference['sha256'], stage)
        raw = gzip.decompress(raw) if checkpoint.suffix == '.gz' else raw
        previous[stage] = decode_record(checkpoint, raw.decode('utf-8'))
    documents = previous['import']['documents'] if record['documents_from_import'] else record['documents']
    return {'documents': documents, 'previous': previous}


def _finish_logbook(directory, manifest, logger):
    if manifest.get('settings', {}).get('lean_artifacts', False):
        return
    """Materialize the journal through the final controller event, too."""
    from policy_mapping_v2.core.audit_logging import validate_system_log_workbook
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
    paths.add(journal_path(directory))
    paths.update(saved_path(directory / filename) for filename in
                 ('logbook.xlsx', 'audit-snapshot.json', 'audit-snapshot.json.gz',
                  'manifest.json', 'configuration.json'))
    for folder in ("requests", "calls", "profile", "audit-payloads"):
        paths.update(path for path in (directory / folder).rglob("*") if path.is_file())
    paths.update(path for path in (directory / 'inputs').rglob('*')
                 if path.is_file() and path.name.endswith(('.json', '.md', '.md.gz')))
    paths.update(path for path in (directory / "inputs/policy-recovery").rglob("*")
                 if path.is_file() and path.suffix.lower() in {".jsonl", ".xlsx"})
    # Include upstream structured extraction and diagnostics in one delivery.
    for stage_id in ("pdf", "import"):
        stage = manifest["stages"].get(stage_id, {})
        if stage.get("output_path"):
            attempt_dir = Path(stage["output_path"]).parent
            paths.update(path for path in attempt_dir.rglob("*") if path.is_file()
                         and path.suffix.lower() in {".json", ".jsonl", ".md", ".txt", ".gz"})
    for stage in STAGES:
        report = save_stage_report(directory, stage, manifest['stages'][stage['id']])
        if report:
            paths.add(report)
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


def execute_run(run_dir, api_keys=None, *, stages=None, stop_after=None, bridge=None, client_factory=None,
                _held_lease=None, api_capacity=None):
    """Synchronous runner for scripts/tests; UI uses start_run's background worker."""
    from policy_mapping_v2.workflow.bridge import Bridge
    from policy_mapping_v2.workflow.transport import AgentFactory
    directory = Path(run_dir).resolve()
    lease = _held_lease or _lease(directory)
    from policy_mapping_v2.workflow.retention import expand_finished_run
    expanded = expand_finished_run(directory)  # resume needs plain checkpoints and journal
    factory = None
    scheduler = None
    logger = None
    no_work = False
    try:
        with _STATE_LOCK:
            manifest = read_json(_manifest_path(directory))
            manifest["stages"].setdefault("pdf", {"status": "completed", "attempts": [],
                "current_attempt": None, "reused_saved_extraction": True, "last_error": ""})
            current_code = _code_provenance(local=manifest["settings"]["agents"]["agent5"]["provider"] == "local")
            frozen = _verify_frozen(directory, manifest, current_code=current_code)
            explicit = stages is not None
            selected = list(stages) if explicit else frozen.get('stage_test', {}).get(
                'selected_stages', [stage["id"] for stage in STAGES])[:]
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
            # Share decoded checkpoints between stages. Rehash the current
            # files and verify their assets even when the decoded data is reused.
            decoded_checkpoints = {}
            saved_outputs = _previous_outputs(directory, manifest, decoded=decoded_checkpoints)
            imported = (saved_outputs["import"] if "import" in saved_outputs and manifest["stages"]["import"]["status"] in CONTINUABLE
                        else {"documents": manifest["documents"]})
            del saved_outputs
            logger = DurableAuditLogger.open(directory, run_id=manifest["run_id"], started_at_utc=manifest["created_at"])
            from policy_mapping_v2.workflow.stage_progress import StageProgress
            progress = StageProgress(directory, imported['documents'], STAGES)
            logger.progress = progress
            manifest.update(status="running", job_started_at=utc_now(), last_error="")
            _save(directory, manifest)
            logger.log_event(pipeline_stage="workflow", event_type="WORKFLOW_STARTED", status="RUNNING",
                             summary="Started the controlled workflow runner.",
                             payload={"selected_stages": selected, "stop_after": stop_after,
                                      "explicit_stage_rerun": explicit, "runtime_code_sha256": current_code["sha256"]})
        call_lock = threading.RLock()
        claimed = len(_calls(directory))
        work_window = frozen['settings'].get('work_window_seconds')
        deadline = time.monotonic() + work_window if work_window else None

        def check_cancel():
            if (directory / ".stop-requested").exists():
                raise WorkflowStopped("Stopped before starting another API request or stage.")
            if deadline is not None and time.monotonic() >= deadline:
                raise WorkflowStopped(f'The {work_window}-second work window ended. Resume to continue from saved work.')

        def before_call(**_):
            nonlocal claimed
            with call_lock:
                check_cancel()
                if claimed >= frozen["settings"]["max_api_calls"]:
                    raise WorkflowBudgetReached("Maximum API request count reached.")
                budget = frozen["settings"]["budget_usd"]
                if budget is not None:
                    calls = _calls(directory)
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
        from policy_mapping_v2.workflow.scheduling import PageScheduler
        from policy_mapping_v2.extraction.table_context import header_links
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
            settings = effective_settings(frozen["settings"], stage_id)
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
                if parallel_previous is None:
                    references = {}
                    previous = _previous_outputs(directory, manifest, decoded=decoded_checkpoints, references=references)
                else:
                    shared_outputs, shared_references = parallel_previous
                    previous = deepcopy(shared_outputs)
                    references = dict(shared_references)
                if "import" in previous and manifest["stages"]["import"]["status"] in CONTINUABLE:
                    imported = previous["import"]
                reuse = (frozen.get('policy_recovery') or {}).get('analysis_reuse') or {}
                saved_mapping = reuse.get("mapping_resume") or {}
                if (stage_id == "mapping" and "mapping" not in previous
                        and saved_mapping.get("profile_sha256") == frozen["profile_sha256"]):
                    checkpoint = Path(saved_mapping["checkpoint"]).resolve()
                    if directory not in checkpoint.parents or file_digest(checkpoint) != saved_mapping["sha256"]:
                        raise ValueError("Saved partial Roadmap mapping changed")
                    previous["mapping"] = read_json(checkpoint)
                omission_resume = reuse.get('omission_resume', {}).copy()
                if stage_id == "closure" and previous_stage_status in {"failed", "partial", "interrupted"} and "mapping" in previous:
                    from policy_mapping_v2.closure.omission_checkpoints import (
                        bound_omission_checkpoints,
                        omission_resume_seed,
                    )
                    bound = bound_omission_checkpoints(directory,
                        {doc["source_id"]: doc for doc in imported["documents"]},
                        mapping_output_sha256=manifest["stages"]["mapping"]["output_sha256"])
                    for row in previous["mapping"]["documents"]:
                        if saved := bound.get(row["source_id"]):
                            references.pop('mapping', None)
                            row["mapping"] = saved["data"]["mapping"]
                            omission_resume[row["source_id"]] = omission_resume_seed(saved["data"])
                            logger.log_event(pipeline_stage="closure", event_type="OMISSION_PASS_RESTORED",
                                status="RECORDED", source_id=row["source_id"],
                                summary=f"Resumed after saved omission pass {saved['data']['pass_number']}.",
                                payload={"checkpoint": saved["path"], "sha256": saved["sha256"]})
                if stage_id not in {"pdf", "import"} and factory is None:
                    factory = AgentFactory(settings=frozen["settings"], profile=profile, run_dir=directory, logger=logger,
                        api_keys=api_keys or {}, documents=imported["documents"],
                        before_call=before_call, check_cancel=check_cancel, client_factory=client_factory,
                        api_capacity=api_capacity)
                attempt_number = len(stage["attempts"]) + 1
                stage_dir = directory / "stages" / stage_id / f"attempt-{attempt_number:04d}"
                attempt = {"attempt": attempt_number, "directory": str(stage_dir), "status": "running",
                           "started_at": utc_now(), "upstream": {parent: manifest["stages"][parent].get("output_sha256")
                               for parent in _STAGE_BY_ID[stage_id]["requires"]},
                           "configuration_sha256": manifest["configuration_sha256"]}
                if frozen["settings"].get("stage_models"):
                    attempt["model_settings"] = {
                        role: settings["table_reader"] if role == "table_reader" else settings["agents"][role]
                        for role in model_roles(settings, stage_id)}
                inputs = {"documents": imported["documents"], "previous": previous}
                recorded = _stage_input_record(inputs, references) if settings['lean_artifacts'] else inputs
                input_path = atomic_record(stage_dir / 'input.md', recorded)
                attempt['input_sha256'] = file_digest(input_path)
                stage["attempts"].append(attempt)
                stage.update(status="running", current_attempt=attempt_number, last_error="", output_path=None,
                             output_sha256=None)
                atomic_record(stage_dir / "attempt.md", attempt)
                _save(directory, manifest)
                logger.log_event(pipeline_stage=stage_id, event_type="STAGE_STARTED", status="RUNNING",
                                 summary=f"Started {stage_id} attempt {attempt_number}.", payload=attempt)
                logger.update_run_summary(api_cost=cost_summary(_calls(directory), frozen["pricing"]))
            started = time.perf_counter()
            with progress.lock:
                progress.documents = {doc['source_id']: doc for doc in imported['documents']}
            progress.begin(stage_id, previous.get(stage_id))
            stage_factory = factory.for_stage(stage_id, settings) if factory else None
            try:
                context = {"run_id": manifest["run_id"], "country": frozen["country"], "run_dir": directory,
                           "stage_dir": stage_dir / "artifacts", "logger": logger,
                           "workflow_stage": stage_id, "stage_progress": progress,
                           "models": _model_configuration(settings), "agent_factory": stage_factory,
                           "model_configuration": {
                               f"agent_{i}_{field}": str(settings["agents"][f"agent{i}"][key]
                                   if settings["agents"][f"agent{i}"][key] is not None else "API default")
                               for i in range(1, 6) for field, key in
                               (("model", "model"), ("provider", "provider"), ("reasoning", "reasoning_effort"))},
                           "check_cancel": check_cancel, "include_images": frozen["settings"]["include_images"],
                           "before_call": before_call, "pricing": frozen["pricing"],
                           "reuse_pdf_results": previous_stage_status not in SUCCESS,
                           "settings": settings, "page_scheduler": scheduler,
                           "rules_version": profile["rules_version"], "methodology_version": profile["methodology_version"]}
                context["roadmap_snapshot"] = profile["roadmap"]
                context["profile_sha256"] = profile["sha256"]
                context["focused_page_image_ids"] = (frozen.get("policy_recovery") or {}).get("focused_page_image_ids", [])
                context['omission_resume'] = omission_resume
                if settings.get("table_reader"):
                    context["model_configuration"].update({"table_reader_" + key: str(value)
                        for key, value in settings["table_reader"].items()})
                if stage_id == "export":
                    context["model_configuration"].update({
                        f"{stage}_{role}_{key}": str(parameters[key] if parameters[key] is not None else "API default")
                        for stage, overrides in settings.get("stage_models", {}).items()
                        for role, parameters in overrides.items()
                        if manifest["stages"][stage]["attempts"]
                        for key in ("provider", "model", "reasoning_effort")})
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
                    from policy_mapping_v2.extraction.pdf_stage import run_pdf_stage
                    output = run_pdf_stage(read_json(directory / "inputs/pdf-inputs.json")["documents"], context,
                                           api_keys=api_keys or {}, client_factory=client_factory)
                elif stage_id == "import":
                    if manifest.get("input_kind") == "uploaded_pdfs":
                        from policy_mapping_v2.extraction.importer import import_documents
                        paths = previous["pdf"].get("source_paths", [])
                        if not paths:
                            raise ValueError("PDF extraction has no usable assembled documents")
                        from policy_mapping_v2.extraction.pdf_stage import import_paths
                        paths = import_paths(previous["pdf"], read_json(directory / "inputs/pdf-inputs.json")["documents"],
                                             context["stage_dir"] / "failed-documents")
                        output = import_documents(paths, context['stage_dir'] / 'inputs', defer_reproducible_images=(
                            frozen['settings'].get('lean_artifacts', False) and not frozen['settings']['include_images']))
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
                        if frozen.get('stage_test'):
                            from policy_mapping_v2.extraction.importer import import_documents
                            output = import_documents([d['content_path'] for d in imported['documents']],
                                context['stage_dir']/'inputs', defer_reproducible_images=(
                                    frozen['settings']['lean_artifacts'] and not frozen['settings']['include_images']))
                            output['artifact_hashes'] = {str(p.relative_to(directory)):file_digest(p)
                                for p in (context['stage_dir']/'inputs').rglob('*') if p.is_file()}
                            manifest.update(documents=output['documents'], warnings=output.get('warnings',[]))
                        else:
                            output = imported
                else:
                    output = runner.run(stage_id, inputs, context)
                if output.get("system_audit_log"):
                    logger.adopt_export_snapshot(output["system_audit_log"])
                if stage_id == "export":
                    from policy_mapping_v2.workflow.logbook import compact_audit_result
                    output = compact_audit_result(output, logger.audit_reference())
                    if output.get('artifacts',{}).get('workbook'):
                        from policy_mapping_v2.export.deliverables import publish_result_workbook
                        published = publish_result_workbook(directory,output)
                        logger.log_event(pipeline_stage='export',event_type='RESULT_WORKBOOK_PUBLISHED',
                            status='SAVED',summary='Analytical workbook copied to the run root and outputs folder.',
                            payload=published)
                progress.finish(stage_id, output)
                summary = output.get('summary', {})
                all_failed = bool(summary.get('documents')) and summary.get('failed') == summary['documents']
                outcome = 'blocked' if blocked else ('failed' if all_failed and stage_id != 'export' else
                    ('partial' if summary.get('partial', 0) else
                     ('completed_with_warnings' if output.get('partial') else 'completed')))
                reason = ''
                if outcome in {'failed', 'blocked', 'partial'}:
                    reason = '; '.join(str(row['error']) for row in output.get('documents', []) if row.get('error'))
                    reason = reason or 'Some source pages remain unresolved; available results were preserved.'
                checkpoint = write_stage_checkpoint(directory, stage_dir, _STAGE_BY_ID[stage_id],
                                                    {**stage, 'status': outcome, 'last_error': reason}, output)
                with _STATE_LOCK:
                    stage.update(status=outcome,
                                 output_path=str(checkpoint), output_sha256=file_digest(checkpoint), last_error=reason)
                    if stage_id == "mapping":
                        stage["pending_reviews"] = [review for row in output.get("documents", [])
                                                    for review in row.get("pending_reviews", [])]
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
                save_stage_report(directory, _STAGE_BY_ID[stage_id], stage)
                with _STATE_LOCK:
                    attempt.update(completed_at=utc_now(), duration_seconds=time.perf_counter() - started)
                    atomic_record(stage_dir / "attempt.md", attempt)
                    _save(directory, manifest)
                logger.checkpoint(journal_only=frozen['settings'].get('lean_artifacts', False))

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
            shared_references = {}
            shared_previous = _previous_outputs(directory, manifest, decoded=decoded_checkpoints,
                                                references=shared_references)
            for key in _descendants('actions') | _descendants('targets'):
                shared_previous.pop(key, None)
                shared_references.pop(key, None)
            failures = []
            with ThreadPoolExecutor(max_workers=2, thread_name_prefix='policy-branch') as branches:
                futures = [branches.submit(run_stage, key, (shared_previous, shared_references)) for key in group]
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
                lean = frozen['settings'].get('lean_artifacts', False)
                if completed or lean:
                    from policy_mapping_v2.workflow.retention import compact_stage_inputs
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
                logger.checkpoint(journal_only=completed or lean)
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
                if (lean and not no_work and manifest.get("status") in SUCCESS
                        and manifest["stages"]["export"]["status"] in SUCCESS):
                    # run-storage-2: resume state and journal are kept as verified gzip copies.
                    from policy_mapping_v2.workflow.retention import compact_finished_run
                    manifest["finished_run_storage"] = compact_finished_run(directory)
                    _save(directory, manifest)
            if no_work and expanded:
                # Nothing ran: put the finished run back the way it was.
                from policy_mapping_v2.workflow.retention import compact_finished_run
                compact_finished_run(directory)
        finally:
            lease.close()
    return load_run(directory)


def start_run(run_dir, api_keys, stages=None, stop_after=None):
    directory = Path(run_dir).resolve()
    require_fresh_code()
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


def job_status(run_dir, *, run=None, include_calls=True):
    directory = Path(run_dir).resolve()
    job = {key: value for key, value in _JOBS.get(str(directory), {}).items() if key != "thread"}
    running = _is_locked(directory)
    if run is None:
        run = read_json(_manifest_path(directory))
    if not job:
        job = {"status": "running" if running else run["status"]}
    job["running"] = running
    job["active_calls"] = _active_progress_calls(directory, run) if running and include_calls else []
    job["stop_requested"] = (directory / ".stop-requested").exists()
    return job


def _active_progress_calls(directory, run):
    from policy_mapping_v2.workflow.stage_progress import page_snapshot

    identities = set()
    for stage, state in run["stages"].items():
        if state["status"] != "running":
            continue
        for document in run.get("documents", []):
            if not document.get("source_id"):
                continue
            progress = page_snapshot(directory, stage, document, state)
            for page in progress["pages"].values():
                identities.update(page.get("active_requests", ()))
    now = datetime.now().astimezone()
    active = []
    for identity in sorted(identities):
        if Path(identity).name != identity:
            continue
        path = saved_path(directory / "calls" / (identity + ".json"))
        if path.is_file():
            call = read_json(path)
            if call["status"] == "running":
                active.append({**call, "elapsed_seconds": max(0,
                    (now - datetime.fromisoformat(call["started_at"])).total_seconds())})
    return active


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
