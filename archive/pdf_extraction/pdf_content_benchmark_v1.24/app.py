"""Standalone Streamlit UI; no production agents or policy instructions."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
from queue import Empty, Queue
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path[:] = [str(ROOT)] + [p for p in sys.path if p != str(ROOT)]
cached = getattr(sys.modules.get("config"), "__file__", None)
if cached and Path(cached).resolve() in {ROOT / folder / "config.py" for folder in
    ("model_extraction_benchmark", "pdf_content_benchmark")}:
    sys.modules.pop("config", None)

import pandas as pd
import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

from pdf_content_benchmark import runner, delivery, batch, batch_ui
from pdf_content_benchmark.cost_optimization import VERSION as EFFICIENT_MODE, OptimizationConfiguration
from pdf_content_benchmark.catalog import load_catalog, refresh_catalog, sorted_model_ids
from pdf_content_benchmark.config import (RUNS, ModelParameters, PreparationConfiguration,
    DEFAULT_MODEL_ID, DEFAULT_CLAUDE_MODEL_ID, DEFAULT_EXTRACTION_EFFORT, DEFAULT_AUDIT_EFFORT, DEFAULT_PREPARATION_WORKERS,
    DEFAULT_AUDIT_TIMEOUT_SECONDS, DEFAULT_AUDIT_ATTEMPTS)
from pdf_content_benchmark.progress_view import RunProgress
from pdf_content_benchmark.evaluation import REVIEW_FIELDS, load_reference
from pdf_content_benchmark.preparation import ocr_preflight
from pdf_content_benchmark.export import markdown_document, save_exports, source_bundle_bytes
from pdf_content_benchmark.storage import atomic_json, code_snapshot, error_message


def api_key_default(provider="openai"):
    names = ("OPENAI_API_KEY",) if provider == "openai" else ("ANTHROPIC_API_KEY", "CLAUDE_API_KEY")
    for name in names:
        if os.getenv(name):
            return os.environ[name]
    try:
        return next((str(st.secrets[name]) for name in names if st.secrets.get(name)), "")
    except StreamlitSecretNotFoundError:
        return ""


def selected_default_model(provider):
    return DEFAULT_CLAUDE_MODEL_ID if provider == "claude" else DEFAULT_MODEL_ID


def model_settings(catalog, provider="openai", workspace_id=None):
    default_model = selected_default_model(provider)
    by_id = {e["model_id"]: e for e in catalog.get("models", [])}
    ids = sorted_model_ids(by_id)
    rows_key = "pdf_content_case_rows" if provider == "openai" else "pdf_content_claude_case_rows"
    if rows_key not in st.session_state:
        st.session_state[rows_key] = [uuid.uuid4().hex[:8]]
    if st.button("Add model run", disabled=not ids):
        st.session_state[rows_key].append(uuid.uuid4().hex[:8])
    entries, parameters = [], {}
    if not ids:
        st.info(f"Refresh {'Claude' if provider == 'claude' else 'OpenAI'} Models to discover the exact model IDs available to your account.")
        return entries, parameters
    for index, row in enumerate(st.session_state[rows_key], 1):
        with st.expander(f"Model run {index}", expanded=True):
            model_id = st.selectbox(f"Model · Run {index}", ids,
                index=ids.index(default_model) if default_model in ids else 0, key=f"content-model-{row}")
            entry = by_id[model_id]
            efforts = entry.get("reasoning_efforts") or ([] if provider == "claude" else ["none", "minimal", "low", "medium", "high", "xhigh", "max"])
            options = ["API default"] + efforts
            effort = st.selectbox(f"Reasoning effort · Run {index}", options,
                index=options.index(DEFAULT_EXTRACTION_EFFORT) if DEFAULT_EXTRACTION_EFFORT in options else 0,
                key=f"content-effort-{row}")
            if not entry.get("reasoning_efforts"):
                st.caption("Reasoning support is unverified. Explicit unsupported settings are reported as model errors.")
            st.caption(f"Pricing: {entry.get('pricing', {}).get('status', 'Unavailable / Not verified')}")
            pricing = entry.get("pricing", {})
            if pricing.get("refreshed_at"):
                st.caption(f"Pricing snapshot: {pricing['refreshed_at']}" + (" (last verified cached rates)" if pricing.get("cached") else ""))
            cols = st.columns(3)
            with cols[0]:
                limit = st.number_input(f"Max output tokens · Run {index}", min_value=256, max_value=int(entry.get("max_output_tokens") or 200000),
                    value=min(32000, int(entry.get("max_output_tokens") or 200000)), step=256, key=f"content-limit-{row}")
            with cols[1]:
                timeout = st.number_input(f"API timeout (seconds) · Run {index}", min_value=1, max_value=3600,
                    value=600, key=f"content-timeout-{row}")
            with cols[2]:
                attempts = st.number_input(f"API attempts · Run {index}", min_value=1, max_value=5,
                    value=2, key=f"content-attempts-{row}")
            temperature = None
            if st.checkbox(f"Send temperature · Run {index}", key=f"content-send-temperature-{row}", disabled=provider == "claude"):
                temperature = st.number_input(f"Temperature · Run {index}", min_value=0.0, max_value=2.0,
                    value=1.0, key=f"content-temperature-{row}")
                st.caption("Temperature is sent explicitly. The API verifies whether this model and reasoning setting support it.")
            st.caption("The output limit includes reasoning tokens. Higher effort can leave less room for a dense page's transcription.")
            if st.button("Remove model run", key=f"content-remove-{row}", disabled=len(st.session_state[rows_key])==1):
                st.session_state[rows_key].remove(row)
                st.rerun()
            case_id = f"C{index:04d}"
            entries.append({**entry, "case_id": case_id})
            parameters[case_id] = ModelParameters(provider=provider, claude_workspace_id=workspace_id, reasoning_effort=None if effort == "API default" else effort,
                temperature=temperature, max_output_tokens=int(limit), timeout_seconds=float(timeout),
                attempts=int(attempts), max_split_depth=0)
    return entries, parameters


def display_visual_coverage(run, diagnostic, number):
    from pdf_content_benchmark.delivery import automatic
    coverage = diagnostic.get("visual_coverage") or {}
    if not coverage.get("regions") and not coverage.get("errors"):
        return
    with st.expander(f"Text in visual regions · PDF page {number}"):
        st.caption("OCR observations can be wrong or incomplete. Distinct source locations retain "
            "repeated occurrences; unresolved marks need source inspection.")
        st.json(coverage, expanded=False)
        regions = coverage.get("regions", [])
        if regions:
            chosen = st.selectbox("Visual region to inspect", list(range(len(regions))),
                format_func=lambda index: f"{regions[index]['region_id']} · {regions[index]['kind']} · "
                    f"{regions[index]['status']}", key=f"content-visual-region-{run['run_id']}-{number}")
            region = regions[chosen]
            directory = Path(run["directory"]).resolve()
            path = (directory / region["ref"]).resolve() if region.get("ref") else None
            if path and directory in path.parents and path.is_file():
                st.image(str(path), caption=f"Source region {region['region_id']} · actual PDF page {number}", width=500)
            else:
                st.caption("No crop is available for this region; inspect the full source page.")
            if "workflow" in run and not automatic(run):
                st.caption("Record a source decision for this region after checking the image. "
                    "It does not accept the page or approve a reference.")
                key = f"source-review-{run['run_id']}-{number}-{region['region_id']}"
                state = st.selectbox("Source-region decision", ["unresolved", "extracted_text", "quote_glyph", "non_text_artwork", "unreadable_text"],
                    format_func=lambda state:{"unresolved":"Still unresolved", "extracted_text":"Readable text checked", "quote_glyph":"Printed quote glyph checked",
                        "non_text_artwork":"Confirmed non-text artwork", "unreadable_text":"Text is present but unreadable"}[state], key=key+'-state')
                wording = st.text_input("Reviewed wording or quote glyph", key=key+'-wording')
                reviewer = st.text_input("Source reviewer", key=key+'-reviewer')
                reason = st.text_area("Source-review reason", key=key+'-reason')
                checked = st.checkbox("I checked this source region", key=key+'-checked')
                if st.button("Save source-region decision", key=key+'-save', disabled=not (checked and reviewer.strip() and reason.strip())):
                    try:
                        from pdf_content_benchmark.two_pass import record_source_region_resolution
                        evidence = region.get('ref') or next(i['ref'] for i in diagnostic['source_images'] if i['kind']=='page')
                        record_source_region_resolution(run, number, region_id=region['region_id'], state=state,
                            source_image_ref=evidence, reviewer=reviewer, reason=reason, text=wording)
                        st.rerun()
                    except Exception as exc:
                        st.error("Source review error: " + error_message(exc))
                decisions = run['workflow'].get('source_region_resolutions',{}).get(str(number),[])
                if decisions:
                    st.json(decisions, expanded=False)


def display_run(run):
    st.subheader("Content extraction comparison")
    st.caption(f"Run {run['run_id']} · {run['status']} · {run['document']['filename']}")
    scope = run.get('validation',{}).get('scope_pdf_pages')
    if scope and len(scope) < run['document']['total_pdf_pages']:
        st.info(f"Selected-page test: actual PDF pages {scope}. Other pages were not attempted.")
    st.caption("Page completion is model-reported. Block counts do not prove completeness. Automatic reference disagreement requires human review.")
    st.caption("Comparison reference metrics exclude recovered pages from raw-model scores. Delivered-content agreement and recovery are shown separately.")
    for error in run.get("errors", []):
        st.error(error["message"])
    st.dataframe(pd.DataFrame(runner.summary_rows(run)), hide_index=True, width="stretch")
    with st.expander("Reproducibility and PDF diagnostics"):
        st.json({k: run.get(k) for k in ("document", "code", "prompt", "schema", "preparation_configuration",
            "input_manifest", "pricing_snapshot")}, expanded=False)
        st.dataframe(pd.DataFrame(run.get("pdf_processing", {}).get("pages", [])), hide_index=True)
    total = run["document"].get("total_pdf_pages", 0)
    if total:
        number = st.selectbox("Actual PDF page to inspect", list(range(1, total+1)), key=f"content-page-{run['run_id']}")
        diagnostic = next((p for p in run.get("pdf_processing", {}).get("pages", []) if p["pdf_page_number"] == number), {})
        image_ref = next((i["ref"] for i in diagnostic.get("source_images", []) if i["kind"] == "page"), None)
        with st.expander(f"Source image and diagnostics · PDF page {number}", expanded=True):
            if image_ref and (Path(run["directory"]) / image_ref).is_file():
                st.image(str(Path(run["directory"]) / image_ref), caption=f"Actual PDF page {number}", width=720)
            st.json(diagnostic, expanded=False)
        display_visual_coverage(run, diagnostic, number)
        by_case = {m["case_id"]: m for m in run["models"]}
        selected = st.multiselect("Outputs to compare side by side", list(by_case), default=list(by_case)[:2],
            format_func=lambda i: runner.case_label(by_case[i]), key=f"content-compare-{run['run_id']}")
        if selected:
            for column, case_id in zip(st.columns(len(selected)), selected):
                model = by_case[case_id]
                with column:
                    st.markdown(f"**{runner.case_label(model)}**")
                    page = next(p for p in model["document"]["pages"] if p["pdf_page_number"] == number)
                    st.caption(f"Page status: {page['status']} · Printed page label: {page['printed_page_label']}")
                    audit = next((p for p in model.get("source_audit", {}).get("pages", []) if p["pdf_page_number"] == number), None)
                    if audit:
                        if audit["requires_review"]:
                            st.warning(f"Review required ({audit.get('review_priority', 'unranked')} priority): " + ", ".join(audit["flags"]))
                        with st.expander("Independent source checks"):
                            st.caption("Native/OCR disagreement is a review signal. No flags does not prove fidelity.")
                            st.json(audit, expanded=False)
                    st.code(markdown_document({**model["document"], "pages": [page]}), language="markdown", wrap_lines=True)
                    for block in page["blocks"]:
                        if block.get("table"):
                            st.caption(f"Structured table: {block['block_id']}")
                            st.dataframe(pd.DataFrame(block["table"]["cells"]), hide_index=True)
                    with st.expander("Authoritative page JSON"):
                        st.json(page)
    for model in run["models"]:
        with st.expander("Model diagnostics and human review · " + runner.case_label(model)):
            st.json(model["coverage"])
            st.json(model.get("source_audit", {}), expanded=False)
            st.json(model.get("recoveries", []), expanded=False)
            st.json(model["configuration"], expanded=False)
            st.json(model["cost"], expanded=False)
            st.dataframe(pd.DataFrame(model["errors"]), hide_index=True)
            st.json(model["evaluation"]["metrics"])
            if "raw_evaluation" in model:
                st.caption("Raw-model agreement excludes recovered pages; delivered agreement above includes retained partial content.")
                st.json(model["raw_evaluation"]["metrics"])
            st.json(model["evaluation"]["pages"], expanded=False)
            review_rows = model["evaluation"]["human_reviews"]
            if review_rows:
                edited = st.data_editor(pd.DataFrame(review_rows), hide_index=True,
                    disabled=["pdf_page_number"], key=f"content-review-{run['run_id']}-{model['case_id']}",
                    column_config={field: st.column_config.SelectboxColumn(field,
                        options=["Unreviewed", "Pass", "Fail", "Uncertain", "Not applicable"], required=True)
                        for field in REVIEW_FIELDS})
                if st.button("Save human review", key=f"content-save-{run['run_id']}-{model['case_id']}"):
                    model["evaluation"]["human_reviews"] = edited.fillna("").to_dict("records")
                    atomic_json(Path(run["directory"]) / "models" / f"{model['case_id']}.json", model)
                    save_exports(run)
                    st.success("Human review saved with JSON and workbook exports")
            st.download_button("Download model JSON", json.dumps(model["document"], ensure_ascii=False, indent=2),
                f"{model['case_id']}.json", "application/json", key=f"content-json-{run['run_id']}-{model['case_id']}")
            st.download_button("Download model Markdown", markdown_document(model["document"]),
                f"{model['case_id']}.md", "text/markdown", key=f"content-md-{run['run_id']}-{model['case_id']}")
    exports = save_exports(run)
    st.download_button("Download benchmark JSON", exports["json"].read_bytes(), "content-benchmark.json", "application/json")
    st.download_button("Download comparison Markdown", exports["markdown"].read_bytes(), "content-comparison.md", "text/markdown")
    st.download_button("Download Excel comparison workbook", exports["excel"].read_bytes(), "content-comparison.xlsx",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    st.download_button("Download source images with model outputs", source_bundle_bytes(run), "content-sources.zip", "application/zip")


def verification_settings(catalog, primary, efficient=False, provider="openai", workspace_id=None):
    default_model = selected_default_model(provider)
    """Keep verifier settings explicit and independent from the two extraction passes."""
    by_id = {entry["model_id"]: entry for entry in catalog.get("models", [])}
    ids = sorted_model_ids(by_id)
    if not ids:
        return None, None, False, 1, 2
    with st.expander("Source verification settings", expanded=True):
        primary_id = primary.get("model_id") if primary else None
        preferred = default_model if default_model in ids else primary_id
        model_id = st.selectbox("Verification model", ids,
            index=ids.index(preferred) if preferred in ids else 0, key="content-verifier-model" if provider == "openai" else "content-claude-verifier-model")
        entry = by_id[model_id]
        efforts = entry.get("reasoning_efforts") or ([] if provider == "claude" else ["none", "minimal", "low", "medium", "high", "xhigh", "max"])
        options = ["API default"] + efforts
        effort = st.selectbox("Verification reasoning effort", options,
            index=options.index(DEFAULT_AUDIT_EFFORT) if DEFAULT_AUDIT_EFFORT in options else 0,
            key=f"content-verifier-effort-{model_id}")
        if not entry.get("reasoning_efforts"):
            st.caption("Verification reasoning support is unverified. The API reports unsupported settings explicitly.")
        st.caption(f"Verification pricing: {entry.get('pricing', {}).get('status', 'Unavailable / Not verified')}")
        columns = st.columns(3)
        with columns[0]:
            limit = st.number_input("Verification max output tokens", min_value=256,
                max_value=int(entry.get("max_output_tokens") or 200000), value=min(32000, int(entry.get("max_output_tokens") or 200000)), step=256, key=f"content-verifier-limit-{provider}")
        with columns[1]:
            timeout = st.number_input("Verification API timeout (seconds)", min_value=1,
                max_value=3600, value=DEFAULT_AUDIT_TIMEOUT_SECONDS, key="content-verifier-timeout-v2")
        with columns[2]:
            attempts = st.number_input("Verification API attempts", min_value=1,
                max_value=5, value=DEFAULT_AUDIT_ATTEMPTS, key="content-verifier-attempts-v2")
        temperature = None
        if st.checkbox("Send verification temperature", key=f"content-verifier-send-temperature-{provider}", disabled=provider == "claude"):
            temperature = st.number_input("Verification temperature", min_value=0.0,
                max_value=2.0, value=1.0, key="content-verifier-temperature")
        auto_verify = st.checkbox("Automatically verify disputed or source-flagged pages", value=True,
            key="content-auto-verify")
        rounds = st.number_input("Maximum verification rounds per page", min_value=1,
            max_value=3, value=1, disabled=efficient,
            key="content-efficient-verifier-rounds" if efficient else "content-verifier-rounds")
        verification_workers = st.number_input("Concurrent page verifications", min_value=1,
            max_value=100, value=100, key="content-verifier-workers")
        st.caption(("Efficient mode checks one extraction against source and returns targeted corrections. " if efficient else
            "The two extraction passes use identical preparation and primary settings. ") +
            ("Verification receives source and the selected candidate; every added call is recorded. " if efficient else
             "Verification receives the source and both candidates; every added call is recorded. ") +
            "The audit tries to improve text coverage. Delivery proceeds automatically with any remaining quality warnings; human review is disabled.")
        st.caption(f"Audit defaults: {DEFAULT_AUDIT_TIMEOUT_SECONDS}s per request, one attempt. "
            "If the audit times out, available extraction is delivered automatically. "
            "New workflows do not repeat timed-out audit requests; retryable connection/rate-limit errors still follow the selected attempt limit.")
    return entry, ModelParameters(provider=provider, claude_workspace_id=workspace_id, reasoning_effort=None if effort == "API default" else effort,
        temperature=temperature, max_output_tokens=int(limit), timeout_seconds=float(timeout),
        attempts=int(attempts), max_split_depth=0), auto_verify, int(rounds), int(verification_workers)


def workflow_loader(efficient=False):
    from pdf_content_benchmark import two_pass

    paths = sorted(RUNS.glob("*/workflow.json"), key=lambda path: path.stat().st_mtime, reverse=True)
    if not paths:
        st.caption("Completed extraction workflows will be available here for page inspection and assembly.")
        return
    path = st.selectbox("Saved extraction workflow" if efficient else "Saved two-pass workflow", paths, format_func=lambda value: value.parent.name,
        key="content-saved-workflow")
    if st.button("Load saved extraction workflow" if efficient else "Load saved two-pass workflow"):
        try:
            st.session_state.pdf_content_run = two_pass.load_workflow(path.parent)
            st.success("Saved workflow loaded; original extraction outputs remain available.")
        except Exception as exc:
            st.error("Workflow load error: " + error_message(exc))


def display_total_progress(state):
    """Used for saved runs; live runs update the same bar/grid placeholders."""
    bar = st.progress(state.fraction, text=state.bar_label())
    tiles = st.empty()
    tiles.markdown(state.html(), unsafe_allow_html=True)
    status = st.empty()

    def update(event):
        if event.get("phase") == "ui_refresh":
            state.finish(event["run"])
        else:
            if event.get("phase") == "verification_queued":
                state.finalized = False
            state.update(event)
        bar.progress(state.fraction, text=state.bar_label())
        tiles.markdown(state.html(), unsafe_allow_html=True)
        status.caption(state.message)
    return update


def display_workflow(run, api_key="", progress_update=None):
    """Review candidates and copy accepted pages without rewriting their content."""
    from pdf_content_benchmark import two_pass

    workflow = run["workflow"]
    auto_delivery = delivery.automatic(run)
    efficient_mode = workflow.get("configuration", {}).get("workflow_mode") == EFFICIENT_MODE
    st.subheader("Efficient extraction and Python assembly" if efficient_mode else "Two-pass verification and Python assembly")
    st.caption(f"Run {run['run_id']} · {workflow.get('status', 'draft')} · {run['document']['filename']}")
    if auto_delivery:
        st.info("Automatic best-effort delivery. Human review is disabled. Available content is exported with omissions and uncertainties recorded as warnings.")
        if workflow.get("configuration", {}).get("native_text_priority"):
            st.caption("Reliable native PDF wording takes priority when AI omits text. Original AI responses remain available.")
    if efficient_mode:
        st.caption("One extraction pass, with local native text on reliable plain pages and targeted high-reasoning audits for blocking issues. Independent two-pass agreement is not measured.")
        summary = workflow.get("optimization_summary", {})
        st.write(f"Local native pages: {summary.get('local_native_pages', 0)} · "
            f"Model extraction pages: {summary.get('model_extraction_pages', 0)} · "
            f"Audits: {summary.get('audit_requests', 0)}")
    else:
        st.caption("Raw extraction results are preserved. Python copies selected pages exactly; "
            "AI verification is distinct from human review. Acceptance does not certify extraction accuracy.")
    if not auto_delivery and workflow.get("configuration", {}).get("acceptance_policy") == "text_completeness_v1":
        st.info("Text-completeness checks: missing or unresolved document text requires attention. Picture OCR and cosmetic issues are warnings.")
    if run.get("validation", {}).get("scope_pdf_pages") and len(run['validation']['scope_pdf_pages']) < run['document']['total_pdf_pages']:
        st.info(f"This saved test covers actual PDF pages {run['validation']['scope_pdf_pages']}. "
            "The remaining pages were not attempted and remain pending.")
    if workflow.get("local_revalidation"):
        st.info("This is a separate local review snapshot. Original model calls are retained; "
            "recovered proposals remain drafts and no new model call was made for this snapshot.")
    notice = st.session_state.pop("pdf_content_workflow_notice", None)
    if notice and notice[0] == run["run_id"]:
        st.success(notice[1])
    for error in run.get("errors", []):
        st.error(error["message"])
    for error in workflow.get("errors", []):
        st.error(error.get("message", str(error)) if isinstance(error, dict) else str(error))
    if any(s.get("status") == "blocked" for s in workflow.get("schema_compatibility", {}).get("schemas", {}).values()):
        st.warning("Claude audit schema rejected. Remaining audits were skipped without API requests; available extraction was delivered with recorded warnings.")
    comparisons = workflow.get("comparison", [])
    if comparisons:
        delivery_rows = {r["pdf_page_number"]: r for r in workflow.get("delivery", {}).get("pages", [])}
        st.dataframe(pd.DataFrame([{"Actual PDF page": row["pdf_page_number"],
            ("Extraction route" if efficient_mode else "Passes agree"): (
                next((item.get("routing", {}).get("route", "model") for item in run["input_manifest"]
                    if item["pdf_page_number"] == row["pdf_page_number"]), "unavailable") if efficient_mode else row.get("agrees", False)),
            ("Quality checks passed" if auto_delivery else "Accepted"):
                workflow.get("selections", {}).get(str(row["pdf_page_number"]), {}).get("accepted", False),
            **({"Delivery": delivery_rows.get(row["pdf_page_number"], {}).get("status", "Finalizing automatically")}
                if auto_delivery else {}),
            "Flags": ", ".join(row.get("flags", []))} for row in comparisons]), hide_index=True, width="stretch")
    with st.expander("Frozen inputs, settings and verification history"):
        st.json({key: run.get(key) for key in ("document", "code", "prompt", "schema",
            "preparation_configuration", "concurrency", "input_manifest", "pricing_snapshot")}, expanded=False)
        st.json(workflow.get("configuration", {}), expanded=False)
        if workflow.get("schema_compatibility"):
            st.json(workflow["schema_compatibility"], expanded=False)
        st.json(workflow.get("verifications", []), expanded=False)
        if workflow.get("metadata_repairs"):
            st.json({"local_metadata_repairs": workflow["metadata_repairs"]}, expanded=False)
        if workflow.get("native_priority_repairs"):
            st.json({"native_source_priority": workflow["native_priority_repairs"]}, expanded=False)
        st.json({key: workflow.get(key) for key in ("acceptance_validation_version",
            "acceptance_validation", "local_recoveries", "local_revalidation", "local_review_decisions")}, expanded=False)
    total = run["document"].get("total_pdf_pages", 0)
    if total:
        number = st.selectbox("Actual PDF page to inspect", list(range(1, total + 1)),
            key=f"content-workflow-page-{run['run_id']}")
        comparison = next((row for row in comparisons if row["pdf_page_number"] == number), {})
        selection = workflow.get("selections", {}).get(str(number), {})
        if auto_delivery:
            row = next((r for r in workflow.get("delivery", {}).get("pages", []) if r["pdf_page_number"] == number), {})
            if row.get("status") == "failed":
                st.error("Extraction failed for this page. The exported document retains an explicit failed placeholder; no human review is requested.")
            else:
                st.success("Page delivered automatically.")
                if row.get("warnings"):
                    st.caption("Recorded warnings: " + "; ".join(row["warnings"]))
        elif selection.get("accepted"):
            st.success("Page accepted for delivery.")
            assessment = workflow.get("text_acceptance", {}).get(str(number), {})
            if assessment.get("warnings"):
                st.caption("Non-blocking warnings: " + "; ".join(assessment["warnings"]))
        elif comparison.get("review_required") or not comparison.get("agrees", False):
            st.warning("This page needs source review. Differences and source flags are review signals.")
        else:
            st.info("The two passes agree on the compared content. Shared omissions can still occur.")
        st.json(comparison, expanded=False)
        diagnostic = next((page for page in run.get("pdf_processing", {}).get("pages", [])
            if page["pdf_page_number"] == number), {})
        image_ref = next((image["ref"] for image in diagnostic.get("source_images", [])
            if image["kind"] == "page"), None)
        with st.expander(f"Source image and diagnostics · PDF page {number}", expanded=True):
            if image_ref and (Path(run["directory"]) / image_ref).is_file():
                st.image(str(Path(run["directory"]) / image_ref), caption=f"Actual PDF page {number}", width=720)
            st.json(diagnostic, expanded=False)
        display_visual_coverage(run, diagnostic, number)
        candidates = workflow.get("candidates", {})
        labels = workflow.get("candidate_labels", {})
        page_candidates = {candidate_id: (document, page) for candidate_id, document in candidates.items()
            for page in document.get("pages", []) if page["pdf_page_number"] == number}
        candidate_ids = list(page_candidates)
        if candidate_ids:
            visible = st.multiselect("Page candidates to compare side by side", candidate_ids,
                default=candidate_ids[:2], format_func=lambda candidate: labels.get(candidate, candidate),
                key=f"content-workflow-compare-{run['run_id']}-{number}")
            if visible:
                for column, candidate_id in zip(st.columns(len(visible)), visible):
                    document, page = page_candidates[candidate_id]
                    with column:
                        st.markdown(f"**{labels.get(candidate_id, candidate_id)}**")
                        st.caption(f"Page status: {page['status']} · Printed page label: {page['printed_page_label']}")
                        st.code(markdown_document({**document, "pages": [page]}), language="markdown", wrap_lines=True)
                        with st.expander("Candidate page JSON"):
                            st.json(page)
            selection = workflow.get("selections", {}).get(str(number),
                workflow.get("selections", {}).get(number, {}))
            selected_id = selection.get("candidate_id")
            if selected_id is not None:
                decision_status = ("Delivered automatically" if auto_delivery else
                    "Accepted" if selection.get("accepted") else "Awaiting review")
                st.caption(f"Current saved page decision: {decision_status} · {labels.get(selected_id, selected_id)}")
            else:
                st.caption("Current saved page decision: No version selected")
            if not auto_delivery:
                selection_key = f"content-workflow-selection-{run['run_id']}-{number}"
                accept_key = f"content-workflow-accept-{run['run_id']}-{number}"
                reason_key = f"content-workflow-reason-{run['run_id']}-{number}"
                revision_key = f"content-workflow-review-state-{run['run_id']}-{number}"
                revision = json.dumps({"selection": selection, "candidate_ids": candidate_ids}, sort_keys=True)
                if st.session_state.get(revision_key) != revision:
                    st.session_state[selection_key] = selected_id if selected_id in candidate_ids else candidate_ids[0]
                    st.session_state[accept_key] = bool(selection.get("accepted"))
                    st.session_state[reason_key] = selection.get("reason", "")
                    st.session_state[revision_key] = revision

                def candidate_changed():
                    matches_selection = st.session_state[selection_key] == selection.get("candidate_id")
                    st.session_state[accept_key] = bool(selection.get("accepted")) if matches_selection else False
                    st.session_state[reason_key] = selection.get("reason", "") if matches_selection else ""

                candidate_id = st.selectbox("Page version to assemble", candidate_ids,
                    format_func=lambda candidate: labels.get(candidate, candidate),
                    key=selection_key, on_change=candidate_changed)
                accepted = st.checkbox("Accept this page after checking the source", key=accept_key)
                reason = st.text_area("Reason for this page selection", key=reason_key)
                if page_candidates[candidate_id][1]["status"] != "complete":
                    st.warning("This candidate is partial or failed. Accepting a partial page retains its uncertainty notes; "
                        "acceptance cannot recover missing content.")
                candidate_failed = page_candidates[candidate_id][1]["status"] == "failed"
                if candidate_failed and accepted:
                    st.warning("A failed extraction cannot be accepted. Keep this page unresolved until a valid candidate is available.")
                if st.button("Save page selection", disabled=not reason.strip() or (accepted and candidate_failed),
                    key=f"content-workflow-save-{run['run_id']}-{number}"):
                    try:
                        two_pass.select_page(run, number, candidate_id, accepted=accepted, reason=reason.strip(),
                            verification="human")
                        st.session_state.pdf_content_workflow_notice = (run["run_id"],
                            "Page selection saved; selected content will be copied without AI rewriting.")
                        st.rerun()
                    except Exception as exc:
                        st.error("Selection error: " + error_message(exc))
        else:
            st.warning("No candidate is available for this page. Assembly retains an unresolved placeholder.")
        if not auto_delivery:
            configuration = workflow.get("configuration", {})
            history = [record for record in workflow.get("verifications", [])
                if record.get("pdf_page_number") == number]
            limit = int(configuration.get("max_verification_rounds", 1))
            verifier = configuration.get("verification_entry", {})
            verifier_parameters = configuration.get("verification_parameters", {})
            st.caption(f"Saved verifier: {verifier.get('model_id', 'Unavailable')} · reasoning "
                f"{verifier_parameters.get('reasoning_effort') or 'API default'} · "
                f"output limit {verifier_parameters.get('max_output_tokens', 'Unavailable')} tokens · "
                f"timeout {verifier_parameters.get('timeout_seconds', 'Unavailable')} seconds · "
                f"API attempts {verifier_parameters.get('attempts', 'Unavailable')}")
            st.caption(f"Source verification for PDF page {number}: {len(history)}/{limit} rounds used. "
                "A new round uses the saved verifier settings and frozen source for this page only.")
            if st.button("Verify this page against source", disabled=not api_key.strip() or len(history) >= limit,
                key=f"content-workflow-verify-{run['run_id']}-{number}"):
                if progress_update is None:
                    progress = st.empty()
                    progress_update = lambda event: progress.info(event.get("message", str(event)))
                try:
                    progress_update({"phase": "verification_queued", "pdf_page_numbers": [number],
                        "message": f"Auditing PDF page {number}"})
                    with st.spinner(f"Verifying actual PDF page {number}"):
                        two_pass.verify_pages(run, [number], api_key=api_key,
                            progress=progress_update)
                    progress_update({"phase": "ui_refresh", "run": run, "message": "Audit complete"})
                    st.session_state.pdf_content_workflow_notice = (run["run_id"],
                        "Verification round saved with its evidence and uncertainty.")
                    st.session_state.pop(f"content-workflow-review-state-{run['run_id']}-{number}", None)
                    st.rerun()
                except Exception as exc:
                    st.error("Verification error: " + error_message(exc))
    try:
        assembly = two_pass.assemble_run(run, require_accepted=False)
        unresolved = assembly.get("unresolved_pages", [])
        if auto_delivery:
            report = workflow.get("delivery", {})
            st.success(f"Automatic export ready. {len(report.get('delivered_pages', []))}/{total} pages have available content. Human review is disabled.")
            if report.get("failed_pages"):
                st.error("Failed PDF pages retained as placeholders: " + ", ".join(map(str, report["failed_pages"])))
            if report.get("warning_pages"):
                st.caption("Pages delivered with recorded warnings: " + ", ".join(map(str, report["warning_pages"])))
        elif unresolved:
            st.warning("Draft assembled document: unresolved actual PDF pages " + ", ".join(map(str, unresolved)) +
                ". Unresolved pages remain explicitly marked, with available draft content retained. "
                "A fully accepted document cannot be published yet.")
        else:
            st.success("Every actual PDF page has an accepted selection. Python preserved the selected page content.")
        with st.expander("Assembly manifest and copy integrity"):
            st.json(assembly.get("manifest", {}), expanded=False)
        paths = two_pass.save_workflow(run)
        downloads = [("document", "Download assembled JSON", "assembled.json", "application/json"),
            ("markdown", "Download assembled Markdown", "assembled.md", "text/markdown"),
            ("excel", "Download workflow Excel workbook", "workflow.xlsx",
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            ("manifest", "Download assembly manifest", "assembly-manifest.json", "application/json"),
            ("json", "Download workflow provenance JSON", "workflow.json", "application/json"),
            ("bundle", "Download assembled sources ZIP", "assembled-sources.zip", "application/zip")]
        if "agent_input" in paths:
            st.caption("Next-agent packages preserve every block, table, page reference and uncertainty. No policy analysis is performed here.")
            downloads.extend([("agent_input", "Download next-agent JSON", "agent-input.json", "application/json"),
                ("agent_jsonl", "Download next-agent JSONL chunks", "agent-input.jsonl", "application/x-ndjson")])
        for path_key, label, filename, mime in downloads:
            st.download_button(label, Path(paths[path_key]).read_bytes(), filename, mime,
                key=f"content-workflow-download-{run['run_id']}-{path_key}")
    except Exception as exc:
        st.error("Assembly error: " + error_message(exc))


def display_reviewed_assemblies():
    from pdf_content_benchmark.reviewed_output import list_reviewed_outputs,load_reviewed_output,source_image_path
    folders=list_reviewed_outputs(RUNS)
    if not folders:
        return
    with st.expander("Latest assembled draft and source review",expanded=True):
        chosen=st.selectbox("Saved assembled draft",folders,format_func=lambda p:p.name,key="content-reviewed-draft")
        try:
            loaded=load_reviewed_output(chosen)
            document,receipt=loaded['document'],loaded['receipt']
            pending=receipt['unresolved_pages']
            human_pages=receipt.get('human_feedback_pages',[])
            if human_pages:
                st.write(f"{len(receipt['accepted_pages'])}/{document['total_pdf_pages']} pages accepted · {len(receipt['automatically_accepted_pages'])} automated · {len(human_pages)} resolved through human feedback · {len(pending)} pending")
            else:
                st.write(f"{len(receipt['accepted_pages'])}/{document['total_pdf_pages']} pages automatically accepted · {len(pending)} pending")
            st.caption("Mixed-source Python assembly. Source checks include machine OCR/classification. Human feedback resolves flagged review items; full human reference approval is pending. This is not a new full-document model score.")
            if pending:
                st.warning("Pending actual PDF pages: "+", ".join(map(str,pending)))
            number=st.selectbox("Inspect actual PDF page",list(range(1,document['total_pdf_pages']+1)),
                format_func=lambda n:f"PDF {n} · {'pending' if n in pending else 'human feedback applied' if n in human_pages else 'automatically accepted'}",key="content-reviewed-page")
            page=next(p for p in document['pages'] if p['pdf_page_number']==number)
            if number in human_pages:
                feedback=json.loads((chosen/'human-feedback.json').read_text())
                review=next(r for r in feedback['pages'] if r['pdf_page_number']==number)
                st.info('Recorded human feedback: '+review['verbatim_feedback'])
            left,right=st.columns(2)
            with left:st.image(str(source_image_path(loaded,number)),caption=f"Original source · actual PDF page {number}")
            with right:
                st.caption(f"Printed page label: {page['printed_page_label'] or 'unavailable'} · extraction status: {page['status']}")
                from pdf_content_benchmark.evaluation import block_text
                for block in sorted(page['blocks'],key=lambda b:b['reading_order']):
                    if block['table']:
                        table=block['table'];cells={(c['row'],c['column']):c for c in table['cells']}
                        covered={(r,c) for cell in table['cells'] for r in range(cell['row'],cell['row']+cell['row_span'])
                            for c in range(cell['column'],cell['column']+cell['column_span'])
                            if (r,c)!=(cell['row'],cell['column'])}
                        rows=[[cells[(r,c)]['text'] if (r,c) in cells else '' if (r,c) in covered else '[cell unavailable]'
                            for c in range(table['column_count'])] for r in range(table['row_count'])]
                        st.caption(f"Structured table · {table['row_count']} rows × {table['column_count']} columns. Column labels below are viewer coordinates; merged spans remain in JSON.")
                        st.dataframe(pd.DataFrame(rows,columns=[f"Column {c}" for c in range(table['column_count'])]),width="stretch")
                        if block['text']:st.markdown(block['text'])
                    elif block['block_type'] in {'heading','title'}:
                        st.markdown('#'*max(3,min(6,(block['heading_level'] or 1)+2))+' '+block['text'])
                    else:
                        st.markdown(block_text(block))
                    if block.get('visual_extraction_notes'):st.caption(block['visual_extraction_notes'])
                    for note in block['uncertainty_notes']:st.warning(note)
                for note in page['uncertainty_notes']:st.warning(note)
                crop_refs={b['source_image_ref'] for b in page['blocks'] if b.get('source_image_ref')
                    and b['source_image_ref']!=f"pdf/images/page-{number:05d}.png"}
                if crop_refs:
                    with st.expander("Retained source crops"):
                        from pdf_content_benchmark.storage import digest
                        for ref in sorted(crop_refs):
                            path=(chosen/ref).resolve()
                            if chosen.resolve() not in path.parents or digest(path.read_bytes())!=receipt['source_images'].get(ref):
                                raise ValueError("Retained source crop differs from its receipt")
                            st.image(str(path),caption=ref)
                with st.expander("Authoritative page JSON"):st.json(page,expanded=False)
            downloads=[('assembled.json','Download assembled JSON','application/json'),
                ('assembled.md','Download assembled Markdown','text/markdown'),
                ('assembled-sources.zip','Download sources ZIP','application/zip'),
                ('reference-draft.json','Download human-pending reference draft','application/json'),
                ('human-review-checklist.json','Download review checklist','application/json'),
                ('human-feedback.json','Download recorded human feedback','application/json'),
                ('targeted-comparison.xlsx','Download five-page retest workbook','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')]
            for filename,label,mime in downloads:
                path=chosen/filename
                if path.is_file():st.download_button(label,path.read_bytes(),filename,mime,key=f"content-reviewed-download-{chosen.name}-{filename}")
        except (ValueError,KeyError,OSError) as exc:
            st.error("Assembled draft validation failed: "+error_message(exc))


def main():
    st.set_page_config(page_title="PDF content extraction benchmark", layout="wide")
    st.title("PDF content extraction benchmark")
    st.write("Compare faithful transcription of every PDF page into a shared structured schema.")
    if "pdf_content_run" in st.session_state:
        if st.button("View assembled drafts",key="content-open-reviewed-drafts"):
            st.session_state.pop("pdf_content_run")
            st.rerun()
    elif not (st.session_state.get("pdf_content_batch_job") or st.session_state.get("pdf_content_batch") or st.query_params.get("batch")):
        display_reviewed_assemblies()
    workflow_mode = st.selectbox("Extraction workflow", ["Single-pass model comparison",
        "Two-pass verification and Python assembly", "Efficient extraction and Python assembly"], index=2, key="content-workflow-mode-v2")
    two_mode = workflow_mode == "Two-pass verification and Python assembly"
    efficient_mode = workflow_mode == "Efficient extraction and Python assembly"
    audited_mode = two_mode or efficient_mode
    if runner.LOADED_CODE_SHA256 != code_snapshot()["sha256"]:
        st.error("Content benchmark code changed. Restart this standalone Streamlit process before running another experiment.")
        st.stop()
    batch_ui.start_approved_batch()
    with st.sidebar:
        provider = st.radio("API provider", ["OpenAI", "Claude"], horizontal=True,
            key="content-api-provider").lower()
        openai_key = st.text_input("OpenAI API key", value=api_key_default("openai"), type="password",
            key="content-openai-api-key")
        claude_key = st.text_input("Claude API key", value=api_key_default("claude"), type="password",
            key="content-claude-api-key")
        keys = {"openai":openai_key, "claude":claude_key}
        api_key = keys[provider]
        workspace_id = None
        workspace_valid = True
        if provider == "claude":
            workspace_id = st.text_input("Claude workspace ID (optional)",
                value=os.getenv("ANTHROPIC_WORKSPACE_ID", ""), key="content-claude-workspace").strip() or None
            st.caption("Leave workspace blank for a workspace-scoped key. Claude Haiku 5.5 is the default; temperature is omitted.")
            if workspace_id and not workspace_id.startswith("wrkspc_"):
                st.error("Claude workspace ID must begin with wrkspc_.")
                workspace_id, workspace_valid = None, False
        st.caption("Only the selected provider receives requests. API keys are never written into run artifacts.")
        catalog_key = "pdf_content_catalog" if provider == "openai" else "pdf_content_claude_catalog"
        if provider == "claude":
            from pdf_content_benchmark import claude_catalog
            catalog_loader, catalog_refresher = claude_catalog.load_catalog, claude_catalog.refresh_catalog
        else:
            catalog_loader, catalog_refresher = load_catalog, refresh_catalog
        catalog = st.session_state.get(catalog_key, catalog_loader())
        refresh_names = st.button(f"Refresh {'Claude' if provider == 'claude' else 'OpenAI'} Models", disabled=not api_key.strip() or not workspace_valid)
        refresh_prices = st.button("Refresh verified pricing and capabilities", disabled=not api_key.strip() or not workspace_valid)
        if refresh_names or refresh_prices:
            client = None
            try:
                client = runner.create_client(api_key, ModelParameters(provider=provider, claude_workspace_id=workspace_id, timeout_seconds=30))
                with st.spinner("Refreshing official model documentation and pricing" if refresh_prices else "Discovering account models"):
                    catalog = catalog_refresher(client, verify_pricing=refresh_prices)
                st.session_state[catalog_key] = catalog
            except Exception as exc:
                st.error(error_message(exc))
            finally:
                if client is not None:
                    client.close()
        for error in catalog.get("errors", []):
            st.warning(error["error"])
        st.caption(f"Catalog refreshed: {catalog.get('refreshed_at') or 'Unavailable'}")
        if catalog.get("discovery_note"):
            st.caption(catalog["discovery_note"])
        input_mode = st.selectbox("Shared input preparation", ["hybrid", "page_images", "native_ocr", "original_pdf"])
        st.caption({"hybrid": "Page images plus native and selective OCR text.", "page_images": "Rendered page images only.",
            "native_ocr": "Native and selective OCR text only; visual completeness requires review.",
            "original_pdf": "Entire original PDF on each page request. API prepares text/images internally. Higher input cost."}[input_mode])
        detail = st.selectbox("Shared image detail", ["high", "low", "auto"])
        dpi = st.number_input("Shared rendering DPI", min_value=72, max_value=600, value=180)
        preparation_workers = st.number_input("Local preparation pages at a time", min_value=1, max_value=10,
            value=DEFAULT_PREPARATION_WORKERS)
        native_priority = st.checkbox("Prefer native PDF text when AI omits wording", value=True)
        crops = st.checkbox("Send shared detail crops", value=True, disabled=input_mode not in {"hybrid", "page_images"})
        crop_dpi = st.number_input("Detail crop DPI", min_value=72, max_value=600, value=300, disabled=not crops)
        crop_limit = st.number_input("Maximum detail crops per page", min_value=0, max_value=24, value=8, disabled=not crops)
        st.caption("Close-ups use the same preparation for every model. Extra image views can increase input cost.")
        visual_policy = st.selectbox("Visual content", ["text_and_chart_tables", "all_content"],
            format_func=lambda policy: {"text_and_chart_tables": "Picture text and chart data tables",
                "all_content": "All content, including pictures and captions"}[policy])
        picture_threshold = st.selectbox("Picture text", ["complete_sentence", "any_readable_text"],
            format_func=lambda value: {"complete_sentence": "Useful text: at least one complete sentence",
                "any_readable_text": "All readable text, including short labels"}[value],
            disabled=visual_policy != "text_and_chart_tables")
        st.caption("Useful picture text excludes logos, short labels and incidental lettering. Scanned document text "
            "and chart data remain included. Picture captions are excluded. Charts use explicitly printed values.")
        fidelity_profile = st.checkbox("Use enhanced source-fidelity instructions (v6)", value=False,
            disabled=visual_policy != "text_and_chart_tables" or picture_threshold == "complete_sentence")
        autonomous_layout = st.checkbox("Let AI resolve routine layout decisions", value=True,
            disabled=visual_policy != "text_and_chart_tables" or picture_threshold != "complete_sentence",
            help="AI chooses serial paragraphs, complete subtitles, quote attributions, table titles and footnotes from source. Genuine unreadable or conflicting content remains unresolved.")
        content_rules = ((5 if autonomous_layout else 4) if visual_policy == "text_and_chart_tables" and picture_threshold == "complete_sentence"
            else 3 if fidelity_profile and visual_policy == "text_and_chart_tables" else 2)
        ocr = st.checkbox("Selective OCR", value=True)
        visual_ocr = st.checkbox("Check text in visual regions", value=True, disabled=not ocr)
        visual_dpi = st.number_input("Visual region OCR DPI", min_value=72, max_value=600, value=400,
            disabled=not ocr or not visual_ocr)
        visual_limit = st.number_input("Maximum visual regions per page", min_value=0, max_value=24, value=12,
            disabled=not ocr or not visual_ocr)
        st.caption("A bounded text check selects pictures for detailed OCR. Scanned pages and compact "
            "visual marks retain their OCR fallback; uncertain detections remain available for review.")
        language = st.text_input("Tesseract OCR language(s)", value="eng")
        tessdata = st.text_input("Optional OCR language-data folder", value="")
        ocr_dpi = st.number_input("OCR DPI", min_value=72, max_value=600, value=200)
        readiness = ocr_preflight(PreparationConfiguration(ocr=ocr, ocr_language=language, ocr_tessdata=tessdata or None))
        if readiness["status"] == "ready":
            st.caption("OCR language data ready. English data is bundled; each run records its hash and actual OCR outcomes.")
        elif ocr:
            st.warning(readiness.get("message", "OCR unavailable; image fallback will be recorded."))
        estimates = st.checkbox("Enable separately labelled chart value estimates", value=False)
        workers = st.number_input("Concurrent model runs", min_value=1, max_value=8, value=3)
        document_workers = st.number_input("Concurrent documents", min_value=1, max_value=200,
            value=200, key="content-document-workers")
        st.caption("Upload up to 200 PDFs. Document workflows share the local preparation and API request limits across the batch.")
        page_workers = st.number_input("Concurrent extraction page requests", min_value=1, max_value=100,
            value=100, key="content-extraction-page-workers")
        st.caption("Up to 100 page requests in flight across model runs and both passes. Each request contains one assigned page. API limits may reduce throughput.")
    if two_mode:
        st.caption("Run one primary model twice independently, compare each page, and verify disputes against "
            "the PDF. Python assembles explicit page selections without rewriting the document.")
        workflow_loader()
    if efficient_mode:
        st.caption("Cost-optimized delivery: Python handles reliable plain-text pages, the selected model extracts complex pages once, "
            "and high-reasoning audits return targeted corrections only for blocking issues. "
            "Redundant image views are omitted only when a retained view covers them at equal or higher resolution. "
            "Shared instructions are cached on supported models. Historical two-pass comparison remains available.")
        workflow_loader(efficient=True)
    uploads = st.file_uploader("Upload PDFs (up to 200 documents)", type=["pdf"], accept_multiple_files=True)
    uploads = uploads or []
    upload = uploads[0] if uploads else None
    if len(uploads) > batch.MAX_DOCUMENTS:
        st.error("Upload at most 200 PDF documents. Remove extra files before running.")
    elif uploads:
        st.caption(f"{len(uploads)} PDF document(s) selected")
    reference_upload = st.file_uploader("Optional human-reviewed reference JSON", type=["json"],
        accept_multiple_files=False, disabled=len(uploads) > 1)
    if len(uploads) > 1:
        st.caption("Batch runs use automatic delivery. A document-specific reference can be used in a single-document run.")
    st.caption("Reference metadata.visual_content_policy must match the selected Visual content scope. "
        "Scoped references also need matching content_rules_version. "
        "References without a visual scope use All content, including pictures and captions.")
    reference = None
    reference_valid = True
    if reference_upload is not None and len(uploads) <= 1:
        try:
            reference = load_reference(reference_upload.getvalue(), reference_upload.name)
            st.caption(f"Reference: {len(reference['reviewed_pages'])} reviewed pages; document hash must match upload.")
        except Exception as exc:
            st.error("Reference error: " + error_message(exc))
            reference_valid = False
    entries, parameters = model_settings(catalog, provider, workspace_id)
    if catalog.get("models") and selected_default_model(provider) not in {entry["model_id"] for entry in catalog["models"]}:
        st.caption(f"Default model {selected_default_model(provider)} is absent from the cached catalog. Refresh models or select an available model explicitly.")
    verifier_entry, verifier_parameters, auto_verify, verification_rounds, verification_workers = None, None, False, 1, 2
    if audited_mode:
        if len(entries) != 1:
            st.warning("This extraction workflow requires exactly one primary model run. Remove additional model runs to continue.")
        verifier_entry, verifier_parameters, auto_verify, verification_rounds, verification_workers = verification_settings(
            catalog, entries[0] if entries else None, efficient=efficient_mode, provider=provider, workspace_id=workspace_id)
        if efficient_mode:
            st.caption("Efficient mode uses one audit round per flagged page. A second extraction is not run automatically. "
                "Only shared developer instructions are cached; unique page and audit payloads are not written to the cache.")
    live_progress_rendered = False
    batch_ui.display_live_batch()
    batch_ui.display_saved_batches()
    run_requested = st.button("Run Content Extraction Benchmark", type="primary",
        disabled=batch_ui.batch_running() or not (workspace_valid and api_key.strip() and 1 <= len(uploads) <= batch.MAX_DOCUMENTS
            and entries and reference_valid and (not audited_mode or (len(entries) == 1 and verifier_entry is not None))))
    if run_requested and len(uploads) > 1:
        try:
            config = PreparationConfiguration(content_rules_version=content_rules, visual_content_policy=visual_policy,
                preparation_workers=int(preparation_workers),
                input_mode=input_mode, image_detail=detail, render_dpi=int(dpi),
                ocr=ocr, ocr_language=language, ocr_dpi=int(ocr_dpi), ocr_tessdata=tessdata or None,
                visual_ocr=ocr and visual_ocr, visual_ocr_dpi=int(visual_dpi), max_visual_regions=int(visual_limit),
                send_detail_crops=crops, detail_dpi=int(crop_dpi), max_detail_crops=int(crop_limit), estimate_chart_values=estimates)
            documents = [{"filename": item.name, "pdf_bytes": item.getvalue()} for item in uploads]
            with st.spinner("Counting PDF pages locally for batch confirmation"):
                plan = batch.make_plan(documents, {"two_pass": two_mode, "entries": entries,
                    **({"workflow_mode": EFFICIENT_MODE, "optimization": OptimizationConfiguration().snapshot()} if efficient_mode else {}),
                    "parameters": {key: value.snapshot() for key, value in parameters.items()},
                    "pdf_configuration": config.snapshot(), "pricing_snapshot": catalog,
                    "native_text_priority": native_priority, "document_workers": int(document_workers),
                    "page_workers": int(page_workers), "verification_workers": verification_workers,
                    "verification_entry": verifier_entry,
                    "verification_parameters": (verifier_parameters or ModelParameters()).snapshot(),
                    "verification_rounds": verification_rounds, "auto_verify": auto_verify})
            st.session_state.pop("content-batch-cost-acknowledgement", None)
            st.session_state.pdf_content_pending_batch = {"plan": plan, "documents": documents, "api_key": api_key}
        except Exception as exc:
            st.error("Batch preparation failed: " + error_message(exc))
    if "pdf_content_pending_batch" in st.session_state:
        batch_ui.confirm_batch_dialog()
    if run_requested and len(uploads) == 1:
        queue = Queue()
        live_progress_rendered = True
        state = RunProgress(["C0001", "C0002"] if two_mode else [entry["case_id"] for entry in entries],
            two_pass=audited_mode, automatic_delivery=audited_mode)
        bar = st.progress(0.0, text=state.bar_label())
        page_tiles = st.empty()
        status_line = st.empty()
        last_render = 0.0

        def render_progress(force=False):
            nonlocal last_render
            now = time.monotonic()
            if not force and now-last_render < .1:
                return
            last_render = now
            bar.progress(state.fraction, text=state.bar_label())
            page_tiles.markdown(state.html(), unsafe_allow_html=True)
            status_line.caption(state.message)
        try:
            config = PreparationConfiguration(content_rules_version=content_rules, visual_content_policy=visual_policy,
                preparation_workers=int(preparation_workers),
                input_mode=input_mode, image_detail=detail, render_dpi=int(dpi),
                ocr=ocr, ocr_language=language, ocr_dpi=int(ocr_dpi), ocr_tessdata=tessdata or None,
                visual_ocr=ocr and visual_ocr, visual_ocr_dpi=int(visual_dpi), max_visual_regions=int(visual_limit),
                send_detail_crops=crops, detail_dpi=int(crop_dpi), max_detail_crops=int(crop_limit), estimate_chart_values=estimates)
            with ThreadPoolExecutor(max_workers=1) as executor:
                if efficient_mode:
                    from pdf_content_benchmark.efficient import run_efficient
                    future = executor.submit(run_efficient, pdf_bytes=upload.getvalue(), filename=upload.name,
                        entry=entries[0], api_key=api_key, parameters=parameters[entries[0]["case_id"]],
                        pdf_configuration=config, reference=reference, pricing_snapshot=catalog,
                        native_text_priority=native_priority, max_workers=int(workers), page_workers=int(page_workers),
                        progress=queue.put, verification_entry=verifier_entry, verification_parameters=verifier_parameters,
                        verification_workers=verification_workers, auto_verify=auto_verify)
                elif two_mode:
                    from pdf_content_benchmark import two_pass
                    future = executor.submit(two_pass.run_two_pass, pdf_bytes=upload.getvalue(), filename=upload.name,
                        acceptance_policy="text_completeness_v1",
                        delivery_policy=delivery.AUTOMATIC,
                        native_text_priority=native_priority,
                        entry=entries[0], api_key=api_key, parameters=parameters[entries[0]["case_id"]],
                        pdf_configuration=config, reference=reference, pricing_snapshot=catalog,
                        max_workers=int(workers), page_workers=int(page_workers), progress=queue.put, verification_entry=verifier_entry,
                        verification_parameters=verifier_parameters, max_verification_rounds=verification_rounds,
                        verification_workers=verification_workers, auto_verify=auto_verify)
                else:
                    future = executor.submit(runner.run_benchmark, pdf_bytes=upload.getvalue(), filename=upload.name,
                        entries=entries, api_key=api_key, parameters=parameters, pdf_configuration=config,
                        reference=reference, pricing_snapshot=catalog, max_workers=int(workers),
                        page_workers=int(page_workers), progress=queue.put)

                def event_update(event):
                    state.update(event)
                while not future.done():
                    try:
                        event_update(queue.get(timeout=0.1))
                    except Empty:
                        pass
                    for _ in range(500):
                        try:
                            event_update(queue.get_nowait())
                        except Empty:
                            break
                    render_progress()
                while not queue.empty():
                    event_update(queue.get_nowait())
                st.session_state.pdf_content_run = future.result()
                state.finish(st.session_state.pdf_content_run)
                render_progress(force=True)
        except Exception as exc:
            state.fail(error_message(exc))
            render_progress(force=True)
            st.error(error_message(exc))
    if "pdf_content_run" in st.session_state:
        progress_update = None
        if not live_progress_rendered:
            progress_update = display_total_progress(RunProgress.from_run(st.session_state.pdf_content_run))
        if "workflow" in st.session_state.pdf_content_run:
            saved_provider = st.session_state.pdf_content_run["workflow"].get("configuration", {}).get("verification_parameters", {}).get("provider", "openai")
            display_workflow(st.session_state.pdf_content_run, keys.get(saved_provider, ""), progress_update=progress_update)
        else:
            display_run(st.session_state.pdf_content_run)


if __name__ == "__main__":
    main()
