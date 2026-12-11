from pathlib import Path
import importlib.util
import subprocess
import sys
import pytest
from types import SimpleNamespace

from policy_mapping_v2.app import launch


def test_repeat_links_use_web_routes_and_read_live_stage_updates(tmp_path):
    from urllib.parse import parse_qs,urlsplit
    from policy_mapping_v2.workflow import controller
    from policy_mapping_v2.app.console import repeated_test_row
    from policy_mapping_v2.workflow.storage import atomic_record
    child=tmp_path/'2026-11-23_test+model'
    manifest={'status':'running','stages':{s['id']:{'status':'pending'}for s in controller.STAGES}}
    manifest['stages']['actions']['status']='running'
    manifest['stages']['targets']['status']='running'
    atomic_record(child/'manifest.md',manifest)
    item={'number':1,'status':'running','directory':str(child)}
    label,url=repeated_test_row(item)
    assert url.startswith('?run=')and str(tmp_path)not in url
    assert parse_qs(urlsplit(url).query)['run']==[child.name]
    assert 'Stage 3 · Policy Actions · Agent 1 · Running'in label
    assert 'Stage 4 · Policy Targets · Agent 2 · Running'in label
    manifest['stages']['actions']['status']=manifest['stages']['targets']['status']='completed'
    manifest['stages']['mapping']['status']='running'
    atomic_record(child/'manifest.md',manifest)
    label,_=repeated_test_row(item)
    assert 'Stage 6'in label and 'Running'in label and 'Stage 3'not in label


def test_repeat_status_keeps_root_failure_visible_and_handles_queued_rows(tmp_path):
    from policy_mapping_v2.workflow import controller
    from policy_mapping_v2.app.console import repeated_test_row
    from policy_mapping_v2.workflow.storage import atomic_record
    assert repeated_test_row({'number':2,'status':'preparing'})==('Test 2 · Preparing',None)
    item={'number':2,'status':'queued','directory':str(tmp_path)}
    assert repeated_test_row(item)[0]=='Test 2 · Queued'
    stages={s['id']:{'status':'completed'}for s in controller.STAGES}
    stages['evidence']['status']='failed';stages['mapping']['status']='blocked'
    atomic_record(tmp_path/'manifest.md',{'status':'failed','stages':stages})
    item['status']='failed'
    label,_=repeated_test_row(item)
    assert 'Stage 5'in label and 'Failed'in label and 'Stage 8'not in label


def test_repeat_panel_renders_web_links_and_latest_stage_without_worker_calls(tmp_path,monkeypatch):
    from streamlit.testing.v1 import AppTest
    from policy_mapping_v2.workflow import controller
    from policy_mapping_v2.workflow.storage import atomic_record
    child=tmp_path/'test+model';experiment=tmp_path/'series'
    manifest={'status':'running','stages':{s['id']:{'status':'pending'}for s in controller.STAGES}}
    manifest['stages']['closure']['status']='running'
    atomic_record(child/'manifest.md',manifest)
    atomic_record(experiment/'experiment.md',{'status':'running','execution_mode':'parallel','count':2,'runs':[
        {'number':1,'status':'running','directory':str(child)}, {'number':2,'status':'preparing'}]})
    monkeypatch.setattr(controller,'load_run',lambda *a,**k:pytest.fail('Status display must not recover workers'))
    script=('from policy_mapping_v2.app.console import repeated_test_status\n'
        f'repeated_test_status({str(experiment)!r})')
    app=AppTest.from_string(script).run(timeout=30)
    assert not app.exception
    text='\n'.join(widget.value for widget in app.markdown)
    assert '?run=test%2Bmodel'in text and 'Test 1 · Stage 7'in text and 'Agent 5 · Running'in text
    assert 'Test 2 · Preparing'in text and str(tmp_path)not in text
    # Simulate a worker completing its next stage; the next UI tick reads it.
    manifest['stages']['closure']['status']='completed';manifest['stages']['export']['status']='running'
    atomic_record(child/'manifest.md',manifest)
    app.run(timeout=30)
    assert not app.exception
    assert any('Stage 8'in widget.value and 'Running'in widget.value for widget in app.markdown)


def test_v2_uses_own_port_app_and_process_environment(monkeypatch):
    calls=[]
    from policy_mapping_v2.local_llm import local_setup
    monkeypatch.setattr(local_setup,'main',lambda argv:0)
    monkeypatch.setattr(launch,'healthy',lambda:False)
    monkeypatch.setattr(launch.subprocess,'call',lambda command,**kwargs:calls.append((command,kwargs)) or 0)
    assert launch.main()==0
    command,kwargs=calls[0]
    assert command[command.index('--server.port')+1]=='8505'
    assert command[4].endswith('app/console.py')


