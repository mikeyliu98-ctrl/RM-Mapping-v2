"""Policy Action export rows with the general-v1 second Roadmap linkage.

Kept apart from ``export_schema.py`` so that file, which is part of the older
profiles' fingerprint, stays byte-identical to the working-paper code.
"""
from __future__ import annotations

from policy_mapping_v2.export.export_schema import WorkflowPolicyActionRow


class WorkflowPolicyActionRowWithSecondary(WorkflowPolicyActionRow):
    """Workflow export row with the general-v1 second linkage column."""

    second_Roadmap_Action_linkage: str | None = None


def workflow_action_row(data: dict) -> WorkflowPolicyActionRow:
    """Validate an action row, keeping the second linkage only when the row carries one."""
    if "second_Roadmap_Action_linkage" in data:
        return WorkflowPolicyActionRowWithSecondary.model_validate(data)
    return WorkflowPolicyActionRow.model_validate(data)
