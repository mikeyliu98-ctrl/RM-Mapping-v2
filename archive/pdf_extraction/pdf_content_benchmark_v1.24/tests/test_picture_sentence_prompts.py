"""Frozen historical prompts and source-bound paired picture-scope guards."""
from copy import deepcopy
import json

import pytest

from pdf_content_benchmark import prompts, two_pass, visual_output_policy
from pdf_content_benchmark.storage import digest


FROZEN = {
    (1,False):("680dfa23c22acf3a2e049546eaee4b36ef8dd8fb8ad009a5ae6c2ed17717cf36","07c750c56022da20d569768dcd7b3b40541b8f665587596e6a5744c48ee22d8d"),
    (1,True):("bda00c19cec6203d880d0859b8f5c93fd48038cafd44e7fc4584fd9c0971ee0d","555bf74b15276a5ddca13d29b3f88dfdc8d79693f86767997ae83deb4d400438"),
    (2,False):("86e342d26dabdfbe3fb11fa8b717f3e0cb354ce72e65af8c2f229418aa255fbb","a0663e539c462c1d373c334a6d64096e0f22c018f4c7a2a2eea5e8cd19bc7084"),
    (2,True):("31cec4baf8ebbf8b569983198497720c078192a9bcaae5c4697ecbbf4561ecb1","e3984268d7ac303a8affccab36a2ff46957d2ce7575452878b445725cc7343b4"),
    (3,False):("32c4b3c47db3921b7193bff16595d80c17337e9b66a9b3f68b86bad16a55b3c2","a83a9eaaa22aa1c2f7d88929364ec71f37c2ce8e793764982f4f7df92733cb10"),
    (3,True):("d2b903ab889ca7763021d381251abdf28c30d8e9f065006f86a4309a0536b5c1","c0df02c01b30ab76f591eb356dab6f01c1ad2ebf2909e2d0d761de8962c8addd"),
}


@pytest.mark.parametrize("rules,estimates",FROZEN)
def test_scoped_rules_1_2_3_primary_and_verifier_remain_byte_identical(rules,estimates):
    primary=prompts.instructions(estimates,"text_and_chart_tables",rules)
    verifier=two_pass.verification_instructions(primary,"text_and_chart_tables",rules)
    assert (digest(primary.encode()),digest(verifier.encode()))==FROZEN[(rules,estimates)]
    assert prompts.prompt_version("text_and_chart_tables",rules)==f"faithful-transcription-v{rules+3}"
    assert two_pass.verification_prompt_version("text_and_chart_tables",rules)==f"source-page-verification-v{rules+3}"


@pytest.mark.parametrize("rules",[1,2,3,4])
def test_all_content_task_is_frozen_even_when_new_rules_are_available(rules):
    primary=prompts.instructions(False,"all_content",rules)
    assert digest(primary.encode())=="b8eb153d9d3a8fb0a6044600567ddf4733dccda5b225bd99157ac73373645de1"
    assert digest(two_pass.verification_instructions(primary,"all_content",rules).encode())=="91641db1db5c7578d3a9a483cd562a4e01a5ac56e3f5ec2ba39bdbfa4d63da8d"


def test_v7_replaces_broad_picture_instruction_without_changing_document_and_data_scope():
    primary=prompts.instructions(False,"text_and_chart_tables",4)
    assert prompts.prompt_version("text_and_chart_tables",4)=="faithful-transcription-v7.1"
    assert "at least ONE complete readable source\nsentence" in primary
    assert "Extract picture/photo/diagram content only when it contains source text" not in primary
    assert "For repeated labels on separate objects, packaging, diagram nodes or logos" not in primary
    assert "Inspect the detail crops for small labels, logos, captions" not in primary
    assert "Scanned\ndocument pages" in primary
    assert "Meaningful charts and data/process diagrams remain in scope regardless\nof sentence length" in primary
    assert "Keep table/diagram/chart titles and Box N: headings in scope" in primary
    assert "quote attribution" in primary
    assert "extract ALL its readable source\ntext, including labels and headings" in primary
    assert "Chart estimation is DISABLED. estimated_chart_values must be []" in primary
    assert "CONTENT RULES VERSION: 4." in primary and "CONTENT RULES VERSION: 3." not in primary


