from contextlib import nullcontext
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from local_LLM_policy_mapping import __main__ as launcher, bootstrap, windows_gpu
from policy_mapping_workflow import local_setup


def test_device_probe_selects_nvidia_with_most_available_memory(monkeypatch):
    def run(command, **kwargs):
        assert command[-1] == "--list-devices"
        return subprocess.CompletedProcess(command, 0, stdout=(
            "Available devices:\n  Vulkan0: Intel(R) UHD Graphics (16000 MiB, 15000 MiB free)\n"
            "  Vulkan1: NVIDIA RTX A1000 6GB Laptop GPU (6144 MiB, 5500 MiB free)\n"
            "  Vulkan2: NVIDIA GeForce RTX (8192 MiB, 4400 MiB free)\n"
        ))

    monkeypatch.setattr(windows_gpu.subprocess, "run", run)
    assert windows_gpu.vulkan_device(Path("llama-server.exe"), {}) == "Vulkan1"


def test_windows_adapter_lookup_when_nvidia_cli_is_unavailable(monkeypatch):
    def run(command, **kwargs):
        assert command[0] == "powershell.exe"
        assert "PCI\\VEN_10DE*" in command[-1]
        return subprocess.CompletedProcess(command, 0, stdout="NVIDIA RTX A1000 6GB Laptop GPU\n")

    monkeypatch.setattr(windows_gpu.shutil, "which", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(windows_gpu.subprocess, "run", run)
    assert windows_gpu.nvidia_name({}) == "NVIDIA RTX A1000 6GB Laptop GPU"


def test_runtime_selection_bypasses_gpu_in_cpu_mode_and_recovers_from_probe_failure(monkeypatch):
    requests = []

    def ensure_llama(platform, *, gpu=False):
        requests.append((platform, gpu))
        return Path("gpu.exe" if gpu else "cpu.exe")

    def unavailable_device(*_):
        raise RuntimeError("Vulkan device unavailable")

    monkeypatch.setattr(bootstrap, "nvidia_name", lambda _: "NVIDIA RTX A1000")
    monkeypatch.setattr(bootstrap, "ensure_llama", ensure_llama)
    monkeypatch.setattr(bootstrap, "vulkan_device", unavailable_device)
    options = SimpleNamespace(llama_server=None, cpu=False, gpu=False, gpu_layers=None)
    assert bootstrap.select_llama("win32-x86_64", options, {}) == (Path("cpu.exe"), None)
    assert requests == [("win32-x86_64", True), ("win32-x86_64", False)]
    requests.clear()
    options.cpu = True
    assert bootstrap.select_llama("win32-x86_64", options, {}) == (Path("cpu.exe"), None)
    assert requests == [("win32-x86_64", False)]
    requests.clear()
    options.cpu = False
    options.gpu = True
    monkeypatch.setattr(bootstrap, "nvidia_name", lambda _: None)
    with pytest.raises(RuntimeError, match="Vulkan device unavailable"):
        bootstrap.select_llama("win32-x86_64", options, {})
    assert requests == [("win32-x86_64", True)]


@pytest.mark.parametrize("require_gpu, fixed_layers_work", [(False, False), (True, False), (True, True)])
def test_failed_gpu_start_retries_fixed_layers_before_cpu(monkeypatch, require_gpu, fixed_layers_work):
    commands = []

    def call(command, **kwargs):
        commands.append(command)
        if "--gpu-device" in command and not (fixed_layers_work and "--gpu-layers" in command):
            return windows_gpu.GPU_START_FAILED
        return 0

    monkeypatch.setattr(local_setup, "platform_key", lambda: "win32-x86_64")
    monkeypatch.setattr(local_setup, "setup_lock", lambda _: nullcontext())
    monkeypatch.setattr(bootstrap, "ensure_environment", lambda *_: Path("python.exe"))
    monkeypatch.setattr(bootstrap, "download_asset", lambda spec, path: path)
    monkeypatch.setattr(bootstrap, "select_llama", lambda *_: (Path("gpu.exe"), "Vulkan1"))
    monkeypatch.setattr(bootstrap, "ensure_llama", lambda _: Path("cpu.exe"))
    monkeypatch.setattr(bootstrap.subprocess, "run", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(bootstrap.subprocess, "call", call)
    arguments = ["bootstrap", "--context", "32768"]
    if require_gpu:
        arguments.append("--gpu")
    monkeypatch.setattr(sys, "argv", arguments)
    assert bootstrap.main() == (windows_gpu.GPU_START_FAILED if require_gpu and not fixed_layers_work else 0)
    assert len(commands) == (2 if require_gpu else 3)
    assert commands[0][-4:] == ["--llama-server", "gpu.exe", "--gpu-device", "Vulkan1"]
    assert commands[1] == [*commands[0], "--gpu-layers", "8"]
    if not require_gpu:
        assert commands[2][-2:] == ["--llama-server", "cpu.exe"]
    assert all(command[command.index("--context") + 1] == "32768" for command in commands)


def test_explicit_gpu_layers_disable_automatic_fitting(tmp_path, monkeypatch):
    model, projector = (tmp_path / name for name in ("model.gguf", "mmproj.gguf"))
    model.touch()
    projector.touch()
    monkeypatch.setattr(launcher, "SERVER_LOG", tmp_path / "llama-server.log")
    args = SimpleNamespace(llama_server=tmp_path / "llama-server.exe", model=model, mmproj=projector,
                           gpu_device="Vulkan1", gpu_layers=8, context=65536)
    commands = []
    monkeypatch.setattr(launcher.subprocess, "Popen", lambda command, **_kwargs: commands.append(command))
    launcher.start_model(args, {})
    assert commands[0][-8:] == ["--device", "Vulkan1", "--n-gpu-layers", "8", "--fit", "off", "--log-verbosity", "4"]
    assert commands[0][commands[0].index("--ctx-size") + 1] == "65536"


def test_gpu_confirmation_only_reads_current_server_startup(tmp_path):
    log = tmp_path / "llama-server.log"
    previous = b"load_tensors: offloaded 37/37 layers to GPU\n"
    log.write_bytes(previous + b"no count in the current startup\n")
    assert windows_gpu.gpu_layer_counts(log, len(previous)) is None
    log.write_bytes(previous + b"load_tensors: offloaded 0/37 layers to GPU\n")
    assert windows_gpu.gpu_layer_counts(log, len(previous)) == (0, 37)
    log.write_bytes(previous + b"load_tensors: offloaded 12/37 layers to GPU\n")
    assert windows_gpu.gpu_layer_counts(log, len(previous)) == (12, 37)
