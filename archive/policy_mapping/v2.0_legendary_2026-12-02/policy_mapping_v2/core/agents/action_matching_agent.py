"""Agent 3: action-to-Roadmap matching, isolated by source document."""

from __future__ import annotations

import json

from policy_mapping_v2.core.agents.base import BaseAgent
from policy_mapping_v2.core.audit_logging import PipelineAuditLogger
from policy_mapping_v2.core.config import (
    ACTION_MATCHING_MODEL,
    ACTION_MATCHING_REASONING_EFFORT,
    MATCH_BATCH_SIZE,
)
from policy_mapping_v2.core.roadmap_retriever import retrieve_roadmap_options
from policy_mapping_v2.core.schemas import ActionMatchingOutput, PolicyActionCandidate


def _chunks(items, size):
    for start in range(0, len(items), size):
        yield items[start:start + size]


class PolicyActionMatchingAgent(BaseAgent):
    def __init__(
        self,
        *,
        api_key: str,
        model: str = ACTION_MATCHING_MODEL,
        reasoning_effort: str = ACTION_MATCHING_REASONING_EFFORT,
        audit_logger: PipelineAuditLogger | None = None,
    ) -> None:
        super().__init__(
            api_key=api_key,
            model=model,
            reasoning_effort=reasoning_effort,
            agent_name="action_matching",
            audit_logger=audit_logger,
        )

    def _match_batch(
        self,
        *,
        source_id: str,
        batch: list[PolicyActionCandidate],
        terminology_support: dict[str, dict],
    ):
        payload = []
        for candidate in batch:
            workflow_input = getattr(self, "workflow_roadmap_inputs", {}).get(candidate.candidate_id, {})
            options = workflow_input.get("roadmap_options") or retrieve_roadmap_options(
                candidate_text=" ".join([
                    candidate.policy_action,
                    candidate.evidence_quote,
                    candidate.extraction_explanation,
                ]),
                candidate_domain=candidate.domain.value,
            )
            if self.audit_logger is not None:
                self.audit_logger.log_event(
                    pipeline_stage="roadmap_retrieval",
                    event_type="ROADMAP_OPTIONS_RETRIEVED",
                    component="RoadmapRetriever",
                    source_id=source_id,
                    page_ids=candidate.source_unit_ids,
                    candidate_ids=[candidate.candidate_id],
                    summary="Retrieved up to three full Roadmap criteria sets for Agent 3.",
                    payload={
                        "candidate": candidate.model_dump(mode="json"),
                        "roadmap_options": options,
                        "terminology_support": terminology_support.get(candidate.candidate_id),
                    },
                )
            payload.append({
                "candidate": candidate.model_dump(mode="json"),
                "roadmap_options": options,
                "terminology_support": terminology_support.get(candidate.candidate_id),
                **{key: value for key, value in workflow_input.items() if key != "roadmap_options"},
            })
        task = (
            f"Source document isolation key: {source_id}. Evaluate every candidate independently. "
            "Use full descriptions and criteria, evaluate no more than three plausible options, and return "
            "exactly one decision for every candidate. The initial roadmap_options shortlist is advisory. "
            "Prefer the supplied complete criteria, but if a materially stronger canonical Roadmap Action "
            "exists outside the shortlist, you may propose its official number for one controlled "
            "criteria-supplied rerun.\n"
            + json.dumps(payload, ensure_ascii=False)
        )
        try:
            output = self.structured_call(
                input_items=[{"role": "user", "content": [{"type": "input_text", "text": task}]}],
                output_model=ActionMatchingOutput,
                audit_context={
                    "pipeline_stage": "agent_3_action_matching",
                    "operating_mode": "ACTION_TO_ROADMAP_MATCHING",
                    "source_id": source_id,
                    "page_ids": sorted({page for item in batch for page in item.source_unit_ids}),
                    "candidate_ids": [item.candidate_id for item in batch],
                    "state_before": payload,
                },
            )
            expected = [item.candidate_id for item in batch]
            actual = [item.candidate_id for item in output.decisions]
            if actual != expected:
                raise RuntimeError(
                    f"Agent 3 completion mismatch: expected {expected}, got {actual}"
                )
            return output.decisions
        except Exception as exc:
            if len(batch) <= 1:
                raise
            midpoint = len(batch) // 2
            if self.audit_logger is not None:
                self.audit_logger.log_event(
                    pipeline_stage="agent_3_action_matching",
                    event_type="CANDIDATE_BATCH_SPLIT",
                    status="RETRYING",
                    component="Agent 3 retry controller",
                    agent_number=3,
                    agent_name="action_matching",
                    source_id=source_id,
                    candidate_ids=[item.candidate_id for item in batch],
                    summary="Failed Agent 3 batch split into smaller retry batches.",
                    payload={"error": exc, "split_at": midpoint},
                )
            return self._match_batch(
                source_id=source_id,
                batch=batch[:midpoint],
                terminology_support=terminology_support,
            ) + self._match_batch(
                source_id=source_id,
                batch=batch[midpoint:],
                terminology_support=terminology_support,
            )

    def rematch_with_expanded_options(
        self,
        *,
        source_id: str,
        candidate: PolicyActionCandidate,
        original_roadmap_options: list[dict],
        expanded_roadmap_options: list[dict],
        required_evaluation_numbers: list[str],
        terminology_support: dict | None = None,
    ):
        source_table = getattr(self, "workflow_roadmap_inputs", {}).get(
            candidate.candidate_id, {}).get("source_table_commitment")
        payload = {
            "candidate": candidate.model_dump(mode="json"),
            "original_roadmap_options": original_roadmap_options,
            **({"source_table_commitment": source_table} if source_table else {}),
            "roadmap_options": expanded_roadmap_options,
            "required_evaluation_numbers": required_evaluation_numbers,
            "terminology_support": terminology_support,
            "controlled_rerun_attempt": 2,
        }
        task = (
            f"Source document isolation key: {source_id}. Perform the single controlled "
            "Roadmap-shortlist rerun for this Action candidate. The expanded roadmap_options "
            "contain the original advisory shortlist plus complete authoritative criteria for "
            "the canonical alternative(s) you requested. Explicitly evaluate every Action in "
            "required_evaluation_numbers in candidate_comparison. You may compare up to three "
            "options, prioritizing every required Action, and may now select only from the "
            "expanded roadmap_options. Do not introduce another Action number. Return exactly "
            "one decision for this candidate.\n"
            + json.dumps(payload, ensure_ascii=False)
        )
        output = self.structured_call(
            input_items=[
                {"role": "user", "content": [{"type": "input_text", "text": task}]}
            ],
            output_model=ActionMatchingOutput,
            audit_context={
                "pipeline_stage": "agent_3_shortlist_revalidation",
                "operating_mode": "CONTROLLED_SHORTLIST_REVALIDATION",
                "source_id": source_id,
                "page_ids": candidate.source_unit_ids,
                "candidate_ids": [candidate.candidate_id],
                "state_before": payload,
            },
        )
        if len(output.decisions) != 1 or output.decisions[0].candidate_id != candidate.candidate_id:
            raise RuntimeError(
                "Agent 3 controlled shortlist rerun did not return exactly the requested candidate."
            )
        return output.decisions[0]

    def run(
        self,
        *,
        source_id: str,
        candidates: list[PolicyActionCandidate],
        terminology_support: dict[str, dict] | None = None,
    ):
        terminology_support = terminology_support or {}
        decisions = []
        for batch in _chunks(candidates, MATCH_BATCH_SIZE):
            decisions.extend(
                self._match_batch(
                    source_id=source_id,
                    batch=batch,
                    terminology_support=terminology_support,
                )
            )
        return decisions
