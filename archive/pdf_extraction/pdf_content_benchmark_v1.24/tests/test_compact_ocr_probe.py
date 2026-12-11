"""Offline guards for a two-request, source-crop-only OCR experiment."""
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
from types import SimpleNamespace

from PIL import Image
import pytest

from pdf_content_benchmark.storage import atomic_json, digest
from pdf_content_benchmark.validation import probe_compact_ocr as probe


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    source, directory = tmp_path / "source", tmp_path / "probe"
    source.mkdir()
    pdf = b"source PDF fixture; not transmitted"
    (source / "source.pdf").write_bytes(pdf)
    image = BytesIO()
    Image.new("RGB", (30, 50), "white").save(image, format="PNG")
    crop = image.getvalue()
    crop_ref = "pdf/images/compact.png"
    (source / "pdf/images").mkdir(parents=True)
    (source / crop_ref).write_bytes(crop)
    scope_box = {"x0": 1, "y0": 2, "x1": 31, "y1": 52}
    page = {"pdf_page_number": 40, "native_text": "DO NOT TRANSMIT NATIVE WORDING",
        "ocr_text": "DO NOT TRANSMIT OTHER OCR", "visual_coverage": {"regions": [{
            "region_id": "VR0001", "kind": "compact_vector_mark", "bbox": scope_box,
            "source_bbox": {"x0": 3, "y0": 4, "x1": 29, "y1": 50},
            "ref": crop_ref, "sha256": digest(crop), "attempts": [{"text": "DO NOT TRANSMIT PRIOR ANSWER"}]}]}}
    page["prepared_page_sha256"] = digest(page)
    atomic_json(source / "pdf/pages/00040.json", page)
    atomic_json(source / "run.json", {"document": {"filename": "fixture.pdf", "pdf_sha256": digest(pdf),
        "total_pdf_pages": 44}, "models": [{"output": "DO NOT TRANSMIT MODEL ANSWER"}]})

    def forbidden(*args, **kwargs):
        raise AssertionError("Offline preparation tried to construct a client or obtain a key")

    monkeypatch.setattr(probe, "create_client", forbidden)
    monkeypatch.setattr(probe, "_key", forbidden)
    plan = probe.prepare(directory, source)
    return directory, source, plan


def request(directory, plan):
    shared = json.loads((directory / plan["input_file"]).read_text())
    return {"model": probe.MODEL, "instructions": shared["instructions"], "input": shared["input"],
        "text": {"format": shared["schema"]}, "max_output_tokens": 4096, "store": False,
        "service_tier": "default", "reasoning": {"effort": "low"}}


def response(text="X", readability="clear", page=40, region="VR0001", **extra):
    return {"pdf_page_number": page, "region_id": region, "text": text,
        "readability": readability, "notes": [], **extra}


def fake_client(values, sent):
    def factory(key, parameters):
        assert parameters.reasoning_effort == "low"
        assert parameters.max_output_tokens == 4096
        assert parameters.timeout_seconds == 90
        assert parameters.attempts == 1

        def create(**payload):
            sent.append(deepcopy(payload))
            value = values.pop(0)
            if isinstance(value, Exception):
                raise value
            raw = {"model": probe.MODEL, "id": f"offline-{len(sent)}", "status": "completed",
                "output_text": value if isinstance(value, str) else json.dumps(value), "usage": None}
            return SimpleNamespace(**raw, model_dump=lambda **kwargs: raw)

        return SimpleNamespace(responses=SimpleNamespace(create=create), close=lambda: None)
    return factory


