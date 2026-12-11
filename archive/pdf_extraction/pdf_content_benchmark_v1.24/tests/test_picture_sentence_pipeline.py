"""Offline rules4 integration through real PDF preparation, transport and assembly."""
from copy import deepcopy
from io import BytesIO
from itertools import count
import json
from pathlib import Path
from types import SimpleNamespace

from PIL import Image, ImageDraw
import pymupdf as fitz
import pytest

from pdf_content_benchmark.config import ModelParameters, PreparationConfiguration
from pdf_content_benchmark.storage import atomic_json, digest, utc_now
from pdf_content_benchmark.two_pass import _picture_scope_issues, initialize_workflow, run_two_pass, save_workflow, verify_pages
from .conftest import FakeClient, FakeResponse, block, page
from .test_visual_output_policy import chart_table


def source_pdf(*,qualifying=False,total_pages=1):
    picture=Image.new("RGB",(200,200),"lightgray")
    ImageDraw.Draw(picture).text((20,20),"BRAND",fill="black")
    if qualifying:
        ImageDraw.Draw(picture).text((20,60),"The source says this works.",fill="black")
    stream=BytesIO();picture.save(stream,format="PNG")
    with fitz.open() as document:
        source=document.new_page(width=400,height=500)
        source.insert_text((30,40),"Native document sentence stays unchanged.")
        source.insert_image(fitz.Rect(40,120,160,260),stream=stream.getvalue())
        source.insert_text((50,240),"Native overlay sentence remains.")
        source.insert_text((245,70),"Harvest (kg)")
        source.draw_rect(fitz.Rect(260,100,300,180),fill=(.2,.4,.8))
        source.insert_text((260,95),"5")
        source.insert_text((245,195),"January")
        for number in range(2,total_pages+1):
            document.new_page(width=400,height=500).insert_text((30,40),f"Unattempted source page {number}.")
        return document.tobytes()


class ScopeClient(FakeClient):
    def __init__(self, classifications, *, invalid_second_marker=False):
        super().__init__()
        self.classifications=classifications
        self.indices=count()
        self.invalid_second_marker=invalid_second_marker

    def create(self,**payload):
        index=next(self.indices)
        self.requests.append(deepcopy(payload))
        metadata=json.loads(payload["input"][0]["content"][0]["text"])
        assert metadata["content_rules_version"]==4
        candidates=metadata["picture_scope_candidates"]
        assert len(candidates)==1
        candidate=candidates[0]
        ref=next(image["ref"] for image in metadata["allowed_source_images"] if image["kind"]=="page")
        native={region["text"].strip():region["region_id"] for region in metadata["known_regions"] if region.get("kind")=="native_line"}
        content=[block(text,block_id=f"N{i}",source_region_ids=[native[text]]) for i,text in enumerate((
            "Native document sentence stays unchanged.","Native overlay sentence remains."))]
        content.append(block("Harvest (kg)",block_id="H1",block_type="heading",
            source_region_ids=[native["Harvest (kg)"]],source_image_ref=ref,visual_extraction_notes="Chart title: T1"))
        chart=chart_table("5",units="kg",series="")
        chart["source_image_ref"]=ref
        chart["source_region_ids"]=[native["5"],native["January"]]
        chart["table"]["cells"][4]["text"]="January"
        content.append(chart)
        # The raw model mistakenly includes incidental picture text. Local scope
        # gating must remove it while preserving the native overlay in the same view.
        content.append(block("BRAND",block_id="INCIDENTAL",extraction_method="vision",
            source_region_ids=[candidate["picture_region_id"]],source_image_ref=candidate["source_image_ref"]))
        classification=self.classifications[index] if index<len(self.classifications) else "incidental_text"
        if classification=="sentence_text":
            content.append(block("The source says this works.",block_id="PICTURE_SENTENCE",extraction_method="vision",
                source_region_ids=[candidate["picture_region_id"]],source_image_ref=candidate["source_image_ref"]))
        diagnostic={"picture_region_id":candidate["picture_region_id"],"classification":classification,
            "sentence_quotes":["The source says this works."] if classification=="sentence_text" else [],
            "reason":"Literal source-sentence evidence supplied." if classification=="sentence_text" else "No qualifying picture sentence was established.",
            "source_image_sha256":candidate["source_image_sha256"]}
        if self.invalid_second_marker and index==1:
            diagnostic["source_image_sha256"]="b"*64
        content.append(block("",block_id="SCOPE",block_type="other",extraction_method="vision",
            source_region_ids=[candidate["picture_region_id"]],source_image_ref=candidate["source_image_ref"],
            visual_extraction_notes="Picture scope v1: "+json.dumps(diagnostic)))
        for order,value in enumerate(content):value["reading_order"]=order
        output=page(blocks=content)
        if payload["text"]["format"]["name"]=="PageVerification":
            output={"pdf_page_number":1,"decision":"corrected","reason":"Source inspected independently.",
                "source_evidence":[native["Native document sentence stays unchanged."]],
                "remaining_uncertainties":[],"corrected_page":output}
        response=FakeResponse(output,payload["model"])
        response.id=f"scope-response-{index}"
        return response