def test_v7_scope_sentinel_contract_has_exact_source_binding_and_no_excluded_wording():
    primary=prompts.instructions(False,"text_and_chart_tables",4)
    sample=next(line for line in primary.splitlines() if line.startswith('{"picture_region_id":'))
    marker=json.loads(sample.rstrip('.'))
    assert set(marker)=={"picture_region_id","classification","sentence_quotes","reason","source_image_sha256"}
    assert "dedicated diagnostic OTHER" in primary and "text='', list_items=[], table=null" in primary
    assert "source_region_ids=[picture_region_id]" in primary
    assert "Do not echo excluded\nincidental wording" in primary
    assert "at least one complete source-visible sentence" in primary
    assert "Sentence-final punctuation is not a\nuniversal language-independent test" in primary
    assert "unknown with sentence_quotes=[]" in primary
    assert "archived separately and removed\nfrom authoritative content" in primary
    assert "never human approval" in primary


def test_v7_verifier_requires_raw_paired_consensus_without_waiving_unknown_or_data():
    primary=prompts.instructions(False,"text_and_chart_tables",4)
    verifier=two_pass.verification_instructions(primary,"text_and_chart_tables",4)
    assert two_pass.verification_prompt_version("text_and_chart_tables",4)=="source-page-verification-v7.1"
    assert "same eligibility before an automatic picture exclusion" in verifier
    assert "incidental_text and no_text classifications both mean excluded picture eligibility" in verifier
    assert "cannot waive a missing, unknown, invalid or conflicting raw" in verifier
    assert "partial draft" in verifier
    assert "charts, tables and data/process diagrams retain all source labels/data regardless" in verifier
    assert "Excluded incidental picture labels do not require transcription" in verifier
    assert "Each repeated label at a distinct source location requires its own occurrence" not in verifier


def test_v71_prohibits_protected_native_overlays_from_qualifying_underlying_picture():
    old=prompts.PICTURE_SENTENCE_INSTRUCTIONS+"\nSchema version: pdf-content-v1.\nChart estimation is DISABLED. estimated_chart_values must be []."
    assert digest(old.encode())=="15a46d27684e6c33207cfaa5895482f024908349313f11113da700525e6495db"
    primary=prompts.instructions(False,"text_and_chart_tables",4)
    verifier=two_pass.verification_instructions(primary,"text_and_chart_tables",4)
    assert "qualifying sentence MUST originate in the picture itself" in primary
    assert "protected_region_ids are protected DOCUMENT content" in primary
    assert "cannot qualify because a later native\nparagraph" in primary
    assert "Do not cite or copy native/body/document_scan/protected-region wording" in primary
    assert "supported by picture-owned non-native content blocks" in primary
    assert "They must stay transcribed, but cannot qualify the underlying photo/logo" in verifier
    assert "Reject sentence_quotes copied from protected document/native text" in verifier


def evidence_run(*,rules=4):
    pages=[{"pdf_page_number":1,"blocks":[{"block_id":f"raw-{case}","visual_extraction_notes":case}]} for case in ("A","B")]
    manifest={"pdf_page_number":1,"input_sha256":"frozen-input","input_kinds":{"original_pdf":False},
        "transmitted_images":[{"ref":"pdf/images/page.png"},{"ref":"pdf/images/picture.png"}]}
    models=[{"case_id":f"C{i+1:04d}","document":{"pages":[{"pdf_page_number":1,"blocks":[]}]},
        "calls":[{"case_id":f"C{i+1:04d}","status":"succeeded","schema_valid":True,"page_ids":["P00001"],
            "input_sha256":"frozen-input","instructions_sha256":digest(b"Frozen instructions"),
            "parsed_response":page,"response_id":f"response-{i}"}],
        "visual_policy":{"pages":{"1":{"raw_ledger":i}}}} for i,page in enumerate(pages)]
    return {"models":models,"prompt":{"text":"Frozen instructions"},"input_manifest":[manifest],"preparation_configuration":{
        "visual_content_policy":"text_and_chart_tables","content_rules_version":rules}}


