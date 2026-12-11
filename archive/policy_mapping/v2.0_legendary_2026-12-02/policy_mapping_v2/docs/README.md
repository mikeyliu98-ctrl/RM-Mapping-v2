# `docs/`

| Item | Contents |
|---|---|
| [`workflow-reference.md`](workflow-reference.md) | Detailed behaviour of every stage and safeguard: matching rules, evidence gates, recovery, storage formats and the local model |
| [`validation/`](validation/) | Dated validation and review reports from development (Oct–Nov 2026), including the Livestock Bill gap audits and replays. Python files inside `pre-*` folders are frozen code snapshots kept as evidence; they are not part of the package. |
| [`reorganisation-2026-11-24/`](reorganisation-2026-11-24/README.md) | How and why the project was restructured into this package, with the scripts and test logs that prove nothing changed |

Two scripts in `validation/` can still be run against the current package:

```sh
policy_mapping_v2/.venv-macos/bin/python policy_mapping_v2/docs/validation/benchmark-gap-recovery/replay.py
policy_mapping_v2/.venv-macos/bin/python policy_mapping_v2/docs/validation/workflow-streamlining/measure_local.py
```
