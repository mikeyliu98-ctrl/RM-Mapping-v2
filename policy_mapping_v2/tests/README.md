# `tests/`

Offline test suite: python -m pytest policy_mapping_v2/tests

Offline tests make no API calls. Run them with `policy_mapping_v2/.venv-macos/bin/python -m pytest policy_mapping_v2/tests -q` from the parent folder, or double-click `tools/Run Tests.command`.

| File | Lines | Purpose |
|---|---:|---|
| [`test_automatic_review.py`](test_automatic_review.py) | 467 | Offline regressions for majority decisions, lossless merges and completed status. |
| [`test_content_assessment.py`](test_content_assessment.py) | 149 |  |
| [`test_cross_domain_other.py`](test_cross_domain_other.py) | 259 | Regression for the saved Livestock-board 9O retrieval failure; no API calls. |
| [`test_docling_stage.py`](test_docling_stage.py) | 428 |  |
| [`test_exclusion_recovery.py`](test_exclusion_recovery.py) | 292 | Offline regressions for bounded review selection, not automatic inclusion. |
| [`test_launch_and_console.py`](test_launch_and_console.py) | 259 |  |
| [`test_legislative_context_packages.py`](test_legislative_context_packages.py) | 256 |  |
| [`test_legislative_coverage.py`](test_legislative_coverage.py) | 280 |  |
| [`test_legislative_repairs.py`](test_legislative_repairs.py) | 186 |  |
| [`test_linked_provisions.py`](test_linked_provisions.py) | 128 | Related legislative context never transfers source ownership or target facts. |
| [`test_live_failure_repairs.py`](test_live_failure_repairs.py) | 362 | Regressions from actual v2.8 source/API shapes, plus resumable offline SDK work. |
| [`test_local_setup.py`](test_local_setup.py) | 264 |  |
| [`test_mapping_recovery.py`](test_mapping_recovery.py) | 418 | Offline Stage 6 recovery: no SDK or provider credentials are used. |
| [`test_matching_v28.py`](test_matching_v28.py) | 387 | Coverage, source integrity and real offline execution of the v2.8 path. |
| [`test_next_stage_general_v1.py`](test_next_stage_general_v1.py) | 617 | General-v1 next-stage changes (Working Paper Section 8). |
| [`test_omission_additions.py`](test_omission_additions.py) | 302 |  |
| [`test_omission_repairs.py`](test_omission_repairs.py) | 128 |  |
| [`test_output_storage.py`](test_output_storage.py) | 174 |  |
| [`test_policy_export_integration.py`](test_policy_export_integration.py) | 637 | Real controller/bridge/transport integration with a scripted offline SDK. |
| [`test_prompt_cache_v1.py`](test_prompt_cache_v1.py) | 386 | Prompt-cache pilot profile, paper-baseline guard and additive numeric re-check. |
| [`test_prose_evidence.py`](test_prose_evidence.py) | 275 |  |
| [`test_recall_balance.py`](test_recall_balance.py) | 803 | Offline regressions for the recall-balance profile (fixes 1-7 of the 2026-11-24 review). |
| [`test_repeated_tests.py`](test_repeated_tests.py) | 210 |  |
| [`test_run_storage.py`](test_run_storage.py) | 205 | run-storage-2: blobs stored once, logbook links to call receipts, finished-run gzip and resume. |
| [`test_source_corrections.py`](test_source_corrections.py) | 161 |  |
| [`test_source_fields.py`](test_source_fields.py) | 61 |  |
| [`test_source_locators.py`](test_source_locators.py) | 63 |  |
| [`test_stage_ranges.py`](test_stage_ranges.py) | 261 |  |
| [`test_table_repairs_context.py`](test_table_repairs_context.py) | 313 |  |
| [`test_text_quality.py`](test_text_quality.py) | 386 |  |
| [`test_transport_streamline.py`](test_transport_streamline.py) | 156 | Request preparation remains lossless and bounded to referenced source pages. |
| [`test_ui_accounting_cache.py`](test_ui_accounting_cache.py) | 139 | Keep display/accounting reads cheap without caching stale charges or states. |
| [`test_visual_material_cache.py`](test_visual_material_cache.py) | 127 | Visual proof parsing is reusable; current source bytes are always checked. |
