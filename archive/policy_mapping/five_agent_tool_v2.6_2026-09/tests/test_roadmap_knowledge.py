from knowledge_loader import load_roadmap_actions, roadmap_by_number
from roadmap_retriever import retrieve_roadmap_options


def test_roadmap_inventory_has_129_full_criteria_rows():
    rows = load_roadmap_actions()
    assert len(rows) == 129
    assert len(roadmap_by_number()) == 129
    required = {
        "roadmap_action_number", "domain", "roadmap_action_in_brief",
        "full_description", "required_object", "interventions",
        "required_outcomes", "mandatory_qualifiers", "disqualifiers",
        "minimum_match_rule", "low_alignment_rule", "matching_logic",
    }
    assert all(required.issubset(row) for row in rows)


def test_retrieval_normalizes_restore_and_restoration_forms():
    options = retrieve_roadmap_options(
        candidate_text="Restore forest ecosystems.",
        candidate_domain="Forests and Wetlands",
    )

    assert "5C" in {
        str(option["roadmap_action_number"])
        for option in options
    }