def test_preparation_is_crop_only_and_freezes_hashes_schema_and_implementation(prepared):
    directory, source, plan = prepared
    assert probe.validate(directory) == plan
    assert plan["max_api_calls"] == 2
    assert plan["parameters"]["timeout_seconds"] == 90
    assert plan["parameters"]["attempts"] == 1
    assert plan["schema_version"] == "region-ocr-v1"
    assert plan["scope"]["pdf_page_number"] == 40 and plan["scope"]["region_id"] == "VR0001"
    assert (directory / "source-crop.png").read_bytes() == (source / plan["source"]["crop_ref"]).read_bytes()
    shared = json.loads((directory / plan["input_file"]).read_text())
    assert "DO NOT TRANSMIT" not in json.dumps(shared)
    metadata = json.loads(shared["input"][0]["content"][0]["text"])
    assert set(metadata) == {"pdf_page_number", "region_id", "source_bbox", "crop_bbox"}
    assert [c["type"] for c in shared["input"][0]["content"]] == ["input_text", "input_image"]
    assert shared["input"][0]["content"][1]["detail"] == "high"
    assert plan["input_kinds"]["native_text"] is False
    assert plan["input_kinds"]["reference_answers"] is False
    assert json.loads((directory / "request-budget.json").read_text())["reservations"] == []
    assert not (directory / "source.pdf").exists()
    assert plan["human_reviewed"] is False and plan["fidelity_certified"] is False


@pytest.mark.parametrize("target", ["crop", "input", "schema", "instructions", "code", "plan"])
def test_any_frozen_asset_mutation_blocks_transport(prepared, target):
    directory, _, plan = prepared
    paths = {"crop": directory / "source-crop.png", "input": directory / plan["input_file"],
        "schema": directory / "schema.json", "instructions": directory / "instructions.txt",
        "code": directory / "code" / next(iter(plan["code"]["files"])), "plan": directory / "probe-plan.json"}
    path = paths[target]
    if target == "plan":
        value = json.loads(path.read_text()); value["max_api_calls"] = 3
        atomic_json(path, value)
    else:
        path.write_bytes(path.read_bytes() + b"\nchanged")
    with pytest.raises((ValueError, json.JSONDecodeError)):
        probe.extract(directory, api_key="offline", client_factory=lambda *a: pytest.fail("transport created"))
    assert not (directory / "extract.started.json").exists()


@pytest.mark.parametrize("mutate", [
    lambda p: p.update(model="another-model"),
    lambda p: p.update(max_output_tokens=8192),
    lambda p: p.update(reasoning={"effort": "medium"}),
    lambda p: p.update(temperature=0),
    lambda p: p.update(store=True),
    lambda p: p["input"].append({"role": "user", "content": [{"type": "input_text", "text": "candidate answer"}]}),
    lambda p: p["text"]["format"].update(strict=False),
])
def test_budget_rejects_any_request_override_without_spending(prepared, mutate):
    directory, _, plan = prepared
    payload = request(directory, plan)
    mutate(payload)
    with pytest.raises(ValueError, match="contract"):
        probe.ProbeBudget(directory).reserve(payload, "independent-1")
    assert json.loads((directory / "request-budget.json").read_text())["reservations"] == []


def test_budget_is_durable_across_instances_and_caps_duplicate_attempts(prepared):
    directory, _, plan = prepared
    payload = request(directory, plan)
    probe.ProbeBudget(directory).reserve(payload, "independent-1")
    with pytest.raises(ValueError, match="duplicate"):
        probe.ProbeBudget(directory).reserve(payload, "independent-1")
    probe.ProbeBudget(directory).reserve(payload, "independent-2")
    with pytest.raises(ValueError, match="limit"):
        probe.ProbeBudget(directory).reserve(payload, "independent-2")
    rows = json.loads((directory / "request-budget.json").read_text())["reservations"]
    assert len(rows) == 2 and all(not row["refunded_on_failure"] for row in rows)


