# Validation — 30 October 2026

Checked on macOS with Python 3.12.14. No paid policy-provider requests were made.

| Check | Result |
|---|---|
| Relocated v1.0 regression suite | **241 passed**; existing tests updated for relocated file paths and the compatibility launcher |
| Current v2.0 extraction, creation, automatic setup, controller, launch and UI suite | **93 passed** |
| Real Docling 2.145.0 conversion: ZIP native benchmark | **Passed**: one page, one structured table, original page image and successful policy import |
| Real Docling 2.145.0 conversion: ZIP scanned benchmark | **Passed** with full-page RapidOCR: one page, 356 extracted characters, numeric year retained and successful policy import |
| Supplied real Docling page-40 table export | **Passed** strict schema validation, original page number, bounding-box origin conversion and merged-cell span checks |
| Browser interfaces | v1.0 startup/regression tests passed; v2.0 upload and saved-extraction views rendered without exceptions |
| Version launch isolation | v1.0 uses 8504; v2.0 uses 8505, its own app path and process environment |
| Windows bootstrap | Simulated Windows and macOS path/setup tests passed; Windows `.cmd` launchers supplied |
| Stop/recovery and failures | Completed pages reused after stop, failed pages retried, all-failed documents blocked, changed page assets rejected |
| Local model proposals | Malformed, missing, invented, duplicate or reordered IDs are rejected; Docling wording and numbers retained |
| Automatic model/runtime setup on this Mac | Qwen3 1.7B Q4_K_M and llama.cpp b12004 downloaded, SHA-256 verified and installed in v2.0; server started on loopback |
| Live local Qwen inference | Passed a prose source-ID grouping check with exact wording and numbers preserved |
| Repeat startup without download access | Existing model/runtime verified and reused; no download request required |
| Output-size benchmark | Audit storage 84.5% smaller; combined JSON/log storage 55.7% smaller on the synthetic offline comparison |
| Storage integrity and export | Gzip payloads round-trip with canonical hash checks; full snapshots expand exactly; one-click and pause/resume produce identical analytical rows |
| Actual nutrition-strategy regression | Fresh local extraction/import: all 9 pages available; pages 4 and 7 validate successfully; crop header context links to PDF page 3 and livestock context to PDF page 6 |
| Context evidence integrity | Reader/auditor inputs contain primary and header images; altered context pixels or header associations invalidate visual proofs |
| Partial diagnostic export | Real screened-page counts and draft counts remain distinct from validated rows; unresolved page IDs and earliest evidence failure are preserved |

The native benchmark has chart/image content and is truthfully marked **partial** because source images do not establish complete textual transcription. Passing these smoke checks does not certify extraction accuracy or zero omissions. The scanned smoke check confirms OCR execution, some numeric preservation and import compatibility; it is not an exhaustive OCR benchmark.

The original migration did not have a local model server. The automatic-setup update now installs a verified Qwen3 1.7B Q4_K_M model and the official llama.cpp b12004 runtime into this Mac's v2.0 folders. A real local inference request passed source-ID validation with wording and numbers preserved. This is a startup/integration smoke check, not a broad model-quality evaluation. The smaller laptop default is distinct from the Qwen3.6 35B model in the supplied Windows reference.

**Native Windows execution was not available**; runtime selection, installation paths and server arguments were tested through simulated-platform tests. A first native Windows run remains necessary. No new full eight-stage run with paid policy models was performed; downstream behavior remains covered by the retained v1.0 regressions and the extraction/import checks.

Machine-readable results and representative real Docling artifacts are under [v2.0/validation](v2.0/validation/). The artifacts were generated in a temporary test environment; absolute paths in those diagnostic manifests describe that validation environment. They are examples, not saved production runs. The original Docling validation caches and temporary Python environments are not included in the source. The managed local LLM model and runtime are now stored under `v2.0/models` and `v2.0/runtime`; these downloaded directories are excluded from Git. On another computer the launcher creates the platform environment and downloads missing verified assets.

The migration script checks there is no active workflow lock, moves the complete original directory into `v1.0`, and compares original file inode, size and modification time before adapting source paths. Original copies of adapted source files remain under `v1.0/migration-originals`. Existing evidence payloads and saved-run manifests are not rewritten. `MIGRATION.json` records the completed migration.

## Contextual matching 2.8 and visible workbook update

The initial matching-2.8 update passed 81 tests. New tests cover the exact supplied
v2.8 workbook hash, isolated frozen criteria, complete assigned domain tests,
mandatory Other fallback, actual offline end-to-end specific and Other exports,
same-source context, authoritative table/header images, baseline multipliers,
the actual green 9/9 extraction tile and verified top-level workbook copies.
Existing v1.0 files and legacy profile loaders were not changed. No new paid
analysis was run. See [verification](v2.0/validation/matching-v28/README.md).

## Repairs from the first live v2.8 failure

The installed suite now passes 93 tests, including real API aliases, original
table-cell quote repairs, singleton required-ID schemas, per-candidate restart
and tamper refusal, and fatal source-audit error propagation. Replayed provider
receipts yielded 52 complete reusable judgments in the original 75-candidate
snapshot. No missing judgment was filled or guessed. A recovery workflow reuses
the nine-page extraction and both complete screening branches; independent
evidence, remaining matching, precision validation and omission checks still
need to run. See [live-repair verification](v2.0/validation/live-repair/README.md).
