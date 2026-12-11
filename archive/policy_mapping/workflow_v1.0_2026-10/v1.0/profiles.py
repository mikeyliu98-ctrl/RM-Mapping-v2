"""Frozen, explicitly versioned policy rules and Roadmap reference knowledge.

Loading a profile never changes production prompts or cached production loaders.
The methodology is documentation, not an additional analytical system prompt.
"""

from pathlib import Path
import shutil

from model_extraction_benchmark.storage import atomic_json, digest
from scripts.extract_docx_text import extract_text


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PROFILE = "production_v2_6"
# Keep historical profile fingerprints stable. New workflow selection is separate
# from the legacy loader's backwards-compatible default metadata.
LATEST_PROFILE = "audited_v2_7"
_RULE_NAMES = {
    "action_extraction": "agent_1_action_extraction",
    "target_extraction": "agent_2_target_extraction",
    "action_matching": "agent_3_action_matching",
    "target_matching": "agent_4_target_matching",
    "adversarial_validation": "agent_5_adversarial_validation",
}
_VALIDATION_NAMES = ("extraction_validation", "mapping_validation", "omission_audit", "zero_row_challenge")


def available_profiles():
    return [
        {"profile_id": DEFAULT_PROFILE, "label": "Production rules 2.6 / methodology 2.1",
         "rules_version": "2.6", "methodology_version": "2.1", "default": True},
        {"profile_id": "audited_v2_7", "label": "Updated rules 2.7 / methodology 2.2",
         "rules_version": "2.7", "methodology_version": "2.2", "default": False},
    ]


def load_profile(profile_id=DEFAULT_PROFILE, *, root=None):
    root = Path(root or ROOT)
    aliases = {"v2.6": DEFAULT_PROFILE, "2.6": DEFAULT_PROFILE,
               "v2.7": "audited_v2_7", "2.7": "audited_v2_7"}
    profile_id = aliases.get(profile_id, profile_id)
    definition = next((p for p in available_profiles() if p["profile_id"] == profile_id), None)
    if definition is None:
        raise ValueError(f"Unknown policy-rule profile: {profile_id}")
    rules = definition["rules_version"]
    methodology_version = definition["methodology_version"]
    instructions, source_files = {}, {}
    if profile_id == DEFAULT_PROFILE:
        for name, stem in _RULE_NAMES.items():
            path = root / "prompts" / "rules" / f"{stem}_v{rules}.txt"
            instructions[name] = path.read_text(encoding="utf-8")
            source_files[str(path.relative_to(root))] = digest(path.read_bytes())
            original = root / "source_knowledge" / f"policy_mapping_rules_v{rules}_{stem}_HUMAN_READABLE.docx"
            source_files[str(original.relative_to(root))] = digest(original.read_bytes())
        methodology_path = root / "specification" / f"methodological_note_v{methodology_version}.txt"
        methodology = methodology_path.read_text(encoding="utf-8")
        source_files[str(methodology_path.relative_to(root))] = digest(methodology_path.read_bytes())
        original = root / "source_knowledge" / (
            f"FAO_Global_Roadmap_AI_Agent_Policy_Mapping_Tool_Methodological_Note_v{methodology_version}.docx")
        source_files[str(original.relative_to(root))] = digest(original.read_bytes())
    else:
        for name, stem in _RULE_NAMES.items():
            path = root / "updated_documents" / f"policy_mapping_rules_v{rules}_{stem}_HUMAN_READABLE.docx"
            instructions[name] = extract_text(path)
            source_files[str(path.relative_to(root))] = digest(path.read_bytes())
        methodology_path = root / "updated_documents" / (
            f"FAO_Global_Roadmap_AI_Agent_Policy_Mapping_Tool_Methodological_Note_v{methodology_version}.docx")
        methodology = extract_text(methodology_path)
        source_files[str(methodology_path.relative_to(root))] = digest(methodology_path.read_bytes())
    for name in _VALIDATION_NAMES:
        instructions[name] = instructions["adversarial_validation"]
    roadmap_path = root / "knowledge" / "roadmap_actions.json"
    import json
    roadmap = json.loads(roadmap_path.read_text(encoding="utf-8"))
    if len(roadmap) != 129 or len({str(row["roadmap_action_number"]) for row in roadmap}) != 129:
        raise ValueError("The authoritative Roadmap snapshot must contain 129 unique actions")
    required = {"full_description", "required_object", "interventions", "required_outcomes",
                "mandatory_qualifiers", "disqualifiers", "minimum_match_rule", "matching_logic"}
    if not all(required.issubset(row) for row in roadmap):
        raise ValueError("The Roadmap snapshot lacks full matching criteria")
    source_files[str(roadmap_path.relative_to(root))] = digest(roadmap_path.read_bytes())
    workbook = root / "source_knowledge" / "Roadmap_Actions_with_Matching_Criteria.xlsx"
    source_files[str(workbook.relative_to(root))] = digest(workbook.read_bytes())
    result = {**definition, "schema_version": "policy-rule-profile-v1", "instructions": instructions,
              "methodology": methodology, "methodology_is_agent_prompt": False,
              "roadmap": roadmap, "files": source_files}
    result["sha256"] = digest(result)
    return result


def freeze_profile(profile_id=DEFAULT_PROFILE, destination=None, *, root=None):
    """Copy source artifacts and executable text into a new immutable checkpoint."""
    if destination is None:
        raise ValueError("A destination is required for a frozen policy profile")
    destination = Path(destination)
    if (destination / "profile.json").exists():
        raise FileExistsError("A frozen policy profile already exists at this destination")
    source_root = Path(root or ROOT)
    result = load_profile(profile_id, root=source_root)
    destination.mkdir(parents=True, exist_ok=True)
    for name, instructions in result["instructions"].items():
        (destination / f"{name}.txt").write_text(instructions, encoding="utf-8")
    (destination / "methodology.txt").write_text(result["methodology"], encoding="utf-8")
    atomic_json(destination / "roadmap_actions.json", result["roadmap"])
    for filename in result["files"]:
        target = destination / "sources" / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source_root / filename, target)
        if digest(target.read_bytes()) != result["files"][filename]:
            raise ValueError("A rule source changed while it was being frozen")
    atomic_json(destination / "profile.json", result)
    return result