def test_failures_are_consumed_before_http_and_do_not_stop_independent_second_call(prepared):
    directory, _, plan = prepared
    sent = []
    underlying = fake_client([RuntimeError("offline failure"), response("X")], sent)

    def factory(key, params):
        client = underlying(key, params)
        send = client.responses.create

        def checked(**payload):
            ledger = json.loads((directory / "request-budget.json").read_text())
            assert len(ledger["reservations"]) == len(sent)+1
            return send(**payload)

        client.responses.create = checked
        return client

    result = probe.extract(directory, api_key="offline", client_factory=factory, progress=lambda e: None)
    assert len(sent) == 2 and sent[0] == sent[1] == request(directory, plan)
    assert [a["status"] for a in result["attempts"]] == ["failed", "succeeded"]
    assert result["consensus"]["status"] == "unresolved" and result["api_requests_reserved"] == 2
    assert len(list((directory / "calls").rglob("*.json"))) == 2
    assert len(list((directory / "attempts").glob("*.json"))) == 2
    with pytest.raises(ValueError, match="already attempted"):
        probe.extract(directory, api_key="offline", client_factory=factory)
    assert len(sent) == 2


@pytest.mark.parametrize("second,agrees", [
    (response("X"), True), (response("X "), False), (response("x"), False),
    (response("X", "uncertain"), False), (response("", "no_text"), False),
    (response("X", page=41), False), (response("X", region="VR9999"), False),
    (response("", "clear"), False), ("{unfinished", False), (response("X", unexpected=1), False),
])
def test_exact_clear_consensus_requires_both_valid_scoped_independent_responses(prepared, second, agrees):
    directory, _, _ = prepared
    sent = []
    result = probe.extract(directory, api_key="offline", client_factory=fake_client([response("X"), second], sent), progress=lambda e: None)
    consensus = result["consensus"]
    assert (consensus["status"] == "exact_clear_agreement") is agrees
    assert consensus["text"] == ("X" if agrees else None)
    assert consensus["human_reviewed"] is False and consensus["fidelity_certified"] is False
    assert consensus["absence_of_text_certified"] is False
    assert len(sent) == 2


def test_two_no_text_responses_never_certify_absence(prepared):
    directory, _, _ = prepared
    result = probe.extract(directory, api_key="offline",
        client_factory=fake_client([response("", "no_text"), response("", "no_text")], []), progress=lambda e: None)
    assert [a["status"] for a in result["attempts"]] == ["succeeded", "succeeded"]
    assert result["consensus"]["status"] == "unresolved"
    assert result["consensus"]["absence_of_text_certified"] is False


def test_no_text_with_characters_is_retained_but_failed(prepared):
    directory, _, _ = prepared
    result = probe.extract(directory, api_key="offline",
        client_factory=fake_client([response("X", "no_text"), response("X", "no_text")], []), progress=lambda e: None)
    assert all(a["status"] == "failed" and a["output"]["text"] == "X" for a in result["attempts"])
    assert all(a["calls"][0]["parsed_response"]["text"] == "X" for a in result["attempts"])


def test_extract_crash_claim_prevents_paid_resume_without_refunding(prepared):
    directory, _, _ = prepared
    (directory / "extract.started.json").write_text('{"interrupted":true}')
    with pytest.raises(FileExistsError):
        probe.extract(directory, api_key="offline", client_factory=lambda *args: pytest.fail("duplicate transport"))
    assert json.loads((directory / "request-budget.json").read_text())["reservations"] == []


def test_source_hash_and_region_restrictions_fail_before_output_creation(prepared, tmp_path):
    _, source, _ = prepared
    directory = tmp_path / "another-probe"
    with pytest.raises(ValueError, match="known compact"):
        probe.prepare(directory, source, region_id="VR9999")
    assert not directory.exists()
    (source / "source.pdf").write_bytes(b"changed source PDF")
    with pytest.raises(ValueError, match="PDF hash"):
        probe.prepare(directory, source)
    assert not directory.exists()


