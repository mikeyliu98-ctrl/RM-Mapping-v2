#!/bin/bash
# Double-click to run the offline test suite (no API calls). The result is shown here
# and saved to tools/last-test-run.log.
cd "$(dirname "$0")/../.."
PY=policy_mapping_v2/.venv-macos/bin/python
if [ ! -x "$PY" ]; then
    echo "Open the workflow once with 'Launch Policy Mapping.command' to create the environment first."
    read -r -p "Press Enter to close..."; exit 1
fi
PYTHONDONTWRITEBYTECODE=1 "$PY" -m pytest policy_mapping_v2/tests -q -p no:cacheprovider -rfE 2>&1 \
    | tee policy_mapping_v2/tools/last-test-run.log
read -r -p "Finished. Press Enter to close..."
