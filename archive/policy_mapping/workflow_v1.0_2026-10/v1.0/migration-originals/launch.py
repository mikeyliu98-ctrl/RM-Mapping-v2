"""Open the standalone workflow UI, reusing an already healthy instance."""

from pathlib import Path
import os
import subprocess
import sys
import tempfile
from urllib.request import urlopen
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
URL = "http://localhost:8504/"


def healthy():
    try:
        with urlopen("http://127.0.0.1:8504/_stcore/health", timeout=2) as response:
            return response.status == 200 and response.read(32).strip() == b"ok"
    except Exception:
        return False


def main():
    if healthy():
        webbrowser.open(URL)
        return 0
    command = [sys.executable, "-m", "streamlit", "run", str(ROOT / "policy_mapping_workflow/app.py"),
        "--server.port", "8504", "--server.address", "127.0.0.1", "--server.headless", "false",
        "--browser.serverAddress", "localhost", "--browser.serverPort", "8504", "--browser.gatherUsageStats", "false"]
    environment = os.environ.copy()
    environment.setdefault('PYTHONPYCACHEPREFIX', str(Path(tempfile.gettempdir())/'roadmap-workflow-python-cache'))
    return subprocess.call(command, cwd=ROOT, env=environment)


if __name__ == "__main__":
    raise SystemExit(main())
