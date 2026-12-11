# run-storage-2 (11 Dec 2026): smaller run folders, same audit trail

Storage change only. No byte sent to a model changes, no rule profile or its fingerprint changes
(checked for all 10 profiles before and after), and no workbook changes. Runs made before this change
are not touched and still read the same way.

## Why

The six paper runs (26 Nov) take 397 to 869 MB each for a workbook of about 70 KB. Measured on the
law run `2026-11-26_21-29-30_gpt-6-luna` (869 MB, 10,925 files):

| Folder | Size | What was repeated |
|---|---:|---|
| `requests/` | 266 MB | Each request carries its page images as base64 text: 298 MB of images, only 15 MB of them different. |
| `audit-payloads/` | 260 MB | 38 MB are exact copies of the raw provider replies already saved in `calls/`. |
| `logbook.md` | 104 MB | Plain text; 11 MB as gzip. |
| `checkpoints/` | 96 MB | Plain text resume state; 12 MB as gzip. |
| `calls/` | 88 MB | Every reply echoes the 48 KB rule instructions, which are already in the request. |

## What changed

Only for new runs with the default lean storage (the console's "keep full archive" option is unchanged).

1. **Page images and rule instructions are stored once per run**, in `<run>/blobs/`. Images are saved as
   real image files (`<sha256>.png`), rule text as `<sha256>.txt.gz`. A request or call record keeps a
   reference `stored-blob:sha256:…` and a `stored_blobs_v1` list. Every reader goes through
   `read_json`, which puts the exact original text back and checks its sha256, so a restored request
   still matches its `input_sha256` and response replay works as before.
2. **The logbook links each raw reply to its call receipt** instead of copying it into
   `audit-payloads/`. The link names the file and field (`calls/<id>.md`, `response`) and keeps the
   reply's sha256; `read_audit_payload` checks it, so a changed receipt is detected.
3. Because of 1, the instructions the provider echoes back in each reply are stored once too.
4. **After a run finishes and its export succeeds**, `checkpoints/` and `logbook.md` are replaced by
   gzip copies (`.md.gz`). Each copy is checked byte for byte before the plain file is removed. The
   console, the logbook check and the response cache read the gzip copies directly. Before any further
   work on the run (continue, re-run a stage), the plain files are restored automatically; a no-op
   continue compacts them again. The manifest records what was compacted under `finished_run_storage`.

Copying records to a new run (policy recovery, stage-range tests) now copies the blobs they refer to.

## Expected size

Replaying the law run's own files through the new format (read-only, on the Mac):

| Folder | Before | After |
|---|---:|---:|
| `requests/` + `blobs/` | 266 MB | 59 MB |
| `calls/` | 88 MB | 44 MB |
| `audit-payloads/` | 260 MB | 222 MB |
| `checkpoints/` | 96 MB | 12 MB |
| `logbook.md` | 104 MB | 11 MB |
| everything else | 55 MB | 55 MB |
| **Total** | **869 MB** | **about 400 MB** |

## Not done (possible next steps)

- `audit-payloads/` still holds candidate states before and after each step (85 MB, half of them
  repeated) and Roadmap option lists (52 MB). Changing that touches how the hash-chained logbook
  stores data, so it is left for a separate change.
- `calls/` stays plain text because the console reads it while a run is active and for cost totals.
- Old runs are not compacted. `docs/plans/run-storage-1-prompt.md` describes a separate tool for that.

## Tests

`tests/test_run_storage.py` (10 tests): exact round trip of requests with images (OpenAI and Claude
forms), changed blobs detected, records copied with their blobs, raw-reply links verified and
tamper-detected, finished-run gzip lossless and reversible, tampered gzip journal detected, and a
full offline lean run that finishes compacted, verifies every request hash, and resumes.
