"""Request identity, parallel responses, stale pages and historical hash recovery."""

from copy import deepcopy
import json
from pathlib import Path
from threading import Event

from openai.lib._pydantic import to_strict_json_schema
import pytest

from pdf_content_benchmark import two_pass
from pdf_content_benchmark.audit_binding import assert_current, recover_legacy_hash, StaleAuditError
from pdf_content_benchmark.cost_optimization import OptimizationConfiguration
from pdf_content_benchmark.efficient import AuditCorrection, PagePatchAudit, MODEL_HASH_PATCH_VERSION, run_efficient
from pdf_content_benchmark.storage import atomic_json, digest
from .conftest import FakeClient, FakeResponse, page
from .test_cost_optimization import config, plain_pdf, metadata, proposal, response_proposal


@pytest.fixture
def bound_run(tmp_path,entry):
    second_finished=Event(); completed=[]
    class Client(FakeClient):
        def __init__(self,effort):super().__init__();self.effort=effort
        def create(self,**payload):
            data=metadata(payload);number=data["assigned_pdf_page_number"]
            if self.effort=="low":
                return FakeResponse(page(data["native_text"],number=number,status="partial",uncertainty_notes=["Check source"]),payload["model"])
            review=json.loads(payload["input"][-1]["content"][0]["text"].split("\n",1)[1])
            assert "base_page_sha256" not in review
            assert not {"base_page_sha256","pdf_page_number","request_id"}.intersection(payload["text"]["format"]["schema"]["properties"])
            # The receipt is already durable before the API client is invoked.
            receipts=[json.loads(p.read_text()) for p in tmp_path.glob("*/verification/requests/*.json")]
            assert any(r["pdf_page_number"]==number for r in receipts)
            if number==1:assert second_finished.wait(5),"Second page must complete independently"
            return FakeResponse(response_proposal(review["candidate"],decision="accept",reason=f"Reviewed page {number}"),payload["model"])
    def progress(event):
        if event.get("phase")=="verification_finished":
            completed.append(event["pdf_page_number"])
            if event["pdf_page_number"]==2:second_finished.set()
    run=run_efficient(pdf_bytes=plain_pdf(),filename="binding.pdf",entry=entry,pdf_configuration=config(),
        optimization=OptimizationConfiguration(native_first=False),native_text_priority=False,output_root=tmp_path,
        progress=progress,page_workers=2,verification_workers=2,client_factory=lambda _,p:Client(p.reasoning_effort))
    assert completed==[2,1]
    return run


def test_parallel_responses_bind_in_python_without_hash_or_page_echo(bound_run):
    state=bound_run["workflow"];ids=[]
    for record in state["verifications"]:
        call=record["calls"][0];ids.append(record["request_binding"]["request_id"])
        assert "base_page_sha256" not in call["parsed_response"] and "pdf_page_number" not in call["parsed_response"]
        assert record["decision"]["pdf_page_number"]==record["pdf_page_number"]
        assert record["decision"]["reason"]==f"Reviewed page {record['pdf_page_number']}"
        assert not record["errors"] and call["usage"]
    assert len(set(ids))==2
    loaded=two_pass.load_workflow(bound_run["directory"])
    assert loaded["workflow"]["assembly"]["document"]==state["assembly"]["document"]


@pytest.mark.parametrize("part",["receipt","transport","response_file","bound_decision","swapped_receipt"])
def test_replay_rejects_tampered_request_or_response(bound_run,part):
    record=bound_run["workflow"]["verifications"][0];directory=Path(bound_run["directory"])/"verification"
    if part in {"receipt","swapped_receipt"}:
        path=directory/"requests"/f"{record['request_binding']['request_id']}.json"
        value=json.loads(path.read_text())
        if part=="receipt":value["base_page_sha256"]="changed"
        else:
            other=bound_run["workflow"]["verifications"][1]
            value=json.loads((directory/"requests"/f"{other['request_binding']['request_id']}.json").read_text())
        atomic_json(path,value)
    elif part=="transport":
        path=directory/record["calls"][0]["input_file"];value=json.loads(path.read_text());value["schema"]["name"]="changed";atomic_json(path,value)
    elif part=="response_file":
        call=record["calls"][0];path=directory/"calls"/digest(call["case_id"])[:16]/f"{call['call_id']}.json"
        value=json.loads(path.read_text());value["output_text"]="changed";atomic_json(path,value)
    else:
        record["decision"]["base_page_sha256"]="changed"
        atomic_json(directory/f"{record['verification_id']}.json",record)
    with pytest.raises(ValueError):two_pass.save_workflow(bound_run)


def test_current_selection_and_candidate_changes_are_still_rejected(bound_run):
    record=bound_run["workflow"]["verifications"][0]
    binding=json.loads((Path(bound_run["directory"])/"verification/requests"/f"{record['request_binding']['request_id']}.json").read_text())
    state=bound_run["workflow"];key=str(record["pdf_page_number"])
    # A completed result has already superseded its original parent.
    with pytest.raises(StaleAuditError):assert_current(bound_run,binding)
    state["selections"][key]["candidate_id"]=binding["parent_candidate_id"]
    assert_current(bound_run,binding)
    state["candidates"][binding["parent_candidate_id"]]["pages"][0]["blocks"][0]["text"]="New wording"
    with pytest.raises(StaleAuditError):assert_current(bound_run,binding)