def test_prompt_is_literal_model_agnostic_and_contains_no_expected_answer():
    assert "stylized letters and numerals" in probe.INSTRUCTIONS
    assert "Do not complete clipped edge fragments" in probe.INSTRUCTIONS
    assert "does not certify absence" in probe.INSTRUCTIONS
    assert "gpt-6-luna" not in probe.INSTRUCTIONS and "VR0001" not in probe.INSTRUCTIONS
    assert "Day 1" not in probe.INSTRUCTIONS
    assert set(probe.RegionOCR.model_fields) == {"pdf_page_number", "region_id", "text", "readability", "notes"}


@pytest.fixture
def drawable_source(prepared):
    import pymupdf as fitz
    from pdf_content_benchmark.pdf_processing import render

    directory, source, _ = prepared
    with fitz.open() as document:
        for _ in range(44):
            document.new_page(width=100, height=120)
        page = document[39]
        page.draw_rect(fitz.Rect(30, 40, 50, 70), color=None, fill=(0, 0, 0))
        # Neighbors are intentionally clipped by the archived padded crop.
        page.draw_rect(fitz.Rect(20, 42, 28, 68), color=None, fill=(1, 0, 0))
        page.draw_rect(fitz.Rect(52, 42, 60, 68), color=None, fill=(0, 0, 1))
        pdf = document.tobytes()
        render(page, source / "pdf/images/compact.png", SimpleNamespace(render_dpi=400,
            max_render_pixels=4_000_000), clip=fitz.Rect(24, 34, 56, 76))
    (source / "source.pdf").write_bytes(pdf)
    run = json.loads((source / "run.json").read_text())
    run["document"]["pdf_sha256"] = digest(pdf)
    atomic_json(source / "run.json", run)
    path = source / "pdf/pages/00040.json"
    page = json.loads(path.read_text())
    region = page["visual_coverage"]["regions"][0]
    region.update({"source_drawing_index": 0, "source_bbox": {"x0":30, "y0":40, "x1":50, "y1":70},
        "bbox": {"x0":24, "y0":34, "x1":56, "y1":76},
        "sha256": digest((source / "pdf/images/compact.png").read_bytes())})
    page["prepared_page_sha256"] = digest({k:v for k,v in page.items() if k != "prepared_page_sha256"})
    atomic_json(path, page)
    return source, directory.parent / "tight-probe"


def test_tight_crop_removes_clipped_neighbors_using_only_exact_source_geometry(drawable_source):
    source, directory = drawable_source
    before = {str(path.relative_to(source)): digest(path.read_bytes()) for path in source.rglob("*") if path.is_file()}
    plan = probe.prepare(directory, source, tight_source_bbox=True)
    assert probe.validate(directory) == plan
    assert plan["scope"]["crop_bbox"] == plan["scope"]["source_bbox"] == {"x0":30, "y0":40, "x1":50, "y1":70}
    receipt = plan["crop_preparation"]
    assert receipt["mode"] == "tight_source_bbox" and receipt["padding_points"] == 0
    assert receipt["render_dpi"] == 400 and receipt["source_drawing_index"] == 0
    assert receipt["source_pdf_sha256"] == plan["source"]["document"]["pdf_sha256"]
    assert receipt["transmitted_crop_sha256"] != receipt["original_padded_crop_sha256"]
    assert (directory / "source-crop-original-padded.png").read_bytes() == (source / "pdf/images/compact.png").read_bytes()
    tight = Image.open(directory / "source-crop.png").convert("RGB")
    padded = Image.open(directory / "source-crop-original-padded.png").convert("RGB")
    red_or_blue = lambda rgb: (rgb[0] > 180 and rgb[2] < 60) or (rgb[2] > 180 and rgb[0] < 60)
    assert any(red_or_blue(pixel) for pixel in padded.getdata())
    assert not any(red_or_blue(pixel) for pixel in tight.getdata())
    assert tight.width < padded.width and tight.height < padded.height
    assert receipt["pixel_size"] == list(tight.size)
    shared = json.loads((directory / plan["input_file"]).read_text())
    assert shared["instructions"] == probe.INSTRUCTIONS
    assert shared["schema"] == probe._schema()
    assert "DO NOT TRANSMIT" not in json.dumps(shared)
    assert before == {str(path.relative_to(source)): digest(path.read_bytes()) for path in source.rglob("*") if path.is_file()}
    assert json.loads((directory / "request-budget.json").read_text())["reservations"] == []


