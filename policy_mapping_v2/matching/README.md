# `matching/`

Stage 6: Roadmap v2.8 matching, Agent 5 validation and focused recovery.

Stage 6. Each candidate is compared with every specific Action in its domain, any routed domains and the domain *Other*. Agent 5 then validates the result, and contested cases get independent votes. Under the latest profile, `recall_balance.py` and `plan_robustness.py` also apply recall-balance (v5) and plan-document robustness rules.

| File | Lines | Purpose |
|---|---:|---|
| [`automatic_review.py`](automatic_review.py) | 352 | Workflow-local, bounded Agent 5 voting; production agents remain unchanged. |
| [`exclusion_recovery.py`](exclusion_recovery.py) | 454 | Bounded, source-safe selection for a focused Stage 6 exclusion review. |
| [`general_rules.py`](general_rules.py) | 101 | General next-stage workflow rules (general-v1, Working Paper Section 8). |
| [`mapping_recovery.py`](mapping_recovery.py) | 740 | One focused, receipted Stage 6 review of evidence-backed exclusion conflicts. |
| [`matching_checkpoints.py`](matching_checkpoints.py) | 318 | Per-candidate reviews bound to original provider receipts and source pixels. |
| [`matching_v28.py`](matching_v28.py) | 942 | Run-local v2.8 criteria and explicit specific-then-Other coverage. |
| [`measure_reconciliation.py`](measure_reconciliation.py) | 433 | Source-scoped semantic duplicate review with lossless provenance and Python merges. |
| [`plan_robustness.py`](plan_robustness.py) | 591 | Plan-document robustness rules (plan-robustness-1). |
| [`recall_balance.py`](recall_balance.py) | 759 | Recall-balance supplement, version 5 (Kenya Vision 2030 review, 2026-11-26; v4: five-run review, 2026-11-24/25). |
| [`reviewed_matching.py`](reviewed_matching.py) | 117 | User-reviewed operational interpretations of the supplied v2.8 criteria. |
| [`roadmap_markdown.py`](roadmap_markdown.py) | 74 | Read the domain and action sections of the bundled v2.8 Markdown criteria. |
| [`source_corrections.py`](source_corrections.py) | 321 | Typed, source-verified citation repairs; never edit a policy description. |
| [`validation_payload.py`](validation_payload.py) | 60 | Share identical Roadmap criteria within an Agent 5 validation request. |
| [`validation_reuse.py`](validation_reuse.py) | 53 | Keep completed validations when their candidate and source inputs are intact. |
