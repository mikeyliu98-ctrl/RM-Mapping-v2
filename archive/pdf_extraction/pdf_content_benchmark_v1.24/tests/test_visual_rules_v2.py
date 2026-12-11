"""Conservative visual rules and read-only regressions from the saved Luna run."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

import pytest

from pdf_content_benchmark.prompts import instructions, prompt_version
from pdf_content_benchmark.schemas import PageExtraction
from pdf_content_benchmark.visual_output_policy import (
    ALL_CONTENT, LEGACY_VERSION, TEXT_AND_CHART_TABLES, VERSION,
    apply_visual_content_policy, chart_contract_issues,
)
from .conftest import block, page
from .test_visual_output_policy import chart_table

SAVED_RUN = Path(__file__).resolve().parents[1] / "outputs/2026-10-20_10-19-04_gpt-6-luna"


def apply(value, prepared=None, prior_pages=()):
    return apply_visual_content_policy(value, policy=TEXT_AND_CHART_TABLES, prepared=prepared,
                                       content_rules_version=2, prior_pages=prior_pages)


@pytest.mark.parametrize("enabled,expected", [
    (False, "680dfa23c22acf3a2e049546eaee4b36ef8dd8fb8ad009a5ae6c2ed17717cf36"),
    (True, "bda00c19cec6203d880d0859b8f5c93fd48038cafd44e7fc4584fd9c0971ee0d"),
])
def test_v4_scoped_prompt_is_frozen_for_old_snapshots(enabled, expected):
    assert sha256(instructions(enabled, TEXT_AND_CHART_TABLES, 1).encode()).hexdigest() == expected
    assert prompt_version(TEXT_AND_CHART_TABLES, 1) == "faithful-transcription-v4"
    assert prompt_version(ALL_CONTENT, 1) == prompt_version(ALL_CONTENT, 2) == "faithful-transcription-v3"


def test_v5_prompt_names_caption_attribution_and_schematic_metric_contracts():
    value = instructions(False, TEXT_AND_CHART_TABLES, 2)
    assert prompt_version(TEXT_AND_CHART_TABLES) == "faithful-transcription-v5"
    assert "never delete ambiguous wording" in value
    assert "quote_attribution" in value and "Box N:" in value
    assert "even without axes" in value and "threshold qualifiers" in value
    assert "Candidate chart tables are not reference truth" in value
    assert "never collapse a range" in value
    assert "confirmed picture/photo captions" in value


@pytest.mark.parametrize("invalid", [0, 6, True, "2", None])
def test_unknown_rules_version_fails_without_changing_page(invalid):
    value = page()
    before = deepcopy(value)
    with pytest.raises(ValueError, match="content rules version"):
        apply_visual_content_policy(value, content_rules_version=invalid)
    with pytest.raises(ValueError, match="content rules version"):
        instructions(content_rules_version=invalid)
    assert value == before


@pytest.mark.parametrize("note", [None, "Photo caption: portrait", "Picture caption: I1"])
def test_ambiguous_caption_is_kept_partial_instead_of_deleted(note):
    caption = block("A source caption whose role is uncertain", block_type="caption", visual_extraction_notes=note)
    value = page(blocks=[caption])
    original = deepcopy(value)
    actual, ledger = apply(value)
    assert actual["blocks"][0]["text"] == caption["text"]
    assert actual["status"] == "partial" and ledger["excluded_blocks"] == []
    assert "caption_classification_requires_review" in ledger["flags"]
    assert value == original


def test_only_source_classified_photo_caption_is_excluded():
    caption = block("The photographed speaker", block_type="caption", source_region_ids=["N1"])
    prepared = {"source_regions": [{"region_id": "N1", "role": "photo_caption", "text": caption["text"]}]}
    actual, ledger = apply(page(blocks=[caption]), prepared)
    assert actual["blocks"] == [] and actual["status"] == "complete"
    assert ledger["excluded_blocks"][0]["original_block"] == caption
    assert ledger["version"] == VERSION and ledger["content_rules_version"] == 2


@pytest.mark.parametrize("role,expected_kind", [
    ("quote_attribution", "paragraph"), ("pullquote_attribution", "paragraph"),
    ("table_title", "heading"), ("diagram_title", "heading"), ("chart_title", "heading"),
    ("box_title", "heading"), ("table_caption", "caption"),
])
def test_known_in_scope_titles_and_speaker_attributions_survive_caption_label(role, expected_kind):
    caption = block("Exact source wording", block_type="caption", source_region_ids=["N1"],
                    visual_extraction_notes="Photo caption: model classification is fallible")
    prepared = {"source_regions": [{"region_id": "N1", "role": role, "text": caption["text"]}]}
    actual, ledger = apply(page(blocks=[caption]), prepared)
    assert actual["blocks"][0]["text"] == caption["text"]
    assert actual["blocks"][0]["block_type"] == expected_kind
    assert actual["status"] == "complete" and ledger["excluded_blocks"] == []


def test_source_supported_box_title_is_heading_without_guessing_heading_level():
    caption = block("Box 8: A framework", block_type="caption", source_region_ids=["N1"])
    prepared = {"source_regions": [{"region_id": "N1", "role": "spanning_figure", "text": "Box 8: A framework "}]}
    actual, ledger = apply(page(blocks=[caption]), prepared)
    assert actual["blocks"][0]["block_type"] == "heading" and actual["blocks"][0]["heading_level"] is None
    assert actual["blocks"][0]["text"] == caption["text"] and actual["status"] == "complete"
    assert ledger["retained_classifications"][0]["source_region_ids"] == ["N1"]


def test_unconfirmed_box_caption_is_retained_with_review_requirement():
    caption = block("Box 8: Unconfirmed source text", block_type="caption", source_region_ids=["N1"])
    actual, ledger = apply(page(blocks=[caption]), {"source_regions": [{"region_id": "N1", "text": "Different wording"}]})
    assert actual["blocks"][0]["text"] == caption["text"]
    assert actual["status"] == "partial" and ledger["excluded_blocks"] == []


def test_rules1_ambiguous_caption_behavior_remains_frozen():
    value = page(blocks=[block("An unlinked title", block_type="caption")])
    old, ledger = apply_visual_content_policy(value, policy=TEXT_AND_CHART_TABLES, content_rules_version=1)
    assert old["blocks"] == [] and old["status"] == "partial"
    assert ledger["version"] == LEGACY_VERSION and "content_rules_version" not in ledger


def requirement(**overrides):
    return {"requirement_id": "Q1", "kind": "infographic_metrics", "source_region_ids": ["M1"], **overrides}


def test_schematic_numeric_metrics_require_table_even_when_model_calls_them_other():
    wording = block("200 - 300% increase in body weight.", block_type="other", source_region_ids=["M1"])
    prepared = {"visual_requirements": [requirement()]}
    actual, ledger = apply(page(blocks=[wording]), prepared)
    assert actual["blocks"][0]["text"] == wording["text"]
    assert actual["blocks"][0]["table"] is None and actual["status"] == "partial"
    assert "chart_required_conversion_unresolved" in ledger["flags"]


def test_valid_source_linked_metric_table_preserves_printed_range_without_calculation():
    table = chart_table("200 - 300%", series="", units="%")
    table["source_region_ids"] = ["M1"]
    prepared = {"visual_requirements": [requirement(printed_metrics=[{"value": "200 - 300%", "unit": "%"}])]}
    actual, ledger = apply(page(blocks=[table]), prepared)
    assert actual["blocks"] == [table] and actual["status"] == "complete" and ledger["flags"] == []


def test_source_metric_qualifier_cannot_be_dropped_from_structured_value():
    table = chart_table("3,000", series="", units="breeding sires")
    table["source_region_ids"] = ["M1"]
    prepared = {"visual_requirements": [requirement(printed_metrics=[{"value": "More than 3,000"}])]}
    actual, ledger = apply(page(blocks=[table]), prepared)
    assert actual["status"] == "partial" and "chart_printed_metric_unresolved" in ledger["flags"]
    assert actual["blocks"][0]["table"]["cells"][6]["text"] == "3,000"


def test_chart_table_for_different_native_regions_cannot_satisfy_requirement():
    table = chart_table()
    table["source_region_ids"] = ["different"]
    actual, ledger = apply(page(blocks=[table]), {"visual_requirements": [requirement()]})
    assert actual["status"] == "partial" and "chart_required_conversion_unresolved" in ledger["flags"]
    assert ledger["issues"][0]["uncovered_source_region_ids"] == ["M1"]


def test_requirement_can_use_exact_crop_when_native_ids_unavailable():
    table = chart_table()
    prepared = {"visual_requirements": [requirement(source_region_ids=[], source_image_ref=table["source_image_ref"])]}
    assert chart_contract_issues(page(blocks=[table]), prepared) == []
    table["source_image_ref"] = "pdf/images/other.png"
    assert chart_contract_issues(page(blocks=[table]), prepared)[0]["flag"] == "chart_required_conversion_unresolved"


def test_verifier_cannot_regress_chart_table_to_free_text_or_erase_marker():
    raw = page(blocks=[chart_table()])
    correction = page(blocks=[block("2025 / 製品 A / 24.5 kg", block_type="other")])
    issues = chart_contract_issues(correction, prior_pages=[raw])
    assert issues[0]["flag"] == "chart_table_regression" and not issues[0]["count_is_completeness_proof"]
    actual, ledger = apply(correction, prior_pages=[raw])
    assert actual["status"] == "partial" and actual["blocks"][0]["table"] is None
    assert "chart_table_regression" in ledger["flags"]
    unmarked = deepcopy(raw)
    unmarked["blocks"][0]["visual_extraction_notes"] = None
    assert chart_contract_issues(unmarked, prior_pages=[raw])[0]["flag"] == "chart_table_regression"


def test_prior_model_values_never_become_reference_or_overwrite_corrected_data():
    prior = page(blocks=[chart_table("999")])
    corrected = page(blocks=[chart_table("24.5")])
    original = deepcopy(corrected)
    assert chart_contract_issues(corrected, prior_pages=[prior]) == []
    actual, ledger = apply(corrected, prior_pages=[prior])
    assert actual == original and ledger["flags"] == []


def test_unrelated_prior_pdf_page_does_not_add_chart_requirements():
    prior = page(blocks=[{**chart_table(), "pdf_page_number": 2}], number=2)
    assert chart_contract_issues(page(), prior_pages=[prior]) == []


@pytest.fixture
def saved_run():
    if not (SAVED_RUN / "run.json").is_file():
        pytest.skip("Saved local Luna regression artifacts are not installed")
    return SAVED_RUN


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("number,case", [(23, "d1f01031fbe6b932"), (30, "234ee1f05d952aae"), (30, "d1f01031fbe6b932")])
def test_saved_p23_p30_box_captions_survive_v2_read_only(saved_run, number, case):
    call_path = saved_run / "calls" / case / f"{case[:8]}-{number:05d}.json"
    prepared_path = saved_run / "pdf/pages" / f"{number:05d}.json"
    paths = [call_path, prepared_path, saved_run / "run.json", saved_run / "workflow.json"]
    before = {path: sha256(path.read_bytes()).hexdigest() for path in paths}
    raw = json.loads(read_json(call_path)["output_text"])
    prepared = read_json(prepared_path)
    title = next(block for block in raw["blocks"] if block["block_type"] == "caption" and block["text"].startswith("Box "))
    actual, ledger = apply(raw, prepared)
    retained = next(block for block in actual["blocks"] if block["block_id"] == title["block_id"])
    assert retained["text"] == title["text"] and retained["block_type"] == "heading"
    assert title["block_id"] not in {entry["block_id"] for entry in ledger["excluded_blocks"]}
    assert {path: sha256(path.read_bytes()).hexdigest() for path in paths} == before


def test_saved_p23_verifier_table_regression_is_blocked_without_rewriting(saved_run):
    paths = [saved_run / "models/C0001.json", saved_run / "models/C0002.json", saved_run / "workflow.json"]
    before = {path: sha256(path.read_bytes()).hexdigest() for path in paths}
    raw_pages = [next(p for p in read_json(path)["document"]["pages"] if p["pdf_page_number"] == 23) for path in paths[:2]]
    workflow = read_json(paths[2])
    record = next(v for v in workflow["verifications"] if v["pdf_page_number"] == 23)
    correction = record["decision"]["corrected_page"]
    issues = chart_contract_issues(correction, prior_pages=raw_pages)
    assert any(issue["flag"] == "chart_table_regression" for issue in issues)
    actual, ledger = apply(correction, prior_pages=raw_pages)
    assert actual["status"] == "partial" and "chart_table_regression" in ledger["flags"]
    assert any("200 - 300%" in b["text"] for b in actual["blocks"])
    assert not any(b["table"] for b in actual["blocks"])
    assert {path: sha256(path.read_bytes()).hexdigest() for path in paths} == before
    PageExtraction.model_validate(actual)
