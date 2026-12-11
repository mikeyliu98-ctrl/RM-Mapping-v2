# Prompt: run-storage-1 — make finished workflow runs small without losing their audit value

*Paste everything below the line into Claude Code (VS Code extension or terminal) opened at
`~/Documents/Codex/AI Agent Policy Mapping Tool/`. It needs the real files and the Mac's test suite,
so it is not meant for a claude.ai chat.*

---

## Your role and the ground rules

You are working on `policy_mapping_v2/`, the FAO Global Roadmap policy-mapping workflow (git repo,
Python package, Streamlit console on port 8505). Before anything else, read `AGENTS.md` in the root
and `policy_mapping_v2/AGENTS.md`, then `policy_mapping_v2/README.md` and
`policy_mapping_v2/tools/README.md`. Their rules apply throughout. The ones that matter most here:

- Never start anything that calls a paid model. This task needs no model calls at all.
- Never print, log or commit `policy_mapping_v2/.streamlit/secrets.toml`.
- Ask before deleting or moving any of the user's files. Your own scratch files are fine.
- Don't edit code while a run is active: check that nothing listens on port 8505 and that no run folder
  changed in the last 30 minutes. `.run.lock` files stay behind after runs end, so a lock file
  alone does not mean a run is active.
- Don't edit anything inside an existing run folder. Work on copies only (see Phase 3).
- Don't commit or push unless the user asks.
- This is a storage change, not a rule change. It must not alter a single byte that is sent to a model,
  any rule profile, or any exported workbook.

**Before Phase 1:** `git status` will show many uncommitted changes (the 8 Dec prompt-cache-v1 work).
Don't mix this task into them. Stop and ask the user to either commit that work first or let you
create a branch `run-storage-1` on top of it. Then run the full offline test suite once
(`tools/Run Tests.command`, or the pytest command in `policy_mapping_v2/AGENTS.md`) and record the
count. 849 passed is expected after prompt-cache-v1. If the count differs, report it before going on.

## Why (measured 11 Dec 2026)

A finished law run (`2026-11-26_21-29-30_gpt-6-luna`) takes **869 MB in 10,925 files**. The workbook
it delivers is about 100 KB. A plan run (`17-52-01`) takes about 440 MB in 5,436 files.

| Folder | Law run | What it is |
|---|---|---|
| `requests/` | 268 MB, 890 `.md.gz` | One file per model request, averaging 518 KB raw. Each one repeats the full rule text and Roadmap criteria. |
| `audit-payloads/` | 254 MB, 8,553 `.md.gz` | Content-addressed logbook attachments (`workflow/logbook.py` `DurableAuditLogger`). By top-level key: candidate_id 90 MB, access_programs 40 MB (890), candidate 32 MB, atomic_measure 25 MB, content 23 MB (890, probably request messages again), agent_5_validation 17 MB, evidence_quote 8 MB, error 1 MB (890). |
| `logbook.md` | 102 MB, 73,739 lines | Hash-chained journal; 15,987 references to audit payloads. |
| `checkpoints/` | 94 MB, 399 `.md` | Resume state per candidate. |
| `calls/` | 88 MB, 891 `.md` | Call receipts and replies. |
| `stages/` | 36 MB | Stage reports and the stage workbook. |
| `inputs/`, `prepared_images/`, `profile/` | 12 + 12 + 5 MB | The PDF and its import, page images, and the frozen profile (identical in all six paper runs). |

Three suspected problems:
1. The same content is stored more than once: the requests appear in `requests/` and again in
   `audit-payloads/`, and candidate data appears in the payloads, the checkpoints and the stage reports.
2. Files outlive their purpose: checkpoints, page images and progress files are useless once a run has
   finished and its export has passed validation.
3. Every file is compressed on its own, so the repeated rule text is never shared. As a test, 150
   requests took 52 MB as separate `.gz` files and 10 MB as one `zstd -19 --long=27` stream. The
   thousands of small files also slow iCloud Drive sync and cause the "… 2.md" conflict copies.

Treat 1 and 2 as hypotheses. Phase 1 proves or disproves them.

## What must survive compaction

These are the audit and reproducibility guarantees that justify the workflow. Keep all of them:

- the final workbook, `manifest.md`, `configuration.md` and `result-workbook.md`, readable as plain files;
- the frozen profile and the input PDF, so the run can be understood and replayed;
- every model request and reply, exactly. Replay, `tools/cache_report.py`, `tools/repeatability.py` and
  the planned agent-mode alignment check (`docs/plans/agent-mode-1.md`) depend on them;
- the logbook's hash chain. Every payload it references must still resolve and verify through
  `read_audit_payload`, and tampering must still be detected;
- reversibility: `expand` restores the original folder byte for byte, except files the user has agreed to drop.

## Phase 1: measure (read-only)

Write `tools/run_inventory.py`. Given a run folder, it reports:
- size and file count per top-level item;
- **exact duplication**: hash the decompressed content of every file in `requests/`, `audit-payloads/`,
  `calls/`, `checkpoints/` and `stages/`, then report identical content stored in more than one place.
  Also report near-duplication where it's cheap to find, for example a request body contained
  verbatim inside an audit payload's `content`/`input` field;
- which code reads and writes each folder. Start from this grep result and confirm each entry:
  `workflow/{logbook,transport,bridge,controller,policy_resume,policy_cache,stage_ranges,stage_progress,stage_reports,audit_inputs,errors}.py`,
  `core/orchestrator.py`, `app/console.py`, `matching/{matching_v28,matching_checkpoints,mapping_recovery}.py`,
  `closure/omission_checkpoints.py`, `export/proposal_export.py`, `extraction/{pdf_stage,docling_stage}.py`,
  `rules/profiles.py`, `tools/{repeatability,cache_report,archive_runs}.py`, `local_llm/local_reference/client.py`;
