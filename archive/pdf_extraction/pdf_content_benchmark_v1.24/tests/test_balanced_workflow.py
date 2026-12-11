"""Source occurrence safety, table relationships, handoff integrity and recovery."""

from copy import deepcopy
import json
from pathlib import Path

import pytest

from pdf_content_benchmark import two_pass
from pdf_content_benchmark.balanced import repair, structure_issues, duplicate_proof
from pdf_content_benchmark.efficient import apply_patch, LEGACY_PATCH_VERSION, PagePatchAudit
from pdf_content_benchmark.handoff import build_handoff, save_handoff
from pdf_content_benchmark.hyphenation import match_scoped_hyphens
from pdf_content_benchmark.storage import digest
from .conftest import block, page, document, FakeClient, FakeResponse
from .test_cost_optimization import plain_pdf, config, proposal, response_proposal, metadata


def cell(row, column, text, span=1):
    return {"row":row,"column":column,"text":text,"row_span":span,"column_span":1,
        "is_header":False,"bbox":None,"uncertainty_notes":[]}


def grouped_table():
    headings = [block(text, block_id=f"H{i}", order=i, block_type="heading", heading_level=1)
        for i,text in enumerate(["First source section", "Second source section"])]
    table = block("Table annotation", block_id="T", order=2, block_type="table", source_region_ids=["T1"],
        table={"row_count":2,"column_count":2,"cells":[cell(0,0,"First distinctive activity wording"),cell(0,1,"17.7"),
            cell(1,0,"Second distinctive activity wording"),cell(1,1,"29.2")],"uncertainty_notes":[]})
    p = page(blocks=[*headings,table])
    prepared = {"native_reliable":True,"source_regions":[],"table_detection_candidates":[{"table_id":"T1",
        "rows":[[headings[0]["text"],None],["First distinctive activity wording","17.7"],
            [headings[1]["text"],None],["Second distinctive activity wording","29.2"]],"cell_boxes":[]}]}
    return p, prepared


def test_source_heading_groups_keep_all_cells_numbers_and_annotations():
    source,prepared=grouped_table();original=deepcopy(source)
    assert structure_issues(source,prepared)
    fixed,changes=repair(source,prepared)
    assert source==original and [b["block_type"] for b in fixed["blocks"]]==["heading","table","heading","table"]
    tables=[b for b in fixed["blocks"] if b.get("table")]
    assert [[c["text"] for c in b["table"]["cells"]] for b in tables]==[
        ["First distinctive activity wording","17.7"],["Second distinctive activity wording","29.2"]]
    assert [b["text"] for b in tables]==["Table annotation",""]
    assert all(b["bbox"] is None for b in tables)
    assert not structure_issues(fixed,prepared)
    assert repair(fixed,prepared)==(fixed,[])


def test_merged_cell_crossing_section_boundary_is_never_silently_split():
    source,prepared=grouped_table()
    source["blocks"][-1]["table"]["cells"]=[cell(0,0,"First distinctive activity wording"),
        cell(1,0,"Second distinctive activity wording"),cell(0,1,"17.7",span=2)]
    assert repair(source,prepared)==(source,[])
    assert structure_issues(source,prepared)


def test_a_heading_from_another_row_group_is_not_moved_into_this_table():
    source,prepared=grouped_table();table=source["blocks"][-1]
    table["table"]["row_count"]=1;table["table"]["cells"]=table["table"]["cells"][:2]
    source["blocks"]=[source["blocks"][0],table,source["blocks"][1]]
    for i,b in enumerate(source["blocks"]):b["reading_order"]=i
    assert repair(source,prepared)==(source,[])


def test_duplicate_requires_same_source_occurrence_not_equal_words():
    a=block("Repeated wording",block_id="a",source_region_ids=["N1"])
    b=block("Repeated wording",block_id="b",order=1,source_region_ids=["N2"])
    p=page(blocks=[a,b]);prepared={"native_reliable":True,"source_regions":[
        {"region_id":identity,"kind":"native_line","text":"Repeated wording"} for identity in ["N1","N2"]]}
    assert duplicate_proof(p,b,prepared) is None
    b["source_region_ids"]=["N1"]
    assert duplicate_proof(p,b,prepared)["survivor_block_id"]=="a"


