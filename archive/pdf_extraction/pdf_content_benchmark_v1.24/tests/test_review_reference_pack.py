"""Source-backed review proposals stay unapproved and catch controlled defects."""
from copy import deepcopy
from pathlib import Path

import pytest

from pdf_content_benchmark.evaluation import load_reference
from pdf_content_benchmark.schemas import DocumentContent, PageExtraction
from pdf_content_benchmark.storage import digest
from pdf_content_benchmark.validation.build_review_reference import (
    PAGES, PRIOR, SOURCE, build, case_checks, metrics_table, read_json,
)


@pytest.fixture(scope="module")
def review_pack(tmp_path_factory):
    if not (SOURCE / "run.json").is_file() or not (PRIOR / "reference-draft.json").is_file():
        pytest.skip("Local source-backed review inputs are not installed")
    destination = tmp_path_factory.mktemp("source-review-pack")
    report = build(destination)
    return {"directory": destination, "report": report,
            "reference": read_json(destination / "reference-draft.json"),
            "ledger": read_json(destination / "source-review-ledger.json"),
            "prepared": {int(key): value for key, value in read_json(destination / "prepared-source-evidence.json").items()}}


def page(pack, number):
    return next(item for item in pack["reference"]["document"]["pages"] if item["pdf_page_number"] == number)


def test_review_pack_preserves_document_identity_and_actual_page_numbers(review_pack):
    doc = DocumentContent.model_validate(review_pack["reference"]["document"]).model_dump(mode="json")
    source = read_json(SOURCE / "run.json")["document"]
    assert doc["pdf_sha256"] == source["pdf_sha256"] == digest((review_pack["directory"] / "source.pdf").read_bytes())
    assert doc["total_pdf_pages"] == source["total_pdf_pages"] == 44
    assert [p["pdf_page_number"] for p in doc["pages"]] == PAGES
    assert [p["printed_page_label"] for p in doc["pages"]] == ["ii", "9", "19", "26", "36"]
    assert all(b["pdf_page_number"] == p["pdf_page_number"] for p in doc["pages"] for b in p["blocks"])


def test_review_pack_has_no_human_approval_and_cannot_load_as_approved_reference(review_pack):
    reference = review_pack["reference"]
    assert reference["reviewed_pages"] == []
    assert reference["metadata"]["human_reviewed"] is False
    assert reference["metadata"]["human_approved"] is False
    assert reference["metadata"]["review_required"] is True
    assert reference["metadata"]["content_rules_version"] == 2
    with pytest.raises(ValueError, match="reviewed_pages"):
        load_reference((review_pack["directory"] / "reference-draft.json").read_bytes())


def test_review_pack_discloses_model_seed_and_all_five_human_review_gaps(review_pack):
    metadata = review_pack["reference"]["metadata"]
    assert metadata["independent_of_model_outputs"] is False and "V0037" in metadata["model_seed_scope"]
    ledger = review_pack["ledger"]
    assert len(ledger["page_reviews"]) == 5
    assert all(row["remaining_human_review"] for row in ledger["page_reviews"])
    assert ledger["fidelity_certified"] is False and ledger["api_calls"] == 0
    assert "model output" in next(r for r in ledger["page_reviews"] if r["pdf_page_number"] == 23)["basis"]


def test_every_retained_image_and_manifest_asset_resolves_to_hashed_source_pixels(review_pack):
    root = review_pack["directory"]
    for p in review_pack["reference"]["document"]["pages"]:
        for b in p["blocks"]:
            if b["source_image_ref"]:
                assert (root / b["source_image_ref"]).is_file()
    for asset in review_pack["ledger"]["assets"]:
        assert digest((root / asset["path"]).read_bytes()) == asset["sha256"]
        assert digest(Path(asset["original_source_path"]).read_bytes()) == asset["sha256"]
    manifest = read_json(root / "manifest.json")
    assert manifest["source_inputs_unchanged"] and manifest["reference_schema_valid"]
    for row in manifest["files"]:
        assert digest((root / row["path"]).read_bytes()) == row["sha256"]


def test_copied_source_artifacts_remain_byte_identical_after_build(review_pack):
    assert all(digest(Path(path).read_bytes()) == value for path, value in review_pack["ledger"]["source_inputs_sha256"].items())


def test_page2_has_ten_distinct_honey_locations_and_three_uncertain_fragments(review_pack):
    p = page(review_pack, 2)
    honey = [b for b in p["blocks"] if b["text"] == "Organic Honey" and not b["uncertainty_notes"]]
    assert len(honey) == 10 and len({b["source_image_ref"] for b in honey}) == 10
    locations = review_pack["ledger"]["contracts"]["2"]["required_visual_occurrences"]
    assert len({tuple(row["source_crop_bbox_points"]) for row in locations}) == 10
    assert len([b for b in p["blocks"] if "[unreadable]ganic Ho[unreadable]" == b["text"]]) == 3
    assert p["status"] == "partial"
    assert not any(b["block_type"] == "image" and not b["text"] for b in p["blocks"])


