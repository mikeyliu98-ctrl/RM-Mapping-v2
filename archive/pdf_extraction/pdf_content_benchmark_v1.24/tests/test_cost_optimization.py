"""Routing, omission guards, targeted patches and actual recorded request savings."""

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path

import pymupdf as fitz
import pytest

from pdf_content_benchmark import runner, two_pass
from pdf_content_benchmark.adapters import ContentResponsesAdapter
from pdf_content_benchmark.config import ModelParameters, PreparationConfiguration
from pdf_content_benchmark.cost_optimization import OptimizationConfiguration, native_page, select_image_views
from pdf_content_benchmark.efficient import PagePatchAudit, apply_patch, run_efficient
from pdf_content_benchmark.pdf_processing import prepare_pdf
from pdf_content_benchmark.schemas import DocumentContent, PageExtraction
from pdf_content_benchmark.storage import digest
from .conftest import FakeClient, FakeResponse, block, page


def plain_pdf():
    document = fitz.open()
    for number in range(2):
        source = document.new_page()
        source.insert_text((45, 90), "Reliable source text must preserve every number, attribution and repeated word.")
        source.insert_text((45, 110), f"Annual target {75 + number}% for Bahir Dar University; do not omit this affiliation.")
        source.insert_text((290, 795), str(number+7))
    value = document.tobytes();document.close()
    return value


def config(**kwargs):
    return PreparationConfiguration(content_rules_version=5, ocr=False, visual_ocr=False,
        send_detail_crops=False, **kwargs)


def metadata(payload):
    return json.loads(next(item for item in payload["input"] if item["role"] == "user")["content"][0]["text"])


def test_native_route_zero_clients_and_lossless_page_inventory(tmp_path, entry):
    run = run_efficient(pdf_bytes=plain_pdf(), filename="plain.pdf", entry=entry, pdf_configuration=config(),
        output_root=tmp_path, page_workers=3,
        client_factory=lambda *_: pytest.fail("Reliable native pages must not create an API client"))
    summary = run["workflow"]["optimization_summary"]
    assert summary["local_native_pages"] == 2 and summary["new_api_calls"] == 0
    assert run["workflow"]["reported_usage"]["api_calls"] == 0
    document = json.loads((Path(run["directory"])/"assembled.json").read_text())
    DocumentContent.model_validate(document, strict=True)
    assert [p["pdf_page_number"] for p in document["pages"]] == [1, 2]
    assert [p["printed_page_label"] for p in document["pages"]] == ["7", "8"]
    assert all("Bahir Dar University" in str(p) and "75%" in str(document) for p in document["pages"])
    assert all(p["api_input_transmitted"] is False for p in run["input_manifest"])
    assert two_pass.load_workflow(run["directory"])["workflow"]["delivery"]["failed_pages"] == []


@pytest.fixture
def prepared(tmp_path):
    source=tmp_path/"source.pdf";source.write_bytes(plain_pdf())
    return prepare_pdf(source, tmp_path, config())[0][0]


@pytest.mark.parametrize("update", [
    {"native_reliable": False}, {"ocr_required": True}, {"image_count": 1},
    {"visual_requirements": [{"kind": "chart"}]}, {"table_detection_candidates": [{"table_id": "T1"}]},
    {"source_rotation": 90}, {"errors": [{"stage": "image_detection"}]},
    {"visual_coverage": {"occurrences": [{"text": "Unread source text", "covered_by_native": False}]}},
    {"visual_coverage": {"regions": [{"requires_source_review": True}]}},
])
def test_native_gate_routes_scans_tables_and_unknown_content_to_model(prepared, update):
    candidate, route = native_page({**prepared, **update}, config())
    assert candidate is None and route["route"] == "model" and route["reasons"]


def test_native_gate_rejects_duplicate_reading_positions(prepared):
    prepared["source_regions"][1]["reading_order"] = prepared["source_regions"][0]["reading_order"]
    assert native_page(prepared, config())[0] is None


def test_selective_images_preserve_resolution_picture_contract_and_unknown_measurements():
    def image(ref, box, pixels, kind="detail_crop"):
        return {"ref":ref,"bbox":dict(zip(("x0","y0","x1","y1"),box)),"kind":kind,
            **({"pixel_width":pixels[0],"pixel_height":pixels[1]} if pixels else {})}
    views=[image("page",(0,0,100,100),(200,200),"page"),
        image("picture",(10,10,80,80),(280,280)),
        image("covered",(20,20,50,50),(120,120)),
        image("small-glyphs",(20,20,50,50),(240,240)),
        image("unknown",(20,20,50,50),None),
        image("different-source-position",(80,80,100,100),(160,160))]
    selected, receipt=select_image_views({"picture_scope_candidates":[{"source_image_ref":"picture"}]},views)
    assert {v["ref"] for v in selected}=={"page","picture","small-glyphs","unknown","different-source-position"}
    assert receipt["omitted_views"][0]["ref"]=="covered"
    assert views[2]["pixel_width"]==120


