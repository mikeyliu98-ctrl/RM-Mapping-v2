"""Control-plane UI checks without document transmission or API requests."""

from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

import policy_mapping_workflow


APP = Path(__file__).resolve().parents[1] / "app.py"
STAGES = [
    {"id": "pdf", "label": "PDF extraction", "description": "Content only", "requires": []},
    {"id": "import", "label": "Import", "description": "Freeze extracted source", "requires": []},
    {"id": "actions", "label": "Extract actions", "description": "Agent 1", "requires": ["import"]},
    {"id": "targets", "label": "Extract targets", "description": "Agent 2", "requires": ["import"]},
    {"id": "evidence", "label": "Verify evidence", "description": "Agent 5", "requires": ["actions", "targets"]},
    {"id": "mapping", "label": "Match Roadmap", "description": "Agents 3–5", "requires": ["evidence"]},
    {"id": "closure", "label": "Check omissions", "description": "Agent 5", "requires": ["mapping"]},
    {"id": "export", "label": "Export", "description": "Deterministic export", "requires": ["closure"]},
]


@pytest.fixture
def console(tmp_path, monkeypatch):
    from pdf_content_benchmark import catalog, claude_catalog

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("CLAUDE_API_KEY", raising=False)
    monkeypatch.setattr(st, "secrets", {})
    monkeypatch.setattr(catalog, "load_catalog", lambda *args, **kwargs: {"models": []})
    monkeypatch.setattr(claude_catalog, "load_catalog", lambda *args, **kwargs: {"models": []})
    directory = tmp_path / "test-workflow"
    directory.mkdir()
    (directory / "manifest.json").write_text("{}")
    artifact = directory / "logbook.jsonl"
    artifact.write_text('{"event":"source_frozen"}\n')
    source = tmp_path / "assembled.json"
    source.write_text(json.dumps({"pages": [{"pdf_page_number": 1, "printed_page_label": "i", "status": "complete", "blocks": []}]}))
    sources = [{"path": str(source), "filename": "Policy.pdf", "pages": 1, "total_pdf_pages": 1,
        "provider": "openai", "model": "gpt-6-luna", "timestamp": "2026-10-23T12:00:00Z",
        "pdf_sha256": "source-sha", "content_sha256": "content-sha", "warnings": ["Inherited table uncertainty"], "warning_pages": 1}]
    run = {"run_id": "test-workflow", "directory": str(directory), "country": "Ethiopia", "status": "ready",
        "settings": {"agents": {f"agent{number}": {"provider": "openai", "model": "gpt-6-luna", "reasoning_effort": "high" if number == 5 else "low"} for number in range(1, 6)}},
        "documents": sources, "stages": {stage["id"]: {"status": "completed" if stage["id"] in {"pdf", "import"} else "pending", "attempts": []} for stage in STAGES}}
    calls = {"create": [], "pdf_create": [], "confirm": [], "start": [], "stop": [], "active": False}

    def create(source_paths, country, settings):
        calls["create"].append({"source_paths": source_paths, "country": country, "settings": deepcopy(settings)})
        run.update(country=country, settings=deepcopy(settings))
        return directory

    def start(path, **kwargs):
        calls["start"].append({"path": path, **kwargs})
        return "offline-job"

    def create_pdf(documents, country, settings):
        calls["pdf_create"].append({"documents": documents, "country": country, "settings": deepcopy(settings)})
        run.update(input_kind="uploaded_pdfs", country=country, settings=deepcopy(settings))
        for stage in run["stages"].values():
            stage["status"] = "pending"
        return directory

    fake = SimpleNamespace(STAGES=STAGES, create_run=create, create_pdf_run=create_pdf, load_run=lambda path: deepcopy(run),
        list_runs=lambda: [deepcopy(run)], start_run=start,
        request_stop=lambda path: calls["stop"].append(path),
        record_cost_confirmation=lambda path, **kwargs: calls["confirm"].append({"path": path, **kwargs}),
        job_status=lambda path: {"status": "running" if calls["active"] else "idle"},
        log_events=lambda path: [{"timestamp": "2026-10-23T12:00:00Z", "event": "source_frozen", "stage": "import", "document_id": "D0001", "message": "Inputs preserved"}],
        artifact_files=lambda path: [artifact])
    monkeypatch.setattr(policy_mapping_workflow, "controller", fake, raising=False)
    monkeypatch.setattr(policy_mapping_workflow, "importer", SimpleNamespace(discover_sources=lambda root: sources), raising=False)
    return directory, run, sources, calls


