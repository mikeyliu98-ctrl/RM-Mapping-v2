"""Human corrections preserve wording and never approve untouched pages or gold."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from pdf_content_benchmark.evaluation import page_text, tokens
from pdf_content_benchmark.human_feedback import replay_feedback
from pdf_content_benchmark.reviewed_output import load_reviewed_output

ROOT = Path(__file__).resolve().parents[1]
PRIOR = ROOT / "outputs/2026-10-20_source_reviewed_Yelemat_Tirufat_final_v2"
FEEDBACK = ROOT / "validation/human_feedback_2026_10_20/feedback.json"


@pytest.fixture
def inputs():
    if not PRIOR.is_dir() or not FEEDBACK.is_file():
        pytest.skip("Local human-reviewed source fixture unavailable")
    loaded = load_reviewed_output(PRIOR)
    return loaded["document"], loaded["manifest"], json.loads(FEEDBACK.read_text())


def test_replay_keeps_two_pending_and_preserves_every_literal_token(inputs):
    document, manifest, feedback = inputs
    before = deepcopy(inputs)
    result = replay_feedback(*inputs)
    assert inputs == before
    assert result["unresolved_pages"] == [32, 37]
    assert len(result["manifest"]["accepted_pages"]) == 42
    assert result["human_feedback_pages"] == [19, 21, 25, 30, 33, 36, 41]
    assert result["human_corrected_pages"] == [25, 41]
    for old, new in zip(document["pages"], result["document"]["pages"]):
        assert tokens(page_text(old)) == tokens(page_text(new))
        if old["pdf_page_number"] not in [25, 41]:
            assert old == new
    assert replay_feedback(*inputs) == result


def test_serials_become_separate_paragraphs_without_guessing_boxes(inputs):
    result = replay_feedback(*inputs)
    page = result["document"]["pages"][24]
    paragraphs = [b for b in page["blocks"] if "-human-" in b["block_id"]]
    assert [b["text"][0] for b in paragraphs] == list("CDEFGHI")
    assert all(b["block_type"] == "paragraph" and b["bbox"] is None and not b["list_items"] for b in paragraphs)
    assert all(b["pdf_page_number"] == 25 for b in paragraphs)


def test_table_title_moves_outside_grid_without_losing_cell_spans(inputs):
    prior = next(b["table"] for b in inputs[0]["pages"][40]["blocks"] if b["table"])
    page = replay_feedback(*inputs)["document"]["pages"][40]
    title = next(b for b in page["blocks"] if b["block_type"] == "title")
    block = next(b for b in page["blocks"] if b["table"])
    assert title["text"] == "Day 2 Sunday, 25 December 2022" and title["bbox"] is None
    assert title["reading_order"] + 1 == block["reading_order"]
    assert block["table"]["row_count"] == 7 and block["table"]["column_count"] == 4
    assert block["table"]["cells"] == [{**c, "row": c["row"] - 1} for c in prior["cells"] if c["row"] > 0]
    assert [c["text"] for c in block["table"]["cells"][:4]] == ["Time", "Theme", "Responsibility", "Session moderator/s"]


@pytest.mark.parametrize("mutation", ["page", "document", "duplicate", "unreviewed_page", "title", "list", "attribution", "scope"])
def test_feedback_cannot_be_replayed_against_different_content_or_unreviewed_pages(inputs, mutation):
    document, manifest, feedback = inputs
    if mutation == "page":
        feedback["pages"][0]["source_page_sha256"] = "wrong"
    elif mutation == "document":
        feedback["base_document_sha256"] = "wrong"
    elif mutation == "duplicate":
        feedback["pages"].append(deepcopy(feedback["pages"][0]))
    elif mutation == "unreviewed_page":
        feedback["pages"][0]["pdf_page_number"] = 1
    elif mutation == "title":
        feedback["pages"][-1]["operations"][0]["text"] = "Day 3 invented"
    elif mutation == "list":
        feedback["pages"][2]["operations"][0]["labels"] = list("DCEFG")
    elif mutation == "attribution":
        feedback["pages"][-2]["operations"][0]["text"] = "Invented person"
    elif mutation == "scope":
        feedback["scope"] = "all_pages_approved"
    with pytest.raises(ValueError):
        replay_feedback(document, manifest, feedback)


def test_export_is_replayable_and_reference_stays_pending(inputs, tmp_path):
    from pdf_content_benchmark.validation.apply_human_feedback import build
    from pdf_content_benchmark.storage import atomic_json
    output = tmp_path / "reviewed"
    receipt = build(PRIOR, FEEDBACK, output)
    loaded = load_reviewed_output(output)
    assert loaded["receipt"]["unresolved_pages"] == [32, 37]
    assert receipt["prior_assembly_unchanged"] and receipt["new_api_calls"] == 0
    assert not receipt["human_reviewed"] and not receipt["fidelity_certified"]
    reference = json.loads((output / "reference-draft.json").read_text())
    assert reference["reviewed_pages"] == [] and not reference["metadata"]["human_approved"]
    checklist = json.loads((output / "human-review-checklist.json").read_text())
    assert all(row["text_fidelity"] == "Unreviewed" for row in checklist["pages"])
    # A change to the exact feedback invalidates the receipt, even when content is unchanged.
    feedback = json.loads((output / "human-feedback.json").read_text())
    feedback["pages"][0]["verbatim_feedback"] += " altered"
    atomic_json(output / "human-feedback.json", feedback)
    with pytest.raises(ValueError):
        load_reviewed_output(output)


def test_human_feedback_viewer_labels_acceptance_and_renders_table_title(monkeypatch):
    from streamlit.testing.v1 import AppTest
    output = ROOT / "outputs/2026-10-20_human_feedback_Yelemat_Tirufat"
    if not output.is_dir():
        pytest.skip("Saved human-feedback assembly unavailable")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    app = AppTest.from_file(str(ROOT / "app.py")).run(timeout=20)
    next(s for s in app.selectbox if s.label == "Saved assembled draft").select(output).run(timeout=20)
    assert not app.exception, [e.message for e in app.exception]
    assert any("42/44" in m.value and "7 resolved through human feedback" in m.value and "2 pending" in m.value for m in app.markdown)
    next(s for s in app.selectbox if s.label == "Inspect actual PDF page").select(25).run(timeout=20)
    serials = [m.value for m in app.markdown if any(m.value.startswith(label + " ") for label in "CDEFGHI")]
    assert [s[0] for s in serials] == list("CDEFGHI")
    next(s for s in app.selectbox if s.label == "Inspect actual PDF page").select(41).run(timeout=20)
    assert not app.exception
    assert any("### Day 2 Sunday, 25 December 2022" == m.value for m in app.markdown)
    frame = app.dataframe[0].value
    assert frame.shape == (7, 4) and frame.iloc[0].tolist() == ["Time", "Theme", "Responsibility", "Session moderator/s"]
    assert any(d.label == "Download recorded human feedback" for d in app.get("download_button"))
