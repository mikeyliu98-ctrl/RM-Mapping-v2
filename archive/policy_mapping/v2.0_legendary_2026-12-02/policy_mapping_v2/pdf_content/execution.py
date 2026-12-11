"""Batch-owned pools: document concurrency never multiplies page/OCR limits."""

from threading import Lock

# MuPDF work belongs in spawned processes. Only short metadata probes use the
# parent process, serialized even when 200 document coordinators are active.
PDF_PROBE_LOCK = Lock()


