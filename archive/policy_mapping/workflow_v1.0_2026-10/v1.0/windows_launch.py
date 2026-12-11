"""First-use Windows setup and browser-opening launch, using only the stdlib.

Run through Launch Policy Workflow.cmd, or with Python 3.12+ from VS Code.
The Windows environment is separate from the existing macOS .venv directory.
"""

import argparse
import hashlib
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
PROBE = "import policy_mapping_workflow.app"


def _run(command, *, root):
    return subprocess.run([str(part) for part in command], cwd=root, check=True).returncode


def ensure_environment(root, *, refresh=False):
    root = Path(root).resolve()
    environment = root / ".venv-windows"
    python = environment / "Scripts/python.exe"
    requirements = root / "requirements.txt"
    expected = hashlib.sha256(requirements.read_bytes()).hexdigest()
    marker = environment / ".policy-workflow-requirements.sha256"
    if not python.is_file():
        print("Creating the Windows Python environment...", flush=True)
        _run([sys.executable, "-m", "venv", environment], root=root)
    install = refresh or not marker.is_file() or marker.read_text(encoding="utf-8").strip() != expected
    if not install:
        probe = subprocess.run([str(python), "-c", PROBE], cwd=root, capture_output=True)
        install = probe.returncode != 0
    if install:
        # An interrupted setup must not look complete on the next launch.
        marker.unlink(missing_ok=True)
        print("Installing project dependencies; first setup needs internet access...", flush=True)
        _run([python, "-m", "pip", "install", "-r", requirements], root=root)
        _run([python, "-c", PROBE], root=root)
        marker.write_text(expected + "\n", encoding="utf-8")
    return python


def main(argv=None):
    parser = argparse.ArgumentParser(description="Set up and launch the Roadmap workflow on Windows.")
    parser.add_argument("--setup-only", action="store_true", help="Install dependencies without starting the app.")
    parser.add_argument("--refresh-dependencies", action="store_true", help="Run pip install again before launch.")
    args = parser.parse_args(argv)
    if sys.platform != "win32":
        print("This launcher is for Windows. On macOS/Linux use: python -m policy_mapping_workflow.launch", file=sys.stderr)
        return 1
    if sys.version_info < (3, 12):
        print("Install Python 3.12 or newer, then run this launcher again.", file=sys.stderr)
        return 1
    try:
        python = ensure_environment(ROOT, refresh=args.refresh_dependencies)
        if args.setup_only:
            print(f"Setup complete. VS Code Python interpreter: {python}")
            return 0
        print("Opening http://localhost:8504/ . Keep this terminal open while the app runs.", flush=True)
        return _run([python, "-m", "policy_mapping_workflow.launch"], root=ROOT)
    except subprocess.CalledProcessError as exc:
        print("Setup or launch failed. The error is shown above; rerun the same launcher to retry.", file=sys.stderr)
        return exc.returncode or 1
    except OSError as exc:
        print(f"Could not set up or launch the workflow: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Workflow launcher stopped.")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
