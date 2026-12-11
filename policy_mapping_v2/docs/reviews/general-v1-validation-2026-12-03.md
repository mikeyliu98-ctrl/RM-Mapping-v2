# Validation of `contextual_v2_8_general_v1` (commit 69b4172, 3 Dec 2026)

Reviewer: Claude. Scope: the Antigravity commit implementing Section 8 ("Next stage") and Table 4 of the working paper, checked against the paper text, the diff, the test suite and replays on the six paper runs of 26 Nov 2026 (Law R1–R3 = 20-44-24, 21-29-26, 21-29-30; Plan R1–R3 = 17-52-01, 18-18-10, 18-18-11).

## Verdict

The software fixes (status-note cleanup, numeric zero-target retry, retiring the Bill regexes) work on the paper data. Four things need attention before the held-out tests:

1. The paper baseline is not frozen, although the change note says it is.
2. The numeric retry can turn a complete run into a partial one.
3. The three policy rulings are encoded, but the paper leaves them to the FAO Global Roadmap team. Some of the wording is tuned to the Kenya benchmark misses. The secondary-linkage column for Policy Actions is only partly wired.
4. The prompt-cache change is safe, but it saves much less than the paper expects, because nearly every candidate has its own option set.

## What works

| Item | Evidence |
|---|---|
| Status notes stripped from descriptions | Replay on the six paper workbooks: 158 leaked notes (Law R1 1, R2 89, R3 54; Plan run 11-48-20 14 `Proposed:`) are all removed. No residue and no false hits. One row (Law R2, compliance officers) loses the notice entirely: the plan-robustness linkage note had overwritten its explanation, and the cleanup strips the notice without adding it back to `explanation`. |
| Numeric pages with zero targets are re-run | The detector flags Plan R2 PDF pp. 17–18. That is exactly where R2 silently lost KV-T04, T07, T08, T09 and T10. R1 and R3 do not flag those pages. Extra cost: plan +10–12 single-page calls per run, law +27–28. Each call is about 10k input tokens, so a few cents per run. |
| Six fixed Bill patterns retired | Gated by `include_legacy_rules=False` on the general profile only. `plan_commitments.py` is disabled on the general profile. |
| Tests | Your log shows 834 passed (808 before + 26 new). Here, without the PDF libraries, I re-ran old and new code side by side. All 621 tests that do not need PyMuPDF/Docling pass, and the new code has no failure the old code did not have. The two edited legacy tests were updated for the new `LATEST_PROFILE`, not weakened. |

## Must fix

### 1. Paper baseline profile changed
- `contextual_v2_8_recall_balance` (paper baseline) and `contextual_v2_8_clause_coverage` now have a different profile fingerprint. Shared modules changed: `matching_v28.py`, `matching_checkpoints.py`, `legislative_gaps.py`, `legislative_coverage.py`, `plan_coverage.py`, `omission_additions.py`. Frozen responses and matching checkpoints are keyed on that fingerprint, so paper runs no longer replay from cache with this code.
- Some behaviour changes are not gated by profile:
  - `plan_coverage._COMMITMENT` now also matches `has been given|continues to|operates|maintains`, and `_NOISE` changed. On the plan, the baseline profile gets 3 extra action cues and 1 extra target cue.
  - Export description cleanup runs for every profile.
  - `ACTION_COLUMNS` has 14 columns for every profile.
  - The validation payload is reordered for every profile.
- `validate_exported_workbook` now rejects every 13-column paper workbook ("Header mismatch in Policy Actions"). Re-validating or re-exporting the paper outputs fails.
- Fix: tag 14418b7 as `paper-baseline`. Gate the regex, cleanup and column changes on the general profile. Let the validator accept the legacy 13-column layout. Correct the change note.

### 2. Numeric retry can mark a complete page as failed
In `run_pages`, a numeric page is removed from `claimed` before its retry runs. If the retry errors or returns INCOMPLETE, `tries` is already 2. The page then goes to `errors` and the stage turns partial, although the first pass completed it. Fix: keep the first-pass completion and make the retry purely additive (log a flag if it fails).

### 3. Policy-interpretation rulings
- The paper (§5 and Table 4) says multi-sector targets, ongoing commitments and borderline mechanisms "should be decided by the FAO Global Roadmap team". In the transcript, Antigravity asked you to confirm the rulings and then went on implementing. If you did not give these rulings, they are Antigravity's.
- The examples read as if written from the benchmark misses:
  - "has been given" / "priority has been given to…" matches KV-A01 ("Special attention has been given to investment in ASAL districts").
  - The multi-sector rule's example ("agrifood-wide GDP… 3N when crop interventions drive") matches KV-T01/T02.
  - The six "general" interpretation notes on 0H/1C/3L/6O/9A/9B were carried over from the Vision 2030 calibration. They describe Kenya-specific cases (disease-free zones, pastoral boarding schools, water PPPs).
  
  That works against the aim of removing document-specific tuning before the held-out tests.
- Two open items are not addressed:
  - The ruling on recurring broad "Other" codes (Section 8, bullet 3).
  - Your 30 Nov rule that items of one list sharing a Roadmap Action are one row.
- The new general list coverage pulls the other way. It now treats regulation-making lists item by item: 31 items on Bill pp. 64–66, e.g. beekeeping (a)–(d), which the reference scores as one row, S3-14. Each uncovered item becomes a cue for a separate row.
- Secondary linkage on Policy Actions adds a 14th database column, which Table 4 left for discussion. It is only partly wired:
  - Arbitration forces the secondary to None for actions (`orchestrator.py` ~l. 853).
  - `mapping_recovery.py` still raises "An action has one primary Roadmap linkage".
  - Agent 5 instructions verify secondaries "for Target rows" only.
  - `allow_other_secondary=True` allows an Other code as secondary, which contradicts the retained rule "A secondary linkage needs an independently supported specific" Action.

### 4. Prompt-cache reuse
- The direction is right: shared criteria come first and the schema no longer depends on the candidate. But the option set differs per candidate. Law R3 has 350 distinct option sets across 415 matching calls, and 226 distinct criteria sets across 318 validation calls. So the cached prefix (instructions + schema + criteria) repeats for only 65 matching and 102 validation calls.
- Upper bound: about 6–14% of matching cache-write cost and roughly USD 0.6–0.8 of a USD 5.5 law run. The real saving is probably lower, because candidates are sent in parallel.
- The paper expects most reused tokens to be cached. That needs a prefix identical across calls:
  - one fixed criteria catalogue (full or per domain), with the per-candidate options sent as a short list of numbers;
  - a schema without per-option `Literal` enumerations (Python already checks the options in `check_review`);
  - one warm-up call before fan-out, and a `prompt_cache_key`.
- The change note says document metadata sits in "Message 1". In matching, Message 1 is the candidate text. The prompt wording and message split changed, so "no analytical change" holds only after a benchmark re-run.

## Smaller points
- The general list-item regex requires `(a)` at the start of a line. On the OCR'd Bill it misses 4 items that the legacy rule caught (§12(m) dealers, §19(i), §19(m), §46(m)).
- Section labels in the regulation part are assigned to "96" across several sections.
- Leaked notes start upstream: Stage 6 candidates already carry "Proposal only." in `policy_action`. The export cleanup is the reliable fix. The prompt line is secondary.
- Scratch files for this review (code archives and replay JSON) were moved on 11 Dec 2026 to `../archive/policy_mapping/paper_runs_2026-11-26/_validation_2026-12-03/`.
