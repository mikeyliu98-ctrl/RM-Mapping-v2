"""Streamlit interface for the document-isolated FAO policy-mapping tool."""

from __future__ import annotations

import base64
import os
from pathlib import Path
import tempfile

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

from artifacts import create_export_artifacts
from corpus_repository import CountryCorpusRepository
from incremental_diff import apply_incremental_counts
from config import (
    AgentModelConfiguration,
    ALLOWED_UPLOAD_EXTENSIONS,
    DOCUMENT_EXTRACTION_WORKERS,
    MAX_UPLOAD_MB,
    MODEL_OPTIONS,
    OUTPUT_DIRECTORY,
    REASONING_OPTIONS,
)
from orchestrator import FiveAgentPolicyMappingPipeline


st.set_page_config(
    page_title="FAO Global Roadmap Policy Mapping Tool",
    page_icon="🌍",
    layout="wide",
    initial_sidebar_state="expanded",
)


def get_secret_or_environment(name: str, default: str = "") -> str:
    environment_value = os.getenv(name, "").strip()
    if environment_value:
        return environment_value
    try:
        return str(st.secrets[name]).strip()
    except (KeyError, StreamlitSecretNotFoundError):
        return default


def image_data_uri(path: Path) -> str:
    if not path.exists():
        return ""
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def inject_css() -> None:
    st.markdown(
        """
        <style>
        :root {
            color-scheme: light only;
            --fao-blue: #0b6fa4;
            --fao-deep: #074f75;
            --ink: #102033;
            --muted: #607286;
            --line: rgba(16, 32, 51, 0.11);
        }
        html, body, [data-testid="stAppViewContainer"] {
            color-scheme: light only !important;
            background-color: #f4f7fa !important;
            color: var(--ink) !important;
        }
        .stApp {
            background: radial-gradient(circle at 4% 0%, rgba(62,173,215,.10), transparent 28%),
                        linear-gradient(180deg,#f8fbfd 0%,#f4f7fa 100%);
            color: var(--ink);
        }
        [data-testid="stHeader"] { background: transparent !important; box-shadow: none !important; }
        [data-testid="stToolbar"], [data-testid="stAppToolbar"] { background: transparent !important; }
        #MainMenu,
        [data-testid="stMainMenu"],
        [data-testid="stMainMenuButton"],
        button[aria-label="Main menu"],
        button[aria-label="Open menu"],
        button[aria-label="App menu"],
        button[title="View app menu"] { display: none !important; }
        [data-testid="stDecoration"], [data-testid="stStatusWidget"] { display: none !important; }
        footer { visibility: hidden !important; }
        [data-testid="stSidebarCollapseButton"], [data-testid="stSidebarCollapsedControl"] {
            display: flex !important; visibility: visible !important; opacity: 1 !important;
        }
        [data-testid="stSidebar"] {
            background: linear-gradient(180deg,#f7fbfd 0%,#eef5f8 100%);
            border-right: 1px solid var(--line);
        }
        .block-container { max-width: 1320px; padding-top: 1.2rem; padding-bottom: 2.5rem; }
        .roadmap-hero {
            min-height: 420px; display: flex; align-items: center; box-sizing: border-box;
            border: 1px solid var(--line); border-radius: 28px;
            padding: clamp(2rem,4vw,4rem); margin-bottom: 1.8rem; overflow: hidden;
            box-shadow: 0 18px 48px rgba(16,32,51,.10); background-color: white;
            background-repeat: no-repeat; background-position: right 2rem center; background-size: auto 92%;
        }
        .roadmap-copy { position: relative; z-index: 2; max-width: 62%; }
        .roadmap-eyebrow {
            display: inline-flex; border: 1px solid rgba(11,111,164,.24); border-radius: 999px;
            padding: .58rem 1.05rem; margin-bottom: 1.1rem; background: rgba(255,255,255,.9);
            color: var(--fao-deep); font-weight: 800; letter-spacing: .11em;
        }
        .roadmap-title {
            margin: 0; color: var(--ink); font-family: Arial, Helvetica, sans-serif;
            font-size: clamp(3rem,5.8vw,6rem); font-weight: 800; line-height: .96; letter-spacing: -.04em;
        }
        .roadmap-description { max-width: 760px; margin: 1.1rem 0 0; color: #42566b; line-height: 1.68; }
        .section-heading { color: var(--ink); font-size: 1.45rem; font-weight: 750; margin: .35rem 0 .15rem; }
        .section-description { color: var(--muted); margin: 0 0 1rem; }
        .stButton > button {
            min-height: 3.15rem; border: 0; border-radius: 14px;
            background: linear-gradient(90deg,var(--fao-deep),var(--fao-blue));
            color: white; font-weight: 750; box-shadow: 0 10px 24px rgba(11,111,164,.22);
        }
        div[data-testid="stFileUploader"] section { border-radius: 17px; background: rgba(255,255,255,.76); }
        .custom-footer {
            display: block !important; visibility: visible !important; margin-top: 2.5rem;
            padding: 1.25rem 0 .75rem; border-top: 1px solid var(--line);
            color: #6b7c8f; font-size: .82rem; text-align: center;
        }
        @media (max-width: 900px) {
            .roadmap-hero { min-height: 520px; align-items: flex-start; background-position: right bottom; background-size: auto 62%; }
            .roadmap-copy { max-width: 100%; }
        }
        @media (max-width: 640px) {
            .roadmap-hero { min-height: 590px; padding: 1.6rem; background-position: center bottom; background-size: auto 46%; }
            .roadmap-title { font-size: 3rem; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _model_selector(label: str, *, key: str, default: str) -> str:
    custom_label = "Custom model ID…"
    options = [*MODEL_OPTIONS, custom_label]
    selected = st.selectbox(
        label,
        options,
        index=options.index(default) if default in options else len(options) - 1,
        key=f"{key}_preset",
    )
    if selected != custom_label:
        return selected
    return st.text_input(
        f"{label} — custom ID",
        value="" if default in MODEL_OPTIONS else default,
        placeholder="For example: gpt-5.6-terra",
        key=f"{key}_custom",
    ).strip() or default


def agent_configuration() -> AgentModelConfiguration:
    st.markdown("### Models for this run")
    st.caption("Choose one account-enabled OpenAI Responses API model for each agent.")
    defaults = AgentModelConfiguration()
    models = {
        "agent_1_model": _model_selector(
            "Agent 1 · Action extraction",
            key="agent_1",
            default=defaults.agent_1_model,
        ),
        "agent_2_model": _model_selector(
            "Agent 2 · Target extraction",
            key="agent_2",
            default=defaults.agent_2_model,
        ),
        "agent_3_model": _model_selector(
            "Agent 3 · Action matching",
            key="agent_3",
            default=defaults.agent_3_model,
        ),
        "agent_4_model": _model_selector(
            "Agent 4 · Target matching",
            key="agent_4",
            default=defaults.agent_4_model,
        ),
        "agent_5_model": _model_selector(
            "Agent 5 · Validation + omission",
            key="agent_5",
            default=defaults.agent_5_model,
        ),
    }
    with st.expander("Reasoning effort", expanded=False):
        reasoning = {}
        for number, default in (
            (1, defaults.agent_1_reasoning),
            (2, defaults.agent_2_reasoning),
            (3, defaults.agent_3_reasoning),
            (4, defaults.agent_4_reasoning),
            (5, defaults.agent_5_reasoning),
        ):
            reasoning[f"agent_{number}_reasoning"] = st.selectbox(
                f"Agent {number}",
                REASONING_OPTIONS,
                index=REASONING_OPTIONS.index(default),
                key=f"agent_{number}_reasoning",
            )
    st.caption(f"Up to {DOCUMENT_EXTRACTION_WORKERS} documents process concurrently.")
    return AgentModelConfiguration(**models, **reasoning)


inject_css()
configured_key = get_secret_or_environment("OPENAI_API_KEY")
logo_path = Path(__file__).resolve().parent / "assets" / "fao_global_roadmap_logo.png"
logo_uri = image_data_uri(logo_path)

with st.sidebar:
    st.markdown("## API settings")
    if configured_key:
        key_choice = st.radio("API key source", ["Use application key", "Use my own key"])
    else:
        key_choice = "Use my own key"
        st.info("No application API key is configured. Enter one for this session.")
    if key_choice == "Use my own key":
        api_key = st.text_input("OpenAI API key", type="password").strip()
    else:
        api_key = configured_key
    st.divider()
    model_configuration = agent_configuration()
    st.divider()
    st.caption(
        "Rules v2.6 · Methodology v2.1 · Each document stays in its own sandbox and model context."
    )

if logo_uri:
    hero_background = (
        "linear-gradient(90deg,rgba(255,255,255,.99) 0%,rgba(255,255,255,.97) 42%,"
        "rgba(255,255,255,.52) 66%,rgba(255,255,255,.08) 100%),"
        f'url("{logo_uri}")'
    )
else:
    hero_background = "linear-gradient(135deg,#fff,#e8f6fb)"

st.markdown(
    f"""
<section class="roadmap-hero" style='background-image:{hero_background};'>
  <div class="roadmap-copy">
    <div class="roadmap-eyebrow">FAO GLOBAL ROADMAP</div>
    <h1 class="roadmap-title">Policy Mapping Tool</h1>
    <p class="roadmap-description">
      Five specialized agents, independently proven full-page coverage, strict
      Roadmap matching, adversarial omission challenges, controlled terminology,
      and reconciled two-sheet Excel delivery.
    </p>
  </div>
</section>
    """,
    unsafe_allow_html=True,
)

st.markdown('<p class="section-heading">Map policy documents</p>', unsafe_allow_html=True)
st.markdown(
    '<p class="section-description">Every uploaded file is locked into the corpus manifest before extraction.</p>',
    unsafe_allow_html=True,
)
country = st.text_input("Country", placeholder="For example: Brazil")
allowed_types = [extension.lstrip(".") for extension in sorted(ALLOWED_UPLOAD_EXTENSIONS)]
uploads = st.file_uploader(
    "Upload official policy documents",
    type=allowed_types,
    accept_multiple_files=True,
)
st.caption("Every upload is converted to an authoritative paginated PDF before mapping; unreadable material remains visible in the audit.")
fresh_corpus = st.checkbox(
    "Start a fresh country corpus instead of adding these files to the latest corpus",
    value=False,
    help=(
        "Leave unchecked for an automatic update: all earlier stored sources for this country "
        "are reconstructed and reconciled with the new uploads."
    ),
)
run_mapping = st.button("Run policy mapping", type="primary", use_container_width=True)

if run_mapping:
    if not api_key:
        st.error("Enter an OpenAI API key or configure OPENAI_API_KEY.")
        st.stop()
    if not country.strip():
        st.error("Enter the country name.")
        st.stop()
    if not uploads:
        st.error("Upload at least one policy document.")
        st.stop()

    progress_bar = st.progress(0)
    status = st.empty()

    def update_progress(message: str, fraction: float) -> None:
        status.info(message)
        progress_bar.progress(int(min(max(fraction, 0.0), 1.0) * 100))

    try:
        with tempfile.TemporaryDirectory(prefix="policy-mapping-input-") as temporary:
            policy_paths: list[Path] = []
            for index, upload in enumerate(uploads, start=1):
                filename = Path(upload.name).name
                suffix = Path(filename).suffix.lower()
                if suffix not in ALLOWED_UPLOAD_EXTENSIONS:
                    raise ValueError(f"Unsupported file type: {filename}")
                upload_bytes = bytes(upload.getbuffer())
                if len(upload_bytes) > MAX_UPLOAD_MB * 1024 * 1024:
                    raise ValueError(
                        f"{filename} exceeds the {MAX_UPLOAD_MB} MB per-file limit."
                    )
                document_dir = Path(temporary) / f"document_{index:04d}"
                document_dir.mkdir(parents=True, exist_ok=False)
                destination = document_dir / filename
                destination.write_bytes(upload_bytes)
                policy_paths.append(destination)

            registration = CountryCorpusRepository().register(
                country=country.strip(),
                new_paths=policy_paths,
                fresh_corpus=fresh_corpus,
            )
            pipeline = FiveAgentPolicyMappingPipeline(
                api_key=api_key,
                model_configuration=model_configuration,
            )
            result = pipeline.process_documents(
                policy_files=registration.corpus_paths,
                country=country.strip(),
                progress=update_progress,
            )
            apply_incremental_counts(result, registration.previous_workbook)
            artifacts = create_export_artifacts(result, output_directory=OUTPUT_DIRECTORY)

        progress_bar.progress(100)
        if result.audit_report.complete_export:
            status.success("Policy mapping completed and passed all corpus-reconciliation gates.")
        else:
            status.warning("A partial mapping was generated. Review the audit log before use.")
            st.warning(result.audit_report.partial_reason)

        first, second, third = st.columns(3)
        first.metric("Policy documents", result.audit_report.n_corpus)
        second.metric("Policy Actions", len(result.policy_actions))
        third.metric("Policy Targets", len(result.policy_targets))

        actions_tab, targets_tab, coverage_tab = st.tabs(
            ["Policy Actions", "Policy Targets", "Document coverage"]
        )
        with actions_tab:
            if result.policy_actions:
                st.dataframe(
                    [row.model_dump(mode="json") for row in result.policy_actions],
                    use_container_width=True,
                    hide_index=True,
                )
            else:
                st.info("No Policy Actions passed all gates.")
        with targets_tab:
            if result.policy_targets:
                st.dataframe(
                    [row.model_dump(mode="json") for row in result.policy_targets],
                    use_container_width=True,
                    hide_index=True,
                )
            else:
                st.info("No Policy Targets passed all gates.")
        with coverage_tab:
            st.dataframe(
                [row.model_dump(mode="json") for row in result.audit_report.coverage],
                use_container_width=True,
                hide_index=True,
            )

        left, middle, right = st.columns(3)
        with left:
            st.download_button(
                "Download validated Excel workbook",
                data=artifacts.workbook_bytes,
                file_name=artifacts.workbook_filename,
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True,
            )
        with right:
            st.download_button(
                "Download complete delivery package",
                data=artifacts.package_bytes,
                file_name=artifacts.package_filename,
                mime="application/zip",
                use_container_width=True,
            )
        with middle:
            st.download_button(
                "Download system audit log",
                data=artifacts.system_log_bytes,
                file_name=artifacts.system_log_filename,
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True,
            )
    except Exception as exc:
        progress_bar.empty()
        status.error("Policy mapping failed.")
        st.exception(exc)

st.markdown(
    """
<div class="custom-footer">
© 2026 <strong>Food and Agriculture Organization of the United Nations</strong>. All rights reserved.
</div>
    """,
    unsafe_allow_html=True,
)
