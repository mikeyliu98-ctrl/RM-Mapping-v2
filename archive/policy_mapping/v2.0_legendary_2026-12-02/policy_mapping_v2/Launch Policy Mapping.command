#!/bin/bash
# macOS: double-click to open this archived legendary policy mapping workflow.
set -eu
cd "$(dirname "$0")"
ARCHIVE_PARENT="$(cd .. && pwd)"
SHARED_VENV="$ARCHIVE_PARENT/../../../policy_mapping_v2/.venv-macos/bin/python"

if [ -x ".venv-macos/bin/python" ]; then
    PYTHON=".venv-macos/bin/python"
    if "$PYTHON" bootstrap.py "$@"; then
        exit 0
    else
        status=$?
        read -r -p "Launch failed. Press Enter to close..."
        exit "$status"
    fi
elif [ -x "$SHARED_VENV" ] && [ $# -eq 0 ]; then
    echo "Opening archived v2.0_legendary_2026-12-02 at http://localhost:8505. Keep this window open; Ctrl+C stops it."
    cd "$ARCHIVE_PARENT"
    if PYTHONPATH="$ARCHIVE_PARENT" "$SHARED_VENV" -m policy_mapping_v2; then
        exit 0
    else
        status=$?
        read -r -p "Launch failed. Press Enter to close..."
        exit "$status"
    fi
fi

if command -v python3.12 >/dev/null 2>&1; then
    PYTHON=python3.12
elif [ -x "$SHARED_VENV" ]; then
    PYTHON="$SHARED_VENV"
elif [ -x "/opt/homebrew/bin/python3.12" ]; then
    PYTHON="/opt/homebrew/bin/python3.12"
elif [ -x "/Library/Frameworks/Python.framework/Versions/3.12/bin/python3.12" ]; then
    PYTHON="/Library/Frameworks/Python.framework/Versions/3.12/bin/python3.12"
elif command -v python3 >/dev/null 2>&1; then
    PYTHON=python3
else
    echo "Install Python 3.12 from python.org, then launch again."
    read -r -p "Press Enter to close..."
    exit 1
fi
if "$PYTHON" bootstrap.py "$@"; then
    exit 0
else
    status=$?
    read -r -p "Launch failed. Press Enter to close..."
    exit "$status"
fi
