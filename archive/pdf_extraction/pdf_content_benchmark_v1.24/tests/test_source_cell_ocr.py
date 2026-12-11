"""Offline evidence, transport and no-replay tests for source-cell literal OCR."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace

import pymupdf as fitz
import pytest

from pdf_content_benchmark.storage import atomic_json, digest
from pdf_content_benchmark.validation import source_cell_ocr as probe
from pdf_content_benchmark.validation import source_painted_table_grid as grid


def source(tmp_path, *, glyph=True, second_glyph=False, crossing_neighbor=False,
           remote_word=False, outer_rectangle=False, native=True):
    directory = tmp_path/"source"
    directory.mkdir()
    path = directory/"source.pdf"
    document = fitz.open()
    page = document.new_page(width=260, height=180)
    for row in range(3):
        for column in range(2):
            page.draw_rect(fitz.Rect(20+100*column, 20+40*row, 120+100*column, 60+40*row),
                color=None, fill=(.8,.9,.95))
    if native:
        page.insert_text((25,45), "LOCAL_NATIVE_ONLY", fontsize=7)
    if glyph:
        page.draw_polyline([fitz.Point(65,14), fitz.Point(70,15), fitz.Point(70,35), fitz.Point(66,35), fitz.Point(65,30)],
            closePath=True, fill=(0,0,0))
    if second_glyph:
        page.draw_polyline([fitz.Point(85,16), fitz.Point(90,18), fitz.Point(90,33), fitz.Point(85,31)],
            closePath=True, fill=(0,0,0))
    if crossing_neighbor:
        page.draw_polyline([fitz.Point(110,30), fitz.Point(130,35), fitz.Point(110,40)],
            closePath=True, fill=(0,0,0))
    if remote_word:
        page.insert_text((30,17), "OUTSIDE_CELL", fontsize=4)
    if outer_rectangle:
        page.draw_rect(fitz.Rect(1,1,250,170), color=(0,0,0), fill=None)
    document.save(path)
    document.close()
    report = grid.analyze_pdf(path)
    assert len(report["pages"][0]["candidates"]) == 1
    candidate = report["pages"][0]["candidates"][0]
    proof = grid.source_cell_receipt(report, 1, candidate["candidate_id"], 0, 0)
    proof_path = directory/"proof.json"
    atomic_json(proof_path, proof)
    return path, proof_path, proof


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    path, proof_path, proof = source(tmp_path)
    directory = tmp_path/"diagnostic"

    def forbidden(*args, **kwargs):
        pytest.fail("Offline preparation tried to create a client or obtain a key")

    monkeypatch.setattr(probe, "create_client", forbidden)
    monkeypatch.setattr(probe.compact, "_key", forbidden)
    original_hashes = {path:digest(path.read_bytes()), proof_path:digest(proof_path.read_bytes())}
    plan = probe.prepare(directory, path, proof_path)
    assert all(digest(p.read_bytes()) == h for p,h in original_hashes.items())
    return directory, plan, proof


def payload(directory, plan):
    shared = json.loads((directory/plan["input_file"]).read_text())
    return {"model":probe.MODEL, "instructions":shared["instructions"], "input":shared["input"],
        "text":{"format":shared["schema"]}, "max_output_tokens":4096, "store":False,
        "service_tier":"default", "reasoning":{"effort":"low"}}


def response(plan, text="Literal source", readability="clear", notes=None):
    return {"pdf_page_number":plan["scope"]["pdf_page_number"], "region_id":plan["scope"]["region_id"],
        "text":text, "readability":readability, "notes":notes or []}


def fake_client(values, sent, before_http=None):
    def factory(key, parameters):
        assert parameters.snapshot() == probe.PARAMETERS.snapshot()

        def create(**request):
            if before_http:
                before_http()
            sent.append(deepcopy(request))
            value = values.pop(0)
            if isinstance(value, Exception):
                raise value
            raw = {"model":probe.MODEL, "id":f"offline-{len(sent)}", "status":"completed",
                "output_text":json.dumps(value), "usage":None}
            return SimpleNamespace(**raw, model_dump=lambda **kwargs: raw)

        return SimpleNamespace(responses=SimpleNamespace(create=create), close=lambda:None)
    return factory


def test_context_uses_all_complete_intersecting_paths_without_manual_padding(tmp_path):
    path, _, proof = source(tmp_path, second_glyph=True, outer_rectangle=True)
    context = probe.derive_source_context(path, proof)
    assert context["original_source_cell_bbox"] == proof["bbox"]
    assert context["source_context_bbox"] == {"x0":20., "y0":14., "x1":120., "y1":60.}
    assert len(context["intersecting_nonrectangle_paths"]) == 2
    assert all(row["items"] and row["extends_outside_original_cell"] for row in context["intersecting_nonrectangle_paths"])
    assert any(row["bbox"]["x0"] == 1 for row in context["excluded_pure_rectangle_paths"])
    assert context["limits"]["padding_points"] == 0
    assert context["all_intersecting_nonrectangle_source_paths_included"]
    assert not context["contains_all_nearby_glyphs_certified"]
    assert "LOCAL_NATIVE_ONLY" not in json.dumps(context)


@pytest.mark.parametrize("kind", ["crossing_neighbor", "remote_word"])
def test_ambiguous_context_intrusion_is_rejected_without_tuning(tmp_path, kind):
    path, _, proof = source(tmp_path, **{kind:True})
    with pytest.raises(ValueError, match="another measured cell|neighboring native word"):
        probe.derive_source_context(path, proof)


def test_whole_native_word_boxes_are_retained_when_their_centers_are_in_cell(tmp_path):
    path, _, _ = source(tmp_path, glyph=False, native=False)
    document = fitz.open(path)
    document[0].insert_text((30,30), "Source", fontsize=10)
    changed = path.with_name("changed.pdf")
    document.save(changed)
    document.close()
    report = grid.analyze_pdf(changed)
    candidate = report["pages"][0]["candidates"][0]
    proof = grid.source_cell_receipt(report,1,candidate["candidate_id"],0,0)
    context = probe.derive_source_context(changed,proof)
    assert context["source_context_bbox"]["y0"] < proof["bbox"]["y0"]
    assert context["center_contained_word_geometry"][0]["extends_outside_original_cell"]
    assert "Source" not in json.dumps(context["center_contained_word_geometry"])


def test_pixel_cap_is_applied_before_any_experiment_is_created(tmp_path, monkeypatch):
    path, proof_path, _ = source(tmp_path)
    monkeypatch.setitem(probe.LIMITS,"max_render_pixels",1)
    directory = tmp_path/"too-large"
    with pytest.raises(ValueError,match="pixel"):
        probe.prepare(directory,path,proof_path)
    assert not directory.exists()


def test_proof_tampering_fails_even_with_a_recomputed_receipt_checksum(tmp_path):
    path, proof_path, proof = source(tmp_path)
    proof["bbox"]["y0"] -= 1
    proof["proof_sha256"] = grid.digest({k:v for k,v in proof.items() if k != "proof_sha256"})
    atomic_json(proof_path,proof)
    with pytest.raises(ValueError,match="locally recomputed"):
        probe.prepare(tmp_path/"changed",path,proof_path)


def test_prepare_freezes_source_proof_context_and_pixel_only_request(prepared):
    directory, plan, proof = prepared
    assert probe.validate(directory) == plan
    assert plan["max_api_calls"] == 2 and plan["parameters"]["attempts"] == 1
    assert plan["parameters"]["timeout_seconds"] == 90
    shared = json.loads((directory/plan["input_file"]).read_text())
    assert "LOCAL_NATIVE_ONLY" not in json.dumps(shared)
    metadata = json.loads(shared["input"][0]["content"][0]["text"])
    assert set(metadata) == {"pdf_page_number","region_id","source_cell_bbox","source_context_bbox"}
    assert metadata["region_id"] == proof["cell_id"]
    assert len(shared["input"]) == 1
    assert [c["type"] for c in shared["input"][0]["content"]] == ["input_text","input_image"]
    assert plan["input_kinds"]["native_text"] is False and plan["input_kinds"]["original_pdf"] is False
    assert json.loads((directory/"request-budget.json").read_text())["reservations"] == []


@pytest.mark.parametrize("asset",["source.pdf","source-crop.png","source-cell-proof.json","source-context-proof.json",
    "instructions.txt","schema.json","input","code","plan"])
def test_frozen_asset_mutation_is_rejected_before_client_creation(prepared, asset):
    directory, plan, _ = prepared
    target = (directory/plan["input_file"] if asset == "input" else
        directory/"code"/next(iter(plan["code"]["files"])) if asset == "code" else
        directory/"probe-plan.json" if asset == "plan" else directory/asset)
    if asset.endswith(".json") or asset in ("plan","input"):
        data = json.loads(target.read_text())
        data["changed"] = True
        atomic_json(target,data)
    else:
        target.write_bytes(target.read_bytes()+b"changed")
    with pytest.raises((ValueError,KeyError,json.JSONDecodeError)):
        probe.extract(directory,api_key="offline",client_factory=lambda *a:pytest.fail("client created"))
    assert not (directory/"extract.started.json").exists()


def test_budget_caps_calls_and_rejects_changed_payload(prepared):
    directory, plan, _ = prepared
    request = payload(directory,plan)
    altered = deepcopy(request)
    altered["reasoning"]["effort"] = "medium"
    with pytest.raises(ValueError,match="contract"):
        probe.SourceCellBudget(directory).reserve(altered,"independent-1")
    assert not json.loads((directory/"request-budget.json").read_text())["reservations"]
    probe.SourceCellBudget(directory).reserve(request,"independent-1")
    with pytest.raises(ValueError,match="duplicate"):
        probe.SourceCellBudget(directory).reserve(request,"independent-1")
    probe.SourceCellBudget(directory).reserve(request,"independent-2")
    with pytest.raises(ValueError,match="limit"):
        probe.SourceCellBudget(directory).reserve(request,"independent-2")


def test_failed_first_call_consumes_slot_and_raw_evidence_survives(prepared):
    directory, plan, _ = prepared
    sent = []

    def before_http():
        ledger = json.loads((directory/"request-budget.json").read_text())
        assert len(ledger["reservations"]) == len(sent)+1

    result = probe.extract(directory,api_key="offline",client_factory=fake_client(
        [RuntimeError("offline simulated failure"),response(plan)],sent,before_http),progress=lambda e:None)
    assert len(sent) == 2 and sent[0] == sent[1] == payload(directory,plan)
    assert [row["status"] for row in result["attempts"]] == ["failed","succeeded"]
    assert result["api_requests_reserved"] == 2 and result["consensus"]["status"] == "unresolved"
    assert len(list((directory/"calls").rglob("*.json"))) == 2
    assert len(list((directory/"attempts").glob("*.json"))) == 2
    with pytest.raises(ValueError,match="already attempted"):
        probe.extract(directory,api_key="offline",client_factory=lambda *a:pytest.fail("replayed transport"))


@pytest.mark.parametrize("text,readability,notes,agrees",[
    ("Literal source","clear",[],True), ("Literal source ","clear",[],False),
    ("literal source","clear",[],False), ("Literal source","uncertain",[],False),
    ("Literal source","clear",["Possibly clipped"],False), ("","no_text",[],False),
])
def test_positive_consensus_is_exact_and_uncertainty_free(prepared,text,readability,notes,agrees):
    directory, plan, _ = prepared
    result = probe.extract(directory,api_key="offline",client_factory=fake_client(
        [response(plan),response(plan,text,readability,notes)],[]),progress=lambda e:None)
    decision = result["consensus"]
    assert (decision["status"] == "exact_clear_agreement") is agrees
    assert not decision["human_reviewed"] and not decision["fidelity_certified"]
    assert not decision["absence_of_text_certified"] and not decision["active_gate_evidence"]
    assert not decision["independent_models"] and not decision["page_acceptance_changed"]


def test_duplicate_attempt_identity_never_produces_consensus(prepared):
    _, plan, _ = prepared
    row = {"attempt_id":"independent-1","status":"succeeded","output":response(plan)}
    assert probe.consensus([row,deepcopy(row)],plan["scope"])["status"] == "unresolved"


def test_saved_page40_context_covers_every_intersecting_path_and_keeps_original_cell(tmp_path):
    base = Path(__file__).resolve().parents[1]
    pdf = base/"outputs/2026-10-20_sentence_scope_source-v2/source.pdf"
    proof_path = base/"validation/improvements_2026_10_20/source-painted-table-grid/page40-whole-top-source-cell-proof.json"
    if not pdf.exists() or not proof_path.exists():
        pytest.skip("Local immutable source evidence unavailable")
    before = {pdf:digest(pdf.read_bytes()),proof_path:digest(proof_path.read_bytes())}
    proof = json.loads(proof_path.read_text())
    context = probe.derive_source_context(pdf,proof)
    assert context["original_source_cell_bbox"] == proof["bbox"]
    assert context["source_context_bbox"]["y0"] < proof["bbox"]["y0"]
    paths = context["intersecting_nonrectangle_paths"]
    assert [(p["drawing_index"],p["paint_sequence_number"]) for p in paths] == [(36,47)]
    assert len(paths[0]["items"]) == 6
    assert context["pixel_size"] == [2839,175]
    bounds = probe._rect(context["source_context_bbox"])
    assert all(bounds.contains(probe._rect(row["bbox"])) for row in paths)
    assert all(digest(path.read_bytes()) == hashed for path,hashed in before.items())
