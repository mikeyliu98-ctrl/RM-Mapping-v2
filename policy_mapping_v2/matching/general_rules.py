"""General next-stage workflow rules (general-v1, Working Paper Section 8).

Freezes the post-paper generalizations and policy-interpretation rulings:
1. Retires narrow document-specific regexes (Livestock Bill fixed patterns and
   Kenya Vision 2030 sentence matchers) in favour of general coverage checks.
2. Encodes the three open policy-interpretation rulings:
   - Multi-sector policy targets mapped under one row to the dominant agrifood
     Roadmap Action, using secondary linkage only when co-equal.
   - Ongoing commitments phrased in past or present tense included when in force,
     distinct from historical background or completed past events.
   - Optional ``second_Roadmap_Action_linkage`` for Policy Actions (matching
     Policy Targets), strictly limited to co-equal direct relevance.
3. Clarifies that workflow status notices belong strictly in ``explanation``,
   never as prefixes in ``policy_action``, ``target_description``, or ``target``.
"""

from __future__ import annotations

VERSION = "general-v1"

EXTRACTION_RULES = f"""General extraction rules ({VERSION}).
1. Ongoing commitments in past or present tense: include a provision phrased in present or present-perfect tense (for example "priority has been given to…", "the government continues to…", "the Ministry operates/maintains…") as an active policy action when the source indicates an ongoing, in-force government commitment, programme, or resource allocation. Preserve the source's exact tense and modality without converting it into a future pledge or statutory duty. Continue to exclude purely historical background, diagnostic baseline statistics, and completed one-off past events with no continuing commitment.
2. Description hygiene: write clean policy_action, target_description, and target text. Never prefix descriptions with status notices such as "Proposal only. Adoption or commencement is unverified.", "Proposed:", or "[Draft]" — status notices belong strictly in the explanation column."""

MATCHING_RULES = f"""General matching and interpretation rules ({VERSION}).
1. Strict discipline on second_Roadmap_Action_linkage (both Policy Actions and Policy Targets): leave second_Roadmap_Action_linkage null on almost every row. Populate second_Roadmap_Action_linkage ONLY when a second supplied Roadmap Action has nearly the same degree of relevance and direct, independent source support as the primary Roadmap Action (both independently satisfying object, outcome, and qualifier criteria on the exact quoted evidence). Never add a secondary linkage merely because another Action is loosely related, adjacent, or convenient.
2. Multi-sector policy targets: when a quantified policy target explicitly spans multiple agrifood sectors (for example an agrifood-wide GDP increase across crops, livestock, and fisheries), map it as ONE row under the dominant primary agrifood Roadmap Action (or its domain Other Action, such as 3N when crop interventions drive the stated commitment) rather than excluding it as multi-sector or splitting it into duplicate rows. Populate second_Roadmap_Action_linkage only if a second agrifood sector or Roadmap Action carries nearly equal weight in the source's stated interventions.
3. Ongoing commitments phrased in past or present tense: do not reject an in-force ongoing government commitment, programme, or resource allocation merely because the source uses present or present-perfect tense ("has been given", "continues to", "operates"). Judge its Roadmap fit on the same object, outcome, and qualifier evidence as forward-looking commitments.
4. Status-notice placement: place workflow status notices ("Proposal only. Adoption or commencement is unverified.", "Approved measure. Implementation is planned or pending.", "Implementation status unverified.") strictly in explanation, never inside policy_action, target_description, or target."""

NUMERIC_RETRY_NOTE = (
    "Focused second-pass target check (general-v1): this single page contains substantive numeric "
    "quantities and yielded no policy targets on the first pass. Re-read every number on this page "
    "carefully. Emit any genuine quantitative policy target supported by an exact quote on this page "
    "(including quantified expected results of adopted interventions and multi-sector agrifood targets), "
    "or confirm targets: [] if every number is a non-target figure (such as a fine, penalty, term limit, "
    "historical baseline, or background statistic)."
)


def apply_profile(profile):
    """Freeze general-v1 rules into the profile without altering older profiles."""
    # Retain the general Roadmap domain clarifications (0H, 1C, 3L, 6O, 9A, 9B)
    # without enabling the retired Vision-2030 prose regexes.
    assessment = {
        "0H": (
            "Compare separate operational land-registry digitisation and spatial land-use monitoring "
            "infrastructure as natural-resource data measures. A land-use policy by itself remains "
            "a land-governance measure. Apply the underlying rights, use or monitoring requirement."
        ),
        "1C": (
            "A commitment to implement livestock disease-free zones directly delivers disease control, "
            "even with an export objective. Assess this separately from co-listed processing facilities. "
            "A study, recommendation or coordination-only function does not establish a zone."
        ),
        "3L": (
            "An exact same-programme definition tying the named facility to producer aggregation and "
            "direct primary-producer benefit can establish the scope of its construction and numeric "
            "targets. Check the common facility identity and beneficiary proof. General retail, export "
            "or consumer infrastructure still needs evidence of direct farmer benefit. Link separately "
            "stated facility aliases to the same programme and avoid adding overlapping facility counts."
        ),
        "6O": (
            "A public-private partnership for ordinary water and sanitation services needs positive "
            "evidence of a qualifying soil, water-resource, agricultural or rural purpose for that "
            "measure. Unknown geography and unrelated water objectives in the same section do not "
            "supply that evidence."
        ),
        "9A": (
            "A concrete commitment to gender parity or equal treatment in the delivery of justice "
            "is a rights and justice safeguard for the protected group. Compare an explicit legal "
            "mechanism for resolving land disputes under this Action. General equality aspirations, "
            "election reform and institutional capacity alone still do not qualify."
        ),
        "9B": (
            "A commitment to increase formal school participation for identified rural, pastoral or "
            "nomadic communities can meet the equitable education-access pathway without a parallel "
            "teaching-quality standard. A target for school provision needs the same scope. Generic "
            "enrolment, urban-only access and agricultural extension alone remain outside this Action."
        ),
    }
    for row in profile["roadmap"]:
        number = row["roadmap_action_number"]
        if number in assessment:
            row["minimum_match_rule"] += f" Verified general interpretation ({VERSION}): {assessment[number]}"
    profile["general_workflow_version"] = VERSION
    profile["action_secondary_linkage"] = True
    profile["prompt_cache_optimized"] = True
    for name in ("action_extraction", "target_extraction", "omission_audit", "zero_row_challenge"):
        if name in profile["instructions"]:
            profile["instructions"][name] += "\n\n" + EXTRACTION_RULES
    for name in (
        "action_matching",
        "target_matching",
        "mapping_validation",
        "adversarial_validation",
        "omission_audit",
        "zero_row_challenge",
    ):
        if name in profile["instructions"]:
            profile["instructions"][name] += "\n\n" + MATCHING_RULES
