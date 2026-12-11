#!/bin/bash
set -eu
cd "$(dirname "$0")"
if command -v python3.12 >/dev/null 2>&1; then
    PYTHON=python3.12
elif [ -x "../../.venv/bin/python" ]; then
    PYTHON="../../.venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
    PYTHON=python3
else
    echo "Install Python 3.12 from python.org, then launch again."
    read -r -p "Press Enter to close..."
    exit 1
fi
if "$PYTHON" "../bootstrap.py" --version v2.0 "$@"; then
    exit 0
else
    status=$?
    read -r -p "Launch failed. Press Enter to close..."
    exit "$status"
fi
