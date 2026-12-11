# `matching/`

Stage 6: Roadmap v2.8 matching, Agent 5 validation and focused recovery.

Stage 6. Each candidate is compared with every specific Action in its domain, any routed domains and the domain *Other*. Agent 5 then validates the result, and contested cases get independent votes. Under the latest profile, `recall_balance.py` also gives every agreed substantive exclusion one independent inclusion challenge.

| File | Lines | Purpose |
|---|---:|---|
| [`automatic_review.py`](automatic_review.py) | 312 | Workflow-local, bounded Agent 5 voting; production agents remain unchanged. |
| [`exclusion_recovery.py`](exclusion_recovery.py) | 423 | Bounded, source-safe selection for a focused Stage 6 exclusion review. |
| [`mapping_recovery.py`](mapping_recovery.py) | 739 | One focused, receipted Stage 6 review of evidence-backed exclusion conflicts. |
| [`matching_checkpoints.py`](matching_checkpoints.py) | 314 | Per-candidate reviews bound to original provider receipts and source pixels. |
| [`matching_v28.py`](matching_v28.py) | 798 | Run-local v2.8 criteria and explicit specific-then-Other coverage. |
| [`measure_reconciliation.py`](measure_reconciliation.py) | 303 | Source-scoped semantic duplicate review with lossless provenance and Python merges. |
| [`recall_balance.py`](recall_balance.py) | 300 | Recall-balance supplement, version 2 (five-run review and 22:51 run review, 2026-11-24/25). |
| [`reviewed_matching.py`](reviewed_matching.py) | 117 | User-reviewed operational interpretations of the supplied v2.8 criteria. |
| [`roadmap_markdown.py`](roadmap_markdown.py) | 74 | Read the domain and action sections of the bundled v2.8 Markdown criteria. |
| [`source_corrections.py`](source_corrections.py) | 275 | Typed, source-verified citation repairs; never edit a policy description. |
| [`validation_payload.py`](validation_payload.py) | 50 | Share identical Roadmap criteria within an Agent 5 validation request. |
| [`validation_reuse.py`](validation_reuse.py) | 53 | Keep completed validations when their candidate and source inputs are intact. |
