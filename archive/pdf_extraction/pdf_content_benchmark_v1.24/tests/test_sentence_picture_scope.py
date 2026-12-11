"""Rules-4 source-bound picture eligibility; offline, no API calls."""
from copy import deepcopy
import json

import pytest

from pdf_content_benchmark.audit import audit_page
from pdf_content_benchmark.visual_coverage import audit_visual_coverage, occurrence_location_coverage
from pdf_content_benchmark.visual_output_policy import (
    PICTURE_SCOPE_PREFIX, apply_visual_content_policy, picture_scope_assessment, picture_scope_consensus_issues,
)
from .conftest import block, page
from .test_source_diagnostics import prepared, region
from .test_visual_output_policy import chart_table


BOX = {"x0": 20, "y0": 100, "x1": 200, "y1": 250}
REF = "pdf/images/picture.png"
HASH = "a"*64
PIXELS = {"original_pdf": False, "transmitted_picture_refs": [REF]}


def source(**kw):
    return prepared([{"region_id": "I1", "kind": "embedded_image", "text": "", "bbox": dict(BOX)}],
        content_rules_version=4, visual_content_policy="text_and_chart_tables", image_count=1,
        source_images=[{"ref": REF, "kind": "embedded_image_crop", "bbox": dict(BOX), "sha256": HASH}],
        picture_scope_candidates=[{"picture_region_id": "I1", "candidate_kind": "picture", "bbox": dict(BOX),
            "source_image_ref": REF, "source_image_sha256": HASH, "owned_region_ids": []}], **kw)


def sentinel(classification="incidental_text", quotes=(), **values):
    assessment = {"picture_region_id": "I1", "classification": classification, "sentence_quotes": list(quotes),
        "reason": "Inspected the supplied source picture.", "source_image_sha256": HASH, **values}
    return block("", block_id="SCOPE", block_type="other", extraction_method="vision", source_region_ids=["I1"],
        source_image_ref=REF, visual_extraction_notes=PICTURE_SCOPE_PREFIX+" "+json.dumps(assessment))


def picture_text(text="Organic Honey", **kw):
    return block(text, block_id="PICTURE", order=1, block_type="image", extraction_method="vision",
        source_region_ids=["I1"], source_image_ref=REF, **kw)


def apply(value, src, pixels=PIXELS, version=4):
    return apply_visual_content_policy(value, policy="text_and_chart_tables", prepared=src,
        content_rules_version=version, picture_scope_input=pixels)


def test_short_incidental_label_is_scoped_with_original_diagnostic_and_content_preserved():
    value, src = page(blocks=[sentinel(), picture_text()]), source()
    original = deepcopy((value, src))
    actual, ledger = apply(value, src)
    assert actual["blocks"] == [] and actual["status"] == "complete"
    assert ledger["picture_scope_diagnostic_blocks"] == [value["blocks"][0]]
    assert ledger["excluded_blocks"][0]["original_block"] == value["blocks"][1]
    assert ledger["picture_scope"]["excluded_picture_region_ids"] == ["I1"]
    assert ledger["picture_scope"]["paired_agreement_certified"] is False
    assert ledger["picture_scope"]["human_reviewed"] is False
    assert ledger["picture_scope"]["fidelity_certified"] is False
    assert (value, src) == original
    assert picture_scope_assessment(actual, src, policy_ledger=ledger)["flags"] == []


def test_one_literal_sentence_is_sufficient_and_all_picture_wording_is_kept():
    sentence = "The instrument records temperature continuously."
    actual, ledger = apply(page(blocks=[sentinel("sentence_text", [sentence]), picture_text(sentence)]), source())
    assert [b["text"] for b in actual["blocks"]] == [sentence]
    assert ledger["flags"] == []
    assert ledger["picture_scope"]["decisions"]["I1"]["classification"] == "sentence_text"


def test_omitted_qualifying_sentence_is_unresolved_not_certified_from_diagnostic_quote():
    actual, ledger = apply(page(blocks=[sentinel("sentence_text", ["This sentence was not transcribed."]), picture_text("Label")]), source())
    assert "picture_sentence_transcription_missing" in ledger["flags"]
    assert actual["status"] == "partial" and actual["blocks"][0]["text"] == "Label"


