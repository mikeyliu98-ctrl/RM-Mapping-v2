from pathlib import Path

from config import PROMPT_PATHS


ROOT = Path(__file__).resolve().parents[1]


def test_all_five_v26_rulebooks_are_embedded_and_routed():
    expected = {
        "action_extraction": "AGENT 1",
        "target_extraction": "AGENT 2",
        "action_matching": "AGENT 3",
        "target_matching": "AGENT 4",
        "adversarial_validation": "AGENT 5",
    }
    for key, marker in expected.items():
        text = PROMPT_PATHS[key].read_text(encoding="utf-8")
        assert marker in text
        assert "Page-based architecture" in text
        assert "controlled terminology" in text.casefold()


def test_methodology_controls_are_reflected_in_rules():
    methodology = (ROOT / "specification" / "methodological_note_v2.1.txt").read_text(
        encoding="utf-8"
    )
    action = PROMPT_PATHS["action_extraction"].read_text(encoding="utf-8")
    target = PROMPT_PATHS["target_extraction"].read_text(encoding="utf-8")
    validation = PROMPT_PATHS["adversarial_validation"].read_text(encoding="utf-8")
    assert "No pre-agent structural review is performed" in methodology
    assert "Mandatory 100% page-coverage gate" in action
    assert "Mandatory 100% page-coverage gate" in target
    assert "Mandatory omission audit for every document" in validation
    assert "Enhanced zero-row challenge" in validation