def render(console, *, opened=False):
    app = AppTest.from_file(str(APP))
    if opened:
        app.session_state["policy_current_run"] = str(console[0])
    return app.run(timeout=20)


def widget(app, kind, label):
    return next(item for item in getattr(app, kind) if item.label == label)


def test_startup_has_separate_secret_fields_and_no_default_document(console):
    app = render(console)
    assert not app.exception, [item.message for item in app.exception]
    assert app.title[0].value == "FAO Global Roadmap policy workflow"
    assert widget(app, "text_input", "OpenAI API key").value == ""
    assert widget(app, "text_input", "Claude API key").value == ""
    assert not [item for item in app.multiselect if item.label == "Extracted documents"]
    assert widget(app, "button", "Create controlled workflow").disabled
    assert len([item for item in app.selectbox if item.label.startswith("Model · Agent")]) == 5
    assert widget(app, "selectbox", "Reasoning · Agent 5 · Evidence, precision and omission checks").value == "high"
    assert widget(app, "selectbox", "Reasoning · Agent 1 · Policy action extraction").value == "low"
    assert widget(app, "checkbox", "Read tables directly from original PDF images").value is True
    assert widget(app, "selectbox", "Model · Table reader · Original source images").value == "gpt-6-luna"
    assert widget(app, "selectbox", "Reasoning · Table reader · Original source images").value == "high"
    assert widget(app, "radio", "Document input").value == "Upload PDFs"
    assert widget(app, "radio", "PDF extraction engine").value == "Local Qwen + RapidOCR"
    assert not any(item.label.startswith("Model · PDF") for item in app.selectbox)
    assert not any('Rules profile' in item.label for item in app.selectbox)


def test_local_pdf_ui_has_separate_controls_and_hides_cloud_pdf_models(console, monkeypatch):
    upload = SimpleNamespace(name='local.pdf', getvalue=lambda:b'fixture bytes; PDF validation is tested separately')
    monkeypatch.setattr(st,'file_uploader',lambda *args,**kwargs:[upload])
    app = render(console)
    assert not app.exception, [item.message for item in app.exception]
    assert widget(app,'text_input','Local llama.cpp server').value == 'http://127.0.0.1:8080'
    assert widget(app,'number_input','Concurrent PDF extraction pages').value == 1
    assert widget(app,'number_input','Local PDF preparation pages at a time').value == 2
    assert not any(item.label.startswith('Model · PDF extractor') for item in app.selectbox)
    widget(app,'text_input','Country for this workflow').input('Ethiopia').run(timeout=20)
    widget(app,'button','Create controlled workflow').click().run(timeout=20)
    assert not app.exception
    assert console[3]['pdf_create'][0]['settings']['pdf_extraction']['backend'] == 'local'


def test_local_pdf_stage_needs_no_api_authorization_or_cost_popup(console):
    directory,run,_,calls=console
    run.update(input_kind='uploaded_pdfs')
    run['settings']['pdf_extraction']={'backend':'local','local':{'model':'auto'}}
    run['stages']['pdf']['status']='pending'
    app=render(console,opened=True)
    widget(app,'selectbox','Pause after stage').select('pdf').run(timeout=20)
    assert not widget(app,'button','Run all remaining stages').disabled
    widget(app,'button','Run all remaining stages').click().run(timeout=20)
    assert not app.exception,[item.message for item in app.exception]
    assert calls['start'][0]['stop_after']=='pdf'
    assert not calls['confirm']


def test_country_edit_reuses_catalog_and_keeps_upload_controls_visible(console, monkeypatch):
    from policy_mapping_workflow import catalog as workflow_catalog
    loaded = []
    def load(provider):
        loaded.append(provider)
        return {"models": []}
    monkeypatch.setattr(workflow_catalog, 'load_catalog', load)
    app = render(console)
    assert not app.exception
    assert loaded == ['openai']  # Eight model selectors share this one read.
    widget(app, 'text_input', 'Country for this workflow').input('Ethiopia').run(timeout=20)
    assert not app.exception
    assert loaded == ['openai']
    assert widget(app, 'text_input', 'Country for this workflow').value == 'Ethiopia'
    assert widget(app, 'radio', 'Document input').value == 'Upload PDFs'
    assert widget(app, 'button', 'Create controlled workflow')
    assert not console[3]['start'] and not console[3]['pdf_create']


