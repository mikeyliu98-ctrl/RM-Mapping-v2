# `tools/`

Offline command-line utilities (repeatability, run archiving, text-repair probe).

Offline utilities. Run each one with `policy_mapping_v2/.venv-macos/bin/python -m policy_mapping_v2.tools.<name> --help` from the parent folder.

| File | Lines | Purpose |
|---|---:|---|
| [`archive_runs.py`](archive_runs.py) | 108 | Archive explicitly selected inactive runs, verifying every byte before cleanup. |
| [`benchmark_score.py`](benchmark_score.py) | 193 | Score run workbooks against the Livestock Bill accuracy benchmark, offline. |
| [`cache_report.py`](cache_report.py) | 184 | Prompt-cache share and cost per stage for one or more run folders. |
| [`repeatability.py`](repeatability.py) | 450 | Measure repeatability of final policy commitments and report field differences. |
| [`validate_text_repair.py`](validate_text_repair.py) | 85 | Offline regression probe using saved Docling pages and the original PDF. |

Data files: [`Run Tests.command`](Run Tests.command), [`last-test-run.log`](last-test-run.log)
