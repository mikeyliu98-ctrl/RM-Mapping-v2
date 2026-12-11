# Kenya Vision 2030: failure patterns across today's runs, and how to fix them

Scope: the six Vision 2030 runs scored against reference 1.2.1 (actions, Core and Contextual; targets).
- `2026-11-25_23-57-38` (recall-balance-v4)
- `09-25-31` (v5)
- `11-48-20` (v5 with fixes; Stages 6–8 of `11-06-13`)
- `13-33-55`
- `14-17-48` (repeat)
- `15-48-25` (repeat)

The last three share one profile, `…+prose-plan-coverage-1`, so together they measure
repeatability.

Method: I decoded each run's Stage 3–7 outputs and followed every reference measure through these steps:
1. Agent 1/2 candidate or self-rejection;
2. Stage 5 evidence;
3. Agent 3/4 match;
4. Agent 5 final validation;
5. Stage 7 additions;
6. export row.

The row-level scores are in the benchmark workbook, one sheet per run.

## 1. Results at a glance

| Run | Core actions /21 | Context actions /19 | Core targets /13 | Exclude rows | Agent 3 include → Agent 5 exclude | Agent 3 exclude → Agent 5 include |
|---|---|---|---|---|---|---|
| 23-57 (v4)* | 15 | 10 | 7 | 9 (13 rows) | 10 | 10 |
| 09-25 | 15 | 7 | 11 | 2 | 2 | 2 |
| 11-48 | 15 | 15 | 11 | 0 | 8 | 3 |
| 13-33 | 17 | 11 | 13 | 1 | 6 | 2 |
| 14-17 | 17 | 13 | 12 | 3 | 11 | 5 |
| 15-48 | 16 | 12 | 11 | 1 | 5 | 7 |

\*Earlier rules profile (recall-balance-v4); not directly comparable.

Across the four v5-era runs (11-48 to 15-48), the 61 included reference measures fall into three groups:
- **30 are found every time.** These are the farm-water, dam, irrigation, fund, registry and fertiliser
  measures, and the dam and irrigation targets.
- **7 are never found:**
  - A04, computerised land registries, which is never found on its own row;
  - A22, Tier 1 markets as an action;
  - A23, co-operatives;
  - A24, strategic investors;
  - T01–T03, expected GDP and land-use results.
- **24 come and go between runs.**

The workflow's ceiling on this document is high. **Its main problem is that results vary from run to
run.** Each failure below explains part of that variation.

Over these four runs there were **65 losses** (one reference measure missed in one run) and **5 rows that
should have been excluded**:

| # | Failure pattern | Losses | Measures affected |
|---|---|---|---|
| P1 | Extraction coverage gaps on dense pages and flagship lists | 17 | A01, A10, A22, A23, A24, A26, A30, A33, A34, A44, A45, T12 |
| P2 | The same measure is judged differently on different runs (Roadmap interpretation) | 13 | A07, A16, A17, A21, A22, A23, A38, A43, A45, T10 |
| P3 | Policy question: is a quantified "expected result" a target? | 13 | T01–T04 |
| P4 | A wording, quote or field defect that could be corrected becomes an exclusion | 10 | A04, A05, A06, A10, A22, T21, T22 (Livestock B52 too) |
| P5 | Several measures bundled into one row | 7 (+2 partial) | A03–A06, A07 |
| P6 | Range endpoints rejected as "fragmenting" the range | 3 | T08, T09 |
| P7 | Rows that should have been excluded get in because ineligibility was not proven | 5 rows (+2 in 09-25) | X19, X21 ×2, X25, X30 |
| P8 | Duplicate and restated rows (adds noise but no breaches) | 1–3 rows/run | A31/A32 duplicates, targets restated as actions |
| P9 | Process problems: the latest rules were never run; Kenya-specific code | — | All |

## 2. Patterns, evidence, root causes and solutions

### P4 — A defect that could be corrected becomes an exclusion (fix first: cheap and deterministic)

**What happens:** Agent 3 or 4 matches correctly. Agent 5 agrees the linkage is plausible, then rejects
the row because the **wording or quote** would need a correction that its role cannot make.
- 13-33, A04, A05 and A06, all G7 / INCOMPLETE_EVIDENCE. The source only says the land policy "will
  facilitate" each item, so Agent 5 judged that the action wording overstates it and needs a source-field
  correction.