def test_uploaded_pdf_enables_creation_and_explains_required_country(console, monkeypatch):
    upload = SimpleNamespace(name="uploaded-policy.pdf", getvalue=lambda: b"synthetic bytes")
    monkeypatch.setattr(st, "file_uploader", lambda *args, **kwargs: [upload])
    app = render(console)
    assert not app.exception
    assert not widget(app, "button", "Create controlled workflow").disabled
    assert any("Enter the country" in item.value for item in app.info)
    assert any("uploaded-policy.pdf" in item.value for item in app.caption)
    assert not [item for item in app.multiselect if item.label == "Extracted documents"]
    widget(app, "button", "Create controlled workflow").click().run(timeout=20)
    assert any("Enter the country" in item.value for item in app.error)
    assert not console[3]["pdf_create"] and not console[3]["start"]
    widget(app, "text_input", "Country for this workflow").input("Ethiopia")
    widget(app, "button", "Create controlled workflow").click().run(timeout=20)
    assert not app.exception, [item.message for item in app.exception]
    assert console[3]["pdf_create"][0]["country"] == "Ethiopia"
    assert not console[3]["start"]


def test_upload_mode_skips_saved_extraction_discovery(console, monkeypatch):
    import policy_mapping_workflow
    def should_not_discover(*args):
        raise AssertionError("PDF uploads do not depend on saved benchmark results")
    monkeypatch.setattr(policy_mapping_workflow.importer, "discover_sources", should_not_discover)
    app = render(console)
    assert not app.exception
    assert not app.error


def test_start_page_groups_advanced_controls(console):
    app = render(console)
    labels = {item.label for item in app.get("expander")}
    assert {"Model availability and prices", "Advanced model settings",
            "PDF extraction settings", "Rules and execution controls"} <= labels


def test_evidence_progress_uses_small_file_and_keeps_documents_separate(console):
    directory, run, _, calls = console
    attempt = directory/'stages/evidence/attempt-0001'
    progress = attempt/'artifacts/visual-progress.json'
    progress.parent.mkdir(parents=True)
    progress.write_text(json.dumps({'documents': {
        'D001': {'filename': 'First.pdf', 'pages': {'P1': {'pdf_page_number': 1, 'status': 'reused'}}},
        'D002': {'filename': 'Second.pdf', 'pages': {'P1': {'pdf_page_number': 1,
            'status': 'running'}, 'P2': {'pdf_page_number': 2, 'status': 'failed', 'error': '<unsafe>'}}}}}))
    run['stages']['evidence'].update(status='running', attempts=[{'directory': str(attempt)}])
    app = render(console, opened=True)
    assert not app.exception
    assert any('D001 · First.pdf' in item.value for item in app.caption)
    assert any('D002 · Second.pdf' in item.value for item in app.caption)
    html = '\n'.join(item.value for item in app.markdown)
    assert '#bbf7d0' in html and '#fef08a' in html and '#fecaca' in html
    assert '&lt;unsafe&gt;' in html and '<unsafe>' not in html
    assert not calls['start']


def test_stopped_policy_run_explains_limit_and_prepares_locally_without_paid_start(console, monkeypatch):
    directory, run, _, calls = console
    run.update(status='stopped', last_error='Maximum API request count reached.')
    for stage in ('actions', 'targets', 'evidence', 'mapping'):
        run['stages'][stage]['status'] = 'completed'
    recovered = []
    def prepare(path, **kwargs):
        recovered.append((path, kwargs));run['status'] = 'ready';return directory
    monkeypatch.setattr(policy_mapping_workflow.controller, 'create_policy_recovery_run', prepare, raising=False)
    app = render(console, opened=True)
    assert not app.exception
    assert any('Maximum API request count reached' in item.value for item in app.warning)
    widget(app, 'number_input', 'Maximum new API requests for this continuation').set_value(100)
    widget(app, 'number_input', 'Maximum omission passes for this continuation').set_value(6)
    widget(app, 'button', 'Prepare policy continuation').click().run(timeout=20)
    assert not app.exception
    assert recovered == [(directory, {'reuse_completed_analysis': None, 'omission_audit_max_passes': 6, 'max_api_calls': 100})]
    assert not calls['start'] and not calls['confirm']