def test_v2_console_upload_and_saved_extraction(monkeypatch):
    import streamlit as st
    from streamlit.testing.v1 import AppTest
    from policy_mapping_v2.workflow import controller
    monkeypatch.setattr(st,'secrets',{})
    history_reads = []
    monkeypatch.setattr(controller, 'list_runs', lambda: history_reads.append(True) or [])
    for name in ('OPENAI_API_KEY','ANTHROPIC_API_KEY','CLAUDE_API_KEY'):
        monkeypatch.delenv(name,raising=False)
    app=AppTest.from_file(str(Path(__file__).parents[1]/'app/console.py')).run(timeout=40)
    assert not app.exception,[error.message for error in app.exception]
    assert 'v2.0' in app.title[0].value
    assert next(w for w in app.checkbox if w.label=='Organize Docling prose with a local LLM').value is False
    assert not any(w.label=='Local llama.cpp server' for w in app.text_input)
    assert not any(w.label=='Enable local model thinking' for w in app.checkbox)
    assert not any(w.label=='PDF extraction engine' for w in app.radio)
    next(w for w in app.checkbox if w.label=='Organize Docling prose with a local LLM').set_value(True).run(timeout=40)
    assert not app.exception,[error.message for error in app.exception]
    assert any(w.label=='Local llama.cpp server' for w in app.text_input)
    next(w for w in app.radio if w.label=='Document input').set_value('Use saved Stage 1').run(timeout=40)
    assert not app.exception,[error.message for error in app.exception]
    assert not history_reads
    next(w for w in app.radio if w.label=='Workspace').set_value('Saved workflows').run(timeout=40)
    assert not app.exception and history_reads == [True]
    assert not any(w.label == 'Document input' for w in app.radio)


