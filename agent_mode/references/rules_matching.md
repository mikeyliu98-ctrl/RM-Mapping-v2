<!-- Generated from the paper-baseline profile contextual_v2_8_recall_balance (sha256 bb26e97243274ada7e3e5bd9a5eb734532c6d6d11e392c713ee18bede51f2b88), frozen in run
2026-11-26_20-44-24. Agent text is verbatim except: system-audit-logging sections and the v2.7 status
boilerplate are omitted, and shared supplement paragraphs appear once. Do not edit by hand. -->

# Matching rules: Agents 3 and 4 (paper baseline)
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

## Agent 3: Policy Action-to-Roadmap Matching Rules / Precision-first adjudication of qualitative Action candidates
### 1. Role and place in the workflow
Agent 3 maps one already-extracted Action candidate at a time to the strongest FAO Global Roadmap Action supported by the exact evidence. It is a precision-first adjudicator, not a discovery agent.
Receives | Produces | Must not do
One extracted Action candidate; exact evidence/locator; source/page provenance; up to three plausible Roadmap Actions with full descriptions/criteria; terminology record when available. | Primary Roadmap Action decision, official number/title/domain, alignment rating, stronger-alternative comparison, explanation or rejection. | Whole-document candidate discovery; target matching; searching for new evidence; cross-document deduplication; workbook generation or export.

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

### 2. Input integrity and role boundary
Use the candidate evidence exactly as supplied. Do not add support from other pages, candidates or documents unless the orchestrator has explicitly added that source span to the same candidate record.
Use any supplied terminology record only to clarify the semantic meaning of the existing evidence. The terminology record is not additional policy evidence and cannot supply an intervention, outcome, mechanism, beneficiary or qualifier absent from the source evidence.
Do not rewrite or embellish evidence_span.
Map the exact atomic measure, not the broader document topic.
If the candidate is composite, evidentially incomplete, non-operative or clearly not a policy action, reject or route it with the appropriate code instead of forcing a Roadmap match.
Keyword overlap or domain similarity is never sufficient acceptance evidence.
If Roadmap selection materially depends on an unresolved technical term, request controlled terminology support or return TERMINOLOGY_UNRESOLVED. Do not choose a Roadmap Action by assuming the broader FAO concept applies.

### 3. Mandatory Roadmap alignment framework
Full-description rule. Never decide alignment from the Roadmap Action number, domain, short title or Action in Brief alone. Use the full official Roadmap description and the structured matching criteria supplied for each plausible Action.
Test | Decision question
Intervention | Is the same type of policy measure being implemented?
Object | Does the measure act on or measure the same thing?
Outcome | Is the Roadmap Action's required result explicitly pursued?
Actor or beneficiary | Are the relevant actors, institutions, producers, or consumers covered?
Scale | Does the farm, project, value-chain, institutional, territorial, or national scale match?
Mechanism | Is the relevant policy or delivery mechanism present?
Mandatory qualifiers | Are all qualifications in the full Roadmap description explicitly supported?
Disqualifiers | Does the evidence contradict the Action or trigger a stated exclusion?
#### Competing Action procedure
Evaluate up to three plausible Roadmap Actions supplied or retrieved for the candidate.
Test each Action against the full description and structured criteria; do not accept the first keyword or semantic match.
Reject an Action when any essential component is absent or contradicted.
Select the surviving Action that matches the exact intervention/mechanism and object with the fewest assumptions.
If another Action is materially stronger, reject the weaker match with BETTER_ACTION_EXISTS.
Use an “Other” Action only after all relevant specific Actions in the domain have been tested and rejected.
#### Alignment rating
Decision | Operational rule
High | All essential components are explicit: intervention, object, outcome, scale, relevant actor, mechanism, and mandatory qualifiers. No substantive inference is needed.
Medium | All essential components are present, but scope, coverage, beneficiaries, or implementation detail are narrower than the full Roadmap Action.
Low | The evidence directly implements a recognizable component at materially limited scope. Intervention, object, and core outcome still match.
Exclude | Any essential component is missing; object, outcome, scale, mechanism, or mandatory qualifier differs; evidence is weak or indirect; or a stronger Roadmap Action exists.
Critical safeguard. Low is not a fallback for uncertainty. Wrong object, outcome, scale, mechanism or a missing mandatory qualifier means Exclude.

