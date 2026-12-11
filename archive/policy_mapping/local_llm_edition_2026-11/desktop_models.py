"""Own the browser's model setup job and the single managed inference server."""

import atexit
from dataclasses import asdict, replace
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
from types import SimpleNamespace

from . import __main__ as launcher
from .assets import download_asset, vision_catalog
from .bootstrap import PROJECT, ROOT, ensure_llama
from .client import DEFAULT_MODEL, DEFAULT_SERVER, inspect_server
from .hardware import choose_device, choose_plan, detect_hardware, list_devices
from .windows_gpu import gpu_layer_counts, nvidia_name


class ModelManager:
    def __init__(self, platform):
        self.platform = platform
        self.catalog = vision_catalog()
        self.hardware = detect_hardware(platform)
        os.environ.setdefault("DOCLING_NUM_THREADS", str(choose_plan(self.hardware, "2B").pdf_threads))
        self.lock = threading.Lock()
        self.process = None
        self.active = None
        self.job = {"status": "idle", "phase": "", "model": None}
        atexit.register(self.close)

    def snapshot(self):
        with self.lock:
            if self.active and self.process.poll() is not None:
                self.active = None
                if self.job["status"] != "running":
                    self.job.update(status="failed", phase="The model server stopped. See llama-server.log and start it again.")
            return dict(self.job), self.active

    def submit(self, model, *, start, cpu, mirror, context=None):
        with self.lock:
            if self.job["status"] == "running" or (start and self.active):
                return
            self.job = {"status": "running", "phase": "Verifying model files", "model": model}
            threading.Thread(target=self._run, args=(model, start, cpu, mirror, context), daemon=True).start()

    def _phase(self, phase):
        with self.lock:
            self.job["phase"] = phase

    def _run(self, model, start, cpu, mirror, context):
        from policy_mapping_workflow.local_setup import setup_lock

        try:
            with setup_lock(ROOT):
                paths = []
                for spec in self.catalog[model]:
                    self._phase(f"Preparing {spec['filename']}")
                    source = {**spec, "url": spec["mirror"]} if mirror and spec.get("mirror") else spec
                    paths.append(download_asset(source, ROOT / "models" / spec["filename"]))
                if start:
                    self._phase("Preparing Docling layout, tables and OCR")
                    setup_log = ROOT / "runtime" / "browser-setup.log"
                    setup_log.parent.mkdir(parents=True, exist_ok=True)
                    with setup_log.open("wb") as log:
                        result = subprocess.run([sys.executable, "-m", "local_LLM_policy_mapping.prepare_docling",
                                                 str(ROOT / "models" / "docling")], cwd=PROJECT,
                                                stdout=log, stderr=subprocess.STDOUT)
                    if result.returncode:
                        tail = setup_log.read_text(encoding="utf-8", errors="replace").splitlines()[-8:]
                        raise RuntimeError("Docling setup failed. " + "\n".join(tail))
                    self._start(model, paths, cpu, context)
            with self.lock:
                self.job.update(status="ready", phase="Model ready" if start else "Model files verified")
        except Exception as exc:
            with self.lock:
                self.job.update(status="failed", phase=str(exc))

    def _start(self, model, paths, cpu, context):
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", 8081)) == 0:
                raise RuntimeError("Port 8081 is in use. Close any earlier Policy Mapping launcher and try again.")
        self.hardware = detect_hardware(self.platform)
        environment = os.environ.copy()
        message = ""
        windows = self.platform == "win32-x86_64"
        if not cpu and (self.platform == "darwin-arm64" or windows and (self.hardware.graphics or nvidia_name(environment))):
            self._phase("Checking GPU memory and preparing the accelerator runtime")
            try:
                executable = ensure_llama(self.platform, gpu=windows)
                device = choose_device(list_devices(executable, environment), "Vulkan" if windows else "MTL")
                if not device:
                    raise RuntimeError("No compatible GPU reported at least 2 GiB available")
                plan = choose_plan(self.hardware, model, device)
                if context is not None:
                    plan = replace(plan, context=context)
                try:
                    self._serve(model, paths, executable, environment, plan, device, layers=None)
                except (OSError, RuntimeError, ValueError) as automatic_error:
                    self._phase("Retrying with eight GPU layers")
                    try:
                        self._serve(model, paths, executable, environment, plan, device, layers=8)
                    except (OSError, RuntimeError, ValueError) as retry_error:
                        raise RuntimeError(f"{automatic_error} Eight-layer retry: {retry_error}") from retry_error
                return
            except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
                message = f"GPU setup fell back to CPU. {exc}"
        elif not cpu:
            message = "No supported accelerator was detected."
        self._phase("Preparing the CPU runtime")
        executable = ensure_llama(self.platform)
        plan = choose_plan(self.hardware, model)
        if context is not None:
            plan = replace(plan, context=context)
        self._serve(model, paths, executable, environment, plan, None, layers=0)
        with self.lock:
            self.active["note"] = message

    def _serve(self, model, paths, executable, environment, plan, device, layers):
        self._phase(f"Starting Qwen3-VL {model} · {plan.context:,} context · {device.name if device else 'CPU'}")
        arguments = SimpleNamespace(llama_server=executable, model=paths[0], mmproj=paths[1],
                                    context=plan.context, gpu_device=device.id if device else None, gpu_layers=layers)
        environment = {**environment, "LLAMA_ARG_THREADS": str(plan.threads),
                       "LLAMA_ARG_CACHE_TYPE_K": plan.cache, "LLAMA_ARG_CACHE_TYPE_V": plan.cache,
                       "LLAMA_ARG_FLASH_ATTN": "on" if device else "auto",
                       "LLAMA_ARG_MMPROJ_OFFLOAD": "1" if device else "0"}
        process, offset = launcher.start_model(arguments, environment)
        self.process = process
        try:
            launcher.wait_for_model(process)
            runtime = inspect_server(DEFAULT_SERVER, DEFAULT_MODEL)
            if runtime["context_tokens"] != plan.context or Path(runtime["model_path"] or "").resolve() != paths[0].resolve():
                raise RuntimeError("The local server returned a different model or context")
            counts = gpu_layer_counts(launcher.SERVER_LOG, offset) if device else None
            if device and (not counts or not counts[0]):
                raise RuntimeError("The server did not confirm any layers on the GPU")
        except BaseException as exc:
            self.close()
            with launcher.SERVER_LOG.open("rb") as log:
                log.seek(max(offset, launcher.SERVER_LOG.stat().st_size - 4096))
                tail = log.read().decode("utf-8", errors="replace").splitlines()[-6:]
            raise RuntimeError(f"{exc}. See llama-server.log.\n" + "\n".join(tail)) from exc
        with self.lock:
            self.active = {"model": model, "plan": asdict(plan), "device": device, "layers": counts, "note": ""}

    def close(self):
        process = self.process
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
