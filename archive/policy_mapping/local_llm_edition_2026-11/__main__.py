"""Launch the isolated Streamlit console and its optional local model process."""

import argparse
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time

import httpx

from .client import DEFAULT_MODEL, DEFAULT_SERVER, MIN_CONTEXT, inspect_server
from .windows_gpu import GPU_START_FAILED, gpu_layer_counts

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parent
WORKFLOW = PROJECT / "policy_mapping_workflow" / "v2.0"
MODEL_FILE = ROOT / "models" / "Qwen3VL-4B-Instruct-Q4_K_M.gguf"
PROJECTOR_FILE = ROOT / "models" / "mmproj-Qwen3VL-4B-Instruct-Q8_0.gguf"
SERVER_LOG = ROOT / "runtime" / "llama-server.log"


def find_server(executable):
    if executable:
        return Path(executable).expanduser().resolve()
    installed = shutil.which("llama-server")
    if installed:
        return Path(installed)
    from policy_mapping_workflow.local_setup import platform_key
    name = "llama-server.exe" if sys.platform == "win32" else "llama-server"
    candidates = sorted((WORKFLOW / "runtime").glob(f"llama-*-{platform_key()}/*/{name}"))
    if not candidates:
        raise ValueError("Install llama.cpp or supply --llama-server with the path to its executable")
    return candidates[-1]


def start_model(args, environment):
    executable = find_server(args.llama_server)
    model, projector = (path.expanduser().resolve() for path in (args.model, args.mmproj))
    if not model.is_file() or not projector.is_file():
        raise ValueError("Place the model and projector in the models folder, or supply --model and --mmproj. See README.md.")
    SERVER_LOG.parent.mkdir(parents=True, exist_ok=True)
    command = [str(executable), "-m", str(model), "--mmproj", str(projector), "--alias", DEFAULT_MODEL,
               "--host", "127.0.0.1", "--port", "8081", "--ctx-size", str(args.context),
               "--parallel", "1", "--jinja", "--no-context-shift", "--no-webui"]
    if args.gpu_device:
        layers = "auto" if args.gpu_layers is None else str(args.gpu_layers)
        # llama.cpp b12004 emits the model layer count at trace verbosity.
        command.extend(("--device", args.gpu_device, "--n-gpu-layers", layers,
                        "--fit", "on" if layers == "auto" else "off", "--log-verbosity", "4"))
    elif args.gpu_layers is not None:
        command += ["--n-gpu-layers", str(args.gpu_layers)]
    with SERVER_LOG.open("ab") as output:
        offset = output.tell()
        process = subprocess.Popen(command, stdout=output, stderr=subprocess.STDOUT,
                                   cwd=executable.parent, env=environment)
    return process, offset


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app-only", action="store_true", help="Use an independently managed loopback server.")
    parser.add_argument("--check", action="store_true", help="Check the default running model server and exit.")
    parser.add_argument("--model", type=Path, default=MODEL_FILE, help="Path to the vision language model GGUF.")
    parser.add_argument("--mmproj", type=Path, default=PROJECTOR_FILE, help="Path to the matching vision projector.")
    parser.add_argument("--llama-server", help="Path to the llama-server executable.")
    parser.add_argument("--context", type=int, default=65536, help="Managed model context per slot.")
    parser.add_argument("--gpu-layers", type=int, help="Override llama.cpp GPU offload layers.")
    parser.add_argument("--gpu-device", help=argparse.SUPPRESS)
    parser.add_argument("--require-free-port", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not MIN_CONTEXT <= args.context <= 262144:
        parser.error(f"--context must be between {MIN_CONTEXT} and 262144")
    os.environ["POLICY_WORKFLOW_VERSION"] = "v2.0"
    environment = {**os.environ, "POLICY_WORKFLOW_LOCAL_ONLY": "1", "HF_HUB_OFFLINE": "1",
                   "HF_HUB_DISABLE_TELEMETRY": "1", "DO_NOT_TRACK": "1"}
    process = None
    try:
        if args.check:
            info = inspect_server(DEFAULT_SERVER, DEFAULT_MODEL)
            print(f"{DEFAULT_MODEL} is ready with vision and {info['context_tokens']:,} context tokens.")
            return 0
        if not args.app_only:
            try:
                runtime = inspect_server(DEFAULT_SERVER, DEFAULT_MODEL)
            except (ValueError, OSError, RuntimeError, httpx.HTTPError):
                with socket.socket() as probe:
                    if probe.connect_ex(("127.0.0.1", 8081)) == 0:
                        raise ValueError("Port 8081 is occupied. Close the previous launcher before starting the model.")
                try:
                    process, log_offset = start_model(args, environment)
                    wait_for_model(process)
                    if args.gpu_device:
                        counts = gpu_layer_counts(SERVER_LOG, log_offset)
                        if counts is None:
                            raise RuntimeError("llama.cpp did not report a GPU offload count.")
                        offloaded, total = counts
                        if offloaded == 0:
                            raise RuntimeError("The model did not offload any layers to the GPU.")
                        print(f"NVIDIA GPU active for policy inference. Offloaded {offloaded}/{total} model layers.", flush=True)
                except (OSError, RuntimeError) as exc:
                    if args.gpu_device:
                        print(str(exc), file=sys.stderr, flush=True)
                        if process is not None and SERVER_LOG.is_file():
                            with SERVER_LOG.open("rb") as log:
                                log.seek(max(log_offset, SERVER_LOG.stat().st_size - 8192))
                                lines = log.read().decode("utf-8", errors="replace").splitlines()[-12:]
                            print("\n".join(lines), file=sys.stderr, flush=True)
                        print("Full log is in runtime/llama-server.log.", file=sys.stderr, flush=True)
                        return GPU_START_FAILED
                    raise
            else:
                if args.gpu_device or args.require_free_port:
                    raise ValueError("A model is already running on port 8081. Close the previous launcher before switching modes.")
                loaded_model = Path(runtime["model_path"] or "").resolve()
                if loaded_model != args.model.expanduser().resolve() or runtime["context_tokens"] != args.context:
                    raise ValueError("Port 8081 already serves a different model or context. Stop that server or use --app-only.")
        command = [sys.executable, "-m", "streamlit", "run", str(WORKFLOW / "app.py"),
                   "--server.address", "127.0.0.1", "--server.port", "8506",
                   "--browser.serverAddress", "127.0.0.1", "--browser.serverPort", "8506",
                   "--browser.gatherUsageStats", "false"]
        return subprocess.call(command, cwd=PROJECT, env=environment)
    except (ValueError, OSError, RuntimeError, httpx.HTTPError) as exc:
        print(f"Local policy mapping could not start. {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def wait_for_model(process):
    print("Starting the local vision model. See runtime/llama-server.log for details.", flush=True)
    deadline = time.monotonic() + 180
    while True:
        if process.poll() is not None or time.monotonic() >= deadline:
            raise RuntimeError("Local model failed to start.")
        try:
            inspect_server(DEFAULT_SERVER, DEFAULT_MODEL)
            return
        except (ValueError, OSError, RuntimeError, httpx.HTTPError):
            time.sleep(1)


if __name__ == "__main__":
    raise SystemExit(main())
