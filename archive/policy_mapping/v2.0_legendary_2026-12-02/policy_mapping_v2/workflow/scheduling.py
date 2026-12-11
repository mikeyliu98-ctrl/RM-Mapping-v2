"""One shared, bounded pool for independent policy page batches."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import threading


class PageScheduler:
    """Count all submitted primary/context page slots across both policy roles.

    Batches retain their original prompts and context. The limit counts a page
    again when another request reads it, so it cannot understate concurrency.
    """

    def __init__(self, max_workers=100, check_cancel=None, *, page_limit=100, related_pages=None):
        self.limit = page_limit
        self.related_pages = related_pages or (lambda pages: [])
        self.check_cancel = check_cancel or (lambda: None)
        self._condition = threading.Condition()
        self._active = 0
        self.peak_pages = 0
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="policy-page")

    @contextmanager
    def _slots(self, chunk):
        count = len(set(chunk.primary_unit_ids + chunk.context_unit_ids) | set(self.related_pages(chunk.primary_unit_ids)))
        if not 1 <= count <= self.limit:
            raise ValueError("Policy batch exceeds the shared page capacity")
        with self._condition:
            while self._active + count > self.limit:
                self.check_cancel()
                self._condition.wait(timeout=0.2)
            self.check_cancel()
            self._active += count
            self.peak_pages = max(self.peak_pages, self._active)
        try:
            yield
        finally:
            with self._condition:
                self._active -= count
                self._condition.notify_all()

    def submit(self, chunk, runner):
        def work():
            with self._slots(chunk):
                return runner(chunk)
        return self._pool.submit(work)

    def close(self):
        self._pool.shutdown(wait=True, cancel_futures=True)