def run_fixture(tmp_path,entry,classifications,*,qualifying=False,invalid_second_marker=False):
    client=ScopeClient(classifications,invalid_second_marker=invalid_second_marker)
    run=run_two_pass(pdf_bytes=source_pdf(qualifying=qualifying),filename="source-graphic.pdf",entry=entry,
        output_root=tmp_path,parameters=ModelParameters(reasoning_effort="low",attempts=1),
        pdf_configuration=PreparationConfiguration(content_rules_version=4,ocr=False,visual_ocr=False),
        client_factory=lambda *args:client,auto_verify=False)
    directory=Path(run["directory"])
    prepared=json.loads((directory/"pdf/pages/00001.json").read_text())
    return run,client,prepared,directory


@pytest.mark.parametrize("classifications",[("incidental_text","incidental_text"),("incidental_text","no_text")])
def test_rules4_raw_scope_diagnostics_are_archived_without_marker_or_incidental_content_leaks(tmp_path,entry,classifications):
    run,client,prepared,directory=run_fixture(tmp_path,entry,classifications)
    assert len(client.requests)==2
    assert client.requests[0]["input"]==client.requests[1]["input"]
    assert run["prompt"]["version"]=="faithful-transcription-v7.1"
    assert _picture_scope_issues(run,1,prepared)==[]
    candidate=prepared["picture_scope_candidates"][0]
    for model in run["models"]:
        raw=model["calls"][0]["parsed_response"]
        assert any(b["visual_extraction_notes"] and b["visual_extraction_notes"].startswith("Picture scope v1: ") for b in raw["blocks"])
        assert any(b["text"]=="BRAND" for b in raw["blocks"])
        authoritative=model["document"]["pages"][0]
        assert not any(b["text"]=="BRAND" for b in authoritative["blocks"])
        assert "Picture scope v1:" not in json.dumps(authoritative)
        assert any(b["text"]=="Native overlay sentence remains." for b in authoritative["blocks"])
        chart=next(b["table"] for b in authoritative["blocks"] if b["table"])
        assert [c["text"] for c in chart["cells"] if c["row"]==1]==["January","","5","kg"]
        ledger=model["visual_policy"]["pages"]["1"]
        assessment=ledger["picture_scope"]["decisions"][candidate["picture_region_id"]]
        assert assessment["candidate"]["source_image_sha256"]==candidate["source_image_sha256"]
        assert candidate["source_image_ref"] in ledger["picture_scope_input"]["transmitted_picture_refs"]
        assert ledger["picture_scope_diagnostic_blocks"]
        assert ledger["picture_scope"]["human_reviewed"] is False
        assert ledger["picture_scope"]["fidelity_certified"] is False
    assembled=json.loads((directory/"assembled.json").read_text())
    assert "Picture scope v1:" not in json.dumps(assembled)
    assert not any(b["text"]=="BRAND" for p in assembled["pages"] for b in p["blocks"])
    assert any(b["text"]=="Native overlay sentence remains." for p in assembled["pages"] for b in p["blocks"])