def test_empty_custom_table_reader_is_explained_before_creation(console, monkeypatch):
    upload = SimpleNamespace(name="synthetic.pdf", getvalue=lambda: b"synthetic bytes")
    monkeypatch.setattr(st, "file_uploader", lambda *args, **kwargs: [upload])
    app = render(console)
    widget(app, "text_input", "Country for this workflow").input("Ethiopia")
    widget(app, "selectbox", "Model · Table reader · Original source images").select("Custom model ID…")
    app.run(timeout=20)
    widget(app, "button", "Create controlled workflow").click().run(timeout=20)
    assert any("model for the Table reader" in item.value for item in app.error)
    assert not console[3]["pdf_create"]


def test_upload_creates_locally_then_cost_dialog_precedes_paid_start(console, monkeypatch):
    directory, _, _, calls = console
    upload = SimpleNamespace(name="synthetic.pdf", getvalue=lambda: b"synthetic UI bytes; controller separately validates real PDFs")
    monkeypatch.setattr(st, "file_uploader", lambda *args, **kwargs: [upload])
    app = render(console)
    widget(app, "radio", "PDF extraction engine").set_value("Cloud models")
    widget(app, "text_input", "Country for this workflow").input("Ethiopia").run(timeout=20)
    widget(app, "button", "Create controlled workflow").click().run(timeout=20)
    assert not app.exception, [item.message for item in app.exception]
    assert calls["pdf_create"][0]["documents"][0]["filename"] == "synthetic.pdf"
    assert calls["pdf_create"][0]["settings"]["pdf_extraction"]["backend"] == "cloud"
    assert calls["pdf_create"][0]["settings"]["pdf_extraction"]["preparation"]["preparation_workers"] == 10
    assert not calls["start"] and not calls["confirm"]
    widget(app, "text_input", "OpenAI API key").input("offline-session-placeholder")
    widget(app, "checkbox", "I authorize API calls using this workflow's saved sources and settings").check()
    app.run(timeout=20)
    widget(app, "selectbox", "Pause after stage").select("pdf").run(timeout=20)
    widget(app, "button", "Run all remaining stages").click().run(timeout=20)
    assert not app.exception, [item.message for item in app.exception]
    assert not calls["start"]
    assert widget(app, "button", "Confirm and run").disabled
    widget(app, "checkbox", "I understand and approve the potential API costs").check().run(timeout=20)
    widget(app, "button", "Confirm and run").click().run(timeout=20)
    assert not app.exception, [item.message for item in app.exception]
    assert calls["confirm"] == [{"path": directory, "stages": None, "stop_after": "pdf"}]
    assert calls["start"][0]["stop_after"] == "pdf"


def test_prepare_another_workflow_clears_saved_run_deep_link(console):
    app = render(console, opened=True)
    app.query_params["run"] = "test-workflow"
    app.run(timeout=20)
    widget(app, "button", "New workflow").click().run(timeout=20)
    assert not app.exception
    assert widget(app, "radio", "Document input").value == "Upload PDFs"
    assert "run" not in app.query_params


def test_creating_workflow_freezes_explicit_source_choice_and_country(console):
    _, _, sources, calls = console
    app = render(console)
    widget(app, "radio", "Document input").set_value("Use saved extraction").run(timeout=20)
    widget(app, "multiselect", "Extracted documents").select(sources[0]["path"])
    widget(app, "text_input", "Country for this workflow").input("Ethiopia")
    app.run(timeout=20)
    assert any("Inherited table uncertainty" in item.value for item in app.markdown)
    assert widget(app, "selectbox", "Actual PDF page to inspect").value == 1
    widget(app, "button", "Create controlled workflow").click().run(timeout=20)
    assert not app.exception, [item.message for item in app.exception]
    assert calls["create"][0]["source_paths"] == [sources[0]["path"]]
    assert calls["create"][0]["country"] == "Ethiopia"
    assert calls["create"][0]["settings"]["table_reader"]["enabled"] is True
    assert calls["create"][0]["settings"]["table_reader"]["model"] == "gpt-6-luna"
    assert "table_reader" not in calls["create"][0]["settings"]["agents"]
    assert "API" not in json.dumps(calls["create"][0]["settings"])
    assert not calls["start"]


def test_run_all_requires_authorization_and_passes_stop_checkpoint(console):
    _, _, _, calls = console
    app = render(console, opened=True)
    assert widget(app, "button", "Run all remaining stages").disabled
    widget(app, "text_input", "OpenAI API key").input("offline-session-key")
    app.run(timeout=20)
    widget(app, "selectbox", "Pause after stage").select("evidence")
    widget(app, "checkbox", "I authorize API calls using this workflow's saved sources and settings").check()
    app.run(timeout=20)
    widget(app, "button", "Run all remaining stages").click().run(timeout=20)
    assert not app.exception, [item.message for item in app.exception]
    assert calls["start"][0]["stages"] is None
    assert calls["start"][0]["stop_after"] == "evidence"
    assert calls["start"][0]["api_keys"]["openai"] == "offline-session-key"