def test_explicit_cache_marks_only_stable_instructions(tmp_path):
    class Client(FakeClient):
        def create(self,**payload):
            self.requests.append(payload)
            assert payload["input"][0]["role"]=="developer"
            return FakeResponse(page(),payload["model"])
    client=Client();calls=[]
    adapter=ContentResponsesAdapter(client=client,model_id="gpt-6-luna",parameters=ModelParameters(cache_strategy="shared_prefix"),
        run_directory=tmp_path,calls=calls,errors=[])
    unique=[{"role":"user","content":[{"type":"input_text","text":"Unique document text"}]}]
    adapter.call(input_items=unique,output_model=PageExtraction,instructions="Shared instructions")
    request=client.requests[0]
    assert "instructions" not in request
    assert request["extra_body"]["prompt_cache_options"]=={"mode":"explicit","ttl":"30m"}
    assert request["input"][0]["content"][0]["prompt_cache_breakpoint"]=={"mode":"explicit"}
    assert request["input"][1:]==unique and "prompt_cache_breakpoint" not in unique[0]["content"][0]
    assert calls[0]["cache_policy"]["unique_page_payload_cached"] is False


def proposal(base, **updates):
    return {"pdf_page_number":base["pdf_page_number"],"base_page_sha256":digest(base),"decision":"corrected",
        "reason":"Source-supported correction", "source_evidence":["N00001"],"remaining_uncertainties":[],"changes":[],**updates}


def response_proposal(base, **updates):
    """Content-only API fixture; Python owns request identity."""
    return {k:v for k,v in proposal(base, **updates).items() if k not in {"pdf_page_number", "base_page_sha256"}}


def test_patch_preserves_unmodified_blocks_and_rejects_source_text_loss(prepared):
    base=native_page(prepared,config())[0]
    changed=deepcopy(base["blocks"][0]);changed["block_type"]="heading";changed["heading_level"]=1
    operation={"operation":"replace_block","target_block_id":changed["block_id"],"replacement":changed,
        "row":None,"column":None,"text":None,"source_region_ids":["N00001"],"uncertainty_notes":[]}
    manifest={"pdf_page_number":1,"input_kinds":{"native_text":True,"ocr_text":False,"page_images":False,"original_pdf":False},"transmitted_images":[]}
    proposed=proposal(base,changes=[operation])
    fixed,_=apply_patch(base,proposed,prepared,manifest,config())
    assert fixed["blocks"][1:]==base["blocks"][1:]
    assert fixed["blocks"][0]["text"]==base["blocks"][0]["text"]
    assert base["blocks"][0]["block_type"]!="heading"
    operation["replacement"]["text"]="A much shorter text"
    with pytest.raises(ValueError,match="omit additional"):
        apply_patch(base,proposal(base,changes=[operation]),prepared,manifest,config())


@pytest.mark.parametrize("mutate", ["hash", "page", "evidence", "target"])
def test_patch_rejects_wrong_candidate_page_evidence_or_target(prepared,mutate):
    base=native_page(prepared,config())[0]
    operation={"operation":"replace_cell","target_block_id":"does-not-exist","replacement":None,
        "row":0,"column":0,"text":"7", "source_region_ids":[],"uncertainty_notes":[]}
    value=proposal(base,changes=[operation])
    if mutate=="hash": value["base_page_sha256"]="changed"
    if mutate=="page": value["pdf_page_number"]=2
    if mutate=="evidence": value["source_evidence"]=["N99999"]
    with pytest.raises(ValueError):
        apply_patch(base,value,prepared,{"pdf_page_number":1,"input_kinds":{"native_text":True}},config())


