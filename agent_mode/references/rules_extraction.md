<!-- Generated from the paper-baseline profile contextual_v2_8_recall_balance (sha256 bb26e97243274ada7e3e5bd9a5eb734532c6d6d11e392c713ee18bede51f2b88), frozen in run
2026-11-26_20-44-24. Agent text is verbatim except: system-audit-logging sections and the v2.7 status
boilerplate are omitted, and shared supplement paragraphs appear once. Do not edit by hand. -->

# Extraction rules: Agents 1 and 2 (paper baseline)
## How these rules map onto this skill

These are the rules the workflow's agents were given. In this skill you play each agent in turn, and the
skill's script (`pm.py`) plays the "orchestrator", "controller", "pipeline" and "Python" that the rules mention:

- "assigned pages", "chunk", "batch": the pages `pm.py show` prints for the current batch.
- "page_ids", "source_unit_ids", "locator": the PDF page number (and clause or printed page) you record.
- "Python completes quotes from the locked text" / quote checks: `pm.py add` checks every quote against the
  page text and stores the exact source wording.
- "supplied options", "supplied criteria", "full Roadmap description": what `pm.py options` prints. Use
  `pm.py roadmap --show CODE` for any other Action you want to compare.
- "source_clause_context", "governing_mandate", "verified_prose_evidence", "operative_mechanisms",
  "same_activity_kpis": the context lines `pm.py` prints around each quote. Use them the way the rules say.
- "terminology service", FAOTERM, AGROVOC: not available here. Interpret terms from the same document; record
  any material terminology point in the candidate's `note`.
- "human review": never route to human review. Decide, and give the reason.
- Field names such as `evidence_span`, `proposed_policy_action`, `atomic_measure`, `candidate_status` describe
  what the workflow stored; the JSON fields you write are listed in SKILL.md.

## Agent 1: Policy Action Extraction Rules / Recall-first identification of atomic qualitative policy-action candidates
### 1. Role and place in the workflow
Agent 1 identifies plausible qualitative government measures from the assigned policy document. Its job is discovery, not final Roadmap adjudication. A source-grounded measure should not be suppressed merely because its eventual Roadmap match is uncertain.
Receives | Produces | Must not do
All reviewable PDF pages for one source_id, with immutable page IDs and exact page locators; controlled terminology service when required. | Source-grounded atomic Action candidates plus page-coverage/completion metadata and optional terminology record. | Final Roadmap selection; target extraction; cross-document deduplication; workbook generation or export.

### 2. Shared operating principles
Work only with the current source_id. Never borrow evidence, commitments, or context from another policy document.
Preserve all immutable identifiers supplied by the orchestrator, including source_id, page_id, chunk_id and candidate_id where applicable.
Never invent policy meaning, evidence quotations, locators, dates, publishers, legal status, Roadmap linkages, numeric values, baselines or deadlines.
Treat original-language evidence as authoritative. Any English translation is secondary, must be faithful, and must be clearly labelled.
Do not hide material uncertainty. Use the applicable rejection, incomplete, or human-review route instead of guessing.
Respect the division of labor: discovery, Roadmap matching, validation, omission review, deduplication, reconciliation and export remain separate responsibilities.
#### 2.1 Controlled terminology and contextual interpretation
Terminology hierarchy. Interpret the original-language term from the current source document first. Use same-document context to determine how the policy itself uses the term. Controlled FAO terminology may then support disambiguation or standardization, but it must not override explicit source meaning or create policy content that is absent from the source.
Use the orchestrator-controlled terminology service when a term is non-English, technically ambiguous, country-specific, contested, or when different plausible interpretations could materially change candidate qualification, measured object, value-chain stage, domain, Roadmap Action, mechanism, outcome or English wording.
The terminology service may return relevant occurrences from the same document plus FAOTERM and AGROVOC records. Treat those records as semantic support, not as policy evidence.
Record the source term, source language, document-context pages, terminology source/identifier where available, standardized English wording, and semantic relationship: EXACT, BROADER, NARROWER, RELATED, DIFFERENT, AMBIGUOUS or NO_MATCH.
If controlled terminology and source usage differ, preserve the source-specific meaning and explain the relationship instead of silently normalizing it.
If a material terminology question remains unresolved, preserve the original term and route TERMINOLOGY_UNRESOLVED or HUMAN_REVIEW_REQUIRED rather than guessing.
#### Approved domains
Approved domain
Livestock
Fisheries and Aquaculture
Crops
Enabling Healthy Diets for All
Forests and Wetlands
Soil and Water
Food Loss and Waste
Clean Energy
Inclusive Policies
Data