- 14-17 and 15-48, A10. The quote lacked the governing words that make it a commitment to introduce new
  land-use policies.
- 09-25, 11-48 and 13-33, T21. The source says "less than 3%"; the row recorded baseline 3.0.
- 11-48, T22, and T21 again. The quote omitted the heading that controls the deadline ("The flagship
  environment projects for 2012 are").

Agent 5 states the constraint itself: "REVISE is limited to linkage, alignment, or terminology judgments;
this row must be rejected and rerouted for source-field recovery."

The rejected row goes to source repair, and the repair fails:
- 14-17, A21/A22: "Corrected quote is not one exact span on the original assigned PDF pages".
- 14-17, A04: "Image/table source corrections require independent visual verification".

**Root cause:** `matching/source_corrections.verify_patch` was written for legislation:
- the corrected quote must be one exact span of the *native* PDF text, which fails on two-column pages and
  on curly quotes and hyphenation;
- pages flagged `layout_sensitive` are refused;
- it requires a bound `§` clause, which **a plan document never has**.

So for Vision 2030 any "needs a field correction" verdict is in effect a permanent exclusion.
Livestock B52 (LOCATOR_MISMATCH) is the same pattern.

**Solutions:**
1. **Complete quotes before matching (Stage 5, Python).**
   - Extend every quote to the full sentence containing it, plus the lead-in of any list it sits in
     (for example "This will be achieved through: …"). Use the locked extraction text, which is already
     verified.
   - The governing words ("will facilitate", "introduce new land-use policies") then always reach
     Agents 3–5.
   - This applies to every document, not one phrase.
2. **Separate the linkage verdict from field issues.** Agent 5 returns its linkage decision plus a
   `field_issues` list, typed as `modality`, `quote_scope`, `baseline_qualifier`, `locator` or `number`.
   Python then:
   - applies the fixes it can verify: prefix the governing verb ("Facilitate …"); widen the quote to the
     verified sentence; turn "less than X" into an empty baseline plus a qualifier; correct the locator
     from the verified span;
   - **never excludes a row for a field issue alone.** If a fix cannot be verified, the row keeps the
     linkage the reviewers agreed and carries an audit flag "wording needs review".
3. **Make source repair work for prose:**
   - match against the locked extraction text, with whitespace, hyphenation and quote marks normalised;
   - allow multi-span quotes joined by " … " when every span is verified on the assigned pages;
   - skip the `§` requirement when the document type is not legislation.
4. Small deterministic fixes:
   - "a million" / "a thousand" in `normalize_number_words`. "a million hectares" sent T03 to schema
     quarantine in 13-33.
   - A comparator field for baselines ("less than", "about", "over").

*Expected effect:* A04, A05, A06, A10, T21 and T22 become stable, and Livestock B52 recovers.
Test it by replaying the saved Stage 5 outputs offline.

### P7 — Excluded-type measures get in because the burden of proof is inverted

**What happens:** every breach in the v5 runs follows the same route:
1. Agent 3 excludes the measure.
2. Agent 5 revises it to an inclusion.
3. `AUTOMATIC_MAPPING_MAJORITY` settles the disagreement by a 2:1 vote.

Example, X21 in 13-33 (public-private partnerships for water and sanitation, 6O):
- Ballot 2 kept the exclusion: no agrifood link.
- Ballots 1 and 3 included it, reasoning that the text "does not establish an urban-only scope, so 6O's
  urban water/sanitation disqualifier cannot be applied".

The absence of evidence for a disqualifier was treated as eligibility. The same route produced:
- X25 (equitable water and sanitation services → 9O, 09-25 and 14-17);
- X30 (non-discrimination in elections → 9A, 09-25 and 14-17);
- X19 (output-based health access → 9O, 14-17).

**Root causes:**
- The voting prompt and the Agent 5 prompt never say that eligibility must be **shown positively**.
- `scope_gate` covers 9A/9M/9N/9O/0L but not the general "Other" codes (6O, 3N, 1J, 2J, 5N) or 9J.
- Its word list admits generic words: "water" is a sector term, and `_EQUITY` contains "equit", which I
  added for the user-approved devolved funds. So drinking water, sanitation and health-service measures
  pass.
- **The gate runs too early.** In 14-17 the scope gate excluded X19 at 13:33:26 (Stage 7). A focused
  exclusion review re-included it at 13:34:34, and nothing applied the gate again.

**Solutions:**
0. **Apply the gates as final checks.** Run `scope_gate`, plus the nexus check in point 2, inside
   `finalize_rows`, after every recovery path: automatic vote, focused exclusion review, inclusion
   challenge and Stage 7 additions. No later step can then undo the gate.
1. **Burden-of-proof rule.** Add it to the Agent 3/4/5 prompts and the voting task: *"A Roadmap linkage
   needs positive evidence of the domain object or actor and of the outcome. A disqualifier that is not
   triggered never establishes eligibility."*
2. **Nexus evidence for general "Other" and cross-cutting codes.**
   - Applies to 6O, 3N, 1J, 2J, 5N, 0L, 9A, 9J and 9O.
   - The reviewer must cite the **nexus words** from the quote or the verified governing clause.
   - Python checks that the words are there, and checks them against a **positive** nexus list.
   - Water counts only with irrigation, livestock, catchment, watershed, basin or agricultural context.
     Sanitation, sewerage, domestic or urban supply and health care do not count on their own.
3. **Overturning an exclusion into one of those codes needs unanimity.** Both reviews must include, or
   Python must confirm the cited nexus words. A 2:1 majority still decides between two inclusions or
   between specific codes.
4. Tighten the 9O equity exception: a fund, credit or social-protection **mechanism** aimed at an equity
   group. Equity wording in a service measure is not enough.
   - The user-kept A40, A02, A41 and A42 still pass.
   - X25 and X19 no longer pass.

*Expected effect:* 0 rows that should have been excluded in all 3 runs. Recall must hold: A01, A14, A39
and A45 also reach inclusion through this same route, so test these recoveries alongside the breaches.

### P6 — Range endpoints: Agents 2 and 5 follow opposite rules

**What happens:**
- Agent 2 writes the 1,000–1,500 Producer Business Groups range as a lower-bound row and an upper-bound
  row.
- Agent 5 rejects them as DUPLICATE_SAME_SOURCE, saying they "fragment one range": the lower bound in
  14-17, both bounds in 15-48.
- In 14-17 Agent 2 itself self-rejected a range with "A range is a single candidate".

**Root cause:** the split rule appears 8 times in each of `target_extraction.txt` and
`target_matching.txt`. **`mapping_validation.txt` never states it**: its only endpoint wording is about
baselines. The rescue in `protect_range_endpoints`
(target-range-pairs-1) only fires when the companion bound was *approved*, so it cannot help when both
are rejected.

**Solutions:**
1. One shared *target representation convention* block in every prompt that handles targets: Agents 2,
   4 and 5, the omission audit and the challenge. It covers range endpoints, count plus capacity, "at
   least", per-unit minimums and baseline qualifiers.
2. At Stage 5, pair verified endpoints deterministically: link the row IDs and attach the source range.
3. Rescue rule: if **both** endpoints are rejected only for representation reasons (DUPLICATE_SAME_SOURCE,
   INCOMPLETE_EVIDENCE about "fragmenting"), the range is verified, and Agent 4 matched them, restore both
   under Agent 4's code with the lower of the two alignments.

### P2 — The same measure gets opposite Roadmap verdicts

| Measure | Included in | Excluded in (reason) |
|---|---|---|
| A21/A22/T10, "primary producers" markets, hubs and producer groups (3L) | 11-48, 13-33, 14-17 | 11-48 / 15-48: crops or farmers not identified |
| A23, producer co-operatives (3L) | 23-57 | 13-33, 14-17, 15-48: products not identified as crops (not extracted in 11-48) |
| A17, livestock processing facilities (1J) | 4 runs | 14-17: no 1J outcome shown; value addition not treated as one |
| A38, land-use mapping (0H/0L) | 4 runs | 14-17 and 15-48: 0H one-time-inventory disqualifier; 0L fallback refused |
| A43, girls' and nomadic enrolment (9B) | 3 runs | 11-48: 9B needs quality education; 9O fallback refused |
| A45, human-rights alignment (9A) | 23-57, 15-48 | 13-33 |
| T04, 1.2 million ha newly cultivated | 4 runs | 15-48 / 23-57: "expected to generate" read as a projection |

**Root cause:** the criteria leave gaps in interpretation that each reviewer closes differently. Typical
gaps: whether "primary producers" means farmers; whether value addition is a livestock outcome; whether
the domain "Other" action can take a measure after a specific action's disqualifier rules it out.

**Solutions:**
1. **A versioned interpretation ledger** (`rules/interpretations.md`). Short general rulings, each with
   examples from more than one document, injected into Agents 3, 4 and 5 and the voting prompt. Proposed
   rulings:
   - (a) Primary producers, smallholders, pastoralists, fisherfolk and producer co-operatives are agrifood
     actors whatever the section heading says.
   - (b) When a specific action's disqualifier fires, test the same evidence against that domain's
     *Other* action. This applies to every domain: 0H→0L, 9B→9O, and so on.
   - (c) Processing, value-addition and market-standard infrastructure for livestock, crop or fish
     products meets the value-chain outcome of 1J, 3N or 2J.
   - (d) Enrolment or access measures for rural, pastoral, nomadic or girls' groups count as 9B access.
2. **Consistency inside a run:** when two candidates share a measure key (normalised object plus
   mechanism, for example the prose and flagship versions of the producer groups), Agent 5 sees both
   together and decides once.
3. Track **decision stability** as a metric: re-validate a 10% sample twice and report how often the
   verdict flips.

Unlike the current Kenya regexes (see P9), these rulings apply to any document.

### P1 — Extraction coverage varies with chunk density

**What happens:**
- Agent 1's output for the same 6-page chunk C04 (pp. 19–24) ranged from **16 to 66 candidates** across
  runs. C03 ranged from 12 to 50.
- Whole flagship lists were skipped silently, with no candidate and no rejection:
  - 13-33, p. 22: medium dams, the Rahole canal, the irrigation schemes and the Tana Delta. Stage 7
    recovered two of them; A33 and A34 were lost.
  - 13-33 and 15-48, p. 18: the Tier 1 markets action (A22). Only the target was extracted.
- A24 (strategic investors) was never extracted as an action. Only its target was.
- A10 appears only as a late Stage 5/7 addition, whose short quote then fails under P4.

**Solutions:**
1. **Smaller, adaptive chunks for plan documents.** Use 2 pages, and split further when a page has more
   than N list items or more than M characters. `split_depth` already exists.
2. **A deterministic coverage ledger, the plan-document version of clause coverage.**
   - Python splits each page into sentences and list items.
   - It flags commitment cues ("will", "shall", "plans to", "aims to", build, establish, construct,
     introduce, rehabilitate) and items under flagship, strategy or initiative headings.
   - Every flagged unit must be cited by a candidate or by an explicit rejection.
   - Units nobody cited get a targeted re-extraction call before Stage 5.
3. **Pair actions and targets.** A quantified delivery commitment ("Build at least 10 Tier 1 markets",
   "Attract at least 10 investors") yields an action *and* a target. Python checks that every target with
   a delivery verb has a matching action, and routes it to Agent 1 if not.

### P5 — Bundled and composite rows

**What happens:**
- One row in 11-48 and 15-48 merged the land use policy, registries, spatial data infrastructure and
  dispute law (A03–A06), so A04 and A05 never get a row of their own.
- In 11-48 the disease-free zones and processing facilities were one row. Agent 5 rejected it as
  COMPOSITE_ACTION, so **disease-free zones (A16) was lost**; processing survived only because a separate
  row existed.
- Co-operatives plus branding (A23 with B01) was rejected as one unit in 3 runs (13-33 to 15-48).
- A07 (agriculture, livestock and fisheries processing) came out as fisheries only.

**Solutions:**
1. **COMPOSITE_ACTION never means exclude.** It sends the row to a split step: one governing verb with
   coordinated objects becomes one candidate per object, each keeping the governing verb and the full
   sentence as its quote (P4.1). The parts are then matched again.
2. Python flags candidates whose action text has two or more coordinated objects with different heads,
   *before* matching.
3. Make the sector split explicit: "agriculture, livestock and fisheries" gives three candidates, or
   one candidate with all three sector codes allowed. Never one sector alone.

### P3 — Policy question on "expected results" (needs your decision)

T01 and T02 (KSh 80–90 billion of GDP), T03 (1 million ha uncultivated land) and T04 (1.2 million ha
newly opened land) are stated as what the interventions "are expected to generate".
- Agent 5 rejects T01–T03 every time as PROJECTION_NOT_TARGET.
- T04 is accepted in 4 runs out of 6.

The reference counts all four as Contextual targets.
- **Option A:** treat quantified expected results of *named, adopted* interventions as targets, with
  `target_context = expected result`.
- **Option B:** remove them from the reference.

Either way, write the ruling into the ledger (P2.1) so the result is the same on every run.

### P8 — Duplicates and restatements

**What happens:**
- The prose dam measure and the flagship "2 dams, 2.4 billion m³" are both kept in 11-48, 14-17 and
  15-48.
- The hydro-met network appears with and without "600 stations".
- The irrigation-area target appears again as an action (11-48).
- Dedup sometimes keeps the weaker row. In 15-48, Agent 1 dropped the flagship producer-groups item in
  favour of the prose version, which then failed P2.

**Solution:** one deterministic restatement rule. If a flagship or list item repeats an existing prose
measure and adds only quantities, merge it into one action that keeps the fuller quote, and route the
numbers to targets. Run the key-based dedup before matching, not after.

### P9 — Process

1. **The latest rules have not been tested.** `14-17-48` and `15-48-25` are repeats (`repeat_snapshot`
   copies the profile), so prose-plan-repairs-1, target-range-pairs-1 and verified-programme-evidence-1
   were never active.
   - Show the active `rules_version` on the run page.
   - Add a "Repeat with current rules" option.
2. **Code written for one document.** `evidence/plan_commitments.py` matches Vision 2030 sentences
   directly: "the computerisation of land registries", "disease free zones and livestock processing
   facilities", "Tier N retail markets", "Creation of at least N wholesale hubs and X–Y …".
   - These raise the Kenya score and will not fire on any other document.
   - Replace them with the general mechanisms in P1, P4 and P5, and keep the Kenya sentences as
     regression fixtures.
3. **Evaluation.**
   - A single run cannot show an improvement: the spread here is ±2 Core.
   - Judge each change on 3 runs and on at least one held-out plan document, for example an agriculture
     sector strategy.
   - Automate this Kenya scoring (the trace scripts from this review) as `tools/benchmark_score_plan.py`.

## 3. Implementation order

| Phase | Work | Type | Fixes |
|---|---|---|---|
| 1 (1–2 days) | P4.1 quote completion; P4.2 `field_issues` channel and never exclude for a field issue alone; P4.4 number words and baseline comparator; P6.1–3 range convention and both-endpoint rescue; P9.1 run-page rules display and repeat option | Python + prompt text | A04, A05, A06, A10, T21, T22, T08, T09; Livestock B52 |
| 2 | P7.0 gates as final checks; P7.1–4 burden of proof, cited nexus words, unanimity to overturn an exclusion, tighter equity exception | Prompt + gate | All 5 exclude breaches |
| 3 | P2.1 ledger (with P3 decided); P2.2 decide shared-key candidates together; P5.1–3 split instead of excluding composites | Prompts + Python | A16, A17, A21, A22, A23, A38, A43, A45, T04, A03–A07 |
| 4 | P1.1 adaptive chunks; P1.2 coverage ledger; P1.3 action/target pairing; P8 restatement rule | Extraction | A22, A24, A26, A30, A33, A34, A44, T12 |
| 5 | P9.2 retire the Kenya regexes; P9.3 three-run plus held-out evaluation, automated scoring | Process | Generality |

**Acceptance criteria** (3 runs, current rules, not a repeat):
- Kenya Core actions ≥ 18/21 and Core targets ≥ 12/13 in every run;
- 0 rows that should have been excluded;
- no more than 10 unstable reference measures;
- Livestock Core ≥ 85/94;
- the held-out document scored, with no regression of more than 1 Core measure compared with today.

## Appendix — reference measures by run

✓ = full row with an accepted code; b = bundled; p = partial; w = wrong code; – = missing.
The last column gives the cause pattern for each miss in the v5-era runs.

| Ref | Tier | Measure | 23-57 | 09-25 | 11-48 | 13-33 | 14-17 | 15-48 | v5-era causes |
|---|---|---|---|---|---|---|---|---|---|
| A01 | Cont | Target investment to arid and semi-arid (ASAL) district | – | – | ✓ | – | ✓ | ✓ | 13-33 P1 |
| A03 | Cont | Complete a national land use policy | – | ✓ | ✓ | ✓ | ✓ | b | 15-48 P5 |
| A04 | Core | Computerise land registries | ✓ | ✓ | b | – | – | b | 11-48 P5; 13-33 P4; 14-17 P4; 15-48 P5 |
| A05 | Core | Establish national spatial data infrastructure to track | ✓ | – | b | – | ✓ | b | 11-48 P5; 13-33 P4; 15-48 P5 |
| A06 | Cont | Introduce an enhanced legal framework for faster resolu | ✓ | – | b | – | ✓ | b | 11-48 P5; 13-33 P4; 15-48 P5 |
| A07 | Cont | Raise agricultural, livestock and fisheries incomes by  | ✓ | – | ✓ | p | – | p | 13-33 P5; 14-17 P2; 15-48 P5 |
| A10 | Cont | Introduce land use policies for better utilisation of h | – | – | ✓ | – | – | – | 13-33 P1; 14-17 P4; 15-48 P4 |
| A16 | Core | Plan and implement Disease Free Zones so livestock prod | ✓ | ✓ | – | ✓ | ✓ | ✓ | 11-48 P2 |
| A17 | Core | Establish livestock processing facilities and expand do | w | ✓ | ✓ | ✓ | – | ✓ | 14-17 P2 |
| A21 | Core | Establish Producer Business Groups and create rural who | w | – | ✓ | ✓ | ✓ | – | 15-48 P2 |
| A22 | Core | Build Tier 1 retail markets that give primary producers | – | – | – | – | – | – | 11-48 P2; 13-33 P1; 14-17 P4; 15-48 P1 |
| A23 | Cont | Strengthen the producer co-operative movement | ✓ | – | – | – | – | – | 11-48 P1; 13-33 P2; 14-17 P2; 15-48 P2 |
| A24 | Cont | Attract large strategic investors into key agro-process | – | – | – | – | – | – | 11-48 P1; 13-33 P1; 14-17 P1; 15-48 P1 |
| A26 | Cont | Increase value addition in niche exports by further pro | – | ✓ | ✓ | ✓ | ✓ | – | 15-48 P1 |
| A30 | Cont | Improve water resource management, storage and harvesti | ✓ | – | ✓ | ✓ | – | ✓ | 14-17 P1 |
| A33 | Core | Construct medium-sized multipurpose dams for domestic,  | ✓ | ✓ | ✓ | – | ✓ | ✓ | 13-33 P1 |
| A34 | Cont | Construct the Rahole Canal from the Tana River to Garis | ✓ | – | ✓ | – | ✓ | ✓ | 13-33 P1 |
| A38 | Core | Comprehensively map land cover and land use patterns | ✓ | ✓ | ✓ | ✓ | – | – | 14-17 P2; 15-48 P2 |
| A43 | Core | Increase school enrolment for girls and for children fr | – | – | – | ✓ | ✓ | ✓ | 11-48 P2 |
| A44 | Core | Attain gender parity and fairness in the delivery of ju | – | – | – | ✓ | ✓ | ✓ | 11-48 P1 |
| A45 | Cont | Align the national policy and legal framework with huma | ✓ | – | – | – | – | ✓ | 11-48 P1; 13-33 P2; 14-17 P1 |
| T01 | Cont | Generate an additional agricultural GDP increase (lower | – | – | – | – | – | – | 11-48 P3; 13-33 P3; 14-17 P3; 15-48 P3 |
| T02 | Cont | Generate an additional agricultural GDP increase (upper | – | – | – | – | – | – | 11-48 P3; 13-33 P3; 14-17 P3; 15-48 P3 |
| T03 | Cont | Bring currently uncultivated land into use | – | ✓ | – | – | – | – | 11-48 P3; 13-33 P3; 14-17 P3; 15-48 P3 |
| T04 | Cont | Newly cultivate newly-opened lands | – | ✓ | ✓ | ✓ | ✓ | – | 15-48 P3 |
| T08 | Core | Producer Business Groups (lower bound) | – | ✓ | ✓ | ✓ | – | – | 14-17 P6; 15-48 P6 |
| T09 | Core | Producer Business Groups (upper bound) | – | ✓ | ✓ | ✓ | ✓ | – | 15-48 P6 |
| T10 | Core | Build Tier 1 retail markets | – | – | – | ✓ | ✓ | ✓ | 11-48 P2 |
| T12 | Core | Boarding primary schools in pastoral constituencies | – | – | – | ✓ | ✓ | ✓ | 11-48 P1 |
| T21 | Cont | Forest cover | ✓ | – | – | – | ✓ | ✓ | 11-48 P4; 13-33 P4 |
| T22 | Cont | Water towers rehabilitated | ✓ | ✓ | – | ✓ | ✓ | ✓ | 11-48 P4 |

Measures found in all four v5-era runs are omitted (30 measures).
