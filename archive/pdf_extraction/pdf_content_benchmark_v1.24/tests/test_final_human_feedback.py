"""The final two human decisions close the queue without changing literal text."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from pdf_content_benchmark.evaluation import page_text, tokens
from pdf_content_benchmark.human_feedback import replay_feedback
from pdf_content_benchmark.reviewed_output import load_reviewed_output

ROOT = Path(__file__).resolve().parents[1]
PRIOR = ROOT / "outputs/2026-10-20_source_reviewed_Yelemat_Tirufat_final_v2"
FEEDBACK = ROOT / "validation/human_feedback_final_2026_10_20/feedback.json"


@pytest.fixture
def inputs():
    if not PRIOR.is_dir() or not FEEDBACK.is_file():
        pytest.skip("Local final human feedback fixture unavailable")
    loaded = load_reviewed_output(PRIOR)
    return loaded["document"], loaded["manifest"], json.loads(FEEDBACK.read_text())


def test_final_decisions_close_queue_and_preserve_wording_and_prior_corrections(inputs):
    result = replay_feedback(*inputs)
    assert result["unresolved_pages"] == [] and result["status"] == "accepted"
    assert result["manifest"]["accepted_pages"] == list(range(1, 45))
    assert result["human_feedback_pages"] == [19, 21, 25, 30, 32, 33, 36, 37, 41]
    assert result["human_corrected_pages"] == [25, 32, 41]
    previous = json.loads((ROOT / "outputs/2026-10-20_human_feedback_Yelemat_Tirufat/assembled.json").read_text())
    changed = []
    for old, new in zip(previous["pages"], result["document"]["pages"]):
        assert tokens(page_text(old)) == tokens(page_text(new))
        if old != new:
            changed.append(new["pdf_page_number"])
    assert changed == [32]
    subtitle = next(b for b in result["document"]["pages"][31]["blocks"] if b["block_id"] == "P00032-p32-b4")
    assert subtitle["block_type"] == "heading" and subtitle["heading_level"] == 2
    assert subtitle["text"] == "Efficient Artificial Insemination service delivery through public-private partnerships— a contribution to Yelemat Tirufat"
    assert "\n" not in subtitle["text"]


def test_footnote_confirmation_preserves_both_marker_and_single_note(inputs):
    page = replay_feedback(*inputs)["document"]["pages"][36]
    notes = [b for b in page["blocks"] if b["block_type"] == "footnote"]
    assert len(notes) == 1 and notes[0]["text"].startswith("5 These include, Afar,")
    assert notes[0] == next(b for b in inputs[0]["pages"][36]["blocks"] if b["block_type"] == "footnote")
    assert sum(b["text"].count("present⁵") for b in page["blocks"]) == 1


@pytest.mark.parametrize("change", ["wording", "original_text", "original_type", "footnote_type"])
def test_structural_edit_and_confirmation_reject_content_or_type_mismatch(inputs, change):
    document, manifest, feedback = deepcopy(inputs)
    subtitle = next(r for r in feedback["pages"] if r["pdf_page_number"] == 32)["operations"][0]
    footnote = next(r for r in feedback["pages"] if r["pdf_page_number"] == 37)["operations"][0]
    if change == "wording":
        subtitle["text"] += " invented"
    elif change == "original_text":
        subtitle["expected_text"] += " unexpected"
    elif change == "original_type":
        subtitle["expected_block_type"] = "paragraph"
    else:
        footnote["block_type"] = "paragraph"
    with pytest.raises(ValueError):
        replay_feedback(document, manifest, feedback)


def test_final_export_keeps_full_reference_approval_separate(inputs, tmp_path):
    from pdf_content_benchmark.validation.apply_human_feedback import build
    output = tmp_path / "final-feedback"
    receipt = build(PRIOR, FEEDBACK, output)
    assert receipt["unresolved_pages"] == [] and len(receipt["accepted_pages"]) == 44
    assert len(receipt["automatically_accepted_pages"]) == 35 and len(receipt["human_feedback_pages"]) == 9
    assert receipt["prior_assembly_unchanged"] and receipt["new_api_calls"] == 0
    assert not receipt["human_reviewed"] and not receipt["fidelity_certified"]
    reference = json.loads((output / "reference-draft.json").read_text())
    assert reference["reviewed_pages"] == [] and not reference["metadata"]["human_approved"]
    assert "Pending actual PDF pages: none." in (output / "README.md").read_text()
    assert load_reviewed_output(output)["manifest"]["status"] == "accepted"


def test_final_viewer_displays_complete_subtitle_and_no_pending_queue(monkeypatch):
    from streamlit.testing.v1 import AppTest
    output = ROOT / "outputs/2026-10-20_human_feedback_complete_Yelemat_Tirufat"
    if not output.is_dir():
        pytest.skip("Saved final human-feedback assembly unavailable")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    app = AppTest.from_file(str(ROOT / "app.py")).run(timeout=20)
    next(s for s in app.selectbox if s.label == "Saved assembled draft").select(output).run(timeout=20)
    assert not app.exception, [e.message for e in app.exception]
    assert any("44/44" in m.value and "9 resolved through human feedback" in m.value and "0 pending" in m.value for m in app.markdown)
    next(s for s in app.selectbox if s.label == "Inspect actual PDF page").select(32).run(timeout=20)
    assert not app.exception
    assert any(m.value == "#### Efficient Artificial Insemination service delivery through public-private partnerships— a contribution to Yelemat Tirufat" for m in app.markdown)
    next(s for s in app.selectbox if s.label == "Inspect actual PDF page").select(37).run(timeout=20)
    assert not app.exception
    assert sum(m.value.startswith("5 These include,") for m in app.markdown) == 1