def test_one_source_sentence_qualifies_entire_picture_including_short_picture_label(tmp_path,entry):
    run,client,prepared,_=run_fixture(tmp_path,entry,("sentence_text","sentence_text"),qualifying=True)
    assert len(client.requests)==2 and _picture_scope_issues(run,1,prepared)==[]
    for model in run["models"]:
        blocks=model["document"]["pages"][0]["blocks"]
        assert any(b["text"]=="The source says this works." for b in blocks)
        assert any(b["text"]=="BRAND" for b in blocks)
        assert any(b["text"]=="Native overlay sentence remains." for b in blocks)
        assert "Picture scope v1:" not in json.dumps(blocks)
        scope=model["visual_policy"]["pages"]["1"]["picture_scope"]
        assert scope["excluded_picture_region_ids"]==[]
        decision=scope["decisions"][prepared["picture_scope_candidates"][0]["picture_region_id"]]
        assert decision["classification"]=="sentence_text" and decision["valid"]


@pytest.mark.parametrize("bad",["unknown","missing","wrong_hash"])
def test_single_valid_primary_scope_assessment_cannot_become_automatic_exclusion(tmp_path,entry,bad):
    classifications=("incidental_text","unknown")
    run,_,prepared,_=run_fixture(tmp_path,entry,classifications)
    if bad!="unknown":
        call=run["models"][1]["calls"][0]
        sentinel=next(b for b in call["parsed_response"]["blocks"] if (b["visual_extraction_notes"] or "").startswith("Picture scope v1: "))
        if bad=="missing":call["parsed_response"]["blocks"].remove(sentinel)
        else:
            value=json.loads(sentinel["visual_extraction_notes"].split(": ",1)[1]);value["source_image_sha256"]="b"*64
            sentinel["visual_extraction_notes"]="Picture scope v1: "+json.dumps(value)
        # Do not let the raw policy ledger supply a different archived sentinel.
        run["models"][1]["visual_policy"]["pages"]["1"]={}
    assert _picture_scope_issues(run,1,prepared)
    assert run["workflow"]["selections"]["1"]["accepted"] is False


def test_verifier_cannot_override_unknown_primary_scope_with_its_own_clean_assessment(tmp_path,entry):
    run,client,_,directory=run_fixture(tmp_path,entry,("unknown","incidental_text"))
    protected=(directory/"run.json").read_bytes()
    raw_documents=deepcopy([model["document"] for model in run["models"]])
    verify_pages(run,[1],client_factory=lambda *args:client)
    assert len(client.requests)==3
    record=run["workflow"]["verifications"][0]
    assert record["decision"]["decision"]=="corrected"
    assert record["decision"]["corrected_page"]["status"]=="complete"
    assert run["workflow"]["selections"]["1"]["accepted"] is False
    assert record["acceptance_blocked"]
    assert record["source_audit"]["raw_picture_scope_consensus_issues"]
    selected=run["workflow"]["candidates"][run["workflow"]["selections"]["1"]["candidate_id"]]["pages"][0]
    assert selected["status"]=="partial"
    assert any(note.startswith("Verification picture scope:") for note in selected["uncertainty_notes"])
    assert (directory/"run.json").read_bytes()==protected
    assert [model["document"] for model in run["models"]]==raw_documents


