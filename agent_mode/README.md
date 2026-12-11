# `agent_mode/`: policy mapping with a coding agent, no API calls

A coding agent (Claude Code, Codex, Antigravity or another) does the model work of the five agents; Python
scripts do the rest. It is for cheap first passes and screening new documents. The API workflow in
`policy_mapping_v2/` stays the reference for benchmark and publication runs.

**To use it:** open this repository folder in your coding agent and say, for example,
"use agent mode to map the PDFs in ~/Documents/Kenya". The agent reads `AGENTS.md`, which points it to
[`AGENT_MODE.md`](AGENT_MODE.md). Results go into an `output` folder inside the folder you named (created if
missing): one sub-folder per PDF with its workbook and review workbook, plus `batch_summary.md`.

First time only: `policy_mapping_v2/.venv-macos/bin/python -m pip install -r agent_mode/requirements.txt`.

| File | What it does |
|---|---|
| [`AGENT_MODE.md`](AGENT_MODE.md) | Instructions the agent follows, the same for every tool |
| `requirements.txt` | Python packages the scripts need |
| `scripts/batch.py` | Folder batches: finds the PDFs, makes `output/`, says which document and step come next, writes the summary |
| `scripts/pm.py` | One document: page text, quote checks, gates, ledger, workbook (from the policy-roadmap-mapping skill 1.2) |
| `scripts/pmlib/` | `pm.py`'s modules: PDF pages, quotes, Roadmap criteria, ledger, export |
| `references/` | Rules the agent applies (paper baseline `contextual_v2_8_recall_balance`, frozen text) and the 129 Roadmap Actions; `provenance.md` says where they come from |
| `tests/test_batch.py` | Offline tests for folder batches |

## Output folder layout

```text
<your folder>/
  Some Law 2024.pdf
  Another Plan.pdf
  output/
    batch.json                     list of documents (do not edit)
    batch_summary.md               rows per document, links to the workbooks
    Some_Law_2024/
      Policy_Mapping_Some_Law_2024.xlsx          Policy Actions + Policy Targets (paper format)
      Policy_Mapping_Some_Law_2024_review.xlsx   every candidate, decision and reason
      work/                        pm.py's saved progress (page text, ledger)
```

## Where it stands (agent-mode-1 plan)

This is the first part of [`policy_mapping_v2/docs/plans/agent-mode-1.md`](../policy_mapping_v2/docs/plans/agent-mode-1.md):
the skill's scripts and frozen rules moved into the repository, instructions any agent can follow, and folder
batches. Changes from the skill 1.2: the `NEXT:` lines repeat the Python in use instead of a bare `python3`,
and `batch.py` is new. Still to do from the plan: import the workflow's gates and Excel writer instead of copies,
generate the rules from a profile, the fingerprint test and the 1.3 behaviour changes.

This folder sits outside `policy_mapping_v2/` on purpose: the workflow fingerprints every `.py` file in its
package, so code here does not change the workflow's code hash and unfinished API runs stay resumable.

Run the tests with `python -m pytest agent_mode/tests -q` (offline, no model calls).
