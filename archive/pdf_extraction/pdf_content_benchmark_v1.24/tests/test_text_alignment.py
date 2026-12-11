"""Typography-aware order evidence must preserve original character slices."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from pdf_content_benchmark.audit import _comparison_text, _footnotes
from pdf_content_benchmark.reading_order import audit_reading_order, split_cross_column_blocks
from pdf_content_benchmark.storage import digest
from pdf_content_benchmark.text_alignment import comparison_text, comparison_text_with_spans, footnote_markers, lex_with_source_spans
from .test_reading_order_v2 import content, line, preparation


@pytest.mark.parametrize("text,markers,vocabulary", [
    ("all the ramiﬁ cations here.", (), {"ramifications"}),
    ("identiﬁ ed and diﬀ erent source words", (), {"identified", "different"}),
    ("system2 and 2Namely source notes", {"2"}, ()),
    ("system² and ² Namely source notes", {"2"}, ()),
    ("PAID37 and ABC2 source codes", {"3"}, ()),
    ("m² / ⁰¹²³⁴⁵⁶⁷⁸⁹ and ﬀ ﬁ ﬂ ﬃ ﬄ ﬅ ﬆ", (), ()),
    ("Legitimate ﬁ ve separate words", (), ()),
    ("", (), ()),
])
def test_shared_alignment_rules_match_existing_native_audit_exactly(text, markers, vocabulary):
    expected = _comparison_text(text, markers, vocabulary)
    assert comparison_text(text, markers, vocabulary) == expected
    normalized, spans = comparison_text_with_spans(text, markers, vocabulary)
    assert normalized == expected and len(spans) == len(normalized)
    assert all(0 <= start <= end <= len(text) for start, end in spans)


def test_ligature_join_requires_complete_opposite_text_word_and_retains_glyph_span():
    text = "  A ﬁ eld appears. "
    unchanged = lex_with_source_spans(text)
    assert [token for token, _, _ in unchanged] == ["A", "fi", "eld", "appears", "."]
    aligned = lex_with_source_spans(text, vocabulary={"field"})
    word = next(item for item in aligned if item[0] == "field")
    assert text[word[1]:word[2]] == "ﬁ eld"
    assert [token for token, _, _ in aligned] == ["A", "field", "appears", "."]


def test_product_codes_without_paired_source_marker_remain_single_tokens():
    assert lex_with_source_spans("ABC2 PAID37", markers={"1"}) == [("ABC2", 0, 4), ("PAID37", 5, 11)]
    prep = preparation([line("L", "Model ABC2 remains unchanged.", 0, 150)])
    audit = audit_reading_order(content([("Model ABC 2 remains unchanged.", ["L"])]), prep)
    assert audit["flags"] == ["reading_order_alignment_incomplete"]


def footnote_prep():
    rows = [line("L", "The source system2 continues.", 0, 500),
            line("R", "Right column source follows.", 1, 150),
            line("F", "2 This is a source-supported footnote explanation.", 1, 700, size=8)]
    rows[-1]["role"] = "footnote"
    return preparation(rows)


def test_footnote_marker_detection_is_identical_to_native_audit():
    rows = footnote_prep()["source_regions"]
    assert footnote_markers(rows) == _footnotes(rows) == {"2"}


def test_superscript_normalization_preserves_every_original_split_character():
    prep = footnote_prep()
    text = "  The source system² continues. \n\tRight column source follows.  "
    extracted = content([(text, ["L", "R"]), ("² This is a source-supported footnote explanation.", ["F"])])
    before = deepcopy((extracted, prep))
    result, ledger = split_cross_column_blocks(extracted, prep)
    assert len(ledger["splits"]) == 1 and ledger["audit_after"]["flags"] == []
    parts = ledger["splits"][0]["parts"]
    by_id = {b["block_id"]: b for b in result["blocks"]}
    assert "".join(by_id[part["block_id"]]["text"] for part in parts) == text
    for part in parts:
        a, b = part["character_range"]
        assert by_id[part["block_id"]]["text"] == text[a:b]
    assert "²" in by_id[parts[0]["block_id"]]["text"]
    assert (extracted, prep) == before


def test_missing_footnote_marker_is_not_hidden_by_the_typography_rule():
    prep = footnote_prep()
    extracted = content([("The source system continues.", ["L"]),
        ("Right column source follows.", ["R"]), ("² This is a source-supported footnote explanation.", ["F"])])
    audit = audit_reading_order(extracted, prep)
    assert audit["flags"] == ["reading_order_alignment_incomplete"]
    assert [row["region_id"] for row in audit["unresolved_source_lines"]] == ["L"]


def test_same_normalized_label_at_two_locations_still_needs_two_occurrences():
    rows = [line("L", "A source ﬁ eld here.", 0, 150), line("R", "A source field here.", 1, 150)]
    result = audit_reading_order(content([("A source field here.", ["L", "R"])]), preparation(rows))
    assert result["matched_source_line_occurrences"] == 0
    assert len(result["unresolved_source_lines"]) == 2


@pytest.mark.parametrize("number,remaining_ids", [(9, []), (12, []), (14, []), (23, []),
    (28, ["N00057", "N00058"]), (31, []), (37, [])])
def test_saved_normalization_fixes_only_typographic_alignment_without_editing_outputs(number, remaining_ids):
    base = Path(__file__).resolve().parents[1] / "validation/improvements_2026_10_20/offline-replay-current"
    if not (base / "replayed-selected-document.json").exists():
        pytest.skip("Local source replay artifacts are unavailable")
    paths = [base / "replayed-selected-document.json", base / f"prepared-pages/{number:05d}.json"]
    hashes = [digest(path.read_bytes()) for path in paths]
    document = json.loads(paths[0].read_text())
    selected = next(p for p in document["pages"] if p["pdf_page_number"] == number)
    prep = json.loads(paths[1].read_text())
    original = deepcopy((selected, prep))
    audit = audit_reading_order(selected, prep)
    assert [row["region_id"] for row in audit["unresolved_source_lines"]] == remaining_ids
    assert audit["version"] == "source-line-reading-order-v3"
    assert (selected, prep) == original
    assert hashes == [digest(path.read_bytes()) for path in paths]
