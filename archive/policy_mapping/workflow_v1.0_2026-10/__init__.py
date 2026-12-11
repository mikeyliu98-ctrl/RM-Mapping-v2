"""Select one isolated workflow implementation per Python process.

Legacy imports select v1.0; v2.0 launchers set POLICY_WORKFLOW_VERSION first.
"""
import os
from pathlib import Path
_ROOT = Path(__file__).resolve().parent
VERSION = os.environ.get("POLICY_WORKFLOW_VERSION", "v1.0")
if VERSION not in {"v1.0", "v2.0"}:
    raise ValueError("POLICY_WORKFLOW_VERSION must be v1.0 or v2.0")
__path__ = [str(_ROOT / VERSION), str(_ROOT)]
exec(compile((_ROOT / VERSION / "__init__.py").read_text(), str(_ROOT / VERSION / "__init__.py"), "exec"))
