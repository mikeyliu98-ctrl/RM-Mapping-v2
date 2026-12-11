"""Persistent country-corpus storage for automatic incremental updates.

The repository preserves every uploaded manifestation. A fresh corpus creates a
new immutable generation instead of deleting earlier source inventories.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import json
import re
import shutil
import threading

from artifacts import safe_country_name
from config import CORPUS_DIRECTORY, OUTPUT_DIRECTORY
from document_processing.manifest import sha256_file

_LOCK = threading.Lock()


@dataclass(slots=True)
class CorpusRegistration:
    corpus_paths: list[Path]
    generation: int
    previous_workbook: Path | None
    newly_registered_paths: list[Path]


def _latest_workbook(country: str, output_directory: Path) -> Path | None:
    safe = re.escape(safe_country_name(country))
    pattern = re.compile(
        rf"^Policy_Mapping_{safe}_v(\d{{3}})_\d{{4}}-\d{{2}}-\d{{2}}(?:_PARTIAL)?\.xlsx$"
    )
    candidates = []
    if output_directory.exists():
        for path in output_directory.glob("Policy_Mapping_*.xlsx"):
            match = pattern.match(path.name)
            if match:
                candidates.append((int(match.group(1)), path))
    if not candidates:
        return None
    return max(candidates, key=lambda item: item[0])[1]


class CountryCorpusRepository:
    def __init__(
        self,
        root: Path = CORPUS_DIRECTORY,
        output_directory: Path = OUTPUT_DIRECTORY,
    ) -> None:
        self.root = Path(root)
        self.output_directory = Path(output_directory)

    def register(
        self,
        *,
        country: str,
        new_paths: list[Path],
        fresh_corpus: bool = False,
    ) -> CorpusRegistration:
        if not new_paths:
            raise ValueError("At least one newly uploaded file is required.")
        with _LOCK:
            country_root = self.root / safe_country_name(country)
            country_root.mkdir(parents=True, exist_ok=True)
            active_path = country_root / "active_generation.json"
            if active_path.exists():
                active = json.loads(active_path.read_text(encoding="utf-8"))
                generation = int(active.get("generation", 1))
            else:
                generation = 1
            if fresh_corpus:
                generation += 1 if active_path.exists() else 0
            generation_root = country_root / f"g{generation:03d}"
            sources_root = generation_root / "sources"
            sources_root.mkdir(parents=True, exist_ok=True)
            manifest_path = generation_root / "uploads.json"
            entries = (
                json.loads(manifest_path.read_text(encoding="utf-8"))
                if manifest_path.exists()
                else []
            )
            newly_registered: list[Path] = []
            for path in new_paths:
                source = Path(path)
                if not source.is_file():
                    raise FileNotFoundError(source)
                sequence = len(entries) + 1
                safe_name = Path(source.name).name
                upload_directory = sources_root / f"U{sequence:06d}"
                upload_directory.mkdir(parents=True, exist_ok=False)
                destination = upload_directory / safe_name
                shutil.copy2(source, destination)
                stored_relative_path = str(destination.relative_to(generation_root))
                entries.append({
                    "upload_sequence": sequence,
                    "original_filename": safe_name,
                    "stored_relative_path": stored_relative_path,
                    "sha256": sha256_file(destination),
                    "registered_at_utc": datetime.now(timezone.utc).isoformat(),
                })
                newly_registered.append(destination)
            manifest_path.write_text(
                json.dumps(entries, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            active_path.write_text(
                json.dumps({"generation": generation}, indent=2),
                encoding="utf-8",
            )
            corpus_paths = [generation_root / entry["stored_relative_path"] for entry in entries]
            return CorpusRegistration(
                corpus_paths=corpus_paths,
                generation=generation,
                previous_workbook=(None if fresh_corpus else _latest_workbook(country, self.output_directory)),
                newly_registered_paths=newly_registered,
            )
