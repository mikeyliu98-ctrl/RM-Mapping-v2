#!/usr/bin/env python3
"""Write a README.md index into every code folder of policy_mapping_v2 from module docstrings."""
import ast
import sys
from pathlib import Path

PKG = Path(sys.argv[1]).resolve() / "policy_mapping_v2"
STAGE_NOTES = {
    "app": "Opened by `python -m policy_mapping_v2`. `launch.py` starts Streamlit on port 8505 and `console.py` is the page itself.",
    "workflow": "The controller owns run folders, frozen settings, stage checkpoints and resume. `bridge.py` connects each stage to the five agents in `core/`. `transport.py` and `network.py` send every provider request and keep a receipt of it.",
    "extraction": "Stage 1 converts each PDF page with Docling, repairs unreadable text where it can, and keeps the original page images. Stage 2 (`importer.py`) freezes whole-page inputs and their hashes for the policy agents.",
    "evidence": "Stage 5. Python checks that every quote, page and table cell is really in the source. Agent 5 checks evidence taken from images. Introduced Bills also get clause-level coverage checks.",
    "matching": "Stage 6. Each candidate is compared with every specific Action in its domain, any routed domains and the domain *Other*. Agent 5 then validates the result, and contested cases get independent votes. Under the latest profile, `recall_balance.py` also gives every agreed substantive exclusion one independent inclusion challenge.",
    "closure": "Stage 7. A full search of the source against the candidate ledger. Only new or repaired candidates go back through Stages 5 and 6.",
    "export": "Stage 8 helpers. The workbook itself is written by `core/excel_writer.py` and checked by `core/export_validator.py`.",
    "core": "The five-agent engine that every stage builds on: agent classes, strict Pydantic schemas, deterministic validators, reconciliation and the two-sheet Excel writer. Rule texts and criteria are loaded from `../rules/`.",
    "pdf_content": "The `pdf-content-v1` page/table data model and the OpenAI/Claude adapter helpers used by extraction and transport.",
    "model_catalog": "Model catalogue, pricing estimates and the run-folder naming used by the controller.",
    "local_llm": "Optional. `local_setup.py` downloads and verifies the pinned GGUF model and llama.cpp runtime listed in `local-model.md`, then starts a loopback server. `models/` and `runtime/` hold the downloaded files.",
    "rules": "`profiles.py` builds and freezes a rule profile for each new workflow. The data folders hold the documents it loads.",
    "tools": "Offline utilities. Run each one with `policy_mapping_v2/.venv-macos/bin/python -m policy_mapping_v2.tools.<name> --help` from the parent folder.",
    "tests": "Offline tests make no API calls. Run them with `policy_mapping_v2/.venv-macos/bin/python -m pytest policy_mapping_v2/tests -q` from the parent folder, or double-click `tools/Run Tests.command`.",
}


EXTRA = {"rules": """
## Documents loaded by the profiles

| Folder | Contents | Used by |
|---|---|---|
| [`roadmap/`](roadmap/) | `roadmap_v2_8.md` and `Roadmap_Actions_with_Matching_Criteria_v2.8.xlsx`: the 129 Roadmap Actions with full v2.8 matching criteria. `*_v2.6.*`: the earlier normalized criteria. | v2.8 profiles (current); v2.6/2.7 profiles |
| [`rulebooks/v2.7/`](rulebooks/v2.7/) | Five agent rulebooks (Word), Policy Mapping Rules 2.7 | all v2.7 and v2.8 profiles |
| [`rulebooks/v2.6/`](rulebooks/v2.6/) | The same five rulebooks at 2.6, as Word and as extracted prompt text | `production_v2_6` profile and the core default prompts |
| [`methodology/`](methodology/) | Methodological and Evaluation Note 2.1 and 2.2 (author Ruobin Liu). Human documentation, never sent to an agent as a prompt. | recorded in each profile |
| [`terminology/`](terminology/) | Place for versioned AGROVOC / FAOTERM JSON snapshots. Empty now, so agents use same-document context only. | core terminology service |

Rules 2.7 make the same analytical decisions as 2.6. Version 2.7 adds audit-logging requirements only.
The current profile, `contextual_v2_8_recall_balance`, appends the workflow's versioned supplements to these rulebooks. The supplements live as text in `matching/`, `evidence/`, `closure/` and `rules/proposal_status.py`, and their source files are hashed into the profile.
When a workflow is created, its profile and every source file are copied into `outputs/<run>/profile/`, so a run can always be traced to the exact rules it used.
"""}


def first_line(path):
    doc = ast.get_docstring(ast.parse(path.read_text(encoding="utf-8"))) or ""
    return " ".join(doc.strip().split("\n\n")[0].split())


def folder_readme(folder):
    rel = folder.relative_to(PKG)
    title = f"`{rel.as_posix()}/`"
    init = folder / "__init__.py"
    lines = [f"# {title}", "", first_line(init) if init.exists() else "", ""]
    note = STAGE_NOTES.get(rel.as_posix())
    if note:
        lines += [note, ""]
    files = sorted(p for p in folder.glob("*.py") if p.name != "__init__.py")
    if files:
        lines += ["| File | Lines | Purpose |", "|---|---:|---|"]
        for f in files:
            lines.append(f"| [`{f.name}`]({f.name}) | {len(f.read_text().splitlines())} | {first_line(f)} |")
        lines.append("")
    data = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix not in {".py", ".pyc"}
                  and p.name not in {"README.md", ".DS_Store"})
    if data:
        lines += ["Data files: " + ", ".join(f"[`{p.name}`]({p.name})" for p in data), ""]
    subs = sorted(p for p in folder.iterdir() if p.is_dir() and (p / "__init__.py").exists())
    if subs:
        lines += ["Subfolders: " + ", ".join(f"[`{p.name}/`]({p.name}/README.md) — {first_line(p / '__init__.py')}"
                                            for p in subs), ""]
    extra = EXTRA.get(rel.as_posix())
    if extra:
        lines += [extra.strip(), ""]
    (folder / "README.md").write_text("\n".join(lines).replace("\n\n\n", "\n\n"), encoding="utf-8")
    return rel


skip = {".venv-macos", "outputs", "docs", "cache", "__pycache__", "models", "runtime"}
done = [folder_readme(d) for d in sorted(p for p in PKG.rglob("*") if p.is_dir() and (p / "__init__.py").exists()
                                         and not skip & set(p.relative_to(PKG).parts))]
print("README written for:", ", ".join(str(d) for d in done))
