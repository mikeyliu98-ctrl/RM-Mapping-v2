# general-v1 (3 Dec 2026) — Working Paper Section 8 Next-Stage Upgrades

Implements all software, generalization, policy-interpretation, and prompt-cache next steps from Section 8 of *Working Paper - FAO Global Roadmap AI Policy Mapping Workflow (Final)* under a new frozen profile `contextual_v2_8_general_v1` (now `LATEST_PROFILE`). Historical profiles (including `contextual_v2_8_recall_balance`, the paper baseline) remain intact and replay unchanged.

## Summary of changes

1. **Strip leaked status notices from exported descriptions (`export/description_cleanup.py`)**
   - Deterministically strips leaked status prefixes (`Proposal only. Adoption or commencement is unverified.`, `Approved measure. Implementation is planned or pending.`, `Implementation status unverified.`, `Proposed:`, `[Proposal only]`, etc.) from `policy_action`, `target_description`, and `target` before Excel export, while preserving them in `explanation` and logging `DESCRIPTION_ARTIFACT_CLEANED`.
   - Reinforces status-notice placement in `matching/general_rules.py` prompts.

2. **Flag and re-run numeric pages that yield zero policy targets (`evidence/plan_coverage.py`, `workflow/page_runner.py`, `workflow/bridge.py`)**
   - `page_has_substantive_numbers(unit)` detects pages with substantive quantitative expressions (percentages, currency, area/volume/count units, numeric ranges, comparative quantities, quantified commitments) while ignoring bare page numbers, statutory section/subsection indices, standalone years, and fine/penalty clauses.
   - In Stage 4 (`targets`), any claimed page with substantive numbers and zero emitted targets is scheduled for **at most one** focused single-page retry (`-NUMRETRY-`), logged as `NUMERIC_ZERO_TARGET_RETRY_SCHEDULED`, with `NUMERIC_RETRY_NOTE`.

3. **Replace narrow recovery patterns with general coverage checks (`evidence/legislative_gaps.py`, `evidence/legislative_coverage.py`, `evidence/plan_coverage.py`, `workflow/bridge.py`)**
   - Retires the 6 hardcoded Livestock-Bill regexes (`include_legacy_rules=False`) and expands general statutory list coverage (`general_lists=True`) across functions, duties, powers, responsibilities, mandates, objects, and regulation-making lists (including `(a)`/`(b)` and `(i)`/`(ii)` sub-items).
   - Retires the Vision-2030 prose regexes (`evidence/plan_commitments.py` is disabled on `GENERAL_PROFILE`) and adds general coordinated-item cue splitting (`source_cues(..., include_coordinated=True)`) while removing Kenya-specific header noise filters.

4. **Encode open policy-interpretation rulings & optional secondary linkage on Policy Actions (`matching/general_rules.py`, `core/schemas.py`, `core/config.py`, `core/deterministic_validator.py`, `core/excel_writer.py`, `matching/matching_v28.py`)**
   - Adds optional `second_Roadmap_Action_linkage` column to `Policy Actions` (matching `Policy Targets`, right after `links_to_which_Roadmap_Action_number`), with strict prompt discipline: leave `null` unless a second Roadmap Action has nearly the same degree of relevance and direct, independent source support as the primary match.
   - Multi-sector policy targets (e.g. agrifood-wide GDP spanning crops, livestock, and fisheries) are mapped under **one row** to the dominant agrifood Roadmap Action (or its domain Other), using secondary linkage only when a second sector/Action carries nearly equal weight (`allow_other_secondary=True` in `check_review`).
   - Ongoing commitments phrased in past or present tense (e.g. `"has been given"`, `"continues to"`, `"operates"`) are included as active policy actions when in force, distinct from historical background or completed past events, preserving the source's exact tense and modality.

5. **Optimize prompt-cache reuse (`matching/matching_v28.py`, `matching/matching_checkpoints.py`, `matching/validation_payload.py`, `workflow/transport.py`, `pdf_content/providers.py`)**
   - Places static matching instructions and sorted shared Roadmap Action definitions in Message 0, followed by document-level static metadata (publication year / legal status) in Message 1, strictly **ahead** of per-candidate details.
   - Removes `candidate_id` from the JSON schema name and `Literal` in `single_review_model(..., revision=7)` (verifying `candidate_id` deterministically in Python) so all candidates sharing an option set share the exact same OpenAI `instructions` + `schema` + `input[0..1]` prefix.
   - Places sorted `shared_roadmap_criteria` as the first JSON key ahead of `candidates` in `validation_payload.compact_validation_input`.
   - Adds Anthropic `cache_control: {"type": "ephemeral"}` breakpoints on system instructions and Message 0's shared Roadmap criteria block for Claude requests.

## Verification
- New tests in `tests/test_next_stage_general_v1.py` (26 tests) + full offline test suite (`834 passed, 0 failed`).

## Correction (8 Dec 2026)

Two statements above were not true of the 3 Dec code and are fixed by
[`prompt-cache-v1.md`](prompt-cache-v1.md):

- "Historical profiles … replay unchanged": several changes also applied to the working-paper profile
  `contextual_v2_8_recall_balance` (plan-cue patterns, description clean-up, a 14th Policy Actions column,
  validation-request order, an extra field in the action matching schema and an extra sentence in the
  matching task). They now apply only to the general profiles, and the older profiles' requests and
  workbooks are identical to the paper code again. Their fingerprints still differ (shared files changed).
- The numeric zero-target retry could turn a completed page into an error if the retry failed. It is now
  additive only.
- "Message 1 holds document metadata": in matching, the message after the shared criteria is the
  candidate; document metadata follows the shared criteria only when the page context adds it.

Still open from the 3 Dec review: the policy rulings and Kenya-derived examples in `matching/general_rules.py`,
the one-row rule for list items, and the action secondary linkage being dropped in arbitration and recovery.