def test_single_extraction_and_targeted_audit_deliver_with_no_human_queue(tmp_path,entry):
    requests=[]
    class Client(FakeClient):
        def __init__(self,effort):
            super().__init__();self.effort=effort
        def create(self,**payload):
            requests.append((self.effort,payload))
            data=metadata(payload);number=data["assigned_pdf_page_number"]
            if self.effort=="high":
                review=json.loads(payload["input"][-1]["content"][0]["text"].split("\n",1)[1])
                return FakeResponse(response_proposal(review["candidate"],decision="accept",changes=[]),payload["model"])
            value=page(data["native_text"],number=number,status="partial",uncertainty_notes=["Check source paragraph"])
            return FakeResponse(value,payload["model"])
    run=run_efficient(pdf_bytes=plain_pdf(),filename="audit.pdf",entry=entry,pdf_configuration=config(),
        optimization=OptimizationConfiguration(native_first=False),native_text_priority=False,
        output_root=tmp_path,page_workers=2,verification_workers=2,
        client_factory=lambda _,params:Client(params.reasoning_effort))
    assert [effort for effort,_ in requests].count("low")==2
    assert [effort for effort,_ in requests].count("high")==2
    assert run["workflow"]["delivery"]["delivered_pages"]==[1,2]
    assert run["workflow"]["delivery"]["pending_human_review_pages"]==[]
    assert run["workflow"]["optimization_summary"]["second_extraction_passes"]==0
    assert two_pass.load_workflow(run["directory"])["workflow"]["delivery"]["failed_pages"]==[]


def test_comparison_retains_two_independent_identical_passes(tmp_path,entry):
    run=two_pass.run_two_pass(pdf_bytes=plain_pdf(),filename="comparison.pdf",entry=entry,
        pdf_configuration=config(),output_root=tmp_path,client_factory=lambda *_:FakeClient(),auto_verify=False)
    assert len(run["models"])==2 and run["models"][0]["input_manifest"]==run["models"][1]["input_manifest"]
    assert "optimization" not in run and all(len(model["calls"])==2 for model in run["models"])


def test_corrected_audit_restores_affiliation_and_is_replayable(tmp_path,entry):
    class Client(FakeClient):
        def __init__(self,effort):
            super().__init__();self.effort=effort
        def create(self,**payload):
            data=metadata(payload);number=data["assigned_pdf_page_number"]
            if self.effort=="low":
                # A realistic omission must trigger the source check.
                text=data["native_text"].replace("Bahir Dar University", "")
                return FakeResponse(page(text,number=number),payload["model"])
            review=json.loads(payload["input"][-1]["content"][0]["text"].split("\n",1)[1])
            base=review["candidate"]
            replacement=deepcopy(base["blocks"][0]);replacement["text"]=data["native_text"]
            replacement["source_region_ids"]=[r["region_id"] for r in data["known_regions"] if r["kind"]=="native_line"]
            change={"operation":"replace_block","target_block_id":replacement["block_id"],"replacement":replacement,
                "row":None,"column":None,"text":None,"source_region_ids":replacement["source_region_ids"],"uncertainty_notes":[]}
            return FakeResponse(response_proposal(base,changes=[change]),payload["model"])
    run=run_efficient(pdf_bytes=plain_pdf(),filename="affiliation.pdf",entry=entry,pdf_configuration=config(),
        optimization=OptimizationConfiguration(native_first=False),native_text_priority=False,
        output_root=tmp_path,page_workers=2,client_factory=lambda _,params:Client(params.reasoning_effort))
    state=run["workflow"]
    assert len(state["verifications"])==2
    assert all(v["status"]=="accepted" for v in state["verifications"])
    assert all("Bahir Dar University" in str(p) for p in state["assembly"]["document"]["pages"])
    assert all("Bahir Dar University" not in str(p) for p in run["models"][0]["document"]["pages"])
    loaded=two_pass.load_workflow(run["directory"])
    assert loaded["workflow"]["assembly"]["document"]==state["assembly"]["document"]
    candidate=next(key for key in state["candidates"] if key.startswith("EP"))
    state["candidates"][candidate]["pages"][0]["blocks"][0]["text"]="Tampered content"
    with pytest.raises(ValueError,match="replayed"):
        two_pass.save_workflow(run)