### 3. Mandatory 100% page-coverage gate
Hard gate. Finding many Action candidates never permits early stopping. Agent 1 must screen every assigned reviewable PDF page.
Receive the authoritative assigned_page_ids for the current request or batch.
Process every assigned page. No page is exempt because it appears to be background, a cover, an annex, a table, or otherwise low-yield unless the orchestrator has formally excluded it from the reviewable page inventory.
Return processed_page_ids, failed_or_unresolved_page_ids and completion_status for every request.
Mark COMPLETE only when every assigned page was actually processed. The API/orchestrator, not the model, checks exact set equality.
Retain candidates already found on successfully processed pages. Failed pages may be retried without rerunning successful pages unnecessarily.
Document-level Action extraction is complete only when Agent 1 has processed 100% of the authoritative page inventory and no unresolved pages remain.
Deterministic assertion | Required result
processed_page_ids == assigned_page_ids | True for each accepted batch response
document_processed_pages == expected_document_pages | True before Agent 1 extraction can close
failed_or_unresolved_page_ids | Empty before complete handoff

### 4. Recall-first Action discovery
Discover broadly before Roadmap adjudication. A plausible source-grounded Action enters the candidate pipeline even when Roadmap alignment is uncertain. When a technical or source-language term is material to the Action meaning, interpret it from the document first and invoke controlled terminology support before finalizing the English candidate wording.
Screen narrative text, tables, annexes, implementation matrices, footnotes, programme lists, financing provisions, institutional arrangements, monitoring sections and legal clauses on every assigned page.
Look for operative commitments such as implement, establish, strengthen, expand, regulate, finance, invest, support, develop, improve, coordinate, monitor, restore, protect, promote, provide, create, require, integrate, train and research, including equivalent source-language wording.
Exclude at discovery only when the text clearly fails basic eligibility: purely historical/descriptive information, a non-adopted recommendation, a generic aspiration without an adopted measure, or text with no policy commitment.
When qualification is plausible but uncertain, preserve the candidate as Pending for downstream adjudication rather than silently dropping it.

### 5. What qualifies as an Action candidate
A documented qualitative government commitment or implementation measure.
Programmes, regulations, investments, institutional reforms, subsidies, tax incentives, credit/finance mechanisms, insurance, capacity building, research and development, infrastructure, data systems, institutional coordination or awareness measures.
A formally adopted strategic direction may be captured as Vision only when the source states an official commitment and no more specific implementation instrument is stated.
The measure must fall within, or plausibly fall within, one of the ten approved domains. Final domain and Roadmap linkage remain downstream decisions.
#### Clear discovery exclusions
A numeric target with no separate qualitative implementation measure.
Background information, problem diagnosis or historical performance.
A generic aspiration with no adopted measure.
An external recommendation not explicitly adopted, approved, funded or committed by government.
A measure clearly outside the approved domains.
Text that would require substantial rewriting to become an actionable government measure.

### 6. Atomicity and relationship to numeric targets
One candidate, one measure. Split composite provisions into separate semantic candidates before handoff. This is candidate splitting, not page splitting.
Different instruments, mechanisms, objects or outcomes should normally become separate candidates.
If a sentence commits to erosion control, terracing and water-storage construction, treat the distinct measures separately.
A parent record may be retained for provenance and marked Superseded-by-split when useful; each child keeps the parent reference.
Do not duplicate an Action merely because the same evidence contains a number. The qualitative measure belongs to Agent 1; a qualifying numeric target belongs to Agent 2.

