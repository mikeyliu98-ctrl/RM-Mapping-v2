"""Frozen, explicitly versioned policy rules and Roadmap reference knowledge.

Loading a profile never changes production prompts or cached production loaders.
The methodology is documentation, not an additional analytical system prompt.
"""

from pathlib import Path
import json
import shutil

from .storage import atomic_record, digest, saved_path
from scripts.extract_docx_text import extract_text


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PROFILE = "production_v2_6"
# Keep historical profile fingerprints stable. New workflow selection is separate
# from the legacy loader's backwards-compatible default metadata.
REVIEWED_PROFILE = "contextual_v2_8_reviewed"
FISHERIES_PROFILE = "contextual_v2_8_reviewed_2"
PROPOSAL_PROFILE = "contextual_v2_8_proposal_status"
LATEST_PROFILE = "contextual_v2_8_clause_coverage"
PROPOSAL_PROFILES = {PROPOSAL_PROFILE, LATEST_PROFILE}
VERIFIED_SOURCE_PROFILES = {FISHERIES_PROFILE, *PROPOSAL_PROFILES}
_ORIGINAL_V28_CRITERIA = 'd1af460c098d2f46d86929ff832a70ca7e63a1b757015b13d4be25daf9e5f197'
_ORIGINAL_V28_FILE = '7abee1671459697da789a48bb76b192a19ad9c8193734ad651d55831caf69a31'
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
        {"profile_id": "contextual_v2_8", "label": "Contextual matching criteria 2.8 (recommended)",
         "rules_version": "2.7+matching2.8", "methodology_version": "2.2", "default": False},
        {"profile_id": REVIEWED_PROFILE, "label": "Contextual criteria 2.8 with reviewed Other rules",
         "rules_version": "2.7+matching2.8+other-review-1", "methodology_version": "2.2", "default": False},
        {"profile_id": FISHERIES_PROFILE, "label": "Contextual criteria 2.8 with consistent Fisheries Other rules",
         "rules_version": "2.7+matching2.8+other-review-2", "methodology_version": "2.2", "default": False},
        {"profile_id": PROPOSAL_PROFILE, "label": "Contextual criteria 2.8 with proposal status in exports",
         "rules_version": "2.7+matching2.8+other-review-2+proposal-status-1", "methodology_version": "2.2", "default": False},
        {"profile_id": LATEST_PROFILE, "label": "Contextual criteria 2.8 with legislative clause coverage",
         "rules_version": "2.7+matching2.8+other-review-2+proposal-status-1+clause-coverage-2+automatic-review-1+context-5+routing-4+exclusion-recovery-4+independent-instrument-1+stage7-repair-1",
         "methodology_version": "2.2", "default": False},
    ]


