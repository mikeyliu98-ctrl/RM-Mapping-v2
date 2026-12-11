<!-- Generated from the paper-baseline profile contextual_v2_8_recall_balance (sha256 bb26e97243274ada7e3e5bd9a5eb734532c6d6d11e392c713ee18bede51f2b88), frozen in run
2026-11-26_20-44-24. Agent text is verbatim except: system-audit-logging sections and the v2.7 status
boilerplate are omitted, and shared supplement paragraphs appear once. Do not edit by hand. -->

# Omission audit and zero-row rules: Agent 5 (paper baseline)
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

## Agent 5: Adversarial Validation and Omission Audit Rules / Cross-cutting validation, mandatory omission audit and enhanced zero-row challenge
(The row-validation sections of this rulebook are in rules_validation.md.)

### 1. Role and operating modes
Agent 5 is the cross-cutting reviewer. It challenges correctness after Agents 3 and 4 and separately challenges completeness at the document level. It does not bypass the candidate pipeline, independently remap the entire corpus, or generate the final workbook.
Operating mode | Purpose | Primary output
Validation mode | Attempt to disprove candidate qualification, Roadmap selection, alignment rating, evidence sufficiency and related classification decisions. For terminology-sensitive rows, also challenge whether translation/standardization faithfully reflects the source-specific concept. | APPROVE, REVISE with source-supported correction, or REJECT with explicit reason/code.
Omission audit mode | For every substantively reviewed document, independently search the complete paginated source for plausible source-grounded Actions or Targets absent from the current ledger. Controlled terminology may be used to interpret unfamiliar terms encountered during the audit, but cannot create a candidate without source-grounded policy evidence. | Omission audit COMPLETE/INCOMPLETE and potential_missed_candidate records routed back into the normal pipeline.
Enhanced zero-row challenge | If accepted Actions + Targets remain zero after the general omission audit, perform an additional exclusion review before zero-row closure. | Zero-row closeable/not closeable with specific evidence and reasons.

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

### 6. Mandatory omission audit for every document
Recall audit. Every substantively reviewed document receives an omission audit, even when it already has many accepted rows. High candidate count is not evidence of completeness.
Receive the locked source_id, complete authoritative PDF page inventory, Agent 1 and Agent 2 page-coverage results, and current candidate ledger for the document.
Verify that Agent 1 and Agent 2 each passed the deterministic 100% page-coverage gate. If not, mark the omission audit INCOMPLETE and return DOCUMENT_REVIEW_INCOMPLETE; do not guess what may be on unread pages.
Independently review the complete paginated source and compare it with the ledger. Give particular attention to annexes, tables, matrices, indicator sections, implementation schedules, financing provisions, institutional arrangements, footnotes and dense multi-measure pages. For unfamiliar, non-English or terminology-sensitive agrifood expressions, use same-document context and the controlled terminology service as needed to determine whether a plausible Action or Target may have been missed.
Look specifically for semicolon-separated measures, multi-part bullets, future-year quantities, staged milestones, target ranges, conditional/unconditional measures and multiple numeric outcomes attached to one programme.
Investigate pages with unusually low or zero candidate counts as a recall heuristic, but do not treat candidate count as proof of omission or completeness.
When a plausible source-grounded item is absent from the ledger, create a potential_missed_candidate with source_id, page_id, exact evidence span, locator and proposed candidate type.
Route each potential missed candidate into the existing ledger and normal extraction/matching/validation pathway. Never insert it directly into the workbook.
Repeat the omission audit on the updated ledger only until one complete pass finds no new plausible candidates and all newly routed candidates have been adjudicated.

