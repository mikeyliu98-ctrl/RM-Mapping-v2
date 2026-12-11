"""A scoped evaluator must drop the obsolete label expectation, not chart checks."""
from pdf_content_benchmark.validation import evaluate_improvement_pilot as evaluator
from .conftest import page


def test_incidental_label_reference_does_not_penalize_sentence_scope(monkeypatch):
    def obsolete_check(*args):
        raise AssertionError("Old label reference applied to the revised scope")
    monkeypatch.setattr(evaluator, "honey_check", obsolete_check)
    result = evaluator.evaluate_page(page("Document body"), 2, {"content_rules_version": 4}, {}, {})
    assert result["flags"] == []
    assert result["checks"][0]["reference_contract_applied"] is False
    assert result["checks"][0]["fidelity_certified"] is False


def test_chart_source_contract_remains_required_under_sentence_scope(monkeypatch):
    def missing_table(*args):
        return [{"flag": "required_chart_table_missing"}]
    monkeypatch.setattr(evaluator, "chart_contract_issues", missing_table)
    result = evaluator.evaluate_page(page("Chart labels are short"), 23,
        {"content_rules_version": 4, "visual_requirements": [{}]}, {}, {})
    assert "required_chart_table_missing" in result["flags"]


def test_missing_page_is_not_reclassified_as_outside_picture_scope():
    result = evaluator.evaluate_page(None, 2, {"content_rules_version": 4}, {}, {})
    assert result["flags"] == ["page_output_missing"]
