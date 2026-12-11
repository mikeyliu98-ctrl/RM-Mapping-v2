# `closure/`

Stage 7: omission search and recovery of missed measures.

Stage 7. A full search of the source against the candidate ledger. Only new or repaired candidates go back through Stages 5 and 6.

| File | Lines | Purpose |
|---|---:|---|
| [`omission_additions.py`](omission_additions.py) | 235 | Compact source inventories and additions-only omission routing. |
| [`omission_checkpoints.py`](omission_checkpoints.py) | 78 | Verify complete omission rounds against the durable hash-chained journal. |
| [`omission_context.py`](omission_context.py) | 123 | Deterministic global candidate index plus full page-relevant source evidence. |
| [`omission_repairs.py`](omission_repairs.py) | 250 | Bounded source corrections for rejected Stage 6 actions. |
