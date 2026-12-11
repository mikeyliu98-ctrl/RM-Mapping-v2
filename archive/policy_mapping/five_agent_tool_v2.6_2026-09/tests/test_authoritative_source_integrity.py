from hashlib import sha256
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


EXPECTED = {
    "FAO_Global_Roadmap_AI_Agent_Policy_Mapping_Tool_Methodological_Note_v2.1.docx":
        "8a87642c1c021a908316f1c0b4fa65b3dfa2a6f1091465198e3e327a44495940",
    "policy_mapping_rules_v2.6_agent_1_action_extraction_HUMAN_READABLE.docx":
        "60f27e5775e7557c690c4e8a59e3d18251bf16a6b6e41c6c4d790d879690262a",
    "policy_mapping_rules_v2.6_agent_2_target_extraction_HUMAN_READABLE.docx":
        "e999e7bd6c32c52e60b69733928a015d0e72d2c82911ceb851a4822b4f169c36",
    "policy_mapping_rules_v2.6_agent_3_action_matching_HUMAN_READABLE.docx":
        "03a54ad7effb7e92a37d0f3c5e4977e4f1f9495c16fc139d3f1542a1c09cd5bb",
    "policy_mapping_rules_v2.6_agent_4_target_matching_HUMAN_READABLE.docx":
        "8ad389786b81cc3e8588247b4daca554dd3699adc6e28b7e69d0d67c3cb94077",
    "policy_mapping_rules_v2.6_agent_5_adversarial_validation_HUMAN_READABLE.docx":
        "33bc8287b64ac3928cef5f7f9d86645ade07d37f1e2f88ffcf6e4f12b90e74f4",
    "Roadmap_Actions_with_Matching_Criteria.xlsx":
        "acd9ba9c4a27c56dcb755cd01764e755c80797543f6ef73277e70cbc2d18e083",
}


def test_authoritative_inputs_match_the_reviewed_uploads():
    for filename, expected_hash in EXPECTED.items():
        assert digest(ROOT / "source_knowledge" / filename) == expected_hash
