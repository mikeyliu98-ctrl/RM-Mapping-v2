"""Output schema for the controlled workflow's classification status."""

from typing import Literal

from schemas import InstrumentType, PolicyActionRow, PolicyMappingResult


UNVERIFIED_INSTRUMENT = 'Unverified'


class WorkflowPolicyActionRow(PolicyActionRow):
    instrument_type: InstrumentType | Literal['Unverified']


class WorkflowPolicyMappingResult(PolicyMappingResult):
    policy_actions: list[WorkflowPolicyActionRow]