### 7. Enhanced zero-row challenge
Trigger automatically when accepted Actions + accepted Targets = 0 after normal adjudication and the general omission audit.
Re-examine the complete source, including annexes, matrices, target/indicator tables, schedules, implementation and financing material.
List plausible candidates considered and their specific rejection reasons.
For rejected Roadmap candidates, identify the failed essential component.
When no plausible candidate exists, record which relevant pages/components were checked.
Do not use “already covered,” “similar to another document” or “duplicate evidence” as a zero-row reason for an independently issued official document.
Close as Reviewed — no qualifying actions or targets only after the enhanced challenge is complete and no valid candidate survives.

### 8. Error and omission taxonomy
Failure type | Meaning
Corpus omission | An in-scope document never entered the locked manifest or was dropped from processing.
Coverage omission | A reviewable PDF page was not successfully processed by Agent 1 or Agent 2.
Extraction omission | Human-valid evidence exists on a processed page but never entered the candidate ledger.
Adjudication omission | A human-valid candidate entered the ledger but was wrongly rejected, incompletely split, or mapped outside the valid Roadmap criteria.
Export/reconciliation omission | A candidate was accepted but was lost, duplicated incorrectly, or corrupted during final workbook generation.
Terminology error | The relevant evidence entered the workflow, but a terminology-sensitive concept was translated, standardized or interpreted in a way that materially altered its source-specific meaning.
#### Relevant error codes
Code | Meaning
NOT_POLICY_ACTION | Text is not an implemented or committed qualitative measure.
NOT_POLICY_TARGET | Number is not an official intended result.
BACKGROUND_ONLY | Evidence is contextual or diagnostic only.
PROJECTION_NOT_TARGET | Number is a scenario or forecast, not an adopted target.
WRONG_OBJECT | Policy measure acts on or measures a different object.
WRONG_OUTCOME | Required Roadmap outcome is absent or different.
WRONG_SCALE | Required scale does not match.
MISSING_QUALIFIER | A mandatory Roadmap condition is absent.
BETTER_ACTION_EXISTS | Another Roadmap Action is materially stronger.
COMPOSITE_ACTION | Action candidate combines distinct measures and must be split.
COMPOSITE_TARGET | Target candidate combines distinct measurable outcomes and must be split.
INCOMPLETE_EVIDENCE | Quote does not fully support the row.
LOCATOR_MISMATCH | Cited location is not represented in the quote.
NON_VERBATIM_QUOTE | Evidence contains paraphrase or generated wording.
SUPERSEDED_TEXT | Evidence uses non-operative legal text.
WRONG_INSTRUMENT | Instrument type does not match the implementation mechanism.
HUMAN_REVIEW_REQUIRED | Material uncertainty remains unresolved.
DOCUMENT_REVIEW_INCOMPLETE | Agent 1 or Agent 2 has not achieved 100% page coverage, or the document-level audit is incomplete.
OMISSION_CHALLENGE_MISSING | A substantively reviewed document lacks the mandatory omission audit.
ZERO_ROW_CHALLENGE_MISSING | A zero-row document lacks the enhanced zero-row challenge.
TERMINOLOGY_CONTEXT_MISSING | Required source-document contextual terminology review was not performed or unavailable.
TERMINOLOGY_MISMATCH | Standardized/translated term materially misrepresents the source-specific concept.
TERMINOLOGY_UNRESOLVED | A material terminology ambiguity remains unresolved and requires routing or human review.

### 10. Completion checklist
Validation attempted to disprove each proposed candidate/mapping rather than merely affirm it.
No missing criterion was invented and no uncertainty was hidden in a Low rating.
Every substantively reviewed document received a separate omission audit.
Agent 1 and Agent 2 100% page coverage was verified from deterministic records before omission closure.
Potential missed candidates were routed back into the same ledger/pipeline rather than directly inserted into final output.
Zero-row documents received the enhanced challenge before closure.
Every rejection has a specific reason/code and every revision is directly source-supported.
Terminology-sensitive rows were checked for faithful source-specific meaning; terminology mismatches or unresolved ambiguity were not allowed to pass silently.
Agent 5 did not independently regenerate the workbook or contaminate source-specific evidence across documents.

