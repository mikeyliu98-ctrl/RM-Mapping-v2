#!/bin/zsh
set -eu
cd "${0:A:h:h}"

# Open an existing instance instead of trying to bind the same port again.
if .venv/bin/python - <<'PY'
import sys
from urllib.request import urlopen

try:
    with urlopen("http://127.0.0.1:8503/_stcore/health", timeout=2) as response:
        healthy = response.status == 200 and response.read(32).strip() == b"ok"
except Exception:
    healthy = False
sys.exit(0 if healthy else 1)
PY
then
    /usr/bin/open "http://localhost:8503"
    exit 0
fi

# Override the project's headless default so Streamlit opens the browser.
exec .venv/bin/python -m streamlit run pdf_content_benchmark/app.py \
    --server.port 8503 \
    --server.address 127.0.0.1 \
    --server.headless false \
    --browser.serverAddress localhost \
    --browser.serverPort 8503 \
    --browser.gatherUsageStats false
