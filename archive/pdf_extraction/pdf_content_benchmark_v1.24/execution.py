"""Batch-owned pools: document concurrency never multiplies page/OCR limits."""

from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from contextlib import ExitStack
import multiprocessing
from threading import Lock

# MuPDF work belongs in spawned processes. Only short metadata probes use the
# parent process, serialized even when 200 document coordinators are active.
PDF_PROBE_LOCK = Lock()


class BatchResources:
    def __init__(self, *, preparation_workers, page_workers, verification_workers, document_workers=1):
        self.preparation_workers = preparation_workers
        self.page_workers = page_workers
        self.verification_workers = verification_workers
        # Keep a bounded amount of pending work per document, allowing other
        # documents to enter the shared page pool before a long PDF finishes.
        self.page_window = min(page_workers, max(2, (page_workers + document_workers - 1) // document_workers))
        self.verification_window = min(verification_workers, max(2,
            (verification_workers + document_workers - 1) // document_workers))
        self._stack = ExitStack()
        from .schema_gate import SchemaCompatibilityGate
        self.audit_schema_gate = SchemaCompatibilityGate()

    def __enter__(self):
        try:
            self.preparation = self._stack.enter_context(ProcessPoolExecutor(
                max_workers=self.preparation_workers, mp_context=multiprocessing.get_context("spawn")))
            self.extraction = self._stack.enter_context(ThreadPoolExecutor(
                max_workers=self.page_workers, thread_name_prefix="batch-extraction"))
            self.verification = self._stack.enter_context(ThreadPoolExecutor(
                max_workers=self.verification_workers, thread_name_prefix="batch-audit"))
            return self
        except BaseException:
            self._stack.close()
            raise

    def __exit__(self, *args):
        return self._stack.__exit__(*args)
