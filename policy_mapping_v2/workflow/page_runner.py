"""Bounded policy screening with partial preservation and focused retries.

Unlike the production document barrier, an unresolved page never aborts siblings.
All typed drafts are retained for evidence/Agent 5 review; only explicit completed
page receipts count as coverage. No program silently rewrites model coverage.
"""

from copy import deepcopy
from concurrent.futures import wait, FIRST_COMPLETED

from policy_mapping_v2.core.document_processing.chunking import DocumentChunk
from policy_mapping_v2.core.schemas import ChunkAuditRecord, CompletionStatus


def run_pages(runtime, runner, *, stage, logger, serialize_chunk, previous=None, scheduler=None,
              progress=None, progress_stage=None, retry_empty_numeric_pages=None):
    outputs, audits = [], []
    expected = runtime.record.expected_page_ids
    positions = {page: index for index, page in enumerate(expected)}
    completed, tries = set(), {page: 0 for page in expected}
    errors = []
    if previous:
        outputs.extend(deepcopy(previous.get("outputs", [])))
        audits.extend(deepcopy(previous.get("chunk_audit", [])))
        completed.update(previous.get("processed_page_ids", []))
        if not completed.issubset(expected):
            raise ValueError("Previous screening checkpoint contains foreign page IDs")
        logger.log_event(pipeline_stage=stage, event_type="SCREENING_CHECKPOINT_REUSED", status="RECORDED",
            source_id=runtime.record.source_id, page_ids=sorted(completed),
            summary="Reused completed pages; only unresolved scope will be requested again.")
    queue = []
    for chunk in runtime.chunks:
        pending = [unit for unit in chunk.primary_units if unit.unit_id not in completed]
        if not pending:
            continue
        queue.append(chunk if pending == chunk.primary_units else DocumentChunk(
            chunk_id=chunk.chunk_id + "-RESUME", source_id=chunk.source_id,
            primary_units=pending, context_before=chunk.context_before, context_after=chunk.context_after))
    for chunk in queue:
        unreadable = [unit.unit_id for unit in chunk.primary_units if unit.unreadable]
        if unreadable:
            errors.extend({"page_ids": [page], "chunk_id": chunk.chunk_id, "error": "Source page is unreadable or absent"}
                          for page in unreadable)
    readable_queue = []
    for chunk in queue:
        readable = [unit for unit in chunk.primary_units if not unit.unreadable]
        if readable:
            readable_queue.append(chunk if readable == chunk.primary_units else DocumentChunk(
                chunk_id=chunk.chunk_id + "-READABLE", source_id=chunk.source_id, primary_units=readable,
                context_before=chunk.context_before, context_after=chunk.context_after))
    queue = readable_queue
    # Only this collector mutates coverage/output inventories. Model calls may
    # complete out of order; return source order for stable candidate numbering.
    pending = {}
    # Pages already sent for their one numeric zero-target re-check (general-v1).
    numeric_retried = set()
    output_order, audit_order = [], []
    sequence = 0
    def dispatch():
        nonlocal sequence
        while queue:
            chunk = queue.pop(0)
            sequence += 1
            for page in chunk.primary_unit_ids:
                tries[page] += 1
            pending[scheduler.submit(chunk, runner)] = (sequence, chunk)
    if scheduler:
        dispatch()
    while queue or pending:
        if scheduler:
            done, _ = wait(pending, return_when=FIRST_COMPLETED)
            future = min(done, key=lambda item: pending[item][0])
            index, chunk = pending.pop(future)
        else:
            chunk = queue.pop(0)
            sequence += 1
            index = sequence
            for page in chunk.primary_unit_ids:
                tries[page] += 1
        pages = chunk.primary_unit_ids
        failure = None
        claimed = set()
        numeric_retries = []
        numeric_recheck = "-NUMRETRY-" in chunk.chunk_id
        emitted = None
        try:
            result = future.result() if scheduler else runner(chunk)
            completion = result.completion
            if completion.chunk_id != chunk.chunk_id or completion.assigned_page_ids != pages:
                raise ValueError("Response is bound to a different chunk or assigned-page inventory")
            if not set(completion.processed_page_ids).issubset(pages) or len(set(completion.processed_page_ids)) != len(completion.processed_page_ids):
                raise ValueError("Response processing coverage has foreign or duplicated page IDs")
            if not set(completion.failed_or_unresolved_page_ids).issubset(pages):
                raise ValueError("Response unresolved coverage has foreign page IDs")
            output = result.model_dump(mode="json")
            emitted = output
            output_order.append((min(positions[page] for page in pages), chunk.split_depth, index,
                            {"chunk": serialize_chunk(chunk), "output": output,
                            "completion_status": completion.completion_status.value}))
            claimed = set(completion.processed_page_ids) - set(completion.failed_or_unresolved_page_ids)
            # An INCOMPLETE receipt without a localized gap is not a proof.
            if completion.completion_status != CompletionStatus.COMPLETE and not completion.failed_or_unresolved_page_ids:
                claimed = set()
            # The numeric re-check is additive: the first pass keeps its completion,
            # so a failed re-check can never turn a screened page into an error.
            if retry_empty_numeric_pages and claimed and not numeric_recheck:
                for page in pages:
                    if (page in claimed and page not in numeric_retried
                            and retry_empty_numeric_pages(runtime.unit_lookup[page], output)):
                        numeric_retried.add(page)
                        numeric_retries.append(page)
            completed.update(claimed)
        except Exception as exc:
            failure = str(exc)
        if numeric_recheck:
            recovered = len((emitted or {}).get("targets") or [])
            logger.log_event(pipeline_stage=stage,
                event_type="NUMERIC_ZERO_TARGET_RETRY_COMPLETED" if failure is None else "NUMERIC_ZERO_TARGET_RETRY_FAILED",
                status="PASSED" if failure is None else "WARNING", source_id=runtime.record.source_id, page_ids=pages,
                summary=("Numeric re-check finished; the first-pass screening stays complete." if failure is None else
                         "Numeric re-check failed; the first-pass screening stays complete and the page is flagged."),
                payload={"chunk_id": chunk.chunk_id, "targets_emitted": recovered, "error": failure})
        missing = [page for page in pages if page not in completed]
        if progress and progress_stage:
            progress.pages_saved(progress_stage, runtime.record.source_id, list(claimed),
                [page for page in missing if tries[page] >= 2])
        audit_order.append((min(positions[page] for page in pages), chunk.split_depth, index,
                       ChunkAuditRecord(source_id=chunk.source_id, chunk_id=chunk.chunk_id, stage=stage,
                       primary_unit_ids=pages, context_unit_ids=chunk.context_unit_ids,
                       status="partial" if missing else "complete",
                       attempts=max(tries[page] for page in pages),
                       split_depth=chunk.split_depth, error=failure or "").model_dump(mode="json")))
        logger.log_event(pipeline_stage=stage, event_type="PAGE_SCREENING_SAVED",
                         status="PARTIAL" if missing else "PASSED",
                         source_id=runtime.record.source_id,
                         page_ids=pages, summary="Saved extraction drafts and explicit per-page completion receipts.",
                         payload={"chunk_id": chunk.chunk_id, "completed_page_ids": sorted(claimed),
                                  "unresolved_page_ids": missing,
                                  "numeric_zero_target_retry_page_ids": numeric_retries,
                                  "error": failure})
        for page in numeric_retries:
            unit = runtime.unit_lookup[page]
            retry = DocumentChunk(chunk_id=f"{chunk.chunk_id}-NUMRETRY-{unit.page_number}",
                source_id=chunk.source_id, primary_units=[unit], context_before=chunk.context_before,
                context_after=chunk.context_after, split_depth=1)
            queue.append(retry)
            logger.log_event(pipeline_stage=stage, event_type="NUMERIC_ZERO_TARGET_RETRY_SCHEDULED",
                status="RETRYING", source_id=chunk.source_id, page_ids=[page],
                summary="Page contains substantive numbers but yielded zero policy targets; re-checking once.",
                payload={"parent_chunk_id": chunk.chunk_id, "retry_chunk_id": retry.chunk_id})
        for page in missing:
            if tries[page] < 2:
                unit = runtime.unit_lookup[page]
                retry = DocumentChunk(chunk_id=f"{chunk.chunk_id}-RETRY-{unit.page_number}",
                    source_id=chunk.source_id, primary_units=[unit], context_before=chunk.context_before,
                    context_after=chunk.context_after, split_depth=1)
                queue.append(retry)
                logger.log_event(pipeline_stage=stage, event_type="PAGE_RETRY_SCHEDULED", status="RETRYING",
                    source_id=chunk.source_id, page_ids=[page], summary="Retry only the unresolved source page.",
                    payload={"parent_chunk_id": chunk.chunk_id, "retry_chunk_id": retry.chunk_id})
            else:
                errors.append({"chunk_id": chunk.chunk_id, "page_ids": [page],
                               "error": failure or "Model did not confirm complete readable-content screening"})
        if scheduler:
            dispatch()
    outputs.extend(row for *_, row in sorted(output_order))
    audits.extend(row for *_, row in sorted(audit_order))
    errors.sort(key=lambda row: expected.index(row['page_ids'][0]))
    return outputs, [page for page in expected if page in completed], errors, audits
