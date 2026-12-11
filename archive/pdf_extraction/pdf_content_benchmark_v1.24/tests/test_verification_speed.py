"""Safe queue selectivity/concurrent verification, with offline responses only."""
from copy import deepcopy
import json
from pathlib import Path
from threading import Barrier, Event, Lock, get_ident
import time

import pytest

from pdf_content_benchmark.comparison import compare_pages
from pdf_content_benchmark.config import ModelParameters
from pdf_content_benchmark.storage import digest
from pdf_content_benchmark import two_pass
from .conftest import page
from .test_two_pass import paired, VerificationClient


def decision(flags=(), first=None, second=None):
    first, second = first or page(), second or page()
    row = {"pdf_page_number": 1, **compare_pages(first, second), "flags": list(flags)}
    return two_pass.verification_queue_decision(row, [first, second])


@pytest.mark.parametrize("flags", [["ocr_text_disagreement"], ["visual_ocr_inconclusive"],
    ["ocr_text_disagreement", "visual_ocr_inconclusive"]])
def test_advisory_only_agreement_does_not_request_another_call(flags):
    result = decision(flags)
    assert not result["automatic_verification_required"]
    assert result["advisory_source_flags"] == sorted(flags)
    assert result["deferral_is_acceptance"] is False


@pytest.mark.parametrize("flag", ["native_text_disagreement", "column_order_disagreement",
    "uncertain_source_table_grid", "visual_content_requires_review", "model_or_pipeline_unresolved",
    "substantive_extraction_uncertainty", "visual_text_occurrence_disagreement",
    "unresolved_compact_visual_region", "future_unknown_source_flag"])
def test_actionable_source_flags_never_pruned(flag):
    result = decision(["ocr_text_disagreement", flag])
    assert result["automatic_verification_required"]
    assert result["actionable_source_flags"] == [flag]


@pytest.mark.parametrize("second", [page("Changed number 12.6%"),
    page(status="partial"), page(printed_page_label="7"),
    page(uncertainty_notes=["The paragraph continues on the next page, but one word is unreadable."])])
def test_content_difference_or_substantive_uncertainty_never_pruned(second):
    assert decision(["ocr_text_disagreement"], second=second)["automatic_verification_required"]


def test_certain_continuation_annotation_does_not_generate_an_api_call():
    result = decision(["ocr_text_disagreement"],
        second=page(uncertainty_notes=["The paragraph continues on the next page."]))
    assert not result["automatic_verification_required"]
    assert not result["actionable_comparison_differences"]
    assert result["deferral_is_acceptance"] is False


def test_deferred_advisory_page_remains_unaccepted_and_explicitly_reviewable(paired):
    paired["models"][0]["source_audit"]["pages"][0]["flags"] = ["ocr_text_disagreement"]
    two_pass.initialize_workflow(paired, verification_parameters=ModelParameters(attempts=1))
    assert paired["workflow"]["selections"]["1"]["accepted"] is False
    assert two_pass.automatic_verification_queue(paired) == []
    assert paired["workflow"]["verification_queue"]["deferred_pages"] == [1]
    assert two_pass.assemble_run(paired)["unresolved_pages"] == [1]
    assert paired["workflow"]["verifications"] == []
    # A deliberate requested source check is still available; queue filtering
    # never removes the page or disables human/explicit verification.
    two_pass.verify_pages(paired, [1], client_factory=lambda k, p: VerificationClient("accept_a"))
    assert len(paired["workflow"]["verifications"]) == 1


def test_verifier_remaining_uncertainty_keeps_page_in_queue(paired):
    paired["models"][0]["source_audit"]["pages"][0]["flags"] = ["visual_ocr_inconclusive"]
    two_pass.initialize_workflow(paired, verification_parameters=ModelParameters(attempts=1), max_verification_rounds=2)
    two_pass.verify_pages(paired, [1], client_factory=lambda k, p: VerificationClient("unresolved"))
    assert two_pass.automatic_verification_queue(paired) == [1]


def test_parallel_requests_keep_id_order_durable_state_and_progress_on_coordinator(paired):
    barrier, release, lock = Barrier(2), Event(), Lock()
    active, maximum, completed, clients = 0, 0, [], []
    coordinator = get_ident()
    callbacks = []
    raw_path = Path(paired["directory"]) / "run.json"
    raw_hash = digest(raw_path.read_bytes())

    class DelayedClient(VerificationClient):
        def create(self, **payload):
            nonlocal active, maximum
            number = json.loads(payload["input"][0]["content"][0]["text"])["assigned_pdf_page_number"]
            saved = json.loads((Path(paired["directory"]) / "workflow.json").read_text())
            assert [(v["verification_id"], v["pdf_page_number"]) for v in saved["verifications"]] == [
                ("V0001", 1), ("V0002", 2), ("V0003", 3)]
            with lock:
                active += 1
                maximum = max(maximum, active)
            try:
                if number in (1, 2):
                    barrier.wait(timeout=5)
                    if number == 1:
                        assert release.wait(timeout=5)
                        time.sleep(.06)
                    else:
                        release.set()
                response = super().create(**payload)
                with lock:
                    completed.append(number)
                return response
            finally:
                with lock:
                    active -= 1

    def factory(key, params):
        client = DelayedClient()
        with lock:
            clients.append(client)
        return client

    two_pass.verify_pages(paired, [1, 2, 3], client_factory=factory,
        progress=lambda event: callbacks.append((get_ident(), event)))
    state = paired["workflow"]
    assert maximum == 2 and completed.index(2) < completed.index(1)
    assert [v["pdf_page_number"] for v in state["verifications"]] == [1, 2, 3]
    assert [v["verification_id"] for v in state["verifications"]] == ["V0001", "V0002", "V0003"]
    assert all(v["status"] == "accepted" for v in state["verifications"])
    assert list(state["candidates"])[-3:] == ["V0001", "V0002", "V0003"]
    assert all(c.closed for c in clients) and len(clients) == 3
    assert callbacks and {thread for thread, _ in callbacks} == {coordinator}
    assert state["verification_batches"][0]["max_concurrent_pages"] == 2
    assert state["verification_wall_duration_seconds"] > 0
    assert digest(raw_path.read_bytes()) == raw_hash
    assert two_pass.load_workflow(paired["directory"])["workflow"]["assembly"] == state["assembly"]


def test_unexpected_worker_failure_does_not_stop_other_pages(paired, monkeypatch):
    original = two_pass._verify_one_page
    def fixture(**kwargs):
        if kwargs["record"]["pdf_page_number"] == 1:
            raise RuntimeError("Local worker fixture failure")
        return original(**kwargs)
    monkeypatch.setattr(two_pass, "_verify_one_page", fixture)
    two_pass.verify_pages(paired, [1, 2], client_factory=lambda k, p: VerificationClient("accept_a"))
    records = paired["workflow"]["verifications"]
    assert [v["status"] for v in records] == ["failed", "accepted"]
    assert records[0]["call_artifacts_require_inspection"] is True
    assert two_pass.assemble_run(paired)["unresolved_pages"] == [1]


@pytest.mark.parametrize("value", [0, 101, -1, 2.0, True])
def test_worker_bounds_are_explicit(paired, value):
    with pytest.raises(ValueError, match="workers"):
        two_pass.initialize_workflow(paired, verification_workers=value)


def test_legacy_workflow_uses_serial_execution(paired):
    paired["workflow"]["configuration"].pop("verification_workers")
    two_pass.verify_pages(paired, [1, 2], client_factory=lambda k, p: VerificationClient("accept_a"))
    assert paired["workflow"]["verification_batches"][0]["verification_workers"] == 1