@pytest.mark.parametrize("claimed_ids", [["I1", "N1"], ["I1"]])
def test_native_body_overlay_cannot_qualify_or_be_filtered_by_picture_sentence_threshold(claimed_ids):
    text = "This is native document prose. It remains in scope."
    src = source()
    src["source_regions"].append(region("N1", text, 30, 140, width=150))
    src["native_text"] = text
    prose = picture_text(text)
    prose.update(block_type="paragraph", source_region_ids=claimed_ids)
    actual, ledger = apply(page(blocks=[sentinel("sentence_text", [text]), prose]), src)
    assert actual["blocks"][0]["text"] == text
    assert "picture_sentence_native_overlay_unresolved" in ledger["flags"]
    assert actual["status"] == "partial"
    excluded, negative_ledger = apply(page(blocks=[sentinel(), prose]), src)
    assert excluded["blocks"][0]["text"] == text
    assert audit_page(excluded, src, negative_ledger)["native_text_agreement"]["missing_word_occurrences"] == 0


@pytest.mark.parametrize("changes", [
    {"source_image_sha256": "b"*64}, {"source_image_sha256": 123}, {"picture_region_id": "UNKNOWN"},
    {"classification": "guess"}, {"classification": ["incidental_text"]},
    {"sentence_quotes": ["Not allowed for a negative assessment."]}, {"reason": ""}, {"extra": True},
])
def test_malformed_or_misbound_marker_preserves_picture_and_blocks_acceptance(changes):
    actual, ledger = apply(page(blocks=[sentinel(**changes), picture_text()]), source())
    assert actual["status"] == "partial"
    assert actual["blocks"][0]["text"] == "Organic Honey"
    assert "picture_scope_assessment_invalid" in ledger["flags"]


def test_duplicate_json_key_and_duplicate_assessments_cannot_exclude_picture():
    marker = sentinel()
    marker["visual_extraction_notes"] = marker["visual_extraction_notes"].replace('"classification":', '"classification": "no_text", "classification":')
    actual, ledger = apply(page(blocks=[marker, picture_text()]), source())
    assert actual["blocks"][0]["text"] == "Organic Honey"
    assert "picture_scope_assessment_invalid" in ledger["flags"]
    duplicate = sentinel("no_text")
    duplicate.update(block_id="SCOPE2", reading_order=1)
    content = picture_text()
    content["reading_order"] = 2
    actual, ledger = apply(page(blocks=[sentinel(), duplicate, content]), source())
    assert actual["blocks"][0]["text"] == "Organic Honey"
    assert "picture_usefulness_unresolved" in ledger["flags"]


def test_invalid_duplicate_for_same_picture_cannot_hide_behind_one_valid_assessment():
    invalid = sentinel(source_image_sha256="b"*64)
    invalid.update(block_id="SCOPE2", reading_order=1)
    content = picture_text()
    content["reading_order"] = 2
    actual, ledger = apply(page(blocks=[sentinel(), invalid, content]), source())
    assert actual["blocks"][0]["text"] == "Organic Honey"
    assert ledger["picture_scope"]["excluded_picture_region_ids"] == []


@pytest.mark.parametrize("pixels", [None, {"original_pdf": False, "transmitted_picture_refs": ["pdf/images/page.png"]},
    {"original_pdf": "true", "transmitted_picture_refs": []}])
def test_absent_source_pixels_or_only_generic_full_page_cannot_authorize_exclusion(pixels):
    actual, ledger = apply(page(blocks=[sentinel(), picture_text()]), source(), pixels=pixels)
    assert actual["blocks"][0]["text"] == "Organic Honey"
    assert "picture_scope_source_pixels_unavailable" in ledger["flags"]


def test_original_pdf_is_a_recorded_source_pixel_input():
    actual, ledger = apply(page(blocks=[sentinel(), picture_text()]), source(),
        pixels={"original_pdf": True, "transmitted_picture_refs": []})
    assert actual["blocks"] == [] and ledger["flags"] == []


def test_empty_failed_ocr_and_unknown_or_missing_assessment_remain_unresolved():
    src = source(visual_coverage={"status": "failed", "regions": [], "occurrences": [], "errors": [{"stage": "OCR"}]})
    for blocks in ([sentinel("unknown")], []):
        actual, ledger = apply(page(blocks=blocks), src)
        assert actual["status"] == "partial"
        assert "picture_usefulness_unresolved" in ledger["flags"]
        checked = audit_page(actual, src, ledger)
        assert "picture_usefulness_unresolved" in checked["flags"]
        assert "visual_ocr_inconclusive" in checked["flags"]
        assert src["source_images"][0]["ref"] == REF


def test_document_scan_is_not_subject_to_sentence_threshold_even_for_one_heading():
    src = source()
    src["picture_scope_candidates"][0]["candidate_kind"] = "document_scan"
    actual, ledger = apply(page(blocks=[picture_text("Introduction", reading_order=0)]), src, pixels=None)
    assert actual["blocks"][0]["text"] == "Introduction"
    assert ledger["flags"] == []
    assert picture_scope_consensus_issues([], src) == []


