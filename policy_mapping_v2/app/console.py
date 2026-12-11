"""Independent control console from PDF upload to FAO policy mapping."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
from urllib.parse import urlencode

PROJECT_ROOT = Path(__file__).resolve().parents[2]  # Streamlit runs this file as a script.
sys.path[:] = [str(PROJECT_ROOT)] + [p for p in sys.path if p != str(PROJECT_ROOT)]

import pandas as pd
import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

from policy_mapping_v2.workflow import controller
from policy_mapping_v2.extraction import importer
from policy_mapping_v2.workflow.logbook import journal_path
from policy_mapping_v2.workflow.stage_models import effective_settings, model_roles
from policy_mapping_v2.workflow.storage import markdown_preview, read_json, saved_path

OUTPUTS = controller.OUTPUTS
LOCAL_ONLY = controller.LOCAL_ONLY
SUCCESS = {"completed", "completed_with_warnings", "succeeded", "complete", "accepted"}
CONTINUABLE = SUCCESS | {"partial"}
ACTIVE = {"running", "queued", "starting", "stopping", "stop_requested"}
AGENTS = {
    "agent1": "Agent 1 · Policy action extraction",
    "agent2": "Agent 2 · Policy target extraction",
    "agent3": "Agent 3 · Roadmap action matching",
    "agent4": "Agent 4 · Roadmap target matching",
    "agent5": "Agent 5 · Evidence, precision and omission checks",
}


def secret_default(provider):
    names = ("OPENAI_API_KEY",) if provider == "openai" else ("ANTHROPIC_API_KEY", "CLAUDE_API_KEY")
    for name in names:
        if os.getenv(name):
            return os.environ[name]
    try:
        return next((str(st.secrets[name]) for name in names if st.secrets.get(name)), "")
    except StreamlitSecretNotFoundError:
        return ""


def source_label(source):
    if source.get('label'):
        return source['label']
    model = source.get("model") or "model unavailable"
    provider = source.get("provider") or "provider unavailable"
    pages = source.get("total_pdf_pages", source.get("pages", "?"))
    timestamp = source.get("timestamp") or Path(source["path"]).parent.name
    return f"{source['filename']} · {pages} pages · {provider}/{model} · {timestamp}"


def run_directory(run):
    return Path(run.get("directory") or run.get("run_directory") or run.get("path") or OUTPUTS / run["run_id"])


def stage_states(run):
    values = run.get("stages", {})
    if isinstance(values, list):
        return {item.get("id", item.get("stage")): item for item in values}
    return values


def stage_status(run, identity):
    value = stage_states(run).get(identity, {})
    return value if isinstance(value, str) else value.get("status", "pending")


def eligible(run, stage):
    if stage["id"] == "export" and all(stage_status(run, identity) not in {"pending", "running", "stale"}
            for identity in ("actions", "targets", "evidence", "mapping", "closure")):
        return True
    return all(stage_status(run, requirement) in CONTINUABLE for requirement in stage.get("requires", []))


def keys_needed(run, stages=None):
    """Only require credentials for agent stages that may make an API call."""
    selected = set(stages if stages is not None else [stage["id"] for stage in controller.STAGES])
    settings = run.get("settings", {})
    providers = set()
    for stage in selected:
        effective = effective_settings(settings, stage)
        if stage == "pdf":
            if run.get("input_kind") != "uploaded_pdfs":
                continue
            extraction = effective.get("pdf_extraction") or {}
            if extraction.get("backend") not in {"local", "docling"}:
                providers.update(extraction.get(role, {}).get("provider", "openai")
                                 for role in ("extractor", "auditor"))
            # Without an explicit OCR model override, the fallback stays optional.
            if not settings.get("stage_models", {}).get("pdf"):
                continue
        for role in model_roles(effective, stage):
            parameters = effective.get("table_reader", {}) if role == "table_reader" else effective.get("agents", {}).get(role, {})
            providers.add(parameters.get("provider", "openai"))
    return providers - {"local"}


def catalog(provider):
    from policy_mapping_v2.workflow.catalog import load_catalog
    key = f"policy_catalog_{provider}"
    if key not in st.session_state:
        st.session_state[key] = load_catalog(provider)
    return st.session_state[key]


def sidebar():
    if LOCAL_ONLY:
        with st.sidebar:
            st.subheader("Local inference")
            st.caption("Docling and all five policy agents run on this computer. Use a loopback llama.cpp server with a vision model.")
        return {}, "local", None
    with st.sidebar:
        st.subheader("API access")
        keys = {
            "openai": st.text_input("OpenAI API key", type="password", value=secret_default("openai"), key="policy_openai_key"),
            "claude": st.text_input("Claude API key", type="password", value=secret_default("claude"), key="policy_claude_key"),
        }
        provider = st.radio("Default API provider", ["OpenAI", "Claude"], horizontal=True, key="policy_default_provider").lower()
        workspace = None
        if provider == "claude":
            workspace = st.text_input("Claude workspace ID (optional)", value=os.getenv("ANTHROPIC_WORKSPACE_ID", ""), key="policy_claude_workspace").strip() or None
        if st.button("Refresh models and pricing", disabled=not keys[provider].strip(),
                     help="Check model availability and update official prices for cost estimates."):
            try:
                from policy_mapping_v2.workflow.catalog import refresh_catalog
                with st.spinner("Refreshing models and official prices"):
                    result = refresh_catalog(provider, keys[provider])
                st.session_state[f"policy_catalog_{provider}"] = result
                for error in result.get("errors", []):
                    st.warning(error.get("error", str(error)))
            except Exception as exc:
                st.error(str(exc))
    return keys, provider, workspace


def model_configuration(provider, workspace):
    if provider == "local":
        from policy_mapping_v2.local_llm.client import DEFAULT_MODEL, DEFAULT_SERVER
        server = st.text_input("Local llama.cpp address", value=DEFAULT_SERVER)
        model = st.text_input("Loaded vision model alias", value=DEFAULT_MODEL).strip()
        tokens = st.number_input("Maximum output tokens per inference", min_value=256, max_value=128000,
                                 value=8192, step=256)
        timeout = st.number_input("Local inference timeout (seconds)", min_value=1, max_value=1800, value=900)
        thinking = st.checkbox("Use the model’s default thinking behavior", value=True)
        parameters = {"provider": "local", "server": server, "model": model, "max_output_tokens": int(tokens),
                      "timeout_seconds": int(timeout), "reasoning_effort": None if thinking else "none"}
        st.caption("All agents and the table reader use the same loaded vision model. Each independent review uses its own request.")
        return {identity: dict(parameters) for identity in (*AGENTS, "table_reader")}
    values = {}
    for identity, label in {**AGENTS, "table_reader": "Table reader and OCR repair"}.items():
        with st.expander(label):
            providers, models, reasoning = st.columns(3)
            chosen = providers.selectbox("Provider", ["openai", "claude"], index=int(provider == "claude"),
                format_func=lambda value: "OpenAI" if value == "openai" else "Claude", key=f"policy_{provider}_{identity}_provider")
            known = catalog(chosen)
            default = "claude-haiku-5-5" if chosen == "claude" else "gpt-6-luna"
            entries = {row["model_id"]: row for row in known.get("models", [])}
            options = list(dict.fromkeys([default, *entries, "Custom model ID…"]))
            selected = models.selectbox("Model", options, key=f"policy_{chosen}_{identity}_model")
            model = models.text_input("Custom model ID", key=f"policy_{chosen}_{identity}_custom").strip() if selected == "Custom model ID…" else selected
            effort_options = entries.get(model, {}).get("reasoning_efforts") or (
                ["low", "medium", "high", "xhigh", "max"] if chosen == "claude" else ["none", "low", "medium", "high", "xhigh", "max"])
            effort_options = [value for value in effort_options if value in {"none", "low", "medium", "high", "xhigh", "max"}]
            desired = "high" if identity in {"agent5", "table_reader"} else "low"
            options_effort = ["API default", *effort_options]
            effort = reasoning.selectbox("Reasoning", options_effort,
                index=options_effort.index(desired) if desired in options_effort else 0, key=f"policy_{chosen}_{identity}_effort")
            columns = st.columns(3)
            with columns[0]:
                tokens = st.number_input("Maximum output tokens", min_value=256, max_value=128000,
                    value=min(32000, int(entries.get(model, {}).get("max_output_tokens") or 128000)), step=256,
                    key=f"policy_{chosen}_{identity}_tokens")
            with columns[1]:
                timeout = st.number_input("API timeout (seconds)", min_value=1, max_value=1800, value=600,
                    key=f"policy_{chosen}_{identity}_timeout")
            with columns[2]:
                attempts = st.number_input("Maximum API attempts", min_value=1, max_value=5, value=2,
                    key=f"policy_{chosen}_{identity}_attempts")
            values[identity] = {"provider": chosen, "model": model,
                "reasoning_effort": None if effort == "API default" else effort,
                "max_output_tokens": int(tokens), "timeout_seconds": int(timeout), "attempts": int(attempts)}
            if chosen == "claude" and workspace:
                values[identity]["claude_workspace_id"] = workspace
    return values


def source_inspector(rows):
    if not rows:
        return
    with st.expander("Inspect extracted source and page references"):
        selected = st.selectbox("Source to inspect", list(range(len(rows))), format_func=lambda index: source_label(rows[index]), key="policy_source_inspect")
        source = rows[selected]
        st.json({key: value for key, value in source.items() if key != "label"}, expanded=False)
        try:
            document = read_json(source['path'])
            numbers = [page["pdf_page_number"] for page in document.get("pages", [])]
            if numbers:
                number = st.selectbox("Actual PDF page to inspect", numbers, key=f"policy_source_page_{source.get('content_sha256', selected)}")
                page = next(page for page in document["pages"] if page["pdf_page_number"] == number)
                st.caption(f"Actual PDF page {number} · Printed label: {page.get('printed_page_label') or 'unavailable'} · {page.get('status', 'unknown')}")
                st.json(page, expanded=False)
        except (OSError, ValueError) as exc:
            st.warning(f"Source preview unavailable: {exc}")


@st.cache_data(ttl=20, show_spinner=False)
def saved_stage_one_catalog(workflow_outputs):
    return importer.discover_sources(None, workflow_paths=importer.stage_one_paths(workflow_outputs))


def create_workflow(provider, workspace):
    from policy_mapping_v2.rules.profiles import CACHE_PROFILE, LATEST_PROFILE, RECALL_PROFILE, available_profiles

    st.subheader("New workflow")
    mode = st.radio("Document input", ["Upload PDFs", "Use saved Stage 1"], horizontal=True, key="policy_input_mode")
    uploaded = st.file_uploader("Upload PDFs (up to 200 documents)", type=["pdf"], accept_multiple_files=True,
                               key="policy_pdf_uploads") if mode == "Upload PDFs" else []
    uploaded = uploaded or []
    country = st.text_input("Country", placeholder="For example, Ethiopia", key="policy_country")
    sources, selected = [], []
    if mode == "Use saved Stage 1":
        try:
            with st.spinner('Finding saved PDF extractions'):
                sources = saved_stage_one_catalog(str(OUTPUTS))
            sources = [source for source in sources if source['status'] != 'invalid']
        except Exception as exc:
            st.error(f"Could not discover extracted documents: {exc}")
    by_path = {str(row["path"]): row for row in sources}
    if mode == "Use saved Stage 1":
        selected = st.multiselect("Saved PDF extractions", list(by_path), default=[],
            format_func=lambda path: source_label(by_path[path]), key="policy_selected_sources")
    chosen = [by_path[path] for path in selected]
    hashes = [row.get("pdf_sha256") for row in chosen if row.get("pdf_sha256")]
    duplicate_variants = mode == "Use saved Stage 1" and len(hashes) != len(set(hashes))
    if duplicate_variants:
        st.warning("Two extraction versions of the same PDF are selected. Choose one version for each original PDF.")
    if not sources and mode == "Use saved Stage 1":
        st.info("No saved extractions found. Choose Upload PDFs to extract content here.")
    if chosen:
        st.dataframe(pd.DataFrame([{key: row.get(key) for key in ("filename", "provider", "model", "pages", "warning_pages", "pdf_sha256")} for row in chosen]), hide_index=True, width="stretch")
        warnings = [f"{row['filename']}: {warning}" for row in chosen for warning in row.get("warnings", [])]
        if warnings:
            from policy_mapping_v2.extraction.importer import warning_levels
            levels = warning_levels(warnings)
            attention = levels["blocking"] + levels["review"]
            if levels["blocking"]:
                st.warning(f"{len(levels['blocking'])} extraction note(s) leave a page incomplete; the export will be PARTIAL.")
            with st.expander(f"Extraction notes needing attention ({len(attention)})", expanded=bool(levels["blocking"])):
                for label, items in (("Incomplete page", levels["blocking"]), ("Review", levels["review"])):
                    for warning in items:
                        st.write(f"**{label}:** {warning}")
                if not attention:
                    st.write("None.")
            with st.expander(f"Information only ({len(levels['information'])})"):
                st.caption("Provenance notes: retained images, verified blank or image-only pages, completed repairs "
                           "and the standard zero-omission disclaimer. They do not affect the result.")
                for warning in levels["information"]:
                    st.write(warning)
    source_inspector(chosen)
    with st.expander("Processing limits and source images"):
        table_images = st.checkbox("Read tables from original PDF images", value=True, key="policy_table_images",
            help="The table reader transcribes evidence directly from the original layout. Agent 5 verifies that evidence.")
        images = st.checkbox("Include other available source page images", value=False, key="policy_include_images")
        budget = None
        if not LOCAL_ONLY:
            budget = st.number_input("Estimated API budget (USD)", min_value=0.01, value=None, step=1.0,
                placeholder="Optional", key="policy_budget",
                help="Estimates use reported usage and verified pricing.")
        max_calls = st.number_input("Maximum inference attempts for the workflow" if LOCAL_ONLY else
            "Maximum API request attempts for the workflow", min_value=1,
            max_value=100000, value=5000, step=100, key="policy_max_calls")
        policy_workers = st.number_input("Concurrent policy page batches", min_value=1,
            max_value=100, value=1 if LOCAL_ONLY else 100, key="policy_page_workers")
        keep_full_archive = st.checkbox('Save a separate audit ZIP and Excel logbook', value=False,
            help='The workflow keeps its full Markdown journal and the receipts needed to inspect or resume a run.')
        five_minute_window = st.checkbox('Pause new work after five minutes', value=False,
            help='The workflow stops starting work at five minutes. Requests already running can finish, and you can resume from saved work.')
    if mode == "Upload PDFs":
        with st.expander("PDF extraction settings"):
            ocr = st.checkbox('Enable Docling OCR', value=True)
            full_ocr = st.checkbox('Force full-page OCR for scanned PDFs', value=False, disabled=not ocr)
            ocr_engine = st.selectbox('Docling OCR engine', ['rapidocr', 'easyocr'])
            language = st.text_input('OCR language codes (EasyOCR only)', value='en', disabled=ocr_engine!='easyocr')
            artifacts_path = st.text_input('Optional Docling model directory',
                value=os.getenv('POLICY_WORKFLOW_DOCLING_MODELS', '') if LOCAL_ONLY else '',
                help='Use a local copy of the Docling model files. The first extraction may download missing models.')
            docling_options = {'ocr':ocr, 'force_full_page_ocr':full_ocr and ocr,'ocr_engine':ocr_engine,
                'ocr_languages':[code.strip() for code in language.split(',') if code.strip()],
                'artifacts_path':artifacts_path.strip(), 'local_llm':{'enabled':False}}
            if not LOCAL_ONLY:
                vision_text_repair = st.checkbox('Allow reader model to repair unresolved OCR', value=True, disabled=not ocr,
                    help='After local page and crop retries, send only pages with unresolved text to the selected reader model. Requests and costs count toward the workflow limits.')
                repair_page_limit = st.number_input('Maximum image-repair pages per document', min_value=0, max_value=100,
                    value=10, disabled=not ocr or not vision_text_repair,
                    help='At most one provider request per repair page. Exhausted or failed repairs retain their text, source image and warning.')
                docling_options['text_repair'] = {'vision_fallback':vision_text_repair, 'max_vision_pages':int(repair_page_limit)}
            else:
                docling_options['text_repair'] = {'vision_fallback':False}
            if not LOCAL_ONLY:
                llm_enabled = st.checkbox('Organize Docling prose with a local LLM', value=False,
                    help='Optional. Docling already labels and orders source blocks. Enable this to let a local model propose prose groups.')
                if llm_enabled:
                    from policy_mapping_v2.local_llm.local_setup import load_config
                    local_defaults = load_config()
                    server = st.text_input('Local llama.cpp server', value=f"http://127.0.0.1:{local_defaults['server']['port']}",
                        help='Start the local model server before running the workflow.')
                    model = st.text_input('Local model ID', value='auto')
                    context_tokens = st.number_input('Local context tokens', min_value=1024,max_value=262144,value=local_defaults['server']['context_tokens'],step=1024)
                    output_tokens = st.number_input('Local maximum output tokens',min_value=64,max_value=8192,value=512,step=64)
                    thinking = st.checkbox('Enable local model thinking',value=False)
                    docling_options['local_llm'].update(enabled=True,server=server,model=model,
                        context_tokens=int(context_tokens),max_output_tokens=int(output_tokens),enable_thinking=thinking)
    with st.expander("Models and reasoning"):
        profile_labels = {row["profile_id"]: row["label"] for row in available_profiles()}
        profile = st.selectbox("Rule profile", [LATEST_PROFILE, CACHE_PROFILE, RECALL_PROFILE],
            format_func=lambda pid: profile_labels.get(pid, pid), key="policy_rule_profile",
            help="The latest profile is the default. The prompt-cache pilot packages Stage 6 requests so the "
                 "provider can reuse cached input. The paper baseline reproduces the working-paper rules.")
        agents = model_configuration(provider, workspace)
    reader = agents.pop("table_reader")
    settings = {"agents": agents, "profile": profile, "include_images": images,
        "table_reader": {"enabled": table_images, **reader},
        "budget_usd": float(budget) if budget is not None else None, "max_api_calls": int(max_calls),
        "policy_page_workers": int(policy_workers),
        "lean_artifacts": not keep_full_archive,
        "work_window_seconds": 300 if five_minute_window else None}
    settings["pdf_extraction"] = {"backend":"docling", "docling":docling_options if mode == "Upload PDFs" else {}}
    valid_input = 1 <= len(uploaded) <= 200 if mode == "Upload PDFs" else bool(selected)
    missing = []
    if not country.strip():
        missing.append("Enter the country for this workflow.")
    for identity, values in agents.items():
        if not values["model"].strip():
            missing.append(f"Choose or enter a model for {AGENTS[identity]}.")
    if table_images and not reader["model"].strip():
        missing.append("Choose or enter a model for the Table reader.")
    if len(uploaded) > 200:
        st.error("Upload at most 200 PDF documents.")
    elif not valid_input:
        st.info("Upload at least one PDF to enable workflow creation." if mode == "Upload PDFs" else
                "Select at least one saved extraction to enable workflow creation.")
    if valid_input and missing:
        st.info("Before creating the workflow:\n\n" + "\n".join(f"- {message}" for message in missing))
    if st.button("Create workflow", type="primary", disabled=not valid_input or duplicate_variants or bool(missing)):
        try:
            if LOCAL_ONLY:
                from policy_mapping_v2.local_llm.client import inspect_server
                runtime = inspect_server(reader["server"], reader["model"])
                for agent in (*agents.values(), settings["table_reader"]):
                    agent["local_runtime"] = runtime
            if mode == "Upload PDFs":
                documents = [{"filename": item.name, "pdf_bytes": item.getvalue()} for item in uploaded]
                directory = controller.create_pdf_run(documents, country.strip(), settings)
            else:
                directory = controller.create_run(selected, country.strip(), settings)
            st.session_state["policy_current_run"] = str(directory)
            st.query_params["run"] = Path(directory).name
            st.success("Source, rules and settings frozen. The workflow is ready to run.")
            st.rerun()
        except Exception as exc:
            st.error(f"Workflow creation failed: {exc}")


def open_saved_workflow(selected):
    st.session_state["policy_current_run"] = selected
    st.session_state["policy_workspace"] = "Workflow"
    st.query_params["run"] = Path(selected).name


def saved_workflows():
    st.subheader("Saved workflows")
    runs = controller.list_runs()
    if not runs:
        st.info("Saved workflows will appear here after you create one.")
        return
    by_path = {str(run_directory(run)): run for run in runs}
    selected = st.selectbox("Workflow to open", list(by_path),
        format_func=lambda path: f"{by_path[path].get('run_id', Path(path).name)} · {by_path[path].get('country', '')} · {by_path[path].get('status', 'saved')}",
        key="policy_saved_run")
    st.button("Open saved workflow", on_click=open_saved_workflow, args=(selected,), type="primary")


def launch_stages(directory, keys, *, stages=None, stop_after=None):
    try:
        controller.start_run(directory, api_keys=keys, stages=stages, stop_after=stop_after)
        st.rerun()
    except Exception as exc:
        st.error(f"Could not start workflow: {exc}")


@st.dialog("Confirm PDF extraction API costs", dismissible=False)
def confirm_pdf_run(directory, keys, *, stages=None, stop_after=None):
    run = controller.load_run(directory)
    documents = run.get("documents", [])
    st.warning(f"This run covers {len(documents)} PDFs ({sum(d.get('total_pdf_pages', 0) for d in documents)} pages) and can incur API charges.")
    extraction = run["settings"]["pdf_extraction"]
    if extraction.get('backend') == 'docling':
        repair = extraction['docling'].get('text_repair', {})
        pdf_settings = effective_settings(run["settings"], "pdf")
        reader = pdf_settings.get("table_reader", {})
        if model_roles(pdf_settings, "pdf"):
            st.info(f"Docling extracts locally. For unresolved OCR, {reader['model']} can receive up to {repair['max_vision_pages']} page images per document, one request per page.")
        else:
            st.info('PDF extraction and OCR repair run locally. Later policy stages can incur API charges.')
    else:
        st.write(f"Content extractor: {extraction['extractor']['model']} · {extraction['extractor']['reasoning_effort']}. Content auditor: {extraction['auditor']['model']} · {extraction['auditor']['reasoning_effort']}.")
    st.caption("Selected policy stages can send PDF text and source images to their model providers. In-flight requests may finish after a limit is reached.")
    accepted = st.checkbox("I authorize sending the selected inputs and approve the potential API costs",
        key=f"policy_pdf_costs_{directory.name}")
    if st.button("Confirm and run", type="primary", disabled=not accepted):
        controller.record_cost_confirmation(directory, stages=stages, stop_after=stop_after)
        st.session_state.pop("policy_pending_pdf_start", None)
        launch_stages(directory, keys, stages=stages, stop_after=stop_after)
    if st.button("Cancel PDF processing"):
        st.session_state.pop("policy_pending_pdf_start", None)
        st.rerun()


def pdf_cost_confirmation_needed(run, selected, providers, keys):
    if run.get("input_kind") != "uploaded_pdfs" or "pdf" not in selected:
        return False
    if providers:
        return True
    # A key is optional for local Docling. When present, it can still enable paid OCR repair.
    settings = effective_settings(run.get("settings", {}), "pdf")
    repair = settings.get("pdf_extraction", {}).get("docling", {}).get("text_repair", {})
    provider = settings.get("table_reader", {}).get("provider")
    return bool(model_roles(settings, "pdf") and repair.get("max_vision_pages") and keys.get(provider, "").strip())


def start_from_console(directory, keys, run, *, stages=None, stop_after=None):
    selected = list(stages) if stages is not None else [stage['id'] for stage in controller.STAGES
        if stage_status(run, stage['id']) not in SUCCESS]
    if stop_after in selected:
        selected = selected[:selected.index(stop_after)+1]
    if pdf_cost_confirmation_needed(run, selected, keys_needed(run, selected), keys):
        st.session_state["policy_pending_pdf_start"] = {"directory": str(directory), "stages": stages, "stop_after": stop_after}
    else:
        launch_stages(directory, keys, stages=stages, stop_after=stop_after)


@st.dialog('Confirm repeated stage-range tests')
def confirm_stage_tests(directory, keys, start, stop, settings, count, parallel, request_limit):
    """Prepare one frozen template for the range, then run ``count`` independent copies of it."""
    from policy_mapping_v2.workflow import repeated_tests
    from policy_mapping_v2.workflow.stage_ranges import prepare
    labels = {stage['id']: stage['label'] for stage in controller.STAGES}
    st.warning(f'This starts {count} independent runs of {labels[start]} → {labels[stop]}. '
               f'API charges can multiply by approximately {count}. Each run has its own request limit and spending budget.')
    st.write(('Runs execute simultaneously' if parallel else 'Runs execute one after another') +
             ' with the same saved upstream checkpoints, documents, rules, models, reasoning settings and pricing snapshot.')
    if parallel:
        st.caption(f'All runs share a maximum of {request_limit:,} API requests in flight and a bounded upload capacity. '
                   'Provider rate limits may reduce speed. Charges can accumulate faster than one after another.')
    approved = st.checkbox('I approve this number of runs and the potential total cost', key='policy_repeat_cost_approval')
    if st.button('Confirm and start runs', disabled=not approved, type='primary'):
        try:
            with st.spinner('Verifying and freezing the selected upstream checkpoints locally'):
                template = prepare(directory, start, stop, settings=settings)
            experiment = repeated_tests.prepare(template, count, reuse_extraction=start != 'pdf',
                stop_after=stop, parallel=parallel, request_limit=request_limit)
            repeated_tests.start(experiment, keys)
            st.session_state['policy_repeat_experiment'] = str(experiment)
            st.rerun()
        except Exception as exc:
            st.error(f'Could not start runs: {exc}')


def repeated_test_row(item):
    """Read a lightweight live manifest; never recover, restart or modify a worker."""
    prefix = f"Test {item['number']}"
    status = str(item.get('status', 'preparing')).replace('_', ' ').capitalize()
    directory = item.get('directory')
    if not directory:
        return f'{prefix} · {status}', None
    url = '?' + urlencode({'run': Path(directory).name})
    if item.get('status') in {'queued', 'preparing'}:
        return f'{prefix} · {status}', url
    try:
        manifest = read_json(Path(directory) / 'manifest.md')
        if not isinstance(manifest, dict):
            raise ValueError('Workflow manifest is not available')
        stages = stage_states(manifest)
        def state(stage):
            value = stages.get(stage['id'], {})
            return value if isinstance(value, str) else value.get('status', 'pending')
        active = [stage for stage in controller.STAGES if state(stage) in ACTIVE]
        problems = [stage for stage in controller.STAGES if state(stage) in {'failed','partial','interrupted'}]
        blocked = [stage for stage in controller.STAGES if state(stage) == 'blocked']
        touched = [stage for stage in controller.STAGES if state(stage) not in {'pending','stale'}]
        if active and manifest.get('status') in ACTIVE:
            selected = active  # Actions and Targets may both be running.
        elif problems or blocked:
            selected = (problems or blocked)[:1]
        else:
            selected = touched[-1:]
        if selected:
            detail = ' / '.join('Stage ' + stage['label'] + ' · ' +
                state(stage).replace('_',' ').capitalize() for stage in selected)
            return f'{prefix} · {detail}', url
        status = str(manifest.get('status', item.get('status','preparing'))).replace('_',' ').capitalize()
    except (OSError, ValueError, TypeError, KeyError):
        return f'{prefix} · {status} · Stage status temporarily unavailable', url
    return f'{prefix} · {status}', url


def repeated_test_status(experiment):
    state = read_json(Path(experiment)/'experiment.md')
    if state['status'] in {'running', 'starting'}:
        _live_repeated_tests(experiment)
    else:
        _render_repeated_tests(experiment, state)


@st.fragment(run_every=3)
def _live_repeated_tests(experiment):
    state = read_json(Path(experiment)/'experiment.md')
    if state['status'] not in {'running', 'starting'}:
        st.rerun()
    _render_repeated_tests(experiment, state)


def _render_repeated_tests(experiment, state):
    st.markdown('**Repeated stage-range test progress**')
    finished = sum(item['status'] not in {'running','preparing','queued'} for item in state['runs'])
    st.caption('Execution: ' + ('simultaneous' if state.get('execution_mode') == 'parallel' else 'one after another'))
    st.progress(finished / state['count'], text=f"Test series · {state['status']} · {finished}/{state['count']} finished")
    for item in state['runs']:
        label, url = repeated_test_row(item)
        if url:
            st.markdown(f'[{label}]({url})')
        else:
            st.write(label)
        if item.get('error'):
            st.caption(item['error'])
    if state['status'] in {'running','starting'}:
        if st.button('Stop test series', key='policy_repeat_stop'):
            from policy_mapping_v2.workflow import repeated_tests
            repeated_tests.stop(experiment)
            st.rerun()


def pdf_progress(directory, run):
    stage = stage_states(run).get("pdf", {})
    if stage.get("reused_saved_extraction"):
        return
    attempts = stage.get("attempts", [])
    if not attempts:
        return
    progress_path = saved_path(Path(attempts[-1]['directory']) / 'artifacts/progress.json')
    if not progress_path.is_file():
        return
    from html import escape
    progress = read_json(progress_path)
    with st.expander("PDF content extraction · Documents and pages", expanded=True):
        for document in progress.get("documents", []):
            st.markdown(f"**{document['source_id']} · {document['filename']}**")
            st.progress(float(document.get("fraction", 0)), text=document.get("message", document["status"]))
            tiles = []
            for number in range(1, document.get("total_pdf_pages", 0) + 1):
                page = document.get("pages", {}).get(str(number), {})
                final = page.get("final")
                failed = final in {"failed", "delivery_failed"} or document["status"] == "failed"
                done = final in {"accepted", "delivered_with_warnings"}
                running = page.get("preparation") == "running" or page.get("audit") == "running" or "running" in page.get("extraction", {}).values()
                color = "#fecaca" if failed else "#bbf7d0" if done else "#fef08a" if running else "#e2e8f0"
                message = escape(str(page.get("message", document.get("status", "queued"))), quote=True)
                tiles.append(f'<span title="{message}" style="display:inline-block;background:{color};color:#0f172a;padding:5px 8px;margin:3px;border-radius:4px">{number}</span>')
            st.markdown("".join(tiles), unsafe_allow_html=True)
            if document.get("error"):
                st.error(document["error"])
            if document.get("assembled_path"):
                path = Path(document["assembled_path"])
                if path.is_file() and directory.resolve() in path.resolve().parents:
                    markdown = path.with_suffix(".md")
                    if markdown.is_file():
                        st.download_button('Download extracted PDF Markdown', markdown.read_bytes(),
                            file_name=f"{document['source_id']}-content.md", mime='text/markdown',
                            key=f"pdf_md_{directory.name}_{document['source_id']}")


def evidence_progress(directory, run):
    from html import escape
    stage = stage_states(run).get('evidence', {})
    attempts = stage.get('attempts', [])
    if not attempts:
        return
    path = saved_path(Path(attempts[-1]['directory']) / 'artifacts/visual-progress.json')
    if not path.is_file():
        return
    progress = read_json(path)
    with st.expander('Stage 5 · Table-evidence progress', expanded=True):
        for source_id, document in progress.get('documents', {}).items():
            pages = list(document.get('pages', {}).values())
            done = sum(page['status'] in {'complete', 'reused'} for page in pages)
            active = sum(page['status'] == 'running' for page in pages)
            failed = sum(page['status'] in {'failed', 'interrupted'} for page in pages)
            reused = sum(page['status'] == 'reused' for page in pages)
            st.caption(f"{source_id} · {document['filename']}")
            st.progress(done / max(1, len(pages)), text=f'{done}/{len(pages)} table pages checked · '
                f'{active} active · {reused} reused · {failed} failed/interrupted')
            tiles = []
            for page in sorted(pages, key=lambda item: item['pdf_page_number']):
                status = page['status']
                color = ('#bbf7d0' if status in {'complete', 'reused'} else '#fef08a' if status == 'running'
                         else '#fecaca' if status in {'failed', 'interrupted'} else '#e2e8f0')
                label = escape(f"PDF p. {page['pdf_page_number']} · {status} · {page.get('error', '')}", quote=True)
                tiles.append(f'<span title="{label}" style="display:inline-block;background:{color};color:#0f172a;padding:5px 8px;margin:3px;border-radius:4px">{page["pdf_page_number"]}</span>')
            st.markdown(''.join(tiles), unsafe_allow_html=True)


def status_table(run):
    rows = []
    for stage in controller.STAGES:
        detail = stage_states(run).get(stage["id"], {})
        if not isinstance(detail, dict):
            detail = {"status": detail}
        attempts = detail.get("attempts", [])
        rows.append({"Stage": stage["label"], "Status": detail.get("status", "pending"),
            "Attempts": len(attempts) if isinstance(attempts, list) else attempts,
            "Message": detail.get("message", detail.get("last_error", detail.get("error", "")))})
    return rows


def render_logbook(directory):
    events = controller.log_events(directory)
    st.caption(f"{len(events)} recorded events. The logbook preserves attempts, input/output hashes, decisions, errors and API usage.")
    if not events:
        return
    stage_options = sorted({str(event.get("stage", event.get("pipeline_stage"))) for event in events
        if event.get("stage", event.get("pipeline_stage"))})
    selected_stages = st.multiselect("Logbook stages", stage_options, key=f"policy_log_stage_{directory.name}")
    query = st.text_input("Search logbook", key=f"policy_log_search_{directory.name}").casefold().strip()
    filtered = [event for event in events if (not selected_stages or str(event.get("stage", event.get("pipeline_stage"))) in selected_stages)
        and (not query or query in json.dumps(event, ensure_ascii=False).casefold())]
    rows = [{"Time": event.get("timestamp", event.get("timestamp_utc", event.get("time", event.get("at", "")))),
        "Event": event.get("event", event.get("event_type", event.get("type", ""))),
        "Stage": event.get("stage", event.get("pipeline_stage", "")), "Document": event.get("document_id", event.get("source_id", "")),
        "Status": event.get("status", ""), "Message": event.get("message", event.get("summary", ""))} for event in filtered]
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    if filtered:
        index = st.selectbox("Event details", list(range(len(filtered))), format_func=lambda number: f"{number + 1} · {rows[number]['Time']} · {rows[number]['Event']}", key=f"policy_log_event_{directory.name}")
        st.json(filtered[index], expanded=False)
    journal = journal_path(directory)
    if journal.is_file():
        data = journal.read_bytes()
        mime = {'.md': 'text/markdown', '.gz': 'application/gzip'}.get(journal.suffix, 'application/x-ndjson')
        st.download_button('Download logbook', data, journal.name, mime,
            key=f'policy_log_download_{directory.name}', on_click='ignore')


def current_export_downloads(directory, run, *, include_audit=False):
    """Promote only the artifact set belonging to the current successful export."""
    export = stage_states(run).get("export", {})
    if not isinstance(export, dict) or export.get("status") not in SUCCESS or not export.get("output_path"):
        return
    root = directory.resolve()
    output = Path(export["output_path"]).resolve()
    if root not in output.parents:
        return
    artifacts = output.parent / "artifacts"
    workbooks = sorted(artifacts.glob("Policy_Mapping*.xlsx"))
    if workbooks:
        from policy_mapping_v2.export.deliverables import current_workbook
        workbooks[0] = current_workbook(directory,workbooks[0])
    downloads = [
        ("Download current analytical workbook", workbooks[0] if workbooks else None,
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        ("Download current workflow delivery ZIP", artifacts / "workflow-delivery.zip", "application/zip"),
        ("Download full Excel logbook", root / "logbook.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    ]
    if not include_audit:
        downloads = downloads[:1]
    from policy_mapping_v2.export.proposal_export import saved_proposal_workbook
    if proposal_workbook := saved_proposal_workbook(directory, run):
        downloads.insert(0, ("Download workbook with proposals", proposal_workbook,
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))
    available = [(label, path, mime) for label, path, mime in downloads
        if path and path.is_file() and root in path.resolve().parents]
    if available:
        st.markdown("**Results**")
        for column, (label, path, mime) in zip(st.columns(len(available)), available):
            with column, path.open("rb") as stream:
                st.download_button(label, stream, path.name, mime,
                    key=f"policy_current_export_{directory.name}_{path.name}")


def render_stage_reports(directory, run):
    from policy_mapping_v2.workflow.stage_reports import write_stage_report

    states = stage_states(run)
    stages = {stage['id']: stage for stage in controller.STAGES
              if isinstance(states.get(stage['id']), dict)
              and (states[stage['id']].get('attempts') or states[stage['id']].get('reused_saved_extraction'))
              and states[stage['id']].get('status') not in {'pending', 'running', 'stale'}}
    if not stages:
        st.info('Markdown reports appear as each stage saves its output.')
        return
    stage_id = st.selectbox('Stage report', list(stages), format_func=lambda key: stages[key]['label'],
                            key=f'policy_stage_report_{directory.name}')
    try:
        report = write_stage_report(directory, stages[stage_id], states[stage_id])
        if report is None:
            return
        data = report.read_bytes()
    except (OSError, ValueError, TypeError, KeyError) as exc:
        st.error(f'Markdown report unavailable. See the saved stage checkpoint in Raw artifacts. {exc}')
        return
    st.download_button('Download Markdown report', data, file_name=f'{stage_id}.md', mime='text/markdown',
                       key=f'policy_stage_report_download_{directory.name}_{stage_id}')
    text = markdown_preview(data.decode('utf-8'))
    limit = 50_000
    if len(text) > limit:
        st.caption('Preview limited to 50,000 characters. The Markdown download contains the full report and its saved workflow data.')
    st.markdown(text[:limit], unsafe_allow_html=False)


def render_artifacts(directory):
    artifacts = controller.artifact_files(directory)
    safe = []
    root = directory.resolve()
    for value in artifacts:
        path = Path(value).resolve()
        if root in path.parents and path.is_file():
            safe.append(path)
    if not safe:
        st.info("Artifacts appear here as each stage finishes. Previous attempts remain available.")
        return
    selected = st.selectbox("Artifact or raw request/response", safe,
        format_func=lambda path: str(path.relative_to(root)), key=f"policy_artifact_{directory.name}")
    st.caption(f"{selected.stat().st_size:,} bytes · {selected}")
    suffix = selected.suffix.lower()
    if suffix in {".json", ".jsonl", ".txt", ".md", ".csv"}:
        text = selected.read_text(encoding="utf-8", errors="replace")
        if suffix == ".json" and len(text) <= 500_000:
            try:
                st.json(json.loads(text), expanded=False)
            except ValueError:
                st.code(text, wrap_lines=True)
        else:
            st.code(text[:100_000], language="json" if suffix == ".jsonl" else None, wrap_lines=True)
            if len(text) > 100_000:
                st.caption("Preview limited to 100,000 characters. The download contains the complete artifact.")
    with selected.open("rb") as stream:
        st.download_button("Download selected artifact", stream, selected.name, key=f"policy_download_{directory.name}")


def _stage_progress_bar(run):
    completed = sum(stage_status(run, stage["id"]) in SUCCESS for stage in controller.STAGES)
    total = len(controller.STAGES)
    st.progress(completed / max(1, total), text=f"{completed}/{total} stages completed")


def _page_progress(directory, run, filters):
    with st.expander("Stage status details"):
        st.dataframe(pd.DataFrame(status_table(run)), hide_index=True, width="stretch")
    from policy_mapping_v2.app.progress_ui import render_progress
    selected = render_progress(directory, run, controller.STAGES, filters=filters)
    if selected == 'pdf':
        pdf_progress(directory, run)
    if selected == 'evidence' and not (directory / 'progress/evidence').exists():
        evidence_progress(directory, run)


@st.fragment(run_every=3)
def _live_progress(directory, filters):
    run = read_json(saved_path(directory / "manifest.json"))
    job = controller.job_status(directory, run=run, include_calls=filters is not None)
    if not job["running"]:
        st.rerun()
    _live_usage(directory)
    _stage_progress_bar(run)
    if job["stop_requested"]:
        st.info("Stop requested. In-flight requests may finish.")
    else:
        st.info(job.get("message") or "Workflow running. Outputs and logbook are saved as each request finishes.")
    if filters is not None:
        if calls := job.get("active_calls"):
            fields = ("agent", "provider", "model", "stage", "source_id", "page_ids", "attempt", "elapsed_seconds")
            st.dataframe(pd.DataFrame([{key: call.get(key) for key in fields} for call in calls]),
                         hide_index=True, width="stretch")
        _page_progress(directory, run, filters)


def range_agent_controls(directory, role, saved):
    """Choose one provider, model and reasoning effort for a role."""
    key = f"range_{directory.name}_{role}"
    provider_column, model_column, reasoning_column = st.columns(3)
    providers = ["local"] if saved["provider"] == "local" else ["openai", "claude"]
    provider = provider_column.selectbox("Provider", providers, index=providers.index(saved["provider"]),
        format_func={"openai": "OpenAI", "claude": "Claude", "local": "Local"}.__getitem__, key=f"{key}_provider")
    entries = {} if provider == "local" else {row["model_id"]: row for row in catalog(provider).get("models", [])}
    default = saved["model"] if provider == saved["provider"] else (
        "gpt-6-luna" if provider == "openai" else "claude-haiku-5-5")
    custom = "Custom model ID…"
    models = list(dict.fromkeys([default, *entries, *([custom] if provider != "local" else [])]))
    model = model_column.selectbox("Model", models, key=f"{key}_{provider}_model")
    if model == custom:
        model = model_column.text_input("Custom model ID", key=f"{key}_{provider}_custom").strip()
        if not model:
            model_column.warning("Enter the model ID to use it for this test.")
    allowed = ["none"] if provider == "local" else ["low", "medium", "high", "xhigh", "max"]
    if provider == "openai":
        allowed.insert(0, "none")
    advertised = entries.get(model, {}).get("reasoning_efforts")
    efforts = ["API default", *(effort for effort in (advertised or allowed) if effort in allowed)]
    current = saved.get("reasoning_effort") or "API default"
    effort = reasoning_column.selectbox("Reasoning", efforts,
        index=efforts.index(current) if current in efforts else 0, key=f"{key}_{provider}_{model}_effort")
    return {"provider": provider, "model": model, "reasoning_effort": None if effort == "API default" else effort}


def stage_range_controls(directory, run, active, keys=None):
    from policy_mapping_v2.workflow.stage_ranges import plan_range, prepare
    from copy import deepcopy
    stages = controller.STAGES
    ids = [s['id'] for s in stages]
    labels = {s['id']:s['label'] for s in stages}
    st.caption('Run the selected stages again with fresh model requests, once or several times. '
               'Earlier stages are reused from this workflow\'s saved checkpoints.')
    start = st.selectbox('Start at stage',ids,index=5,format_func=labels.__getitem__,
        key=f'range_start_{directory.name}',disabled=active)
    stop = st.selectbox('Stop after stage',ids[ids.index(start):],
        index=len(ids)-ids.index(start)-1,format_func=labels.__getitem__,
        key=f'range_stop_{directory.name}_{start}',disabled=active)
    try:
        plan = plan_range(run,start,stop)
        error = None
    except ValueError as exc:
        plan,error = None,str(exc)
    if error:
        st.info(error)
    else:
        if plan['reused_stages']:
            st.caption('Reuses stages ' + ', '.join(str(ids.index(s)+1) for s in plan['reused_stages']))
        if stop != 'export':
            st.caption('This test saves stage reports. Include Stage 8 to generate the final Excel workbook.')
    settings = deepcopy(run['settings'])
    stages_by_role = {}
    for stage in plan["selected_stages"] if plan else ():
        for role in model_roles(settings, stage):
            stages_by_role.setdefault(role, []).append(stage)
    change = st.checkbox("Select models and reasoning by agent",
        key=f"range_models_{directory.name}", disabled=active or not stages_by_role)
    if change and not active:
        st.caption("Each selection applies wherever that agent is used in the selected range. Defaults come from its first selected stage.")
        reader_stages = stages_by_role.get("table_reader", [])
        reader_label = "Table reader"
        if "pdf" in reader_stages:
            reader_label = "OCR repair" if len(reader_stages) == 1 else "Table reader and OCR repair"
        role_labels = {**AGENTS, "table_reader": reader_label}
        for role, label in role_labels.items():
            role_stages = stages_by_role.get(role)
            if not role_stages:
                continue
            saved = effective_settings(settings, role_stages[0])
            saved_model = saved["table_reader"] if role == "table_reader" else saved["agents"][role]
            with st.expander(label):
                selection = range_agent_controls(directory, role, saved_model)
            if not selection["model"]:
                error = "Enter a model ID for each custom model."
                continue
            defaults = settings["table_reader"] if role == "table_reader" else settings["agents"][role]
            baseline = {key: value for key, value in defaults.items() if key != "enabled"}
            for stage in role_stages:
                overrides = settings.setdefault("stage_models", {}).setdefault(stage, {})
                parameters = {**baseline, **overrides.get(role, {}), **selection}
                if selection["provider"] != "claude":
                    parameters.pop("claude_workspace_id", None)
                if parameters == baseline:
                    overrides.pop(role, None)
                else:
                    overrides[role] = parameters
    from policy_mapping_v2.workflow import repeated_tests
    count = int(st.number_input('Number of runs', min_value=1, max_value=100, value=1, step=1,
        key=f'range_count_{directory.name}', disabled=active,
        help='Several runs measure repeatability: each repeats the selected stages independently '
             'from the same saved checkpoints.'))
    parallel, request_limit = False, repeated_tests.SIMULTANEOUS_API_LIMIT
    if count > 1:
        parallel = st.checkbox('Run simultaneously', value=False, disabled=active or start == 'pdf',
            key=f'range_parallel_{directory.name}',
            help='Available when the runs reuse the saved PDF extraction. Each run keeps separate requests, '
                 'outputs and logs; API capacity is shared across all runs.')
        parallel = bool(parallel and start != 'pdf')
        if start == 'pdf':
            st.caption('Runs that repeat PDF extraction execute one after another.')
        if parallel:
            request_limit = int(st.number_input('Maximum API requests in flight across all runs', min_value=1,
                max_value=repeated_tests.SIMULTANEOUS_API_LIMIT, value=repeated_tests.SIMULTANEOUS_API_LIMIT,
                step=50, key=f'range_limit_{directory.name}', disabled=active))
        experiment = st.session_state.get('policy_repeat_experiment')
        series_active = bool(experiment and (Path(experiment)/'experiment.md').is_file()
            and read_json(Path(experiment)/'experiment.md')['status'] in {'starting','running'})
        credential_run = {**run, 'settings': settings,
                          **({'input_kind': 'uploaded_pdfs'} if start == 'pdf' else {})}
        required = set() if active or not plan else keys_needed(credential_run, plan['selected_stages'])
        missing = [provider for provider in required if not (keys or {}).get(provider, '').strip()]
        if missing:
            st.caption('Enter API credentials for ' + ', '.join(missing))
        if series_active:
            st.caption('Another test series is running. Wait for it to finish or stop it first.')
        if st.button(f'Run {count} stage-range tests', disabled=active or error is not None or series_active
                     or bool(missing), key=f'run_range_series_{directory.name}'):
            confirm_stage_tests(directory, dict(keys or {}), start, stop, settings, count, parallel, request_limit)
        return
    if st.button('Prepare stage-range test',disabled=active or error is not None,
                 key=f'prepare_range_{directory.name}'):
        try:
            with st.spinner('Verifying and freezing the selected upstream checkpoints locally'):
                child = prepare(directory,start,stop,settings=settings)
            st.session_state['policy_current_run'] = str(child)
            st.query_params['run'] = child.name
            st.rerun()
        except Exception as exc:
            st.error('Could not prepare stage test: '+str(exc))


def run_controls(directory, keys, run, *, active):
    if active:
        if st.button("Stop after current work", key=f"policy_stop_{directory.name}"):
            controller.request_stop(directory)
            st.info("Stop requested. Current requests may finish.")
        return

    stage_test = run.get('stage_test')
    stage_ids = [stage['id'] for stage in controller.STAGES]
    permitted = stage_test['selected_stages'] if stage_test else stage_ids
    pending = [stage for stage in permitted if stage_status(run, stage) not in SUCCESS]
    single = [stage['id'] for stage in controller.STAGES if stage['id'] in permitted and eligible(run, stage)
        and (stage['id'] != 'pdf' or run.get('input_kind') == 'uploaded_pdfs')
        and (stage['id'] != 'import' or stage_status(run, 'import') not in SUCCESS)]
    if not pending and not single:
        return

    labels = {stage['id']: stage['label'] for stage in controller.STAGES}
    all_label = 'Run selected stage range' if stage_test else 'Run all remaining stages'
    mode_options = (["Continue workflow"] if pending else []) + (["Single stage"] if single else [])
    mode = st.radio("Run mode", mode_options, horizontal=True, key=f"policy_run_mode_{directory.name}") if len(mode_options) > 1 else mode_options[0]
    if mode == "Single stage":
        selected_stage = st.selectbox("Stage to run", single, format_func=labels.__getitem__,
                                      key=f"policy_single_stage_{directory.name}")
        selected = explicit = [selected_stage]
        stop_after = None
        run_label = ("Rerun" if stage_status(run, selected_stage) in SUCCESS else "Run") + " selected stage"
    else:
        choice = st.selectbox("Pause after stage", [None, *pending],
            format_func=lambda value: labels[value] if value else 'No pause', key=f"policy_pause_{directory.name}")
        stop_after = choice
        explicit = pending if stage_test else None
        selected = pending[:pending.index(choice) + 1] if choice else pending
        run_label = "Run to selected stage" if choice else all_label
    required = keys_needed(run, selected)
    missing = sorted(provider for provider in required if not keys.get(provider, "").strip())
    if missing:
        st.caption("Enter API credentials for " + ", ".join(missing))
    needs_consent = not LOCAL_ONLY and bool(required) and not pdf_cost_confirmation_needed(run, selected, required, keys)
    acknowledged = not needs_consent or st.checkbox("I authorize API calls for the selected work",
        key=f"policy_authorize_{directory.name}")
    if st.button(run_label, type="primary", disabled=bool(missing) or not acknowledged, key=f"policy_run_{directory.name}"):
        if explicit is None:
            start_from_console(directory, keys, run, stop_after=stop_after)
        else:
            start_from_console(directory, keys, run, stages=explicit, stop_after=stop_after)


def recovery_controls(directory, run):
    stopped = run.get('status') in {'stopped', 'failed', 'interrupted', 'partial'}
    policy_recovery = ((stopped or run.get('status') == 'paused')
                       and stage_status(run, 'import') in CONTINUABLE)
    if policy_recovery:
        st.caption('Prepare a continuation with completed checks and source-bound responses.' if LOCAL_ONLY else
            'Prepare a continuation locally. Completed policy checks and source-bound responses are retained; API processing still requires the cost confirmation.')
        keep = st.checkbox('Keep completed analytical checkpoints when available', value=True,
            key=f'keep_analysis_{directory.name}')
        if not keep:
            st.caption('Completed Action and Target screening is reused. Evidence, matching and export use the current workflow.')
        requests = st.number_input('Maximum new inference requests for this continuation' if LOCAL_ONLY else
            'Maximum new API requests for this continuation', min_value=1, max_value=100000,
            value=int(run.get('settings', {}).get('max_api_calls', 5000)), key=f'recovery_requests_{directory.name}')
        if st.button('Prepare policy continuation', key=f'continue_policy_{directory.name}'):
            try:
                with st.spinner('Verifying saved policy checkpoints and freezing the continuation locally'):
                    recovered = controller.create_policy_recovery_run(directory,
                        reuse_completed_analysis=None if keep else False,
                        max_api_calls=int(requests))
                st.session_state['policy_current_run'] = str(recovered)
                st.query_params['run'] = Path(recovered).name
                st.rerun()
            except Exception as exc:
                st.error(f'Policy continuation preparation failed: {exc}')
    else:
        st.info("Continue a paused or interrupted workflow from its saved checkpoints.")


def _usage_metrics(cost, recorded_calls=0):
    metrics = st.columns(2)
    total_cost = cost.get("total_estimated_cost")
    known = cost.get("known_estimated_cost")
    in_flight = cost.get("in_flight", 0)
    if LOCAL_ONLY:
        metrics[0].metric("Inference provider", "Local llama.cpp")
        metrics[1].metric("Local inference attempts", cost.get("api_calls", recorded_calls))
    else:
        value = total_cost if isinstance(total_cost, (int, float)) else known if isinstance(known, (int, float)) and known else None
        label = "Estimated API cost" if total_cost is not None else "Known API cost so far"
        metrics[0].metric(label, f"${value:.4f}" if value is not None else "Unavailable")
        metrics[1].metric("API attempts", cost.get("api_calls", recorded_calls))
    if in_flight:
        st.caption(f"{in_flight} request(s) in flight are counted as attempts and priced when their responses arrive.")
    if cost and total_cost is None:
        st.caption(f"Cost status: {cost.get('status', 'Unverified')}. A finished request reported no usage, so the total "
                   "cannot be verified. Known charges are shown; missing usage is not counted as zero.")


def _live_usage(directory):
    """Cost and attempts for a running workflow; refreshed by the live progress block."""
    try:
        cost = (controller.usage_summary(directory) if hasattr(controller, 'usage_summary')
                else _usage_with_loaded_controller(directory))
    except Exception as exc:
        st.caption(f"Usage totals unavailable: {exc}")
        return
    _usage_metrics(cost)


def _usage_with_loaded_controller(directory):
    """Same totals when the console reloaded but a running workflow keeps the older controller."""
    from policy_mapping_v2.workflow.catalog import cost_summary
    key = f"policy_pricing_{Path(directory).name}"
    if key not in st.session_state:
        st.session_state[key] = read_json(saved_path(Path(directory) / 'configuration.json'))['pricing']
    calls = controller._calls(directory)
    waiting = [call for call in calls if call.get('status') == 'running' and call.get('usage') is None]
    cost = cost_summary([call for call in calls if call not in waiting], st.session_state[key])
    return {**cost, 'api_calls': len(calls), 'in_flight': len(waiting)}


def workflow_console(directory, keys):
    try:
        run = controller.load_run(directory)
        job = controller.job_status(directory, run=run, include_calls=False)
    except Exception as exc:
        st.error(f"Workflow unavailable: {exc}")
        return
    state = job.get("status", "idle")
    active = bool(job.get("running", state in ACTIVE))
    st.subheader("Current workflow")
    st.caption(f"{run.get('run_id', directory.name)} · {run.get('country', '')} · {run.get('status', 'created')}")
    recovery_path = saved_path(directory / 'inputs/pdf-recovery.json')
    if recovery_path.is_file():
        recovery = read_json(recovery_path)
        reused = sum(len(d.get("reused_page_numbers", [])) for d in recovery.get("documents", {}).values())
        missing_pages = sum(len(d.get("missing_page_numbers", [])) for d in recovery.get("documents", {}).values())
        st.info(f"Recovery: {reused} saved pages reused; {missing_pages} pages need new extraction requests. PDF preparation is reused.")
        st.caption("The cost below covers this workflow's new requests. Earlier call receipts and charges remain in the preserved parent workflow.")
    if not active:
        _stage_progress_bar(run)
    if not active:  # While running, the live progress block shows refreshed totals.
        _usage_metrics(run.get("cost") or {}, run.get("api_calls", 0))
    if job.get("error"):
        st.error(str(job["error"]))
    if run.get("status") in {"failed", "partial"}:
        problem = next((stage for stage in controller.STAGES
            if stage_status(run, stage["id"]) in {"failed", "interrupted", "blocked"}
            or (stage["id"] != "pdf" and stage_status(run, stage["id"]) == "partial")), None)
        problem = problem or next((stage for stage in controller.STAGES
            if stage_status(run, stage["id"]) in {"failed", "partial", "interrupted", "blocked"}), None)
        if problem:
            stage_record = stage_states(run)[problem["id"]]
            reason = stage_record.get("last_error") if isinstance(stage_record, dict) else None
            st.warning(f"{problem['label']} · {reason or stage_status(run, problem['id']).capitalize()}")
        else:
            st.warning("Partial workflow. Available results and diagnostics are saved.")
    mapping_state = stage_states(run).get("mapping", {})
    if mapping_state.get("status") == "partial" and (pending_reviews := mapping_state.get("pending_reviews")):
        with st.expander(f"Pending Roadmap reviews ({len(pending_reviews)})", expanded=True):
            st.dataframe(pd.DataFrame(pending_reviews), hide_index=True, width="stretch")
    if not active and run.get('status') in {'stopped', 'interrupted'}:
        reason = run.get('last_error') or next((run['stages'][stage['id']].get('last_error')
            for stage in reversed(controller.STAGES) if run['stages'][stage['id']].get('last_error')), '')
        st.warning(f"Stopped: {reason}" if reason else 'Processing stopped. Saved checkpoints and responses are preserved.')
    stage_test = run.get('stage_test')
    if stage_test:
        labels = {stage['id']: stage['label'] for stage in controller.STAGES}
        st.caption(f"Stage-range test · {labels[stage_test['start']]} → {labels[stage_test['stop']]}")
    view = st.radio("Workflow view", ["Progress", "Files", "Sources", "Logbook", "Tests and recovery", "Settings"],
                    horizontal=True, key=f"policy_view_{directory.name}")
    if view == "Progress" or active:
        run_controls(directory, keys, run, active=active)
    if view in {"Progress", "Files"}:
        current_export_downloads(directory, run, include_audit=view == "Files")
    experiment = st.session_state.get('policy_repeat_experiment')
    if experiment and (Path(experiment) / 'experiment.md').is_file():
        repeated_test_status(experiment)
    filters = None
    if view == "Progress":
        from policy_mapping_v2.app.progress_ui import progress_filters
        filters = progress_filters(directory, run, controller.STAGES)
    if active:
        _live_progress(directory, filters)
    elif view == "Progress":
        _page_progress(directory, run, filters)
    if view == "Sources":
        documents = run.get("documents", run.get("sources", []))
        if isinstance(documents, dict):
            documents = list(documents.values())
        if documents:
            st.dataframe(pd.DataFrame([{key: document.get(key) for key in
                ("source_id", "filename", "status", "total_pdf_pages", "provider", "model", "pdf_sha256")} for document in documents]), hide_index=True, width="stretch")
            index = st.selectbox("Frozen document to inspect", list(range(len(documents))),
                format_func=lambda value: f"{documents[value].get('source_id', value + 1)} · {documents[value].get('filename', 'Document')}",
                key=f"policy_frozen_document_{directory.name}")
            document = documents[index]
            st.json({key: value for key, value in document.items() if key != "units"}, expanded=False)
            units = document.get("units", [])
            if units:
                page_index = st.selectbox("Frozen actual PDF page", list(range(len(units))),
                    format_func=lambda value: units[value].get("locator", f"PDF page {units[value].get('page_number', value + 1)}"),
                    key=f"policy_frozen_page_{directory.name}_{index}")
                unit = units[page_index]
                st.caption(unit.get("locator", ""))
                st.code(unit.get("text", ""), wrap_lines=True)
                st.json(unit.get("metadata", {}), expanded=False)
        else:
            st.json({key: value for key, value in run.items() if key not in {"stages", "settings"}}, expanded=False)
        source_images = sorted((directory / "prepared_images").glob("*/page-*.png"))
        if source_images:
            selected_image = st.selectbox("Original source page image", source_images,
                format_func=lambda path: str(path.relative_to(directory)), key=f"policy_table_image_{directory.name}")
            st.image(str(selected_image), caption="Original source page; table relationships are read visually.")
        st.markdown(f"[Open workflow folder](<{directory}>)")
    elif view == "Settings":
        st.json(run.get("settings", {}), expanded=False)
    elif view == "Logbook":
        render_logbook(directory)
    elif view == "Tests and recovery":
        if active:
            st.info("Wait for this run to finish or stop it to prepare a separate test or continuation.")
        else:
            task = st.radio("Task", ["Stage-range test", "Resume from saved checkpoints"],
                            horizontal=True, key=f"policy_test_task_{directory.name}")
            if task == "Stage-range test":
                stage_range_controls(directory, run, active, keys)
            else:
                recovery_controls(directory, run)
    elif view == "Files":
        files_view = st.radio('Files view', ['Stage reports', 'Raw artifacts'], horizontal=True,
                              key=f'policy_files_view_{directory.name}')
        if files_view == 'Stage reports':
            render_stage_reports(directory, run)
        else:
            render_artifacts(directory)
    pending_start = st.session_state.get("policy_pending_pdf_start")
    if pending_start and pending_start["directory"] == str(directory) and not active:
        confirm_pdf_run(directory, keys, stages=pending_start["stages"], stop_after=pending_start["stop_after"])


def main():
    edition = "Local LLM" if LOCAL_ONLY else "v2.0 · Docling"
    st.set_page_config(page_title=f"Policy workflow · {edition}", page_icon="🌍", layout="wide")
    st.title(f"FAO Global Roadmap policy workflow · {edition}")
    if st.query_params.get("new"):
        st.session_state.pop("policy_current_run", None)
        st.session_state["policy_workspace"] = "Workflow"
        st.query_params.pop("run", None)
        st.query_params.pop("new", None)
    requested_run = st.query_params.get("run")
    if requested_run and " " in requested_run:
        requested_run = requested_run.replace(" ", "+")  # A typed "+" arrives as a space.
    current = st.session_state.get("policy_current_run")
    if requested_run and (not current or Path(current).name != requested_run):
        selected = next((run for run in controller.list_runs() if run.get("run_id") == requested_run), None)
        if selected:
            open_saved_workflow(str(run_directory(selected)))
    current = st.session_state.get("policy_current_run")
    if current and not saved_path(Path(current) / 'manifest.json').is_file():
        st.session_state.pop("policy_current_run", None)
        st.query_params.pop("run", None)
        current = None
    with st.sidebar:
        page = st.radio("Workspace", ["Workflow", "Saved workflows"], key="policy_workspace")
    keys, provider, workspace = sidebar()
    if page == "Saved workflows":
        saved_workflows()
    elif current:
        if st.button("New workflow", key="policy_new_workflow"):
            st.session_state.pop("policy_current_run", None)
            st.query_params.pop("run", None)
            st.rerun()
        workflow_console(Path(current), keys)
    else:
        create_workflow(provider, workspace)


if __name__ == "__main__":
    main()
