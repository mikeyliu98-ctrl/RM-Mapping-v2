from pathlib import Path
import signal

import pytest

from model_extraction_benchmark import restart


APP = Path(__file__).resolve().parents[1] / "app.py"
COMMAND = f"/project/.venv/bin/python -m streamlit run {APP} --server.port 8502"


def test_restart_refuses_other_application_before_signalling_any_process(monkeypatch):
    signals = []
    monkeypatch.setattr(restart, "listening_pids", lambda port: [123, 456])
    monkeypatch.setattr(restart, "process_command", lambda pid: COMMAND if pid == 123 else "python other_app.py")
    monkeypatch.setattr(restart.os, "kill", lambda pid, sig: signals.append((pid, sig)))
    with pytest.raises(RuntimeError, match="another application"):
        restart.stop_benchmark(APP)
    assert signals == []


@pytest.mark.parametrize("graceful", [True, False])
def test_restart_stops_only_verified_server_and_waits_for_port(monkeypatch, graceful):
    alive = {123}
    signals = []

    def kill(pid, sig):
        if pid not in alive:
            raise ProcessLookupError()
        if sig:
            signals.append((pid, sig))
        if sig == signal.SIGKILL or (sig == signal.SIGTERM and graceful):
            alive.remove(pid)

    monkeypatch.setattr(restart, "listening_pids", lambda port: sorted(alive))
    monkeypatch.setattr(restart, "process_command", lambda pid: COMMAND)
    monkeypatch.setattr(restart.os, "kill", kill)
    assert restart.stop_benchmark(APP, grace_seconds=0) == 1
    assert signals == ([(123, signal.SIGTERM)] if graceful else [(123, signal.SIGTERM), (123, signal.SIGKILL)])
    assert not alive


def test_process_path_must_match_exact_benchmark_app():
    assert restart.is_benchmark(COMMAND, APP)
    assert not restart.is_benchmark(COMMAND.replace(str(APP), str(APP) + ".other"), APP)
