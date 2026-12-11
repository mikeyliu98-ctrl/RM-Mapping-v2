#!/bin/zsh
set -eu
cd "${0:A:h:h}"
exec .venv/bin/python -m policy_mapping_workflow.launch