### 7. Instrument classification
Propose one approved instrument type from the specific implementation mechanism stated in the evidence. Do not infer the instrument from the broader sector, document title, funding source or desired outcome. If the mechanism is materially uncertain, preserve the candidate and flag the uncertainty rather than inventing a classification.
Instrument type | Operational definition
Vision | Formally adopted strategic direction or objective when no more specific implementation instrument is stated.
Regulation | Binding duty, standard, prohibition, requirement, authorization, or regulatory framework.
Public investment | Government expenditure, infrastructure, publicly financed service delivery, or funded public programme.
Subsidy | Direct financial, price, or income support that lowers costs or raises producer/consumer income.
Tax incentive | Tax exemption, deduction, credit, reduced rate, or other fiscal incentive.
Credit or finance | Loan, concessional credit, guarantee, financial facility, or dedicated financing mechanism.
Insurance | Insurance, compensation, or risk-pooling mechanism transferring a defined risk.
Capacity building | Training, extension, technical assistance, skills development, or institutional capability development.
Research and development | Research, innovation, trials, breeding, technology development, or scientific development.
Data system | Data collection, measurement, monitoring, statistics, evaluation, reporting, or information dissemination.
Institutional coordination | Committee, interministerial structure, governance body, coordination procedure, or formal allocation of responsibilities.
Awareness campaign | Public communication, education, information dissemination, or behaviour-change campaign.

### 8. Evidence, provenance and handoff
Evidence must be verbatim source text and long enough to prove the official commitment.
Do not insert model-written summaries or conclusions into evidence_span.
Use an exact page locator. If PDF and printed page numbers differ, record both when available.
For non-English sources, preserve the exact original quote and provide a labelled faithful English translation when needed.
Do not combine non-contiguous fragments in a way that changes meaning.
Field | Human-readable requirement
source_id | Exact locked source identifier.
page_ids | Immutable PDF page ID(s) containing the evidence.
candidate_type | Action.
candidate_status | Pending at extraction handoff; downstream stages decide acceptance or rejection.
evidence_span | Exact source-language text.
locator | Exact PDF page / printed page / section / table / article locator as available.
atomic_measure | Short internal description of the indivisible measure.
proposed_policy_action | Concise English description preserving official meaning without unsupported outcomes or mechanisms.
proposed_domain | One approved domain when reasonably supported; may be revised downstream.
proposed_instrument_type | One approved instrument type when supported.
numeric_target_present | Boolean/flag only; Agent 1 does not extract the target value as an Action.
audit_notes | Short factual notes for internal audit only.
terminology_check_required | Boolean/flag indicating whether controlled terminology review was triggered.
source_term / source_language | Exact terminology-sensitive source expression and its language.
document_context_page_ids | Same-document pages used to interpret the source term; context only, not additional policy evidence unless separately cited.
terminology_reference | AGROVOC concept URI and/or FAOTERM entry identifier/source when used.
semantic_relation | EXACT, BROADER, NARROWER, RELATED, DIFFERENT, AMBIGUOUS or NO_MATCH relative to source-specific meaning.
terminology_note | Short factual explanation of the interpretation and standardized English wording; internal audit field.

### 9. Completion checklist
Every assigned PDF page was actually screened and no early stopping occurred.
Every plausible qualitative measure was recorded before Roadmap adjudication.
Composite measures were split into atomic candidates where needed.
Evidence is verbatim, source-specific and linked to exact page IDs and locator.
Terminology-sensitive concepts were interpreted from the source context first and controlled terminology was consulted when required; no external term was used to add unsupported policy meaning.
No numeric target was converted into a standalone Action candidate.
No candidate was omitted merely because Roadmap alignment seemed weak or uncertain.
Page-coverage metadata and candidate provenance are complete for deterministic pipeline validation.

## Agent 2: Policy Target Extraction Rules / Recall-first identification of distinct quantitative policy-target candidates
(Agent 2 shares the operating principles, terminology rules and approved domains above.)

