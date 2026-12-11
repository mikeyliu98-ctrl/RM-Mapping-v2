"""Offline-only checks for an unintegrated positive crop-OCR proposal."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace

import pymupdf as fitz
import pytest

from pdf_content_benchmark.storage import atomic_json, digest
from pdf_content_benchmark.validation import model_ocr_gate as gate
from pdf_content_benchmark.validation import probe_compact_ocr as probe


def reading(text="1", readability="clear", **extra):
    return {"pdf_page_number": 1, "region_id": "VR0001", "text": text,
        "readability": readability, "notes": [], **extra}


@pytest.fixture
def source(tmp_path, monkeypatch):
    directory = tmp_path/"source"
    directory.mkdir()
    pdf_path = directory/"source.pdf"
    target = {"x0": 85., "y0": 58., "x1": 95., "y1": 72.}
    with fitz.open() as document:
        page = document.new_page(width=400, height=300)
        page.insert_text((50, 70), "Day", fontsize=10)
        page.insert_text((110, 70), "Saturday, 24 December 2022", fontsize=10)
        page.draw_rect(fitz.Rect(*target.values()))
        document.save(pdf_path)
        words = page.get_text("words")
        crop = page.get_pixmap(clip=fitz.Rect(*target.values()), alpha=False).tobytes("png")
    native_box = {"x0": min(w[0] for w in words), "y0": min(w[1] for w in words),
        "x1": max(w[2] for w in words), "y1": max(w[3] for w in words)}
    native_text = " ".join(w[4] for w in words)
    page = {"pdf_page_number": 1, "native_reliable": True, "native_text": native_text,
        "source_regions": [{"kind": "native_line", "region_id": "N00001", "text": native_text, "bbox": native_box}],
        "visual_coverage": {"regions": [{"region_id": "VR0001", "kind": "compact_vector_mark",
            "source_bbox": deepcopy(target), "bbox": deepcopy(target), "source_drawing_index": 0,
            "ref": "pdf/images/compact.png", "sha256": digest(crop)}]}}
    page["prepared_page_sha256"] = digest(page)
    atomic_json(directory/"pdf/pages/00001.json", page)
    (directory/"pdf/images").mkdir()
    (directory/"pdf/images/compact.png").write_bytes(crop)
    atomic_json(directory/"run.json", {"document": {"filename": "synthetic.pdf", "total_pdf_pages": 1,
        "pdf_sha256": digest(pdf_path.read_bytes())}})
    monkeypatch.setattr(probe, "_key", lambda: pytest.fail("No credentials may be loaded by offline tests"))
    return directory, page, pdf_path


def completed_probe(tmp_path, source, values=None, *, tight=False):
    source_directory, page, pdf_path = source
    directory = tmp_path/"probe"
    probe.prepare(directory, source_directory, pdf_page_number=1, tight_source_bbox=tight)
    values = values or [reading(), reading()]
    sent = []

    def fake_client(key, parameters):
        assert key == "offline-fixture"

        def create(**payload):
            sent.append(deepcopy(payload))
            raw = {"id": f"offline-response-{len(sent)}", "model": probe.MODEL, "status": "completed",
                "output_text": json.dumps(values[len(sent)-1]), "usage": None}
            return SimpleNamespace(**raw, model_dump=lambda **kwargs: raw)

        return SimpleNamespace(responses=SimpleNamespace(create=create), close=lambda: None)

    probe.extract(directory, api_key="offline-fixture", client_factory=fake_client, progress=lambda event: None)
    assert len(sent) == 2 and sent[0] == sent[1]
    return directory, gate.load_positive_probe(directory, page, pdf_path)


def table_page(first="Day 1", later="Day 1 Morning"):
    return {"pdf_page_number": 1, "blocks": [{"block_id": "table", "source_region_ids": ["N00001", "VR0001"],
        "bbox": {"x0": 0, "y0": 0, "x1": 400, "y1": 300}, "table": {"row_count": 2, "column_count": 2,
            "cells": [{"row": 0, "column": 0, "text": first},
                {"row": 0, "column": 1, "text": "Saturday, 24 December 2022"},
                {"row": 1, "column": 0, "text": later}]}}]}


def test_two_clear_exact_readings_load_bound_correlated_evidence_without_mutation(tmp_path, source):
    directory, evidence = completed_probe(tmp_path, source)
    prepared, pdf_path = source[1:]
    before = {str(p): digest(p.read_bytes()) for p in tmp_path.rglob("*") if p.is_file()}
    original = deepcopy(prepared)
    assert evidence["eligible_positive_evidence"] is True
    assert evidence["text"] == "1" and len(evidence["calls"]) == 2
    assert evidence["source_bbox"] == prepared["visual_coverage"]["regions"][0]["source_bbox"]
    assert evidence["native_context"]["tokens_before"] == ["Day"]
    assert evidence["native_context"]["tokens_after"] == ["Saturday", ",", "24", "December", "2022"]
    assert evidence["independent_ocr_engines"] == 1 and evidence["same_engine_replicates"] == 2
    assert evidence["human_reviewed"] is False and evidence["fidelity_certified"] is False
    assert evidence["crop_render_independently_reproduced"] is False
    assert prepared == original
    assert gate.load_positive_probe(directory, prepared, pdf_path) == evidence
    assert {str(p): digest(p.read_bytes()) for p in tmp_path.rglob("*") if p.is_file()} == before


@pytest.mark.parametrize("other", [reading(""), reading("", "no_text"), reading("1", "uncertain"),
    reading("1", notes=["Maybe a numeral"]), reading("I"), reading("1 "), reading("1", pdf_page_number=2)])
def test_blank_no_text_uncertain_notes_disagreement_or_wrong_page_never_qualify(tmp_path, source, other):
    _, evidence = completed_probe(tmp_path, source, [reading(), other])
    assert evidence["eligible_positive_evidence"] is False
    assert evidence["reasons"]
    assert evidence["human_reviewed"] is False


@pytest.mark.parametrize("asset", ["crop", "input", "schema", "instructions", "code", "plan", "budget", "attempt", "call", "source_pdf", "source_page", "crop_receipt", "original_crop"])
def test_missing_or_changed_original_provenance_never_qualifies(tmp_path, source, asset):
    directory, _ = completed_probe(tmp_path, source)
    plan = json.loads((directory/"probe-plan.json").read_text())
    paths = {"crop": directory/"source-crop.png", "input": directory/plan["input_file"],
        "schema": directory/"schema.json", "instructions": directory/"instructions.txt",
        "code": directory/"code"/next(iter(plan["code"]["files"])), "plan": directory/"probe-plan.json",
        "budget": directory/"request-budget.json", "attempt": directory/"attempts/independent-1.json",
        "call": next((directory/"calls").rglob("*.json")), "source_pdf": source[2], "source_page": source[0]/"pdf/pages/00001.json",
        "crop_receipt": directory/"crop-preparation.json", "original_crop": directory/"source-crop-original-padded.png"}
    paths[asset].write_bytes(paths[asset].read_bytes()+b"changed")
    assert gate.load_positive_probe(directory, source[1], source[2])["eligible_positive_evidence"] is False


def test_padded_crop_remains_ineligible_even_when_models_agree(tmp_path, source):
    prepared = source[1]
    prepared["visual_coverage"]["regions"][0]["bbox"]["x0"] -= 6
    prepared["prepared_page_sha256"] = digest({k:v for k,v in prepared.items() if k != "prepared_page_sha256"})
    atomic_json(source[0]/"pdf/pages/00001.json", prepared)
    _, evidence = completed_probe(tmp_path, source)
    assert not evidence["eligible_positive_evidence"]
    assert "tight target crop" in evidence["reasons"][0]


def test_tight_crop_is_reproduced_from_actual_measured_pdf_drawing(tmp_path, source):
    _, evidence = completed_probe(tmp_path, source, tight=True)
    assert evidence["eligible_positive_evidence"] is True
    assert evidence["crop_render_independently_reproduced"] is True


def test_native_context_binds_correct_table_row_without_inventing_cell_bbox(tmp_path, source):
    _, evidence = completed_probe(tmp_path, source)
    page = table_page()
    original = deepcopy((page, source[1], evidence))
    audit = gate.audit_positive_text_location(page, source[1], evidence)
    assert audit["eligible_text_supported_region_ids"] == ["VR0001"]
    assert audit["matches"] == [{"block_id": "table", "method": "measured_native_context_row", "row": 0,
        "columns": [0, 1], "native_region_id": "N00001", "cell_bbox": None}]
    assert audit["cell_bbox_inferred"] is False
    assert not audit["page_changed"] and not audit["acceptance_changed"] and not audit["active_source_guards_changed"]
    assert (page, source[1], evidence) == original


def test_unrelated_table_digit_with_broad_region_bbox_does_not_cover_target(tmp_path, source):
    _, evidence = completed_probe(tmp_path, source)
    audit = gate.audit_positive_text_location(table_page(first="Day"), source[1], evidence)
    assert audit["eligible_text_supported_region_ids"] == []
    assert "missing at its source context" in audit["reasons"][0]


def test_missing_native_reference_and_guessed_table_cell_bbox_never_bind(tmp_path, source):
    _, evidence = completed_probe(tmp_path, source)
    page = table_page()
    page["blocks"][0]["source_region_ids"] = ["VR0001"]
    page["blocks"][0]["table"]["cells"][0].update(text="1", bbox=deepcopy(evidence["source_bbox"]))
    assert gate.audit_positive_text_location(page, source[1], evidence)["eligible_text_supported_region_ids"] == []


def test_measured_exact_cell_bbox_can_bind_a_glyph_without_native_context(tmp_path, source):
    _, evidence = completed_probe(tmp_path, source)
    prepared = deepcopy(source[1])
    measured = {"x0": 80., "y0": 55., "x1": 100., "y1": 75.}
    prepared["table_hints"] = [{"cell_boxes": [measured]}]
    prepared["prepared_page_sha256"] = digest({k:v for k,v in prepared.items() if k != "prepared_page_sha256"})
    evidence["target_basis_prepared_page_sha256"] = prepared["prepared_page_sha256"]
    evidence["native_context"] = None
    page = table_page()
    page["blocks"][0]["source_region_ids"] = ["VR0001"]
    page["blocks"][0]["table"]["cells"][0].update(text="1", bbox=measured)
    audit = gate.audit_positive_text_location(page, prepared, evidence)
    assert audit["eligible_text_supported_region_ids"] == ["VR0001"]
    assert audit["matches"][0]["method"] == "measured_source_cell"


def test_duplicate_table_and_glyph_representations_remain_ambiguous(tmp_path, source):
    _, evidence = completed_probe(tmp_path, source)
    page = table_page()
    page["blocks"].append({"block_id": "extra", "source_region_ids": ["VR0001"], "text": "1"})
    audit = gate.audit_positive_text_location(page, source[1], evidence)
    assert audit["eligible_text_supported_region_ids"] == []
    assert "Multiple output representations" in audit["reasons"][0]


def test_changed_target_preparation_requires_explicit_rebinding_through_same_source(tmp_path, source):
    directory, evidence = completed_probe(tmp_path, source)
    prepared = deepcopy(source[1])
    prepared["new_diagnostic_version"] = "new measured preparation"
    prepared["prepared_page_sha256"] = digest({k:v for k,v in prepared.items() if k != "prepared_page_sha256"})
    assert not gate.audit_positive_text_location(table_page(), prepared, evidence)["eligible_text_supported_region_ids"]
    rebound = gate.load_positive_probe(directory, prepared, source[2])
    assert rebound["eligible_positive_evidence"] and rebound["preparation_rebound"]
    assert rebound["source_prepared_page_sha256"] != rebound["target_basis_prepared_page_sha256"]
    assert gate.audit_positive_text_location(table_page(), prepared, rebound)["eligible_text_supported_region_ids"] == ["VR0001"]


def test_duplicate_native_context_does_not_guess_source_occurrence(source):
    prepared = deepcopy(source[1])
    duplicate = deepcopy(prepared["source_regions"][0])
    duplicate.update(region_id="N00002", bbox={"x0": 50., "y0": 160., "x1": 300., "y1": 175.})
    prepared["source_regions"].append(duplicate)
    assert gate.derive_native_context(prepared, "VR0001", source[2]) is None


def test_unhashed_target_metadata_change_does_not_credit_an_invented_cell_box(tmp_path, source):
    _, evidence = completed_probe(tmp_path, source)
    prepared = deepcopy(source[1])
    prepared["table_hints"] = [{"cell_boxes": [evidence["source_bbox"]]}]
    assert not gate.audit_positive_text_location(table_page(), prepared, evidence)["eligible_text_supported_region_ids"]


def test_saved_p40_context_is_measured_and_does_not_confuse_later_day_one():
    source = Path(__file__).resolve().parents[1]/"outputs/2026-10-20_12-00-24_gpt-6-luna_rules-v2-pilot"
    if not source.exists():
        pytest.skip("Local immutable source fixture is unavailable")
    prepared = json.loads((source/"pdf/pages/00040.json").read_text())
    context = gate.derive_native_context(prepared, "VR0001", source/"source.pdf")
    assert context["native_region_id"] == "N00004" and context["tokens_before"] == ["Day"]
    assert context["tokens_after"] == ["Saturday", ",", "24", "December", "2022"]
    assert context["table_cell_bbox_inferred"] is False
