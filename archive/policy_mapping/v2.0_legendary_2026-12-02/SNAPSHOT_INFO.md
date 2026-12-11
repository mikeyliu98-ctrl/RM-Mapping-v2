# Policy Mapping v2.0 — Legendary Baseline Snapshot (2026-12-02)

- **Captured at:** 2026-12-02
- **Git commit / tag in `policy_mapping_v2/`:** `5527072` (`v2.0-legendary`)
- **Package folder:** `policy_mapping_v2/` (425 tracked files: all code, rules, tests, docs, launchers, `stage review/`)
- **Included offline pricing/catalog cache:** `policy_mapping_v2/cache/` (1.5 MB, required for offline cost accounting)
- **Excluded (by design):** `.venv-macos/`, `outputs/`, `local_llm/models/`, `local_llm/runtime/`, `.streamlit/secrets.toml`, `__pycache__/`, `.DS_Store`

## How to run this archived version standalone

Option A — Double-click `policy_mapping_v2/Launch Policy Mapping.command` (creates an isolated `.venv-macos` inside this archive folder and opens http://localhost:8505).

Option B — Run immediately reusing the active venv (no reinstall, isolated `outputs/` and `cache/` inside this archive):
```sh
cd "archive/policy_mapping/v2.0_legendary_2026-12-02"
PYTHONPATH="$PWD" ../../../policy_mapping_v2/.venv-macos/bin/python -m policy_mapping_v2
```

Option C — Run its full offline test suite:
```sh
cd "archive/policy_mapping/v2.0_legendary_2026-12-02"
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD" ../../../policy_mapping_v2/.venv-macos/bin/python -m pytest policy_mapping_v2/tests -q -p no:cacheprovider -rfE
```
