from deterministic_validator import annotate_cross_document_reaffirmations
from schemas import Alignment, Domain, InstrumentType, PolicyActionRow


def row(title: str, year: str):
    return PolicyActionRow(
        country="Brazil",
        domain=Domain.DATA,
        links_to_which_Roadmap_Action="Improve emissions measurement",
        links_to_which_Roadmap_Action_number="0A",
        policy_action=f"{title} {year} establishes farm-level greenhouse-gas measurement systems",
        year=year,
        policy_document=title,
        page_or_section="PDF p. 2",
        publisher="Government",
        instrument_type=InstrumentType.DATA_SYSTEM,
        evidence_quote="The Government shall establish farm-level greenhouse-gas measurement systems.",
        alignment_with_roadmap=Alignment.HIGH,
        explanation="All mandatory criteria are explicit.",
    )


def test_separate_documents_are_retained_and_annotated():
    rows = [row("Plan A", "2025"), row("Plan B", "2026")]
    relationships = annotate_cross_document_reaffirmations(rows, [])
    assert len(rows) == 2
    assert relationships["Plan A"] == ["Plan B"]
    assert "separate official documents" in rows[0].explanation
