"""Prepare an app-local environment and public model assets before opening the console."""

import argparse
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
import venv

from .assets import download_asset, load_assets
from .windows_gpu import GPU_START_FAILED, nvidia_name, vulkan_device

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parent
WORKFLOW = PROJECT / "policy_mapping_workflow" / "v2.0"


def ensure_environment(environment, platform):
    shared = WORKFLOW / (".venv-windows" if sys.platform == "win32" else ".venv-macos")
    if Path(sys.prefix).resolve() == shared.resolve():
        return Path(sys.executable)

    requirements = WORKFLOW / "requirements.txt"
    fingerprint = sha256(
        (str(PROJECT) + str(Path(sys.executable).resolve())).encode("utf-8")
        + requirements.read_bytes() + (PROJECT / "requirements.txt").read_bytes()
    ).hexdigest()[:12]
    folder = ROOT / "runtime" / f"env-{platform}-{fingerprint}"
    python = folder / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    ready = folder / ".ready"
    if not (python.is_file() and ready.is_file()):
        print("Preparing the local Python environment. This can take several minutes.", flush=True)
        venv.EnvBuilder(with_pip=True, clear=True).create(folder)
        subprocess.run([str(python), "-m", "pip", "install", "--disable-pip-version-check",
                        "-r", str(requirements)], cwd=PROJECT, env=environment, check=True)
        subprocess.run([str(python), "-c", "import docling.document_converter, rapidocr, onnxruntime, streamlit"],
                       cwd=PROJECT, env=environment, check=True)
        ready.touch()
    return python


def ensure_llama(platform, *, gpu=False):
    from policy_mapping_workflow.local_setup import extract_runtime, installed_runtime, load_config

    runtime = load_config()["runtime"]
    spec = runtime["platforms"][platform]
    name = f"llama-{runtime['release']}-{platform}"
    if gpu:
        vulkan = load_assets("windows-gpu.json")
        if vulkan["release"] != runtime["release"]:
            raise ValueError("CPU and Vulkan runtime releases must match.")
        spec = vulkan["runtime"]
        name += "-vulkan"
    for base in (ROOT, WORKFLOW):
        executable = installed_runtime(base / "runtime" / name, spec["sha256"])
        if executable is not None:
            return executable
    archive = download_asset(spec, ROOT / "runtime" / "downloads" / spec["filename"])
    return extract_runtime(archive, ROOT / "runtime" / name, spec["sha256"])