@pytest.mark.parametrize("invalid_marker",[False,True])
def test_actual_verifier_request_includes_source_bound_primary_assessments_and_rejects_invalid_one(tmp_path,entry,invalid_marker,monkeypatch):
    # Legacy inventories keep strict literal model-reported hash checks.
    from pdf_content_benchmark import pdf_processing
    monkeypatch.setattr(pdf_processing,"PICTURE_SCOPE_INVENTORY_VERSION","measured-picture-scope-inventory-v2")
    run,client,_,directory=run_fixture(tmp_path,entry,("incidental_text","incidental_text"),
        invalid_second_marker=invalid_marker)
    original=(directory/"run.json").read_bytes()
    primary=deepcopy(client.requests[0])
    verify_pages(run,[1],client_factory=lambda *args:client)
    request=client.requests[-1]
    assert len(client.requests)==3
    assert request["input"][:-1]==primary["input"]
    assert request["instructions"]==run["workflow"]["configuration"]["verification_prompt_text"]
    review=json.loads(request["input"][-1]["content"][0]["text"].split("\n",1)[1])
    evidence=review["raw_picture_scope_review"]
    assert evidence["version"]=="source-bound-picture-scope-review-v1"
    assert evidence["human_reviewed"] is False and evidence["fidelity_certified"] is False
    assert evidence["source_text_absence_certified"] is False
    assert len(evidence["raw_primary_assessments"])==2
    assert evidence["required_picture_region_ids"]
    assert "Picture scope v1:" not in json.dumps(review["candidate_a"])
    assert "Picture scope v1:" not in json.dumps(review["candidate_b"])
    by_case={model["case_id"]:model for model in run["models"]}
    available=0
    for supplied in evidence["raw_primary_assessments"]:
        call=by_case[supplied["case_id"]]["calls"][0]
        raw=[b for b in call["parsed_response"]["blocks"] if
            (b["visual_extraction_notes"] or "").startswith("Picture scope v1: ")]
        marker=json.loads(raw[0]["visual_extraction_notes"].split(": ",1)[1])
        assert supplied["call_id"]==call["call_id"] and supplied["response_id"]==call["response_id"]
        assert supplied["input_sha256"]==call["input_sha256"]==run["input_manifest"][0]["input_sha256"]
        assert supplied["instructions_sha256"]==call["instructions_sha256"]==digest(run["prompt"]["text"].encode())
        if marker["source_image_sha256"]=="b"*64:
            assert supplied["availability"]=="unavailable" and supplied["diagnostic_blocks"]==[]
            assert "picture_scope_assessment_invalid" in supplied["assessment_flags"]
        else:
            assert supplied["availability"]=="available" and supplied["diagnostic_blocks"]==raw
            available+=1
    assert available==(1 if invalid_marker else 2)
    assert bool(evidence["server_consensus_issues"]) is invalid_marker
    if invalid_marker:
        assert run["workflow"]["selections"]["1"]["accepted"] is False
    record=run["workflow"]["verifications"][0]
    assert record["picture_scope_review_payload_version"]==evidence["version"]
    assert record["picture_scope_review_payload_sha256"]==digest(evidence)
    assert (directory/"run.json").read_bytes()==original


@pytest.mark.parametrize("bad_provenance",["wrong_case_id","missing_response_ids"])
def test_source_scope_agreement_requires_identifiable_responses_from_both_independent_cases(tmp_path,entry,bad_provenance):
    run,_,prepared,directory=run_fixture(tmp_path,entry,("incidental_text","incidental_text"))
    assert _picture_scope_issues(run,1,prepared)==[]
    original=(directory/"run.json").read_bytes()
    altered=deepcopy(run)
    if bad_provenance=="wrong_case_id":
        altered["models"][1]["calls"][0]["case_id"]=altered["models"][0]["case_id"]
    else:
        for model in altered["models"]:
            model["calls"][0].pop("response_id")
    issues=_picture_scope_issues(altered,1,prepared)
    assert any(issue["flag"]=="picture_scope_consensus_unresolved" for issue in issues)
    assert (directory/"run.json").read_bytes()==original
    assert _picture_scope_issues(run,1,prepared)==[]


