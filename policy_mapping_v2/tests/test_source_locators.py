from types import SimpleNamespace
from unittest.mock import Mock

import pymupdf
import pytest

from policy_mapping_v2.core.deterministic_validator import validate_candidate_source
from policy_mapping_v2.core.document_processing.readers import DocumentUnit
from policy_mapping_v2.evidence.source_locators import bind_candidate_locators, bind_page_locators
from policy_mapping_v2.workflow.storage import file_digest
from policy_mapping_v2.core.schemas import ErrorCode


def test_source_pdf_locators_distinguish_footers_from_content(tmp_path):
    source = tmp_path / "original.pdf"
    footers = [[(40, "2024")], [(40, "10")], [(555, "11")], [(40, "12"), (555, "99")],
               [(40, "Page IV")], [], [(40, "44")]]
    with pymupdf.open() as pdf:
        for markers in footers:
            page = pdf.new_page(width=600, height=800)
            page.insert_text((48, 160), "500")
            for x, label in markers:
                page.insert_text((x, 760), label)
        pdf.save(source)
    units = [DocumentUnit(f"D001-P{i:05d}", f"PDF p. {i}", "", i,
                          metadata={"printed_page_label": "500" if i == 6 else ""})
             for i in range(1, len(footers) + 1)]
    runtime = SimpleNamespace(snapshot=SimpleNamespace(units=units, authoritative_pdf_path=source),
                              record=SimpleNamespace(authoritative_pdf_sha256=file_digest(source)))
    bind_page_locators(runtime)
    assert [unit.metadata["printed_page_label"] for unit in units] == ["", "10", "11", "", "IV", "", ""]
    assert units[2].locator == "PDF p. 3; printed p. 11"
    assert units[4].locator == "PDF p. 5; printed p. IV"
    assert units[5].locator == "PDF p. 6"

    for unit in units:
        unit.metadata.pop("printed_page_label_basis")
    runtime.record.authoritative_pdf_sha256 = "different PDF"
    with pytest.raises(ValueError, match="Original PDF changed"):
        bind_page_locators(runtime)


def test_locator_repair_preserves_primary_page_ownership_and_verbatim_gate():
    first = DocumentUnit("D001-P00004", "PDF p. 4; printed p. 12", "Government will introduce IPM.", 4)
    second = DocumentUnit("D001-P00005", "PDF p. 5; printed p. 13", "The programme covers growers.", 5)
    runtime = SimpleNamespace(unit_lookup={u.unit_id: u for u in [first, second]})
    logger = Mock()
    candidate = SimpleNamespace(candidate_id="A1", source_id="D001", origin_chunk_id="C1",
        source_unit_ids=[first.unit_id], page_or_section="PDF p. 12",
        evidence_quote=first.text, terminology_check_required=False)
    assert ErrorCode.LOCATOR_MISMATCH in validate_candidate_source(candidate, runtime.unit_lookup)
    bind_candidate_locators(runtime, [candidate], {"C1": {first.unit_id}}, logger)
    assert candidate.page_or_section == first.locator
    assert validate_candidate_source(candidate, runtime.unit_lookup) == []
    candidate.evidence_quote = "Unsupported statement."
    assert validate_candidate_source(candidate, runtime.unit_lookup) == [ErrorCode.NON_VERBATIM_QUOTE]
    candidate.source_unit_ids = [second.unit_id, first.unit_id]
    bind_candidate_locators(runtime, [candidate], {"C1": {first.unit_id}}, logger)
    assert candidate.page_or_section == first.locator
    bind_candidate_locators(runtime, [candidate], {"C1": {first.unit_id, second.unit_id}}, logger)
    assert candidate.page_or_section == first.locator + "; " + second.locator
    bind_candidate_locators(runtime, [candidate], {"C1": {first.unit_id, second.unit_id}}, logger)
    assert logger.log_event.call_count == 2
