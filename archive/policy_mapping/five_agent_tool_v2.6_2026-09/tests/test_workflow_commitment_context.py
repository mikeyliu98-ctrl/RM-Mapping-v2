from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import pymupdf
import pytest

from policy_mapping_workflow.storage import file_digest
from policy_mapping_workflow.table_context import repair_table_fields, table_commitment_contexts
from roadmap_retriever import retrieve_roadmap_options
from schemas import InstrumentType


@pytest.fixture
def runtime(tmp_path):
    source = tmp_path / "commitments.pdf"
    headers = ["Core activities", "Key performance indicators", "Baseline (2023)", "Target (2030)"]
    rows = [
        headers,
        ["Build the capacity of crop training centers", "# of centers capacitated", "13,267", "50% FTC capacitated"],
        ["", "# of farmers adopting technologies", "17.5 million", "21% increment"],
        ["Provide veterinary extension services", "% of households with access", "18.67 million", "21% increment"],
        ["Develop bio-fortified crops", "# of crops developed", "4", "4"],
    ]
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=590, height=300)
        edges = (30, 220, 410, 480, 560)
        for x in edges:
            page.draw_line((x, 30), (x, 180))
        for i in range(6):
            y = 30 + i * 30
            page.draw_line((edges[1] if i == 2 else edges[0], y), (edges[-1], y))
        for i, row in enumerate(rows):
            for x, value in zip(edges, row):
                if value:
                    page.insert_text((x + 4, 48 + i * 30), value, fontsize=8)
        pdf.save(source)
    unit = SimpleNamespace(unit_id="D001-P00001", page_number=1, metadata={"tables": [{}]})
    return SimpleNamespace(unit_lookup={unit.unit_id: unit},
                           snapshot=SimpleNamespace(authoritative_pdf_path=source),
                           record=SimpleNamespace(authoritative_pdf_sha256=file_digest(source)))


def target(candidate_id, quote, value, baseline):
    return SimpleNamespace(candidate_id=candidate_id, source_id="D001", source_unit_ids=["D001-P00001"],
                           document_context_page_ids=[], evidence_quote=quote, baseline_value=baseline,
                           target_numeric_value=value, units="%", by_when=None)


def test_original_activity_and_kpi_stabilize_paraphrased_rows(runtime):
    first = target("first", "# of farmers adopting technologies | 21% increment", 21, 17.5)
    other = deepcopy(first)
    other.candidate_id = "other"
    other.target_description = "Adoption of technology by farmers"
    other.evidence_quote = ("Target (2030)\n# of farmers adopting technologies | "
                            "17.5 million | 21% increment")
    unrelated = target("unrelated", "# of farmers adopting technologies | 50% FTC capacitated", 50, 17.5)
    result = table_commitment_contexts(runtime, [first, other, unrelated])
    assert set(result) == {"first", "other"}
    assert result["first"] == result["other"]
    assert result["first"]["activity"] == "Build the capacity of crop training centers"
    assert result["first"]["target_year"] == "2030"


def test_scaled_and_incompatible_baselines_preserve_original_source(runtime):
    adoption = target("adoption", "# of farmers adopting technologies | 17.5 million | 21% increment", 21, 17.5)
    centers = target("centers", "# of centers capacitated | 13,267 | 50% FTC capacitated", 50, 13267)
    access = target("access", "% of households with access | 18.67 million | 21% increment", 21, 18670000)
    logger = Mock()
    result = repair_table_fields(runtime, [], [adoption, centers, access], logger)
    assert (adoption.baseline_value, adoption.by_when) == (17_500_000, "2030")
    assert centers.baseline_value is None and access.baseline_value is None
    assert result["access"]["baseline"] == "18.67 million"
    assert result["access"]["baseline_warning"]
    assert logger.log_event.call_count == 3
    repair_table_fields(runtime, [], [adoption, centers, access], logger)
    assert logger.log_event.call_count == 3


def test_biofortification_context_supplies_both_criteria_before_rematching(runtime):
    candidate = target("development", "# of crops developed | 4", 4, 4)
    context = table_commitment_contexts(runtime, [candidate])["development"]
    options = retrieve_roadmap_options(candidate_text=context["activity"] + " " + context["indicator"],
                                      candidate_domain="Crops",
                                      preferred_action_numbers=context["comparison_action_numbers"])
    assert {item["roadmap_action_number"] for item in options[:2]} == {"3A", "4J"}


def test_instrument_repair_requires_explicit_delivery(runtime):
    training = SimpleNamespace(candidate_id="training", source_id="D001", source_unit_ids=["D001-P00001"],
                               evidence_quote="Build the capacity of crop training centers",
                               instrument_type=InstrumentType.VISION)
    development = deepcopy(training)
    development.candidate_id = "development"
    development.evidence_quote = "Develop bio-fortified crops"
    repair_table_fields(runtime, [training, development], [], Mock())
    assert training.instrument_type == InstrumentType.CAPACITY_BUILDING
    assert development.instrument_type == InstrumentType.VISION
