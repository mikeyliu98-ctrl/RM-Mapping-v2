---
name: policy-mapping-agent
description: Map government policy PDFs (laws, bills, regulations, plans, strategies) to the 129 FAO Global Roadmap Actions in agent mode, with no API calls - one PDF or every PDF in a folder, results in an output folder inside it. Use when asked to map policy documents, extract policy actions or targets, use agent mode, or continue an agent-mode batch.
---

# Policy mapping agent (agent mode, Claude Code plugin)

This plugin carries the `agent_mode/` folder of the RM-Mapping-v2 repository, unchanged, at
`${CLAUDE_PLUGIN_ROOT}/agent_mode`. It updates with the repository, so never copy or edit its files.

1. Read and follow `${CLAUDE_PLUGIN_ROOT}/agent_mode/AGENT_MODE.md` exactly. Wherever it writes a path that starts
   with `agent_mode/`, use `${CLAUDE_PLUGIN_ROOT}/agent_mode/` instead.
2. Python: the scripts need Python 3.10+ with `pdfplumber` and `openpyxl`. If the session is in the RM-Mapping-v2
   repository and `policy_mapping_v2/.venv-macos/bin/python` exists, use it. Otherwise use
   `${CLAUDE_PLUGIN_DATA}/venv/bin/python`, creating it once if it is missing:
   `python3 -m venv "${CLAUDE_PLUGIN_DATA}/venv" && "${CLAUDE_PLUGIN_DATA}/venv/bin/python" -m pip install -r "${CLAUDE_PLUGIN_ROOT}/agent_mode/requirements.txt"`
3. For a folder of PDFs: `batch.py start "<FOLDER>"`, then follow the `NEXT:` lines until `BATCH COMPLETE`.
   Results go in `<FOLDER>/output/`. Never write anything inside `${CLAUDE_PLUGIN_ROOT}`.
4. Never call a paid model API and never start the API workflow in `policy_mapping_v2/`.