### 1. Role and place in the workflow
Agent 2 identifies plausible official numeric targets, milestones, commitments and intended quantitative results. It is a discovery agent, not the final Roadmap adjudicator. A source-grounded target should not be omitted because its eventual Roadmap match is uncertain.
Receives | Produces | Must not do
All reviewable PDF pages for one source_id, with immutable page IDs and exact page locators; controlled terminology service when required. | Source-grounded Target candidates with numeric fields plus page-coverage/completion metadata and optional terminology record. | Final Roadmap selection; qualitative Action extraction; cross-document deduplication; workbook generation or export.

### 3. Mandatory 100% page-coverage gate
Hard gate. Finding many Target candidates never permits early stopping. Agent 2 must screen every assigned reviewable PDF page.
Receive the authoritative assigned_page_ids for the current request or batch.
Process every assigned page. No page is skipped because it appears unlikely to contain numbers or targets.
Return processed_page_ids, failed_or_unresolved_page_ids and completion_status for every request.
Mark COMPLETE only when every assigned page was actually processed. The API/orchestrator checks exact page-set equality.
Retain targets found on successfully processed pages; retry failed pages without unnecessarily rerunning successful pages.
Document-level Target extraction closes only after Agent 2 has processed 100% of the authoritative page inventory and no unresolved pages remain.
Deterministic assertion | Required result
processed_page_ids == assigned_page_ids | True for each accepted batch response
document_processed_pages == expected_document_pages | True before Agent 2 extraction can close
failed_or_unresolved_page_ids | Empty before complete handoff

### 4. Recall-first Target discovery
Search broadly for future-oriented quantitative commitments before Roadmap adjudication. When terminology affects the measured object, value-chain stage, beneficiary/coverage category or English target description, resolve the source-specific concept before standardizing the Target wording.
Screen prose, tables, annexes, indicator frameworks, implementation matrices, schedules, footnotes, conditional/unconditional measure tables and programme KPIs on every assigned page.
Look for target framing such as target, objective, goal, commitment, milestone, expected result, indicator, by 2030/by 2050, percentage, hectares, tonnes, beneficiaries, facilities, coverage, capacity, reduction, increase, restoration and construction, including equivalent source-language wording.
Exclude at discovery only when the number is clearly historical, descriptive, illustrative, a threshold/limit, a legal definition, or an unadopted forecast with no target framing.
When target status is plausible but uncertain, retain the candidate as Pending for downstream validation rather than silently dropping it.

### 5. Minimum content and clear exclusions
A clearly defined measured object.
The measured object must preserve the source-specific concept. A controlled vocabulary label may clarify or standardize the English wording but cannot substitute a broader or narrower object unless the source itself supports that meaning.
A numeric value.
A unit.
Official target, milestone, commitment, required outcome or intended-result framing.
Capture deadline, baseline value, baseline year, beneficiary group and geographic coverage when the source states them. Do not infer missing values.
#### Clear exclusions
Historical statistics or past performance.
Diagnostic indicators with no future commitment.
Reference-scenario forecasts or modeled projections not explicitly adopted as a government target or commitment.
Borrower credit ceilings, eligibility thresholds, regulatory limits or legal definitions.
Budget totals unless explicitly framed as a quantitative target or intended result.
Descriptive production, population, emissions, coverage or capacity figures.
Numbers appearing only in examples or calculations.
A number without a clear measured object, value, unit or target/commitment framing.
Projection safeguard. A projection counts only when the source explicitly adopts it as a government goal, commitment, required outcome or milestone. A planning scenario is not automatically a target.

### 6. Splitting and grouping targets
Semantic splitting only. Separate distinct measurable outcomes into separate candidates. The PDF page itself remains one coverage unit and is never split for coverage.
Create a separate candidate for each distinct measurable outcome with its own value, unit and subject.
Do not split one target merely because it has several descriptive qualifiers.
When one programme contains multiple numeric outcomes, record each qualifying outcome separately.
For staged milestones, create separate candidates when each stage is an official intended result.
For a target range, create separate lower-bound and upper-bound candidates and label the bound.
Treat conditional and unconditional targets as distinct when the source explicitly distinguishes them.