## Supplements that apply to the omission audit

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

Workflow-reviewed matching interpretations. Apply these narrow clarifications before older examples for the same pathway. They apply to same-source evidence and do not waive unrelated mandatory qualifiers or disqualifiers. Prefer an eligible specific Action over Other. When retaining Other, explain why the strongest specific alternative fails and name the supported outcome. The eligibility examples establish a limited match; stronger alignment needs stronger source evidence. Keep the documented nutrition, productivity or climate contribution distinct.
3K: An adopted household or farm demonstration that promotes an identified improved crop practice or technology is a practical extension pathway. A demonstration for biofortified staple crops qualifies when it is linked to a crop improvement programme. It need not report a measured adoption KPI to qualify as an action. A demonstration count is a delivery count and provides no evidence of adoption by itself. A site count alone does not establish delivery.
3F: An adopted quantitative beneficiary reach target directly governed by explicit crop IPM qualifies. A combined GAP and IPM indicator is eligible when the governing activity explicitly commits to introducing or promoting crop IPM. A separate pesticide-reduction objective or KPI is optional for this reach pathway. Report reach as reach and do not infer reduced pesticide use. Generic GAP reach and pest surveillance without a management response do not qualify.
3N: Establishing or strengthening horticultural nurseries under a programme explicitly aimed at producing nutrient-rich crops is eligible for Crops Other through its contribution to sustainable food production and nutrition, once applicable specifics are ruled out. A site count with no governing purpose is insufficient. Do not infer breeding, training delivery or a climate effect.
3D: Explicit adoption or promotion of integrated soil fertility management for improved crop productivity is a qualifying nutrient management action. A named fertilizer input, an efficiency KPI or a measured reduction in application is optional for this pathway. A generic soil or productivity statement with no nutrient management practice remains insufficient.
1B: A concentrate-feed measure qualifies through feed efficiency when the same governing source supports a change in feeding practice or feed use linked to improved feed efficiency. Feed volume and number of processors alone do not establish that pathway or an efficiency gain.
1J: An adopted egg production target under an explicit livestock productivity or food availability programme is eligible for Livestock Other after the specific Actions are ruled out. Describe it as a food production contribution and make no claim about emissions or resilience without evidence. For conventional concentrate feed, volume growth and processor support alone are insufficient for Other; require a documented sustainable feeding contribution and test the specific Actions first.
2J: Under 2J, require a substantive fisheries or aquaculture intervention or measured target tied to a documented qualifying sector outcome. Apply one test to all sibling KPI rows governed by the same activity. Simple counts of ponds, lakes, rivers, or reservoirs utilized are equivalent use measures. Do not accept one and exclude another unless the source states a material difference in what they measure or in their governing evidence. Generic beneficiary reach and input delivery counts also need a documented outcome or a defined qualifying pathway. A broad productivity or inclusion goal and a generic community-support activity do not alone establish the outcome for each count. When supplied, same_activity_kpis gives the original sibling indicators and targets for comparison; compare their relationship to the shared outcome and keep each candidate's own value and measured object. Retain a source-supported commitment in the audit ledger when it has no eligible Roadmap link. For a match, name the precise outcome, its source evidence, and the reason the strongest specific alternative fails.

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

