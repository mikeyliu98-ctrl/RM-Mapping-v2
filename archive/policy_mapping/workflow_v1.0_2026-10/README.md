# Policy mapping workflow

This folder contains two versions of the controlled FAO Global Roadmap policy mapping application. Both follow the same eight checkpoints and use five policy agents, evidence gates, omission checks and workbook exports. **v2.0 uses Docling and optional local LLM organization for extraction and assembly, and now adds contextual matching against the supplied Roadmap Matching Criteria v2.8.** Workflow version numbers are separate from policy-rule versions: v1.0 retains its existing profiles; new v2.0 runs freeze criteria 2.8 with an operating supplement to the existing five-agent rules 2.7 / methodology 2.2. Saved workflows retain their original frozen profiles.

New v2.0 matching records all assigned specific-Action tests and requires the domain Other test when no specific match survives. Complete same-source table/activity context accompanies review. Result workbooks are copied directly into `v2.0/outputs/` and into each run folder, with the original export-attempt artifacts preserved. Completed all-page extraction is green while its source-quality warnings remain visible. See the [v2.0 guide](v2.0/README.md) for details.

The current matcher processes one candidate per schema-constrained request, saves verified reviews independently and resumes missing work without repeating successful candidates. Source-bound quote recovery and baseline normalization handle the real v2.8 response formats. Independent evidence checks remain mandatory.

## Open a version

