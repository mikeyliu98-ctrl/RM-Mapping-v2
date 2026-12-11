"""Per-document sandbox workspaces."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shutil
import tempfile

from policy_mapping_v2.core.config import KEEP_DOCUMENT_SANDBOXES


@dataclass(slots=True)
class DocumentSandbox:
    """A filesystem workspace that contains exactly one source document."""

    source_id: str
    original_path: Path
    _temporary: tempfile.TemporaryDirectory | None = None
    root: Path | None = None
    source_path: Path | None = None
    units_dir: Path | None = None
    images_dir: Path | None = None
    audit_dir: Path | None = None

    def __enter__(self) -> "DocumentSandbox":
        self._temporary = tempfile.TemporaryDirectory(
            prefix=f"policy-map-{self.source_id}-"
        )
        self.root = Path(self._temporary.name)
        source_dir = self.root / "source"
        self.units_dir = self.root / "units"
        self.images_dir = self.root / "images"
        self.audit_dir = self.root / "audit"
        for directory in (source_dir, self.units_dir, self.images_dir, self.audit_dir):
            directory.mkdir(parents=True, exist_ok=True)
        self.source_path = source_dir / self.original_path.name
        shutil.copy2(self.original_path, self.source_path)
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if self._temporary is None:
            return
        if KEEP_DOCUMENT_SANDBOXES and self.root is not None:
            keep_root = Path.cwd() / ".document_sandboxes"
            keep_root.mkdir(parents=True, exist_ok=True)
            destination = keep_root / self.root.name
            if destination.exists():
                shutil.rmtree(destination)
            shutil.copytree(self.root, destination)
        self._temporary.cleanup()