@pytest.mark.parametrize("change", ["shrink_to_guessed_glyph", "wrong_drawing", "missing_drawing", "outside_page"])
def test_tight_crop_rejects_unverified_or_clipped_source_bounds(drawable_source, change):
    source, directory = drawable_source
    path = source / "pdf/pages/00040.json"
    page = json.loads(path.read_text())
    region = page["visual_coverage"]["regions"][0]
    if change == "shrink_to_guessed_glyph":
        region["source_bbox"]["x0"] = 35
    elif change == "wrong_drawing":
        region["source_drawing_index"] = 1
    elif change == "missing_drawing":
        del region["source_drawing_index"]
    else:
        region["source_bbox"]["x0"] = -1
    page["prepared_page_sha256"] = digest({k:v for k,v in page.items() if k != "prepared_page_sha256"})
    atomic_json(path, page)
    with pytest.raises(ValueError, match="source|drawing"):
        probe.prepare(directory, source, tight_source_bbox=True)
    assert not directory.exists()


@pytest.mark.parametrize("asset", ["source-crop-original-padded.png", "crop-preparation.json"])
def test_tight_original_and_render_receipt_are_frozen_before_http(drawable_source, asset):
    source, directory = drawable_source
    probe.prepare(directory, source, tight_source_bbox=True)
    path = directory / asset
    path.write_bytes(path.read_bytes()+b"changed")
    with pytest.raises(ValueError):
        probe.extract(directory, api_key="offline", client_factory=lambda *a: pytest.fail("created transport"))
    assert not (directory / "extract.started.json").exists()


def test_tight_crop_uncertain_clipped_transcriptions_do_not_gain_consensus(drawable_source):
    source, directory = drawable_source
    probe.prepare(directory, source, tight_source_bbox=True)
    result = probe.extract(directory, api_key="offline", client_factory=fake_client([
        response("fragment", "uncertain"), response("fragment", "uncertain")], []), progress=lambda e: None)
    assert result["consensus"]["status"] == "unresolved"
    assert result["consensus"]["human_reviewed"] is False
    assert result["api_requests_reserved"] == 2


def test_target_context_padding2_preserves_source_pixels_and_assigns_only_measured_roi(drawable_source):
    import pymupdf as fitz

    source, directory = drawable_source
    plan = probe.prepare(directory, source, target_context_padding2=True)
    assert probe.validate(directory) == plan
    assert plan["prompt_version"] == probe.TARGET_PROMPT_VERSION
    assert plan["scope"]["crop_bbox"] == {"x0":28, "y0":38, "x1":52, "y1":72}
    assert plan["scope"]["source_bbox"] == {"x0":30, "y0":40, "x1":50, "y1":70}
    preparation = plan["crop_preparation"]
    assert preparation["padding_points"] == 2 and preparation["render_dpi"] == 400
    assert preparation["target_pixel_bbox"] == plan["scope"]["target_pixel_bbox"]
    raster = (fitz.Rect(28,38,52,72) * fitz.Matrix(400/72,400/72)).irect
    target = fitz.Rect(30,40,50,70) * fitz.Matrix(400/72,400/72)
    assert plan["scope"]["target_pixel_bbox"] == {"x0":target.x0-raster.x0,
        "y0":target.y0-raster.y0,"x1":target.x1-raster.x0,"y1":target.y1-raster.y0}
    crop, receipt = probe._source_crop(source / "source.pdf",40,44,
        json.loads((source / "pdf/pages/00040.json").read_text())["visual_coverage"]["regions"][0], context_padding=2)
    assert crop == (directory / "source-crop.png").read_bytes()
    assert receipt["target_pixel_bbox"] == preparation["target_pixel_bbox"]
    shared = json.loads((directory / plan["input_file"]).read_text())
    assert shared["instructions"] == probe.TARGET_INSTRUCTIONS
    assert "clipped" in shared["instructions"].lower()
    assert "DO NOT TRANSMIT" not in json.dumps(shared)
    metadata = json.loads(shared["input"][0]["content"][0]["text"])
    assert set(metadata) == {"pdf_page_number","region_id","source_bbox","crop_bbox","target_pixel_bbox"}
    assert metadata["target_pixel_bbox"] == plan["scope"]["target_pixel_bbox"]
    assert plan["parameters"] == probe.PARAMETERS.snapshot() and plan["max_api_calls"] == 2


