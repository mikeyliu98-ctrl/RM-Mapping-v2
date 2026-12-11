"""Atomic local persistence and reconstructable code provenance."""

from datetime import datetime, timezone
import hashlib
import json
import os
import re
from pathlib import Path
import tempfile


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def create_run_directory(output_root, model_ids, timestamp):
    """Use local date/time and model codes, reserving a fresh folder atomically."""
    local_time = datetime.fromisoformat(timestamp).astimezone()
    unique_models = dict.fromkeys(model_ids)
    codes = [re.sub(r"[^A-Za-z0-9._-]+", "-", model_id).strip("._-") or "model" for model_id in unique_models]
    # Keep the entire component within filesystem limits, even for a long model
    # comparison. Exact requested IDs remain in the run's metadata.
    model_code = "+".join(codes)[:180].rstrip("._-+") or "model"
    base = f"{local_time:%Y-%m-%d_%H-%M-%S}_{model_code}"
    output_root = Path(output_root)
    output_root.mkdir(parents=True, exist_ok=True)
    number = 1
    while True:
        name = base if number == 1 else f"{base}_{number:02d}"
        directory = output_root / name
        try:
            directory.mkdir()
        except FileExistsError:
            number += 1
        else:
            return directory


def error_message(exc):
    """Do not persist API-key fragments from authentication error bodies."""
    return re.sub(r"\bsk-[A-Za-z0-9_*.-]+", "[redacted API key]", str(exc))


def digest(value):
    if isinstance(value, bytes):
        return hashlib.sha256(value).hexdigest()
    return digest(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode())


def atomic_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".writing-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2, allow_nan=False)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def code_snapshot():
    root = Path(__file__).resolve().parents[1]
    paths = [root / name for name in ("schemas.py", "config.py", "knowledge_loader.py", "deterministic_validator.py")]
    for directory in ("agents", "document_processing", "model_extraction_benchmark"):
        paths.extend((root / directory).glob("*.py"))
    hashes = {str(p.relative_to(root)): digest(p.read_bytes()) for p in sorted(paths)}
    return {"files": hashes, "sha256": digest(hashes)}
