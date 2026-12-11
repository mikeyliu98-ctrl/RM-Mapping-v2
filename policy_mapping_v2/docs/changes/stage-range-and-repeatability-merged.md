# Stage-range and repeatability tests merged (2026-11-25)

The console's "Tests and recovery" view now has one **Stage-range test** panel instead of separate
"Stage-range test" and "Repeatability test" tasks.

- Choose **Start at stage** and **Stop after stage**. Earlier stages are reused from this workflow's
  saved checkpoints (for example, start at Stage 3 to reuse the locked Stage 2 PDF extraction).
- **Number of runs** = 1 prepares one stage-range workflow, as before (optional model and reasoning
  changes per agent).
- **Number of runs** > 1 prepares one frozen template for the range and starts that many independent
  runs of it, after a cost approval. Every run uses the same checkpoints, documents, rules, models,
  reasoning settings and pricing snapshot; the series stops if any of these differ.
- **Run simultaneously** runs them at once, sharing **Maximum API requests in flight across all runs**
  (default and maximum 1,000) and a bounded upload capacity. Runs that start at Stage 1 (PDF
  extraction) always run one after another.
- Progress appears under "Repeated stage-range test progress" with a link to each run and a
  "Stop test series" button.

Code: `app/console.py` (`stage_range_controls`, `confirm_stage_tests`), `workflow/repeated_tests.py`
(`request_limit`). Tests: `tests/test_stage_ranges.py`, `tests/test_ui_accounting_cache.py`.
The "reuse saved Stage 3" option is covered by starting the range at Stage 4 (Targets) or later, and
"another workflow supplying the saved results" by opening that workflow and starting the test there.