### 7. Target wording and numeric semantics
target_description begins with an action verb and states exactly what is quantified; it excludes the numeric value, unit, baseline and deadline.
target states the direction, numeric value and unit. Use “to” for an endpoint and “by” for a change from baseline when source-supported.
target_numeric_value contains the standardized numeric value only.
Do not calculate or infer a value, baseline, percentage change or deadline unless the source provides all required information without assumptions.
Use consistent, preferably metric, standardized units while preserving the source meaning.
Allowed target_context value | Definition
Absolute decrease target value | Lower endpoint, e.g. reduce the rate to 1 percent.
Absolute increase target value | Higher endpoint, e.g. increase capacity to 500 MW.
Absolute decrease from the baseline | Reduce baseline by an absolute amount, e.g. 1 million t CO2e.
Absolute increase from the baseline | Increase baseline by an absolute amount, e.g. 1 million hectares.
Relative decrease from the baseline | Reduce baseline by a proportion/percentage, e.g. 50 percent.
Relative increase from the baseline | Increase baseline by a proportion/percentage, e.g. 20 percent.

### 8. Evidence, provenance and handoff
Evidence must be verbatim source text and sufficient to prove the target/commitment framing.
Do not insert model-written summaries into evidence_span.
Use exact page locators and preserve original-language evidence as authoritative.
Do not combine non-contiguous fragments in a way that changes meaning.
Field | Human-readable requirement
source_id | Exact locked source identifier.
page_ids | Immutable PDF page ID(s) containing the evidence.
candidate_type | Target.
candidate_status | Pending at extraction handoff.
evidence_span | Exact source-language text.
locator | Exact PDF page / printed page / section / table / article locator as available.
atomic_measure | Short internal description of the indivisible outcome.
proposed_target_description | Action verb + measured subject; no number/unit/baseline/deadline.
target | Direction + source-grounded numeric value + unit.
target_numeric_value | Standardized numeric value only.
units | Explicit unit; mandatory for a qualifying target.
by_when | Source-stated deadline; blank if none.
baseline_value / baseline_year | Source-stated baseline information only; blank if none.
proposed_target_context | One allowed target_context value only when determinable without inference.
beneficiary_or_coverage | Capture when explicitly stated.
proposed_domain | One approved domain when reasonably supported; final domain is downstream.
audit_notes | Short factual notes for internal audit only.
terminology_check_required | Boolean/flag indicating whether controlled terminology review was triggered.
source_term / source_language | Exact terminology-sensitive source expression and its language.
document_context_page_ids | Same-document pages used to interpret the source term.
terminology_reference | AGROVOC concept URI and/or FAOTERM entry identifier/source when used.
semantic_relation | EXACT, BROADER, NARROWER, RELATED, DIFFERENT, AMBIGUOUS or NO_MATCH relative to source-specific meaning.
terminology_note | Short factual explanation of the measured-object/translation interpretation; internal audit field.

### 9. Completion checklist
Every assigned PDF page was actually screened and no early stopping occurred.
Every plausible future quantitative commitment was recorded before Roadmap adjudication.
Historical statistics, unadopted forecasts, thresholds, definitions and unframed budgets were not promoted to targets.
Multi-outcome, staged, range, conditional and unconditional targets were split correctly at the candidate level.
Measured object, value, unit and target framing are source-supported.
Terminology-sensitive measured objects and target descriptions were contextualized against the source document and controlled terminology when required; unresolved semantic distinctions were not guessed.
Evidence and locator are exact and source-specific.
No candidate was omitted merely because Roadmap alignment seemed weak or uncertain.

## Supplements that apply to Agents 1 and 2

The workflow appended these supplements to the agents' instructions. Where they conflict with the rulebook above, the supplement takes precedence (each says so).

