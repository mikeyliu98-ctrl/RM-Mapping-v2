"""Reusing source OCR must preserve its provenance and exclude old model answers."""
from dataclasses import replace
import json
from pathlib import Path

import pytest

from pdf_content_benchmark.config import PreparationConfiguration
from pdf_content_benchmark.pdf_processing import prepare_pdf, build_input
from pdf_content_benchmark.storage import atomic_json, digest
from pdf_content_benchmark.validation import refresh_sentence_scope_source as refresh


@pytest.fixture
def source_evidence(tmp_path, pdf_bytes):
    source = tmp_path/"source"
    source.mkdir()
    (source/"source.pdf").write_bytes(pdf_bytes)
    config = PreparationConfiguration(content_rules_version=3, ocr=False, visual_ocr=False)
    pages, _ = prepare_pdf(source/"source.pdf", source, config)
    receipt = {"configuration":config.snapshot(), "model_api_calls":0, "code_unchanged_during_preparation":True,
        "source_pdf_sha256":digest(pdf_bytes), "duration_seconds":12.5,
        "document":{"pdf_sha256":digest(pdf_bytes), "total_pdf_pages":len(pages), "filename":"Fixture.pdf"},
        "prepared_page_hashes":{str(p["pdf_page_number"]):p["prepared_page_sha256"] for p in pages}}
    atomic_json(source/"preparation.finished.json", receipt)
    atomic_json(source/"run.json", {"models":[{"answer":"This model answer must never become source evidence"}]})
    return source, pages, config


def test_refresh_preserves_source_bytes_and_ocr_provenance_without_model_answers(source_evidence, tmp_path):
    source, pages, config = source_evidence
    before = {str(p.relative_to(source)):digest(p.read_bytes()) for p in source.rglob("*") if p.is_file()}
    target = tmp_path/"refreshed"
    receipt = refresh.refresh(target, source)
    assert receipt["model_api_calls"] == 0 and receipt["prior_evidence_generation_seconds"] == 12.5
    assert receipt["configuration"]["content_rules_version"] == 4
    assert not (target/"run.json").exists()
    diagnostics = json.loads((target/"pdf/diagnostics.json").read_text())
    assert all(p["content_rules_version"] == 4 for p in diagnostics["pages"])
    assert receipt["driver_sha256"] == digest(Path(refresh.__file__).read_bytes())
    assert before == {str(p.relative_to(source)):digest(p.read_bytes()) for p in source.rglob("*") if p.is_file()}
    for original in pages:
        number = original["pdf_page_number"]
        new = json.loads((target/"pdf/pages"/f"{number:05d}.json").read_text())
        assert new["native_text"] == original["native_text"] and new["ocr_text"] == original["ocr_text"]
        assert new["visual_coverage"] == original["visual_coverage"]
        assert new["source_evidence_reuse"]["original_prepared_page_sha256"] == original["prepared_page_sha256"]
        assert new["prepared_page_sha256"] == digest({k:v for k,v in new.items() if k != "prepared_page_sha256"})
        summary = next(p for p in diagnostics["pages"] if p["pdf_page_number"] == number)
        assert summary["prepared_page_sha256"] == new["prepared_page_sha256"]
        assert summary["picture_scope_candidates"] == new["picture_scope_candidates"]
        build_input(new, target, replace(config, content_rules_version=4))


def test_changed_source_pixels_are_rejected_before_new_folder_is_created(source_evidence, tmp_path):
    source, pages, _ = source_evidence
    image = source/pages[0]["source_images"][0]["ref"]
    image.write_bytes(b"corrupted pixels")
    target = tmp_path/"rejected"
    with pytest.raises(ValueError, match="Source image"):
        refresh.refresh(target, source)
    assert not target.exists()


def test_scope_refresh_rejects_source_receipts_with_model_answers(source_evidence, tmp_path):
    source, _, _ = source_evidence
    path = source/"preparation.finished.json"
    receipt = json.loads(path.read_text()); receipt["model_api_calls"] = 1
    atomic_json(path, receipt)
    with pytest.raises(ValueError, match="no model answers"):
        refresh.refresh(tmp_path/"rejected-model-source", source)