def select_llama(platform, args, environment):
    if args.llama_server:
        return args.llama_server, None
    if platform == "win32-x86_64" and not args.cpu and args.gpu_layers != 0:
        name = nvidia_name(environment)
        if name or args.gpu:
            message = f"Detected {name}." if name else "GPU mode was requested. Checking the NVIDIA device with Vulkan."
            print(message, flush=True)
            try:
                executable = ensure_llama(platform, gpu=True)
                return executable, vulkan_device(executable, environment)
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                if args.gpu:
                    raise RuntimeError(f"GPU setup could not finish. {exc}") from exc
                print(f"GPU setup could not finish. {exc}", flush=True)
        else:
            print("Windows did not report an NVIDIA graphics adapter.", flush=True)
    if platform == "win32-x86_64":
        print("Using the CPU runtime for policy inference.", flush=True)
    return ensure_llama(platform), None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser-setup", action="store_true", help="Open the model manager without downloading models.")
    parser.add_argument("--setup-only", action="store_true", help="Prepare dependencies and public model assets.")
    parser.add_argument("--app-only", action="store_true", help="Use an already running llama.cpp server.")
    parser.add_argument("--check", action="store_true", help="Check the default running llama.cpp server.")
    parser.add_argument("--model", type=Path, help="Use a custom vision model GGUF.")
    parser.add_argument("--mmproj", type=Path, help="Use a custom projector GGUF.")
    parser.add_argument("--llama-server", type=Path, help="Use a custom llama-server executable.")
    parser.add_argument("--context", type=int, help="Change the managed model context size.")
    parser.add_argument("--gpu-layers", type=int, help="Change the managed model GPU offload.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--cpu", action="store_true", help="Skip automatic NVIDIA GPU setup on Windows.")
    mode.add_argument("--gpu", action="store_true", help="Require NVIDIA GPU offload on x64 Windows.")
    args = parser.parse_args()

    os.environ["POLICY_WORKFLOW_VERSION"] = "v2.0"
    from policy_mapping_workflow.local_setup import platform_key, setup_lock

    environment = {**os.environ, "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PYTHONNOUSERSITE": "1",
                   "HF_HUB_DISABLE_TELEMETRY": "1", "DO_NOT_TRACK": "1"}
    platform = platform_key()
    if args.gpu and (platform != "win32-x86_64" or args.app_only or args.check or args.llama_server or args.gpu_layers == 0):
        parser.error("--gpu requires x64 Windows and the managed GPU runtime with offload enabled.")
    executable, gpu_device = None, None
    try:
        with setup_lock(ROOT):
            python = ensure_environment(environment, platform)
        if args.browser_setup:
            environment.update(POLICY_WORKFLOW_LOCAL_ONLY="1", HF_HUB_OFFLINE="1",
                               POLICY_WORKFLOW_DOCLING_MODELS=str(ROOT / "models" / "docling"))
            return subprocess.call([str(python), "-m", "streamlit", "run", str(ROOT / "desktop.py"),
                                    "--server.address", "127.0.0.1", "--server.port", "8507",
                                    "--browser.serverAddress", "127.0.0.1", "--browser.serverPort", "8507",
                                    "--browser.gatherUsageStats", "false"], cwd=PROJECT, env=environment)
        with setup_lock(ROOT):
            forwarded = [str(python), "-m", "local_LLM_policy_mapping"]
            if args.app_only:
                forwarded.append("--app-only")
            if args.check:
                forwarded.append("--check")
            else:
                docling = ROOT / "models" / "docling"
                environment["POLICY_WORKFLOW_DOCLING_MODELS"] = str(docling)
                docling_environment = {
                    **environment, "HF_HUB_DISABLE_XET": "1",
                    "HF_HUB_ETAG_TIMEOUT": "15", "HF_HUB_DOWNLOAD_TIMEOUT": "30",
                }
                subprocess.run([str(python), "-m", "local_LLM_policy_mapping.prepare_docling", str(docling)],
                               cwd=PROJECT, env=docling_environment, check=True)
                if not args.app_only:
                    for flag, path, spec in zip(
                            ("--model", "--mmproj"), (args.model, args.mmproj),
                            load_assets("vision-assets.json"), strict=True):
                        location = path or download_asset(spec, ROOT / "models" / spec["filename"])
                        forwarded.extend((flag, str(location)))
                    executable, gpu_device = select_llama(platform, args, environment)
            if args.setup_only:
                print("Setup complete. Open the launcher again to start the workflow.", flush=True)
                return 0
            for flag, value in (("--context", args.context), ("--gpu-layers", args.gpu_layers)):
                if value is not None:
                    forwarded.extend((flag, str(value)))
        if executable is None:
            return subprocess.call(forwarded, cwd=PROJECT, env=environment)
        if args.cpu and platform == "win32-x86_64":
            forwarded.append("--require-free-port")
        command = [*forwarded, "--llama-server", str(executable)]
        if gpu_device:
            command.extend(("--gpu-device", gpu_device))
        result = subprocess.call(command, cwd=PROJECT, env=environment)
        if result == GPU_START_FAILED and gpu_device and args.gpu_layers is None:
            # Keep the frozen context size. A modest layer count leaves room for
            # the vision projector and the KV cache on a 6 GiB laptop GPU.
            print("Automatic GPU offload failed. Retrying with 8 GPU layers at the same context size.", flush=True)
            result = subprocess.call([*command, "--gpu-layers", "8"], cwd=PROJECT, env=environment)
        if result != GPU_START_FAILED or not gpu_device or args.gpu:
            return result
        print("GPU model startup failed. Trying the CPU runtime. See runtime/llama-server.log for details.", flush=True)
        with setup_lock(ROOT):
            executable = ensure_llama(platform)
        return subprocess.call([*forwarded, "--llama-server", str(executable)], cwd=PROJECT, env=environment)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"Setup could not finish. {exc}", file=sys.stderr)
        print("Open the launcher again to retry. First setup needs an internet connection.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
