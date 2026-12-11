# `workflow/`

Run controller, stage orchestration, storage, logbook and provider transport.

The controller owns run folders, frozen settings, stage checkpoints and resume. `bridge.py` connects each stage to the five agents in `core/`. `transport.py` and `network.py` send every provider request and keep a receipt of it.

| File | Lines | Purpose |
|---|---:|---|
| [`audit_inputs.py`](audit_inputs.py) | 43 | Readable audit inputs with exact, hash-bound references to stored image data. |
| [`bridge.py`](bridge.py) | 1772 | Persistent stage boundaries around the unchanged policy-mapping agents. |
| [`candidate_batches.py`](candidate_batches.py) | 60 | Parallel independent candidate batches without changing production agents. |
| [`catalog.py`](catalog.py) | 143 | Reuse discovery and verified pricing with workflow-local caches. |
| [`closure_results.py`](closure_results.py) | 44 | Keep adjudicated rows when the controlled workflow exhausts its audit budget. |
| [`code_freshness.py`](code_freshness.py) | 61 | Refuse to start a run with workflow code that changed after the app process loaded it. |
| [`controller.py`](controller.py) | 1289 | Durable one-click and individually runnable policy-mapping stages. |
| [`errors.py`](errors.py) | 26 | Control-flow signals for stopping, budget limits and stage failures. |
| [`file_lock.py`](file_lock.py) | 35 | Nonblocking, process-owned workflow locks on Windows and Unix. |
| [`logbook.py`](logbook.py) | 354 | Incremental journal for the existing complete analytical audit logger. |
| [`network.py`](network.py) | 138 | Shared provider clients, explicit connection timeouts and safe diagnostics. |
| [`page_runner.py`](page_runner.py) | 169 | Bounded policy screening with partial preservation and focused retries. |
| [`policy_cache.py`](policy_cache.py) | 186 | Reuse only exact, frozen policy requests with independently reparsed responses. |
| [`policy_resume.py`](policy_resume.py) | 295 | Source-bound policy screening recovery; historical calls are never recharged. |
| [`prompt_cache.py`](prompt_cache.py) | 141 | Prompt-cache-friendly Stage 6 request layout and warm-up gate (pilot profile). |
| [`repeated_tests.py`](repeated_tests.py) | 182 | Independent sequential or concurrent tests with frozen inputs and a durable index. |
| [`response_normalization.py`](response_normalization.py) | 316 | Mechanical response repairs that never turn an exclusion into an inclusion. |
| [`retention.py`](retention.py) | 185 | Lossless cleanup of workflow-owned files after a completed export; gzip of checkpoints and logbook after a finished run, restored before resume. |
| [`scheduling.py`](scheduling.py) | 50 | One shared, bounded pool for independent policy page batches. |
| [`screening_recovery.py`](screening_recovery.py) | 106 | Recover missing screening pages from complete, source-bound saved responses. |
| [`stage_models.py`](stage_models.py) | 39 | Model roles and saved overrides for individual workflow stages. |
| [`stage_progress.py`](stage_progress.py) | 178 | Small per-document progress files for every stage, independent of raw receipts. |
| [`stage_ranges.py`](stage_ranges.py) | 210 | Independent stage-range tests with frozen, zero-charge upstream checkpoints. |
| [`stage_reports.py`](stage_reports.py) | 315 | Readable, deterministic views of saved workflow stage checkpoints. |
| [`storage.py`](storage.py) | 332 | Small atomic, secret-safe storage primitives for durable workflow runs; page images and rule text stored once per run in `blobs/`. |
| [`transport.py`](transport.py) | 810 | Inject provider transports into the existing agents' unchanged run methods. |
| [`visual_progress.py`](visual_progress.py) | 27 | Small page-level evidence progress, independent of large model receipts. |
