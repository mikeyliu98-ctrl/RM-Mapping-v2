# AGENTS.md: policy_mapping_v2

Eight-stage workflow: policy PDF -> policy actions and targets -> matched to the FAO Global Roadmap -> Excel
workbook with a full audit trail. Package name `policy_mapping_v2`; Python 3.12; environment `.venv-macos`.

## Commands (run from the parent folder, `AI Agent Policy Mapping Tool/`)
```sh
python3 policy_mapping_v2/bootstrap.py --setup-only                              # create or verify the environment
policy_mapping_v2/.venv-macos/bin/python -m policy_mapping_v2                    # console, http://localhost:8505
policy_mapping_v2/.venv-macos/bin/python -m pytest policy_mapping_v2/tests -q    # offline tests, no API calls
policy_mapping_v2/.venv-macos/bin/python -m policy_mapping_v2.tools.benchmark_score RUN.xlsx   # Livestock Bill benchmark
```
Run the full test suite after every code change and report the pass count (834 passed at commit 69b4172 of the former `policy_mapping_v2` repository).
Tests use a scripted offline SDK and must never call a provider.

## Map
- `workflow/`: `controller.py` (STAGES, checkpoints, resume), `bridge.py` (stages <-> agents), `transport.py` (provider calls, receipts).
- `core/`: the five-agent engine. `core/agents/`: Agent 1 actions, 2 targets, 3 action matching, 4 target matching, 5 validation.
- Stages: `extraction/` 1-2, `evidence/` 5, `matching/` 6, `closure/` 7, `export/` 8.
- `rules/`: `profiles.py`, the agents' rulebooks, Roadmap criteria v2.8, methodology. This is what the agents are told.
- `paths.py` defines every folder location: use it, never hard-code paths.
- `docs/workflow-reference.md` (behaviour of every stage), `docs/changes/` (one note per change), `docs/reviews/`.
- Every folder has a `README.md` listing its files: update it when you add, rename or remove a file.

## Changing what the agents do
- The agents' behaviour comes from the rule profile: rulebooks, Roadmap criteria and the supplements in
  `matching/`, `evidence/`, `closure/` and `rules/proposal_status.py`. Those source files are hashed into the
  profile fingerprint, and every run freezes its profile in `outputs/<run>/profile/` and must replay unchanged.
- So any analytical change goes into a NEW profile in `rules/profiles.py` (new constant, entry in
  `available_profiles()`, then `LATEST_PROFILE`), gated on that profile id. Never change an existing profile.
- When you edit a shared module, gate the change and check that older profiles' fingerprints and outputs are
  unchanged. general-v1 (3 Dec) broke this: ungated changes (plan_coverage regexes, description cleanup,
  14 Action columns, payload order) altered the paper baseline `contextual_v2_8_recall_balance` (commit 14418b7)
  and made the validator reject 13-column workbooks. Still open: `docs/reviews/general-v1-validation-2026-12-03.md`.
- No document-specific tuning. Kenya Vision 2030 and the Livestock Bill 2024 are the benchmark documents: never
  write rules, regexes or prompt examples from their misses (KV-A01, KV-T01, ...). Rules must be general.
- Retries and recovery are additive only: never turn a completed page into an error, never turn an exclusion
  into an inclusion.
- Policy rulings are the author's (see `../AGENTS.md`). Already decided: list items sharing one Roadmap Action
  are one row (30 Nov, not yet in the rulebook); a wrong code with no qualifying replacement is excluded, not Other (4 Dec).
- Each change gets a note in `docs/changes/<name>.md` that matches what the code really does, tests in `tests/`,
  and README updates.

## Don't
- Don't edit code while a run is active. `.run.lock` files stay after a run ends, so check instead whether the
  console is running (`lsof -iTCP:8505 -sTCP:LISTEN`) and whether a run folder changed in the last minutes.
  After code edits the user must restart the console, or `code_freshness.py` refuses to start a run.
- Don't edit anything inside `outputs/<run>/`: the logbook is hash-chained and receipts are evidence.
- Never commit `outputs/`, `cache/`, `.venv-*`, `local_llm/models|runtime` or `.streamlit/secrets.toml`.
- Don't import from `../archive/`. The former `policy_mapping_v2` repository's history (tag `v2.0-legendary`, commit 69b4172) is kept in
  `~/policy_mapping_v2-history.git`: don't change or delete it. This folder is now part of the parent repository.
- Don't commit or push unless asked.