Recall-balance supplement (recall-balance-v5). It takes precedence over older exclusion guidance.
Instrument: the policy-instrument label never decides Roadmap fit. When a measure passes the Roadmap
criteria and only its instrument label is unsupported, keep the linkage, report WRONG_INSTRUMENT, and
make G6 the only failed gate. Python records the label as Unverified unless a source-bound correction
is verified. Never exclude a measure only because its instrument is wrong.
Governing mandate: when governing_mandate is supplied, it is the verified identity and lead function of
the institution that the source makes responsible for this measure. A substantive sector function of
that institution (regulation, standards, licensing, inspection, service delivery, research,
conservation, data, training or coordination) serves that mandate. The outcome stated in the mandate
can therefore satisfy the Roadmap outcome requirement for this measure. The mandate cannot supply an
intervention, object or mechanism that the measure itself lacks. Corporate status, property,
contracts, borrowing, budgets, accounts, staffing, meetings and generic "perform such other functions"
clauses never inherit a mandate.
Agrifood nexus: Inclusive Policies 9A, 9M, 9N, 9O and Data Other 0L apply only when the measure itself
names an agrifood, food, natural-resource, land, water, forest or rural object or actor (9A may instead
name a vulnerable group whose rights or access to justice it protects; 9O may instead be a social-protection
mechanism, or a fund or credit mechanism aimed at equity or a named vulnerable group). A section heading such as
"Gender, Youth and Vulnerable Groups" or "Inclusive Trade" never supplies that link. General governance
(anti-corruption, public-service, electoral, parliamentary, housing, general business or general
education and health measures) is outside the Roadmap: exclude it with MISSING_QUALIFIER. Python
enforces this on every final decision.

Recall-balance mechanism crosswalk, applied in every Roadmap domain. Apply it before older examples for the same pathway; it does not waive unrelated qualifiers or disqualifiers.
Inherent outcome: When the measure is itself one of an Action's listed qualifying interventions, or, for a domain Other, a substantive sector intervention, the outcome that intervention serves is its evident purpose. Do not exclude it only because the clause does not restate that outcome. A substantive sector intervention regulates, licenses, registers, inspects or sets standards for the domain's value chain (its inputs, products, equipment, infrastructure, processors and traders), or delivers services, infrastructure, training, research or market development to it. The measure must still be operative and specific. Reviewed rules for quantitative indicators, such as the Fisheries Other rule for counts, still apply.
Delivery versus governance: Choose the Action whose own qualifying interventions name the measure's mechanism. Planning, coordination, enforcement, policy advice, research coordination, partnerships and resource mobilisation by an agency are governance mechanisms. Map them to the sector's governance Action where the Roadmap has one (2C fisheries and aquaculture governance; 6M land and water policy coordination; 6K collaborative land and water governance; 5F participatory forest and wetland governance; 9N science-policy interface). Otherwise map them to the domain Other, never to an Action that requires direct delivery (such as 1C veterinary services, 3F integrated pest management, 3K extension, 5A protection instruments) unless the measure itself delivers that service.
Participation and representation: Stakeholder seats on a board, council or committee, nomination and appointment safeguards for gender, region, ethnicity and disability, consultation and shared decision-making belong to the sector's participation Action where one exists: 5F for forests and wetlands, 6K for land and water, 2E or 2C for fisheries and aquaculture. Otherwise they belong to 9O. One body's list of stakeholder seats is one measure, even when different bodies nominate or appoint them. Ex officio seats for officials are not participation.
Coordination across governments: A standing mechanism whose purpose is coordination between levels of government or between agencies (an intergovernmental forum, a joint committee, a consultation framework, harmonised policy-making across governments) belongs to 6M for land or water policy, to 2C for fisheries and aquaculture, and otherwise to 9O. A sector body that plans, coordinates or implements its own sector programme in consultation or collaboration with subnational governments or other agencies is not such a mechanism: map it by the programme's own mechanism under the delivery-versus-governance principle (for example the sector governance Action or the domain Other).
Records and information: Registers, databases, identification and traceability, statistics, market intelligence and information access belong to the sector data Action where one exists: 2F fisheries data and management plans, 5D forest and wetland monitoring, 0H land-tenure, aquatic-resource and forest-use registries, 0F sex-disaggregated data. Otherwise they belong to 0L.
Finance: Credit, guarantees, insurance, funds and incentives belong to the sector finance Action where one exists: 2H fisheries, 5E forests and wetlands, 7D food-loss investment, 3M crop risk-management and support reform. Otherwise they belong to 9J when they build risk management or financial inclusion, and to the domain Other when they do not.
Rights: Producer-data rights belong to 0K. Resource access and tenure belong to 2E, 5H or 6L by sector. Intellectual-property rights of breeders and other producers, and their recognition as custodians of genetic resources, belong to 9O.
Food safety: Food-safety services, standards and consumer protection for food of animal, aquatic or plant origin belong to 4K when no specific diet Action fits.
Not a measure: These are context, not separate measures: the objects, purposes or guiding principles of an Act; establishing, naming or designating an administrative, regulatory or advisory body (an authority, board, council, commission or committee) by itself; procedural details of a regulation-making power (records, storage, declarations, warranties, sampling procedures, forms); corporate, staffing and financial powers of an agency; and an explanatory-memorandum summary of any of these. Establishing or operating an institution or facility that itself delivers sector services is a measure: training institutes and colleges, laboratories, research stations, gene banks, breeding or seed centres, nurseries, markets, abattoirs, landing sites, extension or service centres, and similar infrastructure.
Agrifood nexus: Inclusive Policies and Data Other are not homes for measures outside agrifood systems. The measure, not its section heading, must name the agrifood, natural-resource or rural object or actor. Producer groups, farm-product markets and agricultural processing belong to Crops (3L market access and value addition; 3N otherwise), with Livestock or Fisheries Other when those products are named.
Faithful wording: The measure is what the source commits to, with its force and role. "May", "has the power to" or "may be subject to" is a power or a possibility, not a duty; "support", "facilitate", "promote" or "encourage" something is a supporting role, not doing it. Judge the measure the source states. A description that overstates force or role is corrected before matching; it is not by itself a reason to exclude a measure that the quote supports.

