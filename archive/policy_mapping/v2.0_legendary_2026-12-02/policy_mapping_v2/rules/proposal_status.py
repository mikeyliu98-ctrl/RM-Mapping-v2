"""Eligibility and row wording for the proposal-aware workflow profile."""

from policy_mapping_v2.core.schemas import MatchOutcome, ReviewDecision


RULE_VERSION = "proposal-status-1"
PROPOSAL_NOTICE = "Proposal only. Adoption or commencement is unverified."
PLANNED_NOTICE = "Approved measure. Implementation is planned or pending."
UNVERIFIED_NOTICE = "Implementation status unverified."

POLICY_STATUS_RULES = f"""
Workflow status rule ({RULE_VERSION}). This rule overrides any prior instruction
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
- "{PROPOSAL_NOTICE}" for a proposal or draft with unverified adoption or commencement.
- "{PLANNED_NOTICE}" if approval and pending implementation are explicitly established.
- "{UNVERIFIED_NOTICE}" when implementation is unclear and neither more specific notice applies.
When the evidence shows implementation, explain the mapping normally. Keep the
notice on both policy Actions and policy Targets, including changes made during audit.
""".strip()


def status_explanation(explanation, *, proposal):
    """Enforce the source-bound proposal notice and keep explanations readable."""
    value = explanation.strip()
    if not proposal or value.startswith(PROPOSAL_NOTICE):
        return value
    for notice in (PLANNED_NOTICE, UNVERIFIED_NOTICE):
        if value.startswith(notice):
            value = value.removeprefix(notice).lstrip()
            break
    return f"{PROPOSAL_NOTICE} {value}".rstrip()


def label_mapping_decisions(decisions, *, proposal):
    return [
        decision.model_copy(update={
            "explanation": status_explanation(decision.explanation, proposal=proposal),
        })
        if decision.decision != ReviewDecision.REJECT and decision.validated_outcome != MatchOutcome.EXCLUDE
        else decision
        for decision in decisions
    ]