def test_hyphen_cell_geometry_and_occurrence_budget_preserve_true_omissions():
    from collections import Counter
    lines=[{"kind":"native_line","region_id":"N1","text":"Responsibil-","bbox":{"x0":0,"y0":0,"x1":60,"y1":10}},
        {"kind":"native_line","region_id":"N2","text":"ity","bbox":{"x0":0,"y0":12,"x1":20,"y1":22}}]
    tables=[{"cell_boxes":[{"x0":0,"y0":0,"x1":70,"y1":30}]}]
    expected=Counter({"Responsibil":2,"ity":2});actual=Counter({"Responsibility":1})
    fixed,changes=match_scoped_hyphens(expected,actual,lines,tables)
    assert fixed-actual==Counter({"Responsibil":1,"ity":1}) and len(changes)==1
    assert match_scoped_hyphens(expected,actual,lines,[])[0]==expected
    assert match_scoped_hyphens(expected,Counter(),lines,tables)[0]==expected


def test_complete_cell_normalization_cannot_excuse_omitted_repeated_body_word():
    from collections import Counter
    from pdf_content_benchmark.balanced import normalize_complete_cells
    source={"native_reliable":True,"source_regions":[
        {"kind":"native_line","region_id":"N1","text":"Responsibil-","bbox":{"x0":1,"y0":1,"x1":60,"y1":10}},
        {"kind":"native_line","region_id":"N2","text":"ity","bbox":{"x0":1,"y0":12,"x1":20,"y1":21}}],
        "table_detection_candidates":[{"table_id":"T1","rows":[["Responsibil-\nity"]],
            "cell_boxes":[{"x0":0,"y0":0,"x1":70,"y1":30}]}]}
    p=page(blocks=[block("",block_type="table",source_region_ids=["T1"],
        table={"row_count":1,"column_count":1,"cells":[cell(0,0,"Responsibility")],"uncertainty_notes":[]})])
    expected=Counter({"Responsibil":1,"ity":1,"Responsibility":1})
    normalized,changes=normalize_complete_cells(expected,p,source)
    assert normalized==Counter({"Responsibility":2}) and changes
    # Only one complete source cell is represented. The other body occurrence
    # remains a genuine omission, even though the joined word exists in output.
    assert normalized-Counter({"Responsibility":1})==Counter({"Responsibility":1})
    p["blocks"][0]["table"]["cells"][0]["text"]="Responsible"
    assert normalize_complete_cells(expected,p,source)==(expected,[])


def test_accept_with_uncertain_grid_is_retained_as_uncertain_not_api_error():
    value={"pdf_page_number":1,"base_page_sha256":"bound","decision":"accept","reason":"Readable words retained",
        "source_evidence":["N1"],"remaining_uncertainties":["Column grid remains uncertain"],"changes":[]}
    assert PagePatchAudit.model_validate(value).remaining_uncertainties


def test_validated_duplicate_deletion_and_legacy_contract(tmp_path):
    from pdf_content_benchmark.pdf_processing import prepare_pdf
    from pdf_content_benchmark.cost_optimization import native_page
    path=tmp_path/"source.pdf";path.write_bytes(plain_pdf());prepared=prepare_pdf(path,tmp_path,config())[0][0]
    base=native_page(prepared,config())[0];duplicate=deepcopy(base["blocks"][0]);duplicate.update(block_id="duplicate",reading_order=len(base["blocks"]))
    base["blocks"].append(duplicate)
    change={"operation":"delete_duplicate","target_block_id":"duplicate","replacement":None,"row":None,"column":None,
        "text":None,"source_region_ids":duplicate["source_region_ids"],"uncertainty_notes":[]}
    proposal_value=proposal(base,changes=[change]);manifest={"pdf_page_number":1,"input_kinds":{"native_text":True}}
    fixed,_=apply_patch(base,proposal_value,prepared,manifest,config())
    assert fixed["blocks"]==base["blocks"][:-1]
    with pytest.raises(ValueError,match="legacy"):
        apply_patch(base,proposal_value,prepared,manifest,config(),version=LEGACY_PATCH_VERSION)
    base["blocks"][-1]["source_region_ids"]=base["blocks"][1]["source_region_ids"]
    proposal_value=proposal(base,changes=[change])
    with pytest.raises(ValueError,match="Deletion lacks proof"):
        apply_patch(base,proposal_value,prepared,manifest,config(),version="source-bound-page-patches-v3")
    fixed,evidence=apply_patch(base,proposal_value,prepared,manifest,config())
    assert fixed==base and evidence["patch_application"]["deferred_changes"]


