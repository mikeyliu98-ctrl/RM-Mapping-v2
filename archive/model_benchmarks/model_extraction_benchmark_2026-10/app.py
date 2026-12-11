"""Standalone Streamlit benchmark. Run on a separate port from production."""

import json
import os
from pathlib import Path
from queue import Empty, Queue
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
# Streamlit prepends this app's folder even when the project root is already
# present. Production imports such as `from config import ...` need root first.
sys.path[:] = [str(ROOT)] + [path for path in sys.path if path != str(ROOT)]

# A failed launch can leave the benchmark config cached under the production
# module's name. Recover on a Streamlit rerun without requiring a server restart.
cached_config = sys.modules.get("config")
cached_config_path = getattr(cached_config, "__file__", None)
if cached_config_path and Path(cached_config_path).resolve() == ROOT / "model_extraction_benchmark" / "config.py":
    sys.modules.pop("config", None)

import altair as alt
import pandas as pd
import pymupdf as fitz
import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

from model_extraction_benchmark.catalog import load_catalog, refresh_catalog, sorted_model_ids, unknown_model
from model_extraction_benchmark.cases import case_identity, case_label
from model_extraction_benchmark.config import REFERENCES, RUNS, ModelParameters, PDFConfiguration
from model_extraction_benchmark.evaluation import REVIEW_STATUSES, load_reference
from model_extraction_benchmark.export import save_exports
from model_extraction_benchmark import runner as benchmark_runner
from model_extraction_benchmark.runner import create_client, run_benchmark, summary_rows
from model_extraction_benchmark.storage import code_snapshot, error_message


def api_key_default():
    if os.getenv("OPENAI_API_KEY"):
        return os.environ["OPENAI_API_KEY"]
    try:
        return str(st.secrets.get("OPENAI_API_KEY", ""))
    except StreamlitSecretNotFoundError:
        return ""


def chart(data, x, y, *, scatter=False):
    selected = data.dropna(subset=[x, y])
    if selected.empty:
        st.caption(f"{y}: unavailable until relevant metrics or verified pricing exist.")
        return
    base = alt.Chart(selected).encode(x=alt.X(x, title=x), y=alt.Y(y, title=y),
        color=alt.Color("Model:N", legend=None), tooltip=["Model", "Status", x, y])
    figure = base.mark_circle(size=140) if scatter else base.mark_bar()
    st.altair_chart(figure, width="stretch")


def select_model_runs(model_ids, entries_by_id):
    """Each row selects a model independently, including repeated model IDs."""
    st.subheader("Model runs")
    if "benchmark_case_rows" not in st.session_state:
        st.session_state.benchmark_case_rows = [uuid.uuid4().hex[:8]]
    if st.button("Add model run", disabled=not model_ids, width="stretch"):
        st.session_state.benchmark_case_rows.append(uuid.uuid4().hex[:8])
    if not model_ids:
        return []
    selected = []
    for index, row_id in enumerate(st.session_state.benchmark_case_rows, 1):
        model_id = st.selectbox(f"Model · Run {index}", model_ids, key=f"model-{row_id}")
        columns = st.columns([2, 1])
        with columns[0]:
            efforts = entries_by_id[model_id].get("reasoning_efforts") or ["none", "minimal", "low", "medium", "high", "xhigh", "max"]
            effort = st.selectbox(f"Reasoning effort · Run {index}", ["API default"] + efforts, key=f"effort-{row_id}")
        with columns[1]:
            if st.button("Remove", key=f"remove-{row_id}", disabled=len(st.session_state.benchmark_case_rows) == 1):
                st.session_state.benchmark_case_rows.remove(row_id)
                st.rerun()
        selected.append({"case_id": f"C{index:04d}", "row_id": row_id, "model_id": model_id,
            "reasoning_effort": None if effort == "API default" else effort})
    st.caption("Add the same model again to compare different reasoning efforts.")
    return selected


