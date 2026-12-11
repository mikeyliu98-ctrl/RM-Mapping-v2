"""Measured-source order regressions, including the immutable accepted page 13."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path

import pytest

from pdf_content_benchmark.reading_order import audit_reading_order, split_cross_column_blocks
from pdf_content_benchmark.schemas import PageExtraction
from .conftest import block, page


def line(identity, text, column, y, *, x=None, width=200, size=10, kind="native_line"):
    x = (40 if column == 0 else 330) if x is None else x
    return {"region_id": identity, "kind": kind, "text": text,
        "bbox": {"x0": x, "y0": y, "x1": x+width, "y1": y+size},
        "font_size": size, "role": "body", "band": 0, "column": column}


def preparation(lines, **kw):
    return {"pdf_page_number": 1, "native_reliable": True, "source_regions": lines,
        "width_points": 600, "height_points": 800, "source_images": [], "table_detection_candidates": [],
        "layout": {"version": "content-bands-v3", "multi_column": True, "gutter_x": 300,
            "left_column_start": 40, "right_column_start": 330}, **kw}


def content(parts):
    blocks = [block(text, block_id=f"B{i}", reading_order=i, source_region_ids=list(ids))
        for i, (text, ids) in enumerate(parts)]
    return page(blocks=blocks)


def test_unique_lines_enforce_left_column_before_right_despite_y_positions():
    prep = preparation([line("L1", "Left upper source sentence.", 0, 100),
        line("L2", "Left lower source sentence.", 0, 650), line("R1", "Right upper source sentence.", 1, 100)])
    bad = content([("Left upper source sentence.", []), ("Right upper source sentence.", []),
        ("Left lower source sentence.", [])])
    audit = audit_reading_order(bad, prep)
    assert audit["flags"] == ["column_order_disagreement"]
    assert audit["issues"][0]["earlier_source_after_later"]["region_id"] == "L2"
    good, ledger = split_cross_column_blocks(bad, prep)
    assert [b["text"] for b in good["blocks"]] == ["Left upper source sentence.", "Left lower source sentence.", "Right upper source sentence."]
    assert ledger["reordered_blocks"] and ledger["audit_after"]["flags"] == []


def test_same_column_bottom_before_top_is_detected():
    prep = preparation([line("L1", "Upper independent source sentence.", 0, 150),
        line("L2", "Lower independent source sentence.", 0, 250)])
    result = audit_reading_order(content([("Lower independent source sentence.", []),
        ("Upper independent source sentence.", [])]), prep)
    assert result["issues"][0]["kind"] == "within_column_source_sequence"


def test_repeated_callout_has_its_own_occurrence_and_cannot_hide_unread_left_prose():
    prep = preparation([line("L1", "Repeated workshop wording here.", 0, 120),
        line("L2", "Unread left column body.", 0, 350), line("R1", "Repeated workshop wording here.", 1, 120),
        line("R2", "Right column continuation here.", 1, 450)])
    bad = content([("Repeated workshop wording here.", ["L1"]), ("Repeated workshop wording here.", ["R1"]),
        ("Unread left column body. Right column continuation here.", ["L2", "R2"])])
    result = audit_reading_order(bad, prep)
    assert result["matched_source_line_occurrences"] == 4
    repeated = [r for r in result["matched_lines"] if "Repeated" in r["text"]]
    assert repeated[0]["output_token_span"] != repeated[1]["output_token_span"]
    assert result["issues"][0]["earlier_source_after_later"]["region_id"] == "L2"
    corrected, ledger = split_cross_column_blocks(bad, prep)
    assert len(ledger["splits"]) == 1 and ledger["audit_after"]["flags"] == []
    assert [b["source_region_ids"] for b in corrected["blocks"]] == [["L1"], ["L2"], ["R1"], ["R2"]]


def test_identical_source_occurrences_without_disambiguation_remain_unresolved():
    prep = preparation([line("L1", "Exact repeated source sentence.", 0, 120),
        line("R1", "Exact repeated source sentence.", 1, 120)])
    extracted = content([("Exact repeated source sentence.", []), ("Exact repeated source sentence.", [])])
    result = audit_reading_order(extracted, prep)
    assert result["matched_source_line_occurrences"] == 0
    assert len(result["unresolved_source_lines"]) == 2
    out, ledger = split_cross_column_blocks(extracted, prep)
    assert out == extracted and not ledger["transformed"]


def test_one_output_occurrence_cannot_satisfy_two_different_source_locations():
    prep = preparation([line("L1", "Exact repeated source sentence.", 0, 120),
        line("R1", "Exact repeated source sentence.", 1, 120)])
    result = audit_reading_order(content([("Exact repeated source sentence.", ["L1", "R1"])]), prep)
    assert result["matched_source_line_occurrences"] == 0
    assert result["flags"] == ["reading_order_alignment_incomplete"]
    assert len(result["unresolved_source_lines"]) == 2


@pytest.mark.parametrize("changed", ["Case sensitivity matters.", "case sensitivity matters!", "case sensitivity 42 matters."])
def test_wording_case_punctuation_and_numbers_are_not_normalized_away(changed):
    prep = preparation([line("L1", "case sensitivity matters.", 0, 150)])
    out, ledger = split_cross_column_blocks(content([(changed, ["L1"])]), prep)
    assert out["blocks"][0]["text"] == changed
    assert ledger["audit_before"]["flags"] == ["reading_order_alignment_incomplete"]
    assert not ledger["transformed"]


def test_split_preserves_every_original_character_and_uses_measured_boxes():
    prep = preparation([line("L1", "Left text ends here.", 0, 550), line("R1", "Right text begins here.", 1, 150)])
    original = "  Left text ends here. \n\t Right text begins here.  "
    extracted = content([(original, ["L1", "R1"])])
    extracted["blocks"][0]["bbox"] = {"x0": 0, "y0": 0, "x1": 600, "y1": 800}
    out, ledger = split_cross_column_blocks(extracted, prep)
    assert len(ledger["splits"]) == 1
    parts = ledger["splits"][0]["parts"]
    assert "".join(next(b["text"] for b in out["blocks"] if b["block_id"] == p["block_id"]) for p in parts) == original
    for part, source in zip(parts, prep["source_regions"]):
        assert part["bbox"] == source["bbox"]
        a, b = part["character_range"]
        assert next(x["text"] for x in out["blocks"] if x["block_id"] == part["block_id"]) == original[a:b]
    assert ledger["text_slices_preserved_exactly"] and not ledger["raw_response_changed"]


def test_unmatched_word_in_cross_column_paragraph_prevents_split_and_reorder():
    prep = preparation([line("L1", "Left text ends here.", 0, 550), line("R1", "Right text begins here.", 1, 150)])
    extracted = content([("Left text ends here. INVENTED Right text begins here.", ["L1", "R1"])])
    out, ledger = split_cross_column_blocks(extracted, prep)
    assert out == extracted and not ledger["transformed"]
    assert ledger["issues"][0]["reason"] == "cross_column_text_not_completely_and_unambiguously_aligned"


def test_interleaved_same_column_paragraph_cannot_be_reordered_as_one_unit():
    prep = preparation([line("L1", "First native source sentence.", 0, 150), line("L2", "Second native source sentence.", 0, 250),
        line("L3", "Third native source sentence.", 0, 350)])
    extracted = content([("First native source sentence. Third native source sentence.", ["L1", "L3"]),
        ("Second native source sentence.", ["L2"])])
    out, ledger = split_cross_column_blocks(extracted, prep)
    assert out == extracted and not ledger["transformed"]
    assert {r["reason"] for r in ledger["issues"]} == {"source_intervals_interleave_for_reorder"}


def test_wide_heading_separates_column_bands():
    lines = [line("L1", "Earlier left body sentence.", 0, 120), line("R1", "Earlier right body sentence.", 1, 120),
        line("H", "A measured spanning heading.", 0, 300, width=510, size=22),
        line("L2", "Later left body sentence.", 0, 500), line("R2", "Later right body sentence.", 1, 500)]
    parts = [(r["text"], [r["region_id"]]) for r in lines]
    result = audit_reading_order(content(parts), preparation(lines))
    assert result["flags"] == []
    bad = audit_reading_order(content(parts[:1]+parts[2:3]+parts[1:2]+parts[3:]), preparation(lines))
    assert any(r["kind"] == "between_source_bands" for r in bad["issues"])


def test_trusted_spanning_table_does_not_impose_glyph_order_on_logical_cells():
    lines = [line("L1", "Earlier left body sentence.", 0, 120), line("R1", "Earlier right body sentence.", 1, 120),
        line("T1", "Row one left cell", 0, 310), line("T2", "Row one right cell", 1, 305),
        line("T3", "Row two left cell", 0, 340), line("T4", "Row two right cell", 1, 335),
        line("L2", "Later left body sentence.", 0, 500), line("R2", "Later right body sentence.", 1, 500)]
    table = line("T", "", 0, 280, width=520, size=100, kind="native_table")
    parts = [(r["text"], [r["region_id"]]) for r in lines]
    result = audit_reading_order(content(parts), preparation(lines+[table]))
    assert result["flags"] == []


def test_composite_figure_preserves_internal_order_while_enforcing_its_band():
    lines = [line("L", "Body preceding composite source.", 0, 120),
        line("Q1", "Left attribution below portrait.", 0, 360),
        line("Q2", "Right quotation above attribution.", 1, 320),
        line("R", "Body following composite source.", 1, 600)]
    view = {"kind": "detail_crop", "reason": "figure_or_logo", "ref": "composite.png",
        "bbox": {"x0": 0, "y0": 280, "x1": 600, "y1": 420}}
    prep = preparation(lines, source_images=[view])
    extracted = content([(lines[0]["text"], ["L"]), (lines[1]["text"], ["Q1"]),
        (lines[2]["text"], ["Q2"]), (lines[3]["text"], ["R"])])
    assert audit_reading_order(extracted, prep)["flags"] == []
    out, ledger = split_cross_column_blocks(extracted, prep)
    assert out == extracted and ledger["reordered_blocks"] == []
    wrong = content([(lines[0]["text"], ["L"]), (lines[3]["text"], ["R"]),
        (lines[1]["text"], ["Q1"]), (lines[2]["text"], ["Q2"])])
    assert audit_reading_order(wrong, prep)["issues"][0]["kind"] == "between_source_bands"


def test_measured_numeric_row_endings_are_not_independent_prose_columns():
    lines, parts = [], []
    for i in range(3):
        left = line(f"L{i}", f"Source heading number {i}", 0, 150+i*40)
        right = line(f"R{i}", str(12+i), 1, 150+i*40, width=15)
        lines.extend([left, right])
        parts.append((left["text"]+" "+right["text"], [left["region_id"], right["region_id"]]))
    extracted = content(parts)
    audit = audit_reading_order(extracted, preparation(lines))
    assert audit["flags"] == ["reading_order_structure_unresolved"]
    out, ledger = split_cross_column_blocks(extracted, preparation(lines))
    assert out == extracted and not ledger["transformed"]


def test_header_and_page_label_have_no_required_order_within_header_band():
    left = line("H", "Running source header text.", 0, 40)
    right = line("P", "17", 1, 36, width=10)
    prep = preparation([left, right, line("B", "The actual body begins here.", 0, 150)])
    extracted = content([(left["text"], ["H"]), (right["text"], ["P"]), ("The actual body begins here.", ["B"])])
    assert audit_reading_order(extracted, prep)["flags"] == []
    assert split_cross_column_blocks(extracted, prep)[0] == extracted


def test_split_does_not_invent_wording_for_a_printing_ligature():
    prep = preparation([line("L1", "The ﬁrst native line.", 0, 550), line("R1", "The second native line.", 1, 150)])
    extracted = content([("The first native line. The second native line.", ["L1", "R1"])])
    out, ledger = split_cross_column_blocks(extracted, prep)
    assert len(ledger["splits"]) == 1
    assert "".join(b["text"] for b in out["blocks"]) == extracted["blocks"][0]["text"]
    assert "ﬁ" not in out["blocks"][0]["text"]


def test_source_supported_empty_photo_occupies_reading_position():
    lines = [line("L", "Left column not finished.", 0, 550), line("R", "Right body below photo.", 1, 450),
        line("I", "", 1, 150, size=200, kind="embedded_image")]
    extracted = content([("", ["I"]), (lines[0]["text"], ["L"]), (lines[1]["text"], ["R"])])
    extracted["blocks"][0]["block_type"] = "image"
    audit = audit_reading_order(extracted, preparation(lines))
    assert audit["issues"][0]["kind"] == "within_column_band"
    assert audit["issues"][0]["later_source_before_earlier"]["region_id"] == "I"
    # The splitter does not guess how to reorder a block without native text.
    out, ledger = split_cross_column_blocks(extracted, preparation(lines))
    assert out == extracted and not ledger["transformed"]


def test_margin_starting_portrait_belongs_to_its_measured_composite_panel():
    lines = [line("Q", "Quotation accompanying this measured portrait.", 0, 100),
        line("I", "", 1, 30, size=260, kind="embedded_image"),
        line("L", "Left body after quote panel.", 0, 450), line("R", "Right body after quote panel.", 1, 450)]
    view = {"kind": "detail_crop", "reason": "figure_or_logo", "ref": "portrait-panel.png",
        "bbox": {"x0": 0, "y0": 0, "x1": 600, "y1": 350}}
    extracted = content([(lines[0]["text"], ["Q"]), ("", ["I"]), (lines[2]["text"], ["L"]), (lines[3]["text"], ["R"])])
    extracted["blocks"][1]["block_type"] = "image"
    audit = audit_reading_order(extracted, preparation(lines, source_images=[view]))
    assert audit["flags"] == []


def test_split_ids_do_not_collide_and_reapplying_is_idempotent():
    lines = [line("L", "Left measured native sentence.", 0, 550), line("R", "Right measured native sentence.", 1, 150),
        line("R2", "Another right native sentence.", 1, 200)]
    extracted = content([("Left measured native sentence. Right measured native sentence.", ["L", "R"]),
        ("Another right native sentence.", ["R2"])])
    extracted["blocks"][1]["block_id"] = "B0::flow-1"
    out, ledger = split_cross_column_blocks(extracted, preparation(lines))
    assert len({b["block_id"] for b in out["blocks"]}) == 3
    assert out["blocks"][0]["block_id"] == "B0::flow-1-derived"
    assert split_cross_column_blocks(out, preparation(lines))[0] == out
    assert split_cross_column_blocks(out, preparation(lines))[1]["transformed"] is False


def test_uncertain_table_candidate_cannot_hide_column_inversion():
    lines = [line("L1", "Unread lower left prose.", 0, 340), line("R1", "Premature upper right prose.", 1, 310)]
    table = line("T", "", 0, 280, width=520, size=100, kind="native_table")
    prep = preparation(lines+[table], table_detection_candidates=[{"table_id": "T", "bbox": table["bbox"], "structure_supplied": False}])
    audit = audit_reading_order(content([(lines[1]["text"], ["R1"]), (lines[0]["text"], ["L1"])]), prep)
    assert "column_order_disagreement" in audit["flags"]


def test_failed_or_partial_status_and_uncertainty_are_never_promoted():
    prep = preparation([line("L1", "Visible left source text.", 0, 550), line("R1", "Visible right source text.", 1, 150)])
    extracted = content([("Visible left source text. Visible right source text.", ["L1", "R1"])])
    extracted.update(status="partial", uncertainty_notes=["Other source words remain unreadable."])
    out, ledger = split_cross_column_blocks(extracted, prep)
    assert out["status"] == "partial" and out["uncertainty_notes"] == extracted["uncertainty_notes"]
    assert ledger["acceptance_changed"] is False


def test_no_guessed_geometry_for_missing_native_box():
    source = line("L1", "Unpositioned readable source sentence.", 0, 150)
    source["bbox"] = None
    result = audit_reading_order(content([(source["text"], ["L1"])]), preparation([source]))
    assert result["unpositioned_source_region_ids"] == ["L1"]
    assert result["flags"] == ["reading_order_alignment_incomplete"]


def test_different_page_evidence_is_rejected():
    prep = preparation([])
    prep["pdf_page_number"] = 2
    with pytest.raises(ValueError, match="different PDF page"):
        audit_reading_order(content([]), prep)


def test_blank_page_is_not_a_fidelity_certificate():
    result = audit_reading_order(content([]), preparation([]))
    assert result["flags"] == [] and result["expected_source_line_occurrences"] == 0
    assert result["fidelity_certified"] is False


def test_immutable_saved_accepted_page13_replay_detects_and_repairs_column_boundary():
    saved = Path(__file__).resolve().parents[1]/"outputs/2026-10-20_10-19-04_gpt-6-luna"
    workflow_file, prepared_file = saved/"workflow.json", saved/"pdf/pages/00013.json"
    if not workflow_file.exists():
        pytest.skip("Local immutable source replay fixture is unavailable")
    hashes = [hashlib.sha256(p.read_bytes()).hexdigest() for p in (workflow_file, prepared_file)]
    workflow = json.loads(workflow_file.read_text())
    extracted = next(p for p in workflow["assembly"]["document"]["pages"] if p["pdf_page_number"] == 13)
    prepared = json.loads(prepared_file.read_text())
    originals = deepcopy((extracted, prepared))
    assert workflow["selections"]["13"]["accepted"] is True
    audit = audit_reading_order(extracted, prepared)
    assert audit["matched_source_line_occurrences"] == audit["expected_source_line_occurrences"] == 72
    assert audit["flags"] == ["column_order_disagreement"]
    issue = audit["issues"][0]
    assert issue["earlier_source_after_later"]["region_id"] == "N00038"
    assert issue["later_source_before_earlier"]["region_id"] == "N00060"
    corrected, ledger = split_cross_column_blocks(extracted, prepared)
    PageExtraction.model_validate(corrected)
    assert ledger["splits"][0]["original_block_id"] == "P00013-p13-b6"
    assert len(ledger["splits"][0]["parts"]) == 2
    identifiers = [b["block_id"] for b in corrected["blocks"]]
    assert identifiers.index("P00013-p13-b5") < identifiers.index("P00013-p13-b6::flow-1") < identifiers.index("P00013-p13-b4") < identifiers.index("P00013-p13-b6::flow-2")
    parts = ledger["splits"][0]["parts"]
    assert "".join(next(b["text"] for b in corrected["blocks"] if b["block_id"] == p["block_id"]) for p in parts) == extracted["blocks"][6]["text"]
    assert ledger["audit_after"]["flags"] == []
    assert len(ledger["reordered_blocks"]) == 3
    assert (extracted, prepared) == originals
    assert hashes == [hashlib.sha256(p.read_bytes()).hexdigest() for p in (workflow_file, prepared_file)]
