# `docs/`

| Item | Contents |
|---|---|
| [`workflow-reference.md`](workflow-reference.md) | Detailed behaviour of every stage and safeguard: matching rules, evidence gates, recovery, storage formats and the local model |
| [`changes/`](changes/) | Incremental rule and robustness change notes (`recall-balance-v1` through `v5`, `plan-robustness-1`, `prose-plan-coverage-1`, `run-storage-2` (smaller run folders), etc.) and their test logs |
| [`plans/`](plans/README.md) | Proposals not yet implemented: `agent-mode-1.md` (agent mode sharing rules, checks and output with the API workflow) and its starting material |
| [`reviews/`](reviews/) | Analytical stage-review workbooks comparing workflow runs |
| [`archive/`](archive/README.md) | Historical Oct–Nov 2026 validation reports (`validation/`) and the 24 Nov 2026 reorganisation record (`reorganisation-2026-11-24/`) |

Two replay/benchmark scripts in `archive/validation/` can still be run against the current package:

```sh
policy_mapping_v2/.venv-macos/bin/python policy_mapping_v2/docs/archive/validation/benchmark-gap-recovery/replay.py
policy_mapping_v2/.venv-macos/bin/python policy_mapping_v2/docs/archive/validation/workflow-streamlining/measure_local.py
```
