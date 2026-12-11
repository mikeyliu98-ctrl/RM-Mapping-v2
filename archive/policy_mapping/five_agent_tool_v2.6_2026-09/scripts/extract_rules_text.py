"""Regenerate the Methodology v2.1 and five Rules v2.6 prompt texts."""

from __future__ import annotations

from pathlib import Path

from extract_docx_text import extract_text


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "source_knowledge"
OUTPUTS = {
    "FAO_Global_Roadmap_AI_Agent_Policy_Mapping_Tool_Methodological_Note_v2.1.docx":
        ROOT / "specification" / "methodological_note_v2.1.txt",
    "policy_mapping_rules_v2.6_agent_1_action_extraction_HUMAN_READABLE.docx":
        ROOT / "prompts" / "rules" / "agent_1_action_extraction_v2.6.txt",
    "policy_mapping_rules_v2.6_agent_2_target_extraction_HUMAN_READABLE.docx":
        ROOT / "prompts" / "rules" / "agent_2_target_extraction_v2.6.txt",
    "policy_mapping_rules_v2.6_agent_3_action_matching_HUMAN_READABLE.docx":
        ROOT / "prompts" / "rules" / "agent_3_action_matching_v2.6.txt",
    "policy_mapping_rules_v2.6_agent_4_target_matching_HUMAN_READABLE.docx":
        ROOT / "prompts" / "rules" / "agent_4_target_matching_v2.6.txt",
    "policy_mapping_rules_v2.6_agent_5_adversarial_validation_HUMAN_READABLE.docx":
        ROOT / "prompts" / "rules" / "agent_5_adversarial_validation_v2.6.txt",
}


def main() -> None:
    for filename, destination in OUTPUTS.items():
        destination.parent.mkdir(parents=True, exist_ok=True)
        content = extract_text(SOURCE / filename)
        destination.write_text(content, encoding="utf-8")
        print(f"Wrote {destination.relative_to(ROOT)} ({len(content):,} characters)")


if __name__ == "__main__":
    main()
