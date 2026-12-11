"""Reuse atomic persistence; hash only content code and its shared utilities."""

from pathlib import Path
import platform
from importlib.metadata import version

from model_extraction_benchmark.storage import (atomic_json, create_run_directory, digest, error_message, utc_now)


def code_snapshot():
    root = Path(__file__).resolve().parents[1]
    paths = list((root / "pdf_content_benchmark").glob("*.py"))
    paths.append(root / "pdf_content_benchmark" / "observed_capabilities.json")
    paths.append(root / "pdf_content_benchmark" / "claude_models.json")
    paths.extend(root / "model_extraction_benchmark" / name for name in
        ("catalog.py", "storage.py", "config.py", "pdf_processing.py"))
    files = {str(p.relative_to(root)): digest(p.read_bytes()) for p in sorted(paths)}
    dependencies = {name: version(name) for name in ("openai", "pydantic", "PyMuPDF", "streamlit", "xlsxwriter")}
    return {"files": files, "sha256": digest(files), "python": platform.python_version(), "dependencies": dependencies}
