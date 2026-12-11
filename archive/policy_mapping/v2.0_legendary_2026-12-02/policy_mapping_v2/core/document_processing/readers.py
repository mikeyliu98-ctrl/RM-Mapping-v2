"""Create one authoritative review unit per rendered PDF page."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import hashlib
import os
import re
import shutil
import subprocess

import pymupdf as fitz

from policy_mapping_v2.core.config import (
    MIN_TEXT_CHARACTERS_PER_PDF_PAGE,
    PDF_RENDER_DPI,
    RENDER_ALL_PDF_PAGES,
)


@dataclass(slots=True)
class DocumentUnit:
    """One immutable coverage unit: exactly one authoritative PDF page."""

    unit_id: str
    locator: str
    text: str
    page_number: int
    section_title: str = ""
    image_path: Path | None = None
    layout_sensitive: bool = False
    unreadable: bool = False
    metadata: dict[str, str] = field(default_factory=dict)

    @property
    def char_count(self) -> int:
        return len(self.text)

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.text.encode("utf-8", errors="ignore")).hexdigest()


@dataclass(slots=True)
class DocumentSnapshot:
    source_path: Path
    authoritative_pdf_path: Path
    units: list[DocumentUnit]
    total_pdf_pages: int
    normalized_text_sha256: str
    authoritative_pdf_sha256: str
    reader_notes: list[str] = field(default_factory=list)


def _normalize_text(text: str) -> str:
    text = text.replace("\x00", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _convert_to_authoritative_pdf(path: Path, working_dir: Path) -> tuple[Path, list[str]]:
    """Convert every non-PDF input before any analytical model call."""

    if path.suffix.lower() == ".pdf":
        return path, ["Uploaded PDF is the authoritative paginated representation."]

    executable = shutil.which("libreoffice") or shutil.which("soffice")
    if not executable:
        macos_soffice = Path("/Applications/LibreOffice.app/Contents/MacOS/soffice")
        if macos_soffice.is_file():
            executable = str(macos_soffice)
    if not executable:
        raise RuntimeError(
            "Non-PDF inputs require LibreOffice so the system can create the "
            "authoritative paginated PDF required by Methodology v2.1."
        )

    output_dir = working_dir / "authoritative_pdf"
    profile_dir = working_dir / "libreoffice_profile"
    output_dir.mkdir(parents=True, exist_ok=True)
    profile_dir.mkdir(parents=True, exist_ok=True)
    environment = os.environ.copy()
    environment["HOME"] = str(profile_dir)
    completed = subprocess.run(
        [
            executable,
            "--headless",
            f"-env:UserInstallation={profile_dir.resolve().as_uri()}",
            "--convert-to",
            "pdf:writer_pdf_Export",
            "--outdir",
            str(output_dir),
            str(path),
        ],
        capture_output=True,
        text=True,
        timeout=240,
        check=False,
        env=environment,
    )
    converted = output_dir / f"{path.stem}.pdf"
    if completed.returncode != 0 or not converted.exists() or converted.stat().st_size == 0:
        detail = (completed.stderr or completed.stdout or "unknown conversion error").strip()
        raise RuntimeError(f"LibreOffice could not create the authoritative PDF: {detail}")
    return converted, [
        f"{path.suffix.upper().lstrip('.')} converted to authoritative PDF before mapping."
    ]


def _read_pdf(source_path: Path, pdf_path: Path, images_dir: Path, notes: list[str]) -> DocumentSnapshot:
    units: list[DocumentUnit] = []
    matrix = fitz.Matrix(PDF_RENDER_DPI / 72.0, PDF_RENDER_DPI / 72.0)
    images_dir.mkdir(parents=True, exist_ok=True)

    with fitz.open(pdf_path) as pdf:
        total_pages = len(pdf)
        if total_pages < 1:
            raise RuntimeError("The authoritative PDF contains no pages.")
        for page_number, page in enumerate(pdf, start=1):
            text = _normalize_text(page.get_text("text"))
            layout_sensitive = len(text) < MIN_TEXT_CHARACTERS_PER_PDF_PAGE
            try:
                layout_sensitive = layout_sensitive or bool(page.find_tables().tables)
            except Exception:
                pass

            image_path: Path | None = None
            if RENDER_ALL_PDF_PAGES or layout_sensitive:
                image_path = images_dir / f"page-{page_number:04d}.png"
                page.get_pixmap(matrix=matrix, alpha=False).save(image_path)

            if len(text) < MIN_TEXT_CHARACTERS_PER_PDF_PAGE:
                notes.append(
                    f"PDF p. {page_number} has low text density; its rendered page image "
                    "is supplied to the extraction agents."
                )
            units.append(
                DocumentUnit(
                    unit_id=f"P{page_number:04d}",
                    locator=f"PDF p. {page_number}",
                    text=text,
                    page_number=page_number,
                    image_path=image_path,
                    layout_sensitive=layout_sensitive,
                    unreadable=image_path is None and not text,
                    metadata={"authoritative_pdf_page": str(page_number)},
                )
            )

    normalized = "\n\f\n".join(unit.text for unit in units)
    normalized_hash = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    return DocumentSnapshot(
        source_path=source_path,
        authoritative_pdf_path=pdf_path,
        units=units,
        total_pdf_pages=total_pages,
        normalized_text_sha256=normalized_hash,
        authoritative_pdf_sha256=_sha256_file(pdf_path),
        reader_notes=notes,
    )


def read_document(path: Path, *, images_dir: Path, working_dir: Path) -> DocumentSnapshot:
    """Return an authoritative, page-based snapshot for every supported input."""

    pdf_path, notes = _convert_to_authoritative_pdf(path, working_dir)
    snapshot = _read_pdf(path, pdf_path, images_dir, notes)
    if not snapshot.units:
        raise RuntimeError("Document produced no reviewable PDF pages.")
    return snapshot
