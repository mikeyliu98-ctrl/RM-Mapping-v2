#!/usr/bin/env python3
"""Write policy_mapping_v2/outputs/README.md: folder layout plus an index of every run."""
import re
import sys
from pathlib import Path

import json

import openpyxl
import yaml

OUT = Path(sys.argv[1]).resolve() / "policy_mapping_v2/outputs"


def manifest(run):
    """Read a run manifest (Markdown with a YAML block, or legacy JSON)."""
    md, js = run / "manifest.md", run / "manifest.json"
    if md.exists():
        block = re.search(r"```yaml\n(.*?)\n```", md.read_text(encoding="utf-8"), re.S)
        return yaml.safe_load(block.group(1)) if block else {}
    return json.loads(js.read_text(encoding="utf-8")) if js.exists() else None


rows = []
for run in sorted(p for p in OUT.iterdir() if p.is_dir() and re.match(r"\d{4}-\d\d-\d\d_", p.name)):
    data = manifest(run)
    if data is None:
        rows.append((run.name, "", "", "creation stopped (no manifest)", "", "", "", ""))
        continue
    country = data.get("country", "")
    status = data.get("status", "")
    docs = sorted({d.get("filename", "") for d in data.get("documents", [])})
    book = next(iter(sorted(run.glob("Policy_Mapping_*.xlsx"))), None)
    actions = targets = ""
    if book:
        try:
            wb = openpyxl.load_workbook(book, read_only=True)
            actions, targets = (wb[name].max_row - 1 for name in wb.sheetnames[:2])
        except Exception:
            pass
    stage_test = bool(data.get("stage_test"))
    rows.append((run.name, country, ", ".join(docs)[:60], status,
                 book.name if book else "", actions, targets, "yes" if stage_test else ""))

lines = ["# `outputs/` — workflow runs", "",
         "Each folder is one workflow run, named `<date>_<time>_<models>`. Finished result workbooks are also",
         "copied here at the top level with the run ID in the filename. `PARTIAL` means the workbook was exported",
         "before omission closure was proven.", "",
         "## Inside a run folder", "",
         "| Item | Contents |", "|---|---|",
         "| `manifest.md` | status of every stage, attempts, documents and page inventory |",
         "| `configuration.md` | frozen settings, models, rule profile hash and code fingerprint |",
         "| `Policy_Mapping_<Country>_vNNN_<date>.xlsx` | the analytical workbook (Policy Actions, Policy Targets) |",
         "| `result-workbook.md` | which workbook copy is current |",
         "| `logbook.md` | append-only, hash-chained event journal; large payloads in `audit-payloads/` |",
         "| `stages/<stage>/attempt-N/` | each stage attempt with a readable `output.md` report |",
         "| `checkpoints/` | per-candidate matching and recovery checkpoints used for resume |",
         "| `profile/` | the frozen rule profile and copies of every rule source it used |",
         "| `inputs/` | uploaded PDFs and reused upstream inputs |",
         "| `calls/`, `requests/` | exact provider requests and response receipts |",
         "| `prepared_images/`, `progress/` | page images sent to models; small progress files for the console |", "",
         "Runs created before 24 November 2026 record paths under `policy_mapping_workflow/v2.0/`; the link of that",
         "name in the parent folder makes those paths resolve here.", "",
         f"## Run index ({len(rows)} runs, generated 24 November 2026)", "",
         "| Run | Country | Document(s) | Status | Workbook | Actions | Targets | Stage-range test |",
         "|---|---|---|---|---|---:|---:|---|"]
for r in rows:
    lines.append(f"| [`{r[0]}`]({r[0]}/) | {r[1]} | {r[2]} | {r[3]} | {r[4]} | {r[5]} | {r[6]} | {r[7]} |")
extra = sorted(p for p in OUT.iterdir() if p.is_dir() and not re.match(r"\d{4}-\d\d-\d\d_", p.name))
if extra:
    lines += ["", "Other folders: " + ", ".join(f"[`{p.name}/`]({p.name}/) (repeatability test series indexes)" for p in extra)]
reports = sorted(p for p in OUT.iterdir() if p.is_file() and p.suffix in {".md"} and p.name != "README.md")
if reports:
    lines += ["", "Reports: " + ", ".join(f"[`{p.name}`]({p.name})" for p in reports)]
(OUT / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
print(len(rows), "runs indexed")