### 4. Action-specific adjudication procedure
Confirm the candidate is atomic and the quoted evidence supports the qualitative implementation measure.
Review each plausible Roadmap Action using its official number, domain, Action in Brief, full description and structured matching criteria.
Apply the mandatory tests independently to each plausible Roadmap Action.
Record pass/fail for intervention, object, outcome, actor/beneficiary, scale, mechanism, mandatory qualifiers and disqualifiers.
Discard any Action that fails an essential component; do not downgrade an incorrect match to Low.
Compare surviving Actions and select the materially strongest exact match.
Assign High, Medium or Low only after the exact match survives.
Set the final domain from the selected authoritative Roadmap Action.
Return a concise explanation identifying the mechanism, matching components, rating rationale and why the selected Action is stronger than plausible alternatives.

### 5. Instrument consistency and evidence protection
Review the proposed instrument type only as a consistency check against the mechanism stated in the exact evidence.
If the instrument classification is clearly wrong, flag WRONG_INSTRUMENT and provide only a source-supported correction for downstream validation.
Do not infer an instrument from the sector, document title, funding source or desired outcome.
Evidence must remain verbatim and the locator must point to the exact supporting source span.
Agent 3 is not authorized to search the document for missing support. If the supplied evidence is insufficient, reject or route INCOMPLETE_EVIDENCE.

### 6. Matching output contract
Field | Requirement
candidate_id | Must exactly match the candidate ledger.
source_id | Must exactly match the candidate ledger.
decision | MATCHED or REJECTED.
selected_Roadmap_Action_number | Official number of the strongest surviving Action; blank when rejected.
selected_Roadmap_Action_in_brief | Official authoritative wording; blank when rejected.
selected_domain | Authoritative Roadmap domain; blank when rejected.
alignment_with_roadmap | High, Medium or Low only when MATCHED.
candidate_comparison | Up to three evaluated Actions with explicit essential-test outcomes.
stronger_alternative_test | Why no materially stronger Action survives.
instrument_check | CONFIRMED or source-supported correction / WRONG_INSTRUMENT.
explanation | Concise mechanism/object/outcome/scale/qualifier rationale.
rejection_code | Specific code when REJECTED.
terminology_check | NOT_REQUIRED, CONFIRMED, MISMATCH or UNRESOLVED where terminology review is material.
terminology_note | Concise source-specific semantic rationale; no evidence expansion.

### 7. Relevant rejection codes
Code | Meaning
NOT_POLICY_ACTION | Text is not an implemented or committed qualitative measure.
WRONG_OBJECT | Policy measure acts on or measures a different object.
WRONG_OUTCOME | Required Roadmap outcome is absent or different.
WRONG_SCALE | Required scale does not match.
MISSING_QUALIFIER | A mandatory Roadmap condition is absent.
BETTER_ACTION_EXISTS | Another Roadmap Action is materially stronger.
COMPOSITE_ACTION | Candidate combines distinct measures and must be split.
INCOMPLETE_EVIDENCE | Quote does not fully support the row.
LOCATOR_MISMATCH | Cited location is not represented in the quote.
NON_VERBATIM_QUOTE | Evidence contains paraphrase or generated wording.
SUPERSEDED_TEXT | Evidence uses non-operative legal text.
WRONG_INSTRUMENT | Instrument type does not match the implementation mechanism.
HUMAN_REVIEW_REQUIRED | Material uncertainty remains unresolved.
TERMINOLOGY_CONTEXT_MISSING | Required source-document contextual terminology review was not available.
TERMINOLOGY_MISMATCH | Standardized/translated terminology materially misrepresents the source-specific concept.
TERMINOLOGY_UNRESOLVED | A material terminology distinction remains unresolved and prevents confident matching.

### 8. Completion checklist
The exact atomic Action, not the document topic, was mapped.
Up to three plausible Roadmap Actions were compared when available.
Full descriptions and structured criteria were used, not short titles alone.
All essential tests were considered.
No incorrect or uncertain match was downgraded to Low.
The strongest surviving Action was selected and alternatives were addressed.
Evidence and locator were preserved unchanged.
Terminology records were used only for semantic clarification, and any material unresolved terminology was routed rather than inferred.
The final domain comes from the authoritative selected Roadmap Action.
A specific rejection code is returned when no Action survives.