def test_handoff_copies_every_block_exactly_with_page_context_and_uncertain_cells(tmp_path):
    p,_=grouped_table();p["printed_page_label"]="ix";p["blocks"][-1]["table"]["row_count"]=3
    original=document([p]);package=build_handoff(original,{"1":{"ready":False,"blockers":["Table structure uncertain"]}})
    copied=[item["block"] for chunk in package["chunks"] for item in chunk["items"]]
    assert copied==original["pages"][0]["blocks"]
    table=package["chunks"][0]["items"][-1]
    assert table["table_context"]["structure_uncertain"]
    assert table["table_context"]["unrepresented_grid_positions"]==2
    assert all(c["pdf_page_number"]==1 and c["printed_page_label"]=="ix" for c in package["chunks"])
    assert package["authoritative_document"]["sha256"]==digest(original)
    paths=save_handoff(original,{},tmp_path)
    records=[json.loads(line) for line in paths["agent_jsonl"].read_text().splitlines()]
    assert records[0]["record_type"]=="document_manifest" and records[1:]==package["chunks"]


def test_handoff_chunk_boundaries_preserve_large_atomic_table_and_heading_refs(monkeypatch):
    import pdf_content_benchmark.handoff as handoff
    monkeypatch.setattr(handoff,"SOFT_CHUNK_CHARACTERS",500)
    p,_=grouped_table();source=document([p]);out=handoff.build_handoff(source)
    assert len(out["chunks"])==3
    assert out["chunks"][-1]["exceeds_soft_size_limit"]
    assert out["chunks"][-1]["items"][0]["preceding_heading_refs"]==["H1"]
    assert [i["block"] for c in out["chunks"] for i in c["items"]]==p["blocks"]


def test_interrupted_audit_checkpoint_recovers_without_new_requests(tmp_path,entry,monkeypatch):
    from pdf_content_benchmark.efficient import run_efficient
    from pdf_content_benchmark.cost_optimization import OptimizationConfiguration
    class Client(FakeClient):
        def __init__(self,effort):super().__init__();self.effort=effort
        def create(self,**payload):
            data=metadata(payload);number=data["assigned_pdf_page_number"]
            if self.effort=="low":
                return FakeResponse(page(data["native_text"],number=number,status="partial",uncertainty_notes=["Check source text"]),payload["model"])
            review=json.loads(payload["input"][-1]["content"][0]["text"].split("\n",1)[1])
            return FakeResponse(response_proposal(review["candidate"],decision="accept"),payload["model"])
    original_save=two_pass.save_workflow
    def interrupted(run,**kwargs):
        if run["workflow"].get("delivery_finalized"):raise RuntimeError("Simulated interruption before final export")
        return original_save(run,**kwargs)
    monkeypatch.setattr(two_pass,"save_workflow",interrupted)
    with pytest.raises(RuntimeError,match="Simulated interruption"):
        run_efficient(pdf_bytes=plain_pdf(),filename="checkpoint.pdf",entry=entry,pdf_configuration=config(),
            optimization=OptimizationConfiguration(native_first=False),native_text_priority=False,
            output_root=tmp_path,page_workers=2,client_factory=lambda _,p:Client(p.reasoning_effort))
    folder=next(tmp_path.glob("*/workflow.json")).parent
    saved=json.loads((folder/"workflow.json").read_text())
    assert saved["checkpoint"]["completed_audits"]==2 and not saved["checkpoint"]["final_export_verified"]
    loaded=two_pass.load_workflow(folder)
    assert len(loaded["workflow"]["verifications"])==2
    assert len(loaded["workflow"]["assembly"]["document"]["pages"])==2


