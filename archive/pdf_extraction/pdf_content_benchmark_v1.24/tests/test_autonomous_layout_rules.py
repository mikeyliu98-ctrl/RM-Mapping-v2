"""Rules 5 grant layout decisions to AI while preserving source and legacy guards."""
import json
from pathlib import Path
from threading import Lock

import pymupdf as fitz
import pytest

from pdf_content_benchmark.config import ModelParameters, PreparationConfiguration
from pdf_content_benchmark.prompts import instructions, prompt_version
from pdf_content_benchmark.storage import digest
from pdf_content_benchmark.two_pass import (
    _automatic_acceptance_issues, run_two_pass, verification_instructions,
    verification_prompt_version, verification_queue_decision,
)
from pdf_content_benchmark.visual_output_policy import picture_scope_assessment
from .conftest import FakeClient, FakeResponse, block, page

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("policy", ["all_content", "text_and_chart_tables"])
@pytest.mark.parametrize("rules", [1, 2, 3, 4])
def test_all_historical_prompt_bytes_remain_frozen(policy, rules):
    seal = ROOT / "validation/autonomous_layout_rules_2026_10_20/legacy-prompt-hashes.json"
    expected = json.loads(seal.read_text())[f"{policy}:{rules}"]
    primary = instructions(False, policy, rules)
    assert prompt_version(policy, rules) == expected["prompt_version"]
    assert digest(primary.encode()) == expected["instructions_sha256"]
    assert verification_prompt_version(policy, rules) == expected["verification_prompt_version"]
    assert digest(verification_instructions(primary, policy, rules).encode()) == expected["verification_sha256"]


def test_new_primary_and_verifier_share_conventions_without_reference_answers():
    primary = instructions(False, "text_and_chart_tables", 5)
    verifier = verification_instructions(primary, "text_and_chart_tables", 5)
    assert prompt_version("text_and_chart_tables", 5) == "faithful-transcription-v8"
    assert verification_prompt_version("text_and_chart_tables", 5) == "source-page-verification-v8"
    assert "CONTENT RULES VERSION: 5." in primary and "CONTENT RULES VERSION: 4." not in primary
    for phrase in ["SERIAL PARAGRAPHS", "TITLES AND SUBTITLES", "QUOTE ATTRIBUTIONS", "TABLE TITLES", "FOOTNOTES"]:
        assert phrase in primary and phrase in verifier
    assert "Do not put resolved choices in\nremaining_uncertainties" in verifier
    assert "Unreviewed marks and unreadable source text remain unresolved." not in verifier
    assert "never waive" in verifier.lower()
    # The rules generalize structure; document-specific reviewed answers are not supplied.
    assert "Yelemat" not in primary and "Firew" not in primary and "25 December" not in primary
    assert "Chart estimation is DISABLED" in primary


def test_rules5_keep_hash_binding_and_paired_picture_scope_guards():
    from .test_scope_hash_bindings import bound_source
    from .test_sentence_picture_scope import PIXELS, sentinel
    from pdf_content_benchmark.scope_bindings import source_context
    from pdf_content_benchmark.visual_output_policy import picture_scope_consensus_issues
    prepared = bound_source()
    prepared["content_rules_version"] = 5
    context = source_context(prepared, PIXELS)
    correct = page(blocks=[sentinel("incidental_text", source_image_sha256="model copied opaque hash incorrectly")])
    assert picture_scope_assessment(correct, prepared, picture_scope_input=context)["flags"] == []
    uncertain = page(blocks=[sentinel("unknown", source_image_sha256="model copied opaque hash incorrectly")])
    assert picture_scope_consensus_issues([correct, uncertain], prepared, picture_scope_input=context)
    assert _automatic_acceptance_issues(page(), {"review_priority": "high", "flags": ["native_text_disagreement"]})
    assert _automatic_acceptance_issues(page(status="partial"))
    assert _automatic_acceptance_issues(page(), remaining_uncertainties=["The source digit is unreadable"])


@pytest.mark.parametrize("flag", [None, "unresolved_compact_visual_region", "reading_order_alignment_incomplete", "reading_order_structure_unresolved"])
def test_new_queue_routes_source_structure_to_ai_instead_of_local_review(flag):
    row = {"agrees": False, "flags": [flag] if flag else [], "differences": ["content_structure"],
           "details": {key: True for key in ("ordered_text_equal", "token_occurrences_equal",
                "table_structure_equal", "list_structure_equal", "printed_page_label_equal")}}
    old = verification_queue_decision(row, [page(), page()], content_rules_version=4)
    new = verification_queue_decision(row, [page(), page()], content_rules_version=5)
    assert not old["automatic_verification_required"] and old["local_source_review_required"]
    assert new["automatic_verification_required"] and not new["local_source_review_required"]
    assert new["version"] == "autonomous-layout-review-v3" and not new["deferral_is_acceptance"]


