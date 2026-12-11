"""First-use setup and launch for policy_mapping_v2, using only the standard library.

The launch buttons run this file with any Python 3.12. It creates the
platform environment (.venv-macos or .venv-windows) next to this file,
installs requirements.txt when it changed, then opens the console.

    python3 bootstrap.py                       # set up if needed, then launch
    python3 bootstrap.py --setup-only          # also verifies the optional local model
    python3 bootstrap.py --refresh-dependencies
    python3 bootstrap.py --skip-local-llm      # never touch the optional local model
"""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent     # policy_mapping_v2/
PROJECT = ROOT.parent                      # folder that contains the package
PROBE = "import policy_mapping_v2.workflow.controller, docling.document_converter, rapidocr, onnxruntime"


def ensure_environment(*, refresh=False):
    windows = sys.platform == "win32"
    environment = ROOT / (".venv-windows" if windows else ".venv-macos")
    python = environment / ("Scripts/python.exe" if windows else "bin/python")
    requirements = ROOT / "requirements.txt"
    expected = hashlib.sha256(requirements.read_bytes()).hexdigest()
    marker = environment / ".workflow-dependencies.sha256"
    env = {**os.environ, "PYTHONPATH": str(PROJECT)}

    def run(command):
        subprocess.run([str(part) for part in command], cwd=PROJECT, env=env, check=True)

    if not python.is_file():
        print(f"Creating the Python environment: {environment}", flush=True)
        run([sys.executable, "-m", "venv", environment])
    install = refresh or not marker.is_file() or marker.read_text().strip() != expected
    if not install:
        install = subprocess.run([str(python), "-c", PROBE], cwd=PROJECT, env=env,
                                 capture_output=True).returncode != 0
    if install:
        marker.unlink(missing_ok=True)
        print("Installing dependencies. First setup needs internet and may take several minutes.", flush=True)
        run([python, "-m", "pip", "install", "-r", requirements])
        run([python, "-c", PROBE])
        marker.write_text(expected + "\n", encoding="utf-8")
    return python, env


def main(argv=None):
    parser = argparse.ArgumentParser(description="Set up and open the policy mapping workflow.")
    parser.add_argument("--setup-only", action="store_true")
    parser.add_argument("--refresh-dependencies", action="store_true")
    parser.add_argument("--skip-local-llm", action="store_true",
                        help="Do not download or verify the optional local organizer model.")
    args = parser.parse_args(argv)
    if sys.version_info < (3, 12):
        print("Install Python 3.12 (recommended), then launch again.", file=sys.stderr)
        return 1
    try:
        python, env = ensure_environment(refresh=args.refresh_dependencies)
        if args.skip_local_llm:
            env["POLICY_WORKFLOW_SKIP_LOCAL_LLM"] = "1"
        if args.setup_only:
            if env.get("POLICY_WORKFLOW_SKIP_LOCAL_LLM") != "1":
                subprocess.run([str(python), "-m", "policy_mapping_v2.local_llm.local_setup", "--download-only"],
                               cwd=PROJECT, env=env, check=True)
            print(f"Setup complete: {python}")
            return 0
        print("Opening the workflow at http://localhost:8505. Keep this window open; Ctrl+C stops it.", flush=True)
        return subprocess.call([str(python), "-m", "policy_mapping_v2"], cwd=PROJECT, env=env)
    except subprocess.CalledProcessError as exc:
        print("Setup failed. Read the error above, correct it, and launch again.", file=sys.stderr)
        return exc.returncode or 1
    except OSError as exc:
        print(f"Could not launch: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
