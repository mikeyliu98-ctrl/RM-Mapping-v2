"""Offline Windows bootstrap and lock contracts; no installs or API calls."""

import errno
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from policy_mapping_workflow import file_lock, windows_launch


@pytest.fixture
def setup(tmp_path, monkeypatch):
    root = tmp_path / "Project with spaces"
    root.mkdir()
    (root / "requirements.txt").write_text("streamlit>=1.50.0\n", encoding="utf-8")
    commands, probes = [], []
    def run(command, *, root):
        commands.append([str(v) for v in command])
        if command[1:3] == ["-m", "venv"]:
            python = Path(command[-1]) / "Scripts/python.exe"
            python.parent.mkdir(parents=True, exist_ok=True)
            python.touch()
        return 0
    def probe(command, **kwargs):
        probes.append((command, kwargs))
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(windows_launch, "_run", run)
    monkeypatch.setattr(windows_launch.subprocess, "run", probe)
    return root, commands, probes


def test_first_setup_uses_separate_windows_environment_and_exact_requirements(setup):
    root, commands, _ = setup
    existing_mac = root / ".venv/bin/python"
    existing_mac.parent.mkdir(parents=True)
    existing_mac.write_text("Mac environment must stay unchanged")
    python = windows_launch.ensure_environment(root)
    assert python == root / ".venv-windows/Scripts/python.exe"
    assert commands[0] == [sys.executable, "-m", "venv", str(root / ".venv-windows")]
    assert commands[1] == [str(python), "-m", "pip", "install", "-r", str(root / "requirements.txt")]
    assert commands[2] == [str(python), "-c", windows_launch.PROBE]
    assert existing_mac.read_text() == "Mac environment must stay unchanged"


def test_existing_environment_is_probed_and_reused_without_install(setup):
    root, commands, probes = setup
    python = windows_launch.ensure_environment(root)
    commands.clear()
    assert windows_launch.ensure_environment(root) == python
    assert not commands
    assert probes[0][0] == [str(python), "-c", windows_launch.PROBE]
    assert probes[0][1]["cwd"] == root


@pytest.mark.parametrize("reason", ["requirements_changed", "refresh", "broken_imports"])
def test_updates_and_broken_dependencies_trigger_repair(setup, monkeypatch, reason):
    root, commands, _ = setup
    windows_launch.ensure_environment(root)
    commands.clear()
    if reason == "requirements_changed":
        (root / "requirements.txt").write_text("streamlit>=1.50.0\npytest>=8.3.0\n")
    elif reason == "broken_imports":
        monkeypatch.setattr(windows_launch.subprocess, "run", lambda *a, **kw: SimpleNamespace(returncode=1))
    windows_launch.ensure_environment(root, refresh=reason == "refresh")
    assert commands[0][1:5] == ["-m", "pip", "install", "-r"]
    assert commands[1][-1] == windows_launch.PROBE


def test_failed_install_is_not_marked_ready_and_is_retryable(setup, monkeypatch):
    root, _, _ = setup
    windows_launch.ensure_environment(root)
    def failed(command, **kwargs):
        raise subprocess.CalledProcessError(1, command)
    monkeypatch.setattr(windows_launch, "_run", failed)
    with pytest.raises(subprocess.CalledProcessError):
        windows_launch.ensure_environment(root, refresh=True)
    assert not (root / ".venv-windows/.policy-workflow-requirements.sha256").exists()


@pytest.mark.parametrize("setup_only", [False, True])
def test_windows_entrypoint_launches_existing_browser_helper_or_setup_only(setup, monkeypatch, setup_only):
    root, commands, _ = setup
    python = windows_launch.ensure_environment(root)
    commands.clear()
    monkeypatch.setattr(windows_launch, "ROOT", root)
    monkeypatch.setattr(windows_launch.sys, "platform", "win32")
    assert windows_launch.main(["--setup-only"] if setup_only else []) == 0
    assert commands == ([] if setup_only else [[str(python), "-m", "policy_mapping_workflow.launch"]])


def test_missing_python_version_fails_before_environment_changes(setup, monkeypatch, capsys):
    _, commands, _ = setup
    monkeypatch.setattr(windows_launch.sys, "platform", "win32")
    monkeypatch.setattr(windows_launch.sys, "version_info", (3, 11))
    assert windows_launch.main([]) == 1
    assert not commands
    assert "Python 3.12" in capsys.readouterr().err


def test_windows_lock_is_nonblocking_and_always_locks_first_byte(tmp_path, monkeypatch):
    calls = []
    fake = SimpleNamespace(LK_NBLCK=2, locking=lambda fd, mode, size: calls.append((fd, mode, size)))
    monkeypatch.setitem(sys.modules, "msvcrt", fake)
    with (tmp_path / ".run.lock").open("a+b") as handle:
        handle.write(b"existing lock content")
        handle.flush()
        assert handle.tell() > 0
        file_lock._try_lock(handle, platform="win32")
        assert handle.tell() == 0
        assert calls == [(handle.fileno(), fake.LK_NBLCK, 1)]


def test_windows_lock_conflict_blocks_second_worker_and_closes_handle(tmp_path, monkeypatch):
    handles = []
    def conflict(handle):
        handles.append(handle)
        raise OSError(errno.EACCES, "Already locked")
    monkeypatch.setattr(file_lock, "_try_lock", conflict)
    with pytest.raises(RuntimeError, match="active worker"):
        file_lock.acquire_run_lock(tmp_path)
    assert handles[0].closed


def test_unexpected_lock_error_is_preserved_and_handle_closed(tmp_path, monkeypatch):
    handles = []
    def failed(handle):
        handles.append(handle)
        raise OSError(errno.EINVAL, "Invalid locking operation")
    monkeypatch.setattr(file_lock, "_try_lock", failed)
    with pytest.raises(OSError, match="Invalid locking operation"):
        file_lock.acquire_run_lock(tmp_path)
    assert handles[0].closed


def test_workflow_can_import_without_unix_fcntl():
    code = """
import importlib.abc
import sys
class NoUnixLock(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, *args):
        if fullname == 'fcntl':
            raise ModuleNotFoundError('Unix file locking is unavailable')
sys.meta_path.insert(0, NoUnixLock())
sys.modules.pop('fcntl', None)
from policy_mapping_workflow import controller
assert 'fcntl' not in sys.modules
"""
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_vscode_workspace_and_launcher_resolve_from_project_with_spaces():
    root = Path(__file__).resolve().parents[3]
    workspace = json.loads((root / "Roadmap Workflow (Windows).code-workspace").read_text())
    task = workspace["tasks"]["tasks"][0]
    assert workspace["folders"] == [{"path": "."}]
    assert task["command"] == "cmd.exe" and task["args"][:3] == ["/d", "/c", "call"]
    assert task["options"]["cwd"] == "${workspaceFolder}"
    assert workspace["settings"]["python.defaultInterpreterPath"].endswith(".venv-windows/Scripts/python.exe")
    launcher = root / "policy_mapping_workflow/Launch Policy Workflow.cmd"
    assert launcher.is_file() and '"bootstrap.py" --version v1.0' in launcher.read_text()
