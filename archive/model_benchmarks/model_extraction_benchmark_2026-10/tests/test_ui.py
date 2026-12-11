from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest
from model_extraction_benchmark.catalog import unknown_model
from model_extraction_benchmark.runner import run_benchmark
from model_extraction_benchmark.config import ModelParameters
from model_extraction_benchmark.tests.conftest import FakeClient

APP = Path(__file__).resolve().parents[1] / "app.py"


def test_standalone_ui_renders_without_key_or_cache(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    app = AppTest.from_file(str(APP)).run(timeout=20)
    assert not app.exception, [e.message for e in app.exception]
    assert app.title[0].value == "Model extraction benchmark"
    button = next(b for b in app.button if b.label == "Run Benchmark")
    assert button.disabled
    assert any(b.label == "Refresh OpenAI Models" for b in app.button)
    assert next(n for n in app.number_input if n.label == "API timeout (seconds)").value == 600


@pytest.mark.parametrize("loaded_state", ["old", "missing"])
def test_ui_requires_restart_when_pipeline_modules_are_outdated(monkeypatch, loaded_state):
    from model_extraction_benchmark import runner
    if loaded_state == "missing":
        monkeypatch.delattr(runner, "LOADED_CODE_SHA256")
    else:
        monkeypatch.setattr(runner, "LOADED_CODE_SHA256", "old-code")
    app = AppTest.from_file(str(APP)).run(timeout=20)
    assert not app.exception
    assert any("Restart Benchmark.command" in error.value for error in app.error)
    assert not any(button.label == "Run Benchmark" for button in app.button)


def test_comparison_review_and_downloads_render(benchmark_run, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    app = AppTest.from_file(str(APP))
    app.session_state["benchmark_run"] = benchmark_run
    app.run(timeout=20)
    assert not app.exception, [e.message for e in app.exception]
    assert any(b.label == "Save human review" for b in app.button)
    assert len(app.get("download_button")) == 2
    assert len(app.get("vega_lite_chart")) == 5


def test_human_review_save_button_preserves_run(benchmark_run, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    app = AppTest.from_file(str(APP))
    app.session_state["benchmark_run"] = benchmark_run
    app.run(timeout=20)
    button = next(b for b in app.button if b.label == "Save human review")
    button.click().run(timeout=20)
    assert not app.exception, [e.message for e in app.exception]
    assert any("Review saved" in success.value for success in app.success)


def test_model_picker_sorts_versions_and_can_repeat_model_with_different_efforts(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    app = AppTest.from_file(str(APP))
    app.session_state["benchmark_catalog"] = {"models": [unknown_model(m) for m in ["gpt-5.6-sol", "gpt-6-luna", "gpt-6.1-sol"]]}
    app.run(timeout=20)
    model = next(s for s in app.selectbox if s.label == "Model · Run 1")
    assert model.options == ["gpt-6.1-sol", "gpt-6-luna", "gpt-5.6-sol"]
    assert model.value == "gpt-6.1-sol"
    next(b for b in app.button if b.label == "Add model run").click().run(timeout=20)
    next(s for s in app.selectbox if s.label == "Reasoning effort · Run 1").select("medium")
    next(s for s in app.selectbox if s.label == "Reasoning effort · Run 2").select("high")
    app.run(timeout=20)
    assert not app.exception, [e.message for e in app.exception]
    assert [s.value for s in app.selectbox if s.label.startswith("Model · Run")] == ["gpt-6.1-sol"] * 2
    assert [s.value for s in app.selectbox if s.label.startswith("Reasoning effort · Run")] == ["medium", "high"]
    assert not any("Pricing" in b.label for b in app.button)


def test_repeated_model_comparison_and_review_widgets_are_independent(tmp_path, pdf_bytes, model_entry, reference, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    run = run_benchmark(pdf_bytes=pdf_bytes, filename="policy.pdf", entries=[model_entry, model_entry], output_root=tmp_path,
        reference=reference, parameters={"C0001": ModelParameters(reasoning_effort="medium"), "C0002": ModelParameters(reasoning_effort="high")},
        client_factory=lambda key, parameters: FakeClient())
    app = AppTest.from_file(str(APP))
    app.session_state["benchmark_run"] = run
    app.run(timeout=20)
    assert not app.exception, [e.message for e in app.exception]
    comparison = next(m for m in app.multiselect if m.label == "Outputs to compare side by side")
    assert comparison.value == ["C0001", "C0002"]
    assert "medium" in comparison.options[0] and "high" in comparison.options[1]
    buttons = [b for b in app.button if b.label == "Save human review"]
    assert len(buttons) == 2 and buttons[0].key != buttons[1].key
    buttons[1].click().run(timeout=20)
    assert not app.exception, [e.message for e in app.exception]


def test_old_saved_run_remains_readable(benchmark_run, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    for model in benchmark_run["models"]:
        model.pop("case_id")
    app = AppTest.from_file(str(APP))
    app.session_state["benchmark_run"] = benchmark_run
    app.run(timeout=20)
    assert not app.exception, [e.message for e in app.exception]
    assert len(app.get("download_button")) == 2
