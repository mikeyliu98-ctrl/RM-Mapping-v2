"""Find an NVIDIA device and verify that the pinned Vulkan runtime can use it."""

from pathlib import Path
import re
import shutil
import subprocess

GPU_START_FAILED = 75


def nvidia_name(environment):
    paths = [
        Path(environment.get("SystemRoot", r"C:\Windows")) / "System32" / "nvidia-smi.exe",
        Path(environment.get("ProgramFiles", r"C:\Program Files")) / "NVIDIA Corporation" / "NVSMI" / "nvidia-smi.exe",
    ]
    tool = next((str(path) for path in paths if path.is_file()), None)
    tool = tool or shutil.which("nvidia-smi.exe", path=environment.get("PATH"))
    if tool:
        try:
            probe = subprocess.run([tool, "--query-gpu=name", "--format=csv,noheader"], env=environment,
                                   capture_output=True, text=True, errors="replace", check=True, timeout=8)
            name = next((line.strip() for line in probe.stdout.splitlines() if line.strip().startswith("NVIDIA ")), None)
            if name:
                return name
        except (OSError, subprocess.SubprocessError):
            pass  # Windows can see the adapter even when the NVIDIA CLI is unavailable.

    query = ("Get-CimInstance Win32_VideoController | "
             "Where-Object { $_.PNPDeviceID -like 'PCI\\VEN_10DE*' } | Select-Object -ExpandProperty Name")
    try:
        probe = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", query],
                               env=environment, capture_output=True, text=True, errors="replace", check=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return next((line.strip() for line in probe.stdout.splitlines() if line.strip()), None)


def vulkan_device(executable, environment):
    probe = subprocess.run([str(executable), "--list-devices"], cwd=executable.parent, env=environment,
                           capture_output=True, text=True, errors="replace", timeout=20)
    if probe.returncode:
        details = (probe.stderr or probe.stdout or "").strip()[-1200:]
        raise RuntimeError(f"Vulkan device check exited with code {probe.returncode}. {details}")
    devices = re.findall(r"^\s*(Vulkan\d+): (.*NVIDIA.*) \(\d+ MiB, (\d+) MiB free\)\s*$",
                         probe.stdout, re.MULTILINE | re.IGNORECASE)
    if not devices:
        raise RuntimeError(f"llama.cpp did not find an NVIDIA Vulkan device.\n{probe.stdout.strip()[-1200:]}")
    device, label, _ = max(devices, key=lambda item: int(item[2]))
    print(f"Selected {label} ({device}).", flush=True)
    return device


def gpu_layer_counts(log, offset):
    with log.open("rb") as stream:
        stream.seek(offset)
        matches = re.findall(rb"offloaded (\d+)/(\d+) layers to GPU", stream.read())
    return tuple(map(int, matches[-1])) if matches else None