def test_short_chart_labels_and_data_are_preserved_despite_negative_picture_claim():
    src = source()
    src["visual_requirements"] = [{"kind": "chart_table", "requirement_id": "C1", "bbox": dict(BOX), "source_region_ids": ["I1"]}]
    table = chart_table()
    table.update(reading_order=1, source_region_ids=["I1"], source_image_ref=REF)
    actual, ledger = apply(page(blocks=[sentinel(), table]), src)
    assert actual["blocks"][0]["table"] == table["table"]
    assert "picture_scope_protected_source" in ledger["flags"]
    assert ledger["picture_scope"]["excluded_picture_region_ids"] == []


def test_all_source_table_candidate_geometry_is_protected_even_when_grid_uncertain():
    src = source()
    src["table_detection_candidates"] = [{"table_id": "T1", "bbox": dict(BOX), "structure_supplied": False, "uncertainty_notes": ["Uncertain grid"]}]
    actual, ledger = apply(page(blocks=[sentinel(), picture_text("kg 7")]), src)
    assert actual["blocks"][0]["text"] == "kg 7"
    assert "picture_scope_protected_source" in ledger["flags"]


def test_meaningful_data_diagram_requires_no_complete_sentence():
    content = picture_text("A → B")
    content["block_type"] = "diagram"
    actual, ledger = apply(page(blocks=[sentinel("data_graphic"), content]), source())
    assert actual["blocks"][0]["text"] == "A → B" and ledger["flags"] == []


def test_grouped_vector_scope_owns_tight_source_path_not_unassigned_or_padded_glyphs():
    src = source()
    src["source_regions"][0].update(region_id="PIC1", kind="picture_scope_candidate")
    src["picture_scope_candidates"][0].update(picture_region_id="PIC1", candidate_kind="vector_graphic", owned_region_ids=["VR1"])
    child = {"region_id": "VR1", "kind": "visual_region", "bbox": {"x0":14,"y0":94,"x1":206,"y1":256},"text":""}
    other = {"region_id": "VR2", "kind": "visual_region", "bbox": {"x0":210,"y0":100,"x1":240,"y1":130},"text":""}
    src["source_regions"] += [child,other]
    src["visual_coverage"] = {"status":"prepared","occurrences":[],"regions":[
        {"region_id":"VR1","kind":"compact_vector_mark","bbox":child["bbox"],"source_bbox":dict(BOX),"requires_source_review":True},
        {"region_id":"VR2","kind":"compact_vector_mark","bbox":other["bbox"],"requires_source_review":True}]}
    marker=sentinel(picture_region_id="PIC1")
    marker["source_region_ids"]=["PIC1"]
    actual, ledger=apply(page(blocks=[marker]),src)
    assert ledger["picture_scope"]["excluded_owned_region_ids"] == ["PIC1","VR1"]
    check=audit_page(actual,src,ledger)
    assert [r["region_id"] for r in check["visual_coverage"]["uncertain_regions"]] == ["VR2"]
    assert "unresolved_compact_visual_region" in check["flags"]


def test_native_ids_cannot_be_owned_or_removed_from_source_coverage():
    src=source()
    native=region("N1","The native source sentence remains mandatory.",30,150,width=150)
    src["source_regions"].append(native)
    src["native_text"]=native["text"]
    src["picture_scope_candidates"][0]["owned_region_ids"]=["N1"]
    actual,ledger=apply(page(blocks=[sentinel()]),src)
    assert "N1" not in ledger["picture_scope"]["excluded_owned_region_ids"]
    assert "native_text_disagreement" in audit_page(actual,src,ledger)["flags"]


def test_scoped_picture_ocr_occurrences_are_removed_but_unassigned_locations_remain_required():
    src=source()
    inside={"x0":40,"y0":150,"x1":80,"y1":170}
    outside={"x0":220,"y0":150,"x1":260,"y1":170}
    for rid,box in [("VR1",inside),("VL-one",inside),("VR2",outside),("VL-two",outside)]:
        src["source_regions"].append({"region_id":rid,"kind":"visual_ocr_location" if rid.startswith("VL") else "visual_region","text":"","bbox":box})
    src["picture_scope_candidates"][0]["owned_region_ids"]=["VR1","VL-one"]
    occurrences=[]
    for i,(rid,loc,box) in enumerate([("VR1","VL-one",inside),("VR2","VL-two",outside)],1):
        occurrences.append({"occurrence_id":f"VO{i}","location_id":loc,"text":"Acme","bbox":box,
            "covered_by_native":False,"recognition_status":"consistent_ocr_observation",
            "visual_region_ids":[rid],"source_region_ids":[rid,loc],"source_image_refs":[REF]})
    src["visual_coverage"]={"status":"prepared","regions":[],"occurrences":occurrences}
    actual,ledger=apply(page(blocks=[sentinel()]),src)
    src["visual_policy_diagnostics"]=ledger
    checked=occurrence_location_coverage(actual,src)
    assert checked["supported_source_location_count"]==1
    assert checked["missing_occurrences"][0]["location_id"]=="VL-two"
    assert checked["scope_excluded_occurrence_ids"]==["VO1"]
    visual=audit_visual_coverage(actual,src)
    assert visual["comparisons"][0]["source_visual_occurrences"]==1
    assert visual["scope_excluded_occurrence_ids"]==["VO1"]