def test_offline_verifier_can_resolve_structure_without_human_or_raw_mutation(tmp_path, entry):
    with fitz.open() as pdf:
        source = pdf.new_page()
        for y, text in [(50, "Example document title"), (85, "Full subtitle continued"),
                (100, "onto this line."), (130, "C First serial paragraph."),
                (150, "D Second serial paragraph."), (190, "Body text with reference 5."),
                (720, "5 This is the complete printed footnote.")]:
            source.insert_text((50, y), text)
        pdf_bytes = pdf.tobytes()

    class LayoutClient(FakeClient):
        def __init__(self, variant=0, verifier=False):
            super().__init__()
            self.variant, self.verifier = variant, verifier

        def create(self, **payload):
            self.requests.append(payload)
            metadata = json.loads(payload["input"][0]["content"][0]["text"])
            regions = [r for r in metadata["known_regions"] if r["kind"] == "native_line"]
            if not self.verifier:
                # Both drafts have every word but disagree about semantic structure.
                value = page(metadata["native_text"])
                value["blocks"][0]["block_type"] = "paragraph" if self.variant == 0 else "other"
                value["blocks"][0]["source_region_ids"] = [r["region_id"] for r in regions]
                return FakeResponse(value, payload["model"])
            assert "AUTONOMOUS LAYOUT VERIFICATION v1" in payload["instructions"]
            def grounded(text, index, kind="paragraph", level=None, sources=()):
                return block(text, block_id=f"B{index}", order=index, block_type=kind,
                             heading_level=level, source_region_ids=[regions[i]["region_id"] for i in sources])
            corrected = page(blocks=[
                grounded(regions[0]["text"], 0, "title", sources=[0]),
                grounded(regions[1]["text"] + " " + regions[2]["text"], 1, "heading", 2, [1, 2]),
                grounded(regions[3]["text"], 2, sources=[3]),
                grounded(regions[4]["text"], 3, sources=[4]),
                grounded(regions[5]["text"], 4, sources=[5]),
                grounded(regions[6]["text"], 5, "footnote", sources=[6]),
            ])
            return FakeResponse({"pdf_page_number": 1, "decision": "corrected",
                "reason": "Source supports a complete subtitle, separate serial paragraphs and footnote 5",
                "source_evidence": [r["region_id"] for r in regions],
                "remaining_uncertainties": [], "corrected_page": corrected}, payload["model"])

    clients, lock = [], Lock()
    def factory(key, parameters):
        with lock:
            client = LayoutClient(len(clients), parameters.reasoning_effort == "medium")
            clients.append(client)
            return client

    run = run_two_pass(pdf_bytes=pdf_bytes, filename="layout-fixture.pdf", entry=entry,
        acceptance_policy="strict_fidelity",  # This test exercises the historical structure-review route.
        parameters=ModelParameters(reasoning_effort="low", attempts=1),
        verification_parameters=ModelParameters(reasoning_effort="medium", attempts=1),
        pdf_configuration=PreparationConfiguration(content_rules_version=5, ocr=False, visual_ocr=False,
                                                    send_detail_crops=False),
        output_root=tmp_path, client_factory=factory)
    state = run["workflow"]
    assert state["status"] == "accepted", state["verifications"]
    assert len(clients) == 3 and clients[0].requests == clients[1].requests
    assert state["configuration"]["verification_prompt_version"] == "source-page-verification-v8"
    result = state["assembly"]["document"]["pages"][0]
    assert [b["block_type"] for b in result["blocks"]] == ["title", "heading", "paragraph", "paragraph", "paragraph", "footnote"]
    assert result["blocks"][1]["text"] == "Full subtitle continued onto this line."
    assert state["selections"]["1"]["candidate_id"] == "V0001"
    saved = json.loads((Path(run["directory"]) / "run.json").read_text())
    assert len(saved["models"][0]["document"]["pages"][0]["blocks"]) == 1
    assert len(saved["models"][1]["document"]["pages"][0]["blocks"]) == 1


def test_ui_enables_layout_decisions_with_an_explicit_opt_out(monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    app = AppTest.from_file(str(ROOT / "app.py")).run(timeout=20)
    assert not app.exception, [e.message for e in app.exception]
    control = next(c for c in app.checkbox if c.label == "Let AI resolve routine layout decisions")
    assert control.value and not control.disabled
    control.uncheck().run(timeout=20)
    assert not app.exception
