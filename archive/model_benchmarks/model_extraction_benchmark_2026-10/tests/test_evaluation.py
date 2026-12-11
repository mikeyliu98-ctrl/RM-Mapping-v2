import json

import pytest

from model_extraction_benchmark.evaluation import evaluate, load_reference, match_records, normalized, pages_of


def prediction(reference, record_id="A0001", page=1):
    return {**reference["records"][0], "record_id": record_id, "pdf_page_numbers": [page], "source_validation_errors": []}


def test_wrong_page_is_measured_without_hiding_match(reference):
    result = evaluate([prediction(reference, page=2)], reference)
    assert result["metrics"]["f1"] == 1
    assert result["metrics"]["page_accuracy"] == 0
    assert result["reviews"][0]["pdf_page_match"] is False


def test_one_gold_record_cannot_match_two_predictions(reference):
    result = evaluate([prediction(reference), prediction(reference, "A0002")], reference)
    assert result["metrics"]["precision"] == 0.5
    assert result["metrics"]["recall"] == 1
    assert result["metrics"]["extra_records"] == 1


def test_missing_records_are_reviewable(reference):
    result = evaluate([], reference)
    assert result["metrics"]["recall"] == 0
    assert result["metrics"]["missing_records"] == 1
    assert result["reviews"][0]["automatic_label"] == "Missing"


def test_no_reference_does_not_invent_quality(reference):
    result = evaluate([prediction(reference)])
    assert result["metrics"]["precision"] is None
    assert result["metrics"]["recall"] is None
    assert result["metrics"]["expected_records"] is None
    assert result["reviews"][0]["review_status"] == "Unreviewed"


def test_same_quote_cannot_match_unrelated_actions(reference):
    p = prediction(reference)
    p["policy_action"] = "Subsidize coastal fisheries vessels"
    result = evaluate([p], reference)
    assert result["metrics"]["missing_records"] == 1
    assert result["metrics"]["extra_records"] == 1


def test_zero_numeric_value_counts_as_populated(reference):
    target = {"record_id": "T1", "record_type": "target", "target_numeric_value": 0, "target_description": "Emissions",
        "target": "0 tonnes", "units": "tonnes", "pdf_page_numbers": [1]}
    result = evaluate([target])
    row = next(r for r in result["field_completeness"] if r["field"] == "target_numeric_value")
    assert row["populated"] == 1


def test_duplicates_do_not_inflate_unique_record_count(reference):
    a, b = prediction(reference), prediction(reference, "A2")
    b["duplicate_of"] = a["record_id"]
    result = evaluate([a, b], reference)
    assert result["metrics"]["extracted_records"] == 1
    assert result["metrics"]["raw_records"] == 2
    assert result["metrics"]["precision"] == 1


def test_load_json_and_csv_references(reference):
    loaded = load_reference(json.dumps(reference["records"]).encode(), "gold.json")
    assert loaded["records"][0]["pdf_page_numbers"] == [1]
    csv = b'record_type,policy_action,evidence_quote,pdf_page_numbers\naction,Create a data system,Establish an official data system,"[1, 2]"\n'
    assert load_reference(csv, "gold.csv")["records"][0]["pdf_page_numbers"] == [1, 2]


@pytest.mark.parametrize("pages", [[0], [-1], [1.2], [True]])
def test_invalid_page_references_fail(pages):
    with pytest.raises(ValueError):
        pages_of({"pdf_page_numbers": pages})


def test_duplicate_gold_ids_rejected(reference):
    rows = reference["records"] * 2
    with pytest.raises(ValueError, match="unique"):
        load_reference(json.dumps(rows).encode(), "gold.json")


def test_zero_field_is_not_equal_to_missing():
    assert normalized(0) != normalized(None)


def test_matcher_recovers_augmenting_path(monkeypatch):
    import model_extraction_benchmark.evaluation as module
    scores = {(0, 0): 0.99, (0, 1): 0.83, (1, 0): 0.9, (1, 1): 0.1}
    monkeypatch.setattr(module, "pair_score", lambda p, g: scores[p, g])
    matches = match_records([0, 1], [0, 1], 0.82)
    assert {(i, j) for i, j, score in matches} == {(0, 1), (1, 0)}
