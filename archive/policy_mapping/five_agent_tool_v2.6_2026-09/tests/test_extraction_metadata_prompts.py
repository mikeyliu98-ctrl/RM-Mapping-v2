from agents.action_extraction_agent import PolicyActionExtractionAgent
from agents.target_extraction_agent import PolicyTargetExtractionAgent
from document_processing.chunking import build_chunks
from document_processing.readers import DocumentUnit


def capture_task(agent_class):
    agent = object.__new__(agent_class)
    captured = {}

    def structured_call(**kwargs):
        captured.update(kwargs)
        return object()

    agent.structured_call = structured_call
    chunk = build_chunks(
        "D001",
        [
            DocumentUnit(
                unit_id="D001-P001",
                locator="PDF p. 1",
                text="The Ministry shall establish a data system.",
                page_number=1,
            )
        ],
    )[0]
    agent.run(
        chunk=chunk,
        country="Morocco",
        source_filename="policy.pdf",
        official_title="policy.pdf",
        year="",
        publisher="",
    )
    return captured["input_items"][0]["content"][0]["text"]


def test_action_prompt_represents_missing_metadata_as_blank():
    task = capture_task(PolicyActionExtractionAgent)
    assert "Current year fallback: \n" in task
    assert "Current publisher fallback: \n" in task
    assert "otherwise return an empty string" in task
    assert "one contiguous, exact source span" in task
    assert "not authoritative metadata" in task


def test_target_prompt_represents_missing_metadata_as_blank_or_null():
    task = capture_task(PolicyTargetExtractionAgent)
    assert "Current year fallback: \n" in task
    assert "Current publisher fallback: \n" in task
    assert "Return null for an unavailable deadline" in task
    assert "Written-out numbers in the source are valid evidence" in task