@pytest.mark.parametrize("mutation", ["target_outside_image", "crop_margin", "raster_origin", "changed_source_target"])
def test_target_context_tampering_cannot_change_target_or_context_geometry(drawable_source, mutation):
    source, directory = drawable_source
    plan = probe.prepare(directory, source, target_context_padding2=True)
    if mutation == "target_outside_image":
        plan["scope"]["target_pixel_bbox"]["x1"] = plan["crop_preparation"]["pixel_size"][0]+1
        plan["crop_preparation"]["target_pixel_bbox"] = deepcopy(plan["scope"]["target_pixel_bbox"])
    elif mutation == "crop_margin":
        plan["scope"]["crop_bbox"]["x0"] -= 1
        plan["crop_preparation"]["rendered_crop_bbox"] = deepcopy(plan["scope"]["crop_bbox"])
    elif mutation == "raster_origin":
        plan["crop_preparation"]["rendered_raster_bbox"]["x0"] += 1
    else:
        plan["scope"]["source_bbox"]["x0"] += 1
    with pytest.raises(ValueError, match="Target/context"):
        probe._validate_target_geometry(plan)


def test_target_context_uncertain_and_empty_reads_still_cannot_agree(drawable_source):
    source, directory = drawable_source
    probe.prepare(directory, source, target_context_padding2=True)
    result = probe.extract(directory, api_key="offline", client_factory=fake_client([
        response("", "no_text"), response("fragment", "uncertain")], []), progress=lambda e: None)
    assert result["consensus"]["status"] == "unresolved"
    assert result["consensus"]["absence_of_text_certified"] is False
    assert result["api_requests_reserved"] == 2


def test_source_crop_padding_is_fixed_and_modes_are_exclusive(drawable_source):
    source, directory = drawable_source
    with pytest.raises(ValueError, match="one crop"):
        probe.prepare(directory, source, target_context_padding2=True, tight_source_bbox=True)
    assert not directory.exists()
    region = json.loads((source / "pdf/pages/00040.json").read_text())["visual_coverage"]["regions"][0]
    with pytest.raises(ValueError, match="fixed 2-point"):
        probe._source_crop(source / "source.pdf",40,44,region,context_padding=3)


def test_prior_literal_prompt_is_unchanged_and_target_prompt_is_neutral():
    assert probe._prompt({"mode":"archived_padded_crop"}) == ("literal-crop-ocr-v1",probe.INSTRUCTIONS)
    assert probe._prompt({"mode":"tight_source_bbox"}) == ("literal-crop-ocr-v1",probe.INSTRUCTIONS)
    assert digest(probe.INSTRUCTIONS.encode()) == "137e063b17220b6541a3a77f3062c45ae94414a54da58877046942adaf9e6c23"
    assert "source_bbox" in probe.TARGET_INSTRUCTIONS and "target_pixel_bbox" in probe.TARGET_INSTRUCTIONS
    assert "gpt-6-luna" not in probe.TARGET_INSTRUCTIONS and "VR0001" not in probe.TARGET_INSTRUCTIONS
    assert "Day 1" not in probe.TARGET_INSTRUCTIONS
