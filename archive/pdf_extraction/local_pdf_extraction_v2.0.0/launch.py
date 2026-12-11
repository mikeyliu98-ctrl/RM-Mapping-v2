"""Open the dedicated local PDF interface without starting inference or downloads."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.request import urlopen
import webbrowser

ROOT = Path(__file__).resolve().parents[1]


def main():
    url = 'http://localhost:8505/'
    try:
        with urlopen('http://127.0.0.1:8505/_stcore/health', timeout=2) as response:
            if response.status == 200 and response.read(32).strip() == b'ok':
                webbrowser.open(url)
                return 0
    except Exception:
        pass
    environment = os.environ.copy()
    environment.setdefault('PYTHONPYCACHEPREFIX', str(Path(tempfile.gettempdir())/'local-pdf-python-cache'))
    return subprocess.call([sys.executable, '-m', 'streamlit', 'run', str(ROOT/'local_pdf_extraction/app.py'),
        '--server.address', '127.0.0.1', '--server.port', '8505', '--server.headless', 'false',
        '--browser.serverAddress', 'localhost', '--browser.gatherUsageStats', 'false'], cwd=ROOT, env=environment)


if __name__ == '__main__':
    raise SystemExit(main())
