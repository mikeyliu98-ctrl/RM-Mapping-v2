"""Scope changes reach transport, grounding, verification and durable exports."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path

from PIL import Image
import pymupdf as fitz
import pytest

from pdf_content_benchmark.config import PreparationConfiguration
from pdf_content_benchmark.export import save_exports
from pdf_content_benchmark.prompts import instructions
from pdf_content_benchmark.runner import run_benchmark
from pdf_content_benchmark.pdf_processing import prepare_pdf, build_input
from pdf_content_benchmark.storage import atomic_json, digest
from pdf_content_benchmark.two_pass import run_two_pass, verification_instructions, verify_pages
from .conftest import FakeClient, FakeResponse, block, document, page
from .test_visual_output_policy import chart_table
from pdf_content_benchmark.validation.live_two_pass_smoke import validate_frozen_source
from pdf_content_benchmark.schemas import schema_snapshot


def test_old_snapshots_restore_original_scope_while_new_defaults_are_selective():
    assert PreparationConfiguration().visual_content_policy == "text_and_chart_tables"
    assert PreparationConfiguration().content_rules_version == 2
    legacy = PreparationConfiguration.from_snapshot({"ocr": False})
    assert legacy.visual_content_policy == "all_content" and legacy.ocr is False
    assert legacy.content_rules_version == 1
    assert PreparationConfiguration.from_snapshot(PreparationConfiguration().snapshot()).visual_content_policy == "text_and_chart_tables"
    with pytest.raises(ValueError, match="visual content policy"):
        PreparationConfiguration(visual_content_policy="drop-body")


@pytest.mark.parametrize("policy,rules,version", [("all_content", 1, "faithful-transcription-v3"),
    ("text_and_chart_tables", 1, "faithful-transcription-v4"),
    ("text_and_chart_tables", 2, "faithful-transcription-v5")])
def test_smoke_driver_validates_the_recorded_scope_without_calling_api(policy, rules, version):
    config = {} if policy == "all_content" else {"visual_content_policy": policy}
    if rules == 2:
        config["content_rules_version"] = rules
    source = {"preparation_configuration": config, "prompt": {"version": version}, "schema": schema_snapshot()}
    validate_frozen_source(source)
    source["prompt"]["version"] = "faithful-transcription-v2"
    with pytest.raises(ValueError, match="recorded visual-content policy"):
        validate_frozen_source(source)


def test_legacy_verifier_prompt_is_frozen_and_new_scope_cannot_reintroduce_captions():
    legacy = verification_instructions(instructions(False, "all_content"))
    assert sha256(legacy.encode()).hexdigest() == "91641db1db5c7578d3a9a483cd562a4e01a5ac56e3f5ec2ba39bdbfa4d63da8d"
    scoped = verification_instructions(instructions(False, "text_and_chart_tables"), "text_and_chart_tables")
    assert "source-page-verification-v5" in scoped
    assert "Textless pictures, picture captions" in scoped and "Exact\nunprinted values remain [unavailable]" in scoped
    assert "Exclude only confirmed picture captions" in scoped
    assert "Do not silently replace required chart tables with prose" in scoped


@pytest.mark.parametrize("enabled,expected", [
    (False, "07c750c56022da20d569768dcd7b3b40541b8f665587596e6a5744c48ee22d8d"),
    (True, "555bf74b15276a5ddca13d29b3f88dfdc8d79693f86767997ae83deb4d400438"),
])
def test_v4_scoped_verifier_is_byte_identical_when_rules1_is_explicit(enabled, expected):
    value = verification_instructions(instructions(enabled, "text_and_chart_tables", 1), "text_and_chart_tables", 1)
    assert sha256(value.encode()).hexdigest() == expected
    assert "SOURCE VERIFICATION TASK (source-page-verification-v4)" in value
    assert "SOURCE-BACKED VERIFICATION RULES v2" not in value


def source_pdf():
    pdf = fitz.open()
    p = pdf.new_page(width=400, height=500)
    p.insert_text((30, 40), "Sales (kg)")
    p.draw_rect(fitz.Rect(40, 80, 100, 160), fill=(.1, .3, .8))
    p.insert_text((55, 75), "5")
    p.insert_text((40, 175), "January")
    png = BytesIO()
    Image.new("RGB", (30, 30), (30, 150, 80)).save(png, format="PNG")
    p.insert_image(fitz.Rect(40, 270, 120, 350), stream=png.getvalue())
    p.insert_text((40, 375), "Photo: decorative picture")
    data = pdf.tobytes()
    pdf.close()
    return data


class VisualClient(FakeClient):
    def __init__(self, value="5", invalid_verifier=False, confirmed_caption=True):
        super().__init__()
        self.value, self.invalid_verifier = value, invalid_verifier
        self.confirmed_caption = confirmed_caption

    def create(self, **payload):
        self.requests.append(payload)
        metadata = json.loads(payload["input"][0]["content"][0]["text"])
        ref = next(image["ref"] for image in metadata["allowed_source_images"] if image["kind"] == "page")
        chart = chart_table(self.value, units="kg", series="")
        chart["source_image_ref"] = ref
        chart["table"]["cells"][4]["text"] = "January"
        title = block("Sales (kg)", order=0, block_id="H1", block_type="heading",
            visual_extraction_notes="Chart title: T1")
        chart["reading_order"] = 1
        photo = block("", order=2, block_id="I1", block_type="image", source_image_ref=ref,
            visual_extraction_notes="A decorative green picture")
        caption = block("Photo: decorative picture", order=3, block_id="C1", block_type="caption",
            source_region_ids=["N00004"] if self.confirmed_caption else [], visual_extraction_notes="Picture caption: I1")
        output = page(blocks=[title, chart, photo, caption])
        if payload["text"]["format"]["name"] == "PageVerification":
            if self.invalid_verifier:
                output = page(blocks=[block("January 5 kg", block_type="chart", extraction_method="vision",
                    source_image_ref=ref)])
            output = {"pdf_page_number": 1, "decision": "corrected", "reason": "Source checked",
                "source_evidence": ["N00001"], "remaining_uncertainties": [], "corrected_page": output}
        return FakeResponse(output, payload["model"])


def test_new_rule_reaches_api_and_exports_without_changing_raw_response(tmp_path, entry):
    client = VisualClient()
    run = run_benchmark(pdf_bytes=source_pdf(), filename="chart.pdf", entries=[entry], output_root=tmp_path,
        pdf_configuration=PreparationConfiguration(ocr=False), client_factory=lambda *args: client)
    model = run["models"][0]
    output = model["document"]["pages"][0]
    assert [b["block_type"] for b in output["blocks"]] == ["heading", "table"]
    assert output["blocks"][1]["table"]["cells"][6]["text"] == "5"
    assert output["status"] == "complete"
    raw = json.loads(model["calls"][0]["output_text"])
    assert [b["block_type"] for b in raw["blocks"]] == ["heading", "table", "image", "caption"]
    assert len(model["visual_policy"]["pages"]["1"]["excluded_blocks"]) == 2
    assert "caption_scope_requires_review" not in model["source_audit"]["pages"][0]["flags"]
    metadata = json.loads(client.requests[0]["input"][0]["content"][0]["text"])
    assert metadata["visual_content_policy"] == "text_and_chart_tables"
    assert metadata["content_rules_version"] == 2
    assert run["prompt"]["version"] == "faithful-transcription-v5"
    assert client.requests[0]["instructions"] == run["prompt"]["text"]
    assert "never delete ambiguous wording" in client.requests[0]["instructions"]
    save_exports(run)
    markdown = next(Path(run["directory"]).glob("*C0001*.md")).read_text()
    assert "Photo: decorative picture" not in markdown and "A decorative green picture" not in markdown
    assert "January" in markdown and "Category" in markdown


def test_unanchored_picture_caption_is_retained_as_a_visible_partial_draft(tmp_path, entry):
    run = run_benchmark(pdf_bytes=source_pdf(), filename="chart.pdf", entries=[entry], output_root=tmp_path,
        pdf_configuration=PreparationConfiguration(ocr=False),
        client_factory=lambda *args: VisualClient(confirmed_caption=False))
    model = run["models"][0]
    extracted = model["document"]["pages"][0]
    assert extracted["status"] == "partial"
    assert any(b["text"] == "Photo: decorative picture" for b in extracted["blocks"])
    assert "caption_classification_requires_review" in model["visual_policy"]["pages"]["1"]["flags"]
    assert "caption_classification_requires_review" in model["source_audit"]["pages"][0]["flags"]


def test_missing_printed_chart_value_stays_unavailable_and_partial(tmp_path, entry):
    run = run_benchmark(pdf_bytes=source_pdf(), filename="chart.pdf", entries=[entry], output_root=tmp_path,
        pdf_configuration=PreparationConfiguration(ocr=False), client_factory=lambda *args: VisualClient("[unavailable]"))
    output = run["models"][0]["document"]["pages"][0]
    assert output["status"] == "partial"
    assert output["blocks"][1]["table"]["cells"][6]["text"] == "[unavailable]"
    assert output["blocks"][1]["table"]["cells"][6]["uncertainty_notes"]


def test_verifier_cannot_accept_unconverted_chart_or_restore_excluded_picture(tmp_path, entry):
    clients = []
    def factory(*args):
        client = VisualClient(invalid_verifier=True)
        clients.append(client)
        return client
    run = run_two_pass(pdf_bytes=source_pdf(), filename="chart.pdf", entry=entry, output_root=tmp_path,
        pdf_configuration=PreparationConfiguration(ocr=False), client_factory=factory, auto_verify=False)
    verify_pages(run, [1], client_factory=factory)
    state = run["workflow"]
    assert state["configuration"]["verification_prompt_version"] == "source-page-verification-v5"
    record = state["verifications"][0]
    assert record["prompt_version"] == "source-page-verification-v5"
    persisted = json.loads((Path(run["directory"]) / "verification" / "V0001.json").read_text())
    assert persisted["prompt_version"] == state["configuration"]["verification_prompt_version"]
    assert persisted["prompt_sha256"] == state["configuration"]["verification_prompt_sha256"]
    requests = [request for client in clients for request in client.requests]
    verifier_request = next(request for request in requests if request["text"]["format"]["name"] == "PageVerification")
    assert verifier_request["instructions"] == state["configuration"]["verification_prompt_text"]
    assert sha256(verifier_request["instructions"].encode()).hexdigest() == persisted["prompt_sha256"]
    assert "SOURCE-BACKED VERIFICATION RULES v2" in verifier_request["instructions"]
    assert record["decision"]["corrected_page"]["status"] == "complete"
    assert record["status"] == "unresolved" and not state["selections"]["1"]["accepted"]
    assert "chart_table_conversion_unresolved" in record["visual_policy"]["flags"]
    assert state["assembly"]["document"]["pages"][0]["status"] == "partial"


def test_scope_mismatched_reference_is_rejected_before_model_calls(tmp_path, entry):
    data = source_pdf()
    reference_doc = document([page()])
    reference_doc["pdf_sha256"] = digest(data)
    reference = {"document": reference_doc, "reviewed_pages": [1], "metadata": {"human_reviewed": True}}
    with pytest.raises(ValueError, match="Reference visual-content policy"):
        run_benchmark(pdf_bytes=data, filename="chart.pdf", entries=[entry], reference=reference,
            output_root=tmp_path, client_factory=lambda *args: pytest.fail("No model calls permitted"))
    assert not list(tmp_path.glob("*/run.json"))


def test_explicit_legacy_scope_retains_original_picture_and_caption(tmp_path, entry):
    run = run_benchmark(pdf_bytes=source_pdf(), filename="chart.pdf", entries=[entry], output_root=tmp_path,
        pdf_configuration=PreparationConfiguration(ocr=False, visual_content_policy="all_content"),
        client_factory=lambda *args: VisualClient())
    assert run["prompt"]["version"] == "faithful-transcription-v3"
    assert [b["block_type"] for b in run["models"][0]["document"]["pages"][0]["blocks"]] == ["heading", "table", "image", "caption"]


def test_selective_ocr_skips_broad_picture_ocr_and_withholds_detection_only_crops(tmp_path, monkeypatch):
    from pdf_content_benchmark import pdf_processing, visual_coverage
    pdf = fitz.open()
    p = pdf.new_page(width=400, height=500)
    p.insert_textbox(fitz.Rect(20, 20, 370, 180), "Readable native document prose is preserved. " * 8)
    png = BytesIO()
    Image.new("RGB", (60, 60), (30, 150, 80)).save(png, format="PNG")
    p.insert_image(fitz.Rect(30, 230, 180, 380), stream=png.getvalue())
    source = tmp_path / "source.pdf"
    pdf.save(source)
    pdf.close()
    calls = []
    def broad_ocr(page_value, **kwargs):
        calls.append(kwargs["full"])
        return page_value.get_textpage()
    monkeypatch.setattr(fitz.Page, "get_textpage_ocr", broad_ocr)
    monkeypatch.setattr(pdf_processing, "ocr_preflight", lambda *args: {"status": "ready", "tessdata": "offline", "files": {}})
    monkeypatch.setattr(visual_coverage, "recognize_crop", lambda *args: [])
    config = PreparationConfiguration()
    pages, _ = prepare_pdf(source, tmp_path / "selective", config)
    assert calls == []
    p = pages[0]
    assert p["ocr_text"] is None and p["ocr_status"] == "selective_visual_text_uncertain"
    assert p["visual_coverage"]["regions"][0]["detection_only"]
    inputs, kinds = build_input(p, tmp_path / "selective", config)
    metadata = json.loads(inputs[0]["content"][0]["text"])
    assert not kinds["ocr_text"]
    assert not any(image.get("detection_only") for image in metadata["transmitted_images"])
    assert any(image["kind"] == "page" for image in metadata["transmitted_images"])
    prepare_pdf(source, tmp_path / "legacy", PreparationConfiguration(visual_content_policy="all_content"))
    assert calls == [False]


def test_scanned_page_retains_full_ocr_path_and_image_fallback(tmp_path, monkeypatch):
    from pdf_content_benchmark import pdf_processing, visual_coverage
    pdf = fitz.open()
    p = pdf.new_page(width=300, height=400)
    png = BytesIO()
    Image.new("RGB", (300, 400), "white").save(png, format="PNG")
    p.insert_image(p.rect, stream=png.getvalue())
    source = tmp_path / "source.pdf"
    pdf.save(source)
    pdf.close()
    calls = []
    def broad_ocr(page_value, **kwargs):
        calls.append(kwargs["full"])
        raise RuntimeError("OCR failed")
    monkeypatch.setattr(fitz.Page, "get_textpage_ocr", broad_ocr)
    monkeypatch.setattr(pdf_processing, "ocr_preflight", lambda *args: {"status": "ready", "tessdata": "offline", "files": {}})
    monkeypatch.setattr(visual_coverage, "recognize_crop", lambda *args: [])
    pages, _ = prepare_pdf(source, tmp_path / "scan", PreparationConfiguration())
    assert calls == [True]
    assert pages[0]["ocr_status"] == "failed_image_fallback"
    assert pages[0]["image_fallback_available"]
    assert any(error["stage"] == "ocr" for error in pages[0]["errors"])


class ChartRegressionClient(FakeClient):
    """Independent fake passes disagree about structure, not source wording."""
    def __init__(self, primary_mode="prose", verifier_decision="corrected"):
        super().__init__()
        self.primary_mode = primary_mode
        self.verifier_decision = verifier_decision

    def create(self, **payload):
        self.requests.append(payload)
        metadata = json.loads(payload["input"][0]["content"][0]["text"])
        ref = next(image["ref"] for image in metadata["allowed_source_images"] if image["kind"] == "page")
        heading = block("Sales (kg)", block_id="H1", block_type="heading", source_region_ids=["N00001"])
        prose = block("5\nJanuary", block_id="D1", order=1, block_type="other", source_region_ids=["N00002", "N00003"],
                      source_image_ref=ref, visual_extraction_notes="Source wording transcribed from the visual.")
        # Include every native line before policy handling. New source-confirmed
        # caption scope removes this block; frozen rules1 retains its wording.
        photo_words = block("Photo: decorative picture", block_id="PHOTO-WORDS", order=2,
                            source_region_ids=["N00004"])
        prose_page = page(blocks=[heading, prose, photo_words])
        if payload["text"]["format"]["name"] == "PageVerification":
            value = {"pdf_page_number": 1, "decision": self.verifier_decision,
                     "reason": "Source wording checked; no estimated data introduced",
                     "source_evidence": ["N00001", "N00002", "N00003"], "remaining_uncertainties": [],
                     "corrected_page": prose_page if self.verifier_decision == "corrected" else None}
        elif self.primary_mode == "table":
            chart = chart_table("5", units="kg", series="")
            chart.update(reading_order=1, source_image_ref=ref, source_region_ids=["N00002", "N00003"])
            chart["table"]["cells"][4]["text"] = "January"
            value = page(blocks=[heading, chart, photo_words])
        else:
            value = prose_page
        return FakeResponse(value, payload["model"])


@pytest.mark.parametrize("decision", ["corrected", "accept_a"])
def test_verifier_prose_cannot_regress_prior_chart_table_or_approve_a_without_conversion(tmp_path, entry, decision):
    primary_clients = [ChartRegressionClient("prose"), ChartRegressionClient("table")]
    clients = iter(primary_clients)
    run = run_two_pass(pdf_bytes=source_pdf(), filename="chart.pdf", entry=entry, output_root=tmp_path,
        max_workers=1, auto_verify=False, pdf_configuration=PreparationConfiguration(ocr=False),
        client_factory=lambda *args: next(clients))
    state = run["workflow"]
    case_a, case_b = state["raw_case_ids"]
    assert not any(b["table"] for b in state["candidates"][case_a]["pages"][0]["blocks"])
    assert any(b["table"] for b in state["candidates"][case_b]["pages"][0]["blocks"])
    directory = Path(run["directory"])
    raw_paths = [directory / "run.json", directory / "models" / f"{case_a}.json", directory / "models" / f"{case_b}.json"]
    original_hashes = {path: digest(path.read_bytes()) for path in raw_paths}
    candidate_hashes = {case: digest(state["candidates"][case]) for case in (case_a, case_b)}
    verifier = ChartRegressionClient(verifier_decision=decision)
    verify_pages(run, [1], client_factory=lambda *args: verifier)
    record = state["verifications"][0]
    assert record["decision"]["decision"] == decision
    assert record["calls"][0]["schema_valid"]
    assert record["source_evidence_validation"]["status"] == "resolved"
    assert "chart_table_regression" in record["source_audit"]["flags"]
    assert any(issue["flag"] == "chart_table_regression" for issue in record["verification_visual_contract"])
    assert record["status"] == "unresolved" and record["acceptance_blocked"]
    assert not state["selections"]["1"]["accepted"]
    assert state["selections"]["1"]["candidate_id"] == ("V0001" if decision == "corrected" else case_a)
    assembled = state["assembly"]["document"]["pages"][0]
    assert not any(b["table"] for b in assembled["blocks"])
    assert all(not b["estimated_chart_values"] for b in assembled["blocks"])
    assert {case: digest(state["candidates"][case]) for case in (case_a, case_b)} == candidate_hashes
    assert {path: digest(path.read_bytes()) for path in raw_paths} == original_hashes
    if decision == "corrected":
        assert assembled["status"] == "partial"
        assert any("chart-derived tables" in note for note in assembled["uncertainty_notes"])
    persisted = json.loads((directory / "verification/V0001.json").read_text())
    assert persisted["prompt_version"] == "source-page-verification-v5"
    assert persisted["prompt_sha256"] == sha256(verifier.requests[0]["instructions"].encode()).hexdigest()
    assert "Do not silently replace required chart tables with prose" in verifier.requests[0]["instructions"]


def regression_pair(tmp_path, entry, rules_version=2):
    clients = iter([ChartRegressionClient("prose"), ChartRegressionClient("table")])
    return run_two_pass(pdf_bytes=source_pdf(), filename="chart.pdf", entry=entry, output_root=tmp_path,
        max_workers=1, auto_verify=False,
        pdf_configuration=PreparationConfiguration(ocr=False, content_rules_version=rules_version),
        client_factory=lambda *args: next(clients))


@pytest.mark.parametrize("rules_version", [1, 2])
def test_reload_checks_prior_chart_table_without_rewriting_raw_candidates(tmp_path, entry, rules_version):
    from pdf_content_benchmark.audit import audit_page
    from pdf_content_benchmark.two_pass import _automatic_acceptance_issues, _prepared_page, load_workflow
    run = regression_pair(tmp_path, entry, rules_version)
    verify_pages(run, [1], client_factory=lambda *args: ChartRegressionClient(verifier_decision="accept_a"))
    state = run["workflow"]
    case_a, case_b = state["raw_case_ids"]
    # Simulate a saved automatic acceptance whose historical implementation
    # omitted the prior-table guard. The source audit alone is clean here.
    prepared, _ = _prepared_page(run, 1)
    candidate_a = state["candidates"][case_a]["pages"][0]
    assert _automatic_acceptance_issues(candidate_a, audit_page(candidate_a, prepared)) == []
    state["selections"]["1"]["accepted"] = True
    state["verifications"][0]["status"] = "accepted"
    directory = Path(run["directory"])
    atomic_json(directory / "workflow.json", state)
    atomic_json(directory / "verification/V0001.json", state["verifications"][0])
    before = {str(path): digest(path.read_bytes()) for path in directory.rglob("*") if path.is_file()}
    raw_candidates = {case: deepcopy(state["candidates"][case]) for case in (case_a, case_b)}
    loaded = load_workflow(directory)
    assert loaded["workflow"]["selections"]["1"]["accepted"] is (rules_version == 1)
    if rules_version == 2:
        validation = loaded["workflow"]["acceptance_validation"][-1]
        assert validation["action"] == "downgraded_to_draft"
        assert "chart_table_regression" in validation["source_audit"]["flags"]
        assert validation["source_audit"]["raw_prior_chart_contract"][0]["flag"] == "chart_table_regression"
        assert validation["historical_verifier_record_preserved"] and validation["new_api_calls"] == 0
    assert {case: loaded["workflow"]["candidates"][case] for case in (case_a, case_b)} == raw_candidates
    assert {str(path): digest(path.read_bytes()) for path in directory.rglob("*") if path.is_file()} == before


@pytest.mark.parametrize("rules_version", [1, 2])
@pytest.mark.parametrize("decision", ["corrected", "accept_a"])
def test_recovered_saved_prose_retains_prior_chart_uncertainty_as_draft(tmp_path, entry, rules_version, decision):
    from pdf_content_benchmark.two_pass import recover_saved_verification_proposal
    run = regression_pair(tmp_path, entry, rules_version)
    verify_pages(run, [1], client_factory=lambda *args: ChartRegressionClient(verifier_decision=decision))
    directory = Path(run["directory"])
    record = run["workflow"]["verifications"][0]
    # Emulate a schema rejection retaining a useful, valid raw response; the
    # recovery function must independently reapply the current frozen rules.
    record["status"] = "failed"
    call = record["calls"][0]
    call.update(status="failed", error_category="invalid_response")
    atomic_json(directory / "verification/V0001.json", record)
    atomic_json(directory / "verification/calls" / digest("V0001")[:16] / f"{call['call_id']}.json", call)
    before = {str(path): digest(path.read_bytes()) for path in directory.rglob("*") if path.is_file()}
    original_candidates = deepcopy(run["workflow"]["candidates"])
    recovered = recover_saved_verification_proposal(run, "V0001")
    candidate = recovered["candidate_document"]["pages"][0]
    assert recovered["accepted"] is False and recovered["status"] == "draft"
    assert not any(block["table"] for block in candidate["blocks"])
    assert candidate["status"] == ("partial" if rules_version == 2 else "complete")
    if rules_version == 2:
        assert "chart_table_regression" in recovered["visual_policy"]["flags"]
        assert "chart_table_regression" in recovered["source_audit"]["flags"]
        assert recovered["acceptance_blocked"]
    else:
        assert "chart_table_regression" not in recovered["visual_policy"]["flags"]
    assert run["workflow"]["candidates"] == original_candidates
    assert {str(path): digest(path.read_bytes()) for path in directory.rglob("*") if path.is_file()} == before
