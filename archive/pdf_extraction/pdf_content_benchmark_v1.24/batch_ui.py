"""Streamlit batch confirmation, non-blocking monitoring and saved results."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from html import escape
from pathlib import Path
from queue import Empty, Queue

import pandas as pd
import streamlit as st

from . import batch
from .progress_view import RunProgress
from .pricing_display import batch_pricing_tables, cost_label
from .storage import error_message


class BatchProgress:
    def __init__(self, plan):
        config = plan["configuration"]
        cases = ["C0001", "C0002"] if config["two_pass"] else [e["case_id"] for e in config["entries"]]
        has_audit = config["two_pass"] or config.get("workflow_mode") == "efficient-content-v1"
        self.rows, self.states = {}, {}
        self.manifest = None
        for row in plan["documents"]:
            identity = row["document_id"]
            self.rows[identity] = {**row, "status": "failed" if row["preflight_error"] else "queued", "message": row["preflight_error"] or "Queued"}
            self.states[identity] = RunProgress(cases, two_pass=has_audit, automatic_delivery=has_audit)
            self.states[identity].ensure_pages(row["total_pdf_pages"])
            if row["preflight_error"]:
                self.states[identity].fail(row["preflight_error"])

    def finish_document(self, row):
        identity = row["document_id"]
        self.rows[identity] = deepcopy(row)
        state = self.states[identity]
        state.finalized = True
        state.message = row.get("message", row["status"])
        for number, page in state.pages.items():
            result = row.get("page_results", {}).get(str(number))
            if result:
                page.final = result["final"]
                page.message = result["message"]
            else:
                page.final = "delivery_failed"

    def update(self, event):
        phase = event.get("phase")
        if phase in {"batch_started", "batch_finished"}:
            self.manifest = event["batch"]
            for row in self.manifest["documents"]:
                if row["status"] in batch.TERMINAL:
                    self.finish_document(row)
            return
        identity = event.get("document_id")
        if identity not in self.rows:
            return
        if phase == "document_finished":
            self.finish_document(event["result"])
            return
        if phase == "document_started":
            self.rows[identity]["status"] = "running"
        self.rows[identity]["message"] = event.get("message", "")
        self.states[identity].update(event)

    @property
    def fraction(self):
        weights = {identity: len(s.pages) * (1 + len(s.case_ids) + int(s.two_pass)) + 1 for identity, s in self.states.items()}
        return sum(s.fraction * weights[i] for i, s in self.states.items()) / sum(weights.values())

    def label(self):
        finished = sum(r["status"] in batch.TERMINAL for r in self.rows.values())
        failed = sum(r["status"] in {"failed", "completed_with_failures"} for r in self.rows.values())
        return f"Total batch progress · {self.fraction:.0%} · {finished}/{len(self.rows)} documents finished · {failed} with failures"

    def html(self):
        colors = {"queued": ("#f1f5f9", "#64748b"), "running": ("#fef3c7", "#b45309"),
            "completed": ("#dcfce7", "#15803d"), "completed_with_warnings": ("#dcfce7", "#15803d"),
            "completed_with_failures": ("#fee2e2", "#b91c1c"), "failed": ("#fee2e2", "#b91c1c")}
        cells = []
        for identity, row in self.rows.items():
            background, border = colors[row["status"]]
            title = escape(row.get("message", ""), quote=True)
            cells.append(f'<div data-document-id="{identity}" title="{title}" style="background:{background};'
                f'border:1px solid {border};border-radius:7px;padding:8px;font-size:12px;overflow-wrap:anywhere">'
                f'<strong>{identity} · {escape(row["filename"])}</strong><br>{escape(row["status"])}</div>')
        return '<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:6px">' + "".join(cells) + '</div>'


def display_document_progress(state, *, key):
    """Render document-local page grids with explicit filenames and totals."""
    identities = list(state.rows)
    total_pages = sum(len(s.pages) for s in state.states.values())
    st.caption(f"{len(identities)} separate PDFs · {total_pages} pages total. Page numbering restarts in each PDF.")
    if any(s.two_pass for s in state.states.values()):
        st.caption("Automatic delivery is enabled. Audit disagreements are recorded as warnings; no human review is required.")
    if len(identities) > 5:
        identities = st.multiselect("Documents whose page progress to show", identities, default=identities[:5],
            max_selections=10, format_func=lambda i: f"{i} · {state.rows[i]['filename']}", key=key)
    for identity in identities:
        row, pages = state.rows[identity], state.states[identity]
        # Also updates live state objects created before this presentation fix.
        pages.automatic_delivery = pages.two_pass
        with st.expander(f"{identity} · {len(pages.pages)} PDF pages · {row['filename']}", expanded=True):
            st.caption(f"Document status: {row['status']} · {row.get('message', pages.message)}")
            st.progress(pages.fraction, text=pages.bar_label())
            slow = [(n, getattr(p, "audit_request", {})) for n, p in pages.pages.items()
                if p.audit == "running" and (getattr(p, "audit_request", {}).get("elapsed_seconds") or 0) >= 120]
            for number, request in slow:
                st.warning(f"Slow API audit · PDF page {number} · attempt {request.get('attempt') or '?'} · "
                    f"{request.get('elapsed_seconds') or 0:.0f}s elapsed / {request.get('timeout_seconds') or 0:g}s per-attempt timeout. "
                    "Saved extraction remains available if the configured audit attempts fail.")
            st.markdown(f'<div data-document-id="{identity}">{pages.html()}</div>', unsafe_allow_html=True)


def dismiss_confirmation():
    st.session_state.pop("pdf_content_pending_batch", None)


@st.dialog("Confirm potentially costly batch", width="large", dismissible=True, on_dismiss=dismiss_confirmation)
def confirm_batch_dialog():
    payload = st.session_state.get("pdf_content_pending_batch")
    if payload is None:
        return
    plan = payload["plan"]
    preview, config = plan["cost_preview"], plan["configuration"]
    st.warning("This batch can generate substantial API charges. Confirm before any document is sent to the API.")
    st.write(f"**{len(plan['documents'])} documents · {preview['total_pdf_pages']:,} PDF pages · "
        f"up to {config['document_workers']} simultaneous document workflows**")
    st.write(f"Up to **{preview['maximum_request_attempts']:,} API request attempts**, including configured retries "
        "and the maximum audit rounds.")
    output_costs = [row["output_only_scenario_usd"] for row in preview["scenarios"]]
    if all(value is not None for value in output_costs):
        st.write(f"**Output allowance scenario: {cost_label(sum(output_costs))}, plus all input charges.** "
            "This assumes every attempt uses its full output allowance; it is not an expected bill or budget cap.")
    else:
        st.write("**Batch cost scenario unavailable for one or more models.** "
            "Recorded pricing conditions or unverified rates prevent this calculation. "
            "Available verified base rates are shown below; API usage is still billable.")
    tables = batch_pricing_tables(plan)
    st.markdown("**Base token prices · USD per 1 million tokens**")
    st.dataframe(pd.DataFrame(tables["prices"]), hide_index=True, width="stretch",
        column_config={"Model": st.column_config.TextColumn(width="medium")})
    st.markdown("**Batch output allowance**")
    st.caption("Tokens / attempt includes reasoning and transcription output.")
    st.dataframe(pd.DataFrame(tables["workload"]), hide_index=True, width="stretch",
        column_config={"Model / reasoning": st.column_config.TextColumn(width="medium")})
    with st.expander("Pricing dates, sources and conditions"):
        for detail in tables["details"]:
            st.markdown(f"**{detail['model']}**")
            st.caption(f"Pricing status: {detail['status']} · Checked: {detail['checked']}" +
                (" · Cached snapshot" if detail["cached"] else ""))
            if detail["source_url"]:
                st.link_button("Open pricing source", detail["source_url"])
            if detail["conditional"]:
                st.caption("Conditional pricing applies. The table shows standard base rates; "
                    "the batch calculation remains unavailable under these recorded conditions.")
            if detail["scope"]:
                st.caption(detail["scope"])
            if detail["reason"]:
                st.caption(detail["reason"])
        st.caption("Prices come from the saved snapshot. Use ‘Refresh verified pricing and capabilities’ "
            "before opening this dialog to check for updated rates.")
    st.caption(preview["basis"])
    st.caption(f"Shared across the entire batch: {config['pdf_configuration']['preparation_workers']} local preparation workers, "
        f"{config['page_workers']} extraction requests and {config['verification_workers']} audit requests. "
        "API rate limits and local hardware can reduce throughput.")
    if config["pdf_configuration"]["input_mode"] == "original_pdf":
        st.warning("Original-PDF mode sends the entire PDF on every assigned-page request and can greatly increase input charges.")
    invalid = [r for r in plan["documents"] if r["preflight_error"]]
    if invalid:
        st.warning(f"{len(invalid)} invalid PDFs will be recorded as failed; the other documents will continue.")
        st.dataframe(pd.DataFrame(invalid)[["filename", "preflight_error"]], hide_index=True)
    acknowledged = st.checkbox("I understand this batch may be costly and authorize these API requests",
        key="content-batch-cost-acknowledgement")
    left, right = st.columns(2)
    with left:
        if st.button("Confirm and start batch", type="primary", disabled=not acknowledged or not preview["valid_documents"]):
            st.session_state.pdf_content_approved_batch = {**payload, "confirmation": batch.confirm_plan(plan)}
            dismiss_confirmation()
            st.rerun()
    with right:
        if st.button("Cancel batch"):
            dismiss_confirmation()
            st.rerun()


def start_approved_batch():
    payload = st.session_state.pop("pdf_content_approved_batch", None)
    if payload is None:
        return
    current = st.session_state.get("pdf_content_batch_job")
    if current and not current["future"].done():
        st.error("A batch is already running in this session")
        return
    events = Queue()
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="content-batch-owner")
    future = executor.submit(batch.run_batch, documents=payload["documents"], plan=payload["plan"],
        confirmation=payload["confirmation"], api_key=payload["api_key"], progress=events.put)
    # The coordinator owns its child pools. UI reruns cannot resubmit this batch.
    executor.shutdown(wait=False)
    st.session_state.pdf_content_batch_job = {"future": future, "events": events,
        "progress": BatchProgress(payload["plan"]), "reported": False}


def batch_running():
    job = st.session_state.get("pdf_content_batch_job")
    return bool(job and not job["future"].done())


@st.fragment(run_every=.5)
def display_live_batch():
    job = st.session_state.get("pdf_content_batch_job")
    if not job:
        return
    state = job["progress"]
    for _ in range(5000):
        try:
            state.update(job["events"].get_nowait())
        except Empty:
            break
    if job["future"].done() and not job["reported"] and job["events"].empty():
        try:
            st.session_state.pdf_content_batch = job["future"].result()
            state.update({"phase": "batch_finished", "batch": st.session_state.pdf_content_batch})
        except Exception as exc:
            job["error"] = error_message(exc)
            for identity, row in state.rows.items():
                if row["status"] not in batch.TERMINAL:
                    state.finish_document({**row, "status": "failed", "message": job["error"]})
        job["reported"] = True
        st.rerun()
    st.subheader("Document batch")
    if job.get("error"):
        st.error("Batch stopped: " + job["error"])
    st.progress(state.fraction, text=state.label())
    st.markdown(state.html(), unsafe_allow_html=True)
    display_document_progress(state, key="content-batch-live-documents")


def display_saved_batches():
    folders = sorted(batch.BATCHES.glob("*/batch.json"), key=lambda p: p.stat().st_mtime, reverse=True) if batch.BATCHES.exists() else []
    requested = st.query_params.get("batch")
    if requested and not batch_running() and st.session_state.get("pdf_content_loaded_batch_link") != requested:
        chosen = next((p.parent for p in folders if p.parent.name == requested), None)
        if chosen is not None:
            st.session_state.pdf_content_batch = batch.load_batch(chosen)
            st.session_state.pdf_content_loaded_batch_link = requested
    if folders:
        with st.expander("Saved document batches"):
            chosen = st.selectbox("Saved batch", [p.parent for p in folders], format_func=lambda p: p.name)
            if st.button("Load saved batch results", disabled=batch_running()):
                st.session_state.pdf_content_batch = batch.load_batch(chosen)
    manifest = st.session_state.get("pdf_content_batch")
    if manifest is None:
        return
    if not st.session_state.get("pdf_content_batch_job"):
        state = BatchProgress(manifest["plan"])
        state.update({"phase": "batch_started", "batch": manifest})
        with st.expander("Document page progress", expanded=True):
            st.progress(state.fraction, text=state.label())
            display_document_progress(state, key="content-batch-saved-documents")
    with st.expander("Batch results and downloads", expanded=True):
        st.caption(f"{manifest['batch_id']} · {manifest['status']} · {len(manifest['documents'])} documents")
        st.caption("Saved results can be opened without making new API calls. Interrupted batches retain their saved document folders.")
        rows = manifest["documents"]
        st.dataframe(pd.DataFrame([{k: r.get(k) for k in ("document_id", "filename", "status", "total_pdf_pages",
            "duration_seconds", "estimated_cost_usd", "failed_pages", "warning_pages", "run_directory")} for r in rows]),
            hide_index=True, width="stretch")
        if manifest.get("cost"):
            st.json(manifest["cost"], expanded=False)
        choices = [r for r in rows if r.get("run_directory") and r["status"] in batch.TERMINAL]
        if choices:
            identity = st.selectbox("Document result to open", [r["document_id"] for r in choices],
                format_func=lambda i: next(f"{r['document_id']} · {r['filename']}" for r in choices if r["document_id"] == i))
            if st.button("Open document result"):
                row = next(r for r in choices if r["document_id"] == identity)
                try:
                    directory = batch.document_directory(manifest, row)
                    if (directory / "workflow.json").is_file():
                        from .two_pass import load_workflow
                        run = load_workflow(directory)
                    else:
                        import json
                        run = json.loads((directory / "run.json").read_text(encoding="utf-8"))
                    st.session_state.pdf_content_run = run
                except Exception as exc:
                    st.error("Document result unavailable: " + error_message(exc))
        root = Path(manifest["directory"])
        for filename, label, mime in [("batch.json", "Download batch JSON", "application/json"),
                ("batch-summary.xlsx", "Download batch Excel comparison", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")]:
            if (root / filename).is_file():
                st.download_button(label, (root / filename).read_bytes(), filename, mime,
                    key=f"content-batch-download-{manifest['batch_id']}-{filename}")
        if manifest["status"] in batch.TERMINAL:
            if st.button("Build all document results ZIP"):
                with st.spinner("Packaging JSON, Markdown, workbooks and source images"):
                    try:
                        batch.build_bundle(manifest)
                    except Exception as exc:
                        st.error("Batch packaging failed: " + error_message(exc))
            bundle = root / "batch-results.zip"
            if bundle.is_file():
                with bundle.open("rb") as stream:
                    st.download_button("Download all document results ZIP", stream, "batch-results.zip", "application/zip")