- whether a folder is needed after the run has finished: by resume, the console's reopen and stage
  review views, the export validator, `cache_report`, `repeatability`, or logbook verification;
- the compression achieved for the whole run by (a) the current format, (b) one `tar` stream with stdlib
  `lzma` (try presets 6 and 9e with a large dictionary), and (c) `zstandard` with long-distance
  matching, if it's installed. Report sizes and the time to pack and to read one file back. The venv is
  Python 3.12, so stdlib has no zstd. Don't add a dependency unless the gain over lzma is large;
  if it is, report it as a decision for the user.

Run it on **copies** of one law run and one plan run. The originals are in
`archive/policy_mapping/paper_runs_2026-11-26/runs/` and are read-only for this task. Copy them to a
scratch folder outside iCloud (for example `/tmp/run-storage-1/`), or ask the user where to put them.

## Phase 2: plan, then stop

Write `policy_mapping_v2/docs/plans/run-storage-1.md`. It contains:
- the measured findings, with numbers;
- a **retention table**: every folder or file type marked *keep as a plain file*, *keep, packed*,
  *drop after a verified finish*, or *stop writing a duplicate*, each with the reason and the code
  that reads it;
- the design (below), the readers that must change, how fingerprints are affected, the tests, and the
  expected size per law and plan run;
- **decisions for the author**, each with your recommendation. At least:
  1. Drop checkpoints, page images and progress files after a verified finish, or keep them packed?
  2. Keep each profile and PDF inside the run (self-contained, about 17 MB per run), or once in a shared
     store looked up by hash (smaller, but a run moved alone is no longer complete)? Recommend
     self-contained unless the numbers say otherwise.
  3. Stop the export copying finished workbooks loose into `outputs/`, or keep that convenience?
  4. Compact automatically when a run finishes and validates, or only when the user runs the tool?
     Recommend manual first, automatic only after a few real runs.
  5. Remove duplicate copies from future runs at write time (changes runtime code), or only at
     compaction (no runtime change)?

**Stop here and ask the user to approve the plan and answer the decisions before writing any
compaction code.**

## Phase 3: build (after approval)

Follow the pattern of `tools/archive_runs.py`: explicit run names, `acquire_run_lock`, verify every byte
before deleting anything.

1. **`workflow/run_store.py`** (new module): one reader, `RunFiles`, that opens a run folder whether it
   is plain or compacted and serves files by their original relative path (`open`, `read_bytes`,
   `exists`, `iterdir`/`glob`). Put the new logic here, not in existing fingerprinted files.
   prompt-cache-v1 showed that shared fingerprinted files change older profiles' fingerprints.
2. **`tools/compact_run.py`**:
   - `--dry-run` is the default and prints the retention plan with sizes;
   - `--apply` refuses unless the run is finished, its export passed `export_validator`, the lock can be
     taken, and nothing in the folder changed in the last 30 minutes;
   - it writes `run-pack.tar.<ext>` with a `run-pack-index.md` (path → offset/size/sha256 of the
     original bytes) and `compaction.md` (date, tool version, what was packed, what was dropped with
     its hashes, sizes before and after);
   - before deleting any original it reopens the pack and checks every file's sha256 against the
     original; on any mismatch it deletes the pack and leaves the run untouched;
   - `--expand` restores the original layout and verifies every hash.
3. **Readers**: route every reader that a finished run needs through `RunFiles`, changing as few
   fingerprinted lines as possible: `read_audit_payload`/`read_audit_snapshot`, `cache_report`,
   `repeatability`, stage reports, and the console's reopen and review views. Resume of a compacted
   run should say "expand first" rather than half-work. In the console, show a run as *compacted*
   with its size and offer Expand.
4. **Write-time duplicates** (only if the user chose that in decision 5): write the request body once
   and let the other place reference it by hash. The model payload must stay byte-identical; prove it
   by comparing request hashes before and after on a replayed run.

## Tests

Add `tests/test_run_storage.py`, offline only:
- compact then expand gives a byte-identical tree (sha256 of every file) for a small synthetic run,
  built the same way `tests/test_output_storage.py` builds its fixtures;
- `--dry-run` changes nothing;
- the tool refuses an unfinished run, a locked run, a run without a validated export, and a recently
  modified run;
- a corrupted pack is detected and nothing is deleted;
- `RunFiles` returns identical bytes from a plain and a compacted run, and `read_audit_payload` still
  detects tampering;
- `cache_report` gives identical output for the plain and the compacted copy.

Run the full suite: the count from the start plus the new tests, with no other change. Also run the
fingerprint check from `rules/profiles.py` for each profile, before and after, and report any
fingerprint that moved and why.

## Acceptance on real data (copies only)

On the scratch copies of the law run and the plan run:
- size and file count before and after;
- time to compact and to expand;
- `expand` gives a byte-identical tree, apart from the files the user agreed to drop;
- `cache_report` and the logbook verification give identical results before and after;
- the console opens the compacted copy and shows its workbook and stage review.

## Documentation and finish

- `docs/changes/run-storage-1.md` (what changed, why, the numbers, how to expand), a row in
  `docs/README.md`, a section in `tools/README.md`, and one line in `policy_mapping_v2/AGENTS.md`:
  "Finished runs may be compacted with tools/compact_run.py; expand before resuming or editing."
- Do not compact the six paper runs in `archive/policy_mapping/paper_runs_2026-11-26/`, or any other
  real run. When everything passes, tell the user the expected saving and ask whether to apply it, and to which runs.
- Don't commit. End with a short report: findings, the decisions as answered, files changed, the test
  count, the acceptance numbers, and anything you could not verify.