def test_page13_finishes_left_column_before_right_pullquote_and_continuation(review_pack):
    p = page(review_pack, 13)
    positions = {rid: b["reading_order"] for b in p["blocks"] for rid in b["source_region_ids"]}
    assert positions["N00038"] < positions["N00060"] < positions["N00039"]
    checks = case_checks(review_pack["reference"]["document"], review_pack["ledger"], review_pack["prepared"])
    assert next(row for row in checks["pages"] if row["pdf_page_number"] == 13)["passes"]
    assert any(b["block_type"] == "footer" for b in p["blocks"])


def test_page23_has_source_quote_attribution_title_and_two_literal_metric_rows(review_pack):
    p = page(review_pack, 23)
    assert any("Fekede Feyisa," in b["text"] and "Director, Livestock Research, EIAR." in b["text"] for b in p["blocks"])
    assert any(b["block_type"] == "heading" and b["text"] == "Box 2: Chicken productivity gains" for b in p["blocks"])
    table = next(b["table"] for b in p["blocks"] if b["table"])
    assert (table["row_count"], table["column_count"]) == (3, 4)
    assert [c["text"] for c in table["cells"] if c["column"] == 2 and c["row"]] == ["200 - 300%", "100 - 160%"]
    assert [c["text"] for c in table["cells"] if c["column"] == 0 and c["row"]] == ["increase in body weight.", "increase in egg numbers."]
    assert all(not b["estimated_chart_values"] for b in p["blocks"])


def test_page30_retains_box_title_every_native_repeated_label_and_exact_thresholds(review_pack):
    p = page(review_pack, 30)
    assert any(b["block_type"] == "heading" and b["text"] == "Box 4: Scaling framework in Community-Based Breeding" for b in p["blocks"])
    ids = [rid for b in p["blocks"] for rid in b["source_region_ids"]]
    assert all(f"N{number:05d}" in ids for number in range(1, 81))
    table = next(b["table"] for b in p["blocks"] if b["table"])
    assert [c["text"] for c in table["cells"] if c["row"] and c["column"] == 2] == ["More than 3,000", "more than 100"]
    assert len([b for b in p["blocks"] if b["text"] == "Breeding"]) == 3


def test_page40_preserves_source_typo_decorative_digit_and_merged_schedule_grid(review_pack):
    table = next(b["table"] for b in page(review_pack, 40)["blocks"] if b["table"])
    assert (table["row_count"], table["column_count"]) == (18, 4)
    assert table["cells"][0]["text"] == "Day 1 Saturday, 24 December 2022"
    assert any(c["text"] == "Cofee break" for c in table["cells"])
    assert any(c["text"].endswith("Commercialisa-\ntion, ATI") for c in table["cells"])
    assert [c["row_span"] for c in table["cells"] if c["column"] == 3 and c["row"] in {4, 10, 13, 16}] == [4, 2, 2, 2]
    assert [c["column_span"] for c in table["cells"] if c["column"] == 1 and c["row"] in {8, 12, 15}] == [3, 3, 3]
    assert sum(c["row_span"] * c["column_span"] for c in table["cells"]) == 72
    assert all(c["bbox"] is None for c in table["cells"])


def test_controlled_cases_catch_same_count_wrong_locations_order_structure_and_omissions(review_pack):
    cases = read_json(review_pack["directory"] / "controlled-regression-cases.json")
    assert len(cases["cases"]) == 6 and cases["api_calls"] == 0
    for case in cases["cases"]:
        PageExtraction.model_validate(case["candidate_page"])
        assert case["expected_flag"] in case["observed_flags"]
        assert case["source_reference_human_approved"] is False
    assert "repeated_visual_text_locations_duplicated" in cases["cases"][0]["observed_flags"]
    assert "source_table_grid_incomplete" in cases["cases"][-1]["observed_flags"]


def test_positive_targeted_contracts_are_explicitly_not_fidelity_scores(review_pack):
    checks = read_json(review_pack["directory"] / "targeted-case-checks.json")
    assert checks["all_targeted_contracts_pass"]
    assert checks["fidelity_certified"] is False and checks["human_reviewed"] is False
    assert "do not establish completeness" in checks["limitations"]


def test_metric_table_builder_preserves_literal_qualified_values_without_estimation():
    rows = [["metric A", "", "more than 100", "villages"], ["metric B", "", "200 - 300%", "%"]]
    block = metrics_table(1, "M", rows, source_region_ids=["N1"], image_ref="source.png")
    assert [c["text"] for c in block["table"]["cells"] if c["row"] and c["column"] == 2] == ["more than 100", "200 - 300%"]
    assert block["estimated_chart_values"] == []
    assert all(c["bbox"] is None for c in block["table"]["cells"])