def test_live_contract_keeps_uncertain_accept_response_and_cost_without_failure(tmp_path,entry):
    from pdf_content_benchmark.efficient import run_efficient
    from pdf_content_benchmark.cost_optimization import OptimizationConfiguration
    class Client(FakeClient):
        def __init__(self,effort):super().__init__();self.effort=effort
        def create(self,**payload):
            data=metadata(payload);number=data["assigned_pdf_page_number"]
            if self.effort=="low":
                return FakeResponse(page(data["native_text"],number=number,status="partial",uncertainty_notes=["Check source"]),payload["model"])
            review=json.loads(payload["input"][-1]["content"][0]["text"].split("\n",1)[1])
            value=response_proposal(review["candidate"],decision="accept");value["remaining_uncertainties"]=["Table grid remains uncertain"]
            return FakeResponse(value,payload["model"])
    run=run_efficient(pdf_bytes=plain_pdf(),filename="uncertain.pdf",entry=entry,pdf_configuration=config(),
        optimization=OptimizationConfiguration(native_first=False),native_text_priority=False,
        output_root=tmp_path,page_workers=2,client_factory=lambda _,p:Client(p.reasoning_effort))
    state=run["workflow"]
    assert all(v["status"]=="unresolved" and not v["errors"] and v["cost"]["total_estimated_cost"]>0 for v in state["verifications"])
    assert state["delivery"]["delivered_pages"]==[1,2] and not state["delivery"]["human_review_required"]
    paths=two_pass.save_workflow(two_pass.load_workflow(run["directory"]))
    assert paths["agent_input"].is_file() and paths["agent_jsonl"].is_file()
    import zipfile
    with zipfile.ZipFile(paths["bundle"]) as contents:
        assert contents.testzip() is None and {"agent-input.json","agent-input.jsonl"}.issubset(contents.namelist())


def test_balanced_candidate_survives_export_load_and_detects_tampering(tmp_path,entry):
    import pymupdf as fitz
    from pdf_content_benchmark.efficient import run_efficient
    from pdf_content_benchmark.cost_optimization import OptimizationConfiguration
    pdf=fitz.open();sheet=pdf.new_page(width=500,height=400)
    for y in [40,60,110,130,180]:sheet.draw_line((40,y),(460,y))
    for x in [40,460]:sheet.draw_line((x,40),(x,180))
    for start,end in [(60,110),(130,180)]:sheet.draw_line((390,start),(390,end))
    for y,text in [(54,"First source section"),(80,"First distinctive activity wording"),
        (124,"Second source section"),(150,"Second distinctive activity wording")]:sheet.insert_text((45,y),text)
    sheet.insert_text((400,80),"17.7");sheet.insert_text((400,150),"29.2")
    data=pdf.tobytes();pdf.close()
    class Client(FakeClient):
        def create(self,**payload):
            info=metadata(payload);value,_=grouped_table()
            region=next(r for r in info["known_regions"] if r["kind"]=="native_table")
            value["blocks"][-1]["source_region_ids"]=[region["region_id"]]
            for b in value["blocks"][:2]:
                b["source_region_ids"]=[r["region_id"] for r in info["known_regions"] if r.get("text")==b["text"]]
            return FakeResponse(value,payload["model"])
    run=run_efficient(pdf_bytes=data,filename="groups.pdf",entry=entry,pdf_configuration=config(),
        optimization=OptimizationConfiguration(native_first=False),native_text_priority=False,
        output_root=tmp_path,auto_verify=False,client_factory=lambda *_:Client())
    state=run["workflow"];identity=state["selections"]["1"]["candidate_id"]
    assert identity.startswith("BP") and identity in state["balanced_repairs"]
    loaded=two_pass.load_workflow(run["directory"])
    assert loaded["workflow"]["assembly"]["document"]==state["assembly"]["document"]
    state["candidates"][identity]["pages"][0]["blocks"][1]["table"]["cells"][1]["text"]="99.9"
    with pytest.raises(ValueError,match="Balanced repair cannot be replayed"):
        two_pass.save_workflow(run)


def test_balanced_repair_cannot_self_sign_an_unbound_candidate():
    from pdf_content_benchmark.balanced import replay, VERSION
    run={"workflow":{"raw_case_ids":["C1"],"balanced_repairs":{},"verifications":[]}}
    record={"version":VERSION,"candidate_id":"BP1","parent_candidate_id":"BP1","changes":[{"kind":"fake"}]}
    with pytest.raises(ValueError,match="cycle"):
        replay(run,record)
