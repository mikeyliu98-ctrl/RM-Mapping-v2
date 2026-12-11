# Agent mode: policy mapping with a coding agent (no API calls)

These instructions work the same in Claude Code, Codex, Antigravity or any other coding agent that can run shell
commands and read files. You do the work of the policy-mapping workflow's five agents yourself; the Python
scripts in `agent_mode/scripts/` play the workflow's Python side. Nothing here calls a paid model.

`pm.py` maps one document: it reads the PDF page by page, checks every quote against the page text, prints the
Roadmap criteria to apply, enforces the deterministic rules of the paper baseline, keeps a ledger of every
decision, and writes the final workbook in the exact paper format. `batch.py` runs `pm.py` over every PDF in a
folder and puts all results in an `output/` folder inside it.

The rules you apply are the ones the paper runs used, word for word, in `agent_mode/references/`. Do not add
rulings of your own: where the rules are silent, decide the case on its source evidence and say why in the
explanation. The project author decides policy-interpretation questions; you never route anything to human
review. Never edit the files in `agent_mode/references/` by hand.

## Files

Paths below are relative to the repository root (the folder that holds `AGENTS.md`). If your session was opened
in another folder (for example the folder of PDFs, using the installed `policy-mapping-agent` skill), put the
repository root the skill names in front of them.

- `agent_mode/scripts/batch.py`: folder batches (start, next, status, skip, summary).
- `agent_mode/scripts/pm.py`: one document. Every command takes `--work DIR` (the work folder for that document).
- `agent_mode/references/rules_extraction.md`: Agents 1 and 2 (screening for actions and targets).
- `agent_mode/references/rules_matching.md`: Agents 3 and 4 (Roadmap matching).
- `agent_mode/references/rules_validation.md`: Agent 5 validation, and the second look at exclusions.
- `agent_mode/references/rules_omission.md`: Agent 5 omission audit and zero-row challenge.
- `agent_mode/references/roadmap_criteria.json`: the 129 Roadmap Actions with the v2.8 criteria (read through `pm.py`).
- `agent_mode/references/provenance.md`: where everything comes from and how this differs from the full workflow.

Read each rules file once, when its phase starts (they are long; do not reread them for every batch of pages).
If your earlier reading of a rules file is no longer available to you, read it again before continuing that
phase. In a folder batch, read them again when you start a new document only if you no longer have them.

## Setup (once)

The scripts need Python 3.10+ with `pdfplumber` and `openpyxl` (see `agent_mode/requirements.txt`). Use the
workflow's environment if it exists, otherwise any Python that has those packages:

```sh
policy_mapping_v2/.venv-macos/bin/python -m pip install -r agent_mode/requirements.txt   # once
```

Set two names for yourself: `PY` = that Python (for example `policy_mapping_v2/.venv-macos/bin/python`), and
`PM` = `$PY agent_mode/scripts/pm.py`. The `NEXT:` lines the scripts print already use the Python you ran them
with and absolute paths, so you can copy them as they are.

## Map a whole folder (batch)

When the person gives you a folder (for example "map the PDFs in ~/Documents/Kenya"):

1. `$PY agent_mode/scripts/batch.py start "<FOLDER>"`. It lists the PDFs directly inside the folder (not in
   sub-folders), creates `<FOLDER>/output/` if it does not exist (an existing `output` folder is reused), and
   gives each PDF its own folder `<FOLDER>/output/<document>/` with its work folder `work/` inside.
2. **Follow the `NEXT:` lines.** `batch.py next "<FOLDER>"` names the document to work on and its exact next
   command. Map that document with the steps below, using the work folder and the `build` command that
   `batch next` printed, so the workbook lands in the document's output folder. Write your JSON answer files
   (batch files, decisions, reviews) in that document's output folder.
3. After each `build`, run `batch.py next "<FOLDER>"` again and continue with the next document. Do not stop
   between documents to ask; the person asked for the whole folder.
