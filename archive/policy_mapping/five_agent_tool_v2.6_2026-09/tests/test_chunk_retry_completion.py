from document_processing.chunking import build_chunks
from document_processing.readers import DocumentUnit
from orchestrator import _run_chunk_stage_with_split
from schemas import (
    ChunkActionExtractionOutput,
    ChunkCompletion,
    CompletionStatus,
)


def output_for(chunk):
    return ChunkActionExtractionOutput(
        completion=ChunkCompletion(
            chunk_id=chunk.chunk_id,
            assigned_page_ids=chunk.primary_unit_ids,
            processed_page_ids=chunk.primary_unit_ids,
            completion_status=CompletionStatus.COMPLETE,
        )
    )


def test_incomplete_parent_is_split_without_duplicate_primary_coverage():
    units = [
        DocumentUnit(
            unit_id=f"D001-P{i:03d}",
            locator=f"PDF p. {i}",
            text="x" * 100,
            page_number=i,
        )
        for i in range(1, 5)
    ]
    chunks = build_chunks("D001", units)

    def runner(chunk):
        if chunk.chunk_id == chunks[0].chunk_id:
            return ChunkActionExtractionOutput(
                completion=ChunkCompletion(
                    chunk_id=chunk.chunk_id,
                    assigned_page_ids=chunk.primary_unit_ids,
                    processed_page_ids=chunk.primary_unit_ids[:-1],
                    failed_or_unresolved_page_ids=chunk.primary_unit_ids[-1:],
                    completion_status=CompletionStatus.INCOMPLETE,
                )
            )
        return output_for(chunk)

    outputs, audit = _run_chunk_stage_with_split(
        initial_chunks=chunks,
        stage="test",
        runner=runner,
    )
    covered = [page_id for chunk, _ in outputs for page_id in chunk.primary_unit_ids]
    assert covered == [unit.unit_id for unit in units]
    assert len(covered) == len(set(covered))
    assert any(item.status == "split-and-retry" for item in audit)
