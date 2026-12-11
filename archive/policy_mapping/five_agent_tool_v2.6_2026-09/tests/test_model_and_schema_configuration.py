from config import (
    ACTION_COLUMNS,
    AgentModelConfiguration,
    DEFAULT_AGENT_MODELS,
    TARGET_COLUMNS,
)
from schemas import Domain, InstrumentType, TargetContext


def test_default_and_run_scoped_models():
    assert DEFAULT_AGENT_MODELS.agent_1_model == "gpt-5.6-terra"
    assert DEFAULT_AGENT_MODELS.agent_5_model == "gpt-5.6-sol"
    custom = AgentModelConfiguration(
        agent_1_model="gpt-5.6-luna",
        agent_2_model="gpt-5.6-terra",
        agent_3_model="gpt-5.6-sol",
        agent_4_model="gpt-5.6-terra",
        agent_5_model="gpt-5.6-sol",
    )
    assert custom.audit_dict()["agent_1_model"] == "gpt-5.6-luna"
    assert custom.audit_dict()["agent_3_model"] == "gpt-5.6-sol"


def test_exact_domain_instrument_and_context_values():
    assert [item.value for item in Domain] == [
        "Livestock",
        "Fisheries and Aquaculture",
        "Crops",
        "Enabling Healthy Diets for All",
        "Forests and Wetlands",
        "Soil and Water",
        "Food Loss and Waste",
        "Clean Energy",
        "Inclusive Policies",
        "Data",
    ]
    assert [item.value for item in InstrumentType] == [
        "Vision",
        "Regulation",
        "Public investment",
        "Subsidy",
        "Tax incentive",
        "Credit or finance",
        "Insurance",
        "Capacity building",
        "Research and development",
        "Data system",
        "Institutional coordination",
        "Awareness campaign",
    ]
    assert len(TargetContext) == 6


def test_exact_output_columns():
    assert ACTION_COLUMNS == [
        "country", "domain", "links_to_which_Roadmap_Action",
        "links_to_which_Roadmap_Action_number", "policy_action", "year",
        "policy_document", "page_or_section", "publisher", "instrument_type",
        "evidence_quote", "alignment_with_roadmap", "explanation",
    ]
    assert TARGET_COLUMNS == [
        "country", "domain", "links_to_which_Roadmap_Action",
        "links_to_which_Roadmap_Action_number", "second_Roadmap_Action_linkage",
        "target_description", "target", "by_when", "baseline_value",
        "baseline_year", "target_numeric_value", "units", "target_context",
        "year", "policy_document", "page_or_section", "publisher",
        "evidence_quote", "alignment_with_roadmap", "explanation",
    ]