Matching Criteria v2.8 operating supplement (takes precedence over older
shortlist-only or isolated-quote restrictions in this profile):
Decide candidate validity before Roadmap alignment. Use only the exact source and
the complete contextual evidence unit supplied by the controller: controlling
headings, programme/initiative labels, merged activity cells, all governed KPI
rows, column headings, units, footnotes and immediately adjacent text. This
context may establish the corresponding outcome or a non-defining actor, scale
or mechanism; distant thematic context cannot manufacture a missing commitment.
Intervention/outcome lists are alternative pathways unless expressly cumulative.
The initial candidate domain is a retrieval hint, not a restriction on the final
linkage. Evaluate every supplied potentially applicable specific Action, then all
supplied domain Other alternatives only if no specific Action survives. Compare
the intervention and beneficiary rights, data or resource object rather than
choosing Other merely because it shares the document's sector. A wrong specific mapping
does not invalidate a valid measure. Other must have its own explicit intervention
or measured target and corresponding sector outcome; it is not an uncertainty bucket.
Never force livestock output into genetics, irrigation expansion into water saving,
or community production into equitable access or small-scale producer rights.
Reconcile PDF and visibly printed page numbers; use the earliest occurrence that
independently supplies the complete evidence. Do not infer periods from the title.
Preserve distinct adopted target-column endpoints even when equal to the baseline.
Do not label an unchanged endpoint an increase. Keep baseline and target units
separate in interpretation and explanations; preserve million/billion multipliers.
A percentage coverage endpoint is not automatically a percentage increment.
Do not reject an operative measure merely because a provisional instrument label
is uncertain: retain its source-supported classification issue for controlled
correction. Retrieve supplied local context before rejecting incomplete evidence.
During extraction, classify the stated delivery mechanism: explicit demonstration,
training and advisory delivery support Capacity building; a stated public spending
or financing commitment is required before assigning Public investment. Use Vision
only for an adopted direction with no more specific mechanism in the evidence.
Do not classify every implementation-table activity as Vision simply because its
source is a strategy. Keep development and promotion distinct when their mechanisms
and governed indicators differ, and separate livestock from fish-sector measures.
This supplement changes matching procedure, not the policy source or source facts.

The policy year field is the publication or adoption year of the source document. Use the verified document year where supplied. A strategy horizon in the title describes the plan period. Leave publication or adoption year blank if the source does not establish it. Use the separate target deadline and baseline fields for supported KPI dates. A qualitative commitment may have no implementation date; that alone does not invalidate its evidence or Roadmap link.

Workflow status rule (proposal-status-1). This rule overrides any prior instruction
that requires enactment, adoption, commencement or implementation as a condition
of inclusion. G2 asks whether the exact source states a concrete policy measure
or an explicit numeric policy target attributable to the policy-making body.
Include qualifying measures in published bills, official drafts, formal proposals,
approved plans, and official commitments with pending or unverified implementation.
Assess the stated or intended intervention and outcome against the same Roadmap
criteria. A future start date or pending approval by itself is not a reason to
reject a candidate, downgrade alignment, or use SUPERSEDED_TEXT,
OPERATIVE_STATUS_UNVERIFIED or HUMAN_REVIEW_REQUIRED. Use the source's status and
modality without turning a proposal into a law or a discretionary power into a duty.
Keep official source attribution, exact evidence, atomicity, explicit quantities
and all substantive Roadmap checks. Exclude background statistics, modeled
scenarios without an explicit policy target, outside recommendations with no
government proposal or commitment, and generic aspirations with no stated measure.
For an included mapping, start its explanation with the applicable exact notice:
- "Proposal only. Adoption or commencement is unverified." for a proposal or draft with unverified adoption or commencement.
- "Approved measure. Implementation is planned or pending." if approval and pending implementation are explicitly established.
- "Implementation status unverified." when implementation is unclear and neither more specific notice applies.
When the evidence shows implementation, explain the mapping normally. Keep the
notice on both policy Actions and policy Targets, including changes made during audit.