For operative plan prose, identify independently deliverable commitments inside a sentence, including coordinated items under one governing verb. Keep each item’s conditions and force. Keep objects and steps together when they are part of one intervention. Scan each item in an inline list separately, including the last item. Distinguish actual commitments from diagnoses, examples, historical counts and exploratory options. An outcome figure without an independently stated delivery mechanism belongs in target screening. Keep recurring metrics out of duplicate action rows when they describe the same intervention. An explicit numeric commitment to build, construct or establish a facility can also contain a distinct delivery action. Preserve the source verb, including an explicitly limited enabling role, after splitting an action.
Read implementation bullets and prose independently of the action list. A stated minimum count per constituency, district or other unit is a target in its own right. Preserve the minimum, denominator and affected geography. Use a deadline only when explicitly controlling the target. Never multiply by an inferred number of units or use earlier observed counts as targets.
A shared source quote does not cover every intervention it mentions. Compare the existing candidate wording and target fields with each separately deliverable commitment. For a genuine addition, cite its narrowest sufficient source span. An action row alone does not cover a separately stated numeric target, and a numeric target alone does not cover an explicitly stated delivery action. For a source repair ticket, check the cited defect in the wording against the source and return a correction when supported.

Target range rule (target-range-pairs-1). A bounded numeric target is one commitment represented by two rows. Emit one explicitly labelled lower bound and one explicitly labelled upper bound for the same range. Preserve the measurement, unit, scope, baseline if stated, and applicable deadline. A shared quote is expected. The two different numbers are not duplicate targets or independent exact-point commitments. Do not split a change from a baseline, milestones in different years, a date range, or a one-sided minimum or maximum.

