"""User-reviewed operational interpretations of the supplied v2.8 criteria."""

CALIBRATION_ID = "other-review-1"
CONSISTENT_FISHERIES_CALIBRATION = "other-review-2"
FISHERIES_OTHER = (
    "Under 2J, require a substantive fisheries or aquaculture intervention or measured target tied to a "
    "documented qualifying sector outcome. Apply one test to all sibling KPI rows governed by the same "
    "activity. Simple counts of ponds, lakes, rivers, or reservoirs utilized are equivalent use measures. "
    "Do not accept one and exclude another unless the source states a material difference in what they "
    "measure or in their governing evidence. Generic beneficiary reach and input delivery counts also "
    "need a documented outcome or a defined qualifying pathway. A broad productivity or inclusion goal "
    "and a generic community-support activity do not alone establish the outcome for each count. "
    "When supplied, same_activity_kpis gives the original sibling indicators and targets for comparison; "
    "compare their relationship to the shared outcome and keep each candidate's own value and measured object. "
    "Retain a source-supported commitment in the audit ledger when it has no eligible Roadmap link. "
    "For a match, name the precise outcome, its source evidence, and the reason the strongest specific "
    "alternative fails."
)
PUBLICATION_YEAR = (
    "The policy year field is the publication or adoption year of the source document. Use the "
    "verified document year where supplied. A strategy horizon in the title describes the plan period. "
    "Leave publication or adoption year blank if the source does not establish it. "
    "Use the separate target deadline and baseline fields for supported KPI dates. A qualitative "
    "commitment may have no implementation date; that alone does not invalidate its evidence or Roadmap link."
)

PATHWAYS = {
    "3K": (
        "An adopted household or farm demonstration that promotes an identified improved crop practice "
        "or technology is a practical extension pathway. A demonstration for biofortified staple crops "
        "qualifies when it is linked to a crop improvement programme. It need not report a measured "
        "adoption KPI to qualify as an action. A demonstration count is a delivery count and provides "
        "no evidence of adoption by itself. A site count alone does not establish delivery."
    ),
    "3F": (
        "An adopted quantitative beneficiary reach target directly governed by explicit crop IPM "
        "qualifies. A combined GAP and IPM indicator is eligible when the governing activity explicitly "
        "commits to introducing or promoting crop IPM. A separate pesticide-reduction objective or KPI is optional "
        "for this reach pathway. Report reach as reach and do not infer reduced pesticide use. "
        "Generic GAP reach and pest surveillance without a management response do not qualify."
    ),
    "3N": (
        "Establishing or strengthening horticultural nurseries under a programme explicitly aimed at "
        "producing nutrient-rich crops is eligible for Crops Other through its contribution to sustainable "
        "food production and nutrition, once applicable specifics are ruled out. A site count with no "
        "governing purpose is insufficient. Do not infer breeding, training delivery or a climate effect."
    ),
    "3D": (
        "Explicit adoption or promotion of integrated soil fertility management for improved crop "
        "productivity is a qualifying nutrient management action. A named fertilizer input, an efficiency "
        "KPI or a measured reduction in application is optional for this pathway. A generic soil or "
        "productivity statement with no nutrient management practice remains insufficient."
    ),
    "1B": (
        "A concentrate-feed measure qualifies through feed efficiency when the same governing source "
        "supports a change in feeding practice or feed use linked to improved feed efficiency. Feed volume "
        "and number of processors alone do not establish that pathway or an efficiency gain."
    ),
    "1J": (
        "An adopted egg production target under an explicit livestock productivity or food availability "
        "programme is eligible for Livestock Other after the specific Actions are ruled out. Describe it as "
        "a food production contribution and make no claim about emissions or resilience without evidence. "
        "For conventional concentrate feed, volume growth and processor support alone are insufficient "
        "for Other; require a documented sustainable feeding contribution and test the specific Actions first."
    ),
}


def apply_reviewed_matching(profile, *, consistent_fisheries=False):
    """Update only this run's effective Roadmap catalogue and relevant instructions."""
    catalogue = {row["roadmap_action_number"]: row for row in profile["roadmap"]}
    pathways = {**PATHWAYS, "2J": FISHERIES_OTHER} if consistent_fisheries else PATHWAYS
    calibration = CONSISTENT_FISHERIES_CALIBRATION if consistent_fisheries else CALIBRATION_ID
    for number, pathway in pathways.items():
        row = catalogue[number]
        row["minimum_match_rule"] += " Workflow-reviewed interpretation: " + pathway
        row["workflow_calibration"] = calibration

    catalogue["3K"]["interventions"].append("household or farm demonstrations of identified improved crop practices")
    catalogue["3F"]["required_object"] = [
        "crop protection through integrated pest management (IPM), including adopted expansion of crop IPM reach",
    ]
    catalogue["3F"]["mandatory_qualifiers"] = [
        "integrated pest management or an explicit IPM package",
        "reduction in chemical-pesticide reliance or adopted beneficiary reach of implemented crop IPM",
    ]
    catalogue["3F"]["required_outcomes"].append("expanded beneficiary reach of implemented crop IPM")
    catalogue["3D"]["required_object"] = [
        "crop nutrient management through improved fertilizer application efficiency or integrated soil fertility "
        "management for crop productivity",
    ]
    catalogue["3D"]["interventions"].append("integrated soil fertility management for improved crop productivity")
    catalogue["1B"]["disqualifiers"].append("concentrate-feed volume or processor growth alone")
    catalogue["1J"]["disqualifiers"].append(
        "conventional concentrate-feed expansion without a documented sustainable feeding contribution")
    if consistent_fisheries:
        catalogue["2J"]["disqualifiers"].append(
            "generic waterbody utilization, input delivery, or beneficiary counts with no source-supported "
            "qualifying outcome or defined pathway")

    protocol = (
        "Workflow-reviewed matching interpretations. Apply these narrow clarifications before older "
        "examples for the same pathway. They apply to same-source evidence and do not waive unrelated "
        "mandatory qualifiers or disqualifiers. Prefer an eligible specific Action over Other. "
        "When retaining Other, explain why the strongest specific alternative fails and name the supported outcome. "
        "The eligibility examples establish a limited match; stronger alignment needs stronger source evidence. "
        "Keep the documented nutrition, productivity or climate contribution distinct.\n"
        + "\n".join(f"{number}: {pathway}" for number, pathway in pathways.items())
    )
    if consistent_fisheries:
        protocol += "\n\n" + PUBLICATION_YEAR
        for name in ("action_extraction", "target_extraction", "extraction_validation"):
            profile["instructions"][name] += "\n\n" + PUBLICATION_YEAR
    for name in ("action_matching", "target_matching", "mapping_validation", "omission_audit", "zero_row_challenge"):
        profile["instructions"][name] += "\n\n" + protocol
    profile["matching_protocol"] += "\n\n" + protocol
    profile["matching_calibration"] = calibration