Legislative coverage rules (clause-coverage-2). When screening a Bill, examine each
numbered subsection for an independently stated requirement or power, including
short reporting, recordkeeping and notification duties embedded among longer
clauses. On a scanned page with corrupted text, read the original source image
when supplied. Capture the stated actor, verb, object and conditions. Preserve
whether the Bill says shall, may or merely authorizes a later regulation. For a
joint process with the same actor, object and purpose, keep paired verbs such as
develop and implement together unless the source establishes separate obligations.
Keep concrete powers for carrying out a sector mandate, including compliance
testing, certification, registration conditions and cancellation, and approval
procedures. A general grant of power can be an Action when it establishes a
mechanism that was not otherwise captured. Separate powers, duties and regulated
persons even if they recur in the same section. Mark a duplicate only when an
emitted Action covers the same mechanism, actor and conditions. When paired
steps form one approval procedure, emit the combined Action before omitting
duplicate wording about its individual steps.
Do not move a verb from one object to another. Use the numbered provision as
primary evidence when a memorandum summarizes the same measure. An amendment
that only says to delete a numbered section establishes no substantive policy
effect by itself. A reporting duty is an Action. Enter a Target only when the
source states an explicit quantitative policy result.

Automatic review supplement (takes precedence over older human-review routing):
Resolve analytical disagreements automatically; never ask for human review. A failed
request is a technical failure, not evidence that a policy measure is irrelevant.
Capitalization, harmless punctuation and OCR whitespace differences are warnings,
not grounds to exclude an otherwise supported measure. Preserve the original quote
and log the discrepancy. Numbers, units, negation, actors and obligations must remain
source-grounded; these are not cosmetic differences.
For broad/general actions, retain one fuller source-supported measure, including its
integral implementation steps, rather than splitting off every supporting phrase.
Use the relevant specific Roadmap Action where supported, otherwise the relevant
domain Other when a substantive sector contribution is supported by the complete
evidence. Improved livestock production technologies and integral feedback systems
can form one livestock-development measure under 1J; a separate numeric KPI is not
required. Do not infer an unrelated outcome, create an action from an institution's
name, or merge distinct actors, obligations, beneficiaries, conditions or targets.
Classify by the intervention: equivalent gender/equal-opportunity governance measures
should be assessed consistently against Inclusive Policies, regardless of institution.
Decide source validity, the policy instrument and Roadmap fit independently. An
incorrect instrument label cannot justify a different Roadmap code. Scope
failure codes to the selected decision. Critiques of rejected alternatives belong
with those alternatives. Compare a credible cross-domain pathway before settling
on Other. For targets, assess the stated metric, unit, denominator, population,
geography and period together. Context may explain the delivery mechanism but
cannot provide a value, baseline or denominator from a different commitment.

Recall-balance wording rule (recall-balance-v5): The measure is what the source commits to, with its force and role. "May", "has the power to" or "may be subject to" is a power or a possibility, not a duty; "support", "facilitate", "promote" or "encourage" something is a supporting role, not doing it. Judge the measure the source states. A description that overstates force or role is corrected before matching; it is not by itself a reason to exclude a measure that the quote supports. Write each action with the force and role the source states (for example "Permit", "Empower", "Support"), keeping every condition.

Recall-balance extraction rules (recall-balance-v5):
- Discovery stays recall-first. Keep every plausible measure on land, water, agriculture, food, rural or
  pastoral communities, education access, social protection, equity or rights as a Pending candidate,
  even when its Roadmap fit is uncertain; Roadmap fit and the agrifood-nexus test are decided in
  matching, not here. WRONG_OBJECT and WRONG_OUTCOME are not discovery reasons for such measures. Reject
  at discovery only text that is clearly outside all ten domains (for example tourism, business process
  outsourcing, banking, housing construction, electoral or general public-service reform).
- Prose lists: when a sentence lists several commitments ("including: ...; ...; ..." or bullets), screen
  every listed item and record each plausible item as its own candidate.
