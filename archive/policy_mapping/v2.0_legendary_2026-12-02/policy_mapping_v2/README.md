# Policy mapping workflow v2

Extracts **policy actions** and **policy targets** from government policy PDFs and matches each one to the
**FAO Global Roadmap** (129 Actions in 10 domains, matching criteria v2.8). The result is an evidence-backed
Excel workbook with two sheets, *Policy Actions* and *Policy Targets*, plus a complete audit trail.

This folder is self-contained: code, rules, tests, run outputs and the Python environment all live here.

## Start

| | macOS | Windows |
|---|---|---|
| Open the workflow | double-click **Launch Policy Mapping.command** | double-click **Launch Policy Mapping.cmd** |
| Browser address | http://localhost:8505 | http://localhost:8505 |

The first launch creates `.venv-macos` (or `.venv-windows`) and installs `requirements.txt`; this needs internet
and Python 3.12. Keep the terminal window open while you work; Ctrl+C stops the app. Launching never starts
PDF processing or paid model calls on its own.

From a terminal in the parent folder:

```sh
policy_mapping_v2/.venv-macos/bin/python -m policy_mapping_v2            # open the console
python3 policy_mapping_v2/bootstrap.py --setup-only                       # install / verify only
policy_mapping_v2/.venv-macos/bin/python -m pytest policy_mapping_v2/tests -q   # offline tests, no API calls
```

API keys are entered in the console or kept in `.streamlit/secrets.toml` (never committed or logged).

## The eight stages

| # | Stage | Who | Code |
|---|---|---|---|
| 1 | Extract PDF content (layout, OCR, table cells, page images) | Docling, local | [`extraction/`](extraction/) |
| 2 | Assemble and lock the page inputs and their hashes | Python | [`extraction/importer.py`](extraction/importer.py) |
| 3 | Find qualitative **policy actions** on every page | Agent 1 | [`core/agents/`](core/agents/), [`workflow/bridge.py`](workflow/bridge.py) |
| 4 | Find quantitative **policy targets** on every page (runs alongside 3) | Agent 2 | same |
| 5 | Evidence gates: quotes, page provenance, tables, legislative clauses | Python + Agent 5 | [`evidence/`](evidence/) |
| 6 | Roadmap matching and adversarial validation | Agents 3, 4, 5 | [`matching/`](matching/) |
| 7 | Omission search; missed measures go back through 5–6 | Agent 5 | [`closure/`](closure/) |
| 8 | Reconcile and export the workbook, logbook and reports | Python | [`export/`](export/), [`core/`](core/) |

[`workflow/controller.py`](workflow/controller.py) runs the stages, saves a verified checkpoint after each one,
and supports pausing, resuming, single-stage reruns, stage-range tests and repeatability series.
Every stage writes a readable `output.md` report (*Files → Stage reports* in the console).

**Principle:** discover broadly (Agents 1–2), adjudicate strictly (Agents 3–4), challenge everything (Agent 5),
and let Python — not a model — prove page coverage, provenance and reconciliation.

## Folder map

```text
policy_mapping_v2/
  README.md                  this guide
  Launch Policy Mapping.*    double-click launchers (macOS / Windows)
  bootstrap.py               first-use environment setup, then launch
  requirements.txt           Python dependencies
  paths.py                   every folder location, defined once
  app/                       Streamlit console and launcher
  workflow/                  run controller, checkpoints, logbook, provider transport, scheduling
  extraction/                Stages 1-2 (Docling, OCR repair, table geometry, import lock)
  evidence/                  Stage 5 (source evidence, quotes, legislative clause coverage)
  matching/                  Stage 6 (v2.8 criteria, per-candidate reviews, Agent 5 votes, recovery)
  closure/                   Stage 7 (omission search and repairs)
  export/                    Stage 8 (workbook copies, export schema)
  core/                      five-agent engine: Agents 1-5, schemas, reconciliation, Excel writer
  pdf_content/               pdf-content-v1 data model and provider adapters
  model_catalog/             model catalogue, pricing and run-folder helpers
  local_llm/                 optional local llama.cpp organizer: settings, model, runtime
  rules/                     rule profiles + rulebooks, methodology, Roadmap criteria (the "knowledge")
  tools/                     offline utilities: repeatability, run archiving, text-repair probe
  tests/                     offline test suite (520 tests, no API calls)
  docs/                      validation history, detailed behaviour reference, reorganisation record
  outputs/                   one folder per workflow run, plus copies of every result workbook
  cache/                     model catalogue and pricing snapshots
  .streamlit/                console theme and (local, private) API secrets
```

Each folder has its own `README.md` listing its files and what they do.

## Results

Every run is a folder in [`outputs/`](outputs/) named `<date>_<time>_<models>`. The finished workbook is copied to
`outputs/` (with the run ID in its name) and into the run folder; `result-workbook.md` points to the current copy.
A workbook with `PARTIAL` in its name was exported before omission closure was proven. See
[`outputs/README.md`](outputs/README.md) for the layout of a run folder.

## Rules and criteria

New workflows freeze the profile `contextual_v2_8_recall_balance`: Policy Mapping Rules 2.7 (five agent
rulebooks), Methodological Note 2.2 and the Roadmap Matching Criteria v2.8, plus the workflow's own versioned
supplements. It is `contextual_v2_8_clause_coverage` plus the recall-balance supplement
([`matching/recall_balance.py`](matching/recall_balance.py), see
[`docs/changes/recall-balance-v1.md`](docs/changes/recall-balance-v1.md) and
[`recall-balance-v2.md`](docs/changes/recall-balance-v2.md)). Earlier profiles remain loadable
for historical runs, and runs frozen under them replay unchanged. See [`rules/README.md`](rules/README.md).

To check a run against the Livestock Bill benchmark, score its workbook offline with
`python -m policy_mapping_v2.tools.benchmark_score RUN.xlsx [RUN2.xlsx ...]`.

## Costs and data

Stages 1–2 and 8 run locally. Stages 3–7 send page text and selected page images to the chosen provider
(OpenAI, Anthropic or a local llama.cpp server) and can incur charges; the console shows the potential cost and
asks for confirmation, and every request and response is receipted in the run folder.

## Older workflows

Previous tools and versions are in [`../archive/`](../archive/README.md). This package does not import anything
from the archive. Runs created before the 24 November 2026 reorganisation open normally (their saved paths
resolve through the `policy_mapping_workflow` link in the parent folder); to continue one with the current code,
use **Prepare policy continuation**.

Detailed behaviour notes for every safeguard are in [`docs/workflow-reference.md`](docs/workflow-reference.md).
