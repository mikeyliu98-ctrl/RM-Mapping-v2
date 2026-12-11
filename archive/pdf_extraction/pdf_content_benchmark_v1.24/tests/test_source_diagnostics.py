"""Source-shaped offline regressions for typography, layout bands and uncertainty."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path

import pymupdf as fitz
import pytest

from pdf_content_benchmark.audit import audit_page
from pdf_content_benchmark.layout import derived_layout, ordered_lines
from pdf_content_benchmark.uncertainty import classify_notes, page_uncertainty, substantive_uncertainty_notes
from .conftest import block, page


def region(rid, text, x, y, width=200, size=10, column=None, kind="native_line"):
    return {"region_id": rid, "text": text, "bbox": {"x0": x, "y0": y, "x1": x+width, "y1": y+size},
        "font_size": size, "kind": kind, "role": "body", "band": 0, "column": column}


def prepared(regions, **kw):
    return {"pdf_page_number": 1, "native_reliable": True,
        "native_text": "\n".join(r["text"] for r in regions if r["kind"] == "native_line"),
        "source_regions": regions, "source_images": [], "table_detection_candidates": [],
        "width_points": 600, "height_points": 800, "layout": {"version": "content-columns-v2",
            "multi_column": False, "gutter_x": None}, **kw}


def columns(regions, views=()):
    return prepared(regions, source_images=list(views), layout={"version": "content-columns-v2",
        "multi_column": True, "gutter_x": 300, "left_column_start": 40, "right_column_start": 330})


@pytest.mark.parametrize("note", [
    "This paragraph continues in the next body-text block after the orange callout.",
    "Continuation of the preceding paragraph.",
    "This paragraph continues in the next body-text block after the blue pull-quote.",
    "The list item continues beyond the bottom of this page.",
    "The final list item continues beyond the bottom of the page; only the visible wording through “intensive” is transcribed.",
    "The final visible body sentence ends at “livestock” at the bottom of the page; its continuation is not present on this page.",
    "The discussion paragraph continues beyond the bottom edge of the supplied page; its continuation is not visible.",
    "The paragraph continues beyond the bottom of the page; only the visible text is transcribed.",
    "The final paragraph continues beyond the bottom of the page; the visible text ends with “appreciates”.",
    "The paragraph continues on the following page.",
    "The paragraph continues from the preceding page.",
])
def test_clearly_structural_notes_are_classified_without_rewriting(note):
    assert classify_notes([note]) == {"continuation_annotations": [note], "substantive_uncertainty_notes": []}


@pytest.mark.parametrize("note", [
    "This paragraph continues in the next body-text block after the orange callout. Some words are missing.",
    "Continuation of the preceding paragraph; an unreadable number is omitted.",
    "The paragraph continues on the following page. Its last word is uncertain.",
    "The paragraph continues beyond the bottom of the page; only the visible text is transcribed. The image badge is unreadable.",
    "The paragraph is cropped and continues elsewhere.",
    "The sentence may continue; words cannot be read.",
    "Continues normally, but punctuation is incomplete.",
    "The table continues on the following page.",
    "Unknown extraction issue.",
])
def test_unknown_or_mixed_uncertainty_is_not_silently_suppressed(note):
    assert substantive_uncertainty_notes([note]) == [note]


def test_uncertainty_scopes_and_page_status_are_preserved():
    p = page(status="partial", uncertainty_notes=["The paragraph continues on the following page."])
    p["blocks"][0]["uncertainty_notes"] = ["Some image text is unreadable."]
    original = deepcopy(p)
    result = page_uncertainty(p)
    assert result["continuation_annotations"][0]["scope"] == "page"
    assert result["substantive_uncertainty_notes"][0]["scope"] == "block"
    assert p == original and p["status"] == "partial"


def test_ligature_artifacts_are_only_comparison_equivalence():
    prep = prepared([region("N1", "The ramiﬁ cations are diﬀ erent.", 40, 100)])
    extracted = page("The ramifications are different.")
    originals = deepcopy((prep, extracted))
    audit = audit_page(extracted, prep)
    assert not audit["native_text_agreement"]["missing_word_occurrences"]
    assert audit["native_comparison"]["authoritative_text_changed"] is False
    assert (prep, extracted) == originals
    typo = audit_page(page("The ramifications are diffrent."), prep)
    assert "native_text_disagreement" in typo["flags"]
    assert audit_page(page("The ramifications are Different."), prep)["native_text_agreement"]["missing_word_occurrences"]


def test_footnote_join_equivalence_retains_each_numeric_occurrence():
    prep = prepared([region("N1", "The development system2 matters greatly.", 40, 120),
        region("N2", "2These source professionals prepared the presentation.", 40, 650, size=8)])
    good = page("The development system² matters greatly.\n² These source professionals prepared the presentation.")
    audit = audit_page(good, prep)
    assert audit["native_comparison"]["footnote_markers"] == ["2"]
    assert not audit["native_text_agreement"]["missing_word_occurrences"]
    missing = page("The development system matters greatly.\n² These source professionals prepared the presentation.")
    assert {r["text"]: r["count"] for r in audit_page(missing, prep)["native_text_agreement"]["missing_words"]} == {"2": 1}
    wrong = page("The development system³ matters greatly.\n² These source professionals prepared the presentation.")
    assert {r["text"]: r["count"] for r in audit_page(wrong, prep)["native_text_agreement"]["missing_words"]}["2"] == 1


def test_arbitrary_alphanumeric_codes_do_not_receive_footnote_normalization():
    prep = prepared([region("N1", "Model X5 has 37 units.", 40, 120)])
    assert audit_page(page("Model X 5 has 37 units."), prep)["native_text_agreement"]["missing_words"] == [{"text": "X5", "count": 1}]


def test_overprinted_prefix_fragments_are_not_three_visible_occurrences():
    prep = prepared([region("N1", "Edit", 85, 490, width=13, size=7),
        region("N2", "Editors", 85.001, 490, width=24, size=7),
        region("N3", "ors: Original Person", 98.4, 490, width=140, size=7),
        region("N4", "Design", 85, 535, width=23, size=7),
        region("N5", "Design: Another Person", 85, 535, width=110, size=7)])
    audit = audit_page(page("Editors: Original Person\nDesign: Another Person"), prep)
    assert not audit["native_text_agreement"]["missing_word_occurrences"]
    assert len(audit["native_comparison"]["collocated_layer_adjustments"]) == 3
    assert audit_page(page("Editors: Person\nDesign: Another Person"), prep)["native_text_agreement"]["missing_words"] == [{"text": "Original", "count": 1}]


def test_same_wording_in_distinct_source_locations_keeps_occurrence_counts():
    prep = prepared([region("N1", "Breeding ewes", 40, 100), region("N2", "Breeding ewes", 40, 150),
        region("N3", "Breeding ewes", 340, 100)])
    audit = audit_page(page("Breeding ewes. Breeding ewes."), prep)
    assert audit["native_comparison"]["collocated_layer_adjustments"] == []
    assert {r["text"]: r["count"] for r in audit["native_text_agreement"]["missing_words"]} == {"Breeding": 1, "ewes": 1}


def band_source(top=True):
    y, body_y = (100, 300) if top else (600, 200)
    lines = [region("Q1", "Left quote line here", 40, y, column=0),
        region("Q2", "Right caption line here", 330, y+20, column=1),
        region("L1", "Left first body line", 40, body_y, column=0),
        region("L2", "Left last body line", 40, body_y+30, column=0),
        region("R1", "Right first body line", 330, body_y, column=1)]
    view = {"kind": "detail_crop", "reason": "figure_or_logo", "ref": "source-band.png",
        "bbox": {"x0": 0, "y0": y-20, "x1": 600, "y1": y+80}}
    return columns(lines, [view])


@pytest.mark.parametrize("top", [True, False])
def test_spanning_figure_band_is_separate_from_body_columns_on_old_inputs(top):
    prep = band_source(top)
    body, figure = "Left first body line\nLeft last body line\nRight first body line", "Left quote line here\nRight caption line here"
    content = figure+"\n"+body if top else body+"\n"+figure
    original = deepcopy(prep)
    audit = audit_page(page(content), prep)
    assert "column_order_disagreement" not in audit["flags"]
    assert audit["layout"]["version"] == "content-bands-v3" and audit["layout"]["derived_from_version"] == "content-columns-v2"
    assert prep == original
    bad_body = "Left first body line\nRight first body line\nLeft last body line"
    bad = figure+"\n"+bad_body if top else bad_body+"\n"+figure
    assert "column_order_disagreement" in audit_page(page(bad), prep)["flags"]
    wrong_bands = body+"\n"+figure if top else figure+"\n"+body
    assert any(x["kind"] == "between_source_bands" for x in audit_page(page(wrong_bands), prep)["column_order_issues"])


def test_single_column_photo_does_not_split_the_body_band_or_hide_early_photo():
    prep = columns([region("L1", "Left first body line", 40, 120, column=0),
        region("L2", "Left last body line", 40, 300, column=0),
        region("R1", "Right body continues here", 330, 400, column=1),
        region("I1", "", 330, 150, width=220, size=150, kind="embedded_image")])
    bad = page(blocks=[block("Left first body line", block_id="B1"),
        block("", block_id="B2", order=1, block_type="image", source_region_ids=["I1"]),
        block("Left last body line", block_id="B3", order=2),
        block("Right body continues here", block_id="B4", order=3)])
    audit = audit_page(bad, prep)
    assert not audit["layout"]["spanning_bands"]
    assert audit["column_order_issues"][0]["right_line_before_left"]["source_kind"] == "embedded_image"
    good = deepcopy(bad)
    good["blocks"][1]["reading_order"], good["blocks"][2]["reading_order"] = 2, 1
    assert "column_order_disagreement" not in audit_page(good, prep)["flags"]


def test_right_continuation_before_its_photo_caption_is_detected_after_left_column_is_finished():
    prep = columns([region("L1", "Left complete body wording", 40, 120, column=0),
        region("I1", "", 330, 150, width=220, size=100, kind="embedded_image"),
        region("C1", "Right photo caption wording", 330, 300, column=1),
        region("R1", "Right continuation body wording", 330, 400, column=1)])
    bad = page(blocks=[block("Left complete body wording\nRight continuation body wording", block_id="B1"),
        block("", block_id="B2", order=1, block_type="image", source_region_ids=["I1"]),
        block("Right photo caption wording", block_id="B3", order=2, block_type="caption")])
    audit = audit_page(bad, prep)
    assert any(x["kind"] == "within_column_source_sequence" and x["column"] == 1 for x in audit["column_order_issues"])


def test_small_source_footnotes_do_not_become_left_column_body_order_errors():
    prep = columns([region("L1", "Left first body line", 40, 120, column=0),
        region("R1", "Right first body line", 330, 120, column=1),
        region("F1", "3The source footnote follows both body columns.", 40, 650, size=8, column=0)])
    out = page("Left first body line\nRight first body line\n3 The source footnote follows both body columns.")
    audit = audit_page(out, prep)
    assert "column_order_disagreement" not in audit["flags"]
    regions, _ = derived_layout(prep)
    assert next(r for r in regions if r["region_id"] == "F1")["role"] == "footnote"


def test_new_preparation_uses_actual_filled_source_figure_geometry():
    pdf = fitz.open()
    p = pdf.new_page(width=600, height=800)
    p.draw_rect((0,80,600,250), color=None, fill=(.8,.4,.2))
    for y, label in [(120,"quote"),(300,"first"),(330,"second"),(360,"last")]:
        p.insert_text((40,y), "Left "+label+" source words", fontsize=10)
        p.insert_text((330,y), "Right "+label+" source words", fontsize=10)
    lines, layout = ordered_lines(p)
    assert layout["multi_column"] and layout["spanning_bands"][0]["role"] == "spanning_figure"
    text = "\n".join(r["text"] for r in lines)
    assert text.index("Right quote") < text.index("Left first")
    assert text.index("Left last") < text.index("Right first")
    pdf.close()


def test_padded_photo_asset_does_not_swallow_first_native_body_row():
    lines = [region("L1", "Left first paragraph continues here", 40, 240, column=0),
        region("L2", "Left next paragraph line follows", 40, 262, column=0),
        region("R1", "Right first paragraph continues here", 330, 240, column=1),
        region("R2", "Right next paragraph line follows", 330, 262, column=1),
        region("I1", "", 0, 0, width=600, size=250, kind="embedded_image")]
    prep = columns(lines)
    original = deepcopy(prep)
    out = page(blocks=[block("", block_id="B0", block_type="image", source_region_ids=["I1"]),
        block("Left first paragraph continues here\nLeft next paragraph line follows", block_id="B1", order=1),
        block("Right first paragraph continues here\nRight next paragraph line follows", block_id="B2", order=2)])
    audit = audit_page(out, prep)
    assert "column_order_disagreement" not in audit["flags"]
    assert len(audit["layout"]["native_continuation_band_annotations"]) == 2
    assert prep == original
    assert audit["layout"]["spanning_bands"][0]["bbox"]["y1"] == 250


def test_uncertain_decorative_grid_uses_quote_image_evidence_and_keeps_body_continuation():
    lines = [region("L1", "Left initial body paragraph wording", 40, 400, column=0),
        region("L2", "Left next body paragraph continues", 40, 430, column=0),
        region("L3", "Left final body paragraph wording", 40, 460, column=0),
        region("R1", "Right initial body paragraph wording", 330, 400, column=1),
        region("R2", "Right final body paragraph wording", 330, 430, column=1),
        region("Q1", "Distinctive quotation first line", 40, 600, size=12, column=0),
        region("Q2", "Distinctive quotation second line", 40, 620, size=12, column=0),
        region("Q3", "Distinctive quotation final line", 40, 640, size=12, column=0),
        region("I1", "", 330, 450, width=220, size=200, kind="embedded_image"),
        region("T1", "", 0, 450, width=600, size=310, kind="native_table")]
    prep = columns(lines)
    prep["table_detection_candidates"] = [{"table_id": "T1", "bbox": lines[-1]["bbox"],
        "structure_supplied": False, "uncertainty_notes": ["Decorative image grid, uncertain structure"]}]
    out = page(blocks=[block("Left initial body paragraph wording\nLeft next body paragraph continues\nLeft final body paragraph wording", block_id="B1"),
        block("Right initial body paragraph wording\nRight final body paragraph wording", block_id="B2", order=1),
        block("Distinctive quotation first line\nDistinctive quotation second line\nDistinctive quotation final line", block_id="B3", order=2),
        block("", block_id="B4", order=3, block_type="image", source_region_ids=["I1"])])
    original = deepcopy(prep)
    audit = audit_page(out, prep)
    assert "column_order_disagreement" not in audit["flags"]
    assert "uncertain_source_table_grid" in audit["flags"]
    assert audit["layout"]["spanning_bands"][0]["role"] == "spanning_figure"
    assert audit["layout"]["native_continuation_band_annotations"][0]["region_id"] == "L3"
    assert prep == original


def test_visual_coverage_signals_are_preserved_as_review_evidence():
    prep = prepared([], visual_coverage={"status": "prepared", "regions": [{"region_id": "VR1",
        "kind": "compact_vector_mark", "bbox": {"x0":1,"y0":2,"x1":3,"y1":4},
        "requires_source_review": True, "review_reason": "Unverified source glyph", "status": "unresolved"}],
        "occurrences": []})
    audit = audit_page(page("Day"), prep)
    assert "unresolved_compact_visual_region" in audit["flags"] and audit["review_priority"] == "high"
    assert audit["visual_coverage"]["fidelity_certified"] is False


RUN = Path(__file__).resolve().parents[1]/"outputs/2026-10-08_18-05-29_gpt-6-luna"


def saved_page(number):
    if not (RUN/"workflow.json").exists():
        pytest.skip("Optional immutable saved-run regression corpus unavailable")
    raw = {f: (RUN/f).read_bytes() for f in ("workflow.json", f"pdf/pages/{number:05}.json")}
    workflow = json.loads(raw["workflow.json"])
    candidate_id = workflow["selections"][str(number)]["candidate_id"]
    extracted = next(p for p in workflow["candidates"][candidate_id]["pages"] if p["pdf_page_number"] == number)
    return deepcopy(extracted), json.loads(raw[f"pdf/pages/{number:05}.json"]), raw


@pytest.mark.parametrize("number", [4,9,14,23,28,31,37])
def test_saved_native_formatting_artifacts_are_nonblocking_on_copies(number):
    extracted, prep, raw = saved_page(number)
    audit = audit_page(extracted, prep)
    assert not audit["native_text_agreement"]["missing_word_occurrences"]
    for f, data in raw.items():
        assert hashlib.sha256((RUN/f).read_bytes()).digest() == hashlib.sha256(data).digest()


@pytest.mark.parametrize("number", [11,18,19,20,28,30,32,33,36,37])
def test_saved_spanning_bands_and_footnote_order_avoid_false_alarms(number):
    extracted, prep, _ = saved_page(number)
    assert "column_order_disagreement" not in audit_page(extracted, prep)["flags"]


@pytest.mark.parametrize("number", [7,24,34])
def test_saved_genuine_order_defects_still_require_review(number):
    extracted, prep, _ = saved_page(number)
    audit = audit_page(extracted, prep)
    assert "column_order_disagreement" in audit["flags"] and audit["review_priority"] == "high"


def test_saved_page13_annotations_are_structural_and_remain_in_the_raw_page():
    extracted, prep, raw = saved_page(13)
    original = deepcopy(extracted)
    classified = page_uncertainty(extracted)
    assert len(classified["continuation_annotations"]) == 2 and not classified["substantive_uncertainty_notes"]
    assert extracted == original and extracted["status"] == "partial"
    assert (RUN/"workflow.json").read_bytes() == raw["workflow.json"]


def test_rejected_saved_page7_correction_does_not_pass_after_evidence_normalization():
    _, prep, _ = saved_page(7)
    path = RUN/"verification/V0007.json"
    original = path.read_bytes()
    record = json.loads(original)
    proposal = deepcopy(json.loads(record["calls"][0]["output_text"])["corrected_page"])
    audit = audit_page(proposal, prep)
    assert "column_order_disagreement" in audit["flags"] and audit["review_priority"] == "high"
    assert any(x["kind"] == "within_column_source_sequence" and x["column"] == 1 for x in audit["column_order_issues"])
    assert path.read_bytes() == original