def display_run(run):
    st.subheader("Model comparison")
    st.caption(f"Run {run['run_id']} · {run['status']} · {run['document']['filename']}")
    if run.get("errors"):
        for error in run["errors"]:
            st.error(error["message"])
    rows = summary_rows(run)
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    st.caption("Quality scores are automatic reference agreement. Page accuracy uses matched records only. Token totals include all reported attempts; Usage Complete identifies unreported attempts. Costs are estimates in USD.")
    if rows:
        data = pd.DataFrame(rows)
        c1, c2 = st.columns(2)
        with c1:
            chart(data, "Total Cost (USD)", "F1", scatter=True)
            chart(data, "Model", "Time (s)")
            chart(data, "Model", "Cost / Record")
        with c2:
            chart(data, "Total Cost (USD)", "Recall", scatter=True)
            chart(data, "Model", "Total Tokens")
    with st.expander("PDF processing diagnostics"):
        pdf = run.get("pdf_processing", {})
        st.write({"Total PDF pages": pdf.get("total_pdf_pages"), "Pages requiring OCR": pdf.get("ocr_required_pages"),
            "OCR completed": pdf.get("ocr_completed_pages"), "Multi-column pages": pdf.get("multi_column_pages")})
        st.dataframe(pd.DataFrame(pdf.get("pages", [])), hide_index=True, width="stretch")
    if run["models"]:
        by_case = {case_identity(model): model for model in run["models"]}
        selected = st.multiselect("Outputs to compare side by side", list(by_case),
            default=list(by_case)[:2], format_func=lambda value: case_label(by_case[value]), key=f"compare-{run['run_id']}")
        if selected:
            for column, case_id in zip(st.columns(len(selected)), selected):
                model = by_case[case_id]
                with column:
                    st.markdown(f"**{case_label(model)}**")
                    st.caption(f"{model['status']} · {model['duration_seconds']:.1f}s")
                    st.dataframe(pd.DataFrame(model["records"]), hide_index=True, width="stretch", height=430)
        for model in run["models"]:
            with st.expander(f"Full output and review · {case_label(model)}"):
                st.json(model["configuration"], expanded=False)
                st.json(model.get("chunk_outputs", []), expanded=False)
                if model["errors"]:
                    st.dataframe(pd.DataFrame(model["errors"]), hide_index=True, width="stretch")
                reviews = model["evaluation"]["reviews"]
                if reviews:
                    predictions = {r["record_id"]: r for r in model["records"]}
                    references = {r["record_id"]: r for r in (run.get("reference") or {}).get("records", [])}
                    review_rows = []
                    for review in reviews:
                        prediction = predictions.get(review.get("extracted_record_id"), {})
                        reference = references.get(review.get("reference_record_id"), {})
                        review_rows.append({**review,
                            "extracted_description": prediction.get("policy_action", prediction.get("target_description", "")),
                            "extracted_quote": prediction.get("evidence_quote", ""), "extracted_pdf_pages": prediction.get("pdf_page_numbers", []),
                            "reference_description": reference.get("policy_action", reference.get("target_description", "")),
                            "reference_quote": reference.get("evidence_quote", ""), "reference_pdf_pages": reference.get("pdf_page_numbers", [])})
                    edited = st.data_editor(pd.DataFrame(review_rows), hide_index=True, width="stretch",
                        disabled=[k for k in review_rows[0] if k not in {"review_status", "review_notes"}],
                        column_config={"review_status": st.column_config.SelectboxColumn("Human review", options=REVIEW_STATUSES, required=True)},
                        key=f"reviews-{run['run_id']}-{case_identity(model)}")
                    if st.button("Save human review", key=f"save-{run['run_id']}-{case_identity(model)}"):
                        by_id = {row["review_id"]: row for row in edited.to_dict("records")}
                        for review in reviews:
                            saved = by_id[review["review_id"]]
                            review.update({"review_status": saved["review_status"], "review_notes": saved["review_notes"] or ""})
                        save_exports(run)
                        st.success("Review saved to JSON and workbook. Automatic scores are preserved.")
                st.dataframe(pd.DataFrame(model["evaluation"]["field_completeness"]), hide_index=True)
    try:
        workbook_path, json_path = Path(run["directory"]) / "benchmark.xlsx", Path(run["directory"]) / "run.json"
        if not workbook_path.exists():
            workbook_path, json_path = save_exports(run)
        c1, c2 = st.columns(2)
        with c1:
            st.download_button("Download Excel workbook", workbook_path.read_bytes(), file_name=f"{run['run_id']}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        with c2:
            st.download_button("Download benchmark JSON", json_path.read_bytes(), file_name=f"{run['run_id']}.json", mime="application/json")
    except Exception as exc:
        st.error(f"Export failed: {type(exc).__name__}: {exc}. Run JSON remains saved locally.")


def main():
    st.set_page_config(page_title="FAO · Model Extraction Benchmark", page_icon="🔬", layout="wide")
    st.markdown("<style>.stApp{background:#f5f8fb} .block-container{max-width:1550px} [data-testid='stMetric']{background:white;padding:1rem;border-radius:12px}</style>", unsafe_allow_html=True)
    st.title("Model extraction benchmark")
    if getattr(benchmark_runner, "LOADED_CODE_SHA256", None) != code_snapshot()["sha256"]:
        st.error("The benchmark has been updated. Double-click Restart Benchmark.command to load the current pipeline before starting another run. Restarting interrupts active requests and keeps saved files.")
        st.code(str(ROOT / "model_extraction_benchmark" / "Restart Benchmark.command"), language=None)
        st.stop()
    st.write("Compare OpenAI models on the same policy PDF using the production Action and Target extraction SOP.")
    st.caption("This is a separate application. Each benchmark runs Agent 1 and Agent 2 only. Models receive the same prompts, schemas, PDF pages, and preprocessing.")
    with st.sidebar:
        st.subheader("OpenAI account")
        api_key = st.text_input("OpenAI API key", value=api_key_default(), type="password")
        if "benchmark_catalog" not in st.session_state:
            st.session_state.benchmark_catalog = load_catalog()
        if st.button("Refresh OpenAI Models", width="stretch", disabled=not api_key.strip()):
            with st.spinner("Retrieving model names from your OpenAI account…"):
                client = create_client(api_key, ModelParameters(timeout_seconds=30))
                try:
                    st.session_state.benchmark_catalog = refresh_catalog(client)
                except Exception as exc:
                    st.error(f"Refresh failed: {error_message(exc)}")
                finally:
                    client.close()
        catalog = st.session_state.benchmark_catalog
        st.caption(f"Account list refreshed: {catalog.get('refreshed_at') or 'Never'} (UTC)")
        if catalog.get("cached"):
            st.warning("Refresh failed. Showing the last cached account list.")
        if catalog.get("errors"):
            with st.expander(f"Refresh diagnostics ({len(catalog['errors'])})"):
                st.json(catalog["errors"])
        custom = st.text_input("Additional exact API model IDs", help="Comma-separated model IDs, if needed.")
        entries_by_id = {m["model_id"]: m for m in catalog["models"]}
        for item in custom.split(","):
            if item.strip():
                entries_by_id.setdefault(item.strip(), unknown_model(item.strip()))
        model_ids = sorted_model_ids(entries_by_id)
        selected_cases = select_model_runs(model_ids, entries_by_id)
        workers = st.number_input("Concurrent model runs", 1, 8, 3)
        st.caption("Parallel runs share account rate limits. Failed calls and retries are included in diagnostics.")
    with st.expander("Available models", expanded=not bool(model_ids)):
        if not model_ids:
            st.info("Enter an API key and refresh the model list, or enter an exact API model ID in the sidebar.")
        catalog_rows = [{"Model": model_id} for model_id in model_ids]
        if catalog_rows:
            st.dataframe(pd.DataFrame(catalog_rows).astype(str), hide_index=True, width="stretch")
        st.caption("GPT models are ordered by version, highest first. Refresh retrieves model names only.")
    c1, c2 = st.columns([1.2, 1])
    reference = None
    reference_error = False
    pdf_error = False
    with c1:
        pdf = st.file_uploader("Policy document (one PDF)", type=["pdf"])
        country = st.text_input("Country", help="Shared production prompt context for every model.")
        if pdf is not None:
            try:
                with fitz.open(stream=pdf.getvalue(), filetype="pdf") as document:
                    if document.needs_pass:
                        raise ValueError("Upload an unlocked PDF.")
                    st.write(f"**{pdf.name}** · {len(document)} PDF pages · {pdf.size / 1024:.0f} KB")
            except Exception as exc:
                pdf_error = True
                st.error(f"Cannot read PDF: {exc}")
    with c2:
        reference_upload = st.file_uploader("Human-reviewed reference (optional)", type=["json", "csv", "xlsx"])
        local_references = sorted(p for p in REFERENCES.glob("*") if p.suffix.lower() in {".json", ".csv", ".xlsx"}) if REFERENCES.exists() else []
        saved_reference = st.selectbox("Saved reference", [None] + local_references, format_func=lambda p: "No saved reference" if p is None else p.name)
        try:
            if reference_upload:
                reference = load_reference(reference_upload.getvalue(), reference_upload.name)
            elif saved_reference:
                reference = load_reference(saved_reference.read_bytes(), saved_reference.name)
            if reference is not None:
                st.success(f"Reference: {reference['record_count']} reviewed records")
            else:
                st.caption("Without a reference, quality metrics stay unavailable and every extracted record can be reviewed manually.")
        except Exception as exc:
            reference_error = True
            st.error(f"Invalid reference: {exc}")
    parameters = {}
    with st.expander("Reproducibility and processing settings"):
        c1, c2 = st.columns(2)
        with c1:
            enable_ocr = st.checkbox("Selective OCR", value=True)
            ocr_language = st.text_input("Tesseract language(s)", value="eng", help="Installed language codes, e.g. eng+fra. OCR failures retain vision fallback and diagnostics.")
            threshold = st.slider("Reference matching threshold", 0.5, 1.0, 0.82, 0.01)
        with c2:
            output_limit = st.number_input("Maximum output tokens per call", 256, 128000, ModelParameters().max_output_tokens,
                help="Includes reasoning tokens and the final extracted JSON. A response that reaches this limit is unfinished; the pipeline retries smaller page batches where possible.")
            timeout = st.number_input("API timeout (seconds)", 10, 3600, int(ModelParameters().timeout_seconds),
                help="Timeout for each API attempt. High reasoning efforts can take several minutes. A timed-out batch may be retried up to the attempt limit.")
            attempts = st.number_input("Maximum API attempts per batch", 1, 5, 2)
        st.caption("Omitted reasoning and temperature use each model's API default and are recorded explicitly. Set a shared supported effort to control that variable. No parameter is automatically changed after an API error.")
        if timeout < 600 and any(case["reasoning_effort"] in {"xhigh", "max"} for case in selected_cases):
            st.warning("This timeout is below 600 seconds with xhigh/max reasoning. Longer requests may time out and retry; increase the timeout if you want to keep this effort.")
        for case in selected_cases:
            model_id = case["model_id"]
            cols = st.columns([2, 1])
            with cols[0]:
                st.write(f"{model_id} · {case['reasoning_effort'] or 'API default'} · {case['case_id']}")
            with cols[1]:
                temperature_text = st.text_input("Temperature (blank = API default)", key=f"temperature-{case['row_id']}")
            try:
                temperature = float(temperature_text) if temperature_text.strip() else None
                if temperature is not None and not 0 <= temperature <= 2:
                    raise ValueError("Temperature must be between 0 and 2")
                parameters[case["case_id"]] = ModelParameters(reasoning_effort=case["reasoning_effort"],
                    temperature=temperature, max_output_tokens=int(output_limit), timeout_seconds=float(timeout), attempts=int(attempts))
            except ValueError as exc:
                st.error(f"{model_id}: {exc}")
    can_run = pdf is not None and bool(selected_cases) and bool(api_key.strip()) and not pdf_error and not reference_error and len(parameters) == len(selected_cases)
    st.caption("Run Benchmark sends this PDF's text and relevant page images to the selected OpenAI API models and incurs API charges.")
    if st.button("Run Benchmark", type="primary", width="stretch", disabled=not can_run):
        events = Queue()
        labels = {case["case_id"]: f"{case['model_id']} · {case['reasoning_effort'] or 'API default'} · {case['case_id']}" for case in selected_cases}
        placeholders = {}
        issue_placeholders = {}
        failed_attempts = {case["case_id"]: 0 for case in selected_cases}
        for case in selected_cases:
            placeholders[case["case_id"]] = st.empty()
            issue_placeholders[case["case_id"]] = st.empty()
        for case_id, placeholder in placeholders.items():
            placeholder.info(f"{labels[case_id]}: queued")
        # All Streamlit UI operations stay on its script thread.
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(run_benchmark, pdf_bytes=pdf.getvalue(), filename=pdf.name,
                entries=[{**entries_by_id[case["model_id"]], "case_id": case["case_id"]} for case in selected_cases], api_key=api_key, country=country,
                parameters=parameters, pdf_configuration=PDFConfiguration(ocr=enable_ocr, ocr_language=ocr_language),
                reference=reference, match_threshold=threshold, max_workers=int(workers), progress=events.put)
            with st.spinner("Preparing PDF and running extractions. API wait timers update every 5 seconds…"):
                while not future.done() or not events.empty():
                    try:
                        event = events.get(timeout=0.2)
                        placeholder = placeholders[event["case_id"]]
                        message = f"{labels[event['case_id']]}: {event['status']} · {event['message']}"
                        if event["status"] == "failed":
                            placeholder.error(message)
                        elif event["status"] == "partial":
                            placeholder.warning(message)
                        elif event["status"] == "completed":
                            placeholder.success(message)
                        else:
                            placeholder.info(message)
                        if event.get("phase") == "request_failed":
                            case_id = event["case_id"]
                            failed_attempts[case_id] += 1
                            issue_placeholders[case_id].warning(
                                f"{labels[case_id]}: {failed_attempts[case_id]} API attempt(s) failed. Latest: {event['message']}")
                        elif event.get("phase") == "batch_split":
                            issue_placeholders[event["case_id"]].info(f"Recovering: {event['message']}")
                        elif event.get("phase") == "request_succeeded" and failed_attempts[event["case_id"]]:
                            case_id = event["case_id"]
                            issue_placeholders[case_id].info(
                                f"{labels[case_id]}: latest API request completed. {failed_attempts[case_id]} earlier attempt(s) failed; processing continues.")
                        elif event["status"] == "completed" and failed_attempts[event["case_id"]]:
                            case_id = event["case_id"]
                            issue_placeholders[case_id].info(
                                f"{labels[case_id]}: extraction completed; {failed_attempts[case_id]} earlier failed attempt(s) were recovered.")
                    except Empty:
                        pass
                try:
                    st.session_state.benchmark_run = future.result()
                except Exception as exc:
                    st.error(f"Benchmark could not start: {error_message(exc)}")
    with st.expander("Previous benchmark runs"):
        # Keep old and new folder formats together in recent-save order.
        paths = sorted(RUNS.glob("*/run.json"), key=lambda path: path.stat().st_mtime, reverse=True) if RUNS.exists() else []
        chosen = st.selectbox("Saved run", [None] + paths, format_func=lambda p: "Select a run" if p is None else p.parent.name)
        if chosen is not None and st.button("Load saved benchmark"):
            try:
                st.session_state.benchmark_run = json.loads(chosen.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                st.error(f"Cannot load saved run: {exc}")
        if len(paths) >= 2:
            comparison_paths = st.multiselect("Compare previous experiments", paths, format_func=lambda p: p.parent.name)
            if comparison_paths:
                historical = []
                for path in comparison_paths:
                    try:
                        old = json.loads(path.read_text(encoding="utf-8"))
                        historical.extend({"Run ID": old["run_id"], "Document": old["document"]["filename"], **r} for r in summary_rows(old))
                    except (OSError, ValueError, KeyError) as exc:
                        st.warning(f"Cannot read {path.parent.name}: {exc}")
                st.dataframe(pd.DataFrame(historical), hide_index=True, width="stretch")
    if "benchmark_run" in st.session_state:
        display_run(st.session_state.benchmark_run)


if __name__ == "__main__":
    main()