def load_profile(profile_id=DEFAULT_PROFILE, *, root=None):
    root = Path(root or ROOT)
    aliases = {"v2.6": DEFAULT_PROFILE, "2.6": DEFAULT_PROFILE,
               "v2.7": "audited_v2_7", "2.7": "audited_v2_7",
               "v2.8": "contextual_v2_8", "2.8": "contextual_v2_8"}
    profile_id = aliases.get(profile_id, profile_id)
    definition = next((p for p in available_profiles() if p["profile_id"] == profile_id), None)
    if definition is None:
        raise ValueError(f"Unknown policy-rule profile: {profile_id}")
    if profile_id in {"contextual_v2_8", REVIEWED_PROFILE, *VERIFIED_SOURCE_PROFILES}:
        from .roadmap_markdown import read_roadmap_markdown
        from .matching_v28 import CONTEXTUAL_PROTOCOL
        result = load_profile("audited_v2_7", root=root)
        reference = root / "policy_mapping_workflow/v2.0/reference"
        snapshot = reference / "roadmap_v2_8.md"
        workbook = reference / "Roadmap_Actions_with_Matching_Criteria_v2.8.xlsx"
        roadmap = read_roadmap_markdown(snapshot.read_text(encoding="utf-8"))
        original_criteria = digest(roadmap) == _ORIGINAL_V28_CRITERIA
        if len(roadmap) != 129 or len({r['roadmap_action_number'] for r in roadmap}) != 129:
            raise ValueError("Matching criteria 2.8 require 129 unique Roadmap Actions")
        if not all(r.get('matching_criteria_version') == '2.8' for r in roadmap):
            raise ValueError("Mixed matching-criteria versions")
        result.update(definition, matching_criteria_version="2.8", roadmap=roadmap,
                      base_rules_version="2.7", matching_protocol=CONTEXTUAL_PROTOCOL)
        result['instructions'] = {name: text + "\n\n" + CONTEXTUAL_PROTOCOL
                                  for name, text in result['instructions'].items()}
        for path in (snapshot, workbook):
            result['files'][str(path.relative_to(root))] = digest(path.read_bytes())
        if profile_id in {REVIEWED_PROFILE, *VERIFIED_SOURCE_PROFILES}:
            from .reviewed_matching import apply_reviewed_matching
            apply_reviewed_matching(result, consistent_fisheries=profile_id in VERIFIED_SOURCE_PROFILES)
        if profile_id in PROPOSAL_PROFILES:
            from .proposal_status import POLICY_STATUS_RULES, RULE_VERSION
            result['proposal_status_rule'] = RULE_VERSION
            result['instructions'] = {name: text + "\n\n" + POLICY_STATUS_RULES
                                      for name, text in result['instructions'].items()}
        if profile_id == LATEST_PROFILE:
            from .legislative_coverage import EXTRACTION_RULES
            from .legislative_discovery import VERSION as DISCOVERY_VERSION
            from .legislative_repairs import VERSION as LEGISLATIVE_REPAIR_VERSION
            result['legislative_discovery_version'] = DISCOVERY_VERSION
            result['legislative_repair_version'] = LEGISLATIVE_REPAIR_VERSION
            from .omission_repairs import VERSION as OMISSION_REPAIR_VERSION
            result['omission_repair_version'] = OMISSION_REPAIR_VERSION
            for name in ('action_extraction', 'target_extraction', 'omission_audit', 'zero_row_challenge'):
                result['instructions'][name] += "\n\n" + EXTRACTION_RULES
            from .automatic_review import RULES, VERSION
            result['automatic_review_version'] = VERSION
            for name in result['instructions']:
                result['instructions'][name] += '\n\n' + RULES
            from .legislative_context import CONTEXT_INSTRUCTIONS, CONTEXT_VERSION
            from .linked_provisions import VERSION as LINKED_PROVISIONS_VERSION
            from .matching_v28 import CROSS_DOMAIN_ROUTING_VERSION, MECHANISM_REVIEW
            from .mapping_recovery import (FOCUSED_SCHEMA_VERSION, INSTRUMENT_REVIEW_VERSION,
                                           INSTRUMENT_RULES, focused_task_text)
            from .exclusion_recovery import VERSION as RECOVERY_VERSION
            result.update(source_context_version=CONTEXT_VERSION,
                          linked_provisions_version=LINKED_PROVISIONS_VERSION,
                          matching_routing_version=CROSS_DOMAIN_ROUTING_VERSION, exclusion_recovery_version=RECOVERY_VERSION)
            for name in ('action_matching', 'target_matching', 'mapping_validation'):
                result['instructions'][name] += '\n\n' + CONTEXT_INSTRUCTIONS + '\n\n' + MECHANISM_REVIEW
            # The review procedure is frozen in the profile. It is not an
            # instruction to reopen every exclusion during ordinary validation.
            result['exclusion_recovery_instructions'] = focused_task_text(FOCUSED_SCHEMA_VERSION)
            result['focused_schema_version'] = FOCUSED_SCHEMA_VERSION
            result['instrument_review_version'] = INSTRUMENT_REVIEW_VERSION
            from .source_corrections import RULES as SOURCE_CORRECTION_RULES, VERSION as SOURCE_CORRECTION_VERSION
            result['source_correction_version'] = SOURCE_CORRECTION_VERSION
            result['instructions']['mapping_validation'] += '\n\n' + SOURCE_CORRECTION_RULES
            result['instructions']['mapping_validation'] += '\n\n' + INSTRUMENT_RULES
            for name in ('automatic_review.py', 'measure_reconciliation.py', 'matching_v28.py',
                         'matching_checkpoints.py', 'legislative_context.py',
                         'legislative_discovery.py', 'legislative_repairs.py', 'linked_provisions.py', 'omission_additions.py',
                         'exclusion_recovery.py', 'mapping_recovery.py', 'source_corrections.py', 'export_schema.py',
                         'omission_repairs.py'):
                path = root / 'policy_mapping_workflow/v2.0' / name
                result['files'][str(path.relative_to(root))] = digest(path.read_bytes())
        result.pop('sha256', None)
        # Preserve receipt identity across this lossless format conversion.
        # A change to any criterion uses the new Markdown provenance instead.
        fingerprint = result
        if original_criteria:
            filename = str(snapshot.relative_to(root))
            fingerprint = {**result, 'files': {key: value for key, value in result['files'].items() if key != filename}}
            fingerprint['files'][str(snapshot.with_suffix('.json').relative_to(root))] = _ORIGINAL_V28_FILE
        result['sha256'] = digest(fingerprint)
        return result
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
    if saved_path(destination / "profile.json").exists():
        raise FileExistsError("A frozen policy profile already exists at this destination")
    source_root = Path(root or ROOT)
    result = load_profile(profile_id, root=source_root)
    destination.mkdir(parents=True, exist_ok=True)
    for name, instructions in result["instructions"].items():
        (destination / f"{name}.txt").write_text(instructions, encoding="utf-8")
    (destination / "methodology.txt").write_text(result["methodology"], encoding="utf-8")
    from .stage_reports import _fields
    lines = ['# Frozen Roadmap matching criteria', '']
    for row in result['roadmap']:
        lines.extend(['', f'## {row["roadmap_action_number"]} · {row["roadmap_action_in_brief"]}', ''])
        _fields(lines, row, omit=('roadmap_action_number', 'roadmap_action_in_brief', 'matching_logic', 'complete_criteria_json'))
    atomic_record(destination / 'roadmap_actions.md', result['roadmap'], body='\n'.join(lines))
    for filename in result["files"]:
        target = destination / "sources" / filename
        source = source_root / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        data = source.read_bytes()
        if digest(data) != result['files'][filename]:
            raise ValueError("A rule source changed while it was being frozen")
        if source.suffix == '.json':
            atomic_record(target, json.loads(data), sanitize=False)
        else:
            shutil.copyfile(source, target)
            if digest(target.read_bytes()) != result['files'][filename]:
                raise ValueError('A rule source changed while it was being frozen')
    atomic_record(destination / 'profile.md', result, body=f'# {result["label"]}\n\n[Effective Roadmap criteria](roadmap_actions.md)')
    return result