Plan-document extraction rules (plan-robustness-1). They apply to plans, strategies and visions; legislation keeps its clause rules.
1. Coordinated items: when a sentence says a plan, policy or programme will facilitate, support, enable or include several items ("The policy will facilitate A, B and C"), emit one action per item. Begin each with the governing verb and keep the source's modality ("Facilitate the computerisation of land registries."). Emit the plan or policy itself as its own action when completing or adopting it is a stated measure.
2. One mechanism per row. A measure named for several sectors ("agriculture, livestock and fisheries") is one action per sector, or one action naming every sector. Never keep only one sector.
3. Lists are commitments. Screen every bullet, numbered or lettered item under headings such as flagship projects, strategies, initiatives, programmes or "will be achieved through". Each item needs a candidate or an explicit rejection. A cue list may be supplied as a navigation aid. It is not proof and not a quota.
4. Quantified delivery commitments ("Build at least 10 markets", "Attract at least 10 investors") give BOTH an action (Agent 1) and a target (Agent 2). Agent 1 must not reject the action as numeric or as a duplicate of the target.
5. Restatements: when a flagship item repeats a measure already stated in prose and adds only quantities, keep one action with the fuller wording and evidence, and send the quantities to targets.
6. Expected results are targets: a quantified result that an adopted plan says its named interventions will or are expected to generate ("These interventions are expected to generate a KSh 80-90 billion increase in GDP", "utilisation of a million hectares of uncultivated land") is a policy target. Scenario forecasts and modelled projections that the document does not adopt remain excluded.
7. Quote the complete sentence or list item, including the governing words that make it a commitment ("will introduce new land-use policies through …", "The flagship projects for 2012 are: …"). Python completes quotes from the locked text, but it cannot add words the quote's sentence does not contain.

Burden of proof and interpretation ledger (plan-robustness-1). These rulings apply in every domain and to every document. A ruling never waives the source evidence requirements.
A. Burden of proof. A Roadmap linkage needs positive evidence of the Action's object or actor and of its outcome or pathway. If no disqualifier is triggered, that never establishes eligibility. "The text does not show an urban-only scope" is not evidence of an agrifood scope. When choosing between an exclusion and an inclusion, choose the inclusion only if you can name the words in the evidence that supply the object and the outcome.
B. Agrifood actors. Primary producers, smallholders, farmers, pastoralists, fisherfolk, producer groups and producer co-operatives are agrifood actors whatever section heading they appear under. Markets, hubs, aggregation and marketing structures created for them can meet the market-access pathway (for example 3L) without naming a crop.
C. Domain Other after a disqualifier. When a specific Action is ruled out by its disqualifier or a missing qualifier, test the same evidence against that domain's Other Action before excluding (for example 0H to 0L, 9B to 9O). Exclude only when the Other Action also fails.
D. Value chains. Processing, value-addition, storage and market-standard infrastructure for livestock, crop or fish products meets the value-chain outcome of Livestock Other (1J), Crops Other (3N) or Fisheries Other (2J).
E. Education access. Enrolment or access measures for rural, pastoral or nomadic communities, or for girls, meet the education-access pathway (9B). Quality wording is not required.
F. General public services are outside the Roadmap unless the measure itself names an agrifood, natural-resource or rural-livelihood object: domestic or urban water supply and sanitation, health care, housing, electoral and political-party processes, and general business, banking or credit-reporting reform. Equity or inclusion wording does not change this. Social-protection mechanisms, and funds or credit aimed at a named vulnerable or equity group, remain Inclusive Policies measures.
G. Expected results. A quantified result that an adopted plan states its named interventions will or are expected to generate is a policy target (user ruling). Do not reject it as PROJECTION_NOT_TARGET. That code is for scenario forecasts and modelled projections the document does not adopt.
H. Field defects are not linkage defects. Decide the Roadmap linkage on the evidence. When the wording, quote scope, baseline qualifier ("less than 3%"), locator or deadline needs a correction, state the defect in the explanation and still return your linkage decision (REVISE or APPROVE). Python repairs or flags the field. Reject a row only when the source does not support the measure or the linkage.
I. Composite rows. Use COMPOSITE_ACTION only when the bundled parts need different Roadmap Actions or one part is ineligible. When every part fits the same Action, judge the linkage.
J. Range endpoints. A target range is one commitment represented as a lower-bound row and an upper-bound row with the same evidence. The two rows are not duplicates and do not fragment the range.
