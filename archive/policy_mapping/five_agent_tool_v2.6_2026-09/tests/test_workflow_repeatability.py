from copy import deepcopy

import pytest

from policy_mapping_workflow.repeatability import FIELDS, SourceAnchors, compare, evaluate
from policy_mapping_workflow.storage import digest


def inventory(name, count=10):
    rows = []
    for index in range(count):
        identity = {"kind": "targets", "pdf_sha256": "a" * 64, "pdf_pages": [1],
                    "anchor": f"native-table-1-row-{index + 2}-col-2"}
        facts = dict.fromkeys(FIELDS["targets"])
        facts.update(target_numeric_value=index, by_when="2030")
        rows.append({"key": digest(identity), **identity, "label": f"KPI {index}", "facts": facts})
    return {"run": name, "rows": rows, "findings": {}, "pdfs": ["a" * 64],
            "controls": {"code": "identical"}, "policy_coverage_proven": True,
            "cross_run_responses": 0, "reused_policy_stages": False}


def test_commitment_repeatability_is_separate_from_reference_quality():
    a, b, c = (inventory(name) for name in ("a", "b", "c"))
    reference = {**inventory("reviewed"), "reviewed": True}
    assert evaluate([a, b, c], reference)["certified"]
    c["rows"][0]["facts"]["baseline_value"] = 17.5
    b["rows"][0]["facts"]["baseline_value"] = 17_500_000
    b["rows"][0]["label"] = "Paraphrased description"
    result = evaluate([a, b, c], reference)
    assert result["eligible"] and result["certified"]
    assert result["reference_passed"] is False
    assert all(pair["repeatability"] == 1 for pair in result["pairs"])
    assert all(pair["material_agreement"] == .9 for pair in result["pairs"])
    changes = result["pairs"][-1]["differences"][0]["changes"]
    assert changes["baseline_value"] == {"left": 17_500_000, "right": 17.5}


def test_matching_row_set_with_different_controls_cannot_certify():
    a, b, c = (inventory(name) for name in ("a", "b", "c"))
    c["controls"]["code"] = "changed"
    c["cross_run_responses"] = 2
    report = evaluate([a, b, c], {**inventory("reviewed"), "reviewed": True})
    assert report["agreement_passed"] and not report["eligible"]
    assert len(report["eligibility_blockers"]) == 2


def test_exclusion_and_duplicate_identity_appear_in_diff():
    a, b = inventory("a"), inventory("b")
    row = b["rows"].pop()
    b["findings"][row["key"]] = [{"stage": "source_evidence", "codes": ["NON_VERBATIM_QUOTE"]}]
    b["rows"].append(deepcopy(b["rows"][0]))
    report = compare(a, b)
    assert report["unchanged"] == 8 and report["union"] == 11
    assert report["repeatability"] == 8 / 11
    missing = next(row for row in report["differences"] if row["status"] == "only_left")
    assert missing["other_run_trace"][0]["codes"] == ["NON_VERBATIM_QUOTE"]
    assert any(row["status"] == "ambiguous_identity" for row in report["differences"])


def test_distinct_actions_with_one_source_cell_match_without_counting_duplicates():
    a, b = inventory("a", 1), inventory("b", 1)
    for side in (a, b):
        first = side["rows"][0]
        first.update(kind="actions", label="Establish or strengthen horticultural nursery sites")
        side["rows"].append({**first, "label": "Establish or strengthen demonstration sites"})
    b["rows"][0]["label"] += "."
    assert compare(a, b)["same_commitments"] == 2
    b["rows"].append(deepcopy(b["rows"][0]))
    result = compare(a, b)
    assert result["same_commitments"] == 1 and result["commitment_union"] == 3
    assert result["differences"][0]["status"] == "ambiguous_identity"