4. When every document is done, `batch next` prints `BATCH COMPLETE` and writes `<FOLDER>/output/batch_summary.md`
   (rows per document, skipped documents, links to the workbooks). Reply with one or two lines per document.

Other commands: `batch.py status "<FOLDER>"` (one line per document), `batch.py skip "<FOLDER>" --pdf NAME
--reason "…"` for a file that is not a policy document or cannot be read (say so in your reply; never skip a
policy document to save time), `batch.py unskip`, and `batch.py summary`. Run `start` again to pick up PDFs added
to the folder later. A finished document is never redone: its workbook in the output folder marks it done.

**Sessions run out.** A folder of laws is a lot of work for one session. All progress is saved on disk after
every command, so if your context is getting long, finish the current command and tell the person: "start a new
session and say: continue the agent-mode batch for <FOLDER>". The new session runs `batch.py next "<FOLDER>"`
and carries on where you stopped.

## Map one document

For a single PDF without a batch, pick a work folder named after the document (for example
`work/kenya_livestock_bill`) and call it `W`; then follow the steps below and build to a path the person chose.

## Steps for each document

Keep your output short: the person wants the workbook, not a commentary. Do not echo page text or JSON back.

**The golden rule: after every command, read the `NEXT:` line it prints and do that.** At any time,
`$PM status --work W` shows progress and the exact next command. All state lives in the work folder, so you can
always resume from `status` (or from `batch.py next` in a batch).