def test_separate_stages_obey_dependencies_and_use_same_controller(console):
    _, _, _, calls = console
    app = render(console, opened=True)
    widget(app, "text_input", "OpenAI API key").input("offline-session-key")
    widget(app, "checkbox", "I authorize API calls using this workflow's saved sources and settings").check()
    app.run(timeout=20)
    assert widget(app, "button", "Run Verify evidence").disabled
    assert not widget(app, "button", "Run Extract actions").disabled
    widget(app, "button", "Run Extract actions").click().run(timeout=20)
    assert calls["start"][0]["stages"] == ["actions"]


def test_running_job_disables_new_work_and_stop_preserves_run(console):
    _, _, _, calls = console
    calls["active"] = True
    app = render(console, opened=True)
    assert not app.exception
    assert widget(app, "button", "Run all remaining stages").disabled
    assert widget(app, "button", "Run Extract actions").disabled
    widget(app, "button", "Stop after current work").click().run(timeout=20)
    assert calls["stop"] == [console[0]]


def test_saved_logbook_and_artifacts_open_without_api_credentials(console):
    app = render(console, opened=True)
    assert not app.exception
    assert not app.get("download_button")
    widget(app, "radio", "Workflow view").set_value("Logbook").run(timeout=20)
    assert "Download full logbook JSONL" in [item.label for item in app.get("download_button")]
    assert any('source_frozen' in item.value for item in app.json)
    widget(app, "radio", "Workflow view").set_value("Files").run(timeout=20)
    assert "Download selected artifact" in [item.label for item in app.get("download_button")]
    assert not console[3]["start"]


@pytest.mark.parametrize("export_status,promoted", [("completed", True), ("stale", False), ("pending", False)])
def test_prominent_downloads_use_only_current_successful_export(console, export_status, promoted):
    directory, run, _, _ = console
    current = directory / "stages/export/attempt-0002"
    artifacts = current / "artifacts"
    artifacts.mkdir(parents=True)
    (current / "output.json").write_text("{}")
    (artifacts / "Policy_Mapping_Ethiopia.xlsx").write_bytes(b"offline-workbook")
    (artifacts / "workflow-delivery.zip").write_bytes(b"offline-delivery")
    (directory / "logbook.xlsx").write_bytes(b"offline-logbook")
    run["stages"]["export"].update(status=export_status, current_attempt=2,
        output_path=str(current / "output.json"))
    app = render(console, opened=True)
    assert not app.exception, [item.message for item in app.exception]
    labels = [item.label for item in app.get("download_button")]
    assert ("Download current analytical workbook" in labels) is promoted
    assert "Download current workflow delivery ZIP" not in labels
    widget(app, "radio", "Workflow view").set_value("Files").run(timeout=20)
    labels = [item.label for item in app.get("download_button")]
    assert ("Download current workflow delivery ZIP" in labels) is promoted
    assert ("Download full Excel logbook" in labels) is promoted
    assert "Download selected artifact" in labels


def test_claude_choice_sets_all_new_agent_defaults(console):
    app = render(console)
    widget(app, "radio", "Default API provider").set_value("Claude").run(timeout=20)
    assert not app.exception
    choices = [item for item in app.selectbox if item.label.startswith("Model · Agent")]
    assert len(choices) == 5
    assert all(item.value == "claude-haiku-5-5" for item in choices)


def test_launcher_opens_healthy_instance_without_new_process(monkeypatch):
    from policy_mapping_workflow import launch
    calls = []
    monkeypatch.setattr(launch, "healthy", lambda: True)
    monkeypatch.setattr(launch.webbrowser, "open", calls.append)
    monkeypatch.setattr(launch.subprocess, "call", lambda *args, **kwargs: pytest.fail("Healthy UI must be reused"))
    assert launch.main() == 0
    assert calls == ["http://localhost:8504/"]


def test_launcher_starts_dedicated_port_and_enables_browser(monkeypatch):
    from policy_mapping_workflow import launch
    calls = []
    monkeypatch.setattr(launch, "healthy", lambda: False)
    monkeypatch.setattr(launch.subprocess, "call", lambda command, **kwargs: calls.append((command, kwargs)) or 0)
    assert launch.main() == 0
    command = calls[0][0]
    assert command[command.index("--server.port") + 1] == "8504"
    assert command[command.index("--server.headless") + 1] == "false"
    assert "policy_mapping_workflow/v1.0/app.py" in command[4]