def test_equivalent_target_unit_formats_keep_commitment_match():
    a, b = inventory("a", 2), inventory("b", 2)
    a["rows"][0]["facts"].update(target_numeric_value=9.5, units="million beneficiaries")
    b["rows"][0]["facts"].update(target_numeric_value=9_500_000, units="beneficiaries")
    for side, units in ((a, "percent increment"), (b, "percent")):
        side["rows"][1]["facts"].update(
            units=units, target_numeric_value=21, target_context="relative increase from the baseline")
    result = compare(a, b)
    assert result["same_commitments"] == result["commitment_union"] == 2
    assert result["material_agreement"] == 0
    b["rows"][0]["facts"]["target_numeric_value"] = 9_000_000
    assert compare(a, b)["same_commitments"] == 1


def test_anchor_uses_header_semantics_and_distinguishes_equal_numbers(monkeypatch):
    doc = {"source_id": "D001", "pdf_sha256": "a" * 64,
           "units": [{"unit_id": "D001-P00001", "page_number": 1}]}
    anchors = SourceAnchors([doc])
    monkeypatch.setattr(anchors, "_page_tables", lambda *args: [
        ((0, 0, 100, 100), [["ID", "Core activities", "Key performance indicators", "Target (2030)"],
                            ["1", "Promote nutrient dense foods", "Number of crops promoted", "4"],
                            ["2", "Develop nutrient dense foods", "Number of crops developed", "4"]])])
    source = ("targets", "D001", ["D001-P00001"])
    first = anchors.identify(*source, "Number of crops promoted | 4")
    assert first == anchors.identify(*source, "Target (2030) | Number of crops promoted | 4")
    assert first != anchors.identify(*source, "Number of crops developed | 4")
    assert anchors.identify(*source, "Target (2030) | 4")[1]["anchor"].startswith("exact-evidence")
    assert anchors.identify(*source, "Number of crops promoted | Number of crops developed | 4")[1]["anchor"].startswith("ambiguous-evidence")


def test_reference_material_fields_must_be_explicit():
    reference = {**inventory("reference"), "reviewed": True}
    del reference["rows"][0]["facts"]["baseline_value"]
    with pytest.raises(ValueError, match="material fields"):
        evaluate([inventory("a"), inventory("b"), inventory("c")], reference)


def test_two_independent_runs_can_pass_without_a_third_run():
    report = evaluate([inventory("first"), inventory("second")])
    assert len(report["pairs"]) == 1
    assert report["certified"]


def test_reference_only_check_does_not_measure_repeatability():
    reference = {**inventory("reviewed"), "reviewed": True}
    report = evaluate([inventory("saved")], reference)
    assert report["reference_passed"] is True
    assert report["agreement_passed"] is None
    assert report["pairs"] == [] and not report["certified"]


@pytest.mark.parametrize("kind, field, before, after, same_commitment", [
    ("actions", "instrument_type", "capacity building", "vision", True),
    ("targets", "links_to_which_Roadmap_Action_number", "4j", "3a", True),
    ("targets", "baseline_value", 17_500_000, 17.5, True),
    ("targets", "units", "health facilities", "facilities", True),
    ("targets", "units", "percent", "percentage points", False),
    ("targets", "by_when", "2030", "2023", False),
    ("targets", "target_numeric_value", 20, 30, False),
])
def test_report_distinguishes_metadata_drift_from_different_targets(kind, field, before, after, same_commitment):
    left, right = inventory("left"), inventory("right")
    original, changed = left["rows"][0], right["rows"][0]
    for row, value in ((original, before), (changed, after)):
        row["kind"] = kind
        row["facts"] = dict.fromkeys(FIELDS[kind])
        row["facts"][field] = value
    report = compare(left, right)
    assert report["material_agreement"] == .9
    assert report["repeatability"] == (1 if same_commitment else 9 / 11)
    assert report["differences"][0]["changes"] == {field: {"left": before, "right": after}}


@pytest.mark.parametrize("count, matches, passed", [
    (15, 14, False),
    (16, 15, True),
    (16, 14, False),
    (20, 19, True),
    (40, 38, False),
    (41, 39, True),
])
def test_gate_accepts_one_disagreement_with_at_least_16_commitments(count, matches, passed):
    left, right = inventory("left", count), inventory("right", matches)
    report = evaluate([left, right])
    assert report["pairs"][0]["repeatability"] == matches / count
    assert report["certified"] is passed