### 1. Start
1. Run the `init` command that `batch next` printed (or `$PM init "<PDF>" --work W` for a single document). It prints the first pages.
2. From those pages, fill in the document details:
   `$PM meta --work W --country "Exampleland" --title "The Fisheries Management Bill, 2025" --year 2025 --publisher "" --kind legislation --status proposal`
   - `--title`: the document's own title, as printed.
   - `--year`: publication or adoption year of the document (not a plan horizon such as 2030). Leave it empty
     if the source does not establish it. `--publisher`: only if the document states it.
   - `--kind legislation` for acts, bills, regulations; `--kind plan` for plans, strategies, visions, policies.
   - `--status`: from the document as a whole. `proposal` for a bill or draft ("Proposal only. Adoption or
     commencement is unverified."); `approved` for an adopted plan, vision or strategy with scheduled measures
     ("Approved measure. Implementation is planned or pending."); `unverified` when status is unclear;
     `implemented` only when the document shows the measures in force. The script adds this notice to every
     explanation.
3. Tell the person in one line what you are mapping and roughly how long it is (in a batch: which document of how many).

### 2. Screening: Agents 1 and 2 (read `agent_mode/references/rules_extraction.md` first)
For each batch: `$PM show --batch N --work W`, read every page, write `batchNNN.json`, then
`$PM add --file batchNNN.json --work W`.

- Screen every page; a batch with nothing in it is still submitted (`"actions": [], "targets": []`), because
  that is how page coverage is recorded.
- Recall first: keep every plausible measure on land, water, agriculture, food, rural or pastoral communities,
  education access, social protection, equity or rights, even when its Roadmap fit is uncertain. Matching decides
  later. Put clearly out-of-scope text (tourism, banking, general business, housing, elections) in `not_included`
  with a short reason.
- Split composite provisions and lists: one measure (one mechanism) per action. A quantity inside an action
  sentence is ALSO a target. A range ("8-10 laboratories") is two target rows, `range_bound` "lower" and "upper".
- `quote` must be copied from the page text: the complete sentence, clause or list item, including the words that
  make it a commitment. Copy numbers exactly. The script stores the exact source wording (OCR errors and all),
  so do not fix typos. If `add` reports an error, nothing is saved: fix the items it names and rerun.
- If a page shows "LITTLE OR NO TEXT", the script will ask you to run `$PM image --page N --work W`. Look at the
  image, type out its text into a .txt file and run `set-text`. For a photo or blank page, write one line such
  as `[No text on this page: photograph]`.

Batch file format (all keys shown; omit optional ones you do not need):
```json
{"batch": 3,
 "actions": [
  {"page": 12, "quote": "(c) license and inspect fish landing sites and fish processing establishments;",
   "clause": "5(c)", "policy_action": "License and inspect fish landing sites and fish processing establishments.",
   "instrument_type": "Regulation", "domain_hint": "Fisheries and Aquaculture",
   "list_group": "s5-functions", "note": ""}],
 "targets": [
  {"page": 31, "quote": "The Ministry will equip 8-10 regional soil testing laboratories by 2028.",
   "target_description": "Equip regional soil testing laboratories, lower bound", "target": "Equip 8 laboratories",
   "target_numeric_value": 8, "units": "laboratories", "target_context": "Absolute increase target value",
   "by_when": "2028", "baseline_value": null, "baseline_year": null, "beneficiary_or_coverage": null,
   "range_bound": "lower", "domain_hint": "Soil and Water"}],
 "not_included": [{"page": 16, "quote": "…", "reason": "Tourism: outside all ten domains"}]}
```
- `page`: the PDF page number shown in the `=====` header (not the printed page). `clause`: for legislation, the
  section and paragraph, for example `12(2)(b)`; leave it out for plans.
- `policy_action`: short English description that begins with the source's verb and keeps its force and role
  ("Empower…", "Support…", "Require…"; "may" is a power, not a duty). No outcomes or mechanisms the quote lacks.
- `instrument_type`: Vision, Regulation, Public investment, Subsidy, Tax incentive, Credit or finance, Insurance,
  Capacity building, Research and development, Data system, Institutional coordination, Awareness campaign.
  Classify the stated delivery mechanism; Public investment needs a stated spending or financing commitment.
- `domain_hint`: Livestock, Fisheries and Aquaculture, Crops, Enabling Healthy Diets for All, Forests and
  Wetlands, Soil and Water, Food Loss and Waste, Clean Energy, Inclusive Policies, Data. It only steers which
  criteria are shown.
- Targets: `target_description` starts with a verb and states what is quantified, without the number;
  `target` states direction, value and unit ("to" for an endpoint, "by" for a change); `target_numeric_value` is
  a plain number (1.2 million hectares is 1200000); `target_context` is one of the six values in the rules, or
  null; `by_when`, baselines and beneficiaries only when the source states them.
- `list_group` (optional): the same short label for items of one list; it only matters for the optional
  one-row rule at export.

### 3. Matching: Agents 3 and 4 (read `agent_mode/references/rules_matching.md` first)
`$PM options --next 8 --work W` prints up to 8 candidates with their source context, the codes you MUST
compare, suggestions, and the full criteria. Decide each candidate, write `decisions.json`, run
`$PM decide --file decisions.json --work W`, and repeat until none are waiting.

```json
[{"id": "A0012", "match": "XX", "alignment": "Medium",
  "compared": [{"code": "XX", "pass": true, "why": "the measure is one of XX's qualifying interventions for its object"},
               {"code": "YY", "pass": false, "failed": ["better_action"], "why": "XX names the mechanism directly"},
               {"code": "WW", "pass": false, "failed": ["object"], "why": "WW requires a different object"}],
  "instrument_ok": true, "explanation": "…mechanism, object, outcome, why the alternatives lose, why Medium…"},
 {"id": "T0007", "match": null, "rejection_code": "PROJECTION_NOT_TARGET",
  "compared": [{"code": "VV", "pass": false, "failed": ["outcome"], "why": "…"}], "explanation": "…"}]
```
(XX, YY, WW, VV stand for real Roadmap codes.)
- Test each option against its full criteria: intervention, object, outcome, actor, scale, mechanism, mandatory
  qualifiers, disqualifiers. `failed` names the tests that fail: intervention, object, outcome, actor, scale,
  mechanism, qualifier, disqualifier, better_action.
- **Any domain.** The domain hint you gave at screening only steers what is printed, and it can be wrong. For
  each candidate, ask which Action in ANY domain names its mechanism and object. The first
  matching screen prints all 129 Actions once (`$PM roadmap --index` reprints them); add any plausible Action from
  another domain to `compared` after reading it with `$PM roadmap --show CODE`.
- Read each option's **disqualifiers first**. A specific Action whose disqualifier describes the measure fails,
  however close its title sounds; then test the domain Other.
- Read every **"Action-specific reading"** line, above all the domain Other's (always printed in full). These
  readings say which measures belong where, and they apply "before older examples for the same pathway".
- **Inherent outcome** (rules_matching.md, mechanism crosswalk): "When the measure is itself one of an Action's
  listed qualifying interventions, or, for a domain Other, a substantive sector intervention, the outcome that
  intervention serves is its evident purpose. Do not exclude it only because the clause does not restate that
  outcome." Use WRONG_OUTCOME only when the measure's evident purpose differs from the Action's outcome.
- A passing specific Action beats a domain Other. Use Other only after the relevant specific Actions fail
  (record them), and only for a substantive sector intervention; it is not an uncertainty bucket.
- Ratings: High when every component is explicit, Medium when all are present but scope or detail is narrower
  than the Action, Low only for "a recognizable component at materially limited scope". "Low is not a fallback
  for uncertainty". "A future start date or pending approval by itself is not a reason to ... downgrade alignment"
  (proposal-status-1).
- Optional keys: `"second": "CODE"` (targets only: a second linkage independently supported by the same target);
  `"instrument_ok": false` with `"instrument_fix": "Regulation"` when the label is wrong and the source shows
  the right one (with `instrument_ok` false and no fix, the label is exported as "Unverified"; an instrument
  problem never excludes a measure); `"wording_fix": {"policy_action": "…"}` when the description overstates
  the source's force or role.
- Rejection codes for actions: NOT_POLICY_ACTION, WRONG_OBJECT, WRONG_OUTCOME, WRONG_SCALE, MISSING_QUALIFIER,
  BETTER_ACTION_EXISTS, COMPOSITE_ACTION, INCOMPLETE_EVIDENCE, NON_VERBATIM_QUOTE, SUPERSEDED_TEXT; for targets
  also NOT_POLICY_TARGET, BACKGROUND_ONLY, PROJECTION_NOT_TARGET, COMPOSITE_TARGET.
- The script refuses decisions that skip a required comparison, choose an Other while a specific Action passes,
  or choose an Other without testing a specific one. It also applies the agrifood-nexus gate (9A, 9M, 9N, 9O,
  0L need an agrifood, natural-resource or rural object in the measure itself) and the water-service gate for
  6O, and reports any row it excludes.
- Explanations: concise, about the evidence (the status notice is added for you).
- `pm.py roadmap --show CODE` prints any other Action's criteria; `--domain "Crops"` lists a domain.

### 4. Validation: Agent 5 (read `agent_mode/references/rules_validation.md` first)
`$PM review --next 10 --work W`, then `$PM verdict --file reviews.json --work W`. Try to disprove each row:
source validity, wording, atomicity, the strongest Roadmap Action, every criterion, the rating, the numbers.
```json
[{"id": "A0012", "verdict": "APPROVE"},
 {"id": "A0015", "verdict": "REVISE", "match": "ZZ", "alignment": "Low", "failed_gates": ["G15"],
  "error_codes": ["BETTER_ACTION_EXISTS"], "explanation": "…"},
 {"id": "T0004", "verdict": "REJECT", "failed_gates": ["G19"], "error_codes": ["PROJECTION_NOT_TARGET"],
  "explanation": "…"}]
```
REVISE may change `match`, `alignment`, `second`, `instrument_type`, `wording_fix`, or give a longer exact
`quote` from the same page. Disproving means finding a failed criterion, a triggered disqualifier or a stronger
Action, not asking the quote to restate an outcome the measure inherently serves (the inherent-outcome rule
above). "Field defects are not linkage defects" (rules_validation.md, burden-of-proof ruling H): fix wording,
rating or locator with REVISE rather than rejecting a supported linkage. Gates are G1-G20 (rules_validation.md section 4). A rejection whose only problem is
the instrument keeps its linkage (the script exports the label as Unverified).

### 5. Second look at exclusions
`$PM second-look --next 8 --work W` shows excluded candidates whose exclusion was a substantive Roadmap-fit
reason, without the earlier reasons. Look for the strongest linkage the complete source supports (rules in
rules_validation.md, "Second look"); answer in the decisions format and run
`$PM decide --second-look --file second_look.json --work W`. An inclusion goes back to validation as the
tie-break.

### 6. Omission audit (read `agent_mode/references/rules_omission.md` first)
`$PM coverage --pages a-b --work W` lists, page by page, list items, clauses and commitment sentences that no
candidate quote covers. They are a navigation aid, not proof. Work through every listed cue one by one: is it a
government commitment on land, water, agriculture, food, rural or pastoral communities, education access,
social protection, equity or rights, or a quantity it commits to? If so, and no candidate covers it, it is a miss,
even if its section heading is about something else. Reread a page with `show --pages` when needed. Add genuine
misses with `$PM add --omission --file omission.json --work W` (same format, no `batch`), then
`$PM audited --pages a-b --note "what you checked" --work W` (at most 8 pages per call, only pages that
`coverage` has shown, with a note that names what you dismissed and why). Added items go through matching,
validation and the second look again; follow `NEXT`.

### 7. Duplicates, zero rows, export
- `$PM dupes --work W` lists likely duplicates. Merge only the same measure, actor, mechanism and conditions:
  `$PM merge --keep A0012 --drop A0019 --reason "…" --work W`. Different obligations, institutions, conditions
  or target endpoints stay separate. In plans, a flagship item that restates a measure already in the prose is a
  duplicate: "keep one action with the fuller wording and evidence, and send the quantities to targets"
  (plan-robustness-1, rule 5). Then `$PM dupes --done --work W`.
- If nothing is included, do the zero-row challenge (rules_omission.md section 7) and record it with
  `$PM zero-row --note "…"`.
- Build with the exact `build` command that `batch next` prints (single document: `$PM build --out "<outputs folder>/Policy_Mapping_<Country>_<Short title>.xlsx" --work W`). This writes the
  workbook (sheets Policy Actions, 13 columns, and Policy Targets, 20 columns, exactly as in the paper runs),
  checks its format, and writes `…_review.xlsx` with every candidate, decision and reason, including the
  exclusions an analyst should check. Add `--one-row-lists` only if the person asks for the author's one-row rule
  of 30 Nov 2026 (list items sharing a Roadmap Action combined into one row).
- In a batch, run `batch next` and carry on with the next document without waiting. When the batch is complete (or for a single document), reply with one or two lines per document: rows included, anything the person should look at (pages
  transcribed from images, rows the gates excluded, dropped items).

## Long single documents

A long law can have hundreds of candidates. Work steadily batch by batch; never skip pages to save time, and
never mark a batch screened without reading it. If the session is getting long, finish the current command and
tell the person to start a new session and say "continue the policy mapping of <PDF> in <work folder>"; the new
session runs `$PM status --work W`. (`$PM pack --out FILE.zip --work W` still makes a checkpoint zip for moving
the work to another computer or a Claude chat.)

## Testing against a reference workbook

To compare this run with a workflow run or the benchmark reference:
`$PM compare new.xlsx reference.xlsx --out comparison.md`. It pairs rows by page and quote and lists code
agreement, disagreements and rows found by only one side.
