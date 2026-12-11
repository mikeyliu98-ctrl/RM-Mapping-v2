"""Load agent-specific prompts and Roadmap criteria."""

from __future__ import annotations

from functools import lru_cache
import json

from policy_mapping_v2.core.config import PROMPT_PATHS, ROADMAP_ACTIONS_PATH


@lru_cache(maxsize=None)
def build_instructions(agent_name: str) -> str:
    path = PROMPT_PATHS[agent_name]
    return path.read_text(encoding="utf-8")


@lru_cache(maxsize=1)
def load_roadmap_actions() -> list[dict]:
    rows = json.loads(ROADMAP_ACTIONS_PATH.read_text(encoding="utf-8"))
    if len(rows) != 129:
        raise RuntimeError(
            f"Expected 129 Roadmap Actions, found {len(rows)}."
        )
    return rows


@lru_cache(maxsize=1)
def roadmap_by_number() -> dict[str, dict]:
    return {
        str(row["roadmap_action_number"]): row
        for row in load_roadmap_actions()
    }