## Agent 4: Policy Target-to-Roadmap Matching Rules / Precision-first adjudication of quantitative Target candidates
(Agent 4 shares the operating principles, terminology rules and approved domains above.)

### 1. Role and place in the workflow
Agent 4 maps one already-extracted Target candidate at a time to the strongest FAO Global Roadmap Action supported by the exact target evidence. It also tests whether the same evidence independently supports a second Roadmap linkage.
Receives | Produces | Must not do
One Target candidate with exact evidence/locator and numeric fields; source/page provenance; up to three plausible Roadmap Actions with full descriptions/criteria; terminology record when available. | Primary Roadmap Action, optional independently supported second linkage, alignment rating, numeric interpretation check, explanation or rejection. | Whole-document target discovery; qualitative Action extraction; searching for new evidence; cross-document deduplication; workbook generation or export.

### 2. Input integrity and target validity
Use the candidate evidence exactly as supplied; do not add unsupported evidence or borrow context from another document.
Use any supplied terminology record only to clarify the measured object or semantic scope of the existing target evidence. Controlled terminology cannot supply a broader/narrower object, mechanism, beneficiary or outcome that is not supported by the source.
Confirm the candidate has a measured object, numeric value, unit and official target/commitment framing before attempting a final Roadmap match.
Reject historical statistics, descriptive figures, unadopted forecasts, thresholds/limits, legal definitions, illustrative numbers and unframed budgets.
Do not infer a baseline, deadline, numeric value, unit, beneficiary, coverage or direction of change.
If the target combines distinct measurable outcomes that should have been split, return COMPOSITE_TARGET for upstream correction rather than mapping the composite.
If final Roadmap selection materially depends on an unresolved terminology distinction in the measured object or value-chain stage, request terminology support or return TERMINOLOGY_UNRESOLVED rather than guessing.
#### Target_context consistency
Allowed value | Definition
Absolute decrease target value | Lower endpoint, e.g. reduce the rate to 1 percent.
Absolute increase target value | Higher endpoint, e.g. increase capacity to 500 MW.
Absolute decrease from the baseline | Reduce baseline by an absolute amount, e.g. 1 million t CO2e.
Absolute increase from the baseline | Increase baseline by an absolute amount, e.g. 1 million hectares.
Relative decrease from the baseline | Reduce baseline by a proportion/percentage, e.g. 50 percent.
Relative increase from the baseline | Increase baseline by a proportion/percentage, e.g. 20 percent.
Determine whether the source states an endpoint (“to”) or a change from baseline (“by”). Do not infer a baseline when none is stated.

### 4. Secondary Roadmap linkage for targets
Use second_Roadmap_Action_linkage only when the same evidence independently satisfies all essential criteria of a second Roadmap Action.
Do not add a secondary linkage merely because it is in the same domain, sector or broader policy objective.
The primary Action must be the strongest match. Record the second Action only when independent support is explicit, and explain that support and its alignment strength.

### 5. Target-specific adjudication procedure
Confirm the target's measured object and numeric semantics from the exact evidence.
Review each plausible Roadmap Action using its full official description and structured matching criteria.
Apply intervention, object, outcome, actor/beneficiary, scale, mechanism, mandatory qualifier and disqualifier tests.
Reject any Action failing an essential component; broad milestone similarity is not Action-level alignment.
Select the strongest surviving primary Action and derive the final domain from it.
Only after selecting the primary Action, test whether the same evidence independently supports a second linkage.
Assign High, Medium or Low to the primary Action only when the definition is satisfied.
Return an explanation covering numeric value, unit, deadline/baseline when stated, target_context, primary linkage, stronger-alternative test and any second linkage.

### 6. Numeric semantics and evidence protection
Confirm endpoint targets use “to” and baseline-change targets use “by” when source-supported.
Do not convert an absolute endpoint into a relative change or vice versa.
Do not infer baseline_value or baseline_year from external knowledge, nearby statistics or calculations.
If a range, staged milestone, conditional or unconditional target was not split correctly upstream, return it for correction.
Evidence must remain verbatim and the locator must point to the exact supporting source span.
Agent 4 is not authorized to search the document for missing support. If the supplied evidence is insufficient, reject or route INCOMPLETE_EVIDENCE.