def test_classifier_uncertainty_or_nonvisual_extraction_method_cannot_authorize_exclusion():
    for changes in [{"uncertainty_notes":["The source wording may contain a sentence."]},{"extraction_method":"ocr"}]:
        marker=sentinel()
        marker.update(changes)
        actual,ledger=apply(page(blocks=[marker,picture_text()]),source())
        assert actual["status"]=="partial" and actual["blocks"][0]["text"]=="Organic Honey"
        assert ledger["picture_scope"]["excluded_picture_region_ids"]==[]


@pytest.mark.parametrize("protection", ["native", "chart", "table", "none"])
def test_parent_tile_exclusion_keeps_protected_location_even_when_all_views_are_excluded(protection):
    src=source()
    box={"x0":40,"y0":150,"x1":90,"y1":170}
    src["source_regions"].extend([{"region_id":"VR1","kind":"visual_region","bbox":dict(BOX),"text":""},
        {"region_id":"VL-one","kind":"visual_ocr_location","bbox":box,"text":""}])
    src["picture_scope_candidates"][0]["owned_region_ids"]=["VR1"]
    if protection=="native":
        src["source_regions"].append(region("N1","Required native words.",40,150,width=50,size=20))
    elif protection=="chart":
        src["visual_requirements"]=[{"kind":"chart_table","requirement_id":"C1","bbox":box,"source_region_ids":[]}]
    elif protection=="table":
        src["table_detection_candidates"]=[{"table_id":"T1","bbox":box,"structure_supplied":False,"uncertainty_notes":[]}]
    occurrence={"occurrence_id":"VO1","location_id":"VL-one","text":"Required native words.","bbox":box,
        "covered_by_native":False,"recognition_status":"consistent_ocr_observation","visual_region_ids":["VR1"],
        "source_region_ids":["VR1","VL-one"],"source_image_refs":[REF]}
    src["visual_coverage"]={"status":"prepared","regions":[],"occurrences":[occurrence]}
    scope={"excluded_owned_region_ids":["VR1"],"excluded_picture_region_ids":["I1"],"unresolved_picture_region_ids":[],
        "version":"test-source-scope","flags":[]}
    checked=occurrence_location_coverage(page(blocks=[]),src,picture_scope=scope)
    assert checked["supported_source_location_count"]==(0 if protection=="none" else 1)
    assert checked["scope_excluded_occurrence_ids"]==(["VO1"] if protection=="none" else [])


def test_picture_consensus_accepts_equivalent_negative_eligibility_but_not_unknown_or_data():
    src=source()
    a,b=page(blocks=[sentinel()]),page(blocks=[sentinel("no_text")])
    assert picture_scope_consensus_issues([a,b],src,picture_scope_input=PIXELS)==[]
    for other in [page(blocks=[sentinel("unknown")]),page(blocks=[sentinel("data_graphic")]),page(blocks=[])]:
        issues=picture_scope_consensus_issues([a,other],src,picture_scope_input=PIXELS)
        assert any(i["flag"]=="picture_scope_consensus_unresolved" for i in issues)
    assert picture_scope_consensus_issues([a],src,picture_scope_input=PIXELS)


@pytest.mark.parametrize("version", [1,2,3])
def test_legacy_rules_never_apply_sentence_threshold_or_remove_scope_diagnostics(version):
    value=page(blocks=[sentinel(),picture_text()])
    actual,ledger=apply(value,source(),version=version)
    assert len(actual["blocks"])==2
    assert actual["blocks"][1]["text"]=="Organic Honey"
    assert "picture_scope" not in ledger


@pytest.mark.parametrize("field,value", [("source_image_sha256",123),("source_image_ref",[]),("candidate_kind",[]),
    ("bbox",{"x0":float("nan"),"y0":1,"x1":5,"y1":6}),("owned_region_ids",None)])
def test_malformed_prepared_inventory_is_unresolved_without_crashing_or_deleting_content(field,value):
    src=source()
    src["picture_scope_candidates"][0][field]=value
    actual,ledger=apply(page(blocks=[sentinel(),picture_text()]),src)
    assert actual["blocks"][0]["text"]=="Organic Honey"
    assert "picture_scope_inventory_invalid" in ledger["flags"]
