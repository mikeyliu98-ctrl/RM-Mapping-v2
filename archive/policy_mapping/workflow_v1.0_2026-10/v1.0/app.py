"""Independent control console from PDF upload to FAO policy mapping."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path[:] = [str(PROJECT_ROOT)] + [p for p in sys.path if p != str(PROJECT_ROOT)]
cached = getattr(sys.modules.get("config"), "__file__", None)
if cached and Path(cached).resolve() in {
    (PROJECT_ROOT / "model_extraction_benchmark/config.py").resolve(),
    (PROJECT_ROOT / "pdf_content_benchmark/config.py").resolve(),
}:
    sys.modules.pop("config", None)

import pandas as pd
import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

from policy_mapping_workflow import controller, importer

WORKFLOW_ROOT = Path(__file__).resolve().parent
OUTPUTS = WORKFLOW_ROOT / "outputs"
CACHE = WORKFLOW_ROOT / "cache"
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
    identities = set()
    if "actions" in selected:
        identities.add("agent1")
    if "targets" in selected:
        identities.add("agent2")
    if "mapping" in selected:
        identities.update(("agent3", "agent4", "agent5"))
    if "closure" in selected:
        identities.add("agent5")
    if "closure" in selected:
        identities.update(AGENTS)
    agents = run.get("settings", {}).get("agents", {})
    providers = {agents.get(identity, {}).get("provider", "openai") for identity in identities}
    if ("pdf" in selected and run.get("input_kind") == "uploaded_pdfs"
            and run['settings']['pdf_extraction'].get('backend') != 'local'):
        extraction = run["settings"]["pdf_extraction"]
        providers.update(extraction[role]["provider"] for role in ("extractor", "auditor"))
    reader = run.get("settings", {}).get("table_reader", {})
    if reader.get("enabled"):
        if selected & {"actions", "targets", "closure"}:
            providers.add(reader["provider"])
        if "evidence" in selected:
            providers.add(agents.get("agent5", {}).get("provider", "openai"))
    return providers


def catalog(provider):
    from policy_mapping_workflow.catalog import load_catalog
    key = f"policy_catalog_{provider}"
    if key not in st.session_state:
        st.session_state[key] = load_catalog(provider)
    return st.session_state[key]


def sidebar():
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
        with st.expander("Model availability and prices"):
            refresh = st.button("Refresh available models", disabled=not keys[provider].strip())
            prices = st.button("Refresh verified pricing", disabled=not keys[provider].strip(),
                               help="Update official prices used for cost estimates. Each workflow saves its pricing snapshot.")
            if refresh or prices:
                try:
                    from policy_mapping_workflow.catalog import refresh_catalog
                    with st.spinner("Refreshing model access and official pricing" if prices else "Discovering available models"):
                        result = refresh_catalog(provider, keys[provider], verify_pricing=prices)
                    st.session_state[f"policy_catalog_{provider}"] = result
                    for error in result.get("errors", []):
                        st.warning(error.get("error", str(error)))
                except Exception as exc:
                    st.error(str(exc))
            st.link_button("Open PDF content extraction", "http://localhost:8503/")
    return keys, provider, workspace


def model_configuration(provider, workspace, *, local_pdf=False):
    values = {}
    for identity, label in {"pdf_extractor": "PDF extractor · Content only", "pdf_auditor": "PDF auditor · Content only",
                            **AGENTS, "table_reader": "Table reader · Original source images"}.items():
        if local_pdf and identity in {'pdf_extractor', 'pdf_auditor'}:
            continue
        with st.expander(label):
            chosen = st.selectbox(f"Provider · {label}", ["openai", "claude"], index=int(provider == "claude"),
                format_func=lambda value: "OpenAI" if value == "openai" else "Claude", key=f"policy_{provider}_{identity}_provider")
            known = catalog(chosen)
            default = "claude-haiku-5-5" if chosen == "claude" else "gpt-6-luna"
            entries = {row["model_id"]: row for row in known.get("models", [])}
            options = list(dict.fromkeys([default, *entries, "Custom model ID…"]))
            selected = st.selectbox(f"Model · {label}", options, key=f"policy_{chosen}_{identity}_model")
            model = st.text_input(f"Custom model · {label}", key=f"policy_{chosen}_{identity}_custom").strip() if selected == "Custom model ID…" else selected
            effort_options = entries.get(model, {}).get("reasoning_efforts") or (
                ["low", "medium", "high", "xhigh", "max"] if chosen == "claude" else ["none", "low", "medium", "high", "xhigh", "max"])
            effort_options = [value for value in effort_options if value in {"none", "low", "medium", "high", "xhigh", "max"}]
            desired = "high" if identity in {"agent5", "table_reader", "pdf_auditor"} else "low"
            options_effort = ["API default", *effort_options]
            effort = st.selectbox(f"Reasoning · {label}", options_effort,
                index=options_effort.index(desired) if desired in options_effort else 0, key=f"policy_{chosen}_{identity}_effort")
            pricing = entries.get(model, {}).get("pricing", {})
            st.caption(f"Pricing: {pricing.get('status', 'unverified')} · Model support is checked by the provider.")
            columns = st.columns(3)
            with columns[0]:
                tokens = st.number_input(f"Maximum output tokens · {label}", min_value=256, max_value=128000,
                    value=min(16000 if identity == "pdf_auditor" else 32000, int(entries.get(model, {}).get("max_output_tokens") or 128000)), step=256,
                    key=f"policy_{chosen}_{identity}_tokens")
            with columns[1]:
                timeout = st.number_input(f"API timeout (seconds) · {label}", min_value=1, max_value=1800, value=180 if identity == "pdf_auditor" else 600,
                    key=f"policy_{chosen}_{identity}_timeout")
            with columns[2]:
                attempts = st.number_input(f"Maximum API attempts · {label}", min_value=1, max_value=5, value=1 if identity == "pdf_auditor" else 2,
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
            document = json.loads(Path(source["path"]).read_text(encoding="utf-8"))
            numbers = [page["pdf_page_number"] for page in document.get("pages", [])]
            if numbers:
                number = st.selectbox("Actual PDF page to inspect", numbers, key=f"policy_source_page_{source.get('content_sha256', selected)}")
                page = next(page for page in document["pages"] if page["pdf_page_number"] == number)
                st.caption(f"Actual PDF page {number} · Printed label: {page.get('printed_page_label') or 'unavailable'} · {page.get('status', 'unknown')}")
                st.json(page, expanded=False)
        except (OSError, ValueError) as exc:
            st.warning(f"Source preview unavailable: {exc}")


def create_workflow(keys, provider, workspace):
    local_pdf = True
    local_options = {}
    st.subheader("New workflow")
    mode = st.radio("Document input", ["Upload PDFs", "Use saved extraction"], horizontal=True, key="policy_input_mode")
    uploaded = st.file_uploader("Upload PDFs (up to 200 documents)", type=["pdf"], accept_multiple_files=True,
                               key="policy_pdf_uploads") if mode == "Upload PDFs" else []
    uploaded = uploaded or []
    if uploaded:
        st.caption(f"{len(uploaded)} PDF document(s) uploaded: " + ", ".join(item.name for item in uploaded))
    country = st.text_input("Country for this workflow", placeholder="For example: Ethiopia", key="policy_country",
                           help="Required for policy analysis. Enter the country, then press Enter or click Create controlled workflow.")
    sources, selected = [], []
    if mode == "Use saved extraction":
        try:
            sources = importer.discover_sources(PROJECT_ROOT / "pdf_content_benchmark/outputs")
        except Exception as exc:
            st.error(f"Could not discover extracted documents: {exc}")
    by_path = {str(row["path"]): row for row in sources}
    if mode == "Use saved extraction":
        selected = st.multiselect("Extracted documents", list(by_path), default=[],
            format_func=lambda path: source_label(by_path[path]), key="policy_selected_sources")
    chosen = [by_path[path] for path in selected]
    hashes = [row.get("pdf_sha256") for row in chosen if row.get("pdf_sha256")]
    duplicate_variants = mode == "Use saved extraction" and len(hashes) != len(set(hashes))
    if duplicate_variants:
        st.warning("Two extraction versions of the same PDF are selected. Choose one version for each original PDF.")
    if not sources and mode == "Use saved extraction":
        st.info("No saved extractions found. Choose Upload PDFs to extract content here.")
    if chosen:
        st.dataframe(pd.DataFrame([{key: row.get(key) for key in ("filename", "provider", "model", "pages", "warning_pages", "pdf_sha256")} for row in chosen]), hide_index=True, width="stretch")
        warnings = [f"{row['filename']}: {warning}" for row in chosen for warning in row.get("warnings", [])]
        if warnings:
            with st.expander(f"Inherited extraction warnings ({len(warnings)})"):
                for warning in warnings:
                    st.write(warning)
    source_inspector(chosen)
    with st.expander("Rules and execution controls"):
        from policy_mapping_workflow.profiles import available_profiles, LATEST_PROFILE
        profiles = available_profiles()
        labels = {profile["profile_id"]: profile["label"] for profile in profiles}
        profile = LATEST_PROFILE
        st.caption(f"Automatic rules: {labels[profile]}. The latest bundled rules are used for every new workflow.")
        st.caption("Rule files, methodology, Roadmap catalogue and source content are frozen with each workflow. Saved runs retain their original rules.")
        table_images = st.checkbox("Read tables directly from original PDF images", value=True, key="policy_table_images")
        st.caption("Table pages use the separate reader below. Flattened rows stay in saved provenance and are omitted from model inputs. Agent 5 independently verifies visual table evidence.")
        images = st.checkbox("Include available source page images", value=False, key="policy_include_images")
        st.caption("This additional image option affects other layout-sensitive pages; table images are controlled separately.")
        use_budget = st.checkbox("Set an estimated API cost budget", value=False, key="policy_use_budget")
        budget = st.number_input("Estimated API budget (USD)", min_value=0.01, value=10.0, step=1.0,
            disabled=not use_budget, key="policy_budget")
        max_calls = st.number_input("Maximum API request attempts for the workflow", min_value=1,
            max_value=100000, value=5000, step=100, key="policy_max_calls")
        policy_workers = st.number_input("Concurrent policy page batches", min_value=1,
            max_value=100, value=100, key="policy_page_workers")
        targeted_follow_up = st.checkbox("Faster omission follow-up on changed pages", value=False,
            help="Always audit every page first. Focused follow-up can produce a partial Excel with validated rows when full-document closure is unproven.")
        st.caption("Actions and Targets run together. Their page batches and later omission checks share a 100-page capacity, including context pages. Evidence checking waits for both branches. Provider rate limits may reduce speed.")
        st.caption("Budget checks depend on reported usage and verified pricing; unavailable pricing cannot be treated as zero cost.")
    if mode == "Upload PDFs":
        with st.expander("PDF extraction settings"):
            local_pdf = st.radio('PDF extraction engine', ['Local Qwen + RapidOCR', 'Cloud models'],
                horizontal=True, key='policy_pdf_backend') == 'Local Qwen + RapidOCR'
            st.caption("Native text first, selective OCR and Python assembly. Original tables remain available to later policy image readers. No human review queue.")
            if local_pdf:
                st.info('PDF extraction stays on this computer. RapidOCR runs on CPU; Qwen has one inference slot. Documents are queued. Later policy stages use their separately selected providers.')
                server = st.text_input('Local llama.cpp server', value='http://127.0.0.1:8080')
                model = st.text_input('Local model ID', value='auto', help='auto selects the only model reported by /v1/models.')
                context_tokens = st.number_input('Local context tokens', min_value=1024, max_value=262144, value=2048, step=1024)
                output_tokens = st.number_input('Local maximum output tokens', min_value=64, max_value=8192, value=512, step=64)
                local_options = {'server': server, 'model': model, 'context_tokens': int(context_tokens),
                    'max_output_tokens': int(output_tokens),
                    'enable_thinking': st.checkbox('Enable local model thinking', value=False),
                    'structure_all': st.checkbox('Also structure reliable native pages with Qwen', value=False)}
                with st.expander('Optional installed OCR model paths'):
                    paths = {}
                    for kind in ('Det', 'Cls', 'Rec'):
                        path = st.text_input(f'RapidOCR {kind} ONNX path', value='')
                        if path.strip():
                            paths[kind] = path.strip()
                    local_options['ocr_model_paths'] = paths
                st.caption('No OCR/model downloads occur during extraction. Existing RapidOCR ONNX models must be installed. No cloud fallback is used.')
            columns = st.columns(3)
            document_workers = columns[0].number_input("Concurrent PDF documents", min_value=1, max_value=1 if local_pdf else 200,
                value=1 if local_pdf else 200, disabled=local_pdf, key='policy_pdf_documents_local' if local_pdf else 'policy_pdf_documents_cloud')
            page_workers = columns[1].number_input("Concurrent PDF extraction pages", min_value=1, max_value=1 if local_pdf else 100,
                value=1 if local_pdf else 100, disabled=local_pdf, key='policy_pdf_pages_local' if local_pdf else 'policy_pdf_pages_cloud')
            audit_workers = columns[2].number_input("Concurrent PDF audit pages", min_value=1, max_value=1 if local_pdf else 100,
                value=1 if local_pdf else 100, disabled=local_pdf, key='policy_pdf_audits_local' if local_pdf else 'policy_pdf_audits_cloud')
            preparation_workers = st.number_input("Local PDF preparation pages at a time", min_value=1,
                max_value=2 if local_pdf else 10, value=2 if local_pdf else 10,
                key='policy_pdf_preparation_local' if local_pdf else 'policy_pdf_preparation_cloud')
            ocr = st.checkbox("Selective PDF OCR", value=True)
            language = st.text_input("PDF OCR languages", value="eng")
    with st.expander("Advanced model settings"):
        agents = model_configuration(provider, workspace, local_pdf=local_pdf)
    reader = agents.pop("table_reader")
    extractor, auditor = agents.pop("pdf_extractor", {}), agents.pop("pdf_auditor", {})
    settings = {"agents": agents, "profile": profile, "include_images": images,
        "table_reader": {"enabled": table_images, **reader},
        "budget_usd": float(budget) if use_budget else None, "max_api_calls": int(max_calls),
        "policy_page_workers": int(policy_workers),
        "targeted_omission_follow_up": targeted_follow_up}
    settings["pdf_extraction"] = {"backend": "local" if local_pdf else "cloud",
                                  "extractor": extractor, "auditor": auditor}
    if local_pdf:
        settings["pdf_extraction"]["local"] = local_options
    if mode == "Upload PDFs":
        settings["pdf_extraction"].update(document_workers=int(document_workers), page_workers=int(page_workers),
            audit_workers=int(audit_workers), preparation={"preparation_workers": int(preparation_workers),
                "ocr": ocr, "visual_ocr": ocr, "ocr_language": language})
    valid_input = 1 <= len(uploaded) <= 200 if mode == "Upload PDFs" else bool(selected)
    missing = []
    if not country.strip():
        missing.append("Enter the country for this workflow.")
    model_labels = {**AGENTS, "PDF extractor": "PDF extractor", "PDF auditor": "PDF auditor"}
    validation_models = agents if local_pdf else {**agents, "PDF extractor": extractor, "PDF auditor": auditor}
    for identity, values in validation_models.items():
        if not values["model"].strip():
            missing.append(f"Choose or enter a model for {model_labels[identity]}.")
    if table_images and not reader["model"].strip():
        missing.append("Choose or enter a model for the Table reader.")
    if len(uploaded) > 200:
        st.error("Upload at most 200 PDF documents.")
    elif not valid_input:
        st.info("Upload at least one PDF to enable workflow creation." if mode == "Upload PDFs" else
                "Select at least one saved extraction to enable workflow creation.")
    if valid_input and missing:
        st.info("Before creating the workflow:\n\n" + "\n".join(f"- {message}" for message in missing))
    st.caption("Create the workflow to review its settings before running.")
    if st.button("Create controlled workflow", type="primary", disabled=not valid_input or duplicate_variants):
        if missing:
            st.error("Please complete the required settings:\n\n" + "\n".join(f"- {message}" for message in missing))
            return
        try:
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


def saved_workflows():
    runs = controller.list_runs()
    if not runs:
        return
    with st.expander("Saved workflows", expanded=not st.session_state.get("policy_current_run")):
        st.caption("Saved status only. Detailed results and costs load when you open a workflow.")
        by_path = {str(run_directory(run)): run for run in runs}
        selected = st.selectbox("Workflow to open", list(by_path), format_func=lambda path: f"{by_path[path].get('run_id', Path(path).name)} · {by_path[path].get('country', '')} · {by_path[path].get('status', 'saved')}", key="policy_saved_run")
        if st.button("Open saved workflow"):
            st.session_state["policy_current_run"] = selected
            st.rerun()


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
    st.warning(f"This will process {len(documents)} PDFs ({sum(d.get('total_pdf_pages', 0) for d in documents)} pages). Concurrent extraction and audit requests can incur substantial API charges.")
    extraction = run["settings"]["pdf_extraction"]
    if extraction.get('backend') == 'local':
        st.info(f"PDF extraction uses local RapidOCR and {extraction['local']['model']}. PDF inference has no provider API fee. Later policy stages can incur API charges.")
    else:
        st.write(f"Content extractor: {extraction['extractor']['model']} · {extraction['extractor']['reasoning_effort']}. Content auditor: {extraction['auditor']['model']} · {extraction['auditor']['reasoning_effort']}.")
    st.caption("PDF text and page images may be sent to the selected providers. Later policy stages add charges. The request limit and optional spending threshold apply across all stages; in-flight requests may finish after a threshold is reached.")
    accepted = st.checkbox("I understand and approve the potential API costs", key=f"policy_pdf_costs_{directory.name}")
    if st.button("Confirm and run", type="primary", disabled=not accepted):
        controller.record_cost_confirmation(directory, stages=stages, stop_after=stop_after)
        st.session_state.pop("policy_pending_pdf_start", None)
        launch_stages(directory, keys, stages=stages, stop_after=stop_after)
    if st.button("Cancel PDF processing"):
        st.session_state.pop("policy_pending_pdf_start", None)
        st.rerun()


def start_from_console(directory, keys, run, *, stages=None, stop_after=None):
    selected = list(stages) if stages is not None else [stage['id'] for stage in controller.STAGES
        if stage_status(run, stage['id']) not in SUCCESS]
    if stop_after in selected:
        selected = selected[:selected.index(stop_after)+1]
    if not keys_needed(run, selected):
        launch_stages(directory, keys, stages=stages, stop_after=stop_after)
        return
    if run.get("input_kind") == "uploaded_pdfs" and (stages is not None and "pdf" in stages or
            stages is None and stage_status(run, "pdf") not in SUCCESS):
        st.session_state["policy_pending_pdf_start"] = {"directory": str(directory), "stages": stages, "stop_after": stop_after}
    else:
        launch_stages(directory, keys, stages=stages, stop_after=stop_after)


def pdf_progress(directory, run):
    stage = stage_states(run).get("pdf", {})
    if stage.get("reused_saved_extraction"):
        return
    attempts = stage.get("attempts", [])
    if not attempts:
        return
    progress_path = Path(attempts[-1]["directory"]) / "artifacts/progress.json"
    if not progress_path.is_file():
        return
    from html import escape
    progress = json.loads(progress_path.read_text(encoding="utf-8"))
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
                    left, right = st.columns(2)
                    left.download_button("Download extracted PDF JSON", path.read_bytes(), file_name=f"{document['source_id']}-content.json", mime="application/json", key=f"pdf_json_{directory.name}_{document['source_id']}")
                    markdown = path.with_suffix(".md")
                    if markdown.is_file():
                        right.download_button("Download extracted PDF Markdown", markdown.read_bytes(), file_name=f"{document['source_id']}-content.md", mime="text/markdown", key=f"pdf_md_{directory.name}_{document['source_id']}")


def evidence_progress(directory, run):
    from html import escape
    stage = stage_states(run).get('evidence', {})
    attempts = stage.get('attempts', [])
    if not attempts:
        return
    path = Path(attempts[-1]['directory']) / 'artifacts/visual-progress.json'
    if not path.is_file():
        return
    progress = json.loads(path.read_text())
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
    journal = directory / "logbook.jsonl"
    payload = journal.read_bytes() if journal.is_file() else "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events)
    st.download_button("Download full logbook JSONL", payload, "logbook.jsonl", "application/x-ndjson", key=f"policy_log_download_{directory.name}")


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
    downloads = [
        ("Download current analytical workbook", workbooks[0] if workbooks else None,
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        ("Download current workflow delivery ZIP", artifacts / "workflow-delivery.zip", "application/zip"),
        ("Download full Excel logbook", root / "logbook.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    ]
    if not include_audit:
        downloads = downloads[:1]
    available = [(label, path, mime) for label, path, mime in downloads
        if path and path.is_file() and root in path.resolve().parents]
    if available:
        st.markdown("**Results**")
        for column, (label, path, mime) in zip(st.columns(len(available)), available):
            with column, path.open("rb") as stream:
                st.download_button(label, stream, path.name, mime,
                    key=f"policy_current_export_{directory.name}_{path.name}")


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


@st.fragment(run_every=3)
def workflow_console(directory, keys):
    try:
        run = controller.load_run(directory)
        job = controller.job_status(directory)
    except Exception as exc:
        st.error(f"Workflow unavailable: {exc}")
        return
    state = job.get("status", "idle")
    active = bool(job.get("running", state in ACTIVE))
    st.subheader("Current workflow")
    st.caption(f"{run.get('run_id', directory.name)} · {run.get('country', '')} · {run.get('status', 'created')}")
    recovery_path = directory / "inputs/pdf-recovery.json"
    if recovery_path.is_file():
        recovery = json.loads(recovery_path.read_text(encoding="utf-8"))
        reused = sum(len(d.get("reused_page_numbers", [])) for d in recovery.get("documents", {}).values())
        missing_pages = sum(len(d.get("missing_page_numbers", [])) for d in recovery.get("documents", {}).values())
        st.info(f"Recovery: {reused} saved pages reused; {missing_pages} pages need new extraction requests. PDF preparation is reused.")
        st.caption("The cost below covers this workflow's new requests. Earlier call receipts and charges remain in the preserved parent workflow.")
    completed = sum(stage_status(run, stage["id"]) in SUCCESS for stage in controller.STAGES)
    st.progress(completed / max(1, len(controller.STAGES)), text=f"{completed}/{len(controller.STAGES)} stages completed")
    cost = run.get("cost") or {}
    metrics = st.columns(2)
    total_cost = cost.get("total_estimated_cost")
    metrics[0].metric("Estimated API cost", f"${total_cost:.4f}" if isinstance(total_cost, (int, float)) else "Unavailable")
    metrics[1].metric("API attempts", cost.get("api_calls", run.get("api_calls", 0)))
    if cost and total_cost is None:
        st.caption(f"Cost status: {cost.get('status', 'Unverified')}. Known charges are preserved separately; missing usage is not counted as zero.")
    if job.get("error"):
        st.error(str(job["error"]))
    if run.get("status") in {"failed", "partial"}:
        problem = next((stage for stage in controller.STAGES
            if stage_status(run, stage["id"]) in {"failed", "partial", "interrupted", "blocked"}), None)
        if problem:
            stage_record = stage_states(run)[problem["id"]]
            reason = stage_record.get("last_error") if isinstance(stage_record, dict) else None
            st.warning(f"{problem['label']} · {reason or stage_status(run, problem['id']).capitalize()}")
        else:
            st.warning("Partial workflow. Available results and diagnostics are saved.")
    stopped = run.get('status') in {'stopped', 'failed', 'interrupted', 'partial'}
    if not active and run.get('status') in {'stopped', 'interrupted'}:
        reason = run.get('last_error') or next((run['stages'][stage['id']].get('last_error')
            for stage in reversed(controller.STAGES) if run['stages'][stage['id']].get('last_error')), '')
        st.warning(f"Stopped: {reason}" if reason else 'Processing stopped. Saved checkpoints and responses are preserved.')
    policy_recovery = not active and stopped and stage_status(run, 'import') in CONTINUABLE
    if policy_recovery:
        st.caption('Prepare a continuation locally. Completed policy checks and source-bound responses are retained; API processing still requires the cost confirmation.')
        keep = st.checkbox('Keep completed analytical checkpoints when available', value=True,
            key=f'keep_analysis_{directory.name}')
        passes = st.number_input('Maximum omission passes for this continuation', min_value=1, max_value=10,
            value=int(run.get('settings', {}).get('omission_audit_max_passes', 3)), key=f'recovery_passes_{directory.name}')
        requests = st.number_input('Maximum new API requests for this continuation', min_value=1, max_value=50000,
            value=int(run.get('settings', {}).get('max_api_calls', 5000)), key=f'recovery_requests_{directory.name}')
        if st.button('Prepare policy continuation', key=f'continue_policy_{directory.name}'):
            try:
                with st.spinner('Verifying saved policy checkpoints and freezing the continuation locally'):
                    recovered = controller.create_policy_recovery_run(directory,
                        reuse_completed_analysis=None if keep else False,
                        omission_audit_max_passes=int(passes), max_api_calls=int(requests))
                st.session_state['policy_current_run'] = str(recovered)
                st.query_params['run'] = Path(recovered).name
                st.rerun()
            except Exception as exc:
                st.error(f'Policy continuation preparation failed: {exc}')
    if not active and not policy_recovery and run.get("input_kind") == "uploaded_pdfs" and stopped:
        st.caption("Recover with the current code while retaining saved PDF preparation and successful page responses. Only missing pages need new extraction requests.")
        if st.button("Prepare recovery with updated code", key=f"policy_recover_{directory.name}"):
            try:
                with st.spinner("Freezing saved PDF inputs and page responses locally"):
                    recovered = controller.create_recovery_run(directory)
                st.session_state["policy_current_run"] = str(recovered)
                st.query_params["run"] = Path(recovered).name
                st.rerun()
            except Exception as exc:
                st.error(f"Recovery preparation failed: {exc}")
    if active:
        st.info(job.get("message") or "Workflow running. Outputs and logbook are saved as each request finishes.")
        calls = job.get("active_calls", [])
        if calls:
            st.dataframe(pd.DataFrame([{key: call.get(key) for key in
                ("agent", "provider", "model", "stage", "source_id", "page_ids", "attempt", "elapsed_seconds")} for call in calls]), hide_index=True, width="stretch")
    pending = [stage["id"] for stage in controller.STAGES if stage_status(run, stage["id"]) not in SUCCESS]
    pause_options = ["Run all remaining stages", *[identity for identity in pending if identity != "import"]]
    labels = {stage["id"]: stage["label"] for stage in controller.STAGES}
    with st.expander("Run controls"):
        stop_after = st.selectbox("Pause after stage", pause_options,
            format_func=lambda value: labels.get(value, value), key=f"policy_pause_{directory.name}", disabled=active)
    until_checkpoint = pending if stop_after == pause_options[0] else pending[:pending.index(stop_after) + 1]
    required = keys_needed(run, until_checkpoint)
    missing = sorted(provider for provider in required if not keys.get(provider, "").strip())
    if missing and not active:
        st.caption("To run the chosen stages, enter API credentials for: " + ", ".join(missing))
    acknowledged = st.checkbox("I authorize API calls using this workflow's saved sources and settings",
        key=f"policy_authorize_{directory.name}", disabled=active)
    left, right = st.columns(2)
    with left:
        if st.button("Run all remaining stages", type="primary", disabled=active or bool(missing) or (bool(required) and not acknowledged) or not pending, key=f"policy_run_all_{directory.name}"):
            start_from_console(directory, keys, run, stop_after=None if stop_after == pause_options[0] else stop_after)
    with right:
        if st.button("Stop after current work", disabled=not active, key=f"policy_stop_{directory.name}"):
            controller.request_stop(directory)
            st.info("Stop requested before the next API call. Current requests may finish; saved attempts and partial outputs are preserved.")
    with st.expander("Run an individual stage"):
        for stage in controller.STAGES:
            if stage["id"] == "import" and stage_status(run, "import") in SUCCESS:
                continue
            if stage["id"] == "pdf" and run.get("input_kind") != "uploaded_pdfs":
                continue
            st.markdown(f"**{stage['label']}**")
            st.caption(stage.get("description", ""))
            blocked = not eligible(run, stage)
            if blocked:
                st.caption("Requires: " + ", ".join(labels.get(value, value) for value in stage.get("requires", [])))
            providers = keys_needed(run, [stage["id"]])
            local = not providers
            credentials_missing = any(not keys.get(provider, "").strip() for provider in providers)
            action = "Rerun" if stage_status(run, stage["id"]) in SUCCESS else "Run"
            if st.button(f"{action} {stage['label']}", disabled=active or blocked or credentials_missing or (not local and not acknowledged), key=f"policy_stage_{directory.name}_{stage['id']}"):
                start_from_console(directory, keys, run, stages=[stage["id"]])
    view = st.radio("Workflow view", ["Progress", "Sources", "Files", "Logbook", "Settings"],
                    horizontal=True, key=f"policy_view_{directory.name}")
    current_export_downloads(directory, run, include_audit=view == "Files")
    if view == "Progress":
        with st.expander("Stage status details"):
            st.dataframe(pd.DataFrame(status_table(run)), hide_index=True, width="stretch")
        from policy_mapping_workflow.progress_ui import render_progress
        selected_progress = render_progress(directory, run, controller.STAGES)
        if selected_progress == 'pdf':
            pdf_progress(directory, run)
        if selected_progress == 'evidence' and not (directory/'progress/evidence').exists():
            evidence_progress(directory, run)
    if view == "Sources":
        st.caption("JSON outputs preserve actual PDF pages and source block references. Inherited extraction uncertainty remains visible to later agents.")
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
        st.caption(f"Workflow folder: {directory}")
        st.markdown(f"[Open workflow folder](<{directory}>)")
    elif view == "Settings":
        st.json(run.get("settings", {}), expanded=False)
        st.json(run.get("stages", {}), expanded=False)
        st.caption("Create another workflow to change frozen sources, models or rule profile. Previous runs are retained.")
    elif view == "Logbook":
        render_logbook(directory)
    elif view == "Files":
        render_artifacts(directory)
    pending_start = st.session_state.get("policy_pending_pdf_start")
    if pending_start and pending_start["directory"] == str(directory) and not active:
        confirm_pdf_run(directory, keys, stages=pending_start["stages"], stop_after=pending_start["stop_after"])


def main():
    st.set_page_config(page_title="FAO policy workflow control", page_icon="🌍", layout="wide")
    st.title("FAO Global Roadmap policy workflow")
    st.caption("Upload policy PDFs, run the analysis, and download the Excel results.")
    keys, provider, workspace = sidebar()
    if st.query_params.get("new"):
        st.session_state.pop("policy_current_run", None)
        st.query_params.pop("run", None)
        st.query_params.pop("new", None)
    requested_run = st.query_params.get("run")
    if requested_run and requested_run != st.session_state.get("policy_opened_link"):
        selected = next((run for run in controller.list_runs() if run.get("run_id") == requested_run), None)
        if selected:
            st.session_state["policy_current_run"] = str(run_directory(selected))
            st.session_state["policy_opened_link"] = requested_run
    current = st.session_state.get("policy_current_run")
    if current and not (Path(current) / "manifest.json").is_file():
        st.session_state.pop("policy_current_run", None)
        st.query_params.pop("run", None)
        current = None
    if current:
        if st.button("New workflow", key="policy_new_workflow"):
            st.session_state.pop("policy_current_run", None)
            st.query_params.pop("run", None)
            st.rerun()
        workflow_console(Path(current), keys)
    else:
        create_workflow(keys, provider, workspace)
    # Show the current task/upload controls before optional saved-history UI.
    saved_workflows()


if __name__ == "__main__":
    main()