def test_actual_partial_scope_primary_driver_initializes_without_loading_unattempted_page_inputs(tmp_path,entry,monkeypatch):
    from pdf_content_benchmark import VERSION, two_pass
    from pdf_content_benchmark.pdf_processing import build_input, prepare_pdf
    from pdf_content_benchmark.prompts import instructions, prompt_version
    from pdf_content_benchmark.schemas import schema_snapshot
    from pdf_content_benchmark.validation.live_two_pass_smoke import run_primary_case

    source=source_pdf(total_pages=3)
    (tmp_path/"source.pdf").write_bytes(source)
    config=PreparationConfiguration(content_rules_version=4,ocr=False,visual_ocr=False)
    prepared,diagnostics=prepare_pdf(tmp_path/"source.pdf",tmp_path,config)
    items,kinds=build_input(prepared[0],tmp_path,config)
    schemas=schema_snapshot()
    prompt=instructions(False,config.visual_content_policy,4)
    shared={"instructions":prompt,"input":items,"schema":{"type":"json_schema","name":"PageExtraction",
        "schema":schemas["response_schema"],"strict":True}}
    fingerprint=digest(shared)
    input_file=f"inputs/{fingerprint}.json"
    atomic_json(tmp_path/input_file,shared)
    model_entry={**deepcopy(entry),"model_id":"gpt-6-luna"}
    run={"directory":str(tmp_path),"run_id":"offline-partial-scope","benchmark_version":VERSION,
        "timestamp":utc_now(),"status":"partial","document":{"document_id":"PDF-partial-fixture",
            "filename":"partial-source.pdf","pdf_sha256":digest(source),"total_pdf_pages":3,
            "bbox_coordinate_system":"PDF points, unrotated page, top-left origin"},
        "prompt":{"version":prompt_version(config.visual_content_policy,4),"text":prompt},
        "schema":schemas,"preparation_configuration":config.snapshot(),"reference":None,
        "pricing_snapshot":{"models":[model_entry]},"pdf_processing":diagnostics,"models":[],
        "input_manifest":[{"pdf_page_number":1,"input_file":input_file,"input_sha256":fingerprint,
            "input_kinds":kinds,"prepared_page_sha256":prepared[0]["prepared_page_sha256"],
            "transmitted_images":json.loads(items[0]["content"][0]["text"])["transmitted_images"]}]}
    client=ScopeClient(("incidental_text","incidental_text"))
    budget=SimpleNamespace(client=lambda *args:client)
    parameters=ModelParameters(reasoning_effort="low",attempts=1)
    for case_id in ("C0001","C0002"):
        run["models"].append(run_primary_case(run,{**model_entry,"case_id":case_id},parameters,[1],
            {1:prepared[0]},prepared,"offline",budget))
    assert len(client.requests)==2
    assert all(len(model["calls"])==1 for model in run["models"])
    assert all(model["document"]["pages"][1]["status"]=="failed" and
        model["document"]["pages"][2]["status"]=="failed" for model in run["models"])
    atomic_json(tmp_path/"run.json",run)
    before=(tmp_path/"run.json").read_bytes()
    loaded=[]
    original=two_pass._prepared_page
    def only_supplied(run,number):
        loaded.append(number)
        assert number==1,"Unattempted actual page tried to load a nonexistent frozen input"
        return original(run,number)
    monkeypatch.setattr(two_pass,"_prepared_page",only_supplied)
    initialize_workflow(run)
    save_workflow(run,exports=False)
    assert loaded==[1]
    for number in (2,3):
        row=next(row for row in run["workflow"]["comparison"] if row["pdf_page_number"]==number)
        assert "source_page_not_supplied" in row["flags"]
        assert row["review_required"]
        assert str(number) not in run["workflow"]["selections"]
        assert number in run["workflow"]["assembly"]["unresolved_pages"]
    assert len(client.requests)==2 and (tmp_path/"run.json").read_bytes()==before