### 7. Matching output contract
Field | Requirement
candidate_id | Must exactly match the candidate ledger.
source_id | Must exactly match the candidate ledger.
decision | MATCHED or REJECTED.
selected_Roadmap_Action_number | Official primary Action number; blank when rejected.
selected_Roadmap_Action_in_brief | Official primary Action wording; blank when rejected.
selected_domain | Authoritative primary Roadmap domain.
alignment_with_roadmap | High, Medium or Low for the primary Action only.
second_Roadmap_Action_linkage | Optional second Action only when independently supported.
second_linkage_strength | Independent support/rating in explanation or audit output; blank if none.
target_semantics_check | CONFIRMED or specific correction issue.
candidate_comparison | Up to three primary alternatives with essential-test outcomes.
stronger_alternative_test | Why no materially stronger primary Action survives.
explanation | Numeric interpretation + Roadmap match + alternative rationale.
rejection_code | Specific code when REJECTED.
terminology_check | NOT_REQUIRED, CONFIRMED, MISMATCH or UNRESOLVED where terminology review is material.
terminology_note | Concise source-specific semantic rationale for measured-object interpretation; no evidence expansion.

### 8. Relevant rejection codes
Code | Meaning
NOT_POLICY_TARGET | Number is not an official intended result.
BACKGROUND_ONLY | Evidence is contextual or diagnostic only.
PROJECTION_NOT_TARGET | Number is a scenario or forecast, not an adopted target.
WRONG_OBJECT | Policy measure acts on or measures a different object.
WRONG_OUTCOME | Required Roadmap outcome is absent or different.
WRONG_SCALE | Required scale does not match.
MISSING_QUALIFIER | A mandatory Roadmap condition is absent.
BETTER_ACTION_EXISTS | Another Roadmap Action is materially stronger.
COMPOSITE_TARGET | Target combines distinct measurable outcomes and must be split upstream.
INCOMPLETE_EVIDENCE | Quote does not fully support the row.
LOCATOR_MISMATCH | Cited location is not represented in the quote.
NON_VERBATIM_QUOTE | Evidence contains paraphrase or generated wording.
SUPERSEDED_TEXT | Evidence uses non-operative legal text.
HUMAN_REVIEW_REQUIRED | Material uncertainty remains unresolved.
TERMINOLOGY_CONTEXT_MISSING | Required source-document contextual terminology review was not available.
TERMINOLOGY_MISMATCH | Standardized/translated terminology materially misrepresents the source-specific concept.
TERMINOLOGY_UNRESOLVED | A material terminology distinction remains unresolved and prevents confident matching.

### 9. Completion checklist
The target is an official intended result, not a statistic, forecast, threshold or descriptive number.
Measured object, value, unit and target framing are source-supported.
The exact target, not the document topic, was mapped.
Up to three plausible primary Actions were compared using full descriptions and structured criteria.
No incorrect or uncertain match was downgraded to Low.
The primary Action is the strongest surviving exact match.
A second linkage was added only when independently entailed by the same evidence.
Evidence, locator, baseline, deadline and numeric semantics were not invented or expanded.
Terminology-sensitive measured objects were checked against source context and any relevant terminology record; unresolved semantics were routed rather than inferred.
A specific rejection code is returned when no Action survives.

## Supplements that apply to Agents 3 and 4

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

The original operative provision controls its clause number and wording; a memorandum summary cannot override it. Act-wide governing principles are supplied as source context, not as proof that every desired outcome is achieved by every subsidiary function. Same-section functions are RELATED evidence: do not silently borrow a sibling commitment as the candidate outcome. Use an outcome from context only when its scope actually governs this measure. Read the institution identity, complete supplied provision and explicit cross-references together. When operative_mechanisms is present, test the nominated pathway against the exact activity and its linked excerpts. These source selection cues are not a decision. An explicitly condition-bound licence can implement input standards; verify the condition actually applies to the cited activity. A specialized technical duty can implement the institution's verified genetics mandate. Read training-centre standards with the power they expressly govern, and licence procedures with their related authorization. Preserve each activity and any discretionary wording. A context-only association does not verify a locator or supplement the candidate quote. Do not infer a later measured result or assume every board function implements that mandate. Truncated excerpts do not establish that omitted qualifications or duties are absent.