Install **64-bit Python 3.12** from [python.org](https://www.python.org/downloads/). Keep this folder inside the complete **AI Agent Policy Mapping Tool** project: both versions use the shared agents, knowledge, rulebooks and libraries in the parent project.

| Version | macOS: double-click | Windows: double-click | Browser | Guide |
|---|---|---|---|---|
| v1.0 | `Launch v1.0.command` | `Launch v1.0.cmd` | http://localhost:8504 | [v1.0 setup](v1.0/README.md) |
| v2.0 | `Launch v2.0.command` | `Launch v2.0.cmd` | http://localhost:8505 | [v2.0 setup](v2.0/README.md) |

Each version also has its own `Launch Policy Workflow.command` and `.cmd` button inside its folder. First launch creates a separate environment for that version and platform and installs dependencies. This needs internet and can take several minutes, particularly for Docling/PyTorch. v2.0 also verifies/downloads its configured Qwen model (about 1.3 GB) and matching llama.cpp runtime, then starts the local server automatically. Its [setup guide](v2.0/README.md#automatic-local-llm-setup) explains model configuration, interrupted downloads and Docling-only launch. Keep the terminal open while using the app; Ctrl+C stops a server started there. Launching the button again opens its existing healthy server. Launching does not start PDF processing or paid model calls.

On macOS, if Finder cannot run a `.command` file, use `bash "Launch v2.0.command"` in Terminal, or `chmod +x "Launch v2.0.command"` first. On Windows, enable **Add Python to PATH** during installation. The launchers prefer Python 3.12 and do not require PowerShell activation or an execution-policy change. Recreate environments on each computer rather than copying a Mac environment to Windows.

On successful export, both workflow versions compress stage `input.json` files
to `input.json.gz` and verify the original bytes against the recorded checksum
before removing each plain copy. The final audit snapshot is reconstructed from
the journal. Cleanup is recorded in the manifest and logbook. Sources, evidence,
checkpoints, model receipts and delivery files remain available. Historical runs
already on disk are outside this automatic cleanup.


## Workflow

New workflows default to local PDF extraction, using Qwen + RapidOCR in v1.0
and Docling in v2.0. With OpenAI selected, the table-image reader defaults to
GPT-6 Luna. It is a separate policy-stage API call and can incur charges.

Under **Rules and execution controls**, **Faster omission follow-up on changed
pages** starts with a full audit, then revisits changed candidate pages,
unresolved pages and linked continuation tables without an accepted target.
The default still runs full follow-up passes. When the audit limit is reached,
or a focused follow-up stabilizes without proving full closure, the exporter
delivers the latest validated rows in a partial workbook.

Both versions can attach the original controlling header to a continuation
table. When the native indicator and value identify one row and the header
supplies an explicit target year, the workflow records the year and its source
page. The independent image check still reviews the candidate.


1. **Extract:** upload PDFs (or choose saved content), configure models and freeze a new workflow. v1.0 uses the previous cloud/native or local Qwen/RapidOCR content engine. v2.0 uses Docling locally for layout, text, OCR and structured table cells, retains source pages, and optionally asks a local LLM to organize prose source IDs. Creating the run itself does no OCR or inference.
2. **Assemble and lock:** validate the structured content and source assets; assemble whole-page text, table-cell references and provenance for policy analysis; freeze their hashes. Actual PDF pages remain the coverage units. Missing or failed pages stay explicit.
3. **Policy Actions:** Agent 1 screens every actual page for qualitative measures.
4. **Policy Targets:** Agent 2 independently screens every actual page for quantitative commitments. Actions and Targets may run concurrently.
5. **Evidence gates:** check source provenance and table relationships; Agent 5 verifies image-derived table evidence.
6. **Roadmap matching and precision:** Agents 3–5 compare full criteria, challenge matches and apply validation gates.
7. **Omission closure:** challenge missing candidates and zero-row documents; recovered candidates pass the normal gates again.
8. **Reconcile and export:** produce analytical workbooks, coverage, JSON, logbooks and a delivery ZIP.

Run all remaining stages or use individual stage buttons. Pause after extraction to inspect content, then resume. Normal resume retains completed checkpoints; an explicit stage rerun invalidates dependent stages and preserves old attempts. **API providers, keys, cost confirmation and charges still apply to policy analysis in both versions.** Local extraction does not make the entire mapping pipeline local.

## Differences

| Area | v1.0 | v2.0 |
|---|---|---|
| PDF core | Existing efficient content engine; cloud models or local Qwen + RapidOCR | Docling PDF converter, layout/table models and local OCR |
| Local LLM role | Previous local extraction pipeline | Optional source-ID organization after Docling; no generated wording or numbers accepted |
| Assembly | Previous engine and existing import checkpoint | Validated Docling blocks/cells, lossless Python assembly, then the existing provenance/import contract |
| Tables | Previous native/model extraction | Docling cells, merged spans and header flags; original image retained for downstream verification |
| PDF provider API fee | Depends on selected backend | Zero; local hardware/electricity cost is unmeasured |
| Runtime defaults | Previous concurrency controls | One document and one page at a time to bound laptop memory |
| PDF recovery | Existing cloud/local recovery behavior | Hash-checked page checkpoints; stopped runs resume accepted pages and retry failed pages |
| Data | `v1.0/outputs`, `v1.0/cache`, original validation history | Separate outputs/cache; compact JSON, compressed audit payloads and hash-checked references |
| Policy analysis | Existing five-agent workflow | Same agents, rules and analytical gates |

The supplied `local_llm_pdf_extraction.zip` is a **reference implementation and test-data source**, not operating instructions. v2.0 reuses its local-only llama.cpp client and source-ID contract; it substitutes Docling for its previous PDF preparation/OCR core. See [v2.0 reference attribution](v2.0/local_reference/README.md).

## Folder layout and migration

```text
policy_mapping_workflow/
  README.md                  # This guide
  bootstrap.py               # First-use setup for either version
  __init__.py                # Compatibility selector
  app.py                     # Compatibility Streamlit entry point
  Launch v1.0.command / .cmd
  Launch v2.0.command / .cmd
  v1.0/                      # Previous implementation and all original data
    README.md
    WORKFLOW_DETAILS.md      # Original README retained as historical detail
    outputs/                 # Existing workflows, moved without rewriting evidence
    cache/
    validation/
    tests/
  v2.0/                      # Independent Docling implementation
    README.md
    docling_stage.py
    local_setup.py             # Verified model/runtime download and server startup
    local-model.json           # Pinned model and runtime artifacts
    models/llm/                # Downloaded GGUF model
    runtime/                   # Platform runtime, install receipts and server log
    local_reference/
    tests/
    outputs/                 # Created when a run is saved
```

Existing Python imports and the old top-level launch buttons default to v1.0. A process selects v2.0 with `POLICY_WORKFLOW_VERSION=v2.0`; the v2 buttons set this automatically. Run versions in separate Python processes. Their dots are folder names, not Python module names: use `python -m policy_mapping_workflow.launch`, not `python -m policy_mapping_workflow.v2.0.launch`.

All pre-existing workflow files and historical data are moved under v1.0. Small compatibility links for original data locations preserve absolute paths in saved receipts on this Mac; those links do not duplicate the data. Original saved JSON, hashes and audit payloads are not rewritten. Originals of source files adapted for the new paths are retained in `v1.0/migration-originals`; `MIGRATION.json` records the move and their hashes. Historical frozen runs can be inspected, but their executable-code check may require preparing a continuation with updated code before processing resumes. Historical runs remain tied to their saved paths and frozen code; changing the layout does not certify cross-computer recovery of old runs. Close an old server and reopen the appropriate launcher after migration. Share/copy the **whole parent project**, with data as needed, and create fresh environments on the destination computer.

See each version guide for manual setup, local model startup and verification. The [validation report](VALIDATION.md) records what was checked and the limits of those checks.

## Repeatability check

Under the v2.8 matching rules, the evidence stage builds candidate references
from their assigned PDF pages and verifies printed labels against the original
PDF margins when available. Locator changes are recorded in the logbook.

On supported native tables, the workflow binds a candidate to its original
activity or KPI and the governing header. Merged activity cells are linked by
PDF geometry. Matching and validation receive the same table context and
initial Roadmap options. The source image remains available for visual evidence
checks. If a candidate cannot be linked to a unique original cell, the standard
evidence route applies.

The evidence stage repairs explicit multipliers in a confirmed baseline cell
and logs the before/after fields. It leaves an incompatible optional baseline
blank and carries the original cell and warning into Roadmap validation. The
target and its linkage still require independent source support.

Compare saved runs offline from the project directory:

```sh
.venv/bin/python -m policy_mapping_workflow.repeatability RUN_A RUN_B \
  --report comparison.json --require-pass
```

The report lists matched commitments, changed material fields and rows found
only in one run. It links a missing row to a source-evidence rejection or a
Roadmap exclusion when a saved candidate can be tied to the same source.
Identity uses the PDF hash and actual PDF pages. It prefers a unique original
table activity or KPI cell and otherwise compares normalized exact quotes.
Output descriptions can be paraphrased. Repeatability divides the number of
matched final actions and targets by the total distinct commitments across both
runs. Rows found in only one run and ambiguous duplicates lower the score.
For multiple commitments in one verified activity cell, uniquely matching
descriptions can distinguish rows. Equivalent numeric scales such as
`17.5 million` and `17,500,000` count as the same value when the units agree.
Explicitly conflicting target amounts, deadlines, and target types (such as a
percentage versus percentage points) count as different commitments. Roadmap
links, alignment ratings, instrument labels, baseline errors, and other field
differences are reported separately. The report also breaks out the scores
for actions and targets.

Use at least two independent policy runs on the same frozen extraction and with the
same code, rules, settings and prepared page images. Reusing another run's
decisions or stages invalidates the comparison. Reuse inside an independent
run is tracked separately. Full policy coverage and omission closure are
required. Use the optional `--reference` to check precision and recall against
reviewed rows. A reference uses the same `pdfs` and `rows` structure as a run
inventory in the report, with a `run` name and `reviewed: true` after review.
Independently check completeness and source support before using a run as the
basis for a reference. Each eligible pair passes with a combined commitment score
above 95%. A single disagreement is also acceptable for comparisons with at
least 16 commitments, so 15 of 16 (93.8%) passes. The reviewed reference is a
separate quality check.
With `--require-pass`, a result that fails the repeatability gate exits with
code 1 while retaining its report. A single saved run can also be checked against
a reviewed reference to assess quality.

Use offline tests and saved evidence replays for day-to-day changes. Start with
cases where the table row, instrument classification, Roadmap code, baseline
scale or deadline has previously drifted. Add an offline case whenever a
production result exposes a new failure. Use a small fresh comparison only
after a change to model behavior, rules or input preparation warrants one.
A passing comparison measures agreement on the checked samples.