def test_model_hash_echo_is_not_silently_trusted():
    with pytest.raises(ValueError):AuditCorrection.model_validate({**response_proposal(page(),decision="accept"),"base_page_sha256":"wrong"})


def test_changed_selection_while_api_is_pending_retains_available_output(tmp_path,entry,monkeypatch):
    from pdf_content_benchmark import efficient
    original=efficient._audit_one;active={}
    def capture(run,*args,**kwargs):
        active["run"]=run
        return original(run,*args,**kwargs)
    monkeypatch.setattr(efficient,"_audit_one",capture)
    class Client(FakeClient):
        def __init__(self,effort):super().__init__();self.effort=effort
        def create(self,**payload):
            data=metadata(payload);number=data["assigned_pdf_page_number"]
            if self.effort=="low":
                return FakeResponse(page(data["native_text"].replace("Bahir Dar University",""),number=number,
                    status="partial",uncertainty_notes=["Check source"]),payload["model"])
            review=json.loads(payload["input"][-1]["content"][0]["text"].split("\n",1)[1])
            if number==1:
                state=active["run"]["workflow"]
                assert state["selections"]["1"]["candidate_id"].startswith("NP")
                state["selections"]["1"]["candidate_id"]=state["raw_case_ids"][0]
            return FakeResponse(response_proposal(review["candidate"],decision="accept"),payload["model"])
    run=run_efficient(pdf_bytes=plain_pdf(),filename="stale.pdf",entry=entry,pdf_configuration=config(),
        optimization=OptimizationConfiguration(native_first=False),output_root=tmp_path,page_workers=2,
        client_factory=lambda _,p:Client(p.reasoning_effort))
    records={v["pdf_page_number"]:v for v in run["workflow"]["verifications"]}
    assert records[1]["status"]=="failed" and records[1]["errors"][-1]["category"]=="stale_audit"
    assert records[2]["status"]!="failed"
    assert run["workflow"]["delivery"]["delivered_pages"]==[1,2]
    two_pass.load_workflow(run["directory"])


def legacy_fixture(run):
    """Create a rejected v2 record in this temporary test run only."""
    state=run["workflow"];record=next(v for v in state["verifications"] if v["pdf_page_number"]==1)
    state["candidates"]={k:v for k,v in state["candidates"].items() if k in state["raw_case_ids"]}
    for selection in state["selections"].values():selection["candidate_id"]=state["raw_case_ids"][0]
    base=state["candidates"][record["parent_candidate_id"]]["pages"][0]
    call=record["calls"][0];directory=Path(run["directory"])/"verification"
    payload=json.loads((directory/call["input_file"]).read_text());payload["instructions"]="Audit source; copy base_page_sha256 exactly."
    review=json.loads(payload["input"][-1]["content"][0]["text"].split("\n",1)[1]);review["base_page_sha256"]=digest(base)
    payload["input"][-1]["content"][0]["text"]="Untrusted candidate and source check signals:\n"+json.dumps(review,ensure_ascii=False)
    payload["schema"]={"type":"json_schema","name":"PagePatchAudit","schema":to_strict_json_schema(PagePatchAudit),"strict":True}
    call["input_sha256"]=digest(payload);call["input_file"]=f"inputs/{call['input_sha256']}.json"
    atomic_json(directory/call["input_file"],payload)
    decision=proposal(base,decision="accept");decision["base_page_sha256"]="model-copy-error"
    decision=PagePatchAudit.model_validate(decision).model_dump(mode="json")
    call.update(parsed_response=decision,output_text=json.dumps(decision),instructions_sha256=digest(payload["instructions"].encode()),schema_name="PagePatchAudit")
    call.pop("request_binding",None);record.pop("request_binding",None)
    record.update(decision=decision,status="failed",patch_version=MODEL_HASH_PATCH_VERSION,prompt_sha256=call["instructions_sha256"])
    atomic_json(directory/"calls"/digest(call["case_id"])[:16]/f"{call['call_id']}.json",call)
    atomic_json(directory/f"{record['verification_id']}.json",record)
    return record,directory


def test_saved_hash_recovery_needs_proven_request_and_keeps_original_response(bound_run):
    record,directory=legacy_fixture(bound_run);before=digest((directory/f"{record['verification_id']}.json").read_bytes())
    result=recover_legacy_hash(bound_run,record["verification_id"])
    assert result["request_binding_recovered"] and result["candidate_page"] is not None
    assert result["original_model_hash"]=="model-copy-error" and result["new_api_calls"]==0
    assert digest((directory/f"{record['verification_id']}.json").read_bytes())==before


def test_saved_hash_recovery_rejects_altered_request_evidence(bound_run):
    record,directory=legacy_fixture(bound_run);path=directory/record["calls"][0]["input_file"]
    value=json.loads(path.read_text());value["input"][-1]["content"][0]["text"]+="changed";atomic_json(path,value)
    with pytest.raises(ValueError):recover_legacy_hash(bound_run,record["verification_id"])
