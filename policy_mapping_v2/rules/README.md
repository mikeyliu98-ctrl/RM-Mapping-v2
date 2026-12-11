# `rules/`

Frozen rule profiles plus the rulebooks, methodology and Roadmap criteria they load.

`profiles.py` builds and freezes a rule profile for each new workflow. The data folders hold the documents it loads.

| File | Lines | Purpose |
|---|---:|---|
| [`profiles.py`](profiles.py) | 302 | Frozen, explicitly versioned policy rules and Roadmap reference knowledge. |
| [`proposal_status.py`](proposal_status.py) | 56 | Eligibility and row wording for the proposal-aware workflow profile. |

## Documents loaded by the profiles

| Folder | Contents | Used by |
|---|---|---|
| [`roadmap/`](roadmap/) | `roadmap_v2_8.md` and `Roadmap_Actions_with_Matching_Criteria_v2.8.xlsx`: the 129 Roadmap Actions with full v2.8 matching criteria. `*_v2.6.*`: the earlier normalized criteria. | v2.8 profiles (current); v2.6/2.7 profiles |
| [`rulebooks/v2.7/`](rulebooks/v2.7/) | Five agent rulebooks (Word), Policy Mapping Rules 2.7 | all v2.7 and v2.8 profiles |
| [`rulebooks/v2.6/`](rulebooks/v2.6/) | The same five rulebooks at 2.6, as Word and as extracted prompt text | `production_v2_6` profile and the core default prompts |
| [`methodology/`](methodology/) | Methodological and Evaluation Note 2.1 and 2.2 (author Ruobin Liu). Human documentation, never sent to an agent as a prompt. | recorded in each profile |
| [`terminology/`](terminology/) | Place for versioned AGROVOC / FAOTERM JSON snapshots. Empty now, so agents use same-document context only. | core terminology service |

Rules 2.7 make the same analytical decisions as 2.6. Version 2.7 adds audit-logging requirements only.
The current profile, `contextual_v2_8_general_v1` (pilot: `contextual_v2_8_cache_v1`; working-paper baseline: `contextual_v2_8_recall_balance`), appends the workflow's versioned supplements to these rulebooks. The supplements live as text in `matching/`, `evidence/`, `closure/` and `rules/proposal_status.py`, and their source files are hashed into the profile.
When a workflow is created, its profile and every source file are copied into `outputs/<run>/profile/`, so a run can always be traced to the exact rules it used.