def test_console_can_pause_after_stage_two_without_running_policy_agents(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest
    from policy_mapping_v2.workflow import controller
    from policy_mapping_v2.workflow.storage import atomic_record
    document={'source_id':'D001','filename':'fixture.pdf','total_pdf_pages':1}
    run={'run_id':tmp_path.name,'status':'created','documents':[document],'input_kind':'uploaded_pdfs',
         'settings':controller.normalize_settings(),
         'stages':{stage['id']:{'status':'pending','attempts':[]} for stage in controller.STAGES}}
    atomic_record(tmp_path/'manifest.md',run)
    monkeypatch.setattr(controller,'load_run',lambda _:run)
    monkeypatch.setattr(controller,'job_status',lambda *a,**k:{'status':'idle','running':False})
    calls=[]
    import policy_mapping_v2.app.console as console
    monkeypatch.setattr(console,'start_from_console',lambda *a,**k:calls.append(k))
    script=('from pathlib import Path\nfrom policy_mapping_v2.app.console import workflow_console\n'
            f'workflow_console(Path({str(tmp_path)!r}), {{}})')
    app=AppTest.from_string(script).run(timeout=30)
    assert not app.exception
    select=next(widget for widget in app.selectbox if widget.label=='Pause after stage')
    assert controller.STAGES[1]['label'] in select.options
    select.set_value('import').run(timeout=30)
    assert not app.exception
    button=next(widget for widget in app.button if widget.label=='Run to selected stage')
    assert not button.disabled
    button.click().run(timeout=30)
    assert calls==[{'stop_after':'import'}]


def test_console_uses_one_launch_button_for_an_individual_stage(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest
    from policy_mapping_v2.app import console as app
    from policy_mapping_v2.workflow import controller

    run = {'settings': controller.normalize_settings(), 'stages': {
        stage['id']: {'status': 'pending' if stage['id'] in {'closure', 'export'} else 'completed'}
        for stage in controller.STAGES}}
    calls = []
    monkeypatch.setattr(app, 'start_from_console', lambda *args, **options: calls.append(options))
    ui = AppTest.from_string(
        'from pathlib import Path\nfrom policy_mapping_v2.app.console import run_controls\n'
        f'run_controls(Path({str(tmp_path)!r}), {{"openai":"offline"}}, {run!r}, active=False)'
    ).run(timeout=30)
    next(w for w in ui.radio if w.label == 'Run mode').set_value('Single stage').run(timeout=30)
    next(w for w in ui.selectbox if w.label == 'Stage to run').set_value('mapping').run(timeout=30)
    assert not ui.exception
    assert [w.label for w in ui.button] == ['Rerun selected stage']
    assert ui.button[0].disabled
    next(w for w in ui.checkbox if w.label == 'I authorize API calls for the selected work').check().run(timeout=30)
    ui.button[0].click().run(timeout=30)
    assert calls == [{'stages': ['mapping'], 'stop_after': None}]


def test_optional_paid_pdf_repair_is_detected_before_launch():
    from policy_mapping_v2.app import console as app
    from policy_mapping_v2.workflow import controller

    run = {'input_kind': 'uploaded_pdfs', 'settings': controller.normalize_settings()}
    assert app.pdf_cost_confirmation_needed(run, ['pdf', 'import'], set(), {'openai': 'offline'})
    assert not app.pdf_cost_confirmation_needed(run, ['pdf', 'import'], set(), {})
    assert not app.pdf_cost_confirmation_needed(run, ['mapping'], {'openai'}, {'openai': 'offline'})


def test_only_live_progress_schedules_refresh(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest
    from streamlit.testing.v1.local_script_runner import LocalScriptRunner
    from policy_mapping_v2.workflow import controller
    from policy_mapping_v2.workflow.stage_progress import StageProgress
    from policy_mapping_v2.workflow.storage import atomic_record, utc_now

    document = {"source_id": "D001", "filename": "fixture.pdf", "total_pdf_pages": 1,
                "units": [{"unit_id": "D001-P00001", "page_number": 1}]}
    manifest = {"run_id": tmp_path.name, "status": "running", "documents": [document],
                "settings": {}, "stages": {stage["id"]: {"status": "pending"} for stage in controller.STAGES}}
    manifest["stages"]["mapping"]["status"] = "running"
    atomic_record(tmp_path / "manifest.md", manifest)
    progress = StageProgress(tmp_path, [document], controller.STAGES)
    progress.begin("mapping")
    progress.request_started("mapping", "D001", ["D001-P00001"], "live")
    for call_id in ("live", "stale"):
        atomic_record(tmp_path / "calls" / f"{call_id}.md",
            {"call_id": call_id, "status": "running", "started_at": utc_now()})
    monkeypatch.setattr(controller, "load_run", lambda directory: manifest)
    captured = []
    forward = LocalScriptRunner.forward_msgs

    def record(runner):
        messages = forward(runner)
        captured[:] = messages
        return messages

    monkeypatch.setattr(LocalScriptRunner, "forward_msgs", record)
    script = ("from pathlib import Path\n"
              "from policy_mapping_v2.app.console import workflow_console\n"
              f"workflow_console(Path({str(tmp_path)!r}), {{}})")
    lease = controller._lease(tmp_path)
    try:
        assert [call["call_id"] for call in controller.job_status(tmp_path)["active_calls"]] == ["live"]
        app = AppTest.from_string(script).run()
        assert not app.exception
        timers = [message.auto_rerun for message in captured if message.HasField("auto_rerun")]
        assert len(timers) == 1 and timers[0].interval == 3
        # Browser timers only rerun the fragment that owns the progress elements.
        script_deltas = [message.delta for message in captured if message.HasField("delta")]
        fields = {delta.new_element.WhichOneof("type") for delta in script_deltas
                  if delta.HasField("new_element") and delta.fragment_id == timers[0].fragment_id}
        assert "progress" in fields
        assert not fields.intersection({"button", "radio", "selectbox", "number_input", "checkbox"})
    finally:
        lease.close()
    manifest.update(status="completed")
    manifest["stages"]["mapping"]["status"] = "completed"
    atomic_record(tmp_path / "manifest.md", manifest)
    app.run()
    assert not app.exception
    assert not any(message.HasField("auto_rerun") for message in captured)


@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_bootstrap_creates_environment_once_and_only_marks_success(tmp_path,monkeypatch,platform):
    path=Path(__file__).parents[1]/'bootstrap.py'
    spec=importlib.util.spec_from_file_location('workflow_bootstrap_test',path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    root=tmp_path/'project/policy_mapping_v2'
    root.mkdir(parents=True)
    (root/'requirements.txt').write_text('docling==2.145.0\nstreamlit\n')
    monkeypatch.setattr(module,'sys',SimpleNamespace(platform=platform,executable=sys.executable))
    monkeypatch.setattr(module,'ROOT',root)
    monkeypatch.setattr(module,'PROJECT',root.parent)
    calls=[]
    def run(command,**kwargs):
        calls.append((command,kwargs))
        if 'venv' in command:
            env=Path(command[-1])
            exe=env/('Scripts/python.exe' if module.sys.platform=='win32' else 'bin/python')
            exe.parent.mkdir(parents=True)
            exe.touch()
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(module.subprocess,'run',run)
    python,env=module.ensure_environment()
    assert str(python).startswith(str(root))
    assert env['PYTHONPATH']==str(root.parent)
    assert any('pip' in command for command,kwargs in calls)
    calls.clear()
    module.ensure_environment()
    assert not any('pip' in command for command,kwargs in calls)
