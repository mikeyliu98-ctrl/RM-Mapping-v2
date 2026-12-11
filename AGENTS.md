# AGENTS.md: AI Agent Policy Mapping Tool

Extracts policy actions and quantitative policy targets from government policy documents and matches each
to the FAO Global Roadmap (129 Actions, 10 domains) to build the policy database.

## Layout
- `policy_mapping_v2/`: the product. Read `policy_mapping_v2/AGENTS.md` before changing code.
- `agent_mode/`: policy mapping done by you, the coding agent, with no API calls. See "Agent mode" below.
- `Indonesia_validation/`: review of the Indonesia database workbook (Excel work, no code).
- `archive/`: earlier tools, versions and runs. Read-only reference; v2 imports nothing from it.
- `policy_mapping_workflow`: link to `archive/policy_mapping/workflow_v1.0_2026-10` so paths saved in old runs
  still resolve (it holds a `v2.0` link back to `policy_mapping_v2`). Never delete, rename or "fix" these links.

## Always
- One Git repository: this folder (GitHub `RM-Mapping-v2`). `policy_mapping_v2/` had its own repository
  until 11 Dec 2026; its history (commits up to 69b4172, tag `v2.0-legendary`) is kept outside the project in
  `~/policy_mapping_v2-history.git`. Never create a `.git` inside a sub-folder.
- The project author decides every policy-interpretation question: what counts as a commitment vs. a
  recommendation, multi-sector targets, broad "Other" codes, one row vs. several. Ask; never encode your own ruling.
- Never start anything that calls a paid model (workflow runs, stages 3-7) without an explicit go-ahead.
  One law run costs about USD 5-6.
- Never print, log or commit API keys (`policy_mapping_v2/.streamlit/secrets.toml`).
- Ask before deleting or moving files. Keep folders lean, but remove a file only after its content is verified
  elsewhere and the user has agreed.
- iCloud Drive syncs this folder and creates conflict copies named `... 2.md`. Never treat them as real data;
  report them, don't delete them.
- Write notes and docs in plain, short English for a non-programmer reader.

## Agent mode
- When the person asks you to map policy documents yourself, "use agent mode", or to map the PDFs in a folder,
  read and follow `agent_mode/AGENT_MODE.md`. These instructions are the same for Claude Code, Codex and
  Antigravity; `CLAUDE.md` and `GEMINI.md` only point here.
- For a folder: `batch.py start "<FOLDER>"`, then follow the `NEXT:` lines until `BATCH COMPLETE`. Results go in
  `<FOLDER>/output/` (created if missing), one sub-folder per PDF.
- Agent mode never calls a paid model. Never start the API workflow (`policy_mapping_v2`) from agent mode.
- The `policy-mapping-agent` skill (`.claude/skills/`, `.agents/skills/`) is generated from
  `agent_mode/agent_skill/SKILL.md` and only points to `AGENT_MODE.md`. Change instructions in `AGENT_MODE.md`.
- The rules in `agent_mode/references/` are frozen copies of a rule profile: never edit them by hand.

## Indonesia_validation/
- `Database_Indonesia_validated.xlsx` is the master. Edit it only at XML level (sheet2 = Policy Actions,
  columns Y-AC; sheet3 = Metrics, columns AB-AF) so pivots and external links survive. Never re-save it
  with openpyxl, pandas or Excel automation.
- `Database_Indonesia.xlsx` is the original Codex output: never change it.
- Back up the master before editing it; keep only the latest backup (ask before removing the older one).
- All logs go into the sheets of `Indonesia_validation_log.xlsx` (Change log, Source check log, Documents,
  Findings, ...). No new CSV or Markdown logs. That workbook has no formulas or pivots, so openpyxl is fine there.
- Sources: `Policy documents/`, and `Web page PDFs/` named `DOC-ID_<registered title>.pdf`. Downloading
  sources is allowed without asking. Saved Safari pages carry header/footer lines: never quote them.
- Source check (Y/N): is the described content in the document, including every specific element (numbers,
  dates, names)? A wrong value in Metrics keeps Y with a note. This convention is not yet confirmed by the
  author, so put doubtful rows in the Findings sheets instead of flipping them.
- Roadmap check: a wrong code with no qualifying replacement is N, "No qualifying Roadmap Action – exclude",
  never mapped to Other.
