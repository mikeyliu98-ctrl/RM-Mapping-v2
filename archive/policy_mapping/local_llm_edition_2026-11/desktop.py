"""Local browser entry point for the portable edition."""

from pathlib import Path

import streamlit as st

from local_LLM_policy_mapping.bootstrap import PROJECT, ROOT
from local_LLM_policy_mapping.desktop_models import ModelManager
from policy_mapping_workflow.local_setup import platform_key


@st.cache_resource
def manager():
    return ModelManager(platform_key())


def file_size(path):
    try:
        return path.stat().st_size
    except OSError:
        return 0


@st.fragment(run_every=1)
def model_controls(service):
    job, active = service.snapshot()
    busy = job["status"] == "running"
    hw = service.hardware
    st.subheader("Detected hardware")
    cpu, ram, graphics = st.columns(3)
    cpu.caption("Processor")
    cpu.write(hw.cpu)
    cpu.caption(f"{hw.cores} cores · {hw.threads} logical processors")
    ram.caption("System memory")
    ram.write(f"{hw.memory_mib / 1024:.1f} GiB" if hw.memory_mib else "Unavailable")
    if hw.available_mib:
        ram.caption(f"{hw.available_mib / 1024:.1f} GiB available when checked")
    graphics.caption("Graphics adapters")
    graphics.write(", ".join(hw.graphics) or "No adapter reported by the operating system")

    if active:
        plan, device = active["plan"], active["device"]
        st.success(f"Qwen3-VL {active['model']} is ready. Open Policy workflow in the sidebar.")
        if device:
            count, total = active["layers"]
            st.write(f"**{device.name}** · {count}/{total} layers offloaded · "
                     f"{device.free_mib / 1024:.1f} / {device.total_mib / 1024:.1f} GiB free at startup")
        else:
            st.write("**CPU inference**")
        st.caption(f"{plan['context']:,}-token context · {plan['cache']} cache · {plan['threads']} CPU inference threads")
        if active["note"]:
            st.warning(active["note"])
        st.caption("To use another model, close the launcher and reopen it. This keeps the model fixed while a workflow is running.")

    st.subheader("Choose a vision model")
    descriptions = {"2B": "Smaller download and lower memory use. Check extraction quality against your representative pages.",
                    "4B": "The model used in the previous local release. Choose it for comparison with earlier runs."}
    model = st.radio("Model", list(service.catalog), horizontal=True, disabled=busy,
                     format_func=lambda key: f"Qwen3-VL {key} · {sum(a['size'] for a in service.catalog[key]) / 1e9:.2f} GB")
    st.caption(descriptions[model])
    mode = st.selectbox("Inference device", ["Automatic · GPU preferred", "CPU"], disabled=busy or active is not None)
    mirror = st.checkbox("Use publisher mirror (4B)", disabled=busy or model != "4B")
    with st.expander("Context size for saved workflows"):
        context = st.selectbox("Context", [None, 16384, 24576, 32768, 65536], disabled=busy or active is not None,
                               format_func=lambda size: f"{size:,} tokens" if size else "Automatic")
        st.caption("To resume a saved workflow, select its original model, inference device and context size.")
    download, start = st.columns(2)
    if download.button("Download model", disabled=busy):
        service.submit(model, start=False, cpu=False, mirror=mirror)
        st.rerun()
    if start.button("Prepare and start model", type="primary", disabled=busy or active is not None):
        service.submit(model, start=True, cpu=(mode == "CPU"), mirror=mirror, context=context)
        st.rerun()
    st.caption("Starting a model verifies its files and prepares Docling and the inference runtime when needed. "
               "Docling runs on the CPU so the policy model can use GPU memory.")

    selected = job["model"] if busy else model
    if busy:
        st.info(job["phase"])
    elif job["status"] == "failed":
        st.error(job["phase"])
    elif job["status"] == "ready" and not active:
        st.success(job["phase"])
    specs = service.catalog[selected]
    total = sum(asset["size"] for asset in specs)
    downloaded = 0
    for asset in specs:
        path = ROOT / "models" / asset["filename"]
        downloaded += min(asset["size"], max(file_size(path), file_size(path.with_name(path.name + ".part"))))
    st.progress(downloaded / total, text=f"Qwen3-VL {selected} files · {downloaded / 1e9:.2f} / {total / 1e9:.2f} GB")


def main():
    st.set_page_config(page_title="FAO Local Policy Mapping", layout="wide")
    service = manager()
    view = st.sidebar.radio("Open", ["Models and hardware", "Policy workflow"])
    if view == "Policy workflow":
        _, active = service.snapshot()
        if active:
            from policy_mapping_workflow.app import main as workflow

            workflow()
        else:
            st.info("Prepare and start a model under Models and hardware first.")
        return
    st.title("FAO Local Policy Mapping")
    st.caption("Choose and prepare a model here, then open Policy workflow. PDF processing and inference run locally.")
    model_controls(service)
    report = PROJECT.parent / "Support" / "Extraction performance.html"
    if not report.is_file():
        report = ROOT / "Extraction performance.html"
    if report.is_file():
        st.download_button("Get extraction timing viewer", report.read_bytes(), file_name=report.name, mime="text/html")


if __name__ == "__main__":
    main()