def test_audit_failure_does_not_stop_other_pages(tmp_path,entry):
    class Client(FakeClient):
        def __init__(self,effort):
            super().__init__();self.effort=effort
        def create(self,**payload):
            data=metadata(payload);number=data["assigned_pdf_page_number"]
            if self.effort=="low":
                return FakeResponse(page(data["native_text"],number=number,status="partial",uncertainty_notes=["Check paragraph"]),payload["model"])
            if number==1: raise TimeoutError("Fixture audit timeout")
            review=json.loads(payload["input"][-1]["content"][0]["text"].split("\n",1)[1])
            return FakeResponse(response_proposal(review["candidate"],decision="accept"),payload["model"])
    run=run_efficient(pdf_bytes=plain_pdf(),filename="fallback.pdf",entry=entry,pdf_configuration=config(),
        optimization=OptimizationConfiguration(native_first=False),native_text_priority=False,
        output_root=tmp_path,page_workers=2,client_factory=lambda _,params:Client(params.reasoning_effort))
    by_page={v["pdf_page_number"]:v for v in run["workflow"]["verifications"]}
    assert by_page[1]["status"]=="failed" and len(by_page[1]["calls"])==1
    assert by_page[2]["status"]!="failed"
    assert run["workflow"]["delivery"]["delivered_pages"]==[1,2]
    assert not run["workflow"]["delivery"]["human_review_required"]


def test_efficient_batch_uses_same_confirmation_and_shared_pools(tmp_path,entry):
    from pdf_content_benchmark import batch
    from .test_document_batches import settings, uploads
    plan_settings=settings(entry,two_pass=False,workflow_mode="efficient-content-v1",
        optimization=OptimizationConfiguration().snapshot(),pdf_configuration=config(preparation_workers=2).snapshot())
    documents=uploads(plain_pdf())
    plan=batch.make_plan(documents,plan_settings)
    assert plan["cost_preview"]["maximum_request_attempts"]==8  # Four extraction + four possible audits.
    result=batch.run_batch(documents=documents,plan=plan,confirmation=batch.confirm_plan(plan),output_root=tmp_path,
        client_factory=lambda *_:pytest.fail("All four pages should be local"))
    assert result["status"]=="completed"
    assert all(row["tokens"]["api_calls"]==0 for row in result["documents"])
    assert all(row["delivered_pages"]==[1,2] for row in result["documents"])


def test_cell_correction_keeps_geometry_spans_neighbors_and_clears_only_its_diagnostic(prepared):
    base=native_page(prepared,config())[0]
    table=deepcopy(base["blocks"][0]);table["block_type"]="table";table["text"]=""
    cells=[{"row":0,"column":column,"text":text,"row_span":1,"column_span":1,
        "is_header":False,"bbox":None,"uncertainty_notes":["Unreadable source cell"] if column==0 else []}
        for column,text in enumerate([base["blocks"][0]["text"],"Existing neighbor"])]
    table["table"]={"row_count":1,"column_count":2,"cells":cells,"uncertainty_notes":[]}
    table["uncertainty_notes"]=["Table cell (0, 0) requires review","Keep other source warning"]
    base["blocks"][0]=table
    change={"operation":"replace_cell","target_block_id":table["block_id"],"replacement":None,
        "row":0,"column":0,"text":cells[0]["text"],"source_region_ids":["N00001"],"uncertainty_notes":[]}
    fixed,_=apply_patch(base,proposal(base,changes=[change]),prepared,
        {"pdf_page_number":1,"input_kinds":{"native_text":True}},config())
    actual=fixed["blocks"][0]
    assert actual["table"]["cells"][1]==cells[1]
    assert actual["table"]["cells"][0]["row_span"]==1 and actual["table"]["cells"][0]["bbox"] is None
    assert actual["uncertainty_notes"]==["Keep other source warning"]
    assert fixed["blocks"][1:]==base["blocks"][1:]


def test_native_route_validation_error_falls_back_without_losing_other_pages(tmp_path,entry,monkeypatch):
    from pdf_content_benchmark import cost_optimization
    original=cost_optimization.native_page
    def route(prepared,config):
        if prepared["pdf_page_number"]==1: raise ValueError("Invalid local reading-order candidate")
        return original(prepared,config)
    monkeypatch.setattr(cost_optimization,"native_page",route)
    run=run_efficient(pdf_bytes=plain_pdf(),filename="route-fallback.pdf",entry=entry,pdf_configuration=config(),
        output_root=tmp_path,page_workers=2,auto_verify=False,client_factory=lambda *_:FakeClient())
    assert len(run["models"][0]["calls"])==1
    assert run["workflow"]["delivery"]["delivered_pages"]==[1,2]
    assert run["workflow"]["optimization_summary"]["local_native_pages"]==1


def test_implicit_cache_preserves_historical_parameter_snapshot():
    from model_extraction_benchmark.config import ModelParameters as Legacy
    assert ModelParameters().snapshot()==Legacy(max_output_tokens=32000,max_split_depth=0).snapshot()
    assert ModelParameters(cache_strategy="shared_prefix").snapshot()["cache_strategy"]=="shared_prefix"
