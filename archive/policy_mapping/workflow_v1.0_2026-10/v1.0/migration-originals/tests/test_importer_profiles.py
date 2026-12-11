from copy import deepcopy
import json
from pathlib import Path

import pytest

from document_processing.readers import DocumentUnit
from model_extraction_benchmark.storage import atomic_json, digest
from pdf_content_benchmark.handoff import save_handoff
from policy_mapping_workflow.importer import discover_sources, import_documents
from policy_mapping_workflow.profiles import DEFAULT_PROFILE, available_profiles, freeze_profile, load_profile


ROOT = Path(__file__).resolve().parents[2]


def block(identity, text, number=1, order=0, table=None):
    return {"block_id": identity, "pdf_page_number": number, "block_type": "table" if table else "paragraph",
            "reading_order": order, "text": text, "heading_level": None, "list_items": [], "bbox": None,
            "source_region_ids": [f"{identity}-native"], "extraction_method": "mixed",
            "uncertainty_notes": [], "source_image_ref": None, "visual_extraction_notes": None,
            "estimated_chart_values": [], "table": table}


def page(number, text):
    return {"schema_version": "pdf-content-v1", "pdf_page_number": number,
            "printed_page_label": str(number-10) if number > 10 else "iv", "status": "complete",
            "blocks": [block(f"B{number}", text, number)], "uncertainty_notes": []}


def document(pages=None, total=1, pdf_bytes=b"original PDF fixture"):
    return {"schema_version": "pdf-content-v1", "document_id": "PDF-fixture", "filename": "Official Plan.pdf",
            "pdf_sha256": digest(pdf_bytes), "total_pdf_pages": total,
            "bbox_coordinate_system": "PDF points", "pages": pages or [page(1, "Original wording 17.7 and 177.")]}


def write_source(directory, content, handoff=True):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "assembled.json"
    atomic_json(path, content)
    if handoff:
        save_handoff(content, {"1": {"ready": False, "warnings": ["Numeric discrepancy: 177 versus 17.7"]}}, directory)
    return path


def test_import_uses_full_pages_not_transport_chunks_and_preserves_numbers(tmp_path):
    content = document()
    content["pages"][0]["blocks"] = [block("B1", "First full sentence. "*1200),
                                      block("B2", "Numeric conflict: 177 in table; native text 17.7.", order=1)]
    source = write_source(tmp_path / "source", content)
    assert len(json.loads((source.parent / "agent-input.json").read_text())["chunks"]) == 2
    imported = import_documents([source.parent / "agent-input.json"], tmp_path / "frozen")
    doc = imported["documents"][0]
    assert len(doc["units"]) == 1
    unit = DocumentUnit(**doc["units"][0])
    assert unit.page_number == 1 and unit.unit_id == "D001-P00001"
    assert unit.locator == "PDF p. 1; printed p. iv"
    assert "177" in unit.text and "17.7" in unit.text
    assert any("Numeric discrepancy" in w for w in doc["warnings"])
    assert json.loads(Path(doc["content_path"]).read_text()) == content
    assert doc["zero_omissions_certified"] is False


def test_import_rejects_two_extraction_variants_of_same_pdf_before_writing(tmp_path):
    first = write_source(tmp_path / "openai", document())
    second_content = document()
    second_content["pages"][0]["blocks"][0]["text"] = "A different Claude rendering."
    second = write_source(tmp_path / "claude", second_content)
    with pytest.raises(ValueError, match="same original PDF SHA-256"):
        import_documents([first, second], tmp_path / "frozen")
    assert not (tmp_path / "frozen").exists()


def test_missing_and_unresolved_pages_are_retained_as_partial_inventory(tmp_path):
    first = page(1, "Available first page.")
    first["status"] = "partial"
    first["uncertainty_notes"] = ["Uncertain footer remains."]
    source = write_source(tmp_path / "source", document([first, page(3, "Third page.")], total=3), False)
    result = import_documents([source], tmp_path / "frozen")
    doc = result["documents"][0]
    assert result["partial"] and doc["status"] == "partial"
    assert [u["page_number"] for u in doc["units"]] == [1, 2, 3]
    assert doc["units"][1]["text"] == "" and doc["units"][1]["unreadable"]
    assert doc["missing_page_numbers"] == [2]
    frozen = json.loads(Path(doc["content_path"]).read_text())
    assert frozen["pages"][1]["status"] == "failed"
    assert any("Uncertain footer" in w for w in doc["warnings"])


def test_table_cell_positions_spans_and_header_provenance_survive(tmp_path):
    def cell(row, col, text, **more):
        return {"row": row, "column": col, "text": text, "row_span": 1, "column_span": 1,
                "is_header": row == 0, "bbox": None, "uncertainty_notes": [], **more}
    table = {"row_count": 3, "column_count": 2, "uncertainty_notes": ["Column label uncertain"],
             "cells": [cell(0, 0, "Indicator"), cell(0, 1, "2030"),
                       cell(1, 0, "Coverage", row_span=2), cell(1, 1, "17.7"), cell(2, 1, "177")]}
    content = document()
    content["pages"][0]["blocks"] = [block("T1", "Target framework", table=table)]
    result = import_documents([write_source(tmp_path / "source", content)], tmp_path / "frozen")
    doc = result["documents"][0]
    units = doc["units"]
    assert "Coverage | 17.7" in units[0]["text"]
    assert json.loads(units[0]["metadata"]["tables"])[0]["cells"] == table["cells"]
    provenance = json.loads(Path(doc["provenance_path"]).read_text())
    cells = provenance["pages"][0]["blocks"][0]["table_cells"]
    assert cells[2]["cell_ref"] == "T1:R1C0" and cells[2]["row_span"] == 2
    assert cells[1]["is_header"]
    assert any("Column label uncertain" in w for w in doc["warnings"])


