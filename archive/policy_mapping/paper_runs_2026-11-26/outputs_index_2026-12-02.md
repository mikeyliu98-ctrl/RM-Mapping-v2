# `outputs/` — active workflow runs

Each folder is one workflow run, named `<date>_<time>_<models>`. Finished result workbooks are also
copied here at the top level (61 workbooks currently present, including historical exports).
`PARTIAL` means the workbook was exported before omission closure was proven.

> **Archived runs:** 78 earlier runs from 2026-10-30 through 2026-11-25 (plus 3 repeatability series)
> were archived to `../archive/policy_mapping/runs_2026-10-30_to_2026-11-25/` on 2026-12-02.
> Move any archived run folder back into `outputs/` to reopen it in the console.

## Inside a run folder

| Item | Contents |
|---|---|
| `manifest.md` | status of every stage, attempts, documents and page inventory |
| `configuration.md` | frozen settings, models, rule profile hash and code fingerprint |
| `Policy_Mapping_<Country>_vNNN_<date>.xlsx` | the analytical workbook (Policy Actions, Policy Targets) |
| `result-workbook.md` | which workbook copy is current |
| `logbook.md` | append-only, hash-chained event journal; large payloads in `audit-payloads/` |
| `stages/<stage>/attempt-N/` | each stage attempt with a readable `output.md` report |
| `checkpoints/` | per-candidate matching and recovery checkpoints used for resume |
| `profile/` | the frozen rule profile and copies of every rule source it used |
| `inputs/` | uploaded PDFs and reused upstream inputs |
| `calls/`, `requests/` | exact provider requests and response receipts |
| `prepared_images/`, `progress/` | page images sent to models; small progress files for the console |

## Active run index (15 runs, generated 2 December 2026)

| Run | Country | Document(s) | Status | Workbook | Actions | Targets | Stage-range test |
|---|---|---|---|---|---:|---:|---|
| [`2026-11-26_09-25-31_gpt-6-luna+docling-local`](2026-11-26_09-25-31_gpt-6-luna+docling-local/) | kenya | Kenya Vision 2030.pdf, The Livestock Bill 2024.pdf | completed_with_warnings | Policy_Mapping_kenya_v001_2026-11-26_PARTIAL.xlsx | 262 | 14 |  |
| [`2026-11-26_11-06-13_gpt-6-luna+docling-local`](2026-11-26_11-06-13_gpt-6-luna+docling-local/) | Kenya | Kenya Vision 2030.pdf, The Livestock Bill 2024.pdf | interrupted |  |  |  |  |
| [`2026-11-26_11-48-20_gpt-6-luna`](2026-11-26_11-48-20_gpt-6-luna/) | Kenya | Kenya Vision 2030.pdf, The Livestock Bill 2024.pdf | completed | Policy_Mapping_Kenya_v001_2026-11-26.xlsx | 276 | 15 | yes |
| [`2026-11-26_13-33-55_gpt-6-luna+docling-local`](2026-11-26_13-33-55_gpt-6-luna+docling-local/) | Kenya | Kenya Vision 2030.pdf | completed | Policy_Mapping_Kenya_v001_2026-11-26.xlsx | 34 | 18 |  |
| [`2026-11-26_14-17-48_gpt-6-luna`](2026-11-26_14-17-48_gpt-6-luna/) | Kenya | Kenya Vision 2030.pdf | completed | Policy_Mapping_Kenya_v001_2026-11-26.xlsx | 39 | 19 |  |
| [`2026-11-26_15-48-25_gpt-6-luna`](2026-11-26_15-48-25_gpt-6-luna/) | Kenya | Kenya Vision 2030.pdf | completed | Policy_Mapping_Kenya_v001_2026-11-26.xlsx | 37 | 16 |  |
| [`2026-11-26_17-52-01_gpt-6-luna`](2026-11-26_17-52-01_gpt-6-luna/) | Kenya | Kenya Vision 2030.pdf | completed | Policy_Mapping_Kenya_v001_2026-11-26.xlsx | 48 | 21 |  |
| [`2026-11-26_18-17-42_gpt-6-luna`](2026-11-26_18-17-42_gpt-6-luna/) | Kenya | Kenya Vision 2030.pdf | ready |  |  |  |  |
| [`2026-11-26_18-18-09_gpt-6-luna`](2026-11-26_18-18-09_gpt-6-luna/) | Kenya | Kenya Vision 2030.pdf | ready |  |  |  | yes |
| [`2026-11-26_18-18-10_gpt-6-luna`](2026-11-26_18-18-10_gpt-6-luna/) | Kenya | Kenya Vision 2030.pdf | completed | Policy_Mapping_Kenya_v001_2026-11-26.xlsx | 47 | 16 | yes |
| [`2026-11-26_18-18-11_gpt-6-luna`](2026-11-26_18-18-11_gpt-6-luna/) | Kenya | Kenya Vision 2030.pdf | completed | Policy_Mapping_Kenya_v001_2026-11-26.xlsx | 42 | 19 | yes |
| [`2026-11-26_20-44-24_gpt-6-luna+docling-local`](2026-11-26_20-44-24_gpt-6-luna+docling-local/) | Kenya | The Livestock Bill 2024.pdf | completed | Policy_Mapping_Kenya_v001_2026-11-26.xlsx | 267 | 0 |  |
| [`2026-11-26_21-29-23_gpt-6-luna`](2026-11-26_21-29-23_gpt-6-luna/) | Kenya | The Livestock Bill 2024.pdf | ready |  |  |  | yes |
| [`2026-11-26_21-29-26_gpt-6-luna`](2026-11-26_21-29-26_gpt-6-luna/) | Kenya | The Livestock Bill 2024.pdf | completed | Policy_Mapping_Kenya_v001_2026-11-26.xlsx | 263 | 0 | yes |
| [`2026-11-26_21-29-30_gpt-6-luna`](2026-11-26_21-29-30_gpt-6-luna/) | Kenya | The Livestock Bill 2024.pdf | completed | Policy_Mapping_Kenya_v001_2026-11-26.xlsx | 255 | 0 | yes |

Other folders: [`repeated_tests/`](repeated_tests/) (active repeatability test series indexes)
