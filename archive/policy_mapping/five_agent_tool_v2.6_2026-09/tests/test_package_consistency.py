from pathlib import Path

from scripts.build_package_manifest import included_files

ROOT = Path(__file__).resolve().parents[1]


def test_no_font_files_are_distributed():
    forbidden = {".ttf", ".otf", ".woff", ".woff2"}
    assert not [
        path
        for path in ROOT.rglob("*")
        if ".venv" not in path.parts and path.suffix.lower() in forbidden
    ]


def test_authoritative_source_files_and_docs_present():
    assert (ROOT / "source_knowledge" / "FAO_Global_Roadmap_AI_Agent_Policy_Mapping_Tool_Methodological_Note_v2.1.docx").is_file()
    assert len(list((ROOT / "source_knowledge").glob("policy_mapping_rules_v2.6_agent_*.docx"))) == 5
    assert (ROOT / "source_knowledge" / "Roadmap_Actions_with_Matching_Criteria.xlsx").is_file()
    assert (ROOT / "RULE_IMPLEMENTATION_MATRIX.md").is_file()
    assert (ROOT / "CONSISTENCY_AUDIT.md").is_file()


def test_delivery_manifest_excludes_local_secrets_and_runtime_caches():
    forbidden = [
        path
        for path in included_files()
        if "__pycache__" in path.parts
        or ".pytest_cache" in path.parts
        or path.name in {"secrets.toml", ".env"}
    ]
    assert forbidden == []
