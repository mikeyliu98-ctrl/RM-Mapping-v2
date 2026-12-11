from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pymupdf
import pytest

from policy_mapping_v2.core.document_processing.readers import DocumentUnit
from policy_mapping_v2.evidence.source_fields import bind_publication_year, comparable_table_values
from policy_mapping_v2.workflow.storage import file_digest


@pytest.mark.parametrize(("cover_lines", "expected"), [
    (["2024", "Addis Ababa"], "2024"),
    (["Issued in 2023"], "2023"),
    (["2024", "2027"], ""),
    (["Addis Ababa"], ""),
])
def test_publication_year_requires_cover_evidence(tmp_path, cover_lines, expected):
    source = Path(tmp_path) / "strategy.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page(width=600, height=800)
        page.insert_text((50, 180), "Synthetic Crop Development Strategy (2024 - 2030)")
        for index, line in enumerate(cover_lines):
            page.insert_text((50, 690 + 20 * index), line)
        pdf.save(source)
    unit = DocumentUnit("D001-P00001", "PDF p. 1", "", 1)
    record = SimpleNamespace(complete_official_title="Synthetic Crop Development Strategy (2024 - 2030)",
        authoritative_pdf_sha256=file_digest(source), source_id="D001", year="2024–2030")
    runtime = SimpleNamespace(snapshot=SimpleNamespace(units=[unit], authoritative_pdf_path=source),
                              record=record, review=SimpleNamespace(publication_or_adoption_year=record.year))
    candidate = SimpleNamespace(candidate_id="A1", year="2024–2030", by_when="2030", baseline_year="2023")
    other_year = SimpleNamespace(candidate_id="A2", year="2022")
    logger = Mock()
    bind_publication_year(runtime, [candidate, other_year], logger)
    bind_publication_year(runtime, [candidate, other_year], logger)
    assert candidate.year == record.year == runtime.review.publication_or_adoption_year == expected
    assert (candidate.by_when, candidate.baseline_year, other_year.year) == ("2030", "2023", "2022")
    assert logger.log_event.call_count == 1


@pytest.mark.parametrize(("target", "baseline", "units", "cells", "expected"), [
    (3.5, 2_900_000_000, "billion eggs", ("3.5 billion", "2.9 billion"),
     {"target_numeric_value": 3_500_000_000, "units": "eggs"}),
    (1, 607_000, "billion tons", ("1 billion", "607,000"),
     {"target_numeric_value": 1_000_000_000, "units": "tons"}),
    (10, 8.6, "billion liters", ("10 billons", "8.6 billion"),
     {"target_numeric_value": 10_000_000_000, "baseline_value": 8_600_000_000, "units": "liters"}),
    (21, 17_500_000, "percent increment", ("21% increment", "17.5 million"), {}),
    (35, 2.9, "billion eggs", ("3.5 billion", "2.9 billion"), {}),
    (3.5, 29, "billion eggs", ("3.5 billion", "2.9 billion"), {}),
    (3.5, 2.9, "billion eggs", ("3.5", "2.9"), {}),
])
def test_absolute_scale_normalization_requires_exact_source_quantities(target, baseline, units, cells, expected):
    candidate = SimpleNamespace(target_numeric_value=target, baseline_value=baseline, units=units)
    context = {"target": cells[0], "baseline": cells[1]}
    changes = comparable_table_values(candidate, context)
    assert changes == expected
    for field, value in changes.items():
        setattr(candidate, field, value)
    assert comparable_table_values(candidate, context) == {}
