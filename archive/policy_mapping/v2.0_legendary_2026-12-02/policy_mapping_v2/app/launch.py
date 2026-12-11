"""Open the standalone workflow UI, reusing an already healthy instance."""

from pathlib import Path
import os
import subprocess
import sys
import tempfile
from urllib.request import urlopen
import webbrowser

from policy_mapping_v2.paths import PACKAGE_ROOT, PROJECT_ROOT as ROOT

URL = "http://localhost:8505/"


def healthy():
    try:
        with urlopen("http://127.0.0.1:8505/_stcore/health", timeout=2) as response:
            return response.status == 200 and response.read(32).strip() == b"ok"
    except Exception:
        return False


def main():
    # Online policy agents and ordinary Docling extraction do not use this
    # optional organizer. Avoid hashing/downloading a large unused model on
    # every launch; an explicitly requested local setup still fails visibly.
    prepare_requested = (os.environ.get('POLICY_WORKFLOW_PREPARE_LOCAL_LLM') == '1'
                         or os.environ.get('POLICY_WORKFLOW_LOCAL_ONLY') == '1')
    if prepare_requested and os.environ.get('POLICY_WORKFLOW_SKIP_LOCAL_LLM') != '1':
        from policy_mapping_v2.local_llm.local_setup import main as prepare_local
        result = prepare_local([])
        if result:
            return result
    if healthy():
        webbrowser.open(URL)
        return 0
    command = [sys.executable, "-m", "streamlit", "run", str(Path(__file__).with_name("console.py")),
        "--server.port", "8505", "--server.address", "127.0.0.1", "--server.headless", "false",
        "--browser.serverAddress", "localhost", "--browser.serverPort", "8505", "--browser.gatherUsageStats", "false"]
    environment = os.environ.copy()
    environment.setdefault('PYTHONPYCACHEPREFIX', str(Path(tempfile.gettempdir())/'roadmap-workflow-python-cache'))
    environment['PYTHONPATH'] = os.pathsep.join(filter(None, [str(ROOT), environment.get('PYTHONPATH')]))
    return subprocess.call(command, cwd=PACKAGE_ROOT, env=environment)


if __name__ == "__main__":
    raise SystemExit(main())
