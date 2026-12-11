# Simultaneous repeatability testing — 23 November 2026

## User flow

Under **Repeatability testing**, select **Use the same saved PDF extraction for every test**, choose at least two tests, and enable **Run tests simultaneously**. Leaving that option unchecked retains sequential execution. Repeating local PDF extraction remains sequential. Optional Stage 3 reuse and the selected final stage work in both modes.

The confirmation dialog names the execution mode and retains the existing multiplied-cost approval. Every test has its own output folder, logs, model requests and spending/request limits. Starting a series creates and verifies every parallel child's frozen conditions before dispatching its analytical work. A failed test does not cancel its siblings.

## Capacity and stop behavior

Simultaneous runs share one network-capacity object with a combined maximum of 100 active API requests and 16 MiB of in-flight request payloads. Each run retains its original page scheduler and settings, so scheduling does not change prompts, reasoning settings, schema or frozen input content. Provider rate limits can further constrain speed; simultaneous execution is not a promise of linear speedup.

Remote model inference avoids repeating local OCR, but request preparation, optional evidence rendering and artifact writing still use local CPU, memory and disk. Each run keeps separate clients and response caches; sharing capacity does not share analytical responses between tests.

Experiment state writes are synchronized. Queued tests are not counted as finished. **Stop test series** notifies every active child and prevents queued runs and API requests waiting for shared capacity from starting. Requests already sent may finish and incur charges. Completed receipts and partial outputs remain saved.

The experiment index records execution mode, condition fingerprints, each run's start/finish times and result, shared API limit and observed peak active requests. Call receipts also identify the shared experiment request limit. Old experiment indexes default to sequential mode.

## Verification

- Full workflow suite: **288 passed**, seven dependency warnings, 102 seconds.
- Production reconciliation/closure and benchmark startup compatibility: **4 passed**.
- Parallel integration tests verify identical frozen conditions and independent request IDs, genuinely overlapping execution, separate output folders, failure isolation, shared capacity, stop propagation and cancellation of requests waiting for capacity.
- Existing sequential repetition and optional saved Stage 3 reuse tests pass.
- Streamlit AppTest opened the completed workflow console, enabled the simultaneous option with saved extraction, and confirmed that disabling extraction reuse disables simultaneous mode. Provider calls were explicitly blocked during this UI check.

No paid API calls or live repeatability experiments were started during implementation. Restart the actual workflow server before using the changed interface, to avoid the stale-loaded-module issue observed previously.
