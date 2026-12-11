"""Nonblocking, process-owned workflow locks on Windows and Unix.

Closing the returned file releases the OS lock, including after a process exits.
Windows locks the first byte, independently of the append position. The byte may
be beyond EOF: https://docs.python.org/3/library/msvcrt.html#msvcrt.locking
"""

import errno
from pathlib import Path
import sys


def _try_lock(handle, *, platform=None):
    if (platform or sys.platform) == "win32":
        import msvcrt
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def acquire_run_lock(directory):
    handle = (Path(directory) / ".run.lock").open("a+b")
    try:
        _try_lock(handle)
    except OSError as exc:
        handle.close()
        if exc.errno in {errno.EACCES, errno.EAGAIN, errno.EDEADLK} or getattr(exc, "winerror", None) == 33:
            raise RuntimeError("This workflow already has an active worker") from None
        raise
    except BaseException:
        handle.close()
        raise
    return handle