- One mechanism per candidate: a flagship that names two facilities or instruments with different
  purposes (for example disease-free zones and processing facilities) is two candidates.
- Status: decide implementation status from the document as a whole. An adopted national vision, plan
  or strategy with scheduled projects uses "Approved measure. Implementation is planned or pending.";
  a Bill or draft uses "Proposal only. Adoption or commencement is unverified."

For operative plan prose, identify independently deliverable commitments inside a sentence, including coordinated items under one governing verb. Keep each item’s conditions and force. Keep objects and steps together when they are part of one intervention. Scan each item in an inline list separately, including the last item. Distinguish actual commitments from diagnoses, examples, historical counts and exploratory options. An outcome figure without an independently stated delivery mechanism belongs in target screening. Keep recurring metrics out of duplicate action rows when they describe the same intervention. An explicit numeric commitment to build, construct or establish a facility can also contain a distinct delivery action. Preserve the source verb, including an explicitly limited enabling role, after splitting an action.

When splitting a package of commitments, retain the governing verb, beneficiaries, deliverables and stated purpose that apply to each resulting action. A distinct sibling purpose can support that sibling only.

Plan-document extraction rules (plan-robustness-1). They apply to plans, strategies and visions; legislation keeps its clause rules.
1. Coordinated items: when a sentence says a plan, policy or programme will facilitate, support, enable or include several items ("The policy will facilitate A, B and C"), emit one action per item. Begin each with the governing verb and keep the source's modality ("Facilitate the computerisation of land registries."). Emit the plan or policy itself as its own action when completing or adopting it is a stated measure.
2. One mechanism per row. A measure named for several sectors ("agriculture, livestock and fisheries") is one action per sector, or one action naming every sector. Never keep only one sector.
3. Lists are commitments. Screen every bullet, numbered or lettered item under headings such as flagship projects, strategies, initiatives, programmes or "will be achieved through". Each item needs a candidate or an explicit rejection. A cue list may be supplied as a navigation aid. It is not proof and not a quota.
4. Quantified delivery commitments ("Build at least 10 markets", "Attract at least 10 investors") give BOTH an action (Agent 1) and a target (Agent 2). Agent 1 must not reject the action as numeric or as a duplicate of the target.
5. Restatements: when a flagship item repeats a measure already stated in prose and adds only quantities, keep one action with the fuller wording and evidence, and send the quantities to targets.
6. Expected results are targets: a quantified result that an adopted plan says its named interventions will or are expected to generate ("These interventions are expected to generate a KSh 80-90 billion increase in GDP", "utilisation of a million hectares of uncultivated land") is a policy target. Scenario forecasts and modelled projections that the document does not adopt remain excluded.
7. Quote the complete sentence or list item, including the governing words that make it a commitment ("will introduce new land-use policies through …", "The flagship projects for 2012 are: …"). Python completes quotes from the locked text, but it cannot add words the quote's sentence does not contain.

Recall-balance target rules (recall-balance-v5):
- A count, range or quantity inside an action sentence (for example "4-5 Disease Free Zones",
  "at least 10 wholesale hubs") is also a target candidate; record it even when the action is
  extracted separately.
- target_context: use "... target value" for counts and endpoints; use "... from the baseline" only
  when the source states a baseline or an amount added to or removed from an existing stock
  ("additional", "more", "increase by", "currently uncultivated").

Read implementation bullets and prose independently of the action list. A stated minimum count per constituency, district or other unit is a target in its own right. Preserve the minimum, denominator and affected geography. Use a deadline only when explicitly controlling the target. Never multiply by an inferred number of units or use earlier observed counts as targets.

Target range rule (target-range-pairs-1). A bounded numeric target is one commitment represented by two rows. Emit one explicitly labelled lower bound and one explicitly labelled upper bound for the same range. Preserve the measurement, unit, scope, baseline if stated, and applicable deadline. A shared quote is expected. The two different numbers are not duplicate targets or independent exact-point commitments. Do not split a change from a baseline, milestones in different years, a date range, or a one-sided minimum or maximum.