def test_handoff_hash_and_omission_tampering_are_rejected(tmp_path):
    source = write_source(tmp_path / "source", document())
    original = json.loads(source.read_text())
    changed = deepcopy(original)
    changed["pages"][0]["blocks"][0]["text"] = "Changed without updating source binding."
    atomic_json(source, changed)
    with pytest.raises(ValueError, match="recorded handoff SHA-256"):
        import_documents([source], tmp_path / "frozen")
    atomic_json(source, original)
    handoff = json.loads((source.parent / "agent-input.json").read_text())
    handoff["chunks"] = []
    atomic_json(source.parent / "agent-input.json", handoff)
    with pytest.raises(ValueError, match="omitted"):
        import_documents([source], tmp_path / "frozen")


def test_source_pdf_hash_is_verified_and_assets_frozen(tmp_path):
    pdf_bytes = b"original PDF fixture"
    source = write_source(tmp_path / "source", document(pdf_bytes=pdf_bytes))
    (source.parent / "source.pdf").write_bytes(b"wrong PDF")
    with pytest.raises(ValueError, match="saved source PDF"):
        import_documents([source], tmp_path / "bad")
    assert not (tmp_path / "bad").exists()
    (source.parent / "source.pdf").write_bytes(pdf_bytes)
    result = import_documents([source], tmp_path / "good")
    doc = result["documents"][0]
    assert Path(doc["source_pdf_path"]).read_bytes() == pdf_bytes
    (source.parent / "source.pdf").write_bytes(b"later edited")
    assert Path(doc["source_pdf_path"]).read_bytes() == pdf_bytes


def test_image_assets_stay_inside_frozen_source_and_cannot_copy_run_credentials(tmp_path):
    content = document()
    content["pages"][0]["blocks"][0]["source_image_ref"] = "pdf/images/page-00001.png"
    source = write_source(tmp_path / "source", content)
    image = source.parent / "pdf/images/page-00001.png"
    image.parent.mkdir(parents=True)
    image.write_bytes(b"image fixture")
    result = import_documents([source], tmp_path / "frozen")
    doc = result["documents"][0]
    frozen = Path(doc["units"][0]["image_path"])
    assert frozen.is_relative_to(tmp_path / "frozen")
    assert frozen.read_bytes() == b"image fixture"
    image.unlink()
    assert frozen.read_bytes() == b"image fixture"
    content["pages"][0]["blocks"][0]["source_image_ref"] = "run.json"
    malicious = write_source(tmp_path / "malicious", content)
    atomic_json(malicious.parent / "run.json", {"api_key": "sk-do-not-import-this"})
    with pytest.raises(ValueError, match="image file"):
        import_documents([malicious], tmp_path / "rejected")


def test_discovery_lists_provider_variants_without_copied_reproduction_sources(tmp_path):
    for provider, model in (("openai", "gpt-6-luna"), ("claude", "claude-haiku-5-5")):
        directory = tmp_path / "batches" / f"batch-{provider}" / "documents" / "D0001" / "run"
        write_source(directory, document())
        atomic_json(directory / "run.json", {"requested_models": [{"model_id": model, "provider": provider}],
                                             "timestamp": "2026-10-23T10:00:00Z", "api_key": "sk-not-copy-this-secret"})
    write_source(tmp_path / "run" / "reproduction-code" / "nested", document())
    rows = discover_sources(tmp_path)
    assert len(rows) == 2
    assert {row["provider"] for row in rows} == {"openai", "claude"}
    assert all(row["pdf_sha256"] and row["pages"] == 1 for row in rows)
    result = import_documents([Path(rows[0]["path"])], tmp_path / "frozen")
    assert "sk-not-copy-this-secret" not in (tmp_path / "frozen" / "imported.json").read_text()
    assert "api_key" not in result["documents"][0]


def test_default_profile_exactly_preserves_production_text_without_mutation(tmp_path):
    profile = freeze_profile(DEFAULT_PROFILE, tmp_path / "profile")
    assert profile["rules_version"] == "2.6" and profile["methodology_version"] == "2.1"
    assert profile["instructions"]["action_extraction"] == (ROOT / "prompts/rules/agent_1_action_extraction_v2.6.txt").read_text()
    assert profile["methodology_is_agent_prompt"] is False
    assert len(profile["roadmap"]) == 129
    saved = json.loads((tmp_path / "profile/profile.json").read_text())
    assert saved["sha256"] == profile["sha256"]
    for path, expected in profile["files"].items():
        assert digest((tmp_path / "profile/sources" / path).read_bytes()) == expected
    with pytest.raises(FileExistsError):
        freeze_profile(DEFAULT_PROFILE, tmp_path / "profile")


def test_updated_profile_uses_docx_body_order_and_explicit_versions(tmp_path):
    profile = freeze_profile("audited_v2_7", tmp_path / "profile")
    assert profile["rules_version"] == "2.7" and profile["methodology_version"] == "2.2"
    text = profile["instructions"]["action_extraction"]
    assert "System audit logging and traceability" in text
    assert "[TABLE]" in text
    assert text.index("Approved domains") < text.index("Mandatory 100% page-coverage gate")
    assert profile["instructions"]["omission_audit"] == profile["instructions"]["adversarial_validation"]
    assert load_profile("v2.6")["sha256"] == load_profile()["sha256"]
    assert sum(p["default"] for p in available_profiles()) == 1
    with pytest.raises(ValueError, match="Unknown"):
        load_profile("newest-rules")