def test_real_controller_creation_and_saved_logbook_render_without_api(tmp_path, monkeypatch):
    from pdf_content_benchmark import catalog, claude_catalog
    from policy_mapping_workflow import controller, importer
    from policy_mapping_workflow.tests.test_importer_profiles import document, write_source

    monkeypatch.setattr(st, "secrets", {})
    for name in ("OPENAI_API_KEY", "CLAUDE_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(catalog, "load_catalog", lambda *args, **kwargs: {"models": []})
    monkeypatch.setattr(claude_catalog, "load_catalog", lambda *args, **kwargs: {"models": []})
    monkeypatch.setattr(controller, "OUTPUTS", tmp_path / "workflow-outputs")
    source = write_source(tmp_path / "extraction", document())
    discovered = importer.discover_sources(source.parent)
    monkeypatch.setattr(importer, "discover_sources", lambda root: discovered)
    app = AppTest.from_file(str(APP)).run(timeout=20)
    assert not app.exception, [item.message for item in app.exception]
    widget(app, "radio", "Document input").set_value("Use saved extraction").run(timeout=20)
    widget(app, "multiselect", "Extracted documents").select(str(source))
    widget(app, "text_input", "Country for this workflow").input("Ethiopia")
    widget(app, "selectbox", "Reasoning · Agent 1 · Policy action extraction").select("API default")
    app.run(timeout=20)
    widget(app, "button", "Create controlled workflow").click().run(timeout=20)
    assert not app.exception, [item.message for item in app.exception]
    directory = Path(app.session_state["policy_current_run"])
    saved = controller.load_run(directory)
    assert saved["settings"]["profile"] == "audited_v2_7"
    assert saved["settings"]["agents"]["agent1"]["reasoning_effort"] is None
    assert saved["stages"]["import"]["status"] in {"completed", "completed_with_warnings"}
    assert not list(directory.glob("calls/*.json"))
    widget(app, "radio", "Workflow view").set_value("Sources").run(timeout=20)
    assert widget(app, "selectbox", "Frozen actual PDF page").value == 0
    widget(app, "radio", "Workflow view").set_value("Logbook").run(timeout=20)
    assert "Download full logbook JSONL" in [item.label for item in app.get("download_button")]
    assert widget(app, "button", "Run all remaining stages").disabled
    assert all(item["status"] == "pending" for key, item in saved["stages"].items() if key not in {"pdf", "import"})


def test_model_and_pricing_refresh_use_real_workflow_catalog_entrypoint(console, monkeypatch):
    from policy_mapping_workflow import catalog
    calls = []
    monkeypatch.setattr(catalog, "refresh_catalog", lambda provider, key, **kwargs:
        calls.append({"provider": provider, "key_received": key == "offline-key", **kwargs}) or {"models": []})
    app = render(console)
    widget(app, "text_input", "OpenAI API key").input("offline-key")
    app.run(timeout=20)
    widget(app, "button", "Refresh available models").click().run(timeout=20)
    widget(app, "button", "Refresh verified pricing").click().run(timeout=20)
    assert calls == [{"provider": "openai", "key_received": True, "verify_pricing": False},
        {"provider": "openai", "key_received": True, "verify_pricing": True}]


@pytest.mark.parametrize("cached_folder", ["model_extraction_benchmark", "pdf_content_benchmark"])
def test_real_startup_recovers_cached_benchmark_config(cached_folder):
    root = APP.parents[2]
    script = """
from pathlib import Path
import sys
root = Path(sys.argv[1])
sys.path.insert(0, str(root))
sys.path.insert(0, str(root / sys.argv[2]))
import config
import streamlit as st
st.secrets = {}
from streamlit.testing.v1 import AppTest
app = AppTest.from_file(str(root / 'policy_mapping_workflow/app.py')).run(timeout=40)
assert not app.exception, [error.message for error in app.exception]
assert app.title[0].value == 'FAO Global Roadmap policy workflow'
import config
assert Path(config.__file__).resolve() == (root / 'config.py').resolve()
"""
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    for name in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "CLAUDE_API_KEY"):
        env.pop(name, None)
    result = subprocess.run([sys.executable, "-c", script, str(root), cached_folder], cwd=root,
        env=env, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
