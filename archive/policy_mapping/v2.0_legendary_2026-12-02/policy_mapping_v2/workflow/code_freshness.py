"""Refuse to start a run with workflow code that changed after the app process loaded it.

A run's configuration records hashes of the code files on disk, but the run executes the modules
already loaded in the app process. On 26 Nov 2026 the workflow code was edited while the app stayed
open. Runs 13-33-55, 14-17-48 and 15-48-25 recorded the new file hashes, yet froze an older rules
profile (…+prose-plan-coverage-1), because the app still held the earlier modules. Restarting the
app loads the current code, and the recorded hashes then match what actually runs.
"""

import os
from pathlib import Path
import sys

from policy_mapping_v2.paths import PACKAGE_ROOT


def _snapshot():
    files = {}
    for folder, subfolders, names in os.walk(PACKAGE_ROOT):
        subfolders[:] = [d for d in subfolders if d not in {'tests', 'docs', 'outputs', 'cache', '__pycache__'}
                         and not d.startswith('.')]
        for name in names:
            if name.endswith('.py'):
                path = Path(folder) / name
                try:
                    files[str(path.resolve())] = path.stat().st_mtime_ns
                except OSError:
                    pass
    return files


STARTUP = _snapshot()


def stale_modules():
    """Loaded package modules whose source file changed since this process started."""
    stale = []
    for name, module in list(sys.modules.items()):
        if not name.startswith('policy_mapping_v2'):
            continue
        source = getattr(module, '__file__', None)
        if not source or not source.endswith('.py'):
            continue
        path = str(Path(source).resolve())
        try:
            current = Path(path).stat().st_mtime_ns
        except OSError:
            continue
        if path in STARTUP and STARTUP[path] != current:
            stale.append(name)
    return sorted(stale)


def require_fresh_code():
    stale = stale_modules()
    if stale:
        shown = ', '.join(name.removeprefix('policy_mapping_v2.') for name in stale[:6])
        more = f' and {len(stale) - 6} more' if len(stale) > 6 else ''
        raise ValueError('The workflow code changed after the app was opened (' + shown + more + '). '
                         'Close the app\'s terminal window and launch it again, then start the run. '
                         'Otherwise the run would execute the old code while recording the new code.')
