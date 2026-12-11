# Automatic recovery: an invalid reply no longer fails the document (v1, 2026-11-26)

## What happened
Run `2026-11-26_11-06-13` lost Stage 6 for all 83 pages of *The Livestock Bill 2024*. One Agent 5
late-recovery reply (`agent_5_mapping_recovery`, 10:38:47 UTC) skipped or repeated a supplied Roadmap
option. `validate_review` raised `ValueError('Focused review must assess every supplied criterion exactly
once')`. `recover_decision` had no guard, so the error reached the stage bridge and failed the whole
document; omission closure then failed with "mapping has no successful result for D001". The same error
appeared once before, in run `2026-11-24_14-48-57`.

The other `validate_review` call sites (checkpoint reuse and focused review in `mapping_recovery.py`, and
the inclusion challenge in `recall_balance.py`) already caught it. Only `recover_decision` did not.

## Change (`matching/automatic_review.py`)
- Each of the two independent reviews (MATCH, REVIEW) gets **one fresh retry** with a distinct
  `review_number` (3 and 4) when its reply fails validation. Because the number is part of the input,
  the frozen-response cache cannot return the same invalid reply.
- If one review stays invalid, the other valid review decides.
- If both stay invalid, the candidate is returned as `REJECT / EXCLUDE` with `HUMAN_REVIEW_REQUIRED`.
  It cannot pass the criteria gate. Export lists it under "all mapping candidates resolved
  automatically" (so the export is marked PARTIAL), and every other candidate in the document is
  kept.
- Each invalid reply is logged as `AUTOMATIC_RECOVERY_REPLY_INVALID`.
- Transport errors, timeouts and `WorkflowStopped` still propagate, as before.

## Tests
- `tests/test_recovery_invalid_reply.py` covers a retry that succeeds, one valid review deciding, and all
  reviews invalid giving a single unresolved candidate.
- `tests/test_automatic_review.py::test_automatic_late_recovery_cannot_bypass_the_full_criteria_gate` now
  checks the new contract: an invalid reply still never approves a mapping, and it no longer raises.
