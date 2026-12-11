"""Read local hardware and choose a conservative inference configuration."""

from dataclasses import dataclass
import json
import os
import platform
import re
import subprocess


@dataclass(frozen=True)
class Hardware:
    cpu: str
    cores: int
    threads: int
    memory_mib: int
    available_mib: int
    graphics: tuple[str, ...]


@dataclass(frozen=True)
class Device:
    id: str
    name: str
    total_mib: int
    free_mib: int


@dataclass(frozen=True)
class Plan:
    context: int
    cache: str
    threads: int
    pdf_threads: int


def query(command, timeout=10):
    return subprocess.run(command, capture_output=True, text=True, errors="replace",
                          check=True, timeout=timeout).stdout.strip()


def detect_hardware(platform_key):
    threads = os.cpu_count() or 1
    fallback = Hardware(platform.processor() or platform.machine(), max(1, threads // 2), threads, 0, 0, ())
    try:
        if platform_key.startswith("win32-"):
            script = """
$ErrorActionPreference = 'Stop'
$cpu = @(Get-CimInstance Win32_Processor)
$os = Get-CimInstance Win32_OperatingSystem
$display = @(Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name)
@{ cpu = $cpu[0].Name; cores = ($cpu | Measure-Object NumberOfCores -Sum).Sum;
   memory = $os.TotalVisibleMemorySize; available = $os.FreePhysicalMemory;
   graphics = $display } | ConvertTo-Json -Compress
"""
            values = json.loads(query(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script]))
            return Hardware(values["cpu"].strip(), int(values["cores"]), threads,
                            int(values["memory"]) // 1024, int(values["available"]) // 1024,
                            tuple(values["graphics"] or ()))
        cpu, cores, memory = query(["/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string",
                                   "hw.physicalcpu", "hw.memsize"]).splitlines()
        stats = query(["/usr/bin/vm_stat"])
        page_size = int(re.search(r"page size of (\d+) bytes", stats)[1])
        reclaimable = sum(int(value) for value in re.findall(r"Pages (?:free|inactive|speculative):\s+(\d+)", stats))
        return Hardware(cpu, int(cores), threads, int(memory) // 1048576,
                        reclaimable * page_size // 1048576, (f"{cpu} (Metal)",) if platform_key == "darwin-arm64" else ())
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return fallback


def list_devices(executable, environment):
    probe = subprocess.run([str(executable), "--list-devices"], cwd=executable.parent, env=environment,
                           capture_output=True, text=True, errors="replace", timeout=20)
    if probe.returncode:
        raise RuntimeError(f"GPU device check failed. {(probe.stderr or probe.stdout).strip()[-1000:]}")
    return [Device(name, label, int(total), int(free)) for name, label, total, free in re.findall(
        r"^\s*(\w+): (.+) \((\d+) MiB, (\d+) MiB free\)\s*$", probe.stdout, re.MULTILINE)]


def choose_device(devices, prefix):
    candidates = [device for device in devices if device.id.startswith(prefix) and device.free_mib >= 2048]
    # Prefer a dedicated GPU when the system exposes integrated graphics as well.
    return max(candidates, key=lambda device: (
        bool(re.search(r"NVIDIA|Radeon RX|Intel\(R\) Arc", device.name, re.IGNORECASE)), device.free_mib), default=None)


def choose_plan(hardware, model, device=None):
    cores = max(1, hardware.cores)
    pdf_threads = min(4, cores)
    if device:
        budget = device.free_mib
        if device.id.startswith("MTL") and hardware.available_mib:
            budget = min(budget, hardware.available_mib)
        context = 65536 if budget >= 12288 else 32768 if budget >= 8192 else 16384
        if budget >= 4608 and context == 16384 and model == "2B":
            context = 24576
        return Plan(context, "q8_0", min(8, cores), pdf_threads)
    memory = min(hardware.memory_mib, hardware.available_mib or hardware.memory_mib)
    context = 32768 if memory >= 12288 else 16384
    return Plan(context, "f16", min(16, cores), pdf_threads)