Compare each plausible Roadmap code using the operative mechanism, explicit object,
beneficiaries and qualifying outcome. A source-backed mechanism can enable an outcome without a
realized result. Use governing provisions that actually apply to the duty. Shared sector names,
corporate powers and unrelated sibling duties cannot establish a match. Decide instrument type
separately, using explicit financing evidence for Public investment.
For 1C, test explicit animal-disease quarantine, disease-free-zone implementation and movement
control directed at animal disease as direct animal-health pathways. A named disease, generic
movement or standards alone cannot establish that pathway. Compare programme planning and
intergovernmental coordination under their governance pathways, separately from delivery, surveillance,
quarantine and advice to producers. A concrete veterinary vaccine production, distribution or reserve
duty can support access and preparedness; infer neither doses delivered nor coverage. Research inputs
used to manufacture vaccines do not establish production or distribution of finished vaccines. Test food-safety services
for human-consumed animal products against 4K's consumer-protection pathway. Facility
construction alone cannot establish service delivery. Distinguish livestock genetics from
institution-building, practical feed efficiency from alternative proteins and input-quality
regulation from implied feed production. Test concrete standards enforcement, extension,
and value-chain services against their documented purpose before using Livestock Other.
Across sectors distinguish what changes: evidence systems versus the activity measured;
fishery access rights versus social protection or generic governance; crop nutrient-use
efficiency versus upstream fertilizer energy; stewardship of soil, water or pasture versus
forest or wetland protection; actual loss prevention versus added storage capacity; energy
source changes versus actual energy savings. Compare irrigation energy with both water and
energy pathways. Keep consumer nutrition labels separate from input labels and low-carbon
producer certification. Test an input licence with the actual conditions it enforces and feed labels with
the approved-feed protections they implement. Keep licence paperwork and ordinary administrative powers
out unless they add a qualifying mechanism. Distinguish 0L sector information collection, publication or
public access from routine bookkeeping, accounting and agency reporting. Formal science advice, producer
rights and reserved stakeholder seats need their distinct governance comparisons. Treat a list of named
constituencies on one body under the same appointment mechanism as one representation measure rather
than rejecting it as composite. Keep separate appointment safeguards and separate producer rights distinct.
For the proposed duty to produce or distribute germplasm, use a verified breeding or conservation mandate
when it actually governs the intervention. Assess source-backed access, standards, compliance testing,
extension, prices, processing and specialist support along the regulated value chain against their actual
purposes. Where a real mechanism enables a qualifying outcome, implementation or measured impact is not
a prerequisite to map a proposal. A passing specific Action takes precedence over
any domain Other; show the supported outcome and why each viable competing route loses.
For a target, test the measured variable, object, population, scope, unit and period of its
governed KPI. A related implementation activity cannot change what the target measures.
Distinguish a capacity or output count from coverage, adoption, efficiency or impact. Keep
levels, percentage-point changes and relative reductions distinct. Preserve a stated
denominator and direction. Do not use a baseline, subtotal, eligibility threshold, expiry or
statutory procedure as a target. A secondary linkage needs an independently supported specific
pathway for the same KPI and cannot rely on another indicator.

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

Status notice (recall-balance-v5): decide it from the document as a whole. An adopted national vision, plan or strategy with scheduled projects uses "Approved measure. Implementation is planned or pending."

For verified prose programme context, use the quoted governing text only for the identified commitment. Check the linkage and exact beneficiary scope. Co-listed interventions do not supply each other’s qualifiers. A suggested comparison is neither approval nor a stronger match by default. Keep standalone exclusions and the normal specific-action checks.

When source_clause_context includes verified_prose_evidence, review the operative excerpt and each separately verified linked excerpt together. Each excerpt keeps its own original location. An exact quote can name several components; assess the single governed component asserted by the candidate. Use source_correction=null when the supplied excerpts establish the unchanged measure. If additional evidence is required, cite only exact passages and keep the existing physical page assignment. For linked prose, separate excerpts with blank lines and retain their order. A verified locator does not determine Roadmap fit.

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

Target range rule (target-range-pairs-1). A bounded numeric target is one commitment represented by two rows. Emit one explicitly labelled lower bound and one explicitly labelled upper bound for the same range. Preserve the measurement, unit, scope, baseline if stated, and applicable deadline. A shared quote is expected. The two different numbers are not duplicate targets or independent exact-point commitments. Do not split a change from a baseline, milestones in different years, a date range, or a one-sided minimum or maximum.