def test_pair_guard_uses_raw_sentences_not_filtered_document_and_frozen_view_manifest(monkeypatch):
    run=evidence_run()
    before=deepcopy(run)
    seen=[]
    def consensus(pages,prepared,**kwargs):
        seen.append((pages,kwargs))
        return [{"flag":"picture_scope_conflict","message":"Raw assessments disagree"}]
    monkeypatch.setattr(visual_output_policy,"picture_scope_consensus_issues",consensus,raising=False)
    audit={"flags":[],"review_priority":"none","requires_review":False}
    issues=two_pass._audit_picture_scope_consensus(run,1,{},audit)
    assert [page["blocks"][0]["block_id"] for page in seen[0][0]]==["raw-A","raw-B"]
    assert seen[0][1]["policy_ledgers"]==({"raw_ledger":0},{"raw_ledger":1})
    assert seen[0][1]["picture_scope_input"]=={"original_pdf":False,
        "transmitted_picture_refs":["pdf/images/page.png","pdf/images/picture.png"]}
    assert audit["review_priority"]=="high" and audit["requires_review"]
    assert audit["flags"]==["picture_scope_conflict"] and issues==audit["raw_picture_scope_consensus_issues"]
    assert run==before


@pytest.mark.parametrize("bad",["wrong_page","wrong_input","failed","schema_invalid","missing_raw","duplicate_response",
    "case_id_mismatch","missing_response_id","wrong_instructions"])
def test_missing_or_mismatched_primary_evidence_cannot_supply_independent_scope_assessment(bad):
    run=evidence_run()
    call=run["models"][1]["calls"][0]
    if bad=="wrong_page":call["parsed_response"]["pdf_page_number"]=2
    elif bad=="wrong_input":call["input_sha256"]="different-source"
    elif bad=="failed":call["status"]="failed"
    elif bad=="schema_invalid":call["schema_valid"]=False
    elif bad=="missing_raw":call.pop("parsed_response")
    elif bad=="case_id_mismatch":call["case_id"]="C0001"
    elif bad=="missing_response_id":call.pop("response_id")
    elif bad=="wrong_instructions":call["instructions_sha256"]="another-prompt"
    else:call["response_id"]="response-0"
    pages,ledgers,_=two_pass._raw_picture_scope_evidence(run,1)
    assert pages[1]["blocks"]==[] and ledgers[1] is None


@pytest.mark.parametrize("rules",[1,2,3])
def test_picture_consensus_guard_never_runs_for_historical_rules(monkeypatch,rules):
    run=evidence_run(rules=rules)
    monkeypatch.setattr(visual_output_policy,"picture_scope_consensus_issues",
        lambda *a,**kw:pytest.fail("Historical run entered new scope guard"),raising=False)
    audit={"flags":[],"review_priority":"none","requires_review":False}
    assert two_pass._audit_picture_scope_consensus(run,1,{},audit)==[]
    assert audit=={"flags":[],"review_priority":"none","requires_review":False}


def test_raw_scope_conflict_marks_only_copied_corrected_proposal_partial():
    page={"pdf_page_number":1,"status":"complete","blocks":[],"uncertainty_notes":[]}
    before=deepcopy(page)
    proposal=deepcopy(page)
    two_pass._retain_picture_scope_uncertainty(proposal,[{"message":"Raw assessment is unknown"}])
    assert proposal["status"]=="partial"
    assert proposal["uncertainty_notes"]==["Verification picture scope: Raw assessment is unknown"]
    assert page==before
