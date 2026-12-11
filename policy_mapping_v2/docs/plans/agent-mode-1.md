# Agent mode 1: plan (proposal, not implemented)

Date: 10 Dec 2026. Status: proposal for review. Nothing in the package has been changed yet.

Update 11 Dec 2026: a first part is in [`../../../agent_mode/`](../../../agent_mode/README.md), outside the package so the
workflow's code fingerprint is unchanged: the skill 1.2 scripts and frozen rules (change-list item 1),
tool-neutral instructions for Claude Code, Codex and Antigravity (part of item 6), and folder batches with
results in an `output/` folder inside the chosen folder. Items 2-5 and 7-9 are still open.

## Goal

Run the policy-mapping workflow with a coding agent (Claude Code or Codex) or a Claude chat doing the model work,
instead of paying for API calls, and keep that "agent mode" aligned with the API workflow at all times:
the same rules, the same checks, the same output format and the same scoring.

The API workflow stays the reference for benchmark and publication runs. Agent mode is for cheap first passes,
screening new documents, and testing rule changes before a paid run.

## What exists today

- The Claude skill `policy-roadmap-mapping` 1.2 (copy in this folder: `policy-roadmap-mapping-1.2.skill`).
  One model plays Agents 1-5 in batches; its script `pm.py` does page text, quote checks, the gates, the ledger
  and the workbook.
- Its rules are copied from the frozen profile of the six paper runs (`build_refs.py` in this folder made them),
  and several workflow checks are re-written inside `pm.py`. Copies drift; that is what this plan removes.
- Test results on Kenya Vision 2030 (benchmark v4): Core 27, 32 and 32 of 34 in three runs (paper runs 33, 30, 31).
  Weak points are general: the model overrides domain-Other readings, its own reviews confirm instead of challenge,
  and it rates most rows Low. Details in the project overview.

## Design

```text
rules/profiles.py  ──►  agent_mode/build_skill.py  ──►  skill folder (rules text + Roadmap criteria + fingerprint)
                                                          │
policy PDF ──► agent (Claude Code, Codex or Claude chat) ─┤ reads rules, decides
                         │                                │
                         ▼                                ▼
                  agent_mode/pm.py  ── imports ──►  workflow code (gates, routes, status notices,
                  (pages, quotes, ledger)                    Excel writer, export validator)
                         │
                         ▼
                  workbook in the same format as the API workflow ──► same scoring tools
```

One code base, one rule profile, one output format, one scoring routine.

## Change list (one pull request)

1. **New folder `policy_mapping_v2/agent_mode/`** with a README. Move in the 1.2 script (`pm.py` and its
   modules: page text, quotes, ledger, export). Nothing else in the package changes in this step.
2. **Use workflow code instead of copies.** Agent mode imports these directly:

   | Today in the skill (copy) | Import from the workflow |
   |---|---|
   | comparison routes | `matching/recall_balance.py` `recall_routes` |
   | agrifood-nexus gate | `matching/recall_balance.py` `scope_failure` |
   | second-look rules | `recall_balance.py` `CHALLENGE_CODES`, `ADMINISTRATIVE` |
   | duplicate check | `recall_balance.py` `near_duplicate` |
   | status notices | `rules/proposal_status.py` |
   | workbook writer | `core/excel_writer.py` `build_policy_mapping_rows_workbook` |
   | format check | `core/export_validator.py` `validate_exported_workbook` |
   | agent instructions, Roadmap criteria | `rules/profiles.py` `load_profile(profile_id)` |

   The 6O water-service gate only exists inside a function that needs a running pipeline. Add a small pure
   helper next to it that both use. It must not change workflow behaviour: check that older profiles' requests and
   outputs are unchanged (AGENTS.md rule for shared modules).
3. **Rules generated from a profile.** `agent_mode/build_skill.py --profile <id>` writes the agent's rules files
   and Roadmap criteria from `load_profile`, or from a frozen run's `profile/` folder with `--frozen <run>`.
   It records the profile id, rules version and fingerprint in the skill and in every run's review workbook.
4. **Fingerprint test.** A test fails when the skill's recorded fingerprint differs from the profile it names, so
   rules can only change through a new profile, the same as for the API workflow.
5. **Claude chat package.** `build_skill.py --package` also makes the `.skill` file for claude.ai. Chats may lack
   the package's libraries, so the build copies the few needed functions into the package. A test checks the
   copies give the same answers as the originals on a fixed set of sample texts.
6. **Coding-agent instructions.** Add an "Agent mode" section to both AGENTS.md files: rules come only from a
   profile, never edit generated rules by hand, never start a paid API run from agent mode. Add a one-line
   `CLAUDE.md` ("Read and follow AGENTS.md") so Claude Code reads the same file Codex reads.
7. **Version 1.3 behaviour (general, from the three test runs; no document-specific rules):**
   - a rejection where no specific Action passes must quote the domain Other's reading it tested and say why
     the measure falls outside it; `pm.py` refuses it otherwise;
   - the model does not apply the agrifood-nexus test itself; the gate does;
   - the second look writes the best case for inclusion before ruling;
   - validation names the criterion it tested hardest for each approved row;
   - the omission audit gives each uncovered cue a disposition (covered, added, out of scope with reason);
   - a Low rating must name the component whose scope is limited, otherwise it is recorded as Medium.
8. **Tests** in `tests/test_agent_mode_*.py`, offline only: quote check, gates equal the workflow's, workbook
   passes the export validator, fingerprint test, package copies equal originals.
9. **Notes.** `docs/changes/agent-mode-1.md` written after implementation, describing what the code really does;
   README updates for every folder touched.

## Keeping both aligned (routine)

- Any rule change is a new profile; then run `build_skill.py` for it. The fingerprint test catches forgotten steps.
- Any change to a shared check lands in the workflow once and reaches agent mode by import.
- After a rule or code change: run agent mode and the API workflow on one law and one plan, score both with the
  same tools, and record the result. Use held-out documents (not the two Kenya benchmarks) as well.

## Option B, later: the agent as the workflow's model

The workflow can take a different model connection (`client_factory` in `workflow/transport.py`). An "agent"
connection would write each request to a file and wait for Claude Code or Codex to answer it. Every stage, gate,
vote and receipt stays exactly the same; only the model differs. Cost: about 900 requests per law answered one by
one, so slow and heavy on plan usage limits. Worth a pilot once agent mode 1 works.

## Decisions for the author

1. **Which rule text agent mode follows.** The live paper-baseline profile no longer has the frozen paper runs'
   fingerprint (bb26e972…), because general-v1 code sits in fingerprinted shared files (see prompt-cache-v1 notes).
   Recommendation: use the frozen paper text (`--frozen`) until the live fingerprint is restored, then switch.
2. **Default model** for agent mode, and whether matching and validation use a stronger model than screening.
3. **Keep the claude.ai skill?** Recommendation: yes, built from the same folder.

## Risks

- Results vary from run to run with one model (27 vs 32 Core on the same document). Agent mode is a first pass,
  not a replacement for benchmark runs.
- Plan usage limits: a long law can use much of a day's allowance.
- iCloud Drive can damage a Git repository; keep the working copy outside iCloud and push to GitHub.
