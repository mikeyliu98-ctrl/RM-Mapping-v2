"""Run-scoped benchmark configuration; no mutation of production configuration."""

from dataclasses import dataclass, asdict
from pathlib import Path

from policy_mapping_v2.paths import CACHE as _CACHE, OUTPUTS as _OUTPUTS

ROOT = Path(__file__).resolve().parent
RUNS = _OUTPUTS
CACHE = _CACHE / "model_catalog"


@dataclass(frozen=True)
class ModelParameters:
    reasoning_effort: str | None = None
    temperature: float | None = None
    max_output_tokens: int = 16000
    timeout_seconds: float = 600.0
    attempts: int = 2
    max_split_depth: int = 3
    endpoint: str = "responses"

    def __post_init__(self):
        if self.endpoint != "responses":
            raise ValueError("This benchmark requires Responses structured outputs, as production does.")
        if self.attempts < 1 or self.max_output_tokens < 1 or self.timeout_seconds <= 0:
            raise ValueError("Attempts, output limit, and timeout must be positive.")
        if self.max_split_depth < 0:
            raise ValueError("Split depth cannot be negative.")

    def snapshot(self):
        return {**asdict(self), "omitted_parameters": {
            "reasoning_effort": "API default" if self.reasoning_effort is None else None,
            "temperature": "API default" if self.temperature is None else None,
        }, "service_tier": "default", "store": False, "sdk_retries": 0}
